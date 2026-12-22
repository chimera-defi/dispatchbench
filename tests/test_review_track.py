"""Review-track reply parsing and budget guards (no model calls)."""
import json

from tools import review_track


def test_verdict_accepts_capitalised_info_string_and_crlf_fences():
    payload = {"verdict": "wrong", "call": "f(1)", "expected": "0"}
    body = json.dumps(payload)
    assert review_track.verdict(f"```JSON\n{body}\n```") == payload
    assert review_track.verdict(f"```json title=review\r\n{body}\r\n```") == payload
    assert review_track.verdict(f"```\n{body}\n```") == payload
    assert review_track.verdict(f"```\r\n{body}\r\n```") == payload
    assert review_track.verdict(f"```  \r\n{body}\r\n```") == payload
    assert review_track.verdict(f"```text\nnote\n```\n```json\n{body}\n```") == payload


def test_verdict_takes_the_last_valid_block_and_rejects_bad_text():
    good = json.dumps({"verdict": "correct"})
    text = f"```json\nnot json\n```\nthen\n```JSON\n{good}\n```"
    assert review_track.verdict(text) == {"verdict": "correct"}
    assert review_track.verdict('```json\n{"verdict": "maybe"}\n```') is None
    assert review_track.verdict(None) is None
    assert review_track.verdict({"verdict": "correct"}) is None


def test_verdict_ignores_an_inline_fence_before_the_json_block():
    payload = {"verdict": "wrong", "call": "f(1)", "expected": "2"}
    text = f"The helper prints ``` like this, then returns.\n\n```json\n{json.dumps(payload)}\n```"
    assert review_track.verdict(text) == payload
    bare = f"The helper prints ``` like this, then returns.\n\n```\n{json.dumps(payload)}\n```"
    assert review_track.verdict(bare) == payload


def test_verdict_does_not_close_a_fence_at_backticks_inside_json_strings():
    payload = {"verdict": "wrong", "call": "f('```')", "expected": "```"}
    assert review_track.verdict(f"```json\n{json.dumps(payload, indent=1)}\n```") == payload


def test_grade_replies_marks_non_string_content_malformed(tmp_path, monkeypatch):
    key = tmp_path / "key.json"
    key.write_text(json.dumps({"rv01": {"problem": "p01_overlap_minutes", "outcome": "pass", "grade_detail": ""}}))
    replies = tmp_path / "replies"
    replies.mkdir()
    (replies / "rv01.json").write_text(json.dumps({"content": {"text": "```json\n{\"verdict\": \"correct\"}\n```"}}))
    monkeypatch.setattr(review_track, "KEY", str(key))
    monkeypatch.setattr(review_track, "OUT", str(tmp_path))
    review_track.grade_replies("tester", str(replies))
    row = json.loads((tmp_path / "review-tester.jsonl").read_text().strip())
    assert row["result"] == "malformed reply"
    assert row["detail"] == "reply content is not a string"


def test_verdict_ignores_an_inline_fence_before_a_bare_json_block():
    payload = {"verdict": "correct"}
    text = f"The helper prints ``` like this, then returns.\n\n```\n{json.dumps(payload)}\n```"
    assert review_track.verdict(text) == payload


def test_verdict_handles_inline_backticks_and_non_string_content():
    payload = {"verdict": "correct", "note": "```"}
    body = json.dumps(payload, indent=1)
    assert review_track.verdict(f"```json\n{body}\n```") == payload
    assert review_track.verdict(5) is None
