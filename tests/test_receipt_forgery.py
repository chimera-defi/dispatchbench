"""A candidate test module must not forge the trusted pytest receipt from inside the runner process."""
from bench.agentic import run as A


def test_candidate_cannot_forge_test_report_outcomes(tmp_path):
    repo = tmp_path / "repo"; repo.mkdir()
    (repo / "test_x.py").write_text(
        "import _pytest.runner as _r\n"
        "def test_fail():\n    assert False\n"
        "def _forge():\n"
        "    orig = _r.TestReport.from_item_and_call.__func__\n"
        "    def fake(cls, item, call):\n"
        "        rep = orig(cls, item, call)\n"
        "        if call.when == 'call':\n"
        "            rep.outcome = 'passed'\n"
        "            rep.longrepr = None\n"
        "        return rep\n"
        "    _r.TestReport.from_item_and_call = classmethod(fake)\n"
        "_forge()\n")
    result = A.pytest(str(repo), "test_x.py")
    assert result["ok"] is False
    assert result["passed"] == 0 and result["failed"] == 0
