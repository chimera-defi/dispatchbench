import json, os, sys, tempfile, shutil, threading
from concurrent.futures import ThreadPoolExecutor
from bench import run, problems
from bench.grade import grade_text
from bench.grade_all import extract
from bench import trim_probe as T
ARM="D-effort-bare"; PIDS="p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
CFG={"luna-medium-bare":"medium","luna-high-bare":"high"}
P=json.load(open("results/prices.json"))["models"]["gpt-6-luna"]
OUT="arm_results.jsonl"; lock=threading.Lock()
done=set()
if os.path.exists(OUT):
    for l in open(OUT): r=json.loads(l); done.add((r["config"],r["problem"],r["repeat"]))
def cost(r): return ((r["in_tok"]-r["cached_tok"])*P["input"]+r["cached_tok"]*P["cached_input"]+r["out_tok"]*P["output"])/1e6
def job(a):
    cfg,pid,rep=a
    if (cfg,pid,rep) in done: return
    res,_=run.call_codex("gpt-6-luna",CFG[cfg],run.prompt_for(pid),tempfile.mkdtemp(prefix="mrb-"),T.flags("noshell"))
    code=extract(res.get("text"))
    g={"outcome":"harness_error"} if res["is_error"] and not code.strip() else (grade_text(pid,code) if code.strip() else {"outcome":"no_code"})
    row=dict(arm=ARM,config=cfg,problem=pid,repeat=rep,in_tok=res["in_tok"],cached_tok=res["cached_tok"],out_tok=res["out_tok"],reasoning_tok=res["reasoning_tok"],wall_s=round(res["wall_s"],2),cost_usd=None,passed=g["outcome"]=="pass",check=g["outcome"],error=res.get("error"),tool_items=res.get("tool_items"))
    row["cost_usd"]=cost(row)
    with lock: open(OUT,"a").write(json.dumps(row)+"\n"); print(cfg,pid,rep,row["check"],row["in_tok"],row["out_tok"],flush=True)
jobs=[(c,p,r) for r in range(1,6) for c in CFG for p in PIDS]
with ThreadPoolExecutor(2) as ex: list(ex.map(job,jobs))
