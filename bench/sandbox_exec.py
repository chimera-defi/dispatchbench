"""Runs inside the sandbox subprocess: python3 -I sandbox_exec.py <source.py> <func> <cases.json> <out.json> <out_wfd>.

The candidate runs in a child process that has neither the result token (read from stdin), the result
pipe fd, nor the per-case nonce. A middle worker talks to it without a nonce, attaches its own nonce
and timing, then sends {"token": ..., "results": [{"out": ..., "s": seconds} | {"err": "..."}]} over the pipe."""
import json, os, runpy, stat, subprocess, sys, time, traceback

MAX_LINE = 32 * 1024 * 1024


def pins():
    # Captured before any candidate code runs. Candidate code runs in the candidate process
    # and can rewrite that module's globals through sys.modules["__main__"], so the
    # trusted writer, the clock and json keep their own references.
    return dict(
        dumpf=json.dump, dumps=json.dumps, fdopen=os.fdopen, replace=os.replace, stat=os.stat,
        open=os.open, urandom=os.urandom, getpid=os.getpid, isreg=stat.S_ISREG,
        load=json.loads, run_path=runpy.run_path, pf=time.perf_counter,
        format_exc=traceback.format_exc, sysexit=sys.exit, pipe=os.pipe,
        popp=subprocess.Popen, python=sys.executable, file=os.path.abspath(__file__),
        O_WRONLY=os.O_WRONLY, O_CREAT=os.O_CREAT, O_EXCL=os.O_EXCL,
    )


def send_result(wfd, data, token, _write=os.write, _close=os.close, _dumps=json.dumps, _exit=os._exit):
    payload = _dumps({"token": token, "results": data}, default=list).encode() + b"\n"
    view = memoryview(payload)
    while view:
        view = view[_write(wfd, view):]
    _close(wfd)
    _exit(0)


def candidate(src, func, req_fd, resp_fd):
    p = pins()
    req = p["fdopen"](req_fd, "r")
    resp = p["fdopen"](resp_fd, "w")
    sys.argv = [src]
    try:
        ns = p["run_path"](src, run_name="candidate")
        f = ns[func]
    except BaseException as e:
        resp.write(p["dumps"]({"load_error": f"{type(e).__name__}: {e}"[:300]}) + "\n")
        resp.flush()
        return
    for line in req:
        if not line.strip():
            continue
        try:
            msg = p["load"](line)
            args = msg["args"]
        except BaseException:
            continue
        t = p["pf"]()
        try:
            out = f(*args)
            out_norm = p["load"](p["dumps"](out, default=list))
            rec = {"out": out_norm, "s": p["pf"]() - t}
        except BaseException as e:
            rec = {"err": f"{type(e).__name__}: {e}"[:200],
                   "tb": p["format_exc"]()[-300:], "s": p["pf"]() - t}
        resp.write(p["dumps"](rec, default=list) + "\n")
        resp.flush()


def worker(src, func, req_fd, resp_fd):
    p = pins()
    req = p["fdopen"](req_fd, "r")
    resp = p["fdopen"](resp_fd, "w")
    c_req_r, c_req_w = p["pipe"]()
    c_resp_r, c_resp_w = p["pipe"]()
    child = p["popp"]([p["python"], "-I", p["file"], "--candidate", src, func, str(c_req_r), str(c_resp_w)],
                      stdin=subprocess.DEVNULL, close_fds=True, pass_fds=(c_req_r, c_resp_w))
    os.close(c_req_r)
    os.close(c_resp_w)
    c_req = p["fdopen"](c_req_w, "w")
    c_resp = p["fdopen"](c_resp_r, "r")
    for line in req:
        if not line.strip():
            continue
        try:
            msg = p["load"](line)
            nonce = msg["nonce"]
            args = msg["args"]
        except BaseException:
            continue
        t = p["pf"]()
        try:
            c_req.write(p["dumps"]({"args": args}, default=list) + "\n")
            c_req.flush()
        except BaseException:
            pass
        rec = None
        while True:
            cline = c_resp.readline(MAX_LINE + 1)
            if not cline:
                rc = child.wait()
                p["sysexit"](rc if rc else 1)
            try:
                cand_rec = p["load"](cline)
            except BaseException:
                continue
            if isinstance(cand_rec, dict) and any(k in cand_rec for k in ("load_error", "out", "err")):
                rec = cand_rec
                break
        elapsed = max(0.0, p["pf"]() - t)
        if "load_error" not in rec and ("out" in rec or "err" in rec):
            rec["s"] = elapsed
        rec["nonce"] = nonce
        resp.write(p["dumps"](rec, default=list) + "\n")
        resp.flush()
        if "load_error" in rec:
            return


def main(src, func, cases_path, out_path, wfd):
    p = pins()
    sr = send_result
    token = sys.stdin.readline().strip()
    if not token:
        p["sysexit"](2)
    req_r, req_w = p["pipe"]()
    resp_r, resp_w = p["pipe"]()
    proc = p["popp"]([p["python"], "-I", p["file"], "--worker", src, func, str(req_r), str(resp_w)],
                     stdin=subprocess.DEVNULL, close_fds=True, pass_fds=(req_r, resp_w))
    os.close(req_r)
    os.close(resp_w)
    req = p["fdopen"](req_w, "w")
    resp = p["fdopen"](resp_r, "r")
    cases = p["load"](open(cases_path).read())
    res = []
    for args in cases:
        nonce = p["urandom"](8).hex()
        req.write(p["dumps"]({"nonce": nonce, "args": args}, default=list) + "\n")
        req.flush()
        t = p["pf"]()
        while True:
            line = resp.readline(MAX_LINE + 1)
            elapsed = max(0.0, p["pf"]() - t)
            if not line:
                rc = proc.wait()
                p["sysexit"](rc if rc else 1)
            try:
                rec = p["load"](line)
            except (UnicodeDecodeError, ValueError):
                continue
            if isinstance(rec, dict) and rec.get("nonce") == nonce:
                break
        if "load_error" in rec:
            sr(wfd, {"load_error": rec["load_error"]}, token)
        if "out" in rec:
            res.append({"out": rec["out"], "s": elapsed})
        elif "err" in rec:
            res.append({"err": rec["err"], "tb": rec.get("tb", ""), "s": elapsed})
        else:
            rc = proc.wait()
            p["sysexit"](rc if rc else 1)
    sr(wfd, res, token)


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        worker(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
    elif sys.argv[1] == "--candidate":
        candidate(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
    else:
        main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]))
