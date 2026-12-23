"""JSONL readers keep Unicode line/paragraph separators inside valid rows."""
import io
import json
from contextlib import redirect_stdout

from bench import problems
from bench.fsutil import jsonl_lines


SEP = "a\u2028b\u2029c\x85d"


def _write_row(path, row):
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")


def test_jsonl_readers_keep_unicode_line_separators(tmp_path, monkeypatch):
    from analysis import dataset, effort_pairs
    from tools import inkling_grade, price_speed, subq_probes

    assert [json.loads(line) for line in jsonl_lines('{"v": 1}\r\n{"v": 2}\n') if line.strip()] == [{"v": 1}, {"v": 2}]

    row = {"v": SEP}
    data = tmp_path / "rows.jsonl"
    _write_row(data, row)
    assert dataset._jsonl_file(str(data)) == [row]
    assert effort_pairs.read_rows(str(data)) == [row]

    ps_row = {"config": "ergo10-default", "problem": "p01_x", "repeat": 1, "wall_s": 1.0, "passed": True, "note": SEP}
    ps_file = tmp_path / "price-speed.jsonl"
    _write_row(ps_file, ps_row)
    assert price_speed._json_rows(str(ps_file)) == [ps_row]

    root = tmp_path / "price-speed-root"
    (root / "results").mkdir(parents=True)
    _write_row(root / "results" / "2026-01-01-function.jsonl", {"cli": "bedrock", "cost_usd": 0.5, "note": SEP})
    monkeypatch.setattr(price_speed, "ROOT", str(root))
    monkeypatch.setattr(dataset, "spend_ledger", lambda: [("f", "bedrock", 2, 1.0)])
    assert "across 1 calls" in price_speed.bedrock_spend_note()

    assert subq_probes.rows(str(data)) == [row]
    spent_rows = tmp_path / "subq-spent.jsonl"
    _write_row(spent_rows, {"cli": "subq", "model": "subq-savant-1.4", "cost_usd": 1.25, "note": SEP})
    monkeypatch.setattr(subq_probes, "OUT", str(spent_rows))
    monkeypatch.setattr(subq_probes.run, "subq_spend", lambda *a, **k: 0.5)
    assert subq_probes.spent() == 1.75

    pid = problems.IDS[0]
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / f"{pid}.raw.txt").write_text("=== CONTENT ===\nignored\n", encoding="utf-8")
    inkling_rows = tmp_path / "inkling.jsonl"
    _write_row(inkling_rows, {"problem": pid, "outcome": "pass", "config": "inkling2mini-default24k", "note": SEP})
    monkeypatch.setattr(inkling_grade, "OLD", [(str(inkling_rows), str(raw))])
    monkeypatch.setattr(inkling_grade, "grade_content", lambda pid, content: ({"outcome": "pass"}, ""))
    with redirect_stdout(io.StringIO()):
        inkling_grade.old()
