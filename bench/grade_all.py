"""Grade every cached completion serially and write results/<run>-function.jsonl. No model calls.

Grades are cached in cache/grades by (problem file hash, code hash), so a rebuild only grades what changed."""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile, threading

from bench import problems
from bench.sandbox_env import sandbox_env
from bench.run import CALLS, ROOT, write_rows

GRADES = os.path.join(ROOT, "cache", "grades")
OUT = os.path.join(ROOT, "results", "2026-10-22b-function.jsonl")
FIELDS = ["ts", "phase", "config", "cli", "cli_version", "model", "effort", "problem", "repeat", "lanes", "wall_s", "api_duration_ms",
          "in_tok", "cached_tok", "cache_write_tok", "out_tok", "reasoning_tok", "cost_usd", "cost_kind", "tool_items", "is_error", "error", "key", "prompt_sha", "codex_home"]


def grade_text(pid, code):
    # Keep the hash-pinned grader sources unchanged. Its sandbox gets a minimal
    # environment with no credentials or host service configuration.
    with tempfile.TemporaryDirectory(prefix="grade-input-") as d:
        src = os.path.join(d, "candidate.py")
        with open(src, "w") as f: f.write(code)
        result = subprocess.run([sys.executable, "-m", "bench.grade", pid, src], cwd=ROOT, env=sandbox_env(),
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise SystemExit(f"bench.grade returned invalid JSON for {pid}: {exc}")


def fences(text):
    """(info, body) for each fenced block, left to right; inline ``` in prose is ignored."""
    opened = None
    for marker in re.finditer(r"```", text):
        line_start = text.rfind("\n", 0, marker.start()) + 1
        if text[line_start:marker.start()].strip():
            continue  # a ``` inside a line of prose is not a fence line
        end = marker.end()
        newline = text.find("\n", end)
        line_end = len(text) if newline == -1 else newline
        info = text[end:line_end].strip()
        if opened is None or info:
            opened = (line_end + 1 if newline != -1 else line_end, info)
        else:
            body_start, opened_info = opened
            yield opened_info, text[body_start:marker.start()]
            opened = None


def extract(text):
    if not isinstance(text, str): return ""
    # A python fence may carry a capitalised language, an info string or CRLF endings; anything else stays whole-reply.
    blocks = [body for info, body in fences(text)
              if not info or re.match(r"(?:python3|python|py)\b", info, re.I)]
    return blocks[-1] if blocks else text


# Grades are cached by (problem file, code), not by grader source. If the grader changes, these hashes stop matching
# and cached grades are refused rather than silently reused; regrade with an empty cache/grades/ and update the hashes.
GRADER_SHA = {"grade.py": "3dadb74e123762d8c6dae2483204c237e4878118a3d95764bae73a66e641798e",
              "sandbox_env.py": "756bfa5e2c1b802dd95bb13f3c41a6e46126c65c4e44a85d3d2b5a5eb22dede2",
              "sandbox_exec.py": "0440be72f984035604492c270785f989b29698061f7ba072df4ad32eaca63f2c"}


def check_grader():
    here = os.path.dirname(os.path.abspath(__file__))
    for f, want in GRADER_SHA.items():
        got = hashlib.sha256(open(os.path.join(here, f), "rb").read()).hexdigest()
        if want and got != want and os.path.isdir(GRADES) and os.listdir(GRADES):
            raise SystemExit(f"bench/{f} changed since cache/grades/ was written: clear cache/grades/ and update GRADER_SHA")


def main(entries, output=None):
    check_grader()
    rows = []
    entries = sorted(entries, key=lambda e: (e["ts"], e["config"]))
    os.makedirs(GRADES, exist_ok=True)
    for e in entries:
        code = extract(e.get("text"))
        ph = hashlib.sha256(open(problems.path(e["problem"]), "rb").read()).hexdigest()[:16]
        gk = hashlib.sha256((ph + "\0" + code).encode()).hexdigest()
        gp = os.path.join(GRADES, gk + ".json")
        g = None
        if not e.get("is_error") and os.path.exists(gp):
            try:
                with open(gp) as src: g = json.load(src)
                if not isinstance(g, dict) or "outcome" not in g:
                    raise ValueError("grade cache is not an outcome object")
            except (OSError, ValueError):
                g = None
        if e.get("is_error"):
            g = {"outcome": e.get("outcome", "harness_error"), "detail": (e.get("error") or "")[:300]}
        elif g is None:
            g = grade_text(e["problem"], code) if code.strip() else {"outcome": "no_code", "detail": "empty completion"}
            os.makedirs(GRADES, exist_ok=True)
            tmp = f"{gp}.{os.getpid()}.{threading.get_ident()}.tmp"
            with open(tmp, "w") as f: json.dump(g, f)
            os.replace(tmp, gp)
        m = problems.load(e["problem"])
        row = {k: e.get(k) for k in FIELDS}
        row.update({k: e[k] for k in ("finish_reason", "max_tokens", "http_status") if k in e})  # Bedrock rows only; older rows keep their exact shape
        if "limit_s" in e:
            row.update({k: e[k] for k in ("sonnet_s", "haiku_s", "limit_s", "within_limit")})
        prev = e.get("previous_attempt")
        if e.get("cli") == "bedrock" and prev:  # a rerun row names the attempt it replaces (deviation 38); the old graded row keeps its place in its own results file under the same key
            row["previous_attempt"] = {k: prev.get(k) for k in ("ts", "phase", "max_tokens", "finish_reason", "out_tok", "reasoning_tok", "wall_s", "cost_usd", "is_error")}
        row.update(rung=m.RUNG, outcome=g["outcome"], passed=g["outcome"] == "pass", grade_detail=g.get("detail"), code_lines=code.count("\n"))
        rows.append(row)
    output = output or OUT
    write_rows(output, [json.dumps(r) + "\n" for r in rows])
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
            with open(path) as src: row = json.load(src)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"cannot read cache row {os.path.relpath(path, ROOT)}: {exc}")
        if not isinstance(row, dict) or any(k not in row for k in ("ts", "config", "phase", "repeat", "problem")):
            raise SystemExit(f"cannot read cache row {os.path.relpath(path, ROOT)}: missing required fields")
        rows.append(row)
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Grade cached calls. The default output is history and refuses to change; send new configs to a new file.")
    ap.add_argument("--configs", help="comma-separated configs to grade; default all"); ap.add_argument("--output", help="results file; default the historical one")
    ap.add_argument("--phases", help="comma-separated phases to grade; default all (a rerun's rows go to their own file)")
    ap.add_argument("--repeats", help="comma-separated repeat numbers to grade; default all")
    a = ap.parse_args()
    configs, phases = _csv(a.configs, "--configs", ap), _csv(a.phases, "--phases", ap)
    if a.repeats is not None:
        try: reps = {int(x) for x in a.repeats.split(",") if x.strip()}
        except ValueError: ap.error("--repeats must be comma-separated whole numbers")
        if not reps: ap.error("--repeats must name at least one repeat")
    else:
        reps = None
    calls = load_calls()
    main([e for e in calls if (configs is None or e["config"] in configs) and (phases is None or e["phase"] in phases) and (reps is None or e["repeat"] in reps)], a.output)
