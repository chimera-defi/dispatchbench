import json, math, os, sys, tempfile, shutil, threading
from concurrent.futures import ThreadPoolExecutor
from bench import run, problems
from bench.grade import grade_text
from bench.grade_all import extract
from bench import trim_probe as T
from bench.fsutil import jsonl_lines, read_regular
from bench.run import write_rows
ARM="D-effort-bare"; PIDS="p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
CFG={"luna-medium-bare":"medium","luna-high-bare":"high"}
try: _pr=json.loads(read_regular("results/prices.json"))
except (OSError, ValueError) as exc: raise SystemExit(f"arm_run: cannot read results/prices.json: {exc}")
try: P=_pr["models"]["gpt-6-luna"]
except (KeyError, TypeError) as exc: raise SystemExit("arm_run: prices.json has no gpt-6-luna prices")
for _k in ("input","cached_input","output"):
    _v=P.get(_k) if isinstance(P,dict) else None
    if isinstance(_v,bool) or not isinstance(_v,(int,float)) or _v<0 or not math.isfinite(_v):
        raise SystemExit(f"arm_run: price {_k} is missing or not a finite non-negative number")
OUT="arm_results.jsonl"; lock=threading.Lock()
done=set(); prior_lines=[]
if os.path.lexists(OUT):
    try:
        raw = read_regular(OUT)
    except OSError as exc:
        raise SystemExit(f"arm_run: cannot read {OUT}: {exc}")
    prior_lines = [line if line.endswith("\n") else line + "\n" for line in jsonl_lines(raw)]
    for line in prior_lines:
        if not line.strip():
            continue
        try: r = json.loads(line)
        except ValueError as exc: raise SystemExit(f"arm_run: invalid row in {OUT}: {exc}")
        if (not isinstance(r, dict) or not isinstance(r.get("config"), str)
                or not isinstance(r.get("problem"), str)
                or not isinstance(r.get("repeat"), int) or isinstance(r.get("repeat"), bool)):
            raise SystemExit(f"arm_run: invalid row in {OUT}")
        done.add((r["config"], r["problem"], r["repeat"]))
def _private_results():
    import stat as _stat
    run._refuse_symlinked_dirs(os.path.dirname(os.path.abspath(OUT)) or ".")
    try: fd=os.open(OUT, os.O_WRONLY|os.O_CREAT|getattr(os,"O_NOFOLLOW",0), 0o600)
    except OSError as exc: raise SystemExit(f"arm_run: cannot open results file {OUT}: {exc}")
    try:
        st=os.fstat(fd)
        if not _stat.S_ISREG(st.st_mode) or st.st_nlink>1: raise SystemExit(f"arm_run: results file {OUT} is linked or not regular")
        os.fchmod(fd, 0o600)
    finally: os.close(fd)
_private_results()
def cost(r): return ((r["in_tok"]-r["cached_tok"])*P["input"]+r["cached_tok"]*P["cached_input"]+r["out_tok"]*P["output"])/1e6
def job(a):
    cfg,pid,rep=a
    if (cfg,pid,rep) in done: return
    cwd=tempfile.mkdtemp(prefix="mrb-")
    try:
        res,_=run.call_codex("gpt-6-luna",CFG[cfg],run.prompt_for(pid),cwd,T.flags("noshell"))
    finally:
        shutil.rmtree(cwd,ignore_errors=True)
    code=extract(res.get("text"))
    g={"outcome":"harness_error"} if res["is_error"] and not code.strip() else (grade_text(pid,code) if code.strip() else {"outcome":"no_code"})
    row=dict(arm=ARM,config=cfg,problem=pid,repeat=rep,in_tok=res["in_tok"],cached_tok=res["cached_tok"],out_tok=res["out_tok"],reasoning_tok=res["reasoning_tok"],wall_s=round(res["wall_s"],2),cost_usd=None,passed=g["outcome"]=="pass",check=g["outcome"],error=res.get("error"),tool_items=res.get("tool_items"))
    row["cost_usd"]=cost(row)
    line = json.dumps(row) + "\n"
    with lock:
        prior_lines.append(line)
        write_rows(OUT, prior_lines)
        print(cfg,pid,rep,row["check"],row["in_tok"],row["out_tok"],flush=True)
jobs=[(c,p,r) for r in range(1,6) for c in CFG for p in PIDS]
with ThreadPoolExecutor(2) as ex: list(ex.map(job,jobs))
