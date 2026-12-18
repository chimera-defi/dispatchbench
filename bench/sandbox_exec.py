"""Runs inside the sandbox subprocess: python3 -I sandbox_exec.py <source.py> <func> <cases.json> <out.json>.
Loads <source.py>, calls <func>(*args) for each case, and writes [{"out": ..., "s": seconds} | {"err": "..."}]."""
import json, os, runpy, stat, sys, time, traceback

src, func, cases_path, out_path = sys.argv[1:5]
out_dir, out_name = os.path.split(os.path.abspath(out_path))
out_dir_fd = os.open(out_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
cases = json.load(open(cases_path))
sys.argv = [src]


def write_output(data):
    # Candidate code runs in this process and controls out_path. Refuse to write
    # through a symlink or hard link, and write via the directory fd with an
    # atomic replace so a swapped path cannot redirect the trusted write.
    try:
        st = os.stat(out_name, dir_fd=out_dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        st = None
    if st is not None and (not stat.S_ISREG(st.st_mode) or st.st_nlink > 1):
        data = {"load_error": "refusing to write through an unsafe output path"}
    for _ in range(100):
        tmp = f".{out_name}.{os.getpid()}.{os.urandom(8).hex()}.tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=out_dir_fd)
            break
        except FileExistsError:
            continue
    else:
        raise OSError("cannot create a temporary output file")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, out_name, src_dir_fd=out_dir_fd, dst_dir_fd=out_dir_fd)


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
