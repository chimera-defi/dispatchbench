"""The batched visible check must not leave candidate background processes running."""
import os
import signal
import time

import pytest

from analysis import fast_gate
from bench import problems


def test_visible_batch_kills_background_children_on_normal_exit(tmp_path):
    pid = "p01_overlap_minutes"
    pidfile = tmp_path / "child.pid"
    code = (
        "import subprocess, sys\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],\n"
        "                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"open({str(pidfile)!r}, 'w').write(str(p.pid))\n"
        f"def {problems.load(pid).FUNC}(*args):\n"
        "    return None\n")
    fast_gate._visible_batch([(pid, code)])
    child = int(pidfile.read_text())
    for _ in range(40):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        # A killed child stays a zombie where PID 1 does not reap orphans.
        try:
            with open(f"/proc/{child}/stat") as stat:
                if stat.read().rsplit(")", 1)[1].split()[0] == "Z":
                    break
        except OSError:
            pass
        time.sleep(0.05)
    else:
        try:
            os.kill(child, signal.SIGKILL)
        except OSError:
            pass
        raise AssertionError("batched visible check left a candidate child running")


def test_verdict_reports_mismatched_and_malformed_results():
    from analysis import fast_gate
    from bench import problems

    pid = "p01_overlap_minutes"
    n = len(problems.load(pid).EXAMPLES)
    ok, detail = fast_gate._verdict(pid, [], "ok")
    assert not ok and f"sandbox returned 0 results, expected {n}" in detail
    ok, detail = fast_gate._verdict(pid, [{"out": None}] * (n + 1), "ok")
    assert not ok and f"sandbox returned {n + 1} results, expected {n}" in detail
    ok, detail = fast_gate._verdict(pid, [None] * n, "ok")
    assert not ok and "malformed result" in detail


def test_batch_exec_does_not_signal_reaped_child_when_group_is_gone(tmp_path):
    import json
    import subprocess
    import sys
    from pathlib import Path

    script = str(Path(__file__).resolve().parents[1] / "bench" / "batch_exec.py")
    jobs = tmp_path / "jobs.json"
    work = tmp_path / "work"
    work.mkdir()
    jobs.write_text(json.dumps([{"code": "def f(x):\n    return x + 1\n", "func": "f", "cases": [[1]], "wall_s": 5}]))
    marker = tmp_path / "killed.txt"
    wrapper = tmp_path / "wrap.py"
    wrapper.write_text(
        "import os, runpy, sys\n"
        "recorded = []\n"
        "os.killpg = lambda pid, sig: (_ for _ in ()).throw(ProcessLookupError('no such group'))\n"
        "os.kill = lambda pid, sig: recorded.append((pid, sig))\n"
        f"script = {script!r}\n"
        "sys.argv = [script, sys.argv[1], sys.argv[2]]\n"
        "runpy.run_path(script, run_name='__main__')\n"
        f"open({str(marker)!r}, 'w').write(repr(recorded))\n"
    )
    r = subprocess.run([sys.executable, "-I", str(wrapper), str(jobs), str(work)], capture_output=True, text=True, check=True)
    assert json.loads(r.stdout)[0]["status"] == "ok"
    assert marker.read_text() == "[]"


def test_batch_exec_preload_keeps_module_chatter_off_stdout(tmp_path):
    import json
    import subprocess
    import sys
    from pathlib import Path

    from bench.sandbox_env import sandbox_env

    script = str(Path(__file__).resolve().parents[1] / "bench" / "batch_exec.py")
    jobs = tmp_path / "jobs.json"
    work = tmp_path / "work"
    work.mkdir()
    # `import this` prints the Zen of Python at import time; preload imports it
    # once, so without the redirect its chatter lands ahead of the JSON result.
    jobs.write_text(json.dumps([{"code": "import this\ndef f(x):\n    return x + 1\n", "func": "f", "cases": [[1]], "wall_s": 5}]))
    r = subprocess.run([sys.executable, "-I", script, str(jobs), str(work)], capture_output=True, text=True, check=True, env=sandbox_env())
    data = json.loads(r.stdout)
    assert data[0]["status"] == "ok" and data[0]["results"][0]["out"] == 2
    again = tmp_path / "again"
    again.mkdir()
    r = subprocess.run(["sh", "-c", 'exec "$@" 2>&-', "sh", sys.executable, "-I", script, str(jobs), str(again)],
                       stdout=subprocess.PIPE, text=True, check=True, env=sandbox_env())
    assert json.loads(r.stdout)[0]["status"] == "ok"   # a caller that closed stderr still gets its result


def test_visible_verdict_compares_exact_json_types():
    pid = "p01_overlap_minutes"
    ok = [{"out": 5, "s": 0.0}, {"out": 0, "s": 0.0}, {"out": 5, "s": 0.0}]
    assert fast_gate._verdict(pid, ok, "ok")[0] is True
    for wrong in ([{"out": 5.0, "s": 0.0}, {"out": 0, "s": 0.0}, {"out": 5, "s": 0.0}],
                  [{"out": 5, "s": 0.0}, {"out": False, "s": 0.0}, {"out": 5, "s": 0.0}]):
        assert fast_gate._verdict(pid, wrong, "ok")[0] is False


def test_summary_rejects_malformed_results_row(monkeypatch):
    fast_gate.summary.cache_clear()
    monkeypatch.setattr(fast_gate, "read_bytes", lambda path: b'{"config":"sol61-high","phase":"exploratory","repeat":1,"key":"x","problem":"../outside"}\n')
    with pytest.raises(SystemExit, match="unknown problem"):
        fast_gate.summary()


def test_batch_exec_does_not_trust_candidate_stderr_or_self_signal_as_cpu_timeout(tmp_path):
    import json
    import subprocess
    import sys
    from pathlib import Path

    from bench.sandbox_env import sandbox_env

    script = str(Path(__file__).resolve().parents[1] / "bench" / "batch_exec.py")
    jobs = tmp_path / "jobs.json"
    work = tmp_path / "work"
    work.mkdir()
    code = "import os, signal, sys\ndef f(x):\n    sys.stderr.write('CPU time limit exceeded\\n')\n    os.kill(os.getpid(), signal.SIGKILL)\n"
    jobs.write_text(json.dumps([{"code": code, "func": "f", "cases": [[1]], "wall_s": 5}]))
    r = subprocess.run([sys.executable, "-I", script, str(jobs), str(work)], capture_output=True, text=True, env=sandbox_env())
    status = json.loads(r.stdout)[0]["status"]
    assert status.startswith("crash:rc=-9") and status != "timeout"


@pytest.mark.parametrize("sig", ["SIGKILL", "SIGXCPU"])
def test_batch_exec_ignores_out_json_left_by_a_self_signalled_candidate(tmp_path, sig):
    import json
    import subprocess
    import sys
    from pathlib import Path

    from bench.sandbox_env import sandbox_env

    script = str(Path(__file__).resolve().parents[1] / "bench" / "batch_exec.py")
    jobs = tmp_path / "jobs.json"
    work = tmp_path / "work"
    work.mkdir()
    code = (
        "import os, signal\n"
        "def f(x):\n"
        "    with open('out.json', 'w') as out:\n"
        "        out.write('[{\"out\": 1, \"s\": 0}]')\n"
        f"    os.kill(os.getpid(), signal.{sig})\n"
    )
    jobs.write_text(json.dumps([{"code": code, "func": "f", "cases": [[1]], "wall_s": 5}]))
    r = subprocess.run([sys.executable, "-I", script, str(jobs), str(work)], capture_output=True, text=True, env=sandbox_env())
    got = json.loads(r.stdout)[0]
    assert got["results"] is None and got["status"].startswith("crash:rc=-")
