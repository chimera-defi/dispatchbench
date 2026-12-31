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


def test_luna_rescue_rejects_malformed_rows(monkeypatch):
    from analysis import luna_rescue
    row = {"config": "luna-low", "problem": "p03_ledger", "phase": "main", "passed": True, "wall_s": 1.0, "cost_usd": 0.0}
    monkeypatch.setattr(luna_rescue, "function_rows", lambda: [row])
    monkeypatch.setattr(luna_rescue, "rescue_rows", lambda: [])
    with pytest.raises(SystemExit, match="repeat must be an integer"):
        luna_rescue.arms()


def test_luna_rescue_ignores_unselected_rows_before_validating(monkeypatch):
    from analysis import luna_rescue
    row = {"config": "luna-low", "problem": "p03_ledger", "phase": "main", "repeat": 1, "passed": True, "wall_s": 1.0, "cost_usd": 0.0}
    ignored = [
        {"phase": "warmup"},
        {"phase": "main", "problem": "p00_other"},
        {"phase": "main", "problem": "p03_ledger", "repeat": 6},
    ]
    monkeypatch.setattr(luna_rescue, "function_rows", lambda: [row] + ignored)
    monkeypatch.setattr(luna_rescue, "rescue_rows", lambda: [
        {"problem": "p00_other"},
        {"problem": "p03_ledger", "repeat": 6},
    ])
    monkeypatch.setattr(luna_rescue, "cost", lambda r: 0.0)
    # The single valid row cannot make 35 repetitions, so validate only that
    # the ignored malformed rows do not raise a malformed-row error.
    with pytest.raises(AssertionError):
        luna_rescue.arms()


def test_luna_rescue_rejects_missing_phase(monkeypatch):
    from analysis import luna_rescue
    row = {"config": "luna-low", "problem": "p03_ledger", "repeat": 1, "passed": True, "wall_s": 1.0, "cost_usd": 0.0}
    monkeypatch.setattr(luna_rescue, "function_rows", lambda: [row])
    monkeypatch.setattr(luna_rescue, "rescue_rows", lambda: [])
    with pytest.raises(SystemExit, match="phase must be a non-empty string"):
        luna_rescue.arms()
