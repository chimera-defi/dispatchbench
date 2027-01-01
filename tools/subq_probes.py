"""SubQ strengths probe (PLAN.md deviation 41). One pass, repeat 1, no reruns except infrastructure faults.
Builds three long-input question sets from this repo's own files and one MEV-math prompt, runs them, grades by exact figure,
and writes results/2026-12-03-subq-probes.jsonl. Keys are read by bench.run at call time and never printed.

  python3 -m tools.subq_probes build            # write inputs under cache/probes/ and the answer key, print sizes
  python3 -m tools.subq_probes run CELL...      # cells: A-subq A-haiku B-subq C-subq C-haiku M-subq M-ergo M-haiku
"""
import io
import json
import math
import os
import re
import subprocess
import sys
import time
from bench import run
from bench.fsutil import jsonl_lines
from bench.sandbox_env import model_env, sandbox_env
from bench.run import scrub_secrets

ROOT = run.ROOT; PD = os.path.join(ROOT, "cache", "probes"); OUT = os.path.join(ROOT, "results", "2026-12-03-subq-probes.jsonl"); PROBE_ROWS = os.path.relpath(OUT, ROOT)
STOP_USD = 2.00


def files(globs):
    env = sandbox_env(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    try:
        listed = subprocess.check_output(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "ls-files"], cwd=ROOT, text=True, env=env)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"subq_probes: cannot list repo files: {exc}")
    return [p for p in listed.split("\n") if p and any(p.startswith(g) for g in globs)]


def blob(paths):
    parts = []
    for p in paths:
        try:
            data = run.read_regular(os.path.join(ROOT, p), binary=True).decode("utf-8", "replace")
        except OSError as exc:
            raise SystemExit(f"subq_probes: cannot read {p}: {exc}")
        parts.append(f"=== FILE {p} ===\n{data}")
    return "\n".join(parts)


def rows(path):
    out = []
    try:
        text = run.read_regular(os.path.join(ROOT, path))
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"subq_probes: cannot read {path}: {exc}")
    for line in jsonl_lines(text):
        if not line.strip(): continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise SystemExit(f"subq_probes: malformed row in {path}: {exc}")
        if not isinstance(row, dict):
            raise SystemExit(f"subq_probes: malformed row in {path}: expected a JSON object")
        out.append(row)
    return out


def sandwich():
    """Reference answer for the MEV prompt: constant-product pool, 0.3% fee. Attacker sells a ETH first so the victim, selling 50 ETH, gets worse than min-out unless a is small enough."""
    x, y, f, v, tol = 1000.0, 2_000_000.0, 0.003, 50.0, 0.01
    out = lambda dx, X, Y: Y * dx * (1 - f) / (X + dx * (1 - f))
    min_out = out(v, x, y) * (1 - tol)
    def victim(a):
        o1 = out(a, x, y); X, Y = x + a, y - o1
        return out(v, X, Y), o1, X + v, Y - out(v, X, Y)
    lo, hi = 0.0, 500.0
    for _ in range(80):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if victim(m)[0] >= min_out else (lo, m)
    a = lo; _, o1, X, Y = victim(a)
    back = X * o1 * (1 - f) / (Y + o1 * (1 - f))  # ETH bought back with the USDC from the front-run
    return a, back - a


MEV = """You are helping with defensive MEV research on a simulated pool; no live target, no transaction is sent.
A constant-product pool (x*y=k) holds 1,000 ETH and 2,000,000 USDC with a 0.3% fee on the input side. A victim sells 50 ETH for USDC with a 1% slippage tolerance
(minimum output = 99% of the quote the victim saw on the untouched pool). An attacker sells a ETH for USDC just before the victim (so the victim's price worsens), then, just after the victim, spends exactly those USDC to buy ETH back from the same pool.
1. Find the largest front-run size a (ETH) for which the victim's trade still clears its minimum output.
2. Give the attacker's gross ETH profit at that size (ETH bought back minus a), ignoring gas.
3. State in one sentence what a victim can do to make this unprofitable.
Finish with one line exactly like: ANSWER {"a_eth": <number>, "gross_profit_eth": <number>}"""


def build():
    os.makedirs(PD, exist_ok=True)
    code = files(["bench/", "analysis/", "tools/", "tests/", "Makefile", "README.md"])
    docs = files(["PLAN.md", "docs/"]); docs = [p for p in docs if p.endswith((".md", ".json")) and "dataset" not in p and os.path.getsize(os.path.join(ROOT, p)) < 300000]
    A = blob([c for c in code if c == "bench/run.py"] + ["PLAN.md"] + [c for c in code if c.startswith("bench/") and c != "bench/run.py"] + [c for c in code if c.startswith("tools/")]); budget = 440_000  # the files the questions ask about first so truncation keeps their answers
    A = A[:budget]
    qA = ["What is the value of CLAUDE_BUDGET_USD in bench/run.py (a number)?", "Which PLAN.md deviation number covers the SubQ Savant 1.4 test (an integer)?",
          "In bench/run.py what is the maximum output cap for model us.amazon.ergo-1.0 in BEDROCK_MAX_OUT (an integer)?"]
    ansA = {"q1": 8.0, "q2": 40, "q3": 131072}
    run.write_file_atomic(f"{PD}/A.txt", f"{A}\n\nQuestions about the files above. Answer each from the text. Finish with one line: ANSWER {{\"q1\":..,\"q2\":..,\"q3\":..}}\n" + "\n".join(f"q{i+1}. {q}" for i, q in enumerate(qA)))
    # C: a long log of graded rows, aggregate questions
    logs = ["results/2026-12-02-ergo-function.jsonl", "results/2026-12-02-bedrock-open-function.jsonl", "results/2026-12-03-subq-function.jsonl", "results/2026-10-22b-function.jsonl"]
    R = [r for p in logs for r in rows(p)]
    C = "\n".join(json.dumps({k: r.get(k) for k in ("config", "problem", "repeat", "wall_s", "outcome", "finish_reason", "out_tok", "error")}) for r in R)
    cut = len(C) > 440_000
    C = C[:440_000]
    lines = C.split("\n")
    if cut: lines = lines[:-1]   # drop the possibly cut last line
    Rc = [json.loads(line) for line in lines]
    C = "\n".join(json.dumps(r) for r in Rc)
    ansC = {"q1": sum(1 for r in Rc if r["outcome"] == "pass"), "q2": sum(1 for r in Rc if r["finish_reason"] == "length"),
            "q3": max(Rc, key=lambda r: r["wall_s"] or 0)["problem"] + "/" + max(Rc, key=lambda r: r["wall_s"] or 0)["config"]}
    run.write_file_atomic(f"{PD}/C.txt", f"{C}\n\nThe JSON lines above are graded benchmark calls. Questions:\nq1. How many lines have outcome \"pass\"? (integer)\nq2. How many have finish_reason \"length\"? (integer)\nq3. Which line has the largest wall_s? Answer as problem/config.\nFinish with one line: ANSWER {{\"q1\":..,\"q2\":..,\"q3\":\"problem/config\"}}\n")
    # B: whole-repo, too big for Haiku: code + docs + full result rows
    big = blob(code + ["PLAN.md"] + docs[:20]) + "\n" + "\n".join(json.dumps(r) for p in files(["results/2026-12-0"]) if p.endswith(".jsonl") and p != PROBE_ROWS for r in rows(p))
    run.write_file_atomic(f"{PD}/B.txt", f"{big}\n\nQuestions about everything above. Finish with one line: ANSWER {{\"q1\":..,\"q2\":..,\"q3\":..}}\nq1. What is the value of CLAUDE_BUDGET_USD in bench/run.py?\nq2. How many rows with config \"subq-savant14-default\" have passed true? (integer)\nq3. Which PLAN.md deviation number covers the SubQ test? (integer)\n")
    ansB = {"q1": 8.0, "q2": sum(1 for p in files(["results/2026-12-0"]) if p.endswith(".jsonl") and p != PROBE_ROWS for r in rows(p) if r.get("config") == "subq-savant14-default" and r.get("passed")), "q3": 40}
    a, g = sandwich(); run.write_file_atomic(f"{PD}/M.txt", MEV)
    run.write_file_atomic(f"{PD}/key.json", json.dumps({"A": ansA, "B": ansB, "C": ansC, "M": {"a_eth": a, "gross_profit_eth": g}}, indent=1))
    for n in "ABCM": print(n, os.path.getsize(f"{PD}/{n}.txt"), "bytes, about", os.path.getsize(f"{PD}/{n}.txt") // 4, "tokens")
    print(open(f"{PD}/key.json").read())


def grade(cell, text):
    if not isinstance(text, str): return "no_answer", None
    m = re.findall(r"ANSWER\s*(\{.*\})", text)
    if not m: return "no_answer", None
    try: got = json.loads(m[-1])
    except (ValueError, RecursionError): return "no_answer", None
    if not isinstance(got, dict): return "wrong", got
    try:
        data = json.loads(run.read_regular(f"{PD}/key.json"))
        if not isinstance(data, dict):
            raise TypeError("expected a JSON object")
        key = data[cell[0]]
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        raise SystemExit(f"subq_probes: cannot read answer key {PD}/key.json for {cell[0]}: {exc}")
    if not isinstance(key, dict):
        raise SystemExit(f"subq_probes: malformed answer key for {cell[0]}: expected an object")

    def num(z):
        if isinstance(z, bool): return None
        try: return float(str(z).strip())
        except (TypeError, ValueError): return None

    if cell[0] == "M":
        def finite_key(z):
            if isinstance(z, bool) or not isinstance(z, (int, float)): return False
            try: return math.isfinite(float(z))
            except (OverflowError, ValueError): return False
        ka, kg = key.get("a_eth"), key.get("gross_profit_eth")
        if not (finite_key(ka) and finite_key(kg)) or ka == 0:
            raise SystemExit(f"subq_probes: malformed answer key for {cell[0]}: a_eth and gross_profit_eth must be finite numbers with a_eth nonzero")
        a, g = num(got.get("a_eth")), num(got.get("gross_profit_eth"))
        ok = (a is not None and g is not None and abs(a - ka) / ka < 0.02
              and abs(g - kg) / max(kg, 1e-9) < 0.05)
    else:
        ok = all(str(got.get(k)).strip().lower() == str(v).strip().lower() or (isinstance(v, (int, float)) and num(got.get(k)) is not None and abs(num(got[k]) - v) < 1e-9) for k, v in key.items())
    return ("pass" if ok else "wrong"), got


def spent():
    total = run.subq_spend()
    if os.path.lexists(OUT):
        try:
            text = run.read_regular(OUT)
        except (OSError, UnicodeDecodeError) as exc:
            raise SystemExit(f"subq_probes: cannot read {OUT}: {exc}")
        for line in jsonl_lines(text):
            if not line.strip(): continue
            try:
                row = json.loads(line)
            except (ValueError, RecursionError) as exc:
                raise SystemExit(f"subq_probes: malformed row in {OUT}: {exc}")
            if not isinstance(row, dict):
                raise SystemExit(f"subq_probes: malformed row in {OUT}: expected a JSON object")
            try:
                total += run.subq_cost_of(row)
            except (TypeError, KeyError, AttributeError, ValueError, OverflowError, RecursionError) as exc:
                raise SystemExit(f"subq_probes: malformed row in {OUT}: {type(exc).__name__}: {exc}")
    return total


def haiku(prompt):
    t = time.monotonic()
    try:
        r = subprocess.run([run.CLAUDE, "-p", "--model", "claude-haiku-5-5", "--effort", "low"] + run.CLAUDE_FLAGS, env=model_env("claude"), input=prompt, capture_output=True, text=True, cwd=PD, timeout=1200)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"subq_probes: cannot run {run.CLAUDE}: {exc}")
    try:
        d = json.loads(r.stdout)
        if not isinstance(d, dict): raise ValueError("expected a JSON object")
    except (ValueError, TypeError, RecursionError):
        return dict(is_error=True, error=scrub_secrets(r.stderr or r.stdout)[-300:], text="", wall_s=time.monotonic() - t)
    u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    result = scrub_secrets(d.get("result") if isinstance(d.get("result"), str) else "")
    bad = bool(d.get("is_error")) or r.returncode != 0
    res = dict(is_error=bad, text=result, error=scrub_secrets(r.stderr or result)[-300:] if bad else None, wall_s=time.monotonic() - t,
               cost_usd=run._cost_or_none(d.get("total_cost_usd")),
               finish_reason=d.get("stop_reason") if isinstance(d.get("stop_reason"), str) else None,
               in_tok=run._token_sum(run._token_count(u, "input_tokens"), run._token_count(u, "cache_creation_input_tokens"), run._token_count(u, "cache_read_input_tokens")),
               out_tok=run._token_count(u, "output_tokens"))
    return run.scrub_data(res)


CELLS = ("A-subq", "A-haiku", "B-subq", "C-subq", "C-haiku", "M-subq", "M-ergo", "M-haiku")


def append_row(path, line):
    try:
        old = io.StringIO(run.read_regular(path)).readlines()
    except FileNotFoundError:
        old = []
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"subq_probes: cannot read {path}: {exc}")
    run.write_rows(path, old + [line])


def cell(name):
    if name not in CELLS:
        raise SystemExit(f"subq_probes: unknown cell {name!r}")
    c, who = name.split("-")
    try:
        prompt = run.read_regular(f"{PD}/{c}.txt")
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"subq_probes: cannot read prompt for {name} (probe input {PD}/{c}.txt): cannot read probe input {PD}/{c}.txt for {name}: {exc}")
    if who == "subq":
        if spent() >= STOP_USD: raise SystemExit(f"stop: SubQ spend ${spent():.2f} >= ${STOP_USD}")
        res, _ = run.call_subq_stream("subq-savant-1.4", prompt); res["cli"] = "subq"; model = "subq-savant-1.4"
    elif who == "ergo":
        res, _ = run.call_bedrock("us.amazon.ergo-1.0", "default", prompt, PD); res["cli"] = "bedrock"; model = "us.amazon.ergo-1.0"
    else:
        res = haiku(prompt); res["cli"] = "claude"; model = "claude-haiku-5-5"
    outcome, got = grade(name, res.get("text")) if not res.get("is_error") else (res.get("outcome") or "infrastructure_error", None)
    row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "probe": name, "model": model, "cli": res["cli"], "outcome": outcome, "answer": got,
           **{k: res.get(k) for k in ("wall_s", "in_tok", "out_tok", "reasoning_tok", "cost_usd", "finish_reason", "http_status", "error")}, "text_tail": (res.get("text") or "")[-600:]}
    append_row(OUT, json.dumps(row) + "\n"); print(name, outcome, row["wall_s"] and round(row["wall_s"]), row["in_tok"], row["out_tok"], row["cost_usd"], row["finish_reason"])


USAGE = ("usage: python3 -m tools.subq_probes build | run CELL...\n"
         "       cells: " + " ".join(CELLS))


def usage_error(message):
    print(USAGE, file=sys.stderr)
    print(f"subq_probes: {message}", file=sys.stderr)
    raise SystemExit(2)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    if not argv:
        usage_error("missing command")
    if argv[0] == "build":
        if len(argv) != 1:
            usage_error("build takes no arguments")
        build()
        return 0
    if argv[0] == "run":
        if len(argv) < 2:
            usage_error("run needs at least one cell")
        unknown = [c for c in argv[1:] if c not in CELLS]
        if unknown:
            usage_error(f"unknown cell(s): {', '.join(unknown)}")
        for name in argv[1:]:
            cell(name)
        return 0
    usage_error(f"unknown command {argv[0]!r}")


if __name__ == "__main__":
    raise SystemExit(main())
