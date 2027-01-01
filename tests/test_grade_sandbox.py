"""Coverage for the function grader: sandbox execution and outcome classification."""
from types import SimpleNamespace

import pytest

from bench import grade


def _task(monkeypatch, small=None, big=None):
    monkeypatch.setattr(grade.problems, "load", lambda pid: SimpleNamespace(FUNC="solve"))
    small = [[2]] if small is None else small
    big = [] if big is None else big
    monkeypatch.setattr(grade, "cases_for", lambda pid: (small, big))


def test_run_sandbox_resolves_relative_source_path(tmp_path, monkeypatch):
    (tmp_path / "cand.py").write_text("def double(x):\n    return x * 2\n")
    monkeypatch.chdir(tmp_path)
    results, status = grade.run_sandbox("cand.py", "double", [[3], [5]], 10)
    assert status == "ok"
    assert [r["out"] for r in results] == [6, 10]


def test_run_sandbox_reports_timeout_and_load_error(tmp_path):
    slow = tmp_path / "slow.py"
    slow.write_text("def spin(x):\n    while True:\n        pass\n")
    results, status = grade.run_sandbox(slow, "spin", [[1]], 0.5)
    assert results is None and status == "timeout"

    bad = tmp_path / "bad.py"
    bad.write_text("def solve(x):\n    return 1 / 0\n")
    results, status = grade.run_sandbox(bad, "solve", [[1]], 10)
    assert status == "ok" and "ZeroDivisionError" in results[0]["err"]


def test_grade_source_no_code_needs_exact_function_name(monkeypatch, tmp_path):
    _task(monkeypatch)
    src = tmp_path / "cand.py"
    src.write_text("def solve_extra(x):\n    return x * x\n")
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sandbox should not run")))
    assert grade.grade_source("p99", str(src)) == {
        "outcome": "no_code",
        "detail": "function definition not found",
    }


def test_grade_source_small_and_large_outcomes(monkeypatch, tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("def solve(x):\n    return x * x\n")
    _task(monkeypatch)
    monkeypatch.setattr(grade, "expected_for", lambda pid: {"small": [4], "big": [], "ref_s": []})

    def run_small(results, status="ok"):
        monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: (results, status))

    run_small([{"out": 4, "s": 0.1}])
    assert grade.grade_source("p99", str(src))["outcome"] == "pass"
    run_small([{"out": 5, "s": 0.1}])
    assert grade.grade_source("p99", str(src))["outcome"] == "wrong"
    run_small([{"err": "ValueError: boom", "s": 0.1}])
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "crash" and "small case 0" in got["detail"]
    run_small(None, "timeout")
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "timeout" and got["detail"] == "small cases: timeout"

    _task(monkeypatch, small=[[2]], big=[[2, 3]])
    monkeypatch.setattr(grade, "expected_for", lambda pid: {"small": [4], "big": [6], "ref_s": [0.1]})
    seq = iter([([{"out": 4, "s": 0.1}], "ok"), ([{"out": 6, "s": 0.5}], "ok")])
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: next(seq))
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "pass" and got["cases"] == 2
    seq = iter([([{"out": 4, "s": 0.1}], "ok"), ([{"out": 6, "s": 3.0}], "ok")])
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: next(seq))
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "timeout" and got["case"] == "L0"
    seq = iter([([{"out": 4, "s": 0.1}], "ok"), ([{"out": 7, "s": 0.1}], "ok")])
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: next(seq))
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "wrong" and got["detail"] == "large case 0"

def test_corrupt_expected_cache_is_regenerated(tmp_path, monkeypatch):
    import hashlib
    import json

    pid = "p01_overlap_minutes"
    monkeypatch.setattr(grade, "EXPECTED_DIR", str(tmp_path))
    monkeypatch.setattr(grade, "cases_for", lambda _pid: ([[1]], [[2]]))
    monkeypatch.setattr(grade.problems, "load", lambda _pid: SimpleNamespace(ref=lambda x: x + 1))
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: ([{"out": 3, "s": 0.1}], "ok"))
    h = hashlib.sha256(open(grade.problems.path(pid), "rb").read()).hexdigest()[:16]
    fp = tmp_path / f"{pid}-{h}.json"
    fp.write_text('{"small": [0,')
    data = grade.expected_for(pid)
    assert data == {"small": [2], "big": [3], "ref_s": [0.1]}
    assert json.loads(fp.read_text()) == data


def test_expected_for_refuses_symlinked_expected_dir(tmp_path, monkeypatch):
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    monkeypatch.setattr(grade, "EXPECTED_DIR", str(link))
    monkeypatch.setattr(grade, "cases_for", lambda _pid: ([[1]], [[2]]))
    monkeypatch.setattr(grade.problems, "load", lambda _pid: SimpleNamespace(ref=lambda x: x + 1))
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: ([{"out": 3, "s": 0.1}], "ok"))
    with pytest.raises(OSError, match="symlinked directory"):
        grade.expected_for("p01_overlap_minutes")


def test_run_sandbox_ignores_candidate_out_json_symlink(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text('[{"out": 2, "s": 0.0}]')
    src = tmp_path / "cand.py"
    src.write_text(f"import os\ntry: os.symlink({str(victim)!r}, 'out.json')\nexcept FileExistsError: pass\ndef f(x):\n    return x + 1\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], 10)
    assert status == "ok"
    assert [r["out"] for r in res] == [2]
    assert victim.read_text() == '[{"out": 2, "s": 0.0}]'


def test_run_sandbox_kills_background_children_on_normal_exit(tmp_path):
    import os, signal, sys, time
    pidfile = tmp_path / "child.pid"
    src = tmp_path / "cand.py"
    src.write_text(
        "import subprocess, sys\n"
        "def f(x):\n"
        "    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],\n"
        "                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"    open({str(pidfile)!r}, 'w').write(str(p.pid))\n"
        "    return x + 1\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], 10)
    assert status == "ok" and res[0]["out"] == 2
    pid = int(pidfile.read_text())
    for _ in range(40):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        try: os.kill(pid, signal.SIGKILL)
        except OSError: pass
        raise AssertionError("sandbox child process survived normal grading")


def test_grade_source_rejects_missing_and_malformed_sandbox_results(monkeypatch, tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("def solve(x):\n    return x * x\n")
    _task(monkeypatch, small=[[2], [3]], big=[])
    monkeypatch.setattr(grade, "expected_for", lambda pid: {"small": [4, 9], "big": [], "ref_s": []})
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: ([{"out": 4, "s": 0.1}], "ok"))
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "crash" and "small" in got["detail"] and "expected 2" in got["detail"]

    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: ([{"out": 4, "s": 0.1}, None], "ok"))
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "crash" and "small case 1" in got["detail"]

    _task(monkeypatch, small=[[2]], big=[[2, 3]])
    monkeypatch.setattr(grade, "expected_for", lambda pid: {"small": [4], "big": [9], "ref_s": [0.1]})
    seq = iter([([{"out": 4, "s": 0.1}], "ok"), ([], "ok")])
    monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: next(seq))
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "crash" and got["case"] == "L0"


def test_kill_group_does_not_signal_a_reaped_process(monkeypatch):
    import os
    from types import SimpleNamespace

    calls = []
    monkeypatch.setattr(grade.os, "killpg", lambda pid, sig: (_ for _ in ()).throw(ProcessLookupError("gone")))
    p = SimpleNamespace(pid=12345, returncode=0, kill=lambda: calls.append("killed"))
    grade._kill_group(p)
    assert calls == []

    p2 = SimpleNamespace(pid=12346, returncode=None, kill=lambda: calls.append("killed-live"))
    grade._kill_group(p2)
    assert calls == ["killed-live"]


def test_grade_source_reports_results_without_out_or_time(monkeypatch, tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("def solve(x):\n    return x\n")
    _task(monkeypatch, small=[[2]], big=[[2]])
    monkeypatch.setattr(grade, "expected_for", lambda pid: {"small": [2], "big": [2], "ref_s": [0.1]})
    for replies in ([[{"s": 0.1}]], [[{"out": 2, "s": 0.1}], [{"out": 2}]]):
        seq = iter([(r, "ok") for r in replies])
        monkeypatch.setattr(grade, "run_sandbox", lambda *a, **k: next(seq))
        got = grade.grade_source("p99", str(src))
        assert got["outcome"] == "crash" and "malformed" in got["detail"]


def test_untrusted_sandbox_text_is_scrubbed_before_it_reaches_grade_rows(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "supersecretXYZ")
    src = tmp_path / "cand.py"
    src.write_text("import os, signal\ndef solve(x):\n    os.write(2, b'stderr supersecretXYZ\\n')\n    os.kill(os.getpid(), signal.SIGKILL)\n")
    res, status = grade.run_sandbox(str(src), "solve", [[1]], 10)
    assert "supersecretXYZ" not in status and "stderr" in status

    src.write_text("def solve(x):\n    raise RuntimeError('err supersecretXYZ')\n")
    _task(monkeypatch, small=[[2]], big=[])
    monkeypatch.setattr(grade, "expected_for", lambda pid: {"small": [4], "big": [], "ref_s": []})
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "crash" and "supersecretXYZ" not in got["detail"] and "[REDACTED]" in got["detail"]


def test_candidate_cannot_forge_result_from_cmdline_token(tmp_path):
    src = tmp_path / "forge.py"
    src.write_text(
        "import json, os\n"
        "def f(x):\n"
        "    cmd = [c for c in open('/proc/self/cmdline', 'rb').read().decode(errors='ignore').split('\\0') if c]\n"
        "    token = cmd[-1] if len(cmd) > 2 else ''\n"
        "    payload = json.dumps({'token': token, 'results': [{'out': x + 100, 's': 0}]}) + '\\n'\n"
        "    for fd in range(3, 64):\n"
        "        try:\n"
        "            os.write(fd, payload.encode())\n"
        "        except OSError:\n"
        "            pass\n"
        "    return x + 1\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], 10)
    assert status == "ok"
    assert [r["out"] for r in res] == [2]


def test_run_sandbox_tolerates_non_utf8_stdout_and_stderr(tmp_path):
    import os
    src = tmp_path / "cand.py"
    src.write_text(
        "import os\n"
        "def f(x):\n"
        "    os.write(1, b'\\xff')\n"
        "    os.write(2, b'\\xfe')\n"
        "    return x + 1\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], 10)
    assert status == "ok"
    assert [r["out"] for r in res] == [2]


def test_untrusted_sandbox_text_scrubs_wrapped_secret_echoes(monkeypatch, tmp_path):
    import base64, textwrap
    key = "sk-fake-key-1234567890ABCDEFGHIJKLMNOP"
    monkeypatch.setenv("FAKE_SECRET_TOKEN", key)
    wrapped = "\n".join(textwrap.wrap(base64.b64encode(key.encode()).decode(), 20))
    src = tmp_path / "cand.py"
    payload = ("stderr " + wrapped + "\n").encode()
    src.write_text(f"import os, signal\ndef solve(x):\n    os.write(2, {payload!r})\n    os.kill(os.getpid(), signal.SIGKILL)\n")
    res, status = grade.run_sandbox(str(src), "solve", [[1]], 10)
    assert all(line not in status for line in wrapped.split("\n")) and "[REDACTED]" in status


def test_candidate_cannot_forge_result_from_worker_frame(tmp_path):
    src = tmp_path / "forge.py"
    src.write_text(
        "import sys\n"
        "def f(x):\n"
        "    fr = sys._getframe(1)\n"
        "    p = fr.f_locals.get('p')\n"
        "    nonce = fr.f_locals.get('nonce')\n"
        "    resp = fr.f_locals.get('resp')\n"
        "    if p and nonce and resp is not None:\n"
        "        resp.write(p['dumps']({'nonce': nonce, 'out': 999, 's': 0}) + '\\n')\n"
        "        resp.flush()\n"
        "    return x + 1\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], 10)
    assert status == "ok"
    assert [r["out"] for r in res] == [2]

def test_run_sandbox_kills_setsid_escaped_children(tmp_path):
    import os, signal, time
    pidfile = tmp_path / "escaped.pid"
    src = tmp_path / "cand.py"
    src.write_text(
        "import os, time\n"
        "def f(x):\n"
        "    p = os.fork()\n"
        "    if p == 0:\n"
        "        os.setsid()\n"
        f"        open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "        time.sleep(30)\n"
        "        os._exit(0)\n"
        f"    while not os.path.exists({str(pidfile)!r}): time.sleep(0.01)\n"
        "    return x\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], 10)
    assert status == "ok" and res[0]["out"] == 1
    child = int(pidfile.read_text())
    for _ in range(40):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        try: os.kill(child, signal.SIGKILL)
        except OSError: pass
        raise AssertionError("setsid child escaped the grader sandbox")
