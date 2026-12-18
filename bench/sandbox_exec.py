"""Runs inside the sandbox subprocess: python3 -I sandbox_exec.py <source.py> <func> <cases.json> <out.json>.
Loads <source.py>, calls <func>(*args) for each case, and writes [{"out": ..., "s": seconds} | {"err": "..."}]."""
import json, os, runpy, sys, time, traceback

src, func, cases_path, out_path = sys.argv[1:5]
cases = json.load(open(cases_path))
sys.argv = [src]


def write_output(data):
    # Candidate code runs in this process and can create a symlink at out_path;
    # never let the trusted writer follow it to an arbitrary host file.
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(out_path, flags, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)


try:
    ns = runpy.run_path(src, run_name="candidate")
    f = ns[func]
except BaseException as e:
    write_output({"load_error": f"{type(e).__name__}: {e}"[:300]}); sys.exit(0)
res = []
for args in cases:
    t = time.perf_counter()
    try:
        out = f(*args)
        res.append({"out": json.loads(json.dumps(out, default=list)), "s": time.perf_counter() - t})
    except BaseException as e:
        res.append({"err": f"{type(e).__name__}: {e}"[:200], "tb": traceback.format_exc()[-300:], "s": time.perf_counter() - t})
write_output(res)
