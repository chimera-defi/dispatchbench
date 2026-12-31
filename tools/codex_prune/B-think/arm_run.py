import json, os, stat, sys, tempfile, shutil, subprocess, time, re, threading
from concurrent.futures import ThreadPoolExecutor
from bench import problems, run as R, trim_probe as T
from bench.grade import grade_text
from bench.grade_all import extract
PIDS="p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
NUDGE="\n\nBefore writing code, list the edge cases and trace both examples by hand; then give the final code."
PR=json.load(open("results/prices.json"))["models"]["gpt-6-luna"]
OUT="arm_results.jsonl"; lock=threading.Lock()
VARIANTS={"B1":[], "B2":["-c","model_reasoning_summary=detailed"]}
def append_row(row):
    R._refuse_symlinked_dirs(os.path.dirname(os.path.abspath(OUT)) or ".")
    line=json.dumps(row)+"\n"
    fd=os.open(OUT, os.O_WRONLY|os.O_CREAT|os.O_APPEND|getattr(os,"O_NOFOLLOW",0), 0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink>1:
            raise OSError("refusing to write through a linked or non-regular results file")
        os.fchmod(fd, 0o600)
        with os.fdopen(fd,"w") as f:
            fd=None
            f.write(line)
    finally:
        if fd is not None: os.close(fd)
def job(v,pid,rep):
    prompt=R.prompt_for(pid)+NUDGE
    cwd=tempfile.mkdtemp(prefix="mrb-")
    cmd=[R.CODEX,"exec","-m","gpt-6-luna","-c","model_reasoning_effort=low"]+T.flags("noshell")+VARIANTS[v]+["-C",cwd,prompt]
    t=time.monotonic()
    with R.isolated_codex_env() as env:
        r=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=1200,env=env)
    wall=time.monotonic()-t
    shutil.rmtree(cwd,ignore_errors=True)
    p=R.parse_codex(r.stdout)
    code=extract(p["text"])
    g=grade_text(pid,code) if code.strip() else {"outcome":"no_code"}
    cost=((p["in_tok"]-p["cached_tok"])*PR["input"]+p["cached_tok"]*PR["cached_input"]+p["out_tok"]*PR["output"])/1e6
    row=dict(arm="B",config="luna-low-noshell-"+v,problem=pid,repeat=rep,in_tok=p["in_tok"],cached_tok=p["cached_tok"],out_tok=p["out_tok"],
      reasoning_tok=p["reasoning_tok"],wall_s=round(wall,2),cost_usd=cost,passed=g["outcome"]=="pass",check=g["outcome"],
      error=p["error"],stderr=R.scrub_secrets(r.stderr.strip()[-300:] if r.returncode or v=="B2" else ""))
    with lock: append_row(row)
    print(v,pid,rep,row["check"],p["out_tok"],p["reasoning_tok"],flush=True)
if __name__=="__main__":
    if len(sys.argv)!=2 or not sys.argv[1].strip():
        print("usage: python3 arm_run.py B1[,B2]",file=sys.stderr); sys.exit(2)
    variants=sys.argv[1].split(",")
    unknown=[v for v in variants if v not in VARIANTS]
    if unknown:
        print(f"unknown variant(s): {', '.join(unknown)}",file=sys.stderr); sys.exit(2)
    dup=[v for v in set(variants) if variants.count(v)>1]
    if dup:
        print(f"duplicate variant(s): {', '.join(sorted(dup))}",file=sys.stderr); sys.exit(2)
    jobs=[(v,p,r) for v in variants for r in range(1,6) for p in PIDS]
    with ThreadPoolExecutor(2) as ex: list(ex.map(lambda a: job(*a),jobs))
