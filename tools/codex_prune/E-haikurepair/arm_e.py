import json, math, os, shutil, subprocess, sys, time, tempfile, re
sys.path.insert(0, ".")
from bench import problems
from bench.fsutil import jsonl_lines
from bench.run import CALLS, CLAUDE, read_regular, write_rows
from bench.sandbox_env import model_env
from bench.grade import grade_text
from bench.grade_all import extract
PIDS = "p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
try: _pr = json.loads(read_regular("results/prices.json"))
except (OSError, ValueError) as exc: raise SystemExit(f"arm_e: cannot read results/prices.json: {exc}")
try: P = _pr["models"]["gpt-6-luna"]
except (KeyError, TypeError) as exc: raise SystemExit("arm_e: prices.json has no gpt-6-luna prices")
for _k in ("input", "cached_input", "output"):
    _v = P.get(_k) if isinstance(P, dict) else None
    if isinstance(_v, bool) or not isinstance(_v, (int, float)) or _v < 0 or not math.isfinite(_v):
        raise SystemExit(f"arm_e: price {_k} is missing or not a finite non-negative number")
cache = {}
for f in os.listdir(CALLS):
    path = os.path.join(CALLS, f)
    try:
        d = json.loads(read_regular(path))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read cache row {f}: {exc}")
    if not isinstance(d, dict) or not isinstance(d.get("config"), str):
        raise SystemExit(f"invalid cache row {f}: expected a config")
    if d["config"] != "luna-low":
        continue
    pid2, rep2 = d.get("problem"), d.get("repeat")
    if not isinstance(pid2, str) or not isinstance(rep2, int) or isinstance(rep2, bool):
        raise SystemExit(f"invalid cache row {f}: bad problem or repeat")
    for k in ("in_tok", "cached_tok", "out_tok", "reasoning_tok"):
        if k not in d:
            raise SystemExit(f"invalid cache row {f}: missing {k}")
        v = d[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise SystemExit(f"invalid cache row {f}: bad {k}")
    if "wall_s" not in d:
        raise SystemExit(f"invalid cache row {f}: missing wall_s")
    v = d["wall_s"]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise SystemExit(f"invalid cache row {f}: bad wall_s")
    if not isinstance(d.get("text"), str):
        raise SystemExit(f"invalid cache row {f}: bad text")
    cache[(pid2, rep2)] = d
OUT = "arm_results.jsonl"
lines = []
if os.path.lexists(OUT):
    try:
        existing = read_regular(OUT)
    except OSError as exc:
        raise SystemExit(f"cannot read {OUT}: {exc}")
    lines = [line if line.endswith("\n") else line + "\n" for line in jsonl_lines(existing)]
done = set(); spent = 0.0
for no, l in enumerate(lines, 1):
    if not l.strip(): continue  # kept in lines: write_rows refuses to drop any existing line
    try:
        r = json.loads(l)
    except ValueError as exc:
        raise SystemExit(f"invalid row in {OUT}:{no}: {exc}")
    if (not isinstance(r, dict) or not isinstance(r.get("problem"), str)
            or not isinstance(r.get("repeat"), int) or isinstance(r.get("repeat"), bool)):
        raise SystemExit(f"invalid row in {OUT}:{no}")
    hc = r.get("haiku_cost_usd", 0)
    if isinstance(hc, bool) or not isinstance(hc, (int, float)) or not math.isfinite(hc) or hc < 0:
        raise SystemExit(f"invalid row in {OUT}:{no}: bad haiku_cost_usd")
    done.add((r["problem"], r["repeat"])); spent += hc
PROMPT = """Here is a Python problem, the required function signature, and a candidate solution.

{statement}

Signature:
```python
{signature}
```

Candidate solution:
```python
{code}
```

Review this solution for bugs against the statement; reply with only the corrected (or unchanged) full code in one python block."""
for rep in range(1, 6):
    for pid in PIDS:
        if (pid, rep) in done: continue
        if spent > 1.50: print("CAP"); sys.exit()
        if (pid, rep) not in cache:
            raise SystemExit(f"no luna-low cache row for {pid} repeat {rep}")
        e = cache[(pid, rep)]; m = problems.load(pid)
        code = extract(e.get("text"))
        pr = PROMPT.format(statement=m.STATEMENT.strip(), signature=m.SIGNATURE, code=code)
        cwd = tempfile.mkdtemp(prefix="armE-")
        try:
            t = time.monotonic()
            r = subprocess.run([CLAUDE, "-p", pr, "--model", "claude-haiku-5-5", "--effort", "low", "--tools", "", "--setting-sources", "", "--output-format", "json", "--no-session-persistence", "--strict-mcp-config"], stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=cwd, timeout=600, env=model_env("claude"))
            wall = time.monotonic() - t
        finally:
            shutil.rmtree(cwd, ignore_errors=True)
        if r.returncode != 0:
            raise SystemExit(f"claude exited {r.returncode} for {pid} repeat {rep}")
        try:
            d = json.loads(r.stdout)
        except ValueError as exc:
            raise SystemExit(f"claude returned no JSON for {pid} repeat {rep}: {exc}")
        if not isinstance(d, dict):
            raise SystemExit(f"claude returned a non-object for {pid} repeat {rep}")
        u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
        text = d.get("result", "")
        hc = d.get("total_cost_usd")
        hc = 0.0 if hc is None else hc
        if isinstance(hc, bool) or not isinstance(hc, (int, float)) or not math.isfinite(hc) or hc < 0:
            raise SystemExit(f"claude returned a bad total_cost_usd for {pid} repeat {rep}")
        spent += hc
        det = u.get("output_tokens_details") if isinstance(u.get("output_tokens_details"), dict) else {}
        for name, v in (("input_tokens", u.get("input_tokens", 0)), ("cache_creation_input_tokens", u.get("cache_creation_input_tokens", 0)),
                        ("cache_read_input_tokens", u.get("cache_read_input_tokens", 0)), ("output_tokens", u.get("output_tokens", 0)),
                        ("thinking_tokens", det.get("thinking_tokens", 0))):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
                raise SystemExit(f"claude returned a bad usage {name} for {pid} repeat {rep}")
        rc = extract(text)
        g = grade_text(pid, rc) if rc.strip() else {"outcome": "no_code"}
        og = grade_text(pid, code) if code.strip() else {"outcome": "no_code"}
        lc = (e["in_tok"] - e["cached_tok"]) * P["input"] / 1e6 + e["cached_tok"] * P["cached_input"] / 1e6 + e["out_tok"] * P["output"] / 1e6
        row = dict(arm="E-haikurepair", config="luna-low+haiku-low-repair", problem=pid, repeat=rep,
                   in_tok=e["in_tok"] + u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
                   cached_tok=e["cached_tok"] + u.get("cache_read_input_tokens", 0),
                   out_tok=e["out_tok"] + u.get("output_tokens", 0), reasoning_tok=e["reasoning_tok"] + det.get("thinking_tokens", 0),
                   wall_s=e["wall_s"] + wall, cost_usd=lc + hc, luna_cost_usd=lc, haiku_cost_usd=hc,
                   passed=g["outcome"] == "pass", luna_passed=og["outcome"] == "pass", check=g["outcome"], haiku_changed=rc.strip() != code.strip())
        lines.append(json.dumps(row) + "\n")
        write_rows(OUT, lines)
        print(pid, rep, row["luna_passed"], "->", row["passed"], round(hc, 5), flush=True)
