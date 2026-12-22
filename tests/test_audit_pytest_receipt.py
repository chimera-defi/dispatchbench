"""Agentic pytest receipts must come from this trusted pytest run, not a stale or forged file."""
import json
from bench.agentic import run as A


class _FakePopen:
    def __init__(self, cmd, **kw):
        self.args = cmd
        self.returncode = 0
        self.pid = 0
        self.stdout = self.stderr = None

    def communicate(self, input=None, timeout=None):
        return "", ""


def _fake_receipt():
    return {
        "collected_ids": ["tests/test_x.py::test_x"],
        "reports": [
            {"id": "tests/test_x.py::test_x", "when": "setup", "outcome": "passed", "xfail": False},
            {"id": "tests/test_x.py::test_x", "when": "call", "outcome": "passed", "xfail": False},
            {"id": "tests/test_x.py::test_x", "when": "teardown", "outcome": "passed", "xfail": False},
        ],
        "deselected": [],
    }


def test_agentic_pytest_rejects_a_preexisting_valid_receipt(monkeypatch, tmp_path):
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps(_fake_receipt()))
    monkeypatch.setattr(A.subprocess, "Popen", lambda *a, **k: _FakePopen(*a, **k))
    monkeypatch.setattr(A, "_kill_group", lambda p: None)
    res = A.pytest(str(tmp_path), "tests")
    assert res["ok"] is False
    assert res["tail"].startswith("invalid pytest receipt")


def test_agentic_pytest_rejects_a_forged_receipt_written_during_the_run(monkeypatch, tmp_path):
    receipt = tmp_path / "receipt.json"

    def fake_popen(cmd, **kw):
        receipt.write_text(json.dumps(_fake_receipt()))
        return _FakePopen(cmd, **kw)

    monkeypatch.setattr(A.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(A, "_kill_group", lambda p: None)
    res = A.pytest(str(tmp_path), "tests")
    assert res["ok"] is False
    assert res["tail"].startswith("invalid pytest receipt")
