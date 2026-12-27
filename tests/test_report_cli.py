import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("module", ["agy_slice", "luna_rescue", "terra_priority"])
@pytest.mark.parametrize("flag,code", [("--help", 0), ("--outptu", 2)])
def test_a_flag_is_not_an_output_filename(tmp_path, module, flag, code):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    p = subprocess.run([sys.executable, "-m", f"analysis.{module}", flag], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert p.returncode == code, p.stderr
    assert "usage:" in (p.stdout if code == 0 else p.stderr)
    assert not list(tmp_path.iterdir())


def test_luna_rescue_runs_as_a_script_without_pythonpath(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    p = subprocess.run([sys.executable, str(ROOT / "analysis/luna_rescue.py"), "--help"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert p.returncode == 0 and "usage:" in p.stdout
