"""Runs inside the sandbox subprocess: python3 -I sandbox_exec.py <source.py> <func> <cases.json> <out.json>.
Loads <source.py>, calls <func>(*args) for each case, and writes [{"out": ..., "s": seconds} | {"err": "..."}]."""
import json, os, runpy, stat, sys, time, traceback


def pins():
    # Captured before any candidate code runs. Candidate code runs in this process
    # and can rewrite this module's globals through sys.modules["__main__"], so the
    # trusted writer, the clock and json keep their own references.
    return dict(
        dumpf=json.dump, dumps=json.dumps, fdopen=os.fdopen, replace=os.replace, stat=os.stat,
        open=os.open, urandom=os.urandom, getpid=os.getpid, isreg=stat.S_ISREG,
        load=json.loads, run_path=runpy.run_path, pf=time.perf_counter,
        format_exc=traceback.format_exc, sysexit=sys.exit,
        O_WRONLY=os.O_WRONLY, O_CREAT=os.O_CREAT, O_EXCL=os.O_EXCL,
    )


def write_output(data, out_dir_fd, out_name, p):
    # Candidate code runs in this process and controls out_path. Refuse to write
    # through a symlink or hard link, and write via the directory fd with an
    # atomic replace so a swapped path cannot redirect the trusted write.
    try:
        st = p["stat"](out_name, dir_fd=out_dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        st = None
    if st is not None and (not p["isreg"](st.st_mode) or st.st_nlink > 1):
        data = {"load_error": "refusing to write through an unsafe output path"}
    for _ in range(100):
        tmp = f".{out_name}.{p['getpid']()}.{p['urandom'](8).hex()}.tmp"
        try:
            fd = p["open"](tmp, p["O_WRONLY"] | p["O_CREAT"] | p["O_EXCL"], 0o600, dir_fd=out_dir_fd)
            break
        except FileExistsError:
            continue
    else:
        raise OSError("cannot create a temporary output file")
    with p["fdopen"](fd, "w") as f:
        p["dumpf"](data, f)
    p["replace"](tmp, out_name, src_dir_fd=out_dir_fd, dst_dir_fd=out_dir_fd)


def main(src, func, cases_path, out_path):
    p = pins()
    wo = write_output  # bound before any candidate code runs
    out_dir, out_name = os.path.split(os.path.abspath(out_path))
    out_dir_fd = os.open(out_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    cases = p["load"](open(cases_path).read())
    sys.argv = [src]
    try:
        ns = p["run_path"](src, run_name="candidate")
        f = ns[func]
    except BaseException as e:
        wo({"load_error": f"{type(e).__name__}: {e}"[:300]}, out_dir_fd, out_name, p)
        p["sysexit"](0)
    res = []
    for args in cases:
        t = p["pf"]()
        try:
            out = f(*args)
            res.append({"out": p["load"](p["dumps"](out, default=list)), "s": p["pf"]() - t})
        except BaseException as e:
            res.append({"err": f"{type(e).__name__}: {e}"[:200], "tb": p["format_exc"]()[-300:], "s": p["pf"]() - t})
    wo(res, out_dir_fd, out_name, p)
    try:
        os.close(out_dir_fd)
    except OSError:
        pass


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])
