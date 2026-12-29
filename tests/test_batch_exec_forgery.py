"""Check result transport, job tagging and cleanup in the batch runner."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from bench.sandbox_env import sandbox_env

SCRIPT = str(Path(__file__).resolve().parents[1] / "bench" / "batch_exec.py")


def run(jobs, tmp_path):
    jobs_file = tmp_path / "jobs.json"
    work = tmp_path / "work"
    work.mkdir()
    jobs_file.write_text(json.dumps(jobs))
    r = subprocess.run([sys.executable, "-I", SCRIPT, str(jobs_file), str(work)],
                       capture_output=True, text=True, env=sandbox_env(), timeout=15)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)[0]


def test_written_out_json_plus_exit_is_not_a_result(tmp_path):
    code = ("import os\n"
            "def f(x):\n"
            "    open('out.json', 'w').write('[{\"out\": 1, \"s\": 0}]')\n"
            "    os._exit(0)\n")
    got = run([{"code": code, "func": "f", "cases": [[1]], "wall_s": 5}], tmp_path)
    assert got["results"] is None and got["status"].startswith("crash:rc=0")


def test_forged_out_json_is_ignored_even_when_the_function_returns(tmp_path):
    code = ("def f(x):\n"
            "    open('out.json', 'w').write('[{\"out\": 999, \"s\": 0}]')\n"
            "    return x + 1\n")
    got = run([{"code": code, "func": "f", "cases": [[1]], "wall_s": 5}], tmp_path)
    assert got["status"] == "ok"
    assert [row["out"] for row in got["results"]] == [2]


def test_a_forged_payload_must_cover_every_case(tmp_path):
    # Even a candidate that finds the result pipe (it shares this process) cannot pass
    # off a short payload as a result: the parent counts what it asked for.
    code = ("import os\n"
            "def f(x):\n"
            "    for fd in range(3, 32):\n"
            "        try:\n"
            "            os.write(fd, b'{\"results\": [{\"out\": 1, \"s\": 0}]}\\n')\n"
            "        except OSError:\n"
            "            pass\n"
            "    os._exit(0)\n")
    got = run([{"code": code, "func": "f", "cases": [[1], [2]], "wall_s": 5}], tmp_path)
    assert got["results"] is None
    assert "expected 2" in got["status"]


def test_a_normal_result_still_reports_ok(tmp_path):
    got = run([{"code": "def f(x):\n    return x + 1\n", "func": "f",
                "cases": [[1], [2]], "wall_s": 5}], tmp_path)
    assert got["status"] == "ok"
    assert [row["out"] for row in got["results"]] == [2, 3]


def test_an_error_during_load_is_reported_as_a_crash(tmp_path):
    got = run([{"code": "raise ValueError('boom')\n", "func": "f",
                "cases": [[1]], "wall_s": 5}], tmp_path)
    assert got["results"] is None and "ValueError: boom" in got["status"]


@pytest.mark.parametrize("extra", [{}, {"token": "é"}])
def test_forged_full_payload_on_the_result_pipe_is_rejected(tmp_path, extra):
    code = ("import os, json\n"
            "def f(x):\n"
            f"    extra = {extra!r}\n"
            "    payload = json.dumps({**extra, 'results': [{'out': 1, 's': 0}, {'out': 2, 's': 0}]}) + '\\n'\n"
            "    for fd in range(3, 32):\n"
            "        try:\n"
            "            os.write(fd, payload.encode())\n"
            "        except OSError:\n"
            "            pass\n"
            "    os._exit(0)\n")
    got = run([{"code": code, "func": "f", "cases": [[1], [2]], "wall_s": 5}], tmp_path)
    assert got["results"] is None and got["status"].startswith("crash:rc=0")


def test_a_setsid_fork_cannot_survive_or_hold_the_result_pipe(tmp_path):
    import os
    import time
    pidfile = tmp_path / "escaped.pid"
    code = ("import os, time\n"
            "reader, writer = os.pipe()\n"
            "pid = os.fork()\n"
            "if pid == 0:\n"
            "    os.setsid()\n"
            f"    open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
            "    os.write(writer, b'1')\n"
            "    time.sleep(30)\n"
            "    os._exit(0)\n"
            "os.close(writer)\n"
            "assert os.read(reader, 1) == b'1'\n"
            "def f(x):\n"
            "    os._exit(0)\n")
    start = time.monotonic()
    got = run([{"code": code, "func": "f", "cases": [[1]], "wall_s": 5}], tmp_path)
    assert got["results"] is None and got["status"].startswith("crash:rc=0")
    assert time.monotonic() - start < 10
    for _ in range(40):
        try:
            os.kill(int(pidfile.read_text()), 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("setsid fork escaped the batch sandbox")


def test_thread_and_subprocess_can_return_more_than_a_pipeful(tmp_path):
    code = """import subprocess, sys
from concurrent.futures import ThreadPoolExecutor

def f(n):
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(subprocess.check_output,
                             [sys.executable, '-c', 'print(42)']).result()
    return result.decode().strip() * n
"""
    n = 1024 * 1024
    got = run([{"code": code, "func": "f", "cases": [[n]], "wall_s": 5}], tmp_path)
    assert got["status"] == "ok"
    assert got["results"][0]["out"] == "42" * n


def test_exit_nonzero_after_complete_tagged_payload_is_crash(tmp_path):
    code = ("import sys, os, json\n"
            "def f(x):\n"
            "    fr = sys._getframe()\n"
            "    while fr and fr.f_code.co_name != 'run_job':\n"
            "        fr = fr.f_back\n"
            "    tok = fr.f_locals['token']; wfd = fr.f_locals['rfd']\n"
            "    payload = json.dumps({'token': tok, 'results': [{'out': 1, 's': 0}]}) + '\\n'\n"
            "    os.write(wfd, payload.encode())\n"
            "    os._exit(7)\n")
    got = run([{"code": code, "func": "f", "cases": [[1]], "wall_s": 5}], tmp_path)
    assert got["results"] is None and got["status"].startswith("crash:rc=7")
