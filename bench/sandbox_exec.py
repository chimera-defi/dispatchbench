"""Runs inside the sandbox subprocess: python3 -I sandbox_exec.py <source.py> <func> <cases.json> <out.json> <out_wfd> <token>.
Loads <source.py>, calls <func>(*args) for each case, and sends {"token": ..., "results": [{"out": ..., "s": seconds} | {"err": "..."}]} over the pipe."""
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


def unsafe_out(out_dir_fd, out_name, p):
    try:
        st = p["stat"](out_name, dir_fd=out_dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return st is not None and (not p["isreg"](st.st_mode) or st.st_nlink > 1)


def send_result(wfd, data, token, _write=os.write, _close=os.close, _dumps=json.dumps, _exit=os._exit):
    payload = _dumps({"token": token, "results": data}, default=list).encode() + b"\n"
    view = memoryview(payload)
    while view:
        view = view[_write(wfd, view):]
    _close(wfd)
    _exit(0)


def main(src, func, cases_path, out_path, wfd, token):
    p = pins()
    sr = send_result  # bound before any candidate code runs
    out_dir, out_name = os.path.split(os.path.abspath(out_path))
    out_dir_fd = os.open(out_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    cases = p["load"](open(cases_path).read())
    sys.argv = [src]
    try:
        ns = p["run_path"](src, run_name="candidate")
        f = ns[func]
    except BaseException as e:
        sr(wfd, {"load_error": f"{type(e).__name__}: {e}"[:300]}, token)
    res = []
    for args in cases:
        t = p["pf"]()
        try:
            out = f(*args)
            res.append({"out": p["load"](p["dumps"](out, default=list)), "s": p["pf"]() - t})
        except BaseException as e:
            res.append({"err": f"{type(e).__name__}: {e}"[:200], "tb": p["format_exc"]()[-300:], "s": p["pf"]() - t})
    if unsafe_out(out_dir_fd, out_name, p):
        sr(wfd, {"load_error": "refusing to write through an unsafe output path"}, token)
    sr(wfd, res, token)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]), sys.argv[6])
