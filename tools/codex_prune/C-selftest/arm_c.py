import json, os, re, shutil, tempfile, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from bench import run
from bench.fsutil import jsonl_lines
from bench.grade import grade_text
from bench.grade_all import extract
from bench import problems
PIDS = "p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
OUT = "arm_results.jsonl"
PR = json.loads(run.read_regular("results/prices.json"))["models"]["gpt-6-luna"]
SCR = os.environ.get("ARM_C_SCRATCH", tempfile.gettempdir())
FLAGS = [("workspace-write" if f == "read-only" else f) for f in run.CODEX_FLAGS]
assert "workspace-write" in FLAGS and "service_tier=default" in FLAGS
T = run.TEMPLATE.replace(" Do not run any commands or tools.", "") + (" Write the function to solution.py, test it in python against the examples in the statement plus 3 edge cases you invent, "
    "fix any failure, then reply with only the final code in one python block.")
assert "Do not run" not in T
LOCK = threading.Lock()

def append_row(row):
    line = json.dumps(row) + "\n"
    with LOCK:
        try:
            existing = run.read_regular(OUT)
        except FileNotFoundError:
            existing = ""
        run.write_rows(OUT, jsonl_lines(existing) + [line])

done = set()
if os.path.lexists(OUT):
    try:
        existing = run.read_regular(OUT)
    except OSError as exc:
        raise SystemExit(f"cannot read {OUT}: {exc}")
    for l in jsonl_lines(existing):
        if not l.strip(): continue
        d = json.loads(l); done.add((d["problem"], d["repeat"]))
import stat as _stat
def _private_out():
    run._refuse_symlinked_dirs(os.path.dirname(os.path.abspath(OUT)) or ".")
    try: fd = os.open(OUT, os.O_WRONLY|os.O_CREAT|getattr(os,"O_NOFOLLOW",0), 0o600)
    except OSError as exc: raise SystemExit(f"cannot open results file {OUT}: {exc}")
    try:
        st = os.fstat(fd)
        if not _stat.S_ISREG(st.st_mode) or st.st_nlink > 1: raise SystemExit(f"results file {OUT} is linked or not regular")
        os.fchmod(fd, 0o600)
    finally: os.close(fd)
_private_out()
def job(a):
    pid, rep = a
    if (pid, rep) in done: return
    m = problems.load(pid)
    prompt = T.format(statement=m.STATEMENT.strip(), signature=m.SIGNATURE)
    cwd = tempfile.mkdtemp(prefix="armc-", dir=SCR)
    try:
        res, raw = run.call_codex("gpt-6-luna", "low", prompt, cwd, FLAGS)
    finally:
        shutil.rmtree(cwd, ignore_errors=True)
    code = extract(res["text"])
    g = grade_text(pid, code) if code.strip() else {"outcome": "no_code", "detail": "empty"}
    cost = ((res["in_tok"]-res["cached_tok"])*PR["input"] + res["cached_tok"]*PR["cached_input"] + res["out_tok"]*PR["output"])/1e6
    row = dict(arm="C-selftest", config="luna-low-selftest", problem=pid, repeat=rep, in_tok=res["in_tok"], cached_tok=res["cached_tok"],
        out_tok=res["out_tok"], reasoning_tok=res["reasoning_tok"], wall_s=round(res["wall_s"],2), cost_usd=cost, passed=g["outcome"]=="pass",
        check=g["outcome"], tool_items=res["tool_items"], is_error=res["is_error"], error=res.get("error"))
    append_row(row); print(pid, rep, row["check"], row["tool_items"], row["wall_s"], flush=True)
jobs = [(p, r) for r in range(1,6) for p in PIDS]
with ThreadPoolExecutor(2) as ex: list(ex.map(job, jobs))
