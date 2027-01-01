"""The hand-written docs stay in line with the tree: generated index blocks, the PLAN ledger, and commands that exist."""
import os
import re
import stat
from pathlib import Path

import pytest

from analysis import docs_index

ROOT = Path(__file__).resolve().parents[1]


def test_read_rows_cache_invalidates_when_same_size_rewrite_keeps_mtime(tmp_path, monkeypatch):
    monkeypatch.setattr(docs_index, "ROOT", str(tmp_path))
    p = tmp_path / "rows.jsonl"
    p.write_text('{"v": 0}\n')
    assert docs_index.read_rows("rows.jsonl") == (1, [{"v": 0}])
    st = p.stat()
    p.write_text('{"v": 1}\n')
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert docs_index.read_rows("rows.jsonl") == (1, [{"v": 1}])


def test_results_index_names_every_file_with_its_row_count():
    assert docs_index.problems() == []
    text = (ROOT / "results/README.md").read_text()
    assert text == docs_index.render(docs_index.README)
    for path in docs_index.entries():
        assert f"| `{path}" in text, path
        if path.endswith(".jsonl"):
            rows = sum(1 for line in open(ROOT / path) if line.strip())
            assert re.search(rf"\| `{re.escape(path)}` \| {rows} \|", text), (path, rows)


def test_setup_lanes_table_covers_every_cli_and_model_with_rows():
    text = (ROOT / "docs/SETUP.md").read_text()
    assert text == docs_index.render(docs_index.SETUP)
    lanes, _ = docs_index.lane_rows()
    assert len({cli for cli, _ in lanes}) >= 13
    for cli, model in lanes:
        assert f"| `{cli}` | `{model}` |" in text, (cli, model)


def test_plan_ledger_has_every_number_once_and_the_retroactive_entries():
    plan = (ROOT / "PLAN.md").read_text().split("## Deviations\n", 1)[1]
    numbers = [int(n) for n in re.findall(r"^(\d+)\. ", plan, flags=re.M)]
    assert numbers == list(range(1, len(numbers) + 1)), "deviation headings are numbered 1..n with none glued to another entry"
    retro = [line for line in plan.splitlines() if "Recorded retroactively on 2026-12-05" in line]
    assert len(retro) == 5
    for line in retro:
        assert "the run happened on 20" in line or "run happened on 20" in line
        for path in re.findall(r"`(results/[^`]+\.jsonl?)`", line):
            assert (ROOT / path).exists(), path


def test_docs_name_no_make_target_or_module_that_is_gone():
    targets = set(re.findall(r"^([a-z][a-z-]*):", (ROOT / "Makefile").read_text(), flags=re.M))
    for name in ("README.md", "docs/REPORT.md", "docs/SETUP.md", "results/README.md", "AGENTS.md"):
        text = (ROOT / name).read_text()
        for target in re.findall(r"`make ([a-z][a-z-]*)", text):
            assert target in targets, (name, target)
        for module in re.findall(r"python3 -m ((?:analysis|bench|tools)\.[a-z_.0-9]+)", text):
            assert (ROOT / (module.rstrip(".").replace(".", "/") + ".py")).exists(), (name, module)


def test_entry_points_link_the_later_lane_writeups():
    for name in ("README.md", "docs/REPORT.md"):
        text = (ROOT / name).read_text()
        assert "PRICE_SPEED.md" in text and "SUBQ_PROBES.md" in text, name
    probes = (ROOT / "docs/SUBQ_PROBES.md").read_text()
    assert "secrets" not in probes and "staffing" not in probes


def test_entries_skip_symlinked_appendix_and_rerun_directories(tmp_path, monkeypatch):
    results = tmp_path / "results"
    results.mkdir()
    (tmp_path / "reruns").mkdir()
    outside = tmp_path / "outside"
    (outside / "day").mkdir(parents=True)
    (outside / "secret.jsonl").write_text("{}\n")
    (outside / "day" / "leak.jsonl").write_text("{}\n")
    os.symlink(outside, results / "appendix")
    os.symlink(outside / "day", tmp_path / "reruns" / "2026-01-01")
    monkeypatch.setattr(docs_index, "ROOT", str(tmp_path))
    monkeypatch.setattr(docs_index, "RES", str(results))
    assert docs_index.entries() == []


def test_entries_skip_symlinked_results_and_reruns_roots(tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    (outside / "day").mkdir(parents=True)
    (outside / "secret.jsonl").write_text("{}\n")
    (outside / "day" / "leak.jsonl").write_text("{}\n")
    root = tmp_path / "repo"
    root.mkdir()
    os.symlink(outside, root / "results")
    os.symlink(outside, root / "reruns")
    monkeypatch.setattr(docs_index, "ROOT", str(root))
    monkeypatch.setattr(docs_index, "RES", str(root / "results"))
    assert docs_index.entries() == []


def test_entries_skip_readme_directories_under_appendix(tmp_path, monkeypatch):
    results = tmp_path / "results"
    (results / "appendix" / "README.md" / "deep").mkdir(parents=True)
    (results / "appendix" / "README.md" / "deep" / "leak.jsonl").write_text("{}\n")
    (results / "appendix" / "keep.jsonl").write_text("{}\n")
    monkeypatch.setattr(docs_index, "ROOT", str(tmp_path))
    monkeypatch.setattr(docs_index, "RES", str(results))
    assert docs_index.entries() == ["results/appendix/keep.jsonl"]


def test_rewrite_drops_privilege_bits_but_keeps_rwx(tmp_path, monkeypatch, capsys):
    doc = tmp_path / "page.md"
    doc.write_text("<!-- generated:index begin (python3 -m analysis.docs_index; do not edit) -->\nOLD\n<!-- generated:index end -->\n")
    os.chmod(doc, 0o4644)
    monkeypatch.setattr(docs_index, "BLOCKS", {str(doc): {"index": lambda: "NEW"}})
    docs_index.main([])
    capsys.readouterr()
    assert doc.read_text() == "<!-- generated:index begin (python3 -m analysis.docs_index; do not edit) -->\nNEW\n<!-- generated:index end -->\n"
    assert stat.S_IMODE(os.stat(doc).st_mode) == 0o644
    os.chmod(doc, 0o600)
    docs_index.main([])
    assert stat.S_IMODE(os.stat(doc).st_mode) == 0o600


def test_render_refuses_symlinked_generated_doc(tmp_path, monkeypatch):
    victim = tmp_path / "victim.md"
    victim.write_text("SECRET\n<!-- generated:index begin (python3 -m analysis.docs_index; do not edit) -->\nOLD\n<!-- generated:index end -->\n")
    link = tmp_path / "page.md"
    link.symlink_to(victim)
    monkeypatch.setattr(docs_index, "BLOCKS", {str(link): {"index": lambda: "NEW"}})
    with pytest.raises(SystemExit, match="cannot read"):
        docs_index.render(str(link))
