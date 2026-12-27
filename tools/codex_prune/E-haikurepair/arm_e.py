import json, os, shutil, subprocess, sys, time, tempfile, re
sys.path.insert(0, ".")
from bench import problems
from bench.run import CALLS, call_claude, CLAUDE
from bench.sandbox_env import model_env
from bench.grade import grade_text
from bench.grade_all import extract
PIDS = "p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
P = json.load(open("results/prices.json"))["models"]["gpt-6-luna"]
cache = {}
for f in os.listdir(CALLS):
    d = json.load(open(os.path.join(CALLS, f)))
    if d["config"] == "luna-low": cache[(d["problem"], d["repeat"])] = d
OUT = "arm_results.jsonl"
done = set()
if os.path.exists(OUT):
    for l in open(OUT): r = json.loads(l); done.add((r["problem"], r["repeat"]))
spent = 0.0
for l in open(OUT) if os.path.exists(OUT) else []: spent += json.loads(l).get("haiku_cost_usd", 0)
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
        try:
            d = json.loads(r.stdout); u = d.get("usage", {})
            text = d.get("result", ""); hc = d.get("total_cost_usd") or 0.0
        except Exception:
            u = {}; text = ""; hc = 0.0; d = {}
        spent += hc
        rc = extract(text)
        g = grade_text(pid, rc) if rc.strip() else {"outcome": "no_code"}
        og = grade_text(pid, code) if code.strip() else {"outcome": "no_code"}
        lc = (e["in_tok"] - e["cached_tok"]) * P["input"] / 1e6 + e["cached_tok"] * P["cached_input"] / 1e6 + e["out_tok"] * P["output"] / 1e6
        row = dict(arm="E-haikurepair", config="luna-low+haiku-low-repair", problem=pid, repeat=rep,
                   in_tok=e["in_tok"] + u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
                   cached_tok=e["cached_tok"] + u.get("cache_read_input_tokens", 0),
                   out_tok=e["out_tok"] + u.get("output_tokens", 0), reasoning_tok=e["reasoning_tok"] + (u.get("output_tokens_details") or {}).get("thinking_tokens", 0),
                   wall_s=e["wall_s"] + wall, cost_usd=lc + hc, luna_cost_usd=lc, haiku_cost_usd=hc,
                   passed=g["outcome"] == "pass", luna_passed=og["outcome"] == "pass", check=g["outcome"], haiku_changed=rc.strip() != code.strip())
        open(OUT, "a").write(json.dumps(row) + "\n")
        print(pid, rep, row["luna_passed"], "->", row["passed"], round(hc, 5), flush=True)
