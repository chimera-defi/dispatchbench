"""Run many candidate checks in one sanitized interpreter, one forked child per candidate.

Usage: python3 -I bench/batch_exec.py <jobs.json> <work_dir>
Each job is {"code": str, "func": str, "cases": [...], "wall_s": float}. Prints a JSON
list of {"results": list | None, "status": "ok" | "timeout" | "crash:..."} to stdout.
"""
import ast, fcntl, json, math, os, resource, runpy, shutil, signal, stat, sys, time, traceback

MEM_BYTES = 2 * 1024 ** 3
_, jobs_path, work_dir = sys.argv[:3]


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_jobs(jobs):
    """Refuse a malformed job list up front instead of crashing or killing on a zero budget."""
    if not isinstance(jobs, list):
        raise SystemExit("batch_exec: jobs must be a JSON list")
    for i, job in enumerate(jobs):
        if not isinstance(job, dict):
            raise SystemExit(f"batch_exec: job {i} must be a JSON object")
        for key in ("code", "func", "cases", "wall_s"):
            if key not in job:
                raise SystemExit(f"batch_exec: job {i} misses {key}")
        if not isinstance(job["code"], str):
            raise SystemExit(f"batch_exec: job {i}: code must be a string")
        if not isinstance(job["func"], str) or not job["func"]:
            raise SystemExit(f"batch_exec: job {i}: func must be a non-empty string")
        if not isinstance(job["cases"], list):
            raise SystemExit(f"batch_exec: job {i}: cases must be a list")
        if not _number(job["wall_s"]) or job["wall_s"] <= 0:
            raise SystemExit(f"batch_exec: job {i}: wall_s must be a positive finite number")


def write_output(data, out_dir, out_name,
                 _dump=json.dump, _fdopen=os.fdopen, _replace=os.replace, _stat=os.stat,
                 _open=os.open, _urandom=os.urandom, _getpid=os.getpid, _isreg=stat.S_ISREG):
    out_dir_fd = os.open(out_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        try:
            st = _stat(out_name, dir_fd=out_dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            st = None
        if st is not None and (not _isreg(st.st_mode) or st.st_nlink > 1):
            data = {"load_error": "refusing to write through an unsafe output path"}
        for _ in range(100):
            tmp = f".{out_name}.{_getpid()}.{_urandom(8).hex()}.tmp"
            try:
                fd = _open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=out_dir_fd)
                break
            except FileExistsError:
                continue
        else:
            raise OSError("cannot create a temporary output file")
        with _fdopen(fd, "w") as f:
            _dump(data, f)
        _replace(tmp, out_name, src_dir_fd=out_dir_fd, dst_dir_fd=out_dir_fd)
    finally:
        os.close(out_dir_fd)


def run_job(job, d):
    # Pins captured before any candidate code runs: candidate code in this process
    # can rewrite module globals, so the trusted writer, clock and json keep refs.
    _dumps, _loads = json.dumps, json.loads
    _pf = time.perf_counter
    _fe = traceback.format_exc
    _wo = write_output
    src = os.path.join(d, "src.py")
    sys.argv = [src]
    cases = job["cases"]
    try:
        ns = runpy.run_path(src, run_name="candidate")
        f = ns[job["func"]]
    except BaseException as e:
        _wo({"load_error": f"{type(e).__name__}: {e}"[:300]}, d, "out.json")
        return
    res = []
    for args in cases:
        t = _pf()
        try:
            out = f(*args)
            res.append({"out": _loads(_dumps(out, default=list)), "s": _pf() - t})
        except BaseException as e:
            res.append({"err": f"{type(e).__name__}: {e}"[:200], "tb": _fe()[-300:], "s": _pf() - t})
    _wo(res, d, "out.json")


def wait_child(pid, deadline):
    while True:
        wpid, wst, ru = os.wait4(pid, os.WNOHANG)
        if wpid:
            return wst, False, ru.ru_utime + ru.ru_stime
        if time.monotonic() >= deadline:
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            end = time.monotonic() + 5
            while time.monotonic() < end:
                wpid, wst, ru = os.wait4(pid, os.WNOHANG)
                if wpid:
                    return wst, True, ru.ru_utime + ru.ru_stime
                time.sleep(0.01)
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
            return None, True, 0.0
        time.sleep(0.002)


def read_result(d, dirfd, errfd, wst, timed_out, child_cpu, cpu_soft):
    err_text = ""
    if not timed_out:
        os.lseek(errfd, 0, os.SEEK_SET)
        chunks = []
        while True:
            chunk = os.read(errfd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
            if sum(len(c) for c in chunks) > 65536:
                break
        err_text = b"".join(chunks).decode("utf-8", "replace")
    rc = None if wst is None else os.waitstatus_to_exitcode(wst)
    if timed_out:
        return None, "timeout"
    # A candidate can raise SIGKILL/SIGXCPU or write to stderr itself, so only the
    # CPU actually consumed proves the resource limit fired.
    if rc in (-9, -24) and child_cpu >= cpu_soft:
        return None, "timeout"
    if rc in (-9, -24):
        return None, f"crash:rc={rc} {err_text.strip()[-200:]}"
    try:
        st = os.stat("out.json", dir_fd=dirfd, follow_symlinks=False)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
            raise OSError("refusing to read a linked or non-regular sandbox output")
        fd = os.open("out.json", os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), dir_fd=dirfd)
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or fst.st_nlink > 1:
            raise OSError("refusing to read a linked or non-regular sandbox output")
        with os.fdopen(fd) as src:
            res = json.load(src)
    except FileNotFoundError:
        return None, f"crash:rc={rc} {err_text.strip()[-200:]}"
    except (OSError, ValueError) as exc:
        return None, f"crash:rc={rc} invalid sandbox output: {exc}"
    if isinstance(res, dict):
        return None, f"crash:{res.get('load_error', 'unexpected sandbox output')}"
    if not isinstance(res, list):
        return None, f"crash:rc={rc} unexpected sandbox output"
    return res, "ok"


def preload(jobs):
    """Import the standard modules the candidates use once, so forked children share them."""
    names = set()
    for job in jobs:
        try:
            tree = ast.parse(job["code"])
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
    # Importing a module runs its top-level code: keep what it prints (`import this`)
    # off the result stream. Copies go above fd 2, so a closed stdout or stderr stays closed.
    saved = {}
    for fd in (1, 2):
        try:
            saved[fd] = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 3)
        except OSError:
            saved[fd] = None
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        for name in sorted(names & sys.stdlib_module_names):
            try:
                __import__(name)
            except Exception:
                pass
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.flush()
    finally:
        if devnull not in saved:
            os.close(devnull)
        for fd, copy in saved.items():
            if copy is None:
                os.close(fd)
            else:
                os.dup2(copy, fd)
                os.close(copy)
    json.dumps([])
    warm = os.path.join(work_dir, "_warm.py")
    with open(warm, "w") as f:
        f.write("def f():\n    return 1\n")
    try:
        runpy.run_path(warm, run_name="candidate")
    finally:
        os.remove(warm)


def main():
    with open(jobs_path) as f:
        jobs = json.load(f)
    check_jobs(jobs)
    _wo_fallback = write_output  # bound before any candidate code runs (forked children inherit it)
    preload(jobs)
    out = []
    for i, job in enumerate(jobs):
        d = os.path.abspath(os.path.join(work_dir, f"j{i}"))
        os.mkdir(d)
        with open(os.path.join(d, "src.py"), "w") as f:
            f.write(job["code"])
        with open(os.path.join(d, "cases.json"), "w") as f:
            json.dump(job["cases"], f)
        dirfd = os.open(d, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        errfd = os.open("stderr", os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dirfd)
        pid = os.fork()
        if pid == 0:
            try:
                os.setsid()
                os.close(dirfd)
                devnull = os.open(os.devnull, os.O_RDWR)
                os.dup2(devnull, 0)
                os.dup2(devnull, 1)
                os.dup2(errfd, 2)
                if devnull > 2:
                    os.close(devnull)
                if errfd > 2:
                    os.close(errfd)
                os.chdir(d)
                cpu_s = job["wall_s"]
                resource.setrlimit(resource.RLIMIT_AS, (MEM_BYTES, MEM_BYTES))
                resource.setrlimit(resource.RLIMIT_CPU, (int(cpu_s) + 1, int(cpu_s) + 2))
                run_job(job, d)
            except BaseException as e:
                try:
                    _wo_fallback({"load_error": f"{type(e).__name__}: {e}"[:300]}, d, "out.json")
                except BaseException:
                    pass
            os._exit(0)
        deadline = time.monotonic() + job["wall_s"]
        wst, timed_out, child_cpu = wait_child(pid, deadline)
        # A candidate can leave background children behind after a normal exit too;
        # reap its whole session group, as the single-case sandbox does. The child
        # has already been reaped, so never fall back to os.kill(pid): that pid may
        # be recycled. The group id stays reserved while any member is alive, so an
        # empty group simply raises ESRCH.
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass
        res, status = read_result(d, dirfd, errfd, wst, timed_out, child_cpu, int(job["wall_s"]) + 1)
        os.close(errfd)
        os.close(dirfd)
        shutil.rmtree(d, ignore_errors=True)
        out.append({"results": res, "status": status})
    json.dump(out, sys.stdout)
    sys.stdout.write("\n")


main()
