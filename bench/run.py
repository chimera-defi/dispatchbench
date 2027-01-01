"""Generate completions for the function track. Every call is cached; successful cached keys never call a model again; infrastructure failures get one retry.

python3 -m bench.run --phase main --configs haiku-low,luna-low --problems all --repeats 1-5 --lanes 4
python3 -m bench.run --phase hard --configs sonnet-medium,sol61-medium,haiku-low,luna-high --problems hard --repeats 1-5 --lanes 4
python3 -m bench.run --phase fastmode --configs sol61-high-fast,sol61-xhigh --problems hard --repeats 1-5 --lanes 4   # control: sol61-high --repeats 6-10

Cache entry: cache/calls/<sha256>.json with the completion text, token usage, wall time and CLI metadata.
Grading is a separate step (bench.grade_all), so lanes never compete with timed test runs."""
import base64, codecs, html, http.client, argparse, datetime, hashlib, json, math, os, re, shutil, stat, subprocess, tempfile, time, urllib.error, urllib.request, urllib.parse
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor

from bench import deadline, problems
from bench.fsutil import jsonl_lines, read_regular
from bench.codex_env import isolated_codex_env
from bench.sandbox_env import model_env, redact_secret, secret_values, scrub_secrets as _sandbox_scrub_secrets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CALLS = os.path.join(ROOT, "cache", "calls")
RAW = os.path.join(ROOT, "cache", "raw")  # full CLI stdout, gitignored (may contain local paths)
CLAUDE = os.environ.get("CLAUDE_BIN", "claude")
CODEX = os.environ.get("CODEX_BIN", "codex")
GROK = os.environ.get("GROK_BIN", "grok")
DEVIN = os.environ.get("DEVIN_BIN", "devin")
AGY = os.environ.get("AGY_BIN", "agy")
AGY_KEY_VERSION = "1.5.16"
HETZNER_BASE_URL = "https://inference.hetzner.com/api/v1"
CLAUDE_BUDGET_USD = 8.00
# 2026-12-02 (PLAN.md deviation 33): Amazon Ergo-1.0 over Bedrock's OpenAI-compatible endpoint; key read at call time, never logged.
BEDROCK_URL = "https://bedrock-runtime.us-west-2.amazonaws.com/openai/v1/chat/completions"
BEDROCK_KEY_FILE = os.path.expanduser("~/secrets/bedrock_key")
BEDROCK_MAX_TOKENS = 32000  # the first run's cap (deviation 33); only the fallback and old cache keys. The cap sent is bedrock_cap(mid)
# One output policy (PLAN.md deviation 38): max_tokens = the model's documented maximum output. Ergo-1.0: 131,072 (context 1M, no prompt headroom needed).
# The five open-weights models (deviation 37b): the documented maximum equals the context window, so a call at exactly that value is refused
# (HTTP 400/500, found 2026-12-03); each cap is the documented maximum minus 2048 for the prompt. Their repeat-1 calls ran at 32000 and none hit it, so they stand.
BEDROCK_MAX_OUT = {"us.amazon.ergo-1.0": 131072,
                   "qwen.qwen3-coder-480b-a35b-v1:0": 131072 - 2048, "mistral.mistral-large-3-675b-instruct": 262144 - 2048, "deepseek.v3.2": 163840 - 2048,
                   "openai.gpt-oss-120b-1:0": 128000 - 2048, "moonshotai.kimi-k2.5": 262144 - 2048}
def bedrock_cap(mid): return BEDROCK_MAX_OUT.get(mid, BEDROCK_MAX_TOKENS)
# USD per 1M input / output tokens. us.amazon.ergo-1.0 is the US cross-Region profile: $1.10 / $3.30 (AWS model card and price list, read 2026-12-03).
# The five below: AWS Bedrock list price, us-west-2, on-demand standard, read 2026-12-02 (PLAN.md deviation 37).
BEDROCK_PRICE = {"us.amazon.ergo-1.0": (1.10, 3.30),
    "qwen.qwen3-coder-480b-a35b-v1:0": (0.45, 1.80), "mistral.mistral-large-3-675b-instruct": (0.50, 1.50), "deepseek.v3.2": (0.62, 1.85),
    "openai.gpt-oss-120b-1:0": (0.15, 0.60), "moonshotai.kimi-k2.5": (0.60, 3.00)}
SUBQ_URL = "https://api.subq.ai/v1/chat/completions"; SUBQ_KEY_FILE = os.path.expanduser("~/secrets/subq.env")  # SUBQ_API_KEY=...
SUBQ_PRICE = {"subq-savant-1.4": (0.10, 0.50)}  # USD per 1M in / out; docs.subq.ai models page and subq.ai/pricing, read 2026-12-03 (PLAN.md deviation 40)
SUBQ_CACHED_INPUT_PRICE = 0.01  # USD per 1M cached input tokens, same source
SUBQ_BUDGET_USD = float(os.environ.get("SUBQ_BUDGET_USD", "2.00"))  # stop for the SubQ ledger
BEDROCK_BUDGET_USD = float(os.environ.get("BEDROCK_BUDGET_USD", "15.00"))
BEDROCK_REASONING_IN_COMPLETION = True  # OpenAI convention; checked on the stage-0 probe (deviation 33)

CONFIGS = {}
for fam, mid in [("haiku", "claude-haiku-5-5"), ("sonnet", "claude-sonnet-5-5"), ("opus", "claude-opus-5-5")]:  # opus added 2026-12-02 (price-speed bench); never pass --effort max
    for e in ["low", "medium", "high"]:
        CONFIGS[f"{fam}-{e}"] = ("claude", mid, e)
for fam, mid in [("luna", "gpt-6-luna"), ("sol61", "gpt-6.1-sol")]:
    for e in ["low", "medium", "high"]:
        CONFIGS[f"{fam}-{e}"] = ("codex", mid, e)

# Exploratory, added after the main run (not pre-registered): luna-low with the leanest Codex harness found by
# bench/trim_probe.py ("noshell": tool features, shell and base instructions stripped). See PLAN.md, Deviations.
CONFIGS["luna-low-bare"] = ("codex", "gpt-6-luna", "low")
TRIM_LEVEL = {"luna-low-bare": "noshell"}
# Exploratory, 2026-10-23, at the operator's request: the previous Codex generation and the flagship, stock harness.
CONFIGS.update({"sol56-high": ("codex", "gpt-5.6-sol", "high"), "luna56-low": ("codex", "gpt-5.6-luna", "low"),
                "luna56-high": ("codex", "gpt-5.6-luna", "high"), "astra-medium": ("codex", "gpt-6-astra", "medium")})
# Exploratory, 2026-10-23, at the operator's request: sol61-high in fast mode (priority tier, same model and effort) as a
# fan-out default, and sol61 at xhigh effort for the "does more effort write worse code" question. Hard set only.
CONFIGS.update({"sol61-high-fast": ("codex", "gpt-6.1-sol", "high"), "sol61-xhigh": ("codex", "gpt-6.1-sol", "xhigh")})
# Exploratory, 2026-10-24, at the operator's request: both trusted Codex builders in fast mode on the main ladder and L7.
CONFIGS["astra-medium-fast"] = ("codex", "gpt-6-astra", "medium")
# 2026-12-02, operator question (Astra vs Neon, PLAN.md deviation 34): the other two Astra efforts on the priority tier.
CONFIGS.update({"astra-low-fast": ("codex", "gpt-6-astra", "low"), "astra-high-fast": ("codex", "gpt-6-astra", "high")})
TIER = {"sol61-high-fast": "priority", "astra-medium-fast": "priority", "terra56-high-fast": "priority", "terra61-high-fast": "priority", "terra61-low-fast": "priority", "astra-low-fast": "priority", "astra-high-fast": "priority"}
# Exploratory, 2026-10-28, at the operator's request: Codex Terra (gpt-5.6-terra) on the main ladder, plus high in
# fast mode (priority tier, same model and effort). See PLAN.md.
CONFIGS.update({"terra56-low": ("codex", "gpt-5.6-terra", "low"), "terra56-high": ("codex", "gpt-5.6-terra", "high"),
                "terra56-high-fast": ("codex", "gpt-5.6-terra", "high")})
# 2026-10-28 correction: the operator meant the new Terra, gpt-6.1-terra. The gpt-5.6-terra stage-1 rows are kept as extra data.
CONFIGS.update({"terra61-low": ("codex", "gpt-6.1-terra", "low"), "terra61-high": ("codex", "gpt-6.1-terra", "high"), "terra61-high-fast": ("codex", "gpt-6.1-terra", "high"),
                "terra61-low-fast": ("codex", "gpt-6.1-terra", "low")})
# Exploratory, 2026-10-26, operator request (hackathon): staged L1-L3 Grok lane; see PLAN.md.
CONFIGS.update({f"grok47-{e}": ("grok", "grok-4.7", e) for e in ("low", "medium", "high")})
CONFIGS["grok47fast-low"] = ("grok", "grok-4.7-build-fast", "low")
# 2026-11-25, operator request: Google Gemini 4 Hydrogen through the Antigravity CLI (agy), signed-in subscription: tokens reported, no dollars.
CONFIGS.update({f"hydrogen-{e}": ("agy", f"gemini-4-hydrogen-{e}", e) for e in ("low", "medium", "high")})
CONFIGS["gemini38flash-low"] = ("agy", "gemini-3.8-flash-low", "low")
CONFIGS.update({f"neon-{e}": ("agy", "gemini-4-neon", e) for e in ("medium", "high")})  # same login, after the account moved to Google AI Pro (2026-11-25)
# Same CLI, other vendors' models (Claude and GPT-OSS share one limit pool apart from Gemini), no effort flag: the model id carries the setting.
CONFIGS.update({"agy-sonnet46-default": ("agy", "claude-sonnet-4-6", "default"), "agy-opus46-default": ("agy", "claude-opus-4-6-thinking", "default"),
                "agy-gptoss120b-medium": ("agy", "gpt-oss-120b-medium", "medium")})
# 2026-11-26, operator request (round 2): Gemini 4 Argon/Carbon/Neon-low, Orchestrator (Neon), and Claude 5.5 through agy (separate Claude/GPT pool).
# neon-medium and neon-high stay on "gemini-4-neon" (PR #25 canonical 60/60 & 36/36); agy 1.5.18 also exposes suffixed IDs (gemini-4-neon-{low,medium,high}).
CONFIGS.update({"neon-low": ("agy", "gemini-4-neon-low", "low"), "carbon-medium": ("agy", "gemini-4-carbon-medium", "medium"),
                "argon-medium": ("agy", "gemini-4-argon-medium", "medium"), "orch-neon-medium": ("agy", "gemini-pro-orchestrator-neon", "medium"),
                "agy-opus55-medium": ("agy", "claude-opus-5-5-medium", "medium"), "agy-sonnet55-default": ("agy", "claude-sonnet-5-5", "default")})
CONFIGS["devin16slow-default"] = ("devin", "swe-1-6-slow", "default")  # free tier model (2026-10-28; swe-2-flash-medium also runs on Free, 2026-11-25)
CONFIGS["devinflash-medium"] = ("devin", "swe-2-flash-medium", "default")  # 2026-11-25, free tier, exploratory; the Devin caller stays retired (216aba0), this run used it restored locally
CONFIGS["subq-savant14-default"] = ("subq", "subq-savant-1.4", "default")  # 2026-12-03, deviation 40
CONFIGS["ergo10-default"] = ("bedrock", "us.amazon.ergo-1.0", "default")
for _c, _m in (("qwen3coder", "qwen.qwen3-coder-480b-a35b-v1:0"), ("mistral-large3", "mistral.mistral-large-3-675b-instruct"), ("deepseek-v32", "deepseek.v3.2"),
               ("gptoss120b", "openai.gpt-oss-120b-1:0"), ("kimi-k25", "moonshotai.kimi-k2.5")):
    CONFIGS[_c + "-default"] = ("bedrock", _m, "default")  # 2026-12-02, deviation 37; no effort parameter sent
# 2026-12-02, operator request (PLAN.md deviation 35): GPT-6.2 Sol and Astra at high, xhigh and ultra, priority tier (Fast mode).
_G62 = {f"{fam}-{e}-fast": ("codex", mid, e) for fam, mid in (("sol62", "gpt-6.2-sol"), ("astra62", "gpt-6.2-astra")) for e in ("high", "xhigh", "ultra")}
CONFIGS.update(_G62); TIER.update({c: "priority" for c in _G62})
# 2026-12-12, operator request (PLAN.md deviation 53): GPT-6.3 Astra at medium and high, priority tier (Fast mode).
CONFIGS.update({f"astra63-{e}": ("codex", "gpt-6.3-astra", e) for e in ("medium", "high")})  # standard tier, for the fast-mode comparison (deviation 53 amendment)
_G63 = {f"astra63-{e}-fast": ("codex", "gpt-6.3-astra", e) for e in ("medium", "high")}
CONFIGS.update(_G63); TIER.update({c: "priority" for c in _G63})
CONFIGS.update({c: ("codex", "gpt-6.3-astra", effort) for c, effort in deadline.ARMS.items()})
TIER[deadline.FAST] = "priority"
CONFIGS["hetzner-qwen36"] = ("hetzner", "Qwen/Qwen3.6-35B-A3B-FP8", "default")
CONFIGS["hetzner-qwen38"] = ("hetzner", "Qwen/Qwen3.8-27B", "default")
# 2026-11-22, operator request: local CPU model on llama.cpp b12600 (not comparable on latency); runner results/inkling/runner.py, rows via bench/inkling_export.py
CONFIGS["inkling2mini-default"] = ("llama.cpp", "Inkling-2-Mini-IQ4_NL.gguf", "default")  # primary run, max_tokens 12288
CONFIGS.update({"inkling2mini-medium16k": ("llama.cpp", "Inkling-2-Mini-IQ4_NL.gguf", "medium"), "inkling2mini-low16k": ("llama.cpp", "Inkling-2-Mini-IQ4_NL.gguf", "low"),
                "inkling2mini-default24k": ("llama.cpp", "Inkling-2-Mini-IQ4_NL.gguf", "default")})  # retry stages of the tasks capped at 12288 (secondary, labelled)
CONFIGS["inkling2mini-colab-l4"] = ("llama.cpp-cuda", "Inkling-2-Mini-IQ4_NL.gguf", "default")  # 2026-11-25: same model on a Colab L4 (results/inkling/runner_colab_l4.py), own lane; rows via bench/inkling_export.py --colab


def codex_flags(config, portable=False):
    if config in TIER:
        return [f"service_tier={TIER[config]}" if f == "service_tier=default" else f for f in CODEX_FLAGS]
    if config not in TRIM_LEVEL:
        return CODEX_FLAGS
    from bench import arms as T  # late import: arms imports this module
    if hashlib.sha256(open(T.MIN_INST, "rb").read()).hexdigest() != T.MIN_INST_SHA:
        raise SystemExit("min_instructions.txt changed: add its hash to the cache key before making new calls")
    return CODEX_FLAGS + T.LEVELS[TRIM_LEVEL[config]] if portable else T.flags(TRIM_LEVEL[config])


# Function track harness. Claude: no tools, no user/project settings. Codex: fresh HOME/CODEX_HOME,
# auth symlink only, user config ignored, default tier, read-only sandbox.
CLAUDE_FLAGS = ["--output-format", "json", "--no-session-persistence", "--tools", "", "--setting-sources", "", "--strict-mcp-config"]
# Empty/unknown allowlists retain defaults. Allow one known tool, then deny it and the always-on MCP meta-tools.
# https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-agent/src/tool_list.rs
GROK_FLAGS = ["--output-format", "json", "--tools", "read_file", "--disallowed-tools", "read_file,search_tool,use_tool",
              "--no-subagents", "--disable-web-search",
              "--max-turns", "1", "--no-plan", "--verbatim", "--permission-mode", "dontAsk", "--no-leader"]
CODEX_FLAGS = ["--ignore-user-config", "-c", "skills.include_instructions=false", "-c", "service_tier=default",
               "--json", "--ephemeral", "--skip-git-repo-check", "-s", "read-only"]

TEMPLATE = """Solve this problem in Python 3.

{statement}

Implement exactly this function (a top-level function, not a class):
```python
{signature}
```
Reply with only the code in a single ```python block. Do not run any commands or tools."""

_versions = {}


def _refuse_symlinked_dirs(path):
    p = os.fspath(path)
    p = p if os.path.isabs(p) else os.path.join(os.getcwd(), p)
    drive, tail = os.path.splitdrive(p)
    acc = drive + os.sep
    for part in tail.split(os.sep):
        if not part or part == ".":
            continue
        if part == "..":
            acc = os.path.dirname(acc) or acc
            continue
        acc = os.path.join(acc, part)
        if os.path.islink(acc):
            raise OSError(f"refusing to write through symlinked directory {acc}")


def ensure_dir(path):
    _refuse_symlinked_dirs(path)
    os.makedirs(path, exist_ok=True)


def write_file_atomic(path, data, mode=0o644):
    """Write a fresh regular file and atomically replace path, never following a symlink there."""
    directory = os.path.dirname(path) or "."
    _refuse_symlinked_dirs(directory)
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", dir=directory)
    try:
        with os.fdopen(fd, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)
            f.flush(); os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try: os.unlink(tmp)
        except OSError: pass
        raise


def ensure_private_dir(path, mode=0o700):
    """Create a directory if needed and set its mode without following a symlink at path."""
    _refuse_symlinked_dirs(path)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or "/", exist_ok=True)
    try:
        os.mkdir(path, mode)
    except FileExistsError:
        pass
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise SystemExit(f"cannot use {path}: {exc}")
    try:
        if not stat.S_ISDIR(os.fstat(fd).st_mode):
            raise SystemExit(f"cannot use {path}: not a directory")
        os.fchmod(fd, mode)
    finally:
        os.close(fd)


def write_rows(path, lines):
    """Results are history: append new rows, keep existing lines as they are, refuse if an existing row would change."""
    import fcntl

    def no_follow(p, flags):
        fd = os.open(p, flags | getattr(os, "O_NOFOLLOW", 0), 0o644)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
                raise OSError("refusing to write through a linked or non-regular results file")
        except BaseException:
            os.close(fd)
            raise
        return fd

    try:
        _refuse_symlinked_dirs(os.path.dirname(path) or ".")
        with open(path, "a+", errors="surrogateescape", opener=no_follow) as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            old = f.readlines()
            line_end = lambda line: line if line.endswith("\n") else line + "\n"
            gone = {line_end(line) for line in old} - {line_end(line) for line in lines}
            if gone: raise SystemExit(f"{os.path.relpath(path, ROOT)}: refusing to rewrite {len(gone)} existing rows; write new results to a new file")
            seen = {line_end(line) for line in old}
            missing = []
            for line in lines:
                key = line_end(line)
                if key not in seen:
                    seen.add(key); missing.append(key)
            if missing:
                f.seek(0, os.SEEK_END)
                if old and not old[-1].endswith("\n"):
                    f.write("\n")
                f.writelines(missing)
    except OSError as exc:
        raise SystemExit(f"cannot write {os.path.relpath(path, ROOT)}: {exc}")


def cli_version(cli):
    if cli == "hetzner": return "chat/completions-v1"
    if cli in ("bedrock", "subq"): return "openai/v1/chat/completions"
    if cli not in _versions:
        exe = {"claude": CLAUDE, "codex": CODEX, "grok": GROK, "devin": DEVIN, "agy": AGY}[cli]
        try:
            if cli == "codex":
                with isolated_codex_env() as env:
                    version = subprocess.run([exe, "--version"], env=env, capture_output=True, text=True).stdout
            elif cli == "agy":
                version = subprocess.run([exe, "--version"], env=model_env("agy"), capture_output=True, text=True).stdout
            elif cli == "devin":
                version = subprocess.run([exe, "version"], env=model_env("devin"), capture_output=True, text=True).stdout
            else:
                version = subprocess.run([exe, "--version"], env=model_env(cli), capture_output=True, text=True).stdout
        except OSError as exc:
            raise SystemExit(f"token-bench: cannot run `{exe}` to get the version for {cli}: {exc}")
        parts = (version or "").strip().split()
        if not parts: raise SystemExit(f"token-bench: `{exe} --version` printed nothing; cannot key the cache for {cli}")
        if cli in ("grok", "devin") and len(parts) < 2:
            raise SystemExit(f"token-bench: `{exe} --version` printed no version token: {version.strip()!r}")
        _versions[cli] = parts[1 if cli in ("grok", "devin") else -1 if cli == "codex" else 0]
    return _versions[cli]


def prompt_for(pid):
    m = problems.load(pid)
    return TEMPLATE.format(statement=m.STATEMENT.strip(), signature=m.SIGNATURE)


def key_for(config, pid, rep, prompt):
    cli, mid, eff = CONFIGS[config]
    flags = (["--base-url", HETZNER_BASE_URL, "--model", mid, "--stream", "--include-usage"] if cli == "hetzner" else
             ["--url", BEDROCK_URL, "--model", mid, "--max-tokens", str(BEDROCK_MAX_TOKENS)] if cli == "bedrock" else
             ["--url", SUBQ_URL, "--model", mid, "--no-max-tokens"] if cli == "subq" else
             CLAUDE_FLAGS if cli == "claude" else ["--output-format", "json"] if cli == "agy" else GROK_FLAGS if cli == "grok" else codex_flags(config, portable=True))
    # agy self-updates (1.5.16 -> 1.5.17 mid-run); its cache key pins the version the cells were first made with, the row still stores the real one
    identity = {"config": config, "model": mid, "effort": eff, "cli": cli, "cli_version": AGY_KEY_VERSION if cli == "agy" else cli_version(cli),
                "flags": flags, "prompt": prompt, "problem": pid, "repeat": rep}
    if cli == "codex": identity["codex_home"] = "isolated"
    blob = json.dumps(identity, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def _spend_total(cache_root, default_root, amount):
    total = 0.0
    for base, _, files in os.walk(cache_root or default_root):
        for f in files:
            if not f.endswith(".json"): continue
            path = os.path.join(base, f)
            rel = os.path.relpath(path, ROOT)
            try:
                row = json.loads(read_regular(path))
            except (OSError, ValueError) as exc:
                raise SystemExit(f"cannot read cache row {rel}: {exc}")
            try:
                total += amount(row)
            except (TypeError, KeyError, AttributeError, ValueError, OverflowError) as exc:
                raise SystemExit(f"cannot read cache row {rel}: {type(exc).__name__}: {exc}") from exc
    return total


def _valid_cost(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def _cost_value(row):
    value = row.get("cost_usd")
    if value is not None and not _valid_cost(value):
        raise ValueError("cost_usd must be a finite non-negative number")
    return value


def _whole_number(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def claude_spend(cache_root=None):
    """Known Claude CLI cost across every cache directory, including retained retry receipts."""
    def amount(d):
        if not isinstance(d, dict): return 0.0
        claude = (d.get("cli") == "claude" or str(d.get("model", "")).startswith("claude") or
                  (not d.get("cli") and not d.get("model") and str(d.get("cost_kind") or "").startswith("measured")))
        return ((_cost_value(d) or 0.0) if claude else 0.0) + amount(d.get("previous_attempt"))
    return _spend_total(cache_root, os.path.join(ROOT, "cache"), amount)


class SpendLimit(RuntimeError): pass


def redact(text, key):
    out = redact_secret(text, key)
    return _redact_runs(out, key) if isinstance(out, str) and key else out


_ENT = re.compile(r"&#[xX]?[0-9a-fA-F]+;?")
_PCT = re.compile(r"%[0-9a-fA-F]{2}")
_B64 = re.compile(r"[A-Za-z0-9+/_\-]{1,}={0,2}")
_B85 = re.compile(r"[0-9A-Za-z!#$%&()*+\-;<=>?@^_`{|}~:]{8,}")


def _entity_text(span):
    out = []
    for m in _ENT.finditer(span):
        body = m.group(0)[2:].rstrip(";")
        try:
            if body[:1] in ("x", "X"):
                out.append(chr(int(body[1:], 16)))
            else:
                out.append(chr(int(body)))
        except ValueError:
            return None
    return "".join(out)


def _percent_bytes(span):
    try:
        return bytes.fromhex("".join(m.group(0)[1:] for m in _PCT.finditer(span)))
    except ValueError:
        return None


def _runs(text, pattern):
    out, cur = [], None
    for m in pattern.finditer(text):
        if cur is not None and m.start() != cur[1]:
            out.append(cur); cur = None
        if cur is None:
            cur = (m.start(), m.end())
        elif cur[1] - cur[0] >= 8:
            cur = (cur[0], m.end())
        else:
            out.append(cur); cur = (m.start(), m.end())
    if cur is not None:
        out.append(cur)
    return out


_SHORT = re.compile(r'[\s]+([A-Za-z0-9+/_\-]{1,7}={0,2})(?![A-Za-z0-9+/_\-=])')
_SHORT_B85 = re.compile(r'[\s]+([0-9A-Za-z!#$%&()*+\-;<=>?@^_`{|}~:]{1,7})(?![0-9A-Za-z!#$%&()*+\-;<=>?@^_`{|}~:])')


def _region_spans(text, pattern):
    """Whitespace-joined groups of runs, plus a short trailing chunk, for wrapped echoes."""
    if pattern not in (_PCT, _ENT):
        return []
    ms = list(pattern.finditer(text))
    def groups(joins):
        out, group = [], [ms[0]] if ms else None
        for m in ms[1:]:
            gap = text[group[-1].end():m.start()]
            if not gap or joins(gap):
                group.append(m)
            else:
                out.append(group); group = [m]
        if group: out.append(group)
        return out
    spans = []
    for groups_ in (groups(str.isspace), groups(lambda gap: gap.isspace() and "\n" in gap)):
        for g in groups_:
            a, b = g[0].start(), g[-1].end()
            tail = b
            if tail < len(text) and text[tail].isspace():
                m2 = (_SHORT_B85 if pattern is _B85 else _SHORT).match(text, tail)
                if m2:
                    b2 = m2.end()
                    spans.append((a, b2))
            spans.append((a, b))
            i = 0
            while i < len(g):
                width = g[i].end() - g[i].start()
                j = i
                while j + 1 < len(g) and g[j + 1].end() - g[j + 1].start() == width:
                    j += 1
                for k in range(i, j + 1):
                    spans.append((g[k].start(), g[j].end()))
                    if j + 1 < len(g) and g[j + 1].end() - g[j + 1].start() != width:
                        spans.append((g[k].start(), g[j + 1].end()))
                i = j + 1
    return spans


def _printable(text):
    return not any(ord(c) < 32 or 0x7f <= ord(c) < 0xa0 or c == "\ufffd" for c in text)


WIDE = ("utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")


def _first_texts(raw):
    """Every decoding of raw bytes across UTF-8 and the wide forms; printable ones first, then the first decodable."""
    out, fallback = [], None
    for enc in WIDE:
        try:
            text = raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
        if _printable(text):
            out.append(text)
        elif fallback is None:
            fallback = text
    if fallback is not None:
        out.append(fallback)
    return out


def _b64_texts(text, urlsafe):
    t = "".join(text.split())
    if not t: return
    seen = set()
    for off in range(min(5, len(t)) + 1):
        c = t[off:]
        pad = "=" * (-len(c) % 4)
        try:
            raw = base64.b64decode(c + pad, altchars=b"-_" if urlsafe else None, validate=True)
        except Exception:
            continue
        for tx in _first_texts(raw):
            if tx not in seen:
                seen.add(tx); yield tx


def _b32_texts(text):
    t = re.sub(r"[^A-Z2-7=]", "", text.upper()).rstrip("=")
    if not t: return
    try:
        raw = base64.b32decode(t + "=" * (-len(t) % 8))
    except Exception:
        return
    yield from _first_texts(raw)


def _b85_texts(text):
    try:
        raw = base64.b85decode("".join(text.split()).encode("ascii"))
    except Exception:
        return
    yield from _first_texts(raw)


def _decoded_variants(text):
    out = []
    try:
        out.append(urllib.parse.unquote(text, errors="strict"))
    except Exception:
        pass
    try:
        out.append(urllib.parse.unquote_plus(text, errors="strict"))
    except Exception:
        pass
    out.append(html.unescape(text))
    out.append(codecs.encode(text, "rot13"))
    for i in range(min(16, len(text) + 1)):
        for j in range(min(16, len(text) - i) + 1):
            chunk = text[i:len(text) - j] if j else text[i:]
            try:
                out.extend(_first_texts(bytes.fromhex(chunk)))
            except Exception:
                continue
    try:
        raw = bytes.fromhex("".join(text.split()))
    except Exception:
        raw = None
    if raw is not None:
        out.extend(_first_texts(raw))
    for urlsafe in (False, True):
        out.extend(_b64_texts(text, urlsafe))
    out.extend(_b32_texts(text))
    out.extend(_b85_texts(text))
    out.append(text[::-1])
    for cand in out:
        if cand and cand != text and _printable(cand):
            yield cand


@lru_cache(maxsize=8192)
def _chain_hits(plain, key):
    if key in plain:
        return True
    seen, frontier = {plain}, [plain]
    for _ in range(64):
        nxt = []
        for cur in frontier:
            for cand in _decoded_variants(cur):
                if key in cand:
                    return True
                if cand not in seen and len(seen) < 512:
                    seen.add(cand)
                    nxt.append(cand)
        if not nxt:
            break
        frontier = nxt
    return False


@lru_cache(maxsize=64)
def _encoded_forms(key):
    if not key:
        return frozenset(), frozenset()
    def encoders(s, base_only=False):
        if not base_only:
            try:
                yield codecs.encode(s, "rot13"), False
            except Exception:
                pass
            yield s[::-1], False
            try:
                for q in (urllib.parse.quote(s, safe=""), urllib.parse.quote(s),
                          urllib.parse.quote_plus(s, safe=""), urllib.parse.quote_plus(s)):
                    yield q, False
            except Exception:
                pass
            yield html.escape(s), False
            yield "".join(f"&#{ord(c)};" for c in s), False
            yield "".join(f"&#x{ord(c):x};" for c in s), False
        try:
            b = s.encode()
        except Exception:
            return
        yield b.hex(), True
        yield b.hex().upper(), True
        for f, fold in ((base64.b64encode, False), (base64.urlsafe_b64encode, False),
                        (base64.b32encode, True), (base64.b85encode, False)):
            v = f(b).decode()
            yield v, fold
            yield v.rstrip("="), fold
    seeds = {key, key[::-1]}
    forms, folded = set(seeds), set()
    def add_encoded(s):
        for x, fold in encoders(s):
            if x:
                forms.add(x)
                if fold:
                    folded.add(x.lower())
    for s in seeds:
        add_encoded(s)
    for wide in WIDE:
        try:
            raw = key.encode(wide)
        except Exception:
            continue
        for f, fold in ((base64.b64encode, False), (base64.urlsafe_b64encode, False),
                        (base64.b32encode, True), (base64.b85encode, False)):
            v = f(raw).decode()
            for form in (v, v.rstrip("=")):
                forms.add(form)
                if fold:
                    folded.add(form.lower())
        for form in (raw.hex(), raw.hex().upper()):
            forms.add(form); folded.add(form.lower())
        forms.add("".join(f"%{b:02x}" for b in raw))
    for s in list(forms):
        add_encoded(s)
    base = set(seeds)
    for _ in range(3):
        nxt = set()
        for s in base:
            for x, fold in encoders(s, base_only=True):
                if x:
                    nxt.add(x); forms.add(x)
                    if fold:
                        folded.add(x.lower())
        base |= nxt
    return frozenset(f for f in forms if f), frozenset(folded)


_B64_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/_-=")
_B85_CHARS = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz!#$%&()*+-;<=>?@^_`{|}~:")


@lru_cache(maxsize=128)
def _pattern_forms(key, pattern):
    allowed = _B64_CHARS if pattern is _B64 else _B85_CHARS
    encoded, folded = _encoded_forms(key)
    forms = [f for f in encoded if all(c in allowed for c in f)]
    folded_forms = [f for f in folded if all(c in allowed for c in f)]
    raw_forms = [f for f in encoded
                 if any(c.isspace() for c in f) and all(c in allowed or c.isspace() for c in f)]
    return forms, folded_forms, raw_forms


def _linear_pattern_hits(text, key, pattern):
    forms, folded_forms, raw_forms = _pattern_forms(key, pattern)
    hits = set()
    ms = list(pattern.finditer(text))
    if not ms or not (forms or folded_forms or raw_forms):
        return hits
    groups, cur = [], [(ms[0].start(), ms[0].end())]
    for m in ms[1:]:
        if not text[cur[-1][1]:m.start()] or text[cur[-1][1]:m.start()].isspace():
            cur.append((m.start(), m.end()))
        else:
            groups.append(cur); cur = [(m.start(), m.end())]
    groups.append(cur)
    for tokens in groups:
        tokens = list(tokens)
        if pattern is _B85:
            b = tokens[-1][1]
            if b < len(text) and text[b].isspace():
                m2 = _SHORT_B85.match(text, b)
                if m2:
                    tokens.append((m2.start(1), m2.end(1)))
        parts, char_run = [], []
        for idx, (a, b) in enumerate(tokens):
            part = text[a:b]
            parts.append(part)
            char_run.extend([idx] * len(part))
        concat = "".join(parts)
        for needles, hay in ((forms, concat), (folded_forms, concat.lower())):
            for form in needles:
                start = 0
                while True:
                    pos = hay.find(form, start)
                    if pos < 0:
                        break
                    ri, rj = char_run[pos], char_run[pos + len(form) - 1]
                    hits.add((tokens[ri][0], tokens[rj][1]))
                    start = pos + 1
        if raw_forms:
            lo, hi = tokens[0][0], tokens[-1][1]
            raw = text[lo:hi]
            raw_run = [-1] * len(raw)
            for idx, (a, b) in enumerate(tokens):
                raw_run[a - lo:b - lo] = [idx] * (b - a)
            for form in raw_forms:
                start = 0
                while True:
                    pos = raw.find(form, start)
                    if pos < 0:
                        break
                    ri = rj = None
                    for k in range(pos, pos + len(form)):
                        if raw_run[k] >= 0:
                            if ri is None:
                                ri = raw_run[k]
                            rj = raw_run[k]
                    if ri is not None:
                        hits.add((tokens[ri][0], tokens[rj][1]))
                    start = pos + 1
    return hits


_PADDED_B64_TOKEN = re.compile(r"[A-Za-z0-9+/_-]{2,}={1,2}")


def _plain_hits_secret(plain, key):
    if key in plain or _chain_hits(plain, key):
        return True
    if "=" in plain:
        return any(key in tok or _chain_hits(tok, key)
                   for tok in _PADDED_B64_TOKEN.findall(plain))
    return False


def _span_hits_secret(span, key, pattern):
    if not span:
        return False
    if pattern is _ENT:
        plain = _entity_text(span)
        if plain is None:
            return False
        plains = [plain]
    elif pattern is _PCT:
        raw = _percent_bytes(re.sub(r"\s+", "", span))
        if raw is None:
            return False
        plains = _first_texts(raw) or [raw.decode("utf-8", "replace")]
    else:
        plains = [span]
    return any(_plain_hits_secret(p, key) for p in plains)


def _redact_pattern(text, key, pattern):
    spans = set(_runs(text, pattern) + _region_spans(text, pattern))
    if pattern in (_B64, _B85):
        spans.update(_linear_pattern_hits(text, key, pattern))
    spans = sorted(spans)
    hits = []
    for a, b in spans:
        span = text[a:b]
        if pattern is _ENT:
            plain = _entity_text(span)
            if plain is None:
                continue
            plains = [plain]
        elif pattern is _PCT:
            raw = _percent_bytes(re.sub(r"\s+", "", span))
            if raw is None:
                continue
            plains = _first_texts(raw) or [raw.decode("utf-8", "replace")]
        else:
            plains = [span]
            ms = list(pattern.finditer(span))
            if len(ms) > 1:
                plains += ["".join(span[m.start():m.end()] for m in ms[k:]) for k in range(1, len(ms))]
                plains += ["".join(span[m.start():m.end()] for m in ms[:len(ms) - j]) for j in range(1, len(ms))]
        if any(_plain_hits_secret(p, key) for p in plains):
            hits.append((a, b))
    min_end = [math.inf] * (len(hits) + 1)
    for i in range(len(hits) - 1, -1, -1):
        min_end[i] = min(hits[i][1], min_end[i + 1])
    out, pos = [], 0
    for i, (a, b) in enumerate(hits):
        if a < pos:
            if b > pos and _span_hits_secret(text[pos:b], key, pattern):
                out.append("[REDACTED]"); pos = b
            continue
        if min_end[i + 1] <= b:
            later = min(((bb, -aa, j) for j, (aa, bb) in enumerate(hits) if j > i and bb <= b), default=None)
            if later is not None:
                la, j = -later[1], later[2]
                lb = hits[j][1]
                if not (_span_hits_secret(text[a:la], key, pattern) or _span_hits_secret(text[lb:b], key, pattern)):
                    continue
        out.append(text[pos:a]); out.append("[REDACTED]"); pos = b
    out.append(text[pos:])
    return "".join(out)


def _encoded_char_pattern(ch):
    code = ord(ch)
    ent = rf"&#(?:0*{code}|(?i:x0*{code:x}));?"
    literal = re.escape(ch)
    if ch == " ":
        literal = rf"(?:{literal}|\+)"
    try:
        raw = ch.encode("utf-8")
        pct = "".join(rf"(?i:%{b:02x})" for b in raw)
        esc = "".join(rf"(?i:\\x{b:02x})" for b in raw)
        return rf"(?:{literal}|{ent}|{pct}|{esc})"
    except UnicodeEncodeError:
        return rf"(?:{literal}|{ent})"


_SEP = r"(?:\\\\u[0-9a-fA-F]{4}|\\\\U[0-9a-fA-F]{8}|\\\\x[0-9a-fA-F]{2}|\\\\[0-7]{1,3}|\\\\[A-Za-z]|\\u[0-9a-fA-F]{4}|\\U[0-9a-fA-F]{8}|\\x[0-9a-fA-F]{2}|\\[0-7]{1,3}|\\.|%[0-9a-fA-F]{2}|&#[xX]?[0-9a-fA-F]+;?|[^\w]|_|[0-9])"


def _split_pattern(key):
    parts = [_encoded_char_pattern(key[0])]
    for ch in key[1:]:
        enc = _encoded_char_pattern(ch)
        parts.append(rf"(?:(?!{enc}){_SEP})*+{enc}")
    return "".join(parts)


def _redact_split(text, key):
    if not key:
        return text
    try:
        return re.sub(_split_pattern(key), "[REDACTED]", text)
    except re.error:
        return text


def _split_spans(text, key):
    try:
        return [m.span() for m in re.finditer(_split_pattern(key), text)]
    except re.error:
        return []


def _wrapped_raw_values(key):
    forms = {key, key[::-1]}
    try:
        forms.add(codecs.encode(key, "rot13"))
    except Exception:
        pass
    try:
        forms.update((html.escape(key), urllib.parse.quote(key, safe=""), urllib.parse.quote(key),
                      urllib.parse.quote_plus(key, safe=""), urllib.parse.quote_plus(key)))
    except UnicodeEncodeError:
        pass
    raws = []
    try:
        raw = key.encode()
        raws.append(raw)
        forms.update((base64.b64encode(raw).decode(), base64.urlsafe_b64encode(raw).decode(),
                      base64.b32encode(raw).decode(), raw.hex(), "".join("\\x%02x" % b for b in raw)))
    except UnicodeEncodeError:
        pass
    for value in (key, key[::-1]):
        for enc in WIDE:
            try:
                raws.append(value.encode(enc))
            except (UnicodeEncodeError, LookupError):
                pass
    for form in forms:
        if form:
            try:
                raws.append(form.encode())
            except UnicodeEncodeError:
                pass
    return [raw for raw in raws if raw]


@lru_cache(maxsize=64)
def _wrapped_values(key):
    values = set()
    for raw in _wrapped_raw_values(key):
        values.add(base64.b85encode(raw).decode("ascii"))
        for enc in (base64.b64encode(raw).decode("ascii"), base64.urlsafe_b64encode(raw).decode("ascii")):
            values.update((enc, enc.rstrip("=")))
        b32 = base64.b32encode(raw).decode("ascii")
        values.update((b32, b32.rstrip("="), b32.lower(), b32.rstrip("=").lower()))
        hexed = raw.hex()
        values.update((hexed, hexed.upper()))
    return sorted((v for v in values if v), key=len, reverse=True)


def _redact_rot13(text, key):
    if not key:
        return text
    rotated = codecs.encode(text, "rot13")
    spans = [m.span() for m in re.finditer(re.escape(key), rotated)]
    spans += _split_spans(rotated, key)
    if not spans:
        return text
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    out, pos = [], 0
    for a, b in merged:
        out.append(text[pos:a]); out.append("[REDACTED]"); pos = b
    out.append(text[pos:])
    return "".join(out)


def _redact_runs(text, key):
    text = _redact_rot13(text, key)
    text = re.sub("".join(_encoded_char_pattern(ch) for ch in key), "[REDACTED]", text)
    text = _redact_split(text, key)
    text = _redact_split(text, key[::-1])
    if any(ch.isspace() for ch in text):
        for value in _wrapped_values(key):
            text = re.sub(r"\s*".join(map(re.escape, value)), "[REDACTED]", text)
    for pattern in (_ENT, _PCT, _B64, _B85):
        text = _redact_pattern(text, key, pattern)
    return text


def _echo_runs(text, values):
    for value in values:
        if value:
            text = _redact_runs(text, value)
    return text


def scrub_secrets(text, environ=None):
    if not isinstance(text, str): return text
    out = _sandbox_scrub_secrets(text, environ)
    return _echo_runs(out, secret_values(environ))


def _scrub_text(text, key):
    if not isinstance(text, str):
        return redact(text, key)
    # Lone surrogates from unpaired or cut \udXXX escapes cannot be written as UTF-8:
    # join valid pairs and replace strays with U+FFFD before writing or redacting.
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    out = scrub_secrets(redact(text, key))
    return _echo_runs(out, [key]) if key else out


def _scrub(text, key):
    # Decode valid JSON first so structured echoes are normalized, then redact the plain,
    # JSON-escaped, URL-encoded and unicode-escaped forms (escaped surrogates included).
    if isinstance(text, str):
        try: text = json.dumps(json.loads(text), ensure_ascii=False)
        except (ValueError, TypeError):
            text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    return _scrub_text(text, key)


def scrub_data(value):
    """Recursively scrub secret-looking environment values from strings, mapping keys and containers."""
    if isinstance(value, str): return _scrub_text(value, None)
    if isinstance(value, dict):
        return {scrub_data(k) if isinstance(k, str) else k: scrub_data(v) for k, v in value.items()}
    if isinstance(value, list): return [scrub_data(v) for v in value]
    if isinstance(value, tuple): return tuple(scrub_data(v) for v in value)
    return value


def _valid_token_count(value):
    if isinstance(value, int) and not isinstance(value, bool): return value >= 0
    return isinstance(value, float) and math.isfinite(value) and value >= 0 and value.is_integer()


def _token_count(container, key):
    if not isinstance(container, dict): return 0
    value = container.get(key, 0)
    return value if _valid_token_count(value) else 0


def _token_sum(*values):
    """Sum of token counts, or 0 when the total is not finite (int and float overflow raises instead of giving inf)."""
    try:
        total = sum(values)
    except OverflowError:
        return 0
    return total if _finite_count(total) else 0


def _finite_count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def duration_ms(value, scale=1):
    """Finite, non-negative duration converted to whole milliseconds, or None for malformed values."""
    if not _finite_count(value):
        return None
    try:
        return int(value * scale)
    except (OverflowError, ValueError):
        return None


def _cost_or_none(value):
    return value if _valid_cost(value) else None


def _amount(value, name):
    if not _finite_count(value):
        raise ValueError(f"{name} is not a finite non-negative number: {value!r}")
    return value


def _http_status(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"http_status is not a non-negative integer: {value!r}")
    return value


def _usage_tokens(u):
    """Validated OpenAI-shaped usage numbers, or None when they cannot support a price."""
    if not isinstance(u, dict) or "prompt_tokens" not in u or "completion_tokens" not in u:
        return None
    inp = u.get("prompt_tokens")
    out = u.get("completion_tokens")
    details = u.get("completion_tokens_details") if isinstance(u.get("completion_tokens_details"), dict) else {}
    rs = details.get("reasoning_tokens")
    pd = u.get("prompt_tokens_details") if isinstance(u.get("prompt_tokens_details"), dict) else {}
    cached = pd.get("cached_tokens")
    rs = 0 if rs is None else rs
    cached = 0 if cached is None else cached
    if not all(_valid_token_count(x) for x in (inp, out, rs, cached)) or cached > inp:
        return None
    return inp, cached, out, rs


def _priced(micro_dollars):
    """Dollar cost from a per-1M-token price expression, or None when the token counts overflow it."""
    try:
        cost = round(micro_dollars() / 1e6, 6)
    except (OverflowError, ValueError):
        return None
    return cost if math.isfinite(cost) and cost >= 0 else None


def subq_cost_of(d):
    """SubQ $ for one row and its retained previous attempts; no usage counts at 200,000 output tokens."""
    if not isinstance(d, dict): return 0.0
    own = 0.0
    if d.get("cli") == "subq":
        cost = _cost_value(d)
        status = _http_status(d.get("http_status"))
        if cost is not None:
            own = cost
        elif not (status and 400 <= status < 600):
            model = d.get("model")
            price = SUBQ_PRICE.get(model) if isinstance(model, str) else None
            if not price:
                raise SystemExit(f"subq spend: unknown model {model!r} has no price")
            own = price[1] * 0.2 + 0.01
    return own + subq_cost_of(d.get("previous_attempt"))


def subq_spend(cache_root=None):
    """SubQ $ across every cache row and retained retry receipt."""
    return _spend_total(cache_root, CALLS, subq_cost_of)


def bedrock_spend(cache_root=None):
    """Bedrock $ across every cache row and retained retry receipt; a call that may have billed but has no usage counts at its worst case."""
    def amount(d):
        if not isinstance(d, dict): return 0.0
        own = 0.0
        if d.get("cli") == "bedrock":
            cost = _cost_value(d)
            status = _http_status(d.get("http_status"))
            if cost is not None:
                own = cost
            elif not (status and 400 <= status < 600):
                model = d.get("model")
                price = BEDROCK_PRICE.get(model) if isinstance(model, str) else None
                if not price:
                    raise SystemExit(f"bedrock spend: unknown model {model!r} has no price")
                cap = d.get("max_tokens")
                cap = BEDROCK_MAX_TOKENS if cap is None or cap == 0 else _amount(cap, "max_tokens")
                own = price[1] * cap / 1e6 + 0.01
                if not math.isfinite(own):
                    raise ValueError("max_tokens overflows spend")
        return own + amount(d.get("previous_attempt"))
    return _spend_total(cache_root, CALLS, amount)


RETRY_LIMITS = False  # --retry-limits: call again the cells whose cached row stopped on a quota/rate limit or ended in an error; the old row stays as previous_attempt
RECAP = False  # --recap: call again the cells whose cached row ran out of an output cap lower than today's (deviation 38); the old row stays as previous_attempt


def cut_by_old_cap(prior):
    if not isinstance(prior, dict) or prior.get("cli") != "bedrock" or prior.get("finish_reason") != "length":
        return False
    model = prior.get("model")
    if not isinstance(model, str):
        return False
    cap = prior.get("max_tokens")
    if not _finite_count(cap):
        return False
    return 0 < cap < bedrock_cap(model)


def check_claude_budget():
    spent = claude_spend()
    if spent >= CLAUDE_BUDGET_USD:
        raise SpendLimit(f"refused: Claude spend ${spent:.2f} >= ${CLAUDE_BUDGET_USD}")


def retry_count(row):
    value = row.get("retry_count", 0) if isinstance(row, dict) else 0
    return _whole_number(value) or 0


def error_kind(row):
    if not isinstance(row, dict): return "model"
    if row.get("cli") == "hetzner" and row.get("error_type") == "infrastructure": return "infrastructure"
    msg = str(row.get("error") or "").lower()
    if row.get("quota_error") or re.search(r"quota|rate[ _-]?limit|too many requests|\b(?:429|403)\b|usage limit", msg): return "limit"
    if row.get("error_type") == "infrastructure" or row.get("outcome") in ("timeout", "harness_error") or re.search(r"infrastructure|temporary|overloaded|connection|econn|timed? ?out|timeout|\b50[0234]\b", msg): return "infrastructure"
    return "model"


def cache_state(fp):
    if not os.path.exists(fp): return None, None
    rel = os.path.relpath(fp, ROOT)
    try:
        prior = json.loads(read_regular(fp))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read cache row {rel}: {exc}")
    if not isinstance(prior, dict):
        raise SystemExit(f"cannot read cache row {rel}: expected a JSON object")
    if prior.get("error") is not None and not isinstance(prior.get("error"), str):
        raise SystemExit(f"cannot read cache row {rel}: error must be a string")
    retries = prior.get("retry_count", 0)
    if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
        raise SystemExit(f"cannot read cache row {rel}: retry_count must be a non-negative integer")
    if prior.get("is_error") and error_kind(prior) == "limit": return "stopped: quota/rate limit", prior
    if prior.get("is_error") and error_kind(prior) == "infrastructure" and retries < 1: return None, prior
    return "cached", prior


def failure(exc, wall):
    timeout = isinstance(exc, subprocess.TimeoutExpired)
    raw = getattr(exc, "stdout", "") or ""
    if isinstance(raw, bytes): raw = raw.decode(errors="replace")
    raw = _scrub_text(raw, None)
    return dict(wall_s=wall, text="", is_error=True, error=_scrub_text(str(exc), None)[-300:], error_type="infrastructure",
                outcome="timeout" if timeout else "harness_error", cost_usd=None, in_tok=0, cached_tok=0,
                cache_write_tok=0, out_tok=0, reasoning_tok=0), raw


def stop_message(entry):
    return "stopped: quota/rate limit" if entry.get("is_error") and error_kind(entry) == "limit" else None


def call_claude(mid, eff, prompt, cwd):
    check_claude_budget()
    cmd = [CLAUDE, "-p", prompt, "--model", mid, "--effort", eff] + CLAUDE_FLAGS
    t = time.monotonic(); r = subprocess.run(cmd, env=model_env("claude"), stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=cwd, timeout=1200)
    wall = time.monotonic() - t
    try:
        d = json.loads(r.stdout)
        if not isinstance(d, dict): raise ValueError("expected a JSON object")
    except (ValueError, TypeError):
        return dict(wall_s=wall, text="", is_error=True, error=scrub_secrets(r.stderr or r.stdout)[-300:], error_type="infrastructure", cost_usd=None), scrub_secrets(r.stdout)
    u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    details = u.get("output_tokens_details") if isinstance(u.get("output_tokens_details"), dict) else {}
    result = scrub_secrets(d.get("result") if isinstance(d.get("result"), str) else "")
    stderr = scrub_secrets(r.stderr if isinstance(r.stderr, str) else "")
    return scrub_data(dict(wall_s=wall, text=result, is_error=bool(d.get("is_error")) or r.returncode != 0,
                error=(stderr or result)[-300:] if r.returncode or d.get("is_error") else None,
                error_type="infrastructure" if r.returncode or d.get("is_error") else "model",
                api_duration_ms=duration_ms(d.get("duration_api_ms")),
                in_tok=_token_sum(_token_count(u, "input_tokens"), _token_count(u, "cache_creation_input_tokens"), _token_count(u, "cache_read_input_tokens")),
                cached_tok=_token_count(u, "cache_read_input_tokens"), cache_write_tok=_token_count(u, "cache_creation_input_tokens"),
                out_tok=_token_count(u, "output_tokens"), reasoning_tok=_token_count(details, "thinking_tokens"),
                cost_usd=_cost_or_none(d.get("total_cost_usd")), cost_kind="measured (CLI total_cost_usd)", turns=_whole_number(d.get("num_turns")))), scrub_secrets(r.stdout)


def call_agy(mid, eff, prompt, cwd):
    """Antigravity CLI, headless, JSON output, run in an empty directory. Reports tokens, not dollars."""
    cmd = [AGY, "-p", prompt, "--model", mid] + (["--effort", eff] if mid.startswith("gemini") and "orchestrator" not in mid else []) + ["--output-format", "json"]
    t = time.monotonic(); r = subprocess.run(cmd, env=model_env("agy"), stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=cwd, timeout=1200)
    wall = time.monotonic() - t
    try:
        d = json.loads(r.stdout)
        if not isinstance(d, dict): raise ValueError("expected a JSON object")
    except (ValueError, TypeError):
        return dict(wall_s=wall, text="", is_error=True, error=scrub_secrets(r.stderr or r.stdout)[-300:], error_type="infrastructure", cost_usd=None), scrub_secrets(r.stdout)
    u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    dur_s = d.get("duration_seconds")
    response = d.get("response")
    response_text = response if isinstance(response, str) else ""
    stderr = r.stderr if isinstance(r.stderr, str) else ""
    status = d.get("status")
    bad = r.returncode != 0 or status != "SUCCESS" or bool(d.get("is_error")) or bool(d.get("error"))
    if bad:
        parts = [str(p).strip() for p in (d.get("error"), stderr, response) if p]
        error = scrub_secrets(" ".join(parts).strip() or f"agy failed (rc={r.returncode}, status={status})")[:300]
    else:
        error = None
    dur_ms = duration_ms(dur_s, 1000)
    if dur_ms is None:
        dur_ms = duration_ms(d.get("duration_ms"))
    return scrub_data(dict(wall_s=wall, text=scrub_secrets(response_text), is_error=bad,
                error=error, error_type="infrastructure" if bad else "model",
                api_duration_ms=dur_ms,
                in_tok=_token_count(u, "input_tokens"), cached_tok=_token_count(u, "cache_read_tokens"), cache_write_tok=0,
                out_tok=_token_count(u, "output_tokens"), reasoning_tok=_token_count(u, "thinking_tokens"),
                cost_usd=None, cost_kind="subscription (tokens reported, no dollars)", turns=_whole_number(d.get("num_turns")))), scrub_secrets(r.stdout)


def bedrock_key():
    try:
        key = read_regular(BEDROCK_KEY_FILE).strip()
    except OSError as exc:
        raise SystemExit(f"cannot read Bedrock key file: {exc}") from exc
    if not key: raise SystemExit(f"{BEDROCK_KEY_FILE}: empty key file")
    return key


def subq_key():
    try:
        text = read_regular(SUBQ_KEY_FILE)
    except OSError as exc:
        raise SystemExit(f"cannot read SubQ key file: {exc}") from exc
    if "SUBQ_API_KEY=" not in text:
        raise SystemExit(f"{SUBQ_KEY_FILE}: missing SUBQ_API_KEY=")
    parts = text.split("SUBQ_API_KEY=", 1)[1].split()
    key = parts[0] if parts else ""
    if len(key) > 1 and key[0] == key[-1] and key[0] in ("'", '"'):
        key = key[1:-1]  # unwrap one matching pair; a quote inside the key is part of it
    if not key or set(key) <= {"'", '"'}: raise SystemExit(f"{SUBQ_KEY_FILE}: empty SUBQ_API_KEY")
    return key


def _json_request(url, body, key):
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    req.add_unredirected_header("Authorization", "Bearer " + key)  # urllib redirects would otherwise forward the bearer to another host
    return req


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """A gateway may redirect inside its own origin; never follow a redirect off it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        from urllib.parse import urlsplit
        here, there = urlsplit(req.full_url), urlsplit(newurl)
        def _origin(netloc, scheme):
            hostport = netloc.rsplit("@", 1)[-1]
            if hostport.startswith("["):
                host, _, rest = hostport.partition("]")
                port = rest.lstrip(":")
            else:
                host, _, port = hostport.partition(":")
            default = {"http": "80", "https": "443", "ftp": "21"}.get(scheme)
            if port == "":
                port = default or ""
            return (scheme, host.lower(), int(port) if port.isdigit() else port)
        if here.scheme != there.scheme or _origin(here.netloc, here.scheme) != _origin(there.netloc, there.scheme):
            raise urllib.error.HTTPError(newurl, code, f"{code} redirect to {there.netloc or there.scheme} refused", headers, fp)
        if code in (307, 308) and req.get_method() not in ("GET", "HEAD"):
            new = urllib.request.Request(newurl, data=req.data, method=req.get_method(), headers=dict(req.headers),
                                         origin_req_host=req.origin_req_host, unverifiable=True)
        else:
            new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            for name, value in req.unredirected_hdrs.items():
                if name.lower() != "content-length":
                    new.add_unredirected_header(name, value)
        return new


_API_OPENER = urllib.request.build_opener(_SameHostRedirect())
urllib.request.install_opener(_API_OPENER)


def _http_error_body(exc, scrub):
    try:
        return scrub(exc.read().decode(errors="replace")), None
    except (OSError, http.client.HTTPException, ValueError) as read_exc:
        return "", scrub(f"{type(read_exc).__name__}: {read_exc}")


def call_bedrock(mid, eff, prompt, cwd, cli="bedrock"):
    """One non-streaming chat completion; no tools, no system prompt, no effort parameter. Every error string is scrubbed of the key."""
    subq = cli == "subq"
    spent = subq_spend() if subq else bedrock_spend(); limit = SUBQ_BUDGET_USD if subq else BEDROCK_BUDGET_USD
    if spent >= limit: raise SpendLimit(f"refused: {cli} spend ${spent:.2f} >= ${limit}")
    key = subq_key() if subq else bedrock_key()
    scrub = lambda text: _scrub(text, key)
    cap = None if subq else bedrock_cap(mid); pin, pout = (SUBQ_PRICE if subq else BEDROCK_PRICE)[mid]  # SubQ documents no maximum: omit max_tokens (deviation 40)
    body = json.dumps({"model": mid, "messages": [{"role": "user", "content": prompt}], **({"max_tokens": cap} if cap else {})}).encode()
    req = _json_request(SUBQ_URL if subq else BEDROCK_URL, body, key)
    res = dict(text="", is_error=True, error=None, error_type="infrastructure", in_tok=0, cached_tok=0, cache_write_tok=0, out_tok=0, reasoning_tok=0,
               cost_usd=None, cost_kind=f"list price x tokens (${pin:.2f}/${pout:.2f} per 1M)", http_status=None, finish_reason=None, max_tokens=cap,
               reasoning_chars=0)
    t = time.monotonic(); raw = ""
    try:
        with urllib.request.urlopen(req, timeout=1200) as r:
            res["http_status"] = r.status; raw = r.read().decode(errors="replace")
    except urllib.error.HTTPError as exc:
        res["http_status"] = exc.code; raw, read_error = _http_error_body(exc, scrub)
        detail = raw if read_error is None else read_error
        res.update(wall_s=time.monotonic() - t, error=f"HTTP {exc.code}: {detail}"[:300])
        return res, raw
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:  # timeouts land here; charged worst case by bedrock_spend
        res.update(wall_s=time.monotonic() - t, error=scrub(f"{type(exc).__name__}: {exc}")[:300], outcome="timeout" if "timed out" in str(exc) else "harness_error")
        return res, ""
    res["wall_s"] = time.monotonic() - t
    raw = scrub(raw)  # decoded and re-encoded, so the strings parsed below are already redacted
    try:
        d = json.loads(raw)
        if not isinstance(d, dict): raise TypeError("expected a JSON object")
        ch = d["choices"][0]
        if not isinstance(ch, dict): raise TypeError("choice is not an object")
        u = d.get("usage")
    except (ValueError, KeyError, IndexError, TypeError):
        res["error"] = ("unparseable reply: " + raw)[:300]
        return res, raw
    msg = ch.get("message") if isinstance(ch.get("message"), dict) else {}
    content = msg.get("content") if isinstance(msg.get("content"), str) else ""
    usage = _usage_tokens(u)
    if usage is None:
        res.update(text=content, is_error=False, error=None, error_type="model", finish_reason=ch.get("finish_reason"), usage_missing=True)
        return res, raw
    inp, cached, out, rs = usage
    billed_out = out if BEDROCK_REASONING_IN_COMPLETION and rs <= out else out + rs
    cost = _priced(lambda: (inp - cached) * pin + cached * (SUBQ_CACHED_INPUT_PRICE if subq else pin) + billed_out * pout)
    if cost is None:
        res.update(text=content, is_error=False, error=None, error_type="model", finish_reason=ch.get("finish_reason"), usage_missing=True)
        return res, raw
    reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    res.update(text=content, is_error=False, error=None, error_type="model", finish_reason=ch.get("finish_reason"),
               in_tok=inp, cached_tok=cached,
               out_tok=billed_out, reasoning_tok=rs, cost_usd=cost,
               reasoning_chars=len(reasoning) if isinstance(reasoning, str) else 0)
    return res, raw


def call_subq_stream(mid, prompt):
    """SubQ chat completion over SSE. The non-streaming calls were dropped by the gateway after about 340 s (6 of 15 cells, PLAN.md deviation 40 outcome);
    streaming keeps the connection alive. Same request otherwise: one user message, no cap, no effort. Errors are scrubbed of the key."""
    spent = subq_spend()
    if spent >= SUBQ_BUDGET_USD: raise SpendLimit(f"refused: subq spend ${spent:.2f} >= ${SUBQ_BUDGET_USD}")
    key = subq_key()
    pin, pout = SUBQ_PRICE[mid]
    body = json.dumps({"model": mid, "messages": [{"role": "user", "content": prompt}], "stream": True, "stream_options": {"include_usage": True}}).encode()
    req = _json_request(SUBQ_URL, body, key)
    res = dict(text="", is_error=True, error=None, error_type="infrastructure", in_tok=0, cached_tok=0, cache_write_tok=0, out_tok=0, reasoning_tok=0, cost_usd=None,
               cost_kind=f"list price x tokens (${pin:.2f}/${pout:.2f} per 1M)", http_status=None, finish_reason=None, max_tokens=None, streamed=True)
    t = time.monotonic(); parts = []; usage = None; fin = None; stream_error = None
    scrub = lambda s: _scrub(s, key)
    try:
        with urllib.request.urlopen(req, timeout=1200) as r:
            res["http_status"] = r.status
            for line in r:
                line = line.decode(errors="replace").strip()
                if not line.startswith("data:") or line.endswith("[DONE]"): continue
                try: d = json.loads(line[5:])
                except ValueError: continue
                if not isinstance(d, dict): continue
                if d.get("error"):
                    stream_error = d["error"]
                    break
                if isinstance(d.get("usage"), dict): usage = d["usage"]
                choices = d.get("choices")
                for ch in choices if isinstance(choices, list) else []:
                    if not isinstance(ch, dict): continue
                    delta = ch.get("delta") if isinstance(ch.get("delta"), dict) else {}
                    content = delta.get("content")
                    if isinstance(content, str): parts.append(content)
                    fin = ch.get("finish_reason") or fin
    except urllib.error.HTTPError as exc:
        body, read_error = _http_error_body(exc, scrub)
        detail = body if read_error is None else read_error
        res.update(http_status=exc.code, wall_s=time.monotonic() - t, error=f"HTTP {exc.code}: {detail}"[:300]); return res, ""
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        res.update(wall_s=time.monotonic() - t, error=scrub(f"{type(exc).__name__}: {exc}")[:300], outcome="timeout" if "timed out" in str(exc) else "harness_error"); return res, ""
    res["wall_s"] = time.monotonic() - t
    if stream_error is not None:
        detail = stream_error if isinstance(stream_error, str) else json.dumps(stream_error, ensure_ascii=False, sort_keys=True)
        res.update(text=_scrub_text("".join(parts), key), finish_reason=None, is_error=True,
                   error=_scrub_text(detail, key)[:300], error_type="infrastructure")
        res = scrub_data(res)
        return res, _scrub_text(json.dumps({"error": stream_error}), key)
    fin = _scrub(fin, key) if isinstance(fin, str) else None
    res.update(text=_scrub_text("".join(parts), key), finish_reason=fin)  # a model that echoes the key must not get it into the cache
    res = scrub_data(res)
    valid = _usage_tokens(usage)
    if valid is None:
        res.update(is_error=False, error=None, error_type="model", usage_missing=True); return res, ""
    inp, cached, out, rs = valid
    billed = out if rs <= out else out + rs
    cost = _priced(lambda: (inp - cached) * pin + cached * SUBQ_CACHED_INPUT_PRICE + billed * pout)
    if cost is None:
        res.update(is_error=False, error=None, error_type="model", usage_missing=True); return res, ""
    res.update(is_error=False, error=None, error_type="model", in_tok=inp, cached_tok=cached,
               out_tok=billed, reasoning_tok=rs, cost_usd=cost)
    return res, scrub(json.dumps({"usage": usage, "finish_reason": fin}))


def parse_codex(stdout):
    i, c, o, rs = [], [], [], []; tools = 0; err = None; text = ""
    for line in jsonl_lines(stdout if isinstance(stdout, str) else ""):
        line = line.rstrip("\r\n")
        try: ev = json.loads(line)
        except json.JSONDecodeError: continue
        if not isinstance(ev, dict): continue
        if ev.get("type") == "turn.completed":
            u = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
            for seen, name in ((i, "input_tokens"), (c, "cached_input_tokens"), (o, "output_tokens"), (rs, "reasoning_output_tokens")):
                seen.append(_token_count(u, name))
        if ev.get("type") in ("error", "turn.failed") and not (err and re.search(r"\b(?:429|403)\b", err)):
            clean = scrub_secrets(line)
            err = clean if re.search(r"\b(?:429|403)\b", clean) else clean[:300]
        it = ev.get("item") if isinstance(ev.get("item"), dict) else {}
        if ev.get("type") == "item.completed":
            kind = it.get("type")
            if kind == "agent_message":
                if isinstance(it.get("text"), str): text = scrub_secrets(it["text"])
            elif isinstance(kind, str) and kind != "reasoning": tools += 1
    return dict(in_tok=_token_sum(*i), cached_tok=_token_sum(*c), cache_write_tok=0,
                out_tok=_token_sum(*o), reasoning_tok=_token_sum(*rs), tool_items=tools, error=err, text=text)


def call_codex(mid, eff, prompt, cwd, flags=CODEX_FLAGS):
    cmd = [CODEX, "exec", "-m", mid, "-c", f"model_reasoning_effort={eff}"] + flags + ["-C", cwd, prompt]
    t = time.monotonic()
    with isolated_codex_env() as env:
        r = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1200)
    wall = time.monotonic() - t
    p = parse_codex(scrub_secrets(r.stdout))
    p["text"] = _scrub_text(p.get("text"), None)
    p["error"] = _scrub_text(p.get("error"), None)
    p.update(wall_s=wall, is_error=bool(p["error"]) or r.returncode != 0, cost_usd=None, cost_kind="proxy (list price x tokens)")
    if r.returncode and not p["error"]: p["error"] = scrub_secrets(r.stderr.strip())[-300:]
    if p["is_error"]: p["error_type"] = "infrastructure"
    return p, scrub_secrets(r.stdout)


def one(config, pid, rep, phase, lanes):
    prompt = prompt_for(pid)
    target = None
    if config in deadline.ARMS:
        limits = deadline.targets()
        if pid not in limits: raise SystemExit(f"no deadline baseline for {pid}")
        target = limits[pid]
    if target:
        prompt = deadline.prefix(target["limit_s"]) + prompt
    key = key_for(config, pid, rep, prompt); fp = os.path.join(CALLS, key + ".json")
    status, prior = cache_state(fp)
    if status and RETRY_LIMITS and (status.startswith("stopped") or (prior or {}).get("is_error")): status = None  # resume: limit stops and error cells are called again
    if status == "cached" and RECAP and cut_by_old_cap(prior): status = None
    if status: return status
    cli, mid, eff = CONFIGS[config]
    cwd = tempfile.mkdtemp(prefix="mrb-")
    t0 = time.monotonic()
    try:
        if cli == "claude": res, raw = call_claude(mid, eff, prompt, cwd)
        elif cli == "agy": res, raw = call_agy(mid, eff, prompt, cwd)
        elif cli == "subq" and RETRY_LIMITS: res, raw = call_subq_stream(mid, prompt)  # deviation 40 outcome: the infra-faulted cells rerun once over SSE
        elif cli in ("bedrock", "subq"): res, raw = call_bedrock(mid, eff, prompt, cwd, cli)
        elif cli in ("grok", "devin", "hetzner"):
            raise SystemExit("the grok/devin/hetzner callers were removed; use the runner at commit 216aba0^")
        else: res, raw = call_codex(mid, eff, prompt, cwd, codex_flags(config))
    except SpendLimit as exc:
        return str(exc)
    except (subprocess.TimeoutExpired, OSError) as exc:
        res, raw = failure(exc, time.monotonic() - t0)
    finally:
        shutil.rmtree(cwd, ignore_errors=True)
    if res.get("error"):
        res["error"] = res["error"].replace(cwd, "<cwd>").replace(os.path.expanduser("~"), "~")
    res = scrub_data(res)
    raw = scrub_secrets(raw)
    entry = dict(key=key, ts=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), phase=phase, config=config, cli=cli,
                 cli_version=cli_version(cli), model=mid, effort=eff, problem=pid, repeat=rep, lanes=lanes,
                 prompt_sha=hashlib.sha256(prompt.encode()).hexdigest()[:12], **res)
    entry["retry_count"] = retry_count(prior) + 1 if prior else 0
    if cli == "codex": entry["codex_home"] = "isolated"
    if target:
        entry.update(**target, within_limit=not entry["is_error"] and entry["wall_s"] <= target["limit_s"])
    if prior: entry["previous_attempt"] = prior
    stop = stop_message(entry)
    if stop: entry["quota_error"] = True
    entry = scrub_data(entry)
    ensure_dir(CALLS); ensure_private_dir(RAW)
    write_file_atomic(fp, json.dumps(entry, indent=1))
    write_file_atomic(os.path.join(RAW, key + ".out"), raw, mode=0o600)
    if stop: return stop
    if target and entry["is_error"]:
        return f'ERR {entry["error"]}'
    return f"{'ERR ' if entry['is_error'] else ''}{entry['wall_s']:.1f}s out={entry.get('out_tok')}"


MAX_REPEATS = 1000


def parse_reps(s):
    if not isinstance(s, str):
        raise ValueError(f"invalid repeats {s!r}: expected N or A-B with whole numbers")
    parts = s.split("-")
    if len(parts) not in (1, 2) or not all(x.strip().isdigit() for x in parts):
        raise ValueError(f"invalid repeats {s!r}: expected N or A-B with whole numbers")
    a = int(parts[0]); b = int(parts[-1])
    if b < a:
        raise ValueError(f"invalid repeats {s!r}: expected A <= B")
    if b - a + 1 > MAX_REPEATS:
        raise ValueError(f"invalid repeats {s!r}: range exceeds {MAX_REPEATS} repeats")
    return list(range(a, b + 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True); ap.add_argument("--configs", required=True)
    ap.add_argument("--problems", default="all"); ap.add_argument("--repeats", default="1-5"); ap.add_argument("--lanes", type=int, default=4)
    ap.add_argument("--retry-limits", action="store_true", help="retry cells that stopped on a quota/rate limit (resume after the reset)")
    ap.add_argument("--recap", action="store_true", help="call again the Bedrock cells that ran out of an output cap lower than the model's documented maximum (deviation 38)")
    a = ap.parse_args()
    if not a.phase.strip(): ap.error("--phase must not be empty")
    global RETRY_LIMITS, RECAP; RETRY_LIMITS = a.retry_limits; RECAP = a.recap
    cfgs = [c.strip() for c in a.configs.split(",") if c.strip()]
    if not cfgs: ap.error("--configs must name at least one config")
    unknown = [c for c in cfgs if c not in CONFIGS]
    if unknown: ap.error(f"unknown config(s): {', '.join(unknown)}")
    if len(set(cfgs)) != len(cfgs): ap.error("duplicate configs would call the same cells twice")
    problems_arg = a.problems.strip()
    pids = {"all": problems.MAIN, "hard": problems.HARD}.get(problems_arg)
    if pids is None:
        pids = [p.strip() for p in problems_arg.split(",") if p.strip()]
        if not pids: ap.error("--problems must name at least one problem")
        unknown_p = [p for p in pids if p not in problems.IDS]
        if unknown_p: ap.error(f"unknown problem(s): {', '.join(unknown_p)}")
        if len(set(pids)) != len(pids): ap.error("duplicate problems would call the same cells twice")
    try:
        reps = parse_reps(a.repeats)
    except ValueError as exc:
        ap.error(str(exc))
    # lanes > 4 only records calls in flight across several one-config processes (deviation 35); one process still runs at most 4 threads
    if a.lanes < 1 or (a.lanes > 4 and len(cfgs) != 1):
        ap.error("--lanes must be 1..4, or above 4 only with one config (timing hygiene)")

    def lane(cfg):  # one config per lane; calls inside a lane are sequential
        for rep in reps:
            for pid in pids:
                msg = one(cfg, pid, rep, a.phase, a.lanes)
                print(f"[{a.phase}] {cfg} {pid} r{rep}: {msg}", flush=True)
                if msg.startswith(("refused", "stopped")): return
    with ThreadPoolExecutor(a.lanes) as ex:
        list(ex.map(lane, cfgs))
    print(f"Known Claude CLI cost across all cache dirs: ${claude_spend():.4f}")


if __name__ == "__main__":
    main()
