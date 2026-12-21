"""Generated reports refuse linked outputs and linked source rows."""
import io
from contextlib import redirect_stdout

import pytest

from analysis import charts, dataset, raw_runs, report, summarize


def test_raw_runs_replaces_symlink_instead_of_writing_through(tmp_path, monkeypatch):
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    out = tmp_path / "RAW_RUNS.md"
    out.symlink_to(victim)
    monkeypatch.setattr(raw_runs, "OUTPUT", out)
    with redirect_stdout(io.StringIO()):
        assert raw_runs.main([]) == 0
    assert victim.read_text() == "ORIGINAL"
    assert not out.is_symlink() and out.read_text().startswith("# Raw run index")


def test_report_replaces_symlink_instead_of_writing_through(tmp_path, monkeypatch):
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    readme = tmp_path / "README.md"
    readme.symlink_to(victim)
    paths = [tmp_path / name for name in ("REPORT.md", "page.html", "ergo.html", "facts.json")]
    monkeypatch.setattr(report, "README", str(readme))
    monkeypatch.setattr(report, "REPORT", str(paths[0]))
    monkeypatch.setattr(report, "PAGE", str(paths[1]))
    monkeypatch.setattr(report, "ERGO_PAGE", str(paths[2]))
    monkeypatch.setattr(dataset, "FACTS_USED", str(paths[3]))
    monkeypatch.setattr(report, "render", lambda used_facts=None: ("README", "REPORT", "PAGE"))
    monkeypatch.setattr(report, "render_ergo", lambda used_facts=None: "ERGO")
    with redirect_stdout(io.StringIO()):
        report.main()
    assert victim.read_text() == "ORIGINAL"
    assert not readme.is_symlink() and readme.read_text() == "README"
    assert paths[0].read_text() == "REPORT" and paths[1].read_text() == "PAGE" and paths[2].read_text() == "ERGO"


def test_charts_replace_symlink_instead_of_writing_through(tmp_path, monkeypatch):
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    out = tmp_path / "charts"
    out.mkdir()
    (out / "pareto.svg").symlink_to(victim)
    monkeypatch.setattr(charts, "OUT", str(out))
    monkeypatch.setattr(charts, "build", lambda: {"pareto.svg": "<svg/>"})
    with redirect_stdout(io.StringIO()):
        charts.main()
    assert victim.read_text() == "ORIGINAL"
    assert not (out / "pareto.svg").is_symlink() and (out / "pareto.svg").read_text() == "<svg/>"


def test_summarize_refuses_symlinked_rows_file(tmp_path):
    victim = tmp_path / "secret.jsonl"
    victim.write_text('{"value": "secret"}\n')
    link = tmp_path / "rows.jsonl"
    link.symlink_to(victim)
    summarize._LOAD_CACHE.clear()
    with pytest.raises(SystemExit, match="cannot read"):
        summarize.load(str(link))
