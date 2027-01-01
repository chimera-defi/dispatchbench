"""Grades one candidate source against one problem. No model calls.

Outcomes: pass | wrong | timeout | crash | no_code. Cases are generated from a fixed seed per problem.
Small cases (fixed + 300 random) run in one sandbox process; each large case runs in its own process with
limit max(2 s, 10 x reference time measured in the same sandbox)."""
import ctypes, hashlib, json, math, os, random, re, resource, select, shutil, signal, subprocess, sys, tempfile, time

from bench import problems
from bench.fsutil import read_regular
from bench.sandbox_env import sandbox_env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXEC = os.path.join(ROOT, "bench", "sandbox_exec.py")
EXPECTED_DIR = os.path.join(ROOT, "cache", "expected")
N_SMALL = 300
MEM_BYTES = 2 * 1024 ** 3


def _limits(cpu_s):
    def f():
        resource.setrlimit(resource.RLIMIT_AS, (MEM_BYTES, MEM_BYTES))
        resource.setrlimit(resource.RLIMIT_CPU, (int(cpu_s) + 1, int(cpu_s) + 2))
    return f


def _kill_group(p):
    try: os.killpg(p.pid, signal.SIGKILL)
    except OSError:
        if p.returncode is None:
            try: p.kill()
            except OSError: pass


def _enable_subreaper():
    try: ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)
    except Exception: pass


def _disable_subreaper():
    try: ctypes.CDLL(None).prctl(36, 0, 0, 0, 0)
    except Exception: pass


def _subreaper_enabled():
    value = ctypes.c_int()
    try:
        return ctypes.CDLL(None).prctl(37, ctypes.byref(value), 0, 0, 0) == 0 and bool(value.value)
    except Exception:
        return False


def _child_pids():
    me = os.getpid()
    out = []
    try: entries = os.listdir("/proc")
    except OSError: return out
    for name in entries:
        if not name.isdigit(): continue
        try:
            with open(f"/proc/{name}/stat", "rb") as f:
                rest = f.read().rsplit(b")", 1)[1].split()
            if int(rest[1]) == me:
                out.append(int(name))
        except (OSError, IndexError, ValueError): continue
    return out


def _kill_orphans(ignore=()):
    ignore = set(ignore)
    for _ in range(10):
        found = [pid for pid in _child_pids() if pid not in ignore]
        if not found: break
        for pid in found:
            try: os.kill(pid, signal.SIGKILL)
            except OSError: pass
            try: os.waitpid(pid, os.WNOHANG)
            except ChildProcessError: pass
        time.sleep(0.005)


def _clean(text, n):
    """Sandbox text is untrusted: scrub host-secret echoes before it can reach a grade row."""
    if not isinstance(text, str):
        text = str(text)
    from bench.run import scrub_secrets as scrub_host_secrets
    return scrub_host_secrets(text)[-n:]


MAX_RESULT_BYTES = 32 * 1024 * 1024


def _drain(rfd, buf):
    try:
        ready, _, _ = select.select([rfd], [], [], 0)
    except (OSError, ValueError):
        return
    if not ready:
        return
    try:
        chunk = os.read(rfd, 65536)
    except OSError:
        return
    if chunk and len(buf) <= MAX_RESULT_BYTES:
        buf.extend(chunk)


def _finish_payload(rfd, buf, timeout=0.2):
    deadline = time.monotonic() + timeout
    try:
        os.set_blocking(rfd, False)
    except OSError:
        pass
    while b"\n" not in buf and len(buf) <= MAX_RESULT_BYTES and time.monotonic() < deadline:
        try:
            chunk = os.read(rfd, 65536)
        except BlockingIOError:
            time.sleep(0.002)
            continue
        except OSError:
            break
        if not chunk:
            break
        buf.extend(chunk)
    if b"\n" not in buf or len(buf) > MAX_RESULT_BYTES:
        del buf[:]
        return b""
    line = bytes(buf).split(b"\n", 1)[0]
    del buf[:]
    return line


def _confined_command(src_path, func, cp, op, wfd, cwd):
    """Run the grader in an empty mount namespace and a private network namespace.

    Candidate code is untrusted.  Besides the case directory it sees only the
    interpreter, sandbox_exec.py and the candidate file; the host home, /etc,
    host /proc and the network are not available inside bubblewrap.
    """
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise SystemExit("bubblewrap (bwrap) is required to grade untrusted candidate code")
    py = os.path.realpath(sys.executable)
    exec_path = os.path.realpath(EXEC)
    src_real = os.path.realpath(src_path)
    cwd = os.path.realpath(cwd)
    args = [bwrap, "--unshare-user", "--unshare-ipc", "--unshare-net", "--unshare-uts", "--unshare-cgroup-try",
            "--unshare-pid", "--die-with-parent", "--new-session", "--dev", "/dev", "--proc", "/proc"]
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
    for path in (py, exec_path, src_real):
        if not inside(path):
            ro(path)
    args.extend(["--bind", cwd, cwd, "--chdir", cwd])
    return args + [py, "-I", exec_path, src_real, func, cp, op, str(wfd)]


def run_sandbox(src_path, func, cases, wall_s):
    """Returns (results | None, status) where status is ok | timeout | crash:<detail>.

    Results travel over a pipe this process opened before the candidate ran, never through
    out.json: the sandbox directory is candidate-writable, so code that wrote that file and
    exited was previously read as ok. ok needs a complete payload covering every case."""
    src_path = os.path.abspath(src_path)
    with tempfile.TemporaryDirectory(prefix="grade-") as d:
        cp, op = os.path.join(d, "cases.json"), os.path.join(d, "out.json")
        json.dump(cases, open(cp, "w"))
        so = open(os.path.join(d, "sandbox.out"), "w+", encoding="utf-8", errors="replace")
        se = open(os.path.join(d, "sandbox.err"), "w+", encoding="utf-8", errors="replace")
        rfd, wfd = os.pipe()
        try:
            was_subreaper = _subreaper_enabled()
            if not was_subreaper:
                _enable_subreaper()
            prior = _child_pids()
            token = os.urandom(16).hex()
            rusage0 = resource.getrusage(resource.RUSAGE_CHILDREN)
            p = subprocess.Popen(_confined_command(src_path, func, cp, op, wfd, d), cwd=d, env=sandbox_env(),
                                 stdin=subprocess.PIPE, stdout=so, stderr=se, text=True,
                                 preexec_fn=_limits(wall_s), start_new_session=True, pass_fds=(wfd,))
            try:
                p.stdin.write(token + "\n")
                p.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            os.close(wfd)
            buf = bytearray()
            timed_out = False
            deadline = time.monotonic() + wall_s
            try:
                while p.poll() is None:
                    if time.monotonic() >= deadline:
                        timed_out = True
                        break
                    _drain(rfd, buf)
                    time.sleep(0.002)
                if timed_out:
                    _kill_group(p)
                    try:
                        p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        p.kill(); p.wait()
                    so.close(); se.close()
                    return None, "timeout"
                # Drain whatever is already buffered; keep this bounded because a surviving
                # child can inherit the write end and hold the pipe open forever.
                drain_deadline = time.monotonic() + 0.2
                try:
                    os.set_blocking(rfd, False)
                except OSError:
                    pass
                while len(buf) <= MAX_RESULT_BYTES and time.monotonic() < drain_deadline:
                    if b"\n" in buf:
                        break
                    try:
                        chunk = os.read(rfd, 65536)
                    except BlockingIOError:
                        time.sleep(0.002)
                        continue
                    except OSError:
                        break
                    if not chunk:
                        break
                    buf.extend(chunk)
                so.seek(0); stdout = so.read()
                se.seek(0); stderr = se.read()
                r = subprocess.CompletedProcess(p.args, p.poll(), stdout, stderr)
            finally:
                _kill_group(p)
                _kill_orphans(prior)
                so.close(); se.close()
            cpu_soft = int(wall_s) + 1
            rusage1 = resource.getrusage(resource.RUSAGE_CHILDREN)
            child_cpu = (rusage1.ru_utime - rusage0.ru_utime) + (rusage1.ru_stime - rusage0.ru_stime)
            if r.returncode in (-9, -24) and child_cpu >= cpu_soft:
                return None, "timeout"
            payload = _finish_payload(rfd, buf)
            if not payload:
                return None, f"crash:rc={r.returncode} {_clean(r.stderr, 200)}"
            try:
                message = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                return None, f"crash:rc={r.returncode} invalid sandbox output: {exc}"
            if not isinstance(message, dict):
                return None, f"crash:rc={r.returncode} unexpected sandbox output"
            res = message.get("results")
            if isinstance(res, dict):
                why = res.get("load_error")
                return None, f"crash:{_clean(why, 300) if isinstance(why, str) else 'unexpected sandbox output'}"
            if not isinstance(res, list):
                return None, f"crash:rc={r.returncode} unexpected sandbox output"
            if len(res) != len(cases):
                return None, f"crash:rc={r.returncode} sandbox returned {len(res)} results, expected {len(cases)}"
            if message.get("token") != token:
                return None, f"crash:rc={r.returncode} unexpected sandbox output"
            if r.returncode != 0:
                return None, f"crash:rc={r.returncode} {_clean(r.stderr, 200)}"
            return res, "ok"
        finally:
            if not was_subreaper:
                _disable_subreaper()
            os.close(rfd)


def _norm(x):
    return json.loads(json.dumps(x, default=list))


def _same(a, b):
    """Exact JSON value equality: booleans are not numbers and ints are not floats."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def cases_for(pid):
    m = problems.load(pid); rng = random.Random(f"{pid}-v1")
    small = [list(a) for a in m.fixed()] + [list(m.small(rng)) for _ in range(N_SMALL)]
    big = [list(a) for a in m.big(rng)]
    return small, big


def _valid_expected(data, small, big):
    """A cache entry is usable only if it covers exactly this problem's generated cases."""
    return (isinstance(data, dict) and isinstance(data.get("small"), list) and isinstance(data.get("big"), list) and isinstance(data.get("ref_s"), list)
            and len(data["small"]) == len(small) and len(data["big"]) == len(big) and len(data["ref_s"]) == len(big)
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x >= 0 for x in data["ref_s"]))


def _refuse_symlinked_dirs(path):
    p = os.fspath(path)
    p = p if os.path.isabs(p) else os.path.join(os.getcwd(), p)
    drive, tail = os.path.splitdrive(p)
    acc = drive + os.sep
    for part in tail.split(os.sep):
        if not part or part == ".":
            continue
        if part == "..":
            acc = os.path.dirname(acc) or acc
            continue
        acc = os.path.join(acc, part)
        if os.path.islink(acc):
            raise OSError(f"refusing to write through symlinked directory {acc}")


def _write_json_atomic(fp, data):
    _refuse_symlinked_dirs(os.path.dirname(fp) or ".")
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(fp) + ".", dir=os.path.dirname(fp), text=True)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, fp)
    except BaseException:
        try: os.remove(tmp)
        except FileNotFoundError: pass
        raise


def expected_for(pid):
    """Reference outputs and reference timings, cached by the problem file's hash."""
    h = hashlib.sha256(open(problems.path(pid), "rb").read()).hexdigest()[:16]
    fp = os.path.join(EXPECTED_DIR, f"{pid}-{h}.json")
    small, big = cases_for(pid); m = problems.load(pid)
    if os.path.exists(fp):
        try:
            data = json.loads(read_regular(fp))
        except (OSError, ValueError):
            data = None
        if _valid_expected(data, small, big):
            return data
    exp_small = [_norm(m.ref(*a)) for a in small]
    exp_big, ref_s = [], []
    for a in big:
        res, st = run_sandbox(problems.path(pid), "ref", [a], 600)
        assert st == "ok" and "out" in res[0], (pid, st, res)
        exp_big.append(res[0]["out"]); ref_s.append(res[0]["s"])
    data = {"small": exp_small, "big": exp_big, "ref_s": ref_s}
    _refuse_symlinked_dirs(EXPECTED_DIR); os.makedirs(EXPECTED_DIR, exist_ok=True); _write_json_atomic(fp, data)
    return data


def _malformed(r, timed=False):
    """Why a sandbox result entry cannot be graded, or None."""
    if not isinstance(r, dict):
        return type(r).__name__
    if "err" in r:
        return None
    if "out" not in r:
        return "no out field"
    if timed and (isinstance(r.get("s"), bool) or not isinstance(r.get("s"), (int, float))):
        return "no time field"
    return None


def grade_source(pid, src_path):
    m = problems.load(pid)
    code = read_regular(src_path)
    if not re.search(rf"(?m)^[ \t]*(?:async[ \t]+)?def[ \t]+{re.escape(m.FUNC)}[ \t]*\(", code):
        return {"outcome": "no_code", "detail": "function definition not found"}
    exp = expected_for(pid); small, big = cases_for(pid)
    res, st = run_sandbox(src_path, m.FUNC, small, 60)
    if st != "ok":
        return {"outcome": "timeout" if st == "timeout" else "crash", "detail": f"small cases: {st}"[:300]}
    if len(res) != len(small):
        return {"outcome": "crash", "detail": f"small cases: sandbox returned {len(res)} results, expected {len(small)}"[:300]}
    for i, (r, e) in enumerate(zip(res, exp["small"])):
        if bad := _malformed(r):
            return {"outcome": "crash", "detail": f"small case {i}: malformed sandbox result {bad}", "case": i}
        if "err" in r:
            return {"outcome": "crash", "detail": f"small case {i}: {_clean(r['err'], 200)}", "case": i}
        if not _same(r["out"], e):
            return {"outcome": "wrong", "detail": f"small case {i}", "case": i}
    worst = 0.0
    for i, (a, e, rs) in enumerate(zip(big, exp["big"], exp["ref_s"], strict=True)):
        limit = max(2.0, 10 * rs)
        res, st = run_sandbox(src_path, m.FUNC, [a], limit + 10)
        if st != "ok":
            return {"outcome": "timeout" if st == "timeout" else "crash", "detail": f"large case {i}: {st}"[:300], "case": f"L{i}"}
        if len(res) != 1:
            return {"outcome": "crash", "detail": f"large case {i}: sandbox returned {len(res)} results, expected 1"[:300], "case": f"L{i}"}
        r = res[0]
        if bad := _malformed(r, timed=True):
            return {"outcome": "crash", "detail": f"large case {i}: malformed sandbox result {bad}", "case": f"L{i}"}
        if "err" in r:
            return {"outcome": "crash", "detail": f"large case {i}: {_clean(r['err'], 200)}", "case": f"L{i}"}
        if r["s"] > limit:
            return {"outcome": "timeout", "detail": f"large case {i}: {r['s']:.2f}s > limit {limit:.2f}s", "case": f"L{i}"}
        if not _same(r["out"], e):
            return {"outcome": "wrong", "detail": f"large case {i}", "case": f"L{i}"}
        worst = max(worst, r["s"] / limit)
    return {"outcome": "pass", "cases": len(small) + len(big), "worst_time_frac": round(worst, 3)}


def grade_text(pid, code):
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, prefix="cand-") as f:
        f.write(code); p = f.name
    try:
        return grade_source(pid, p)
    finally:
        os.remove(p)


USAGE = "usage: python3 -m bench.grade <problem> <source.py>"


def main(argv):
    if len(argv) != 3:
        print(USAGE, file=sys.stderr); return 2
    pid, src_path = argv[1], argv[2]
    if pid not in problems.IDS:
        print(f"grade: unknown problem {pid!r}\n{USAGE}", file=sys.stderr); return 2
    if os.path.islink(os.path.abspath(src_path)):
        print(f"grade: refusing a symlinked source {src_path}", file=sys.stderr); return 2
    if not os.path.isfile(src_path):
        print(f"grade: cannot read source {src_path}", file=sys.stderr); return 2
    try:
        result = grade_source(pid, src_path)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"grade: cannot read source {src_path}: {exc}", file=sys.stderr); return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
