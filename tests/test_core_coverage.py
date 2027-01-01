"""Focused coverage for previously untested core helpers: ignore matching, completion and verdict parsing, stall-aware medians, page-integrity findings."""
import json
from pathlib import Path

import pytest

from analysis import astra_neon, landcheck, raw_runs
from bench import grade_all
from tools import review_track


def test_raw_runs_ignored_single_component_directory_patterns():
    # A trailing slash with no inner slash still matches a directory at any depth, but not a plain file of that name.
    pats = ["artifacts/", "cache/tmp/", "*.log", "!keep.log", "/rootonly"]
    assert raw_runs.ignored(Path("artifacts/a.txt"), False, pats)
    assert raw_runs.ignored(Path("artifacts"), True, pats)
    assert not raw_runs.ignored(Path("artifacts"), False, pats)
    assert raw_runs.ignored(Path("cache/tmp/x.json"), False, pats)
    assert raw_runs.ignored(Path("sub/a.log"), False, pats)
    assert not raw_runs.ignored(Path("sub/keep.log"), False, pats)
    assert raw_runs.ignored(Path("rootonly"), True, pats)
    assert not raw_runs.ignored(Path("x/rootonly"), False, pats)


def test_raw_runs_published_files_skips_ignored_dirs_and_untracked_ok(tmp_path):
    (tmp_path / ".gitignore").write_text("build/\n*.tmp\n")
    for rel, body in (("build/out.bin", "x"), ("keep.txt", "y"), ("skip.tmp", "z"), ("sub/__pycache__/m.pyc", "w")):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    found = [p.relative_to(tmp_path).as_posix() for p in raw_runs.published_files(tmp_path, tmp_path)]
    assert found == [".gitignore", "keep.txt"]


def test_grade_all_extract_handles_crlf_and_case_insensitive_fences():
    crlf = "intro\r\n```Python\r\ndef f():\r\n    return 1\r\n```\r\nend"
    assert grade_all.extract(crlf) == "def f():\r\n    return 1\r\n"
    assert grade_all.extract("```py\nfirst\n```\n```\nlast\n```") == "last\n"
    assert grade_all.extract("plain code") == "plain code"
    assert grade_all.extract(None) == ""


def test_review_track_verdict_parses_crlf_and_case_insensitive_json():
    text = 'reasoning\r\n```JSON\r\n{"verdict": "wrong", "call": "f(1)", "expected": "2"}\r\n```\r\n'
    assert review_track.verdict(text)["verdict"] == "wrong"
    assert review_track.verdict("```\n{\"verdict\": \"correct\"}\n```")["verdict"] == "correct"
    assert review_track.verdict("```json\nnot json\n```") is None
    assert review_track.verdict("") is None


def test_astra_neon_med_s_handles_all_stalled_cells():
    rows = [{"wall_s": 400.0}, {"wall_s": 500.0}]
    assert astra_neon.med_s(rows) == "450.0 (all 2 stalled)"
    mixed = [{"wall_s": 10.0}, {"wall_s": 20.0}, {"wall_s": 400.0}]
    assert astra_neon.med_s(mixed) == "20.0 (15.0 without 1 stalled)"
    assert astra_neon.med_s([]) == "–"
    assert astra_neon.med_s([{"wall_s": 5.0}]) == "5.0"


def test_astra_neon_cells_split_main_and_hard():
    rows = [{"problem": "p13_xor_ring", "repeat": 1, "wall_s": 1.0, "passed": True, "config": "a", "out_tok": 10},
            {"problem": "p01_x", "repeat": 1, "wall_s": 2.0, "passed": False, "config": "a", "out_tok": 5}]
    assert astra_neon.cell(rows, "a", True) == [rows[0]]
    assert astra_neon.cell(rows, "a", False) == [rows[1]]


def test_astra_neon_refuses_linked_result_rows(tmp_path, monkeypatch):
    victim = tmp_path / "victim.jsonl"
    victim.write_text("{}\n")
    (tmp_path / "leak-function.jsonl").symlink_to(victim)
    monkeypatch.setattr(astra_neon, "RES", str(tmp_path))
    with pytest.raises(SystemExit, match="cannot read"):
        astra_neon.all_rows()


@pytest.mark.parametrize("row", ["{}", '{"config": null}'])
def test_astra_neon_refuses_rows_without_a_config(tmp_path, monkeypatch, row):
    (tmp_path / "x-function.jsonl").write_text(row + "\n")
    monkeypatch.setattr(astra_neon, "RES", str(tmp_path))
    with pytest.raises(SystemExit, match="row has no config"):
        astra_neon.all_rows()


@pytest.mark.parametrize("value", ["many", True, None])
def test_astra_neon_rejects_invalid_out_tok(tmp_path, monkeypatch, value):
    row = {"config": "astra-low-fast", "key": "k", "problem": "p01_x", "repeat": 1, "passed": True, "wall_s": 1.0, "out_tok": value}
    (tmp_path / "x-function.jsonl").write_text(json.dumps(row) + "\n")
    monkeypatch.setattr(astra_neon, "RES", str(tmp_path))
    with pytest.raises(SystemExit, match="row has .*out_tok"):
        astra_neon.all_rows()


def test_astra_neon_rejects_null_quota_file(tmp_path, monkeypatch):
    quota = tmp_path / "quota.json"
    quota.write_text("null")
    monkeypatch.setattr(astra_neon, "QUOTA", str(quota))
    with pytest.raises(SystemExit, match="expected a readings object"):
        astra_neon.main()


def test_astra_neon_rejects_malformed_rows_and_quota_readings(tmp_path, monkeypatch):
    monkeypatch.setattr(astra_neon, "RES", str(tmp_path))
    base = {"config": "astra-low-fast", "key": "k", "problem": "p01_x", "repeat": 1, "passed": True, "wall_s": 1.0}
    bad = tmp_path / "x-function.jsonl"
    for field, value in (("problem", None), ("repeat", "1"), ("passed", "yes"), ("wall_s", None)):
        bad.write_text(json.dumps(dict(base, **{field: value})) + "\n")
        with pytest.raises(SystemExit, match=f"row has .*{field}"):
            astra_neon.all_rows()
    bad.unlink()
    quota = tmp_path / "quota.json"
    quota.write_text(json.dumps({"readings": {"00:00Z": None}}))
    monkeypatch.setattr(astra_neon, "QUOTA", str(quota))
    with pytest.raises(SystemExit, match="needs weekly and five_hour"):
        astra_neon.main()


def test_report_chain_cli_tools_reject_unknown_arguments():
    import subprocess, sys
    root = Path(__file__).resolve().parents[1]
    for invocation in (["tools/price_speed.py"], ["-m", "tools.price_speed"],
                       ["tools/ergo_recompute.py"], ["-m", "tools.ergo_recompute"],
                       ["analysis/astra_neon.py"], ["-m", "analysis.astra_neon"]):
        result = subprocess.run([sys.executable, *invocation, "--nope"], cwd=root, capture_output=True, text=True)
        assert result.returncode == 2 and "unrecognized arguments: --nope" in result.stderr


def test_landcheck_placeholder_cells_only_flags_numeric_columns():
    html = ('<section id="s"><table>'
            '<tr><th>name</th><th>pass</th><th>note</th></tr>'
            '<tr><td>a</td><td>3/5</td><td>ok</td></tr>'
            '<tr><td>b</td><td>–</td><td>–</td></tr>'
            '</table></section>')
    assert landcheck.placeholder_cells(html) == ["s | name / pass / note | b | pass: '–'"]


def test_landcheck_allowed_reasons_expands_groups_and_removal_findings(monkeypatch, tmp_path):
    allow = {"removals": {"x": "kept"}, "groups": {"g": {"reason": "grouped", "removals": ["y"], "placeholder_cells": ["z"]}}}
    assert landcheck.allowed_reasons(allow, "removals") == {"x": "kept", "y": "grouped"}
    assert landcheck.allowed_reasons(allow, "placeholder_cells") == {"z": "grouped"}
    path = tmp_path / "allow.json"
    path.write_text(json.dumps(allow))
    monkeypatch.setattr(landcheck, "ALLOW", str(path))
    assert landcheck.removal_findings(["x", "y", "z"]) == ["z"]


def test_subq_probe_build_keeps_plan_questions_inside_prompt(monkeypatch, tmp_path):
    from tools import subq_probes
    row = {"config": "a", "problem": "p", "repeat": 1, "wall_s": 1.0, "outcome": "pass", "finish_reason": None, "out_tok": 1, "error": None}
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    monkeypatch.setattr(subq_probes, "files", lambda globs: ["bench/run.py", "tools/subq_probes.py", "PLAN.md"] if globs[0] == "bench/" else [])
    monkeypatch.setattr(subq_probes, "rows", lambda path: [row])
    def fake_blob(paths):
        parts = []
        for p in paths:
            body = "40. SubQ Savant" if p == "PLAN.md" else ("CLAUDE_BUDGET_USD = 8.00" if p == "bench/run.py" else "")
            parts.append(f"=== FILE {p} ===\n" + body + "x" * (400000 if p == "bench/run.py" else 100000 if p == "tools/subq_probes.py" else 10))
        return "\n".join(parts)
    monkeypatch.setattr(subq_probes, "blob", fake_blob)
    subq_probes.build()
    assert "40. SubQ Savant" in (tmp_path / "A.txt").read_text()


def test_subq_probe_build_keeps_late_plan_deviation_inside_prompt(monkeypatch, tmp_path):
    from tools import subq_probes
    row = {"config": "a", "problem": "p", "repeat": 1, "wall_s": 1.0, "outcome": "pass", "finish_reason": None, "out_tok": 1, "error": None}
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    monkeypatch.setattr(subq_probes, "files", lambda globs: ["bench/run.py", "bench/problems/p15.py", "PLAN.md", "tools/subq_probes.py"] if globs[0] == "bench/" else [])
    monkeypatch.setattr(subq_probes, "rows", lambda path: [row])
    def fake_blob(paths):
        parts = []
        for p in paths:
            if p == "bench/run.py": body = "CLAUDE_BUDGET_USD = 8.00" + "x" * 73000
            elif p == "bench/problems/p15.py": body = "x" * 300000
            elif p == "PLAN.md": body = "x" * 72551 + "40. SubQ Savant"
            else: body = "x" * 100000
            parts.append(f"=== FILE {p} ===\n{body}")
        return "\n".join(parts)
    monkeypatch.setattr(subq_probes, "blob", fake_blob)
    subq_probes.build()
    A = (tmp_path / "A.txt").read_text()
    assert "CLAUDE_BUDGET_USD = 8.00" in A and "40. SubQ Savant" in A


def test_subq_probe_build_keeps_every_log_row_when_not_truncated(monkeypatch, tmp_path):
    from tools import subq_probes
    rows = [
        {"config": "a", "problem": "p01_x", "repeat": 1, "wall_s": 1.0, "outcome": "pass", "finish_reason": None, "out_tok": 1, "error": None},
        {"config": "b", "problem": "p02_y", "repeat": 2, "wall_s": 5.0, "outcome": "pass", "finish_reason": None, "out_tok": 2, "error": None},
    ]
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    monkeypatch.setattr(subq_probes, "files", lambda globs: [])
    monkeypatch.setattr(subq_probes, "rows", lambda path: rows if "2026-12-02-ergo" in path else [])
    subq_probes.build()
    key = json.loads((tmp_path / "key.json").read_text())
    assert key["C"] == {"q1": 2, "q2": 0, "q3": "p02_y/b"}
    assert len((tmp_path / "C.txt").read_text().split("\n\n", 1)[0].splitlines()) == 2

def test_subq_probe_grade_rejects_malformed_answer_values(monkeypatch, tmp_path):
    from tools import subq_probes
    (tmp_path / "key.json").write_text(json.dumps({
        "C": {"q1": 2, "q2": 0, "q3": "p02_y/b"},
        "M": {"a_eth": 10.0, "gross_profit_eth": 0.2},
    }))
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    assert subq_probes.grade("C-subq", 'ANSWER {"q1": 2, "q2": 0, "q3": "p02_y/b"}')[0] == "pass"
    assert subq_probes.grade("C-subq", 'ANSWER {"q1": "bad", "q2": 0, "q3": "p02_y/b"}')[0] == "wrong"
    assert subq_probes.grade("C-subq", 'ANSWER {"q1": 2, "q2": 0}')[0] == "wrong"
    assert subq_probes.grade("M-subq", 'ANSWER {"a_eth": "bad", "gross_profit_eth": 0.2}')[0] == "wrong"
    assert subq_probes.grade("M-subq", 'ANSWER {"a_eth": 10.0, "gross_profit_eth": "bad"}')[0] == "wrong"
    assert subq_probes.grade("M-subq", 'ANSWER {"a_eth": 10.1, "gross_profit_eth": 0.2}')[0] == "pass"
    assert subq_probes.grade("M-subq", ["not", "text"]) == ("no_answer", None)

def test_subq_probe_haiku_tolerates_malformed_usage_and_cost(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from tools import subq_probes
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    body = json.dumps({"result": "ok", "usage": {"input_tokens": "bad", "cache_read_input_tokens": None, "output_tokens": []},
                       "total_cost_usd": -1})
    monkeypatch.setattr(subq_probes.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res = subq_probes.haiku("hi")
    assert not res["is_error"] and (res["in_tok"], res["out_tok"], res["cost_usd"]) == (0, 0, None)

def test_subq_probe_rerun_two_cells_preserves_existing_rows(tmp_path, monkeypatch):
    from tools import subq_probes
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    out = tmp_path / "probes.jsonl"
    monkeypatch.setattr(subq_probes, "OUT", str(out))
    (tmp_path / "A.txt").write_text("prompt")
    (tmp_path / "key.json").write_text(json.dumps({"A": {"q1": 8.0, "q2": 40, "q3": 131072}}))
    existing = {"probe": "A-subq", "model": "old", "outcome": "pass"}
    out.write_text(json.dumps(existing) + "\n")
    monkeypatch.setattr(subq_probes.run, "subq_spend", lambda *a, **k: 0.0)
    monkeypatch.setattr(subq_probes.run, "call_subq_stream", lambda *a, **k: (
        {"text": 'ANSWER {"q1": 8.0, "q2": 40, "q3": 131072}', "cost_usd": 0.01}, ""))
    monkeypatch.setattr(subq_probes, "haiku", lambda *a, **k: {
        "text": 'ANSWER {"q1": 8.0, "q2": 40, "q3": 131072}', "cost_usd": 0.01})
    assert subq_probes.main(["run", "A-subq", "A-haiku"]) == 0
    got = [json.loads(line) for line in out.read_text().splitlines()]
    assert got[0] == existing
    assert [r["probe"] for r in got] == ["A-subq", "A-subq", "A-haiku"]
    assert all(r["outcome"] == "pass" for r in got)


def test_subq_probe_append_refuses_a_linked_results_file(tmp_path):
    import pytest
    from tools import subq_probes
    victim = tmp_path / "victim.jsonl"
    victim.write_text("{}\n")
    link = tmp_path / "rows.jsonl"
    link.symlink_to(victim)
    with pytest.raises(SystemExit, match="cannot read"):
        subq_probes.append_row(str(link), "{}\n")
    assert victim.read_text() == "{}\n"


def test_subq_probe_rejects_malformed_inputs_cleanly(tmp_path, monkeypatch):
    from tools import subq_probes
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    monkeypatch.setattr(subq_probes, "OUT", str(tmp_path / "spent.jsonl"))
    monkeypatch.setattr(subq_probes.run, "subq_spend", lambda *a, **k: 0.0)
    bad = tmp_path / "bad.jsonl"
    bad.write_bytes(b"\xff\xfe\n")
    with pytest.raises(SystemExit, match="cannot read"):
        subq_probes.rows(str(bad))
    bad.write_text("[" * 100000 + "1" + "]" * 100000 + "\n")
    with pytest.raises(SystemExit, match="malformed row"):
        subq_probes.rows(str(bad))
    bad.write_text("42\n")
    with pytest.raises(SystemExit, match="expected a JSON object"):
        subq_probes.rows(str(bad))
    (tmp_path / "spent.jsonl").write_text('{"cli":"subq","model":"subq-savant-1.4","cost_usd":"bad"}\n')
    with pytest.raises(SystemExit, match="malformed row"):
        subq_probes.spent()
    (tmp_path / "key.json").write_text(json.dumps({"M": {"a_eth": "bad", "gross_profit_eth": 0.2}}))
    with pytest.raises(SystemExit, match="malformed answer key"):
        subq_probes.grade("M-subq", 'ANSWER {"a_eth": 10.0, "gross_profit_eth": 0.2}')
    assert subq_probes.grade("M-subq", "ANSWER " + "{" * 100000 + "}" * 100000) == ("no_answer", None)
