"""Generated reports refuse linked outputs and linked source rows."""
import io
from contextlib import redirect_stdout
from pathlib import Path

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


def test_summarize_refuses_symlinked_prices_file(tmp_path, monkeypatch):
    victim = tmp_path / "secret.json"
    victim.write_text('{"fast_mode_multiplier": 7, "models": {}}')
    (tmp_path / "prices.json").symlink_to(victim)
    monkeypatch.setattr(summarize, "RES", str(tmp_path))
    with pytest.raises(SystemExit, match="cannot read"):
        summarize.pilot_reprice()


def test_terra_priority_refuses_symlinked_prices_file(tmp_path, monkeypatch):
    from analysis import terra_priority
    victim = tmp_path / "secret.json"
    victim.write_text('{"models": {"m": {"input": 1, "cached_input": 1, "output": 1}}}')
    (tmp_path / "prices.json").symlink_to(victim)
    monkeypatch.setattr(terra_priority, "RES", str(tmp_path))
    with pytest.raises(SystemExit, match="cannot read"):
        terra_priority.PR({"model": "m"})


def test_write_rows_and_effort_pairs_refuse_symlinked_parents_and_targets(tmp_path, monkeypatch):
    from bench import effort_pairs, run
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    outside = tmp_path / "outside"
    outside.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(outside, target_is_directory=True)
    with pytest.raises(SystemExit, match="symlinked directory"):
        run.write_rows(str(linked / "rows.jsonl"), ['{"a": 1}\n'])
    assert not (outside / "rows.jsonl").exists()
    tricky = tmp_path / "linked" / ".." / "dotdot.jsonl"
    with pytest.raises(SystemExit, match="symlinked directory"):
        run.write_rows(str(tricky), ['{"a": 1}\n'])
    with pytest.raises(OSError, match="symlinked directory"):
        run.write_file_atomic(str(tmp_path / "linked" / ".." / "dotdot.txt"), "BAD")
    assert not (tmp_path / "dotdot.jsonl").exists() and not (tmp_path / "dotdot.txt").exists()

    out = tmp_path / "out"
    out.mkdir()
    target = out / "opencode-go-fast.manifest.json"
    target.symlink_to(victim)
    with redirect_stdout(io.StringIO()):
        effort_pairs.main(["--build", "--output-dir", str(out)])
    assert victim.read_text() == "ORIGINAL"
    assert not target.is_symlink() and target.read_text().startswith("{")
    with pytest.raises(SystemExit, match="symlinked directory"):
        effort_pairs.main(["--build", "--output-dir", str(linked)])
    assert list(outside.iterdir()) == []


def test_generated_files_refuse_symlinked_targets_and_parents(tmp_path, monkeypatch):
    import importlib.util
    import sys
    from contextlib import redirect_stdout
    from pathlib import Path
    from bench import run

    spec = importlib.util.spec_from_file_location("design_sync", Path(run.ROOT) / "docs/page/design-system/scripts/sync.py")
    sync = importlib.util.module_from_spec(spec); spec.loader.exec_module(sync)
    ds = tmp_path / "design-system"; page = tmp_path / "page"; ds.mkdir(); page.mkdir()
    (ds / "tokens").mkdir(); (ds / "tokens" / "dispatchbench.css").write_text(":root{--x:1}\n")
    (page / "topbar.css").write_text("/* Scoped integration: x */\n")
    monkeypatch.setattr(sync, "DS", ds); monkeypatch.setattr(sync, "PAGE", page)
    monkeypatch.setattr(sync, "FILES", ())
    monkeypatch.setattr(sys, "argv", ["sync.py", "a" * 40])
    victim = tmp_path / "victim.txt"; victim.write_text("ORIGINAL")
    target = ds / "styles.css"; target.symlink_to(victim)
    monkeypatch.setattr(sync, "build", lambda sources, sha: {target: "NEW"})
    with redirect_stdout(io.StringIO()):
        sync.main()
    assert victim.read_text() == "ORIGINAL" and not target.is_symlink() and target.read_text() == "NEW"

    outside = tmp_path / "outside"; outside.mkdir()
    (ds / "linked").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(sync, "build", lambda sources, sha: {ds / "linked" / "x.css": "BAD"})
    with pytest.raises(OSError, match="symlinked directory"):
        sync.main()
    assert list(outside.iterdir()) == []

    with pytest.raises(OSError, match="symlinked directory"):
        run.write_file_atomic(str(ds / "linked" / "victim2.txt"), "BAD")
    assert list(outside.iterdir()) == []


def test_sync_refuses_symlinked_source_reads(tmp_path, monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path
    from bench import run

    spec = importlib.util.spec_from_file_location("design_sync", Path(run.ROOT) / "docs/page/design-system/scripts/sync.py")
    sync = importlib.util.module_from_spec(spec); spec.loader.exec_module(sync)
    ds = tmp_path / "design-system"; page = tmp_path / "page"; ds.mkdir(); page.mkdir()
    monkeypatch.setattr(sync, "DS", ds); monkeypatch.setattr(sync, "PAGE", page)
    monkeypatch.setattr(sync, "FILES", ())
    sources = {"components/patterns.css": ".ds-topbar{color:red}\n"}

    victim = tmp_path / "victim.txt"; victim.write_text("SECRET /* Scoped integration: tail */\n")
    (ds / "tokens").mkdir()
    (ds / "tokens" / "dispatchbench.css").symlink_to(victim)
    (page / "topbar.css").write_text("/* Scoped integration: x */\n")
    with pytest.raises(OSError):
        sync.build(sources, "a" * 40)
    assert victim.read_text() == "SECRET /* Scoped integration: tail */\n"

    (ds / "tokens" / "dispatchbench.css").unlink()
    (ds / "tokens" / "dispatchbench.css").write_text(":root{--x:1}\n")
    (page / "topbar.css").unlink()
    (page / "topbar.css").symlink_to(victim)
    with pytest.raises(OSError):
        sync.build(sources, "a" * 40)
    assert victim.read_text() == "SECRET /* Scoped integration: tail */\n"


def test_audit_raw_runs_unreadable_reports_one_failure(tmp_path, monkeypatch):
    from analysis import audit, configs, page as pagew
    victim = tmp_path / "victim.txt"
    victim.write_text("# Raw run index\n")
    out = tmp_path / "RAW_RUNS.md"
    out.symlink_to(victim)
    monkeypatch.setattr(raw_runs, "OUTPUT", out)
    monkeypatch.setattr(audit.summarize, "build", lambda: (None, "", {}))
    monkeypatch.setattr(audit.dataset, "build", lambda s: {"rows": []})
    monkeypatch.setattr(audit.dataset, "text", lambda ds: "")
    monkeypatch.setattr(audit.dataset, "PATH", str(tmp_path / "dataset.json"))
    monkeypatch.setattr(audit.charts, "build", lambda ds: {})
    monkeypatch.setattr(audit.luna_rescue, "arms", lambda: [])
    monkeypatch.setattr(audit.luna_rescue, "table", lambda arms: "")
    monkeypatch.setattr(audit.agy_slice, "render", lambda: "")
    monkeypatch.setattr(audit.terra_priority, "render", lambda: "")
    monkeypatch.setattr(audit.report, "render", lambda used_facts=None: ("R", "R", "https://github.com/chimera-defi/dispatchbench/blob/main/docs/RAW_RUNS.md"))
    monkeypatch.setattr(audit.report, "render_ergo", lambda used_facts=None: "E")
    monkeypatch.setattr(audit.report, "README", str(tmp_path / "R"))
    monkeypatch.setattr(audit.report, "REPORT", str(tmp_path / "R"))
    monkeypatch.setattr(audit.report, "PAGE", str(tmp_path / "R"))
    monkeypatch.setattr(audit.report, "ERGO_PAGE", str(tmp_path / "E"))
    monkeypatch.setattr(audit.dataset, "FACTS_USED", str(tmp_path / "facts.json"))
    monkeypatch.setattr(audit, "RES", str(tmp_path))
    monkeypatch.setattr(audit, "same", lambda *a: 0)
    monkeypatch.setattr(audit.docs_index, "BLOCKS", [])
    monkeypatch.setattr(audit.docs_index, "problems", lambda: [])
    monkeypatch.setattr(audit.configs, "check_registry", lambda keys: [])
    monkeypatch.setattr(audit.configs, "unregistered_runs", lambda res: [])
    monkeypatch.setattr(pagew, "catalog_rows", lambda ds: [])
    allow = tmp_path / "audit_allow.json"
    allow.write_text("[]")
    monkeypatch.setattr(audit, "ALLOW", str(allow))
    monkeypatch.setattr(audit, "template_literals", lambda: [])
    monkeypatch.setattr(audit, "stray_literals", lambda literals, allow: ([], set()))
    monkeypatch.setattr(audit, "page_numbers_missing", lambda page, allow: [])
    buf = io.StringIO()
    with redirect_stdout(buf):
        with pytest.raises(SystemExit):
            audit.main([])
    assert buf.getvalue().count("FAIL ") == 1
    assert "cannot read" in buf.getvalue()
    assert "differs from what the data give" not in buf.getvalue()


def test_asset_and_manifest_reads_refuse_linked_files(tmp_path, monkeypatch):
    from analysis import charts, effort_pairs, og
    from bench import effort_pairs as plan
    from tools import check_contrast
    victim = tmp_path / "secret.txt"
    victim.write_text("SECRET")
    valid_css = tmp_path / "tokens.css"
    valid_css.write_text((Path(__file__).resolve().parents[1] / "docs" / "page" / "tokens.css").read_text())
    root = tmp_path / "repo"
    (root / "docs" / "page").mkdir(parents=True)
    (root / "docs" / "page" / "tokens.css").symlink_to(valid_css)
    monkeypatch.setattr(charts, "ROOT", str(root))
    with pytest.raises(OSError, match="linked|symbolic"):
        charts.token_style()
    monkeypatch.setattr(check_contrast, "ROOT", root)
    assert check_contrast.main([]) == 2
    rows = tmp_path / "rows.jsonl"
    rows.symlink_to(victim)
    with pytest.raises(OSError, match="linked|symbolic"):
        effort_pairs.read_rows(rows)
    fixtures = tmp_path / "fixtures.json"
    fixtures.symlink_to(victim)
    with pytest.raises(OSError, match="linked|symbolic"):
        plan.load_archive(fixtures)
    out = tmp_path / "og.png"
    out.symlink_to(victim)
    monkeypatch.setattr(og, "OUT", str(out))
    monkeypatch.setattr(og, "card_key", lambda *a: "k")
    monkeypatch.setattr(og.dataset, "read", lambda: {"facts": {}})
    monkeypatch.setattr(og.shutil, "which", lambda name: None)
    assert og.build() == 0
    assert victim.read_text() == "SECRET"
