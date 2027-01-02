"""Raw-run and docs indexes: dates, single reads, stable ordering, escaping, and line breaks."""
import hashlib
import json
from pathlib import Path

from analysis import docs_index, raw_runs, rawindex


def test_run_date_ignores_keys_that_merely_contain_date(tmp_path):
    rows = [
        {"ts": "2026-05-02T10:00:00Z", "candidate": "2020-01-01", "updated": "2019-01-01"},
        {"ts": "2026-05-01T10:00:00Z", "validate": "2018-01-01"},
    ]
    assert rawindex.run_date(tmp_path / "rows.jsonl", rows) == "2026-05-01"


def test_run_date_ignores_an_invalid_date_in_the_filename(tmp_path):
    rows = [{"ts": "2026-05-02T10:00:00Z"}]
    assert rawindex.run_date(tmp_path / "2026-02-30-rows.jsonl", rows) == "2026-05-02"


def test_file_index_hashes_the_bytes_it_parses(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    path = results / "rows.jsonl"
    first = b'{"config": "haiku-low"}\n'
    path.write_bytes(first)
    original = rawindex.sha256

    def mutate_then_hash(p):
        path.write_bytes(first + b'{"config": "luna-low"}\n')
        return original(p)

    monkeypatch.setattr(rawindex, "sha256", mutate_then_hash)
    entry = rawindex.file_index(tmp_path)[0]
    assert entry["rows"] == 1
    assert entry["sha256"] == hashlib.sha256(first).hexdigest()
    assert path.read_bytes() == first


def test_file_index_reads_each_result_file_once(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    (results / "rows.jsonl").write_text('{"config": "a"}\n')
    calls = []
    original = rawindex.read_bytes
    original_path = Path.read_bytes

    def counted(path):
        calls.append(path)
        return original(path)

    def counted_path(self):
        calls.append(self)
        return original_path(self)

    monkeypatch.setattr(rawindex, "read_bytes", counted)
    monkeypatch.setattr(Path, "read_bytes", counted_path)
    rawindex.file_index(tmp_path)
    assert len(calls) == 1


def test_file_index_orders_by_posix_relative_path(tmp_path):
    results = tmp_path / "results"
    (results / "a").mkdir(parents=True)
    (results / "a-b.jsonl").write_text("{}\n")
    (results / "a" / "x.jsonl").write_text("{}\n")
    assert [e["path"] for e in rawindex.file_index(tmp_path)] == ["results/a-b.jsonl", "results/a/x.jsonl"]


def test_published_files_orders_by_posix_relative_path(tmp_path):
    (tmp_path / ".gitignore").write_text("")
    data = tmp_path / "data"
    (data / "a").mkdir(parents=True)
    (data / "a-b.txt").write_text("x")
    (data / "a" / "x.txt").write_text("y")
    found = [p.relative_to(data).as_posix() for p in raw_runs.published_files(data, tmp_path)]
    assert found == ["a-b.txt", "a/x.txt"]


def test_entries_include_hidden_result_and_rerun_files(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    (results / ".hidden.jsonl").write_text("{}\n")
    day = tmp_path / "reruns" / "2026-01-01"
    day.mkdir(parents=True)
    (day / ".hidden.jsonl").write_text("{}\n")
    monkeypatch.setattr(docs_index, "ROOT", str(tmp_path))
    monkeypatch.setattr(docs_index, "RES", str(results))
    assert docs_index.entries() == ["reruns/2026-01-01/.hidden.jsonl", "results/.hidden.jsonl"]


def test_markdown_cells_escape_pipes_and_newlines(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    row = {"config": "a|b\nc", "visible_pass": True, "hidden_pass": True, "task_complete": True}
    (results / "2026-10-22b-agentic.jsonl").write_text(json.dumps(row) + "\n")
    counts = rawindex.repo_task_counts(tmp_path)
    assert len(counts) == 1 and "\n" not in counts[0] and counts[0].count("|") == 5

    (results / "a|b.jsonl").write_text(json.dumps({"ts": "2026-01-02T00:00:00Z", "config": "c"}) + "\n")
    monkeypatch.setattr(docs_index, "ROOT", str(tmp_path))
    monkeypatch.setattr(docs_index, "RES", str(results))
    docs_index._READ_CACHE.clear()
    index = docs_index.results_index()
    data = [line for line in index.splitlines() if "`results/a" in line]
    assert len(data) == 1 and data[0].count("|") == 9
    assert "| 1 |" in data[0]

    lane = {"cli": "claude", "model": "m|n", "effort": "high|x", "config": "c|d\ne", "cli_version": "1.0"}
    (results / "lanes.jsonl").write_text(json.dumps(lane) + "\n")
    docs_index._READ_CACHE.clear()
    table = docs_index.lanes_table()
    rows = [line for line in table.splitlines() if line.startswith("| Claude Code |")]
    assert len(rows) == 1 and rows[0].count("|") == 8

    root = tmp_path / "root"
    (root / "results").mkdir(parents=True)
    (root / "results" / "2026-01-01-a|b.jsonl").write_text(json.dumps({"ts": "2026-01-01T00:00:00Z", "cli": "claude-code"}) + "\n")
    (root / "results" / "2026-10-22b-agentic.jsonl").write_text(json.dumps({"config": "a|b", "task_complete": True, "hidden_pass": True}) + "\n")
    for path in raw_runs.SUPPORTING:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}")
    text = raw_runs.render(root)
    run_row = next(line for line in text.splitlines() if "2026-01-01-a" in line)
    assert run_row.count("|") == 7
    count_row = next(line for line in text.splitlines() if "2026-10-22b-agentic" in line and "a&#124;b" in line)
    assert count_row.count("|") == 5


def test_row_readers_treat_carriage_return_as_a_line_break(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    rows = [
        {"config": "a", "ts": "2026-01-02T00:00:00Z", "hidden_pass": True, "task_complete": True},
        {"config": "b", "ts": "2026-01-01T00:00:00Z", "hidden_pass": True, "task_complete": True},
    ]
    (results / "rows.jsonl").write_bytes(("\r".join(json.dumps(r) for r in rows) + "\r").encode())
    (results / "2026-10-22b-agentic.jsonl").write_bytes(("\r".join(json.dumps(r) for r in rows) + "\r").encode())
    entries = {e["path"]: e for e in rawindex.file_index(tmp_path)}
    entry = entries["results/rows.jsonl"]
    assert entry["rows"] == 2 and entry["date"] == "2026-01-01"
    assert rawindex.repo_task_counts(tmp_path) == [
        "| 2026-10-22b-agentic | a | 1/1 | 1/1 |",
        "| 2026-10-22b-agentic | b | 1/1 | 1/1 |",
    ]
    monkeypatch.setattr(docs_index, "ROOT", str(tmp_path))
    monkeypatch.setattr(docs_index, "RES", str(results))
    docs_index._READ_CACHE.clear()
    n, parsed = docs_index.read_rows("results/rows.jsonl")
    assert n == 2 and [r["config"] for r in parsed] == ["a", "b"]


def test_repo_task_counts_fall_back_only_for_null_task_complete(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    rows = [
        {"config": "haiku-low", "task_complete": None, "visible_pass": True, "hidden_pass": True},
        {"config": "haiku-low", "task_complete": False, "visible_pass": True, "hidden_pass": True},
        {"config": "haiku-low", "task_complete": True, "visible_pass": False, "hidden_pass": False},
        {"config": "haiku-low", "visible_pass": False, "hidden_pass": True},
    ]
    (results / "2026-10-22b-agentic.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    counts = rawindex.repo_task_counts(tmp_path)
    assert counts == ["| 2026-10-22b-agentic | haiku-low | 2/4 | 3/4 |"]
