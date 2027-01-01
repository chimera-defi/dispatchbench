"""Coverage for the raw-run publication walker's .gitignore matching."""
import os
from pathlib import Path

import pytest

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


def test_double_star_ignores_files_across_any_depth(tmp_path):
    (tmp_path / ".gitignore").write_text("docs/**/secret.txt\na/**/b/\n")
    for rel in ("docs/secret.txt", "docs/x/secret.txt", "docs/x/y/secret.txt", "docs/x/keep.txt",
                "a/b/drop.txt", "a/x/y/b/drop.txt", "a/x/y/keep.txt"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    found = [p.relative_to(tmp_path).as_posix() for p in raw_runs.published_files(tmp_path, tmp_path)]
    assert found == [".gitignore", "a/x/y/keep.txt", "docs/x/keep.txt"]
    assert raw_runs.ignored(Path("tmp/x"), False, ["**/tmp/"])
    assert raw_runs.ignored(Path("cache/tmp/x"), False, ["**/tmp/"])
    assert not raw_runs.ignored(Path("foo"), False, ["foo/**"])
    assert raw_runs.ignored(Path("foo/x"), False, ["foo/**"])


def test_negation_does_not_reinclude_descendants_of_a_reincluded_directory(tmp_path):
    patterns = ["*", "!b"]
    assert raw_runs.ignored(Path("b"), True, patterns) is False
    assert raw_runs.ignored(Path("b/x"), False, patterns)
    assert raw_runs.ignored(Path("b/x"), False, ["*", "!b/"])
    assert raw_runs.ignored(Path("a/b/x"), False, ["*", "!a/b"])
    (tmp_path / ".gitignore").write_text("*\n!b\n")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "x").write_text("x")
    assert raw_runs.published_files(tmp_path, tmp_path) == []


def test_published_files_refuses_linked_gitignore(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("*.keep\n")
    data = root / "data"
    data.mkdir()
    (data / "a.keep").write_text("x")
    (root / ".gitignore").symlink_to(outside)
    with pytest.raises(SystemExit, match="cannot read"):
        raw_runs.published_files(data, root)
    (root / ".gitignore").unlink()
    os.link(outside, root / ".gitignore")
    with pytest.raises(SystemExit, match="cannot read"):
        raw_runs.published_files(data, root)
