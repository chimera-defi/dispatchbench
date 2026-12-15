"""Coverage for the raw-run publication walker's .gitignore matching."""
from pathlib import Path

from analysis import raw_runs


def test_ignored_matches_unanchored_directory_and_negation_rules():
    assert raw_runs.ignored(Path("build"), True, ["build/"])
    assert raw_runs.ignored(Path("build"), False, ["build/"]) is False
    assert raw_runs.ignored(Path("build/a.py"), False, ["build/"])
    assert raw_runs.ignored(Path("src/build/a.py"), False, ["/build/"]) is False
    assert raw_runs.ignored(Path("cache/raw/a.json"), False, ["cache/raw/"])
    assert raw_runs.ignored(Path("x/y.log"), False, ["*.log"])
    assert raw_runs.ignored(Path("keep.log"), False, ["*.log", "!keep.log"]) is False
    assert raw_runs.ignored(Path("keep.log"), False, ["!*.log", "*.log"])
    assert raw_runs.ignored(Path("pkg/__pycache__/x.pyc"), False, [])


def test_published_files_prunes_unanchored_ignored_directory(tmp_path):
    (tmp_path / ".gitignore").write_text("ignored/\n*.log\n")
    data = tmp_path / "data"
    (data / "ignored").mkdir(parents=True)
    (data / "keep.txt").write_text("a")
    (data / "ignored" / "drop.txt").write_text("b")
    (data / "skip.log").write_text("c")
    files = raw_runs.published_files(data, tmp_path)
    assert [p.relative_to(data).as_posix() for p in files] == ["keep.txt"]
