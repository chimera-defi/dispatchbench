"""New Inkling rows go only to a real file inside the checkout."""
import json

import pytest

from bench import problems, run
from tools import inkling_grade


@pytest.fixture
def replies(tmp_path, monkeypatch):
    monkeypatch.setattr(inkling_grade, "ROOT", str(tmp_path))
    monkeypatch.setattr(run, "ROOT", str(tmp_path))
    monkeypatch.setattr(inkling_grade, "grade_content", lambda pid, content: ({"outcome": "pass"}, ""))
    folder = tmp_path / "replies"
    folder.mkdir()
    (folder / "p01.json").write_text(json.dumps(
        {"id": problems.IDS[0], "ts": "2026-01-01T00:00:00Z", "wall_s": 1.0, "max_tokens": 10, "content": "x"}))
    return folder


def test_new_writes_a_regular_output(replies, tmp_path):
    inkling_grade.new(str(replies), "cfg", "1024", "out.jsonl")
    assert json.loads((tmp_path / "out.jsonl").read_text())["config"] == "cfg"


def test_new_refuses_an_output_link_inside_the_checkout(replies, tmp_path):
    history = tmp_path / "history.jsonl"
    history.write_text("")
    (tmp_path / "latest.jsonl").symlink_to(history)
    with pytest.raises((SystemExit, OSError)):
        inkling_grade.new(str(replies), "cfg", "1024", str(tmp_path / "latest.jsonl"))
    assert history.read_text() == ""


def test_new_never_writes_through_a_link_and_parent_step(replies, tmp_path, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "sub").mkdir()
    (tmp_path / "link").symlink_to(outside / "sub")
    inkling_grade.new(str(replies), "cfg", "1024", "link/../out.jsonl")
    assert not (outside / "out.jsonl").exists() and (tmp_path / "out.jsonl").exists()


def test_new_refuses_an_output_outside_the_checkout(replies, tmp_path):
    with pytest.raises(SystemExit, match="must stay inside the checkout"):
        inkling_grade.new(str(replies), "cfg", "1024", "../out.jsonl")


def test_new_finds_replies_in_a_bracket_named_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(inkling_grade, "ROOT", str(tmp_path))
    monkeypatch.setattr(run, "ROOT", str(tmp_path))
    monkeypatch.setattr(inkling_grade, "grade_content", lambda pid, content: ({"outcome": "pass"}, ""))
    folder = tmp_path / "replies[1]"
    folder.mkdir()
    (folder / "p01.json").write_text(json.dumps(
        {"id": problems.IDS[0], "ts": "2026-01-01T00:00:00Z", "wall_s": 1.0, "max_tokens": 10, "content": "x"}))
    inkling_grade.new("replies[1]", "cfg", "1024", "out.jsonl")
    assert json.loads((tmp_path / "out.jsonl").read_text())["config"] == "cfg"
