import json, os, sys, tempfile, shutil, subprocess, time, re, threading
from concurrent.futures import ThreadPoolExecutor
from bench import problems, run as R, trim_probe as T
from bench.grade import grade_text
from bench.grade_all import extract
PIDS="p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
NUDGE="\n\nBefore writing code, list the edge cases and trace both examples by hand; then give the final code."
PR=json.load(open("results/prices.json"))["models"]["gpt-6-luna"]
OUT="arm_results.jsonl"; lock=threading.Lock()
VARIANTS={"B1":[], "B2":["-c","model_reasoning_summary=detailed"]}
def job(v,pid,rep):
    prompt=R.prompt_for(pid)+NUDGE
    cwd=tempfile.mkdtemp(prefix="mrb-")
    cmd=[R.CODEX,"exec","-m","gpt-6-luna","-c","model_reasoning_effort=low"]+T.flags("noshell")+VARIANTS[v]+["-C",cwd,prompt]
    t=time.monotonic(); r=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=1200); wall=time.monotonic()-t
    shutil.rmtree(cwd,ignore_errors=True)
    p=R.parse_codex(r.stdout)
    code=extract(p["text"])
    g=grade_text(pid,code) if code.strip() else {"outcome":"no_code"}
    cost=((p["in_tok"]-p["cached_tok"])*PR["input"]+p["cached_tok"]*PR["cached_input"]+p["out_tok"]*PR["output"])/1e6
    row=dict(arm="B",config="luna-low-noshell-"+v,problem=pid,repeat=rep,in_tok=p["in_tok"],cached_tok=p["cached_tok"],out_tok=p["out_tok"],
      reasoning_tok=p["reasoning_tok"],wall_s=round(wall,2),cost_usd=cost,passed=g["outcome"]=="pass",check=g["outcome"],
      error=p["error"],stderr=r.stderr.strip()[-300:] if r.returncode or v=="B2" else "")
    with lock: open(OUT,"a").write(json.dumps(row)+"\n")
    print(v,pid,rep,row["check"],p["out_tok"],p["reasoning_tok"],flush=True)
if __name__=="__main__":
    jobs=[(v,p,r) for v in sys.argv[1].split(",") for r in range(1,6) for p in PIDS]
    with ThreadPoolExecutor(2) as ex: list(ex.map(lambda a: job(*a),jobs))
