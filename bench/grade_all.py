"""Grade every cached completion serially and write results/<run>-function.jsonl. No model calls.

Grades are cached in cache/grades by (problem file hash, code hash), so a rebuild only grades what changed."""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile

from bench import problems
from bench.fsutil import jsonl_lines, read_regular
from bench.sandbox_env import sandbox_env
from bench.run import CALLS, ROOT, ensure_private_dir, write_file_atomic, write_rows, scrub_data, scrub_secrets

GRADES = os.path.join(ROOT, "cache", "grades")
OUT = os.path.join(ROOT, "results", "2026-10-22b-function.jsonl")
FIELDS = ["ts", "phase", "config", "cli", "cli_version", "model", "effort", "problem", "repeat", "lanes", "wall_s", "api_duration_ms",
          "in_tok", "cached_tok", "cache_write_tok", "out_tok", "reasoning_tok", "cost_usd", "cost_kind", "tool_items", "is_error", "error", "key", "prompt_sha", "codex_home"]


_SURROGATES = re.compile("[\ud800-\udfff]")


def _clean_surrogates(text):
    return _SURROGATES.sub("\ufffd", text) if isinstance(text, str) else text


def grade_text(pid, code):
    # Keep the hash-pinned grader sources unchanged. Its sandbox gets a minimal
    # environment with no credentials or host service configuration.
    code = _clean_surrogates(code)
    with tempfile.TemporaryDirectory(prefix="grade-input-") as d:
        src = os.path.join(d, "candidate.py")
        with open(src, "w") as f: f.write(code)
        try:
            result = subprocess.run([sys.executable, "-m", "bench.grade", pid, src], cwd=ROOT, env=sandbox_env(),
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or "").strip()[-300:]
            raise SystemExit(f"bench.grade failed for {pid} (rc={exc.returncode})" + (f": {detail}" if detail else ""))
        except OSError as exc:
            raise SystemExit(f"cannot run bench.grade for {pid}: {exc}")
    try:
        g = json.loads(result.stdout)
    except ValueError as exc:
        raise SystemExit(f"bench.grade returned invalid JSON for {pid}: {exc}")
    if isinstance(g, dict) and isinstance(g.get("detail"), str):
        g["detail"] = scrub_secrets(g["detail"])[:300]
    return g


OPEN_FENCE = re.compile(r"(?m)^[ \t]{0,3}(`{3,}|~{3,})([^\r\n]*)\r?\n")


def fences(text):
    """Yield (info, body) for each complete fenced block in order, closing only at a line-start fence."""
    if not isinstance(text, str): return
    pos = 0
    while True:
        opening = OPEN_FENCE.search(text, pos)
        if not opening: return
        marker = opening.group(1)
        if marker[0] == "`" and "`" in opening.group(2):
            pos = opening.end()
            continue
        close = re.compile(r"(?m)^[ \t]{0,3}" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*(?:\r?\n|$)")
        closing = close.search(text, opening.end())
        if not closing: return
        yield opening.group(2), text[opening.end():closing.start()]
        pos = closing.end()


def extract(text):
    if not isinstance(text, str): return ""
    # A python fence may carry a capitalised language, an info string or CRLF endings; anything else stays whole-reply.
    blocks = [body for info, body in fences(text)
              if not info.strip() or re.match(r"(?:python3|python|py)\b", info.strip(), re.I)]
    return _clean_surrogates(blocks[-1] if blocks else text)


# Grades are cached by (problem file, code), not by grader source. If the grader changes, these hashes stop matching
# and cached grades are refused rather than silently reused; regrade with an empty cache/grades/ and update the hashes.
GRADER_SHA = {"grade.py": "cf02eebd46592e5f896c0653a36b15699093be690ba9d0409d1884092005f16c",
              "sandbox_env.py": "9b1b11c88c98f970ed7afd1432617fc3ded19de2e37187deef42555949f34281",
              "sandbox_exec.py": "9e78f6cedbfa34df70b3fe0e00fb99358b3bb6317cfa1eba1f3722bb0ea24ec1"}


def check_grader():
    here = os.path.dirname(os.path.abspath(__file__))
    for f, want in GRADER_SHA.items():
        got = hashlib.sha256(open(os.path.join(here, f), "rb").read()).hexdigest()
        if want and got != want and os.path.isdir(GRADES) and os.listdir(GRADES):
            raise SystemExit(f"bench/{f} changed since cache/grades/ was written: clear cache/grades/ and update GRADER_SHA")


REQUIRED_FIELDS = ("ts", "config", "phase", "repeat", "problem")


def check_row(row, label, required=REQUIRED_FIELDS):
    if not isinstance(row, dict) or any(k not in row for k in required):
        raise SystemExit(f"cannot read cache row {label}: missing required fields")
    for k in ("ts", "config", "problem"):
        if k == "ts" and row[k] is None:
            continue
        if not isinstance(row[k], str):
            raise SystemExit(f"cannot read cache row {label}: {k} must be a string")
    if "phase" in row and not isinstance(row["phase"], str):
        raise SystemExit(f"cannot read cache row {label}: phase must be a string")
    if row["problem"] not in problems.IDS:
        raise SystemExit(f"cannot read cache row {label}: unknown problem {row['problem']!r}")
    if "repeat" in row and (not isinstance(row["repeat"], int) or isinstance(row["repeat"], bool)):
        raise SystemExit(f"cannot read cache row {label}: repeat must be an integer")
    if row.get("error") is not None and not isinstance(row["error"], str):
        raise SystemExit(f"cannot read cache row {label}: error must be a string or null")
    if row.get("prompt_sha") is not None and not isinstance(row["prompt_sha"], str):
        raise SystemExit(f"cannot read cache row {label}: prompt_sha must be a string")
    if row.get("previous_attempt") is not None and not isinstance(row["previous_attempt"], dict):
        raise SystemExit(f"cannot read cache row {label}: previous_attempt must be an object or null")
    limit_fields = ("sonnet_s", "haiku_s", "limit_s", "within_limit")
    if any(k in row for k in limit_fields) and not all(k in row for k in limit_fields):
        raise SystemExit(f"cannot read cache row {label}: limit fields must be all present or all absent")


def _hashable(value):
    try:
        hash(value)
    except TypeError:
        return ("unhashable", repr(value))
    return value


def _call_of(row):
    """Identity of one call: its cache key when it has one, else the recorded instance fields."""
    key = row.get("key") if isinstance(row, dict) else None
    if isinstance(key, str) and key:
        return ("key", key)
    return ("instance", *(_hashable(row.get(k)) for k in ("config", "problem", "repeat", "phase", "ts")))


def _read_existing(path):
    try:
        return read_regular(path)
    except UnicodeDecodeError:
        pass
    except OSError:
        return ""
    try:
        return read_regular(path, binary=True).decode("utf-8", "surrogateescape")
    except OSError:
        return ""


def _recorded(text):
    recorded = set()
    rerun = set()
    for line in jsonl_lines(text):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            if row.get("previous_attempt") is None:
                recorded.add(_call_of(row))
            else:
                rerun.add((_call_of(row), _hashable(row.get("ts"))))
    return recorded, rerun


APPENDIX = os.path.join(ROOT, "results", "appendix")


def _cell_of(row):
    """The cell one call fills: config, phase, problem, repeat and the prompt it drew."""
    return tuple(_hashable(row.get(k)) for k in ("config", "phase", "problem", "repeat", "prompt_sha"))


def appendix_calls():
    """Every call already recorded under results/appendix/, by key and by cell.

    The appendix repeats calls whose graded rows live there (harness_bias.jsonl re-fires whole cells, so a
    re-fired call carries a fresh key and timestamp for the same prompt); regrading them into main history would
    count each call twice, so both identities count as recorded."""
    calls, cells = set(), set()
    if not os.path.isdir(APPENDIX):
        return calls, cells
    for dirpath, _dirs, files in os.walk(APPENDIX):
        for f in sorted(files):
            if not f.endswith(".jsonl"):
                continue
            text = _read_existing(os.path.join(dirpath, f))
            for line in jsonl_lines(text):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict) or row.get("previous_attempt") is not None:
                    continue
                calls.add(_call_of(row))
                if isinstance(row.get("prompt_sha"), str) and row["prompt_sha"]:
                    cells.add(_cell_of(row))
    return calls, cells


def main(entries, output=None):
    if output is not None:
        try:
            output = os.fspath(output)
        except TypeError:
            raise SystemExit("grade_all: output path must be a string or path")
        if not isinstance(output, str) or not output.strip():
            raise SystemExit("grade_all: output path must not be empty")
    check_grader()
    rows = []
    entries = list(entries)
    for i, e in enumerate(entries):
        if isinstance(e, dict):
            fixed = {}
            if e.get("error") is not None and not isinstance(e.get("error"), str):
                fixed["error"] = str(e["error"])
            if e.get("previous_attempt") is not None and not isinstance(e.get("previous_attempt"), dict):
                fixed["previous_attempt"] = None
            if fixed:
                entries[i] = e = {**e, **fixed}
        check_row(e, "entry", required=("ts", "config", "problem"))
    entries = sorted(entries, key=lambda e: (e["ts"] or "", e["config"]))
    output = output or OUT
    existing = _read_existing(output)
    recorded, rerun_recorded = _recorded(existing)
    appendix_calls_seen, appendix_cells = appendix_calls()
    kept = []
    for e in entries:
        if e.get("previous_attempt") is not None and (_call_of(e), e.get("ts")) in rerun_recorded:
            continue
        if e.get("previous_attempt") is None and (_call_of(e) in recorded or _call_of(e) in appendix_calls_seen
                                                  or _cell_of(e) in appendix_cells
                                                  or (_call_of(e), e.get("ts")) in rerun_recorded):
            continue
        if e.get("previous_attempt") is None:
            recorded.add(_call_of(e))
        else:
            rerun_recorded.add((_call_of(e), e.get("ts")))
        kept.append(e)
    entries = kept
    ensure_private_dir(GRADES)
    for e in entries:
        code = extract(e.get("text"))
        ph = hashlib.sha256(open(problems.path(e["problem"]), "rb").read()).hexdigest()[:16]
        gk = hashlib.sha256((ph + "\0" + code).encode()).hexdigest()
        gp = os.path.join(GRADES, gk + ".json")
        g = None
        if not e.get("is_error") and os.path.exists(gp):
            try:
                g = json.loads(read_regular(gp))
                if not isinstance(g, dict) or not isinstance(g.get("outcome"), str):
                    raise ValueError("grade cache is not an outcome object")
            except (OSError, ValueError):
                g = None
        if e.get("is_error"):
            # An errored call is never graded: its row carries only the harness's own
            # error outcomes, never a pass verdict taken from the cached row.
            outcome = e.get("outcome") if e.get("outcome") in ("timeout", "harness_error") else "harness_error"
            g = {"outcome": outcome, "detail": scrub_secrets(str(e.get("error") or ""))[:300]}
        elif g is None:
            g = grade_text(e["problem"], code) if code.strip() else {"outcome": "no_code", "detail": "empty completion"}
            if not isinstance(g, dict) or not isinstance(g.get("outcome"), str):
                raise SystemExit(f"bench.grade returned a malformed result for {e['problem']}")
            if isinstance(g.get("detail"), str):
                g["detail"] = scrub_secrets(g["detail"])[:300]
            write_file_atomic(gp, json.dumps(g), mode=0o600)
        elif isinstance(g.get("detail"), str):
            g["detail"] = scrub_secrets(g["detail"])[:300]
        m = problems.load(e["problem"])
        row = {k: e.get(k) for k in FIELDS}
        row.update({k: e[k] for k in ("finish_reason", "max_tokens", "http_status") if k in e})  # Bedrock rows only; older rows keep their exact shape
        if "limit_s" in e:
            row.update({k: e[k] for k in ("sonnet_s", "haiku_s", "limit_s", "within_limit")})
        prev = e.get("previous_attempt")
        if isinstance(prev, dict):  # a rerun row names the attempt it replaces; the old graded row keeps its place in its own results file under the same key
            row["previous_attempt"] = {k: prev.get(k) for k in ("ts", "phase", "max_tokens", "finish_reason", "out_tok", "reasoning_tok", "wall_s", "cost_usd", "is_error")}
        row.update(rung=m.RUNG, outcome=g["outcome"], passed=g["outcome"] == "pass", grade_detail=g.get("detail"), code_lines=code.count("\n"))
        rows.append(scrub_data(row))
    output = output or OUT
    existing = _read_existing(output)
    write_rows(output, jsonl_lines(existing) + [json.dumps(r) + "\n" for r in rows])
    print(f"graded {len(rows)} calls -> {os.path.relpath(output, ROOT)}")


def _csv(raw, flag, ap):
    if raw is None: return None
    items = [x.strip() for x in raw.split(",") if x.strip()]
    if not items: ap.error(f"{flag} must name at least one value")
    return items


def load_calls():
    if not os.path.isdir(CALLS): return []
    rows = []
    for f in sorted(os.listdir(CALLS)):
        if not f.endswith(".json"): continue
        path = os.path.join(CALLS, f)
        try:
            row = json.loads(read_regular(path))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"cannot read cache row {os.path.relpath(path, ROOT)}: {exc}")
        check_row(row, os.path.relpath(path, ROOT))
        rows.append(row)
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Grade cached calls. The default output is history: existing rows stay byte-identical, only genuinely new rows are appended.")
    ap.add_argument("--configs", help="comma-separated configs to grade; default all"); ap.add_argument("--output", help="results file; default the historical one")
    ap.add_argument("--phases", help="comma-separated phases to grade; default all (a rerun's rows go to their own file)")
    ap.add_argument("--repeats", help="comma-separated repeat numbers to grade; default all")
    a = ap.parse_args()
    if a.output is not None and not a.output.strip():
        ap.error("--output must not be empty")
    configs, phases = _csv(a.configs, "--configs", ap), _csv(a.phases, "--phases", ap)
    if a.repeats is not None:
        try: reps = {int(x) for x in a.repeats.split(",") if x.strip()}
        except ValueError: ap.error("--repeats must be comma-separated whole numbers")
        if not reps: ap.error("--repeats must name at least one repeat")
    else:
        reps = None
    calls = load_calls()
    main([e for e in calls if (configs is None or e["config"] in configs) and (phases is None or e["phase"] in phases) and (reps is None or e["repeat"] in reps)], a.output)
