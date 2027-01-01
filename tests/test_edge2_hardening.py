"""Malformed CLI arguments, cache rows, replies and token counts fail cleanly instead of with a traceback."""
import json
import subprocess
import sys

import pytest

from bench import arms, grade, grade_all, inkling_export, run, selftest
from bench.agentic import run as A
from tools import codex_limits, review_track


def test_priced_returns_none_when_token_counts_overflow():
    assert run._priced(lambda: 1_000_000 * 2.5) == 2.5
    assert run._priced(lambda: 10 ** 400 * 2.5) is None
    assert run._priced(lambda: 1e308 * 10) is None
    assert run._priced(lambda: -1.0) is None


def test_claude_spend_tolerates_non_string_cost_kind(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps({"cost_kind": 5, "cost_usd": 1.0}))
    (tmp_path / "b.json").write_text(json.dumps({"cli": "claude", "cost_usd": 0.5}))
    assert run.claude_spend(str(tmp_path)) == 0.5


def test_grade_cli_rejects_bad_arguments(tmp_path, capsys):
    assert grade.main(["grade"]) == 2
    assert grade.main(["grade", "p99_nope", str(tmp_path / "x.py")]) == 2
    assert "unknown problem" in capsys.readouterr().err
    assert grade.main(["grade", "p01_overlap_minutes", str(tmp_path / "missing.py")]) == 2
    assert "cannot read source" in capsys.readouterr().err


@pytest.mark.parametrize("row, msg", [
    ({"ts": "t", "config": "c", "problem": "p01_overlap_minutes", "error": 5}, "error must be a string"),
    ({"ts": "t", "config": "c", "problem": "p01_overlap_minutes", "previous_attempt": []}, "previous_attempt must be an object"),
    ({"ts": "t", "config": "c", "problem": "p99_nope"}, "unknown problem"),
    ({"ts": 1, "config": "c", "problem": "p01_overlap_minutes"}, "ts must be a string"),
])
def test_grade_all_rejects_malformed_entries(row, msg):
    with pytest.raises(SystemExit, match=msg):
        grade_all.check_row(row, "entry", required=("ts", "config", "problem"))


def test_grade_all_reports_failed_grader_without_traceback(monkeypatch):
    def boom(*a, **kw):
        raise subprocess.CalledProcessError(2, a[0], output="", stderr="")
    monkeypatch.setattr(grade_all.subprocess, "run", boom)
    with pytest.raises(SystemExit, match=r"bench.grade failed for p01_overlap_minutes \(rc=2\)$"):
        grade_all.grade_text("p01_overlap_minutes", "def f(): pass")


def test_review_key_requires_string_outcome(tmp_path, monkeypatch):
    key = tmp_path / "key.json"
    key.write_text(json.dumps({"rv01": {"problem": "p01_overlap_minutes", "outcome": None}}))
    monkeypatch.setattr(review_track, "KEY", str(key))
    monkeypatch.setattr(review_track, "OUT", str(tmp_path / "out"))
    with pytest.raises(SystemExit, match="string problem and outcome"):
        review_track.grade_replies("tester", str(tmp_path))


def test_review_check_needs_an_answer_file():
    failed, detail, said = review_track.check({"problem": "p01_overlap_minutes"}, {"call": "f(1)", "expected": "1"})
    assert (failed, detail, said) == (False, "review item has no answer file", None)


def test_selftest_rejects_unknown_problem():
    r = subprocess.run([sys.executable, "-m", "bench.selftest", "p99_nope"], cwd=run.ROOT, capture_output=True, text=True)
    assert r.returncode == 2 and "unknown problem(s): p99_nope" in r.stderr


def test_selftest_check_rejects_non_allowlisted_problem_before_import():
    # check() is the ProcessPool target and a library entry point: it must apply the
    # same allowlist as the CLI instead of importing bench.problems.<pid> unchecked.
    for pid in ("__init__", "zzprobe", "../../etc/passwd", 123):
        with pytest.raises(ValueError, match="unknown problem"):
            selftest.check(pid)


def test_selftest_brute_agreement_skips_large_fixed_edge_cases(tmp_path, monkeypatch):
    src = tmp_path / "p01_overlap_minutes.py"
    src.write_text("f = None\n")

    class Fake:
        EXAMPLES = []
        FUNC = "f"
        WRONG = {}

        def fixed(self):
            return [(10**9,)]

        def small(self, rng):
            return (1,)

        def ref(self, x):
            return x

        def brute(self, x):
            assert x != 10**9
            return x

    pid = "p01_overlap_minutes"
    monkeypatch.setattr(selftest.problems, "IDS", [pid])
    monkeypatch.setattr(selftest.problems, "load", lambda _pid: Fake())
    monkeypatch.setattr(selftest.problems, "path", lambda _pid: str(src))
    monkeypatch.setattr(selftest, "expected_for", lambda _pid: None)
    monkeypatch.setattr(selftest, "grade_text", lambda _pid, _code: {"outcome": "pass"})
    assert selftest.check(pid)[1] == []


def test_inkling_export_rejects_missing_and_empty_run_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(inkling_export, "RES", str(tmp_path / "results"))
    with pytest.raises(SystemExit, match="run directory not found"):
        inkling_export.rows_for("primary", str(tmp_path / "missing"))
    empty = tmp_path / "empty"; empty.mkdir()
    with pytest.raises(SystemExit, match="no pNN.result.json files"):
        inkling_export.main(str(empty))
    (empty / "p01_overlap_minutes.result.json").write_text(json.dumps({"wall_s": "slow"}))
    with pytest.raises(SystemExit, match="wall_s must be a number"):
        inkling_export.rows_for("primary", str(empty))


def test_inkling_export_rejects_negative_wall_s(tmp_path, monkeypatch):
    monkeypatch.setattr(inkling_export, "RES", str(tmp_path / "results"))
    src = tmp_path / "src"; src.mkdir()
    (src / "p01_overlap_minutes.result.json").write_text(json.dumps({"wall_s": -60}))
    with pytest.raises(SystemExit, match="wall_s must be a finite non-negative number"):
        inkling_export.rows_for("primary", str(src))


def test_inkling_export_tolerates_non_object_rss_end(tmp_path, monkeypatch):
    monkeypatch.setattr(inkling_export, "RES", str(tmp_path / "results"))
    src = tmp_path / "src"; src.mkdir()
    (src / "p01_overlap_minutes.result.json").write_text(json.dumps({"wall_s": 1.0, "rss_end": [1]}))
    (src / "p01_overlap_minutes.raw.txt").write_text("RAW")
    rows = inkling_export.rows_for("primary", str(src))
    assert rows[0]["peak_rss_kib"] is None


def test_inkling_export_refuses_linked_raw_parent_and_writes_private_raw_output(tmp_path, monkeypatch):
    monkeypatch.setattr(inkling_export, "RES", str(tmp_path / "results"))
    src = tmp_path / "src"; src.mkdir()
    pid = "p01_overlap_minutes"
    (src / f"{pid}.result.json").write_text(json.dumps({"wall_s": 1.0}))
    (src / f"{pid}.raw.txt").write_text("RAW OUTPUT")
    outside = tmp_path / "outside"; outside.mkdir()
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "inkling").symlink_to(outside, target_is_directory=True)
    with pytest.raises(SystemExit, match="cannot create raw output directory"):
        inkling_export.rows_for("primary", str(src))
    assert list(outside.iterdir()) == []

    (tmp_path / "results" / "inkling").unlink()
    inkling_export.rows_for("primary", str(src))
    rawdir = tmp_path / "results" / "inkling" / "raw-primary"
    assert rawdir.stat().st_mode & 0o777 == 0o700
    raw = rawdir / f"{pid}.raw.txt"
    assert raw.stat().st_mode & 0o777 == 0o600 and raw.read_text() == "RAW OUTPUT"


def test_trim_export_rejects_malformed_rows(tmp_path, monkeypatch):
    cache = tmp_path / "trim"; cache.mkdir()
    monkeypatch.setattr(arms, "CACHE", str(cache))
    monkeypatch.setattr(arms, "OUT", str(tmp_path / "out.jsonl"))
    (cache / "a.json").write_text(json.dumps({"step": "s", "config": "c", "problem": "p", "round": "1"}))
    with pytest.raises(SystemExit, match="round must be an integer"):
        arms.export()
    (cache / "a.json").write_text("[1]")
    with pytest.raises(SystemExit, match="missing required fields"):
        arms.export()
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"step": "s", "config": "c", "problem": "p", "round": 1}))
    (cache / "a.json").unlink(); (cache / "a.json").symlink_to(outside)
    with pytest.raises(SystemExit, match="cannot read trim cache row"):
        arms.export()
    assert not (tmp_path / "out.jsonl").exists()


def test_trim_export_refuses_unreadable_history(tmp_path, monkeypatch):
    cache = tmp_path / "trim"; cache.mkdir()
    monkeypatch.setattr(arms, "CACHE", str(cache))
    out = tmp_path / "out.jsonl"
    monkeypatch.setattr(arms, "OUT", str(out))
    (cache / "a.json").write_text(json.dumps({"step": "s", "config": "c", "problem": "p", "round": 1}))
    out.write_bytes(b'{"step": "old"}\n\xff\n')
    with pytest.raises(SystemExit, match="cannot read"):
        arms.export()
    assert out.read_bytes() == b'{"step": "old"}\n\xff\n'


def test_agentic_export_rejects_non_string_cli(monkeypatch, tmp_path):
    cache = tmp_path / "cache"; cache.mkdir()
    monkeypatch.setattr(A, "CACHE", str(cache))
    (cache / "a.json").write_text(json.dumps({"key": "k", "config": "c", "task": "t", "repeat": 1, "cli": 7}))
    with pytest.raises(SystemExit, match="cli must be a string"):
        A.export(str(tmp_path / "out.jsonl"))


def test_codex_limits_appends_atomically(tmp_path, monkeypatch):
    path = tmp_path / "limits.json"
    path.write_text("[]")
    monkeypatch.setattr(codex_limits, "read_limits", lambda: {"primary": 1})
    codex_limits.main([str(path), "after"])
    rows = json.loads(path.read_text())
    assert len(rows) == 1 and rows[0]["label"] == "after" and rows[0]["primary"] == 1
    assert [p.name for p in tmp_path.iterdir()] == ["limits.json"]
