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
