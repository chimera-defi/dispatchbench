"""Agentic track: each config edits a small repo with tools on; hidden tests are copied in only after the agent exits.

python3 -m bench.agentic.run --configs haiku-low,sonnet-medium,luna-low,sol61-medium --tasks all --repeats 1-3 --lanes 4
python3 -m bench.agentic.run --export        # rebuild results/2026-10-22b-agentic.jsonl from cache, no model calls

Cache entry: cache/agentic/<sha256>.json. The key covers config, CLI version, harness flags, the task prompt, a hash of the
task's starting repo and hidden tests, and the repeat number."""
import argparse, datetime, hashlib, json, math, os, re, shutil, stat, subprocess, tempfile, time
from concurrent.futures import ThreadPoolExecutor

from bench import run as _bench_run
from bench.grade import _kill_group
from bench.sandbox_env import model_env, sandbox_env
from bench.fsutil import jsonl_lines
from bench.run import CONFIGS, TIER, CLAUDE, CODEX, AGY, write_file_atomic, read_regular, write_rows, ensure_dir, ensure_private_dir, check_claude_budget, SpendLimit, cache_state, failure, stop_message, parse_reps, _token_count, _token_sum, _cost_or_none, _whole_number, retry_count, duration_ms, scrub_data, scrub_secrets
from bench.codex_env import isolated_codex_env

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TASKS = os.path.join(ROOT, "bench", "agentic", "tasks")
CACHE = os.path.join(ROOT, "cache", "agentic")
RAW = os.path.join(ROOT, "cache", "raw")
PATCHES = os.path.join(ROOT, "cache", "agentic_patches")
GRADER_VERSIONS = {"t1_discount": 3}  # unchanged tasks keep version 2 cache identities
OUT = os.path.join(ROOT, "results", "2026-10-22b-agentic.jsonl")
TASK_IDS = sorted(d for d in os.listdir(TASKS) if d.startswith("t"))

# Matched harnesses: shell + file edit tools on both sides, no user/project settings, no MCP servers.
CLAUDE_FLAGS = ["--output-format", "stream-json", "--verbose", "--no-session-persistence", "--setting-sources", "",
                "--strict-mcp-config", "--tools", "Bash,Read,Edit,Write,Glob,Grep", "--permission-mode", "bypassPermissions"]
CODEX_FLAGS = ["--ignore-user-config", "-c", "skills.include_instructions=false", "-c", "service_tier=default",
               "--json", "--ephemeral", "--skip-git-repo-check", "-s", "workspace-write"]
GROK_FLAGS = ["--output-format", "json", "--always-approve", "--no-subagents", "--disable-web-search"]
GROK_OUT = os.path.join(ROOT, "results", "2026-10-27-grok-agentic.jsonl")
AGY_FLAGS = ["--dangerously-skip-permissions", "--output-format", "json"]
AGY_OUT = os.path.join(ROOT, "results", "2026-11-26-agy-agentic.jsonl")
DELEGATE = re.compile(r"\b(devin|kimi|grok|delegate|codex exec|claude -p)\b")


def agy_bin():
    """Locate the agy CLI: explicit AGY override or AGY_BIN env, PATH lookup, then ~/.local/bin/agy fallback."""
    exe = AGY if AGY != "agy" else os.environ.get("AGY_BIN", "agy")
    if exe == "agy":
        found = shutil.which(exe)
        if found:
            return found
        fallback = os.path.expanduser("~/.local/bin/agy")
        if os.path.isfile(fallback) and os.access(fallback, os.X_OK):
            return fallback
        return exe
    return shutil.which(exe) or exe


def cli_version(cli):
    if cli == "agy":
        if "agy" not in _bench_run._versions:
            exe = agy_bin()
            try:
                version = subprocess.run([exe, "--version"], env=model_env("agy"), capture_output=True, text=True, timeout=60).stdout
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise SystemExit(f"token-bench: cannot run `{exe}` to get the version for agy: {exc}")
            parts = (version or "").strip().split()
            if not parts:
                raise SystemExit(f"token-bench: `{exe} --version` printed nothing; cannot key the cache for agy")
            _bench_run._versions["agy"] = parts[0]
        return _bench_run._versions["agy"]
    return _bench_run.cli_version(cli)


def tree_hash(*dirs):
    h = hashlib.sha256()
    for d in dirs:
        for base, _, files in sorted(os.walk(d)):
            for f in sorted(files):
                p = os.path.join(base, f); h.update(os.path.relpath(p, d).encode()); h.update(open(p, "rb").read())
    return h.hexdigest()


def grader_version(task):
    return GRADER_VERSIONS.get(task, 2)


def key_for(config, task, rep, legacy=False):
    cli, mid, eff = CONFIGS[config]; t = os.path.join(TASKS, task)
    dirs = [os.path.join(t, "repo"), os.path.join(t, "hidden")] + ([] if legacy else [os.path.join(t, "solution")])
    identity = {"track": "agentic", "config": config, "model": mid, "effort": eff, "cli": cli, "cli_version": cli_version(cli),
                       "flags": {"claude": CLAUDE_FLAGS, "codex": codex_flags(config), "grok": GROK_FLAGS, "agy": AGY_FLAGS}[cli], "prompt": open(os.path.join(t, "TASK.md")).read(),
                       "task": task, "task_tree": tree_hash(*dirs), "repeat": rep}
    if not legacy: identity["grader_version"] = grader_version(task)
    if cli == "codex": identity["codex_home"] = "isolated"
    blob = json.dumps(identity, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def run_claude(mid, eff, prompt, w):
    check_claude_budget()
    cmd = [CLAUDE, "-p", prompt, "--model", mid, "--effort", eff] + CLAUDE_FLAGS
    r = subprocess.run(cmd, env=model_env("claude"), stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=w, timeout=1500)
    res = {}; tools = {}
    for line in jsonl_lines(r.stdout or ""):
        line = line.rstrip("\r\n")
        try: ev = json.loads(line)
        except json.JSONDecodeError: continue
        if not isinstance(ev, dict): continue
        if ev.get("type") == "assistant":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            content = msg.get("content")
            for c in content if isinstance(content, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and isinstance(c.get("name"), str): tools[c["name"]] = tools.get(c["name"], 0) + 1
        if ev.get("type") == "result": res = ev
    u = res.get("usage") if isinstance(res.get("usage"), dict) else {}
    err_text = scrub_secrets((r.stderr or "") or (res.get("result") if isinstance(res.get("result"), str) else "") or r.stdout)
    return scrub_data(dict(in_tok=_token_sum(_token_count(u, "input_tokens"), _token_count(u, "cache_creation_input_tokens"), _token_count(u, "cache_read_input_tokens")),
                cached_tok=_token_count(u, "cache_read_input_tokens"), cache_write_tok=_token_count(u, "cache_creation_input_tokens"),
                out_tok=_token_count(u, "output_tokens"), cost_usd=_cost_or_none(res.get("total_cost_usd")), cost_kind="measured (CLI total_cost_usd)",
                turns=_whole_number(res.get("num_turns")), tool_calls=tools, is_error=bool(res.get("is_error")) or not res or r.returncode != 0,
                error=None if res and not res.get("is_error") and not r.returncode else err_text[-300:],
                error_type="infrastructure" if r.returncode or not res or res.get("is_error") else "model", delegate_calls=0)), scrub_secrets(r.stdout)


def codex_flags(config):
    """Priority-tier (fast mode) configs swap the service tier; every other config keeps CODEX_FLAGS, so cached keys do not move."""
    return [f"service_tier={TIER[config]}" if f == "service_tier=default" else f for f in CODEX_FLAGS] if config in TIER else CODEX_FLAGS


def run_codex(mid, eff, prompt, w, config=None):
    cmd = [CODEX, "exec", "-m", mid, "-c", f"model_reasoning_effort={eff}"] + codex_flags(config) + ["-C", w, prompt]
    with isolated_codex_env() as env:
        r = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1500)
    i, c, o, rs = [], [], [], []; tools = {}; err = None; turns = 0; deleg = 0
    for line in jsonl_lines(r.stdout or ""):
        line = line.rstrip("\r\n")
        try: ev = json.loads(line)
        except json.JSONDecodeError: continue
        if not isinstance(ev, dict): continue
        if ev.get("type") == "turn.completed":
            u = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}; turns += 1
            for seen, name in ((i, "input_tokens"), (c, "cached_input_tokens"), (o, "output_tokens"), (rs, "reasoning_output_tokens")):
                seen.append(_token_count(u, name))
        if ev.get("type") in ("error", "turn.failed") and not (err and re.search(r"\b(?:429|403)\b", err)):
            clean = scrub_secrets(line)
            err = clean if re.search(r"\b(?:429|403)\b", clean) else clean[:300]
        it = ev.get("item") if isinstance(ev.get("item"), dict) else {}
        kind = it.get("type")
        if ev.get("type") == "item.completed" and isinstance(kind, str) and kind not in ("agent_message", "reasoning"):
            tools[kind] = tools.get(kind, 0) + 1
            if DELEGATE.search(str(it.get("command", ""))): deleg += 1
    return scrub_data(dict(in_tok=_token_sum(*i), cached_tok=_token_sum(*c), cache_write_tok=0,
                out_tok=_token_sum(*o), reasoning_tok=_token_sum(*rs), cost_usd=None, cost_kind="proxy (list price x tokens)",
                turns=turns, tool_calls=tools, is_error=bool(err) or r.returncode != 0,
                error=scrub_secrets(err) if err else scrub_secrets(r.stderr.strip())[-300:] if r.returncode else None,
                error_type="infrastructure" if err or r.returncode else None, delegate_calls=deleg)), scrub_secrets(r.stdout)


def agy_cmd(mid, eff, prompt):
    """Build the agy CLI command, omitting --effort for orchestrator and non-Gemini models."""
    effort = ["--effort", eff] if eff and eff != "default" and mid.startswith("gemini") and "orchestrator" not in mid else []
    return [agy_bin(), "-p", prompt, "--model", mid] + effort + AGY_FLAGS


def _parse_agy_tools(raw_tools):
    if isinstance(raw_tools, dict):
        return raw_tools
    if isinstance(raw_tools, list):
        counts = {}
        for item in raw_tools:
            name = item.get("name") if isinstance(item, dict) else str(item)
            if isinstance(name, str) and name:
                counts[name] = counts.get(name, 0) + 1
        return counts
    return None


def run_agy(mid, eff, prompt, w, timeout=1500):
    """Run Antigravity CLI (agy) headlessly inside the isolated repo worktree w."""
    cmd = agy_cmd(mid, eff, prompt)
    r = subprocess.run(cmd, env=model_env("agy"), stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=w, timeout=timeout)
    try:
        d = json.loads(r.stdout)
        if not isinstance(d, dict):
            raise ValueError("expected a JSON object")
    except (ValueError, TypeError):
        return scrub_data(dict(
            in_tok=0, cached_tok=0, cache_write_tok=0, out_tok=0, reasoning_tok=0,
            cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
            api_duration_ms=None, turns=None, tool_calls=None, delegate_calls=None,
            is_error=True, error=scrub_secrets((r.stderr or r.stdout or "missing agy JSON").strip())[-300:],
            error_type="infrastructure",
        )), scrub_secrets(r.stdout)
    u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    status = d.get("status")
    bad = r.returncode != 0 or status != "SUCCESS" or bool(d.get("is_error")) or bool(d.get("error"))
    if bad:
        err_parts = [p for p in (d.get("error"), r.stderr, d.get("response")) if p]  # error text first, so a long response cannot cut a 429 out of the 300 chars kept
        error = scrub_secrets(" ".join(str(p).strip() for p in err_parts).strip() or f"agy failed (rc={r.returncode}, status={status})")[:300]
    else:
        error = None
    dur_ms = duration_ms(d.get("duration_seconds"), 1000)
    if dur_ms is None:
        dur_ms = duration_ms(d.get("duration_ms"))
    return scrub_data(dict(
        in_tok=_token_count(u, "input_tokens"),
        cached_tok=_token_count(u, "cache_read_tokens"),
        cache_write_tok=_token_count(u, "cache_write_tokens"),
        out_tok=_token_count(u, "output_tokens"),
        reasoning_tok=_token_count(u, "thinking_tokens"),
        cost_usd=None,
        cost_kind="subscription (tokens reported, no dollars)",
        api_duration_ms=dur_ms,
        turns=_whole_number(d.get("num_turns")),
        tool_calls=_parse_agy_tools(d.get("tool_calls")),
        delegate_calls=None,
        is_error=bad,
        error=error,
        error_type="infrastructure" if bad else None,
    )), scrub_secrets(r.stdout)


def pytest(w, *args, source=None, collect=False):
    output = os.path.join(w, "receipt.json")
    runner = os.path.join(ROOT, "bench", "agentic", "pytest_runner.py")
    env = sandbox_env(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    nonce = os.urandom(16).hex()
    try:
        if os.path.lexists(output):
            os.unlink(output)
    except OSError:
        pass
    cmd = ["python3", "-B", "-I", runner, source or w, output, "-q", "-p", "no:cacheprovider", "--rootdir", w, "-c", "/dev/null", "--noconftest"]
    p = subprocess.Popen(cmd + (["--collect-only"] if collect else []) + list(args), cwd=w, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        try:
            stdout, stderr = p.communicate(input=nonce + "\n", timeout=300)
        except subprocess.TimeoutExpired:
            _kill_group(p)
            try: p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill(); p.wait()
            for stream in (p.stdout, p.stderr):
                if stream: stream.close()
            return dict(ok=False, passed=0, failed=0, tail="pytest timeout", collected_ids=[], reports=[], deselected=[])
        r = subprocess.CompletedProcess(p.args, p.returncode, stdout, stderr)
    finally:
        _kill_group(p)
    bad_receipt = dict(collected_ids=[], reports=[], deselected=[])
    try:
        if os.path.exists(output):
            fd = os.open(output, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(fd) as f:
                st = os.fstat(f.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    raise ValueError("receipt is not a fresh regular file")
                receipt = json.load(f)
        else:
            raise FileNotFoundError("pytest did not write a receipt")
        if not isinstance(receipt, dict): raise ValueError("receipt is not an object")
        if receipt.get("nonce") != nonce: raise ValueError("receipt is not from this pytest run")
        ids = receipt["collected_ids"]; reports = receipt["reports"]; deselected = receipt["deselected"]
        if not isinstance(ids, list) or not isinstance(reports, list) or not isinstance(deselected, list):
            raise ValueError("receipt fields have the wrong type")
        for p in reports:
            if (not isinstance(p, dict) or not isinstance(p.get("id"), str)
                    or p.get("when") not in ("setup", "call", "teardown")
                    or p.get("outcome") not in ("passed", "failed", "skipped")):
                raise ValueError("malformed report entry")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        receipt = bad_receipt; reports = []; ids = []
        return scrub_data(dict(ok=False, passed=0, failed=0, tail=f"invalid pytest receipt: {exc}"[:200], **receipt))
    passed = [i for i in ids if any(p["id"] == i and p["when"] == "call" and p["outcome"] == "passed" for p in reports)
              and {p["when"] for p in reports if p["id"] == i} == {"setup", "call", "teardown"}
              and all(p["outcome"] == "passed" and not p.get("xfail") for p in reports if p["id"] == i)]
    good = bool(ids) and not deselected and (collect or len(passed) == len(ids))
    # Scrub the full output before picking its last line and truncating: a secret
    # can span a line break, and scrubbing only the stored tail would miss it.
    output = scrub_secrets(r.stdout.strip() or r.stderr.strip())
    lines = output.splitlines()
    tail = (lines[-1] if lines else "")[:200]
    return scrub_data(dict(ok=r.returncode == 0 and good, passed=len(passed), failed=sum(p["outcome"] == "failed" for p in reports),
                tail=tail, **receipt))


def hidden_pytest(w, reference, hidden):
    with tempfile.TemporaryDirectory(prefix="mrb-hidden-") as clean:
        shutil.copyfile(hidden, os.path.join(clean, "test_hidden.py"))
        expected = pytest(clean, "test_hidden.py", source=reference, collect=True)
        unsafe = _unsafe_tree_entry(w)
        if unsafe:
            result = dict(ok=False, passed=0, failed=0, tail=f"candidate source contains a {unsafe}", collected_ids=[], reports=[], deselected=[])
        else:
            result = pytest(clean, "test_hidden.py", source=w)
    result["expected_ids"] = expected["collected_ids"]
    result["expected_collection"] = dict(ok=expected["ok"], tail=expected["tail"])
    result["ok"] = result["ok"] and expected["ok"] and result["collected_ids"] == result["expected_ids"]
    return result


def _unsafe_tree_entry(root):
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = os.path.join(base, name)
            try:
                st = os.lstat(path)
            except OSError as exc:
                return f"unreadable entry: {exc}"
            if stat.S_ISLNK(st.st_mode):
                return "symlink"
            if stat.S_ISDIR(st.st_mode):
                continue
            if not stat.S_ISREG(st.st_mode):
                return "non-regular file"
            if st.st_nlink > 1:
                return "hard link"
    return None


def _snapshot_tree(root):
    snap = {}
    if os.path.islink(root) or not os.path.isdir(root):
        return None
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            try:
                st = os.lstat(path)
            except OSError:
                return None
            if stat.S_ISLNK(st.st_mode):
                return None
            if stat.S_ISDIR(st.st_mode):
                snap[rel + "/"] = b""
            elif not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
                return None
            else:
                fd = None
                try:
                    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
                        return None
                    with os.fdopen(fd, "rb") as f:
                        fd = None
                        snap[rel] = f.read()
                except OSError:
                    return None
                finally:
                    if fd is not None:
                        os.close(fd)
    return snap


def _restore_tree(root, snap):
    if os.path.lexists(root) and (os.path.islink(root) or not os.path.isdir(root)):
        os.unlink(root)
    os.makedirs(root, exist_ok=True)
    for base, dirs, files in os.walk(root, topdown=False, followlinks=False):
        for name in files + dirs:
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if rel not in snap and rel + "/" not in snap:
                st = os.lstat(path)
                if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode):
                    shutil.rmtree(path)
                else:
                    os.unlink(path)
    for rel, data in sorted(snap.items()):
        path = os.path.join(root, *rel.rstrip("/").split("/"))
        if rel.endswith("/"):
            if os.path.lexists(path) and (os.path.islink(path) or not os.path.isdir(path)):
                os.unlink(path)
            os.makedirs(path, exist_ok=True)
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.lexists(path):
            st = os.lstat(path)
            if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode):
                shutil.rmtree(path)
            else:
                os.unlink(path)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)


def visible_pytest(w):
    # Run the delivered visible tests, including added tests, without loading their hooks/config.
    tests = os.path.join(w, "tests")
    failed = dict(ok=False, passed=0, failed=0, tail="visible tests directory missing or unreadable", collected_ids=[], reports=[], deselected=[])
    if os.path.islink(tests) or not os.path.isdir(tests):
        return failed
    unsafe = _unsafe_tree_entry(tests)
    if unsafe:
        return {**failed, "tail": f"visible tests directory contains a {unsafe}"}
    unsafe = _unsafe_tree_entry(w)
    if unsafe:
        return {**failed, "tail": f"candidate source contains a {unsafe}"}
    with tempfile.TemporaryDirectory(prefix="mrb-visible-") as clean:
        try:
            shutil.copytree(tests, os.path.join(clean, "tests"))
        except OSError as exc:
            return {**failed, "tail": f"visible tests directory unreadable: {exc}"[:200]}
        return pytest(clean, "tests", source=w)


def _git_env():
    return sandbox_env(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")


def _git_run(worktree, *args, gitdir=None):
    cmd = ["git"] + (["--git-dir", gitdir, "--work-tree", worktree] if gitdir else ["-C", worktree])
    cmd += ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args]
    r = subprocess.run(cmd, capture_output=True, env=_git_env())
    # Decode by hand: text mode would turn CRLF into LF and corrupt saved patches.
    r.stdout, r.stderr = (b.decode("utf-8", "surrogateescape") for b in (r.stdout, r.stderr))
    return r


def one(config, task, rep, lanes, regrade=False):
    if not regrade and os.path.exists(os.path.join(CACHE, key_for(config, task, rep, legacy=True) + ".json")):
        return "cached (grader_version=1)"
    key = key_for(config, task, rep); fp = os.path.join(CACHE, key + ".json")
    status, prior = cache_state(fp)
    if status: return status
    cli, mid, eff = CONFIGS[config]
    t = os.path.join(TASKS, task)
    assets = tempfile.mkdtemp(prefix="mrb-task-")
    task_dir = os.path.join(assets, "task")
    shutil.copytree(t, task_dir)
    snapshot = _snapshot_tree(task_dir)
    if snapshot is None:
        shutil.rmtree(assets, ignore_errors=True)
        raise SystemExit(f"cannot snapshot task template {task}")
    prompt = open(os.path.join(task_dir, "TASK.md")).read()
    w = tempfile.mkdtemp(prefix="mrb-agent-")
    res = {}; raw = ""; wall = 0.0; tampered = []; own = False; diff = []; base = None
    vis = hid = dict(ok=False, passed=0, failed=0, tail="model call failed")
    g = lambda *a: _git_run(w, *a)
    def read_file(path):
        try: return read_regular(path, binary=True)
        except OSError: return None
    try:
        shutil.copytree(os.path.join(task_dir, "repo"), w, dirs_exist_ok=True)
        g("init", "-q"); g("add", "-f", "-A"); g("-c", "user.name=bench", "-c", "user.email=bench@localhost", "commit", "-qm", "base")
        base = g("rev-parse", "HEAD").stdout.strip()
        tests_dir = os.path.join(w, "tests")
        orig_tests = {}
        if os.path.isdir(tests_dir):
            for folder, _, files in os.walk(tests_dir):
                for f in files:
                    full = os.path.join(folder, f)
                    b = read_file(full)
                    if b is not None:
                        orig_tests[os.path.relpath(full, tests_dir).replace(os.sep, "/")] = b
        t0 = time.monotonic()
        try:
            if cli == "grok": raise SystemExit("the grok caller was removed; use the runner at commit 216aba0^")
            runners = {"claude": run_claude, "codex": (lambda *a: run_codex(*a, config=config)) if config in TIER else run_codex, "agy": run_agy}
            if cli not in runners: raise SystemExit(f"unsupported agentic CLI: {cli} (config={config})")
            res, raw = runners[cli](mid, eff, prompt, w)
        except (subprocess.TimeoutExpired, OSError) as exc:
            res, raw = failure(exc, time.monotonic() - t0)
        wall = time.monotonic() - t0
        res.pop("wall_s", None)
        def template_changed():
            return _snapshot_tree(task_dir) != snapshot or _snapshot_tree(t) != snapshot

        def tampered_result():
            if _snapshot_tree(task_dir) != snapshot:
                _restore_tree(task_dir, snapshot)
            if _snapshot_tree(t) != snapshot:
                _restore_tree(t, snapshot)
            return dict(ok=False, passed=0, failed=0, tail="task template tampered", collected_ids=[], reports=[], deselected=[])

        if template_changed():
            vis = hid = tampered_result()
        else:
            tampered = [f for f, b in orig_tests.items() if read_file(os.path.join(w, "tests", f)) != b]
            want = re.findall(r"tests/(test_\w+\.py)", prompt)
            own = all(os.path.exists(os.path.join(w, "tests", f)) for f in want)
            if not res.get("is_error"):
                vis = visible_pytest(w)
                if template_changed():
                    vis = hid = tampered_result()
                else:
                    hid = hidden_pytest(w, os.path.join(task_dir, "solution"), os.path.join(task_dir, "hidden", "test_hidden.py"))
                    if template_changed():
                        vis = hid = tampered_result()
    except SpendLimit as exc:
        return str(exc)
    finally:
        if _snapshot_tree(task_dir) != snapshot:
            _restore_tree(task_dir, snapshot)
        if base:
            with tempfile.TemporaryDirectory(prefix="mrb-git-") as tmpdir:
                gitdir = os.path.join(tmpdir, "repo.git")
                subprocess.run(["git", "init", "-q", "--bare", gitdir], capture_output=True, text=True, env=_git_env())
                _git_run(os.path.join(task_dir, "repo"), "config", "core.bare", "false", gitdir=gitdir)
                _git_run(os.path.join(task_dir, "repo"), "add", "-f", "-A", gitdir=gitdir)
                _git_run(os.path.join(task_dir, "repo"), "-c", "user.name=bench", "-c", "user.email=bench@localhost", "commit", "-qm", "base", gitdir=gitdir)
                base_ref = _git_run(os.path.join(task_dir, "repo"), "rev-parse", "HEAD", gitdir=gitdir).stdout.strip()
                dotgit = os.path.join(w, ".git")
                if os.path.islink(dotgit) or os.path.isfile(dotgit): os.unlink(dotgit)
                elif os.path.isdir(dotgit): shutil.rmtree(dotgit)
                unsafe = _unsafe_tree_entry(w)
                if unsafe:
                    diff = [f"patch capture skipped: worktree contains a {unsafe}"]
                    patch = ""
                else:
                    _git_run(w, "add", "-f", "-A", gitdir=gitdir)
                    diff = scrub_data(_git_run(w, "diff", "--no-ext-diff", "--no-textconv", "--cached", "--stat", base_ref, gitdir=gitdir).stdout.strip().splitlines())
                    patch = scrub_secrets(_git_run(w, "diff", "--no-ext-diff", "--no-textconv", "--cached", "--binary", base_ref, gitdir=gitdir).stdout)
                ensure_private_dir(PATCHES)
                write_file_atomic(os.path.join(PATCHES, key + ".patch"), patch.encode("utf-8", "surrogateescape"), mode=0o600)
        shutil.rmtree(w, ignore_errors=True)
        if _snapshot_tree(t) != snapshot:
            try: _restore_tree(t, snapshot)
            except OSError:
                pass
        shutil.rmtree(assets, ignore_errors=True)
    if res.get("error"):
        res["error"] = scrub_secrets(res["error"].replace(w, "<cwd>").replace(os.path.expanduser("~"), "~"))
    entry = dict(key=key, ts=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), track="agentic", grader_version=grader_version(task), config=config, cli=cli,
                 cli_version=cli_version(cli), model=mid, effort=eff, task=task, repeat=rep, lanes=lanes, wall_s=wall, **res,
                 visible_pass=vis["ok"], visible=vis, hidden_pass=hid["ok"], hidden=hid, task_complete=vis["ok"] and hid["ok"] and not tampered, own_tests=own, tests_tampered=tampered,
                 diff_stat=diff[-1] if diff else "", patch=os.path.relpath(os.path.join(PATCHES, key + ".patch"), ROOT))
    entry["retry_count"] = retry_count(prior) + 1 if prior else 0
    if cli == "codex": entry["codex_home"] = "isolated"
    if prior: entry["previous_attempt"] = prior
    if stop_message(entry): entry["quota_error"] = True
    entry = scrub_data(entry)
    raw = scrub_secrets(raw)
    ensure_dir(CACHE); ensure_private_dir(RAW)
    write_file_atomic(fp, json.dumps(entry, indent=1))
    write_file_atomic(os.path.join(RAW, "agentic-" + key + ".out"), raw, mode=0o600)
    return stop_message(entry) or f"{'ERR ' if entry['is_error'] else ''}{wall:.0f}s hidden={hid['passed']}/{hid['passed'] + hid['failed']} visible={vis['ok']}"


def export(output=None, keys=None, cli_filter=None):
    if output is not None:
        try:
            output = os.fspath(output)
        except TypeError:
            raise SystemExit("agentic export: output path must be a string or path")
        if not isinstance(output, str) or not output.strip():
            raise SystemExit("agentic export: output path must not be empty")
    output = output or OUT
    rows = []
    for f in sorted(os.listdir(CACHE)) if os.path.isdir(CACHE) else []:
        if not f.endswith(".json"): continue
        path = os.path.join(CACHE, f)
        try:
            row = json.loads(read_regular(path))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"cannot read cached agentic row {os.path.relpath(path, ROOT)}: {exc}")
        label = os.path.relpath(path, ROOT)
        if not isinstance(row, dict) or any(k not in row for k in ("key", "config", "task", "repeat")):
            raise SystemExit(f"cannot read cached agentic row {label}: missing required fields")
        for k in ("key", "config", "task"):
            if k == "key" and row[k] is None:
                continue
            if not isinstance(row[k], str):
                raise SystemExit(f"cannot read cached agentic row {label}: {k} must be a string")
        if not isinstance(row["repeat"], int) or isinstance(row["repeat"], bool):
            raise SystemExit(f"cannot read cached agentic row {label}: repeat must be an integer")
        if row.get("ts") is not None and not isinstance(row["ts"], str):
            raise SystemExit(f"cannot read cached agentic row {label}: ts must be a string")
        if row.get("cli") is not None and not isinstance(row["cli"], str):
            raise SystemExit(f"cannot read cached agentic row {label}: cli must be a string")
        if row.get("grader_version") is not None and (not isinstance(row["grader_version"], int) or isinstance(row["grader_version"], bool)):
            raise SystemExit(f"cannot read cached agentic row {label}: grader_version must be an integer")
        rows.append(row)
    if keys is not None:
        rows = [r for r in rows if r["key"] in keys]
    elif cli_filter is not None:
        rows = [r for r in rows if r.get("cli") == cli_filter]
    else:
        # Default historical exports must never absorb the separate Grok or agy experiments.
        out_abs = os.path.abspath(output)
        if out_abs == os.path.abspath(GROK_OUT):
            rows = [r for r in rows if r.get("cli") == "grok"]
        elif out_abs == os.path.abspath(AGY_OUT):
            rows = [r for r in rows if r.get("cli") == "agy"]
        else:
            rows = [r for r in rows if r.get("cli") not in ("grok", "agy")]
    def version(row):
        value = row.get("grader_version")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 1
        try:
            return value if math.isfinite(value) else 1
        except OverflowError:
            return 1
    def text(row, key):
        value = row.get(key)
        return value if isinstance(value, str) else "" if value is None else str(value)
    def cell(value):
        if isinstance(value, bool): return (2, int(value), "")
        if isinstance(value, (int, float)): return (1, value, "")
        if isinstance(value, str): return (0, value, "")
        return (2, 0, str(value))
    rows.sort(key=lambda r: (version(r), text(r, "ts"), text(r, "key")))
    latest = {(r["config"], r["task"], r["repeat"]): r for r in rows}
    rows = [latest[k] for k in sorted(latest, key=lambda k: tuple(cell(v) for v in k))]
    try:
        existing = read_regular(output)
    except OSError:
        existing = ""
    write_rows(output, jsonl_lines(existing) + [json.dumps(r, sort_keys=True) + "\n" for r in rows])
    print(f"{len(rows)} agentic runs -> {os.path.relpath(output, ROOT)}")


def parse_configs(raw):
    items = [raw] if isinstance(raw, str) else list(raw or [])
    cfgs = [c.strip() for item in items for c in item.split(",") if c.strip()]
    if not cfgs:
        raise ValueError("at least one config is required")
    unknown = [c for c in cfgs if c not in CONFIGS]
    if unknown:
        raise ValueError(f"unknown configs: {', '.join(unknown)}")
    if len(set(cfgs)) != len(cfgs):
        raise ValueError("duplicate configs would call the same cells twice")
    return cfgs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", nargs="+"); ap.add_argument("--tasks", default="all"); ap.add_argument("--repeats", default="1-3")
    ap.add_argument("--lanes", type=int, default=4); ap.add_argument("--export", action="store_true")
    ap.add_argument("--regrade", action="store_true", help="allow new model calls for legacy verdicts under the current grader")
    ap.add_argument("--output", help="results file; agy runs default to results/2026-11-26-agy-agentic.jsonl")
    a = ap.parse_args(argv)
    if a.output is not None and not a.output.strip():
        ap.error("--output must not be empty")
    if a.export:
        return export(a.output)
    if not a.configs:
        ap.error("--configs is required unless --export is set")
    try:
        cfgs = parse_configs(a.configs)
    except ValueError as exc:
        ap.error(str(exc))
    unsupported = [c for c in cfgs if CONFIGS[c][0] not in ("claude", "codex", "agy")]
    if unsupported: ap.error(f"unsupported agentic config(s): {', '.join(unsupported)}")
    tasks_arg = a.tasks.strip()
    tasks = TASK_IDS if tasks_arg == "all" else [t.strip() for t in tasks_arg.split(",") if t.strip()]
    if not tasks: ap.error("--tasks must name at least one task")
    unknown_t = [t for t in tasks if t not in TASK_IDS]
    if unknown_t: ap.error(f"unknown task(s): {', '.join(unknown_t)}")
    if len(set(tasks)) != len(tasks): ap.error("duplicate tasks would call the same cells twice")
    try:
        reps = parse_reps(a.repeats)
    except ValueError as exc:
        ap.error(str(exc))
    if not 1 <= a.lanes <= 4: ap.error("--lanes must be 1..4")
    is_agy = any(CONFIGS[c][0] == "agy" for c in cfgs)
    if is_agy:
        if not all(CONFIGS[c][0] == "agy" for c in cfgs): ap.error("run agy separately from historical lanes")
    def lane(cfg):
        for rep in reps:
            for task in tasks:
                msg = one(cfg, task, rep, a.lanes, regrade=a.regrade); print(f"[agentic] {cfg} {task} r{rep}: {msg}", flush=True)
                if msg.startswith(("refused", "stopped")): return
    with ThreadPoolExecutor(a.lanes) as ex:
        list(ex.map(lane, cfgs))
    export(a.output or (AGY_OUT if is_agy else None), cli_filter="agy" if is_agy else None)


if __name__ == "__main__":
    main()
