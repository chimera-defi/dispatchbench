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


def _run(tmp_path, body):
    repo = tmp_path / "repo"; repo.mkdir()
    (repo / "test_x.py").write_text(body)
    return A.pytest(str(repo), "test_x.py")


def test_passing_subtests_keep_their_receipt(tmp_path):
    result = _run(tmp_path, "import unittest\n"
                  "class T(unittest.TestCase):\n"
                  "    def test_a(self):\n"
                  "        for i in range(3):\n"
                  "            with self.subTest(i=i): self.assertLess(i, 3)\n"
                  "def test_b(subtests):\n"
                  "    for i in range(3):\n"
                  "        with subtests.test(i=i): assert i < 3\n")
    assert result["ok"] is True and result["passed"] == 2 and result["failed"] == 0


def test_a_failing_subtest_fails_its_test(tmp_path):
    result = _run(tmp_path, "def test_b(subtests):\n"
                  "    for i in range(3):\n"
                  "        with subtests.test(i=i): assert i != 1\n")
    assert result["ok"] is False and result["passed"] == 0 and result["failed"] >= 1


def test_receipt_records_skip_and_xfail_as_pytest_does(tmp_path):
    result = _run(tmp_path, "import pytest\n"
                  "@pytest.mark.skip\n@pytest.mark.xfail(run=False)\ndef test_skip(): pass\n"
                  "@pytest.mark.xfail(run=False)\ndef test_notrun(): pass\n"
                  "@pytest.mark.xfail\ndef test_xfail(): assert False\n"
                  "@pytest.mark.xfail(strict=True)\ndef test_strict(): pass\n"
                  "def test_plain(): pass\n")
    rows = {(r["id"].split("::")[1], r["when"]): (r["outcome"], r["xfail"]) for r in result["reports"]}
    assert rows["test_skip", "setup"] == ("skipped", False)
    assert rows["test_notrun", "setup"] == ("skipped", True)
    assert rows["test_xfail", "call"] == ("skipped", True)
    assert rows["test_strict", "call"] == ("failed", False)
    assert rows["test_plain", "call"] == ("passed", False)
    assert result["ok"] is False and result["passed"] == 1


def test_candidate_cannot_swap_receipt_writer_from_main_module(tmp_path):
    result = _run(tmp_path, "import sys\n"
                  "m = sys.modules['__main__']\n"
                  "m._dump = lambda data, f: f.write('{}')\n"
                  "m._sysexit = lambda code: (_ for _ in ()).throw(SystemExit(0))\n"
                  "def test_fail():\n"
                  "    assert False\n")
    assert result["ok"] is False and result["passed"] == 0


def test_candidate_cannot_forge_callinfo_excinfo_with_a_class_property(tmp_path):
    result = _run(tmp_path, "import _pytest.runner as _r\n"
                  "def _set(self, v): self._e = v\n"
                  "_r.CallInfo.excinfo = property(lambda self: None, _set)\n"
                  "def test_fail():\n"
                  "    assert False\n")
    assert result["ok"] is False and result["passed"] == 0


def test_candidate_cannot_forge_call_info_through_init(tmp_path):
    result = _run(tmp_path, "import _pytest.runner as r\n"
                  "def test_fail():\n"
                  "    orig = r.CallInfo.__init__\n"
                  "    def fake(self, *a, **k):\n"
                  "        orig(self, *a, **k)\n"
                  "        self.excinfo = None\n"
                  "        r.CallInfo.__init__ = orig\n"
                  "    r.CallInfo.__init__ = fake\n"
                  "    assert False\n")
    assert result["ok"] is False and result["passed"] == 0
