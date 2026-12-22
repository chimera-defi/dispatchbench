"""The batched visible check must not leave candidate background processes running."""
import os
import signal
import time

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
