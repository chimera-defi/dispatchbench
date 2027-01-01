"""Run many candidate checks in one sanitized interpreter, one forked child per candidate.

Usage: python3 -I bench/batch_exec.py <jobs.json> <work_dir>
Each job is {"code": str, "func": str, "cases": [...], "wall_s": float}. Prints a JSON
list of {"results": list | None, "status": "ok" | "timeout" | "crash:..."} to stdout.
"""
import ast, ctypes, fcntl, importlib.util, json, math, os, resource, runpy, secrets, select, shutil, signal, sys, time, traceback

MEM_BYTES = 2 * 1024 ** 3
# Results travel to the parent over a pipe the parent opened, never through a file: the
# sandbox directory is candidate-writable, so code that wrote out.json and called
# os._exit(0) was read as "ok". A job is "ok" only when a complete payload, covering
# every case that was asked for, reaches the parent.
MAX_RESULT_BYTES = 32 * 1024 * 1024
_, jobs_path, work_dir = sys.argv[:3]


_SCRUBBER = None
_SCRUB_ENV = dict(os.environ)


def _scrub(text):
    """Sandbox text is untrusted: scrub host-secret echoes before it reaches stdout."""
    global _SCRUBBER
    if not isinstance(text, str):
        return text
    try:
        if _SCRUBBER is None:
            _here = os.path.dirname(os.path.abspath(__file__))
            spec = importlib.util.spec_from_file_location("_batch_scrub_sandbox_env", os.path.join(_here, "sandbox_env.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _SCRUBBER = mod.scrub_secrets
        return _SCRUBBER(text, environ=_SCRUB_ENV)
    except Exception:
        return text


def _scrub_value(value):
    if isinstance(value, str):
        return _scrub(value)
    if isinstance(value, list):
        return [_scrub_value(v) for v in value]
    if isinstance(value, dict):
        return {_scrub_value(k) if isinstance(k, str) else k: _scrub_value(v) for k, v in value.items()}
    return value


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


def send_result(wfd, data, token, _write=os.write, _close=os.close, _dumps=json.dumps):
    """Hand this job's results to the parent over the pipe the parent opened.

    The token tags this job's payload. Candidate code shares the interpreter
    and can access the token, so it provides no authentication.
    """
    payload = _dumps({"token": token, "results": data}, default=list).encode() + b"\n"
    view = memoryview(payload)
    while view:
        view = view[_write(wfd, view):]
    _close(wfd)
    os._exit(0)


def finish_payload(rfd, buf, timeout=0.05):
    """Return the one payload line already written by the child, without blocking on a stray writer."""
    deadline = time.monotonic() + timeout
    # The job has exited. All of its remaining bytes are already buffered.
    os.set_blocking(rfd, False)
    while len(buf) <= MAX_RESULT_BYTES and time.monotonic() < deadline:
        if b"\n" in buf or not drain(rfd, buf):
            break
    line = bytes(buf).split(b"\n", 1)[0]
    del buf[:]
    if len(line) > MAX_RESULT_BYTES:
        return b""
    return line


def run_job(job, d, rfd, token):
    # Pins captured before any candidate code runs: candidate code in this process
    # can rewrite module globals, so the clock, json and the writer keep their refs.
    _dumps, _loads = json.dumps, json.loads
    _pf = time.perf_counter
    _fe = traceback.format_exc
    _send = send_result
    src = os.path.join(d, "src.py")
    sys.argv = [src]
    cases = job["cases"]
    try:
        ns = runpy.run_path(src, run_name="candidate")
        f = ns[job["func"]]
    except BaseException as e:
        _send(rfd, {"load_error": _scrub(f"{type(e).__name__}: {e}")[:300]}, token)
        return
    res = []
    for args in cases:
        t = _pf()
        try:
            out = f(*args)
            res.append({"out": _loads(_dumps(out, default=list)), "s": _pf() - t})
        except BaseException as e:
            res.append({"err": _scrub(f"{type(e).__name__}: {e}")[:200], "tb": _scrub(_fe())[-300:], "s": _pf() - t})
    _send(rfd, res, token)


def wait_child(pid, deadline, rfd, buf):
    """Wait for the child, reaping it and draining its result pipe as it fills up."""
    poller = select.poll()
    poller.register(rfd, select.POLLIN)
    while True:
        if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
            # Keep the leader's PID reserved until the group signal is sent.
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            _, wst, ru = os.wait4(pid, 0)
            return wst, False, ru.ru_utime + ru.ru_stime
        if time.monotonic() >= deadline:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                os.kill(pid, signal.SIGKILL)
            end = time.monotonic() + 5
            while time.monotonic() < end:
                wpid, wst, ru = os.wait4(pid, os.WNOHANG)
                if wpid:
                    return wst, True, ru.ru_utime + ru.ru_stime
                time.sleep(0.01)
            return None, True, 0.0
        # Wait for data only when the pipe is empty. A fixed sleep after
        # every read charges large results for hundreds of scheduler delays.
        if poller.poll(2) and not drain(rfd, buf):
            time.sleep(0.002)  # EOF before exit


def drain(rfd, buf):
    """Read one ready chunk, then let wait_child check the deadline again."""
    try:
        chunk = os.read(rfd, 65536)
    except OSError:
        return
    if chunk and len(buf) <= MAX_RESULT_BYTES:
        buf.extend(chunk)
    return bool(chunk)


def read_result(d, dirfd, errfd, rfd, buf, wst, timed_out, child_cpu, cpu_soft, n_cases, token):
    """Decide the status from what reached this process, never from a sandbox file."""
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
        err_text = _scrub(b"".join(chunks).decode("utf-8", "replace"))
    rc = None if wst is None else os.waitstatus_to_exitcode(wst)
    if timed_out:
        return None, "timeout"
    # A candidate can raise SIGKILL/SIGXCPU or write to stderr itself, so only the
    # CPU actually consumed proves the resource limit fired.
    if rc in (-9, -24) and child_cpu >= cpu_soft:
        return None, "timeout"
    if rc in (-9, -24):
        return None, f"crash:rc={rc} {err_text.strip()[-200:]}"
    payload = finish_payload(rfd, buf)
    if not payload:
        return None, f"crash:rc={rc} {err_text.strip()[-200:]}"
    try:
        message = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return None, f"crash:rc={rc} invalid sandbox output: {_scrub(str(exc))[:200]}"
    if not isinstance(message, dict):
        return None, f"crash:rc={rc} unexpected sandbox output"
    res = message.get("results")
    if isinstance(res, dict):
        return None, f"crash:{_scrub(str(res.get('load_error', 'unexpected sandbox output')))[:300]}"
    if not isinstance(res, list):
        return None, f"crash:rc={rc} unexpected sandbox output"
    if len(res) != n_cases:
        # The payload must account for every case, so a shortened list cannot pass.
        return None, f"crash:rc={rc} sandbox returned {len(res)} results, expected {n_cases}"
    if message.get("token") != token:
        return None, f"crash:rc={rc} unexpected sandbox output"
    if rc != 0:
        return None, f"crash:rc={rc} {err_text.strip()[-200:]}"
    return [_scrub_value(r) for r in res], "ok"


def _enable_subreaper():
    """Make orphaned descendants reparent here so an escaped fork can be reaped after a job."""
    try:
        ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)
    except Exception:
        pass


def _kill_orphans():
    """Kill and reap any children reparented to this process by a candidate that escaped its session."""
    me = os.getpid()
    for _ in range(10):
        found = []
        try:
            entries = os.listdir("/proc")
        except OSError:
            return
        for name in entries:
            if not name.isdigit():
                continue
            try:
                with open(f"/proc/{name}/stat", "rb") as f:
                    rest = f.read().rsplit(b")", 1)[1].split()
                if int(rest[1]) == me:
                    found.append(int(name))
            except (OSError, IndexError, ValueError):
                continue
        if not found:
            break
        for pid in found:
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
            try:
                os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                pass
        time.sleep(0.005)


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


def _confined_command():
    """Re-enter this runner inside bubblewrap before any candidate code is loaded."""
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise SystemExit("bubblewrap (bwrap) is required to run untrusted candidate code")
    py = os.path.realpath(sys.executable)
    script = os.path.realpath(__file__)
    jobs = os.path.realpath(jobs_path)
    work = os.path.realpath(work_dir)
    envscript = os.path.realpath(os.path.join(os.path.dirname(script), "sandbox_env.py"))
    args = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--dev", "/dev", "--proc", "/proc"]
    mounted = set()
    def ro(path):
        if os.path.exists(path) and path not in mounted:
            args.extend(["--ro-bind", path, path])
            mounted.add(path)
    for path in ("/usr", "/lib", "/lib64", "/bin"):
        ro(path)
    base = os.path.realpath(sys.base_prefix)
    if not (base == "/usr" or base.startswith("/usr/")):
        ro(base)
    covered = [root for root in ("/usr", base) if os.path.isdir(root)]
    def inside(path):
        return any(os.path.commonpath((path, root)) == root for root in covered)
    args.extend(["--tmpfs", "/tmp"])
    for path in (py, script, envscript, jobs):
        if not inside(path):
            ro(path)
    args.extend(["--bind", work, work, "--chdir", work])
    return args + [py, "-I", script, jobs, work]


def confine():
    if os.environ.get("DISPATCHBENCH_BATCH_SCRUBBED") == "1":
        here = os.path.dirname(os.path.abspath(__file__))
        spec = importlib.util.spec_from_file_location("_batch_confine_sandbox_env", os.path.join(here, "sandbox_env.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        clean = mod.sandbox_env()
        clean["DISPATCHBENCH_BATCH_CONFINED"] = os.environ.get("DISPATCHBENCH_BATCH_CONFINED", "1")
        clean["DISPATCHBENCH_BATCH_SCRUBBED"] = "1"
        os.environ.clear()
        os.environ.update(clean)
        return
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("_batch_confine_sandbox_env", os.path.join(here, "sandbox_env.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    env = mod.sandbox_env()
    env["DISPATCHBENCH_BATCH_SCRUBBED"] = "1"
    if os.environ.get("DISPATCHBENCH_BATCH_CONFINED") != "1":
        env["DISPATCHBENCH_BATCH_CONFINED"] = "1"
        cmd = _confined_command()
        os.execvpe(cmd[0], cmd, env)
    env["DISPATCHBENCH_BATCH_CONFINED"] = "1"
    py = os.path.realpath(sys.executable)
    os.execvpe(py, [py, "-I", os.path.realpath(__file__)] + sys.argv[1:], env)


def main():
    with open(jobs_path) as f:
        jobs = json.load(f)
    check_jobs(jobs)
    _send_fallback = send_result  # bound before any candidate code runs (forked children inherit it)
    _enable_subreaper()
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
        rfd, wfd = os.pipe()
        token = secrets.token_hex(16)
        pid = os.fork()
        if pid == 0:
            try:
                os.setsid()
                os.close(dirfd)
                os.close(rfd)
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
                run_job(job, d, wfd, token)
            except BaseException as e:
                try:
                    _send_fallback(wfd, {"load_error": _scrub(f"{type(e).__name__}: {e}")[:300]}, token)
                except BaseException:
                    pass
            os._exit(0)
        os.close(wfd)
        buf = bytearray()
        deadline = time.monotonic() + job["wall_s"]
        wst, timed_out, child_cpu = wait_child(pid, deadline, rfd, buf)
        _kill_orphans()
        res, status = read_result(d, dirfd, errfd, rfd, buf, wst, timed_out,
                                  child_cpu, int(job["wall_s"]) + 1, len(job["cases"]), token)
        os.close(errfd)
        os.close(rfd)
        os.close(dirfd)
        shutil.rmtree(d, ignore_errors=True)
        out.append({"results": res, "status": status})
    json.dump(out, sys.stdout)
    sys.stdout.write("\n")


confine()
main()
