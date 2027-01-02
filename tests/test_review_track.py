"""Review-track reply parsing and budget guards (no model calls)."""
import json

import pytest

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


def test_grade_replies_marks_an_existing_empty_object_reply_malformed(tmp_path, monkeypatch):
    key = tmp_path / "key.json"
    key.write_text(json.dumps({
        "rv01": {"problem": "p01_overlap_minutes", "outcome": "pass", "grade_detail": ""},
        "rv02": {"problem": "p01_overlap_minutes", "outcome": "pass", "grade_detail": ""},
    }))
    replies = tmp_path / "replies"
    replies.mkdir()
    (replies / "rv01.json").write_text("{}")
    monkeypatch.setattr(review_track, "KEY", str(key))
    monkeypatch.setattr(review_track, "OUT", str(tmp_path))
    review_track.grade_replies("tester", str(replies))
    rows = [json.loads(line) for line in (tmp_path / "review-tester.jsonl").read_text().splitlines()]
    assert rows[0]["result"] == "malformed reply"
    assert rows[0]["detail"] == "reply content is not a string"
    assert rows[1]["result"] == "not run"


def test_check_uses_exact_json_type_equality(monkeypatch):
    class FakeProblem:
        FUNC = "f"
        def ref(self, x):
            return [1]

    cases = [([True], "[1]", True, True), ([1], "[True]", False, False)]
    for out, expected, failed, said in cases:
        monkeypatch.setattr(review_track.problems, "load", lambda pid: FakeProblem())
        monkeypatch.setattr(review_track.grade, "run_sandbox", lambda *a, **k: ([{"out": out}], "ok"))
        got_failed, detail, got_said = review_track.check(
            {"problem": "p_fake", "file": "answer.py"},
            {"verdict": "wrong", "call": "f([1])", "expected": expected},
        )
        assert got_failed is failed
        assert detail == ("output differs" if failed else "same output as ref()")
        assert got_said is said


def test_check_does_not_credit_an_omitted_expected_value(monkeypatch):
    class FakeProblem:
        FUNC = "f"
        def ref(self):
            return None

    monkeypatch.setattr(review_track.problems, "load", lambda pid: FakeProblem())
    monkeypatch.setattr(review_track.grade, "run_sandbox", lambda *a, **k: ([{"out": None}], "ok"))
    item = {"problem": "p_fake", "file": "answer.py"}
    assert review_track.check(item, {"verdict": "wrong", "call": "f()"})[2] is False
    assert review_track.check(item, {"verdict": "wrong", "call": "f()", "expected": "None"})[2] is True


def test_check_evaluates_constant_expression_arguments(monkeypatch):
    """Reviewers write "-" * 2000 / [0] * 3 / starred sequences, not spelled-out literals."""
    class FakeProblem:
        FUNC = "f"
        def ref(self, *args):
            return list(args)

    seen = []
    def fake_sandbox(path, func, cases, wall_s):
        seen.append(cases)
        return [{"out": "different"}], "ok"

    monkeypatch.setattr(review_track.problems, "load", lambda pid: FakeProblem())
    monkeypatch.setattr(review_track.grade, "run_sandbox", fake_sandbox)
    item = {"problem": "p_fake", "file": "answer.py"}
    failed, detail, said = review_track.check(item, {"verdict": "wrong", "call": 'f("-" * 3 + "!")', "expected": '["---!"]'})
    assert (failed, detail, said) == (True, "output differs", True)
    assert seen == [[["---!"]]]
    failed, detail, said = review_track.check(item, {"verdict": "wrong", "call": "f(*[1, 2])", "expected": "[1, 2]"})
    assert (failed, detail, said) == (True, "output differs", True)
    assert seen[-1] == [[1, 2]]
    for call in ('f("x" * 10000000)', "f(x)", "f(10 ** 9)"):
        failed, detail, said = review_track.check(item, {"verdict": "wrong", "call": call, "expected": "1"})
        assert failed is False and detail.startswith("call not readable:") and said is None


def test_ask_bedrock_counts_replies_with_custom_prompt_ids_and_on_rerun(tmp_path, monkeypatch, capsys):
    review_set = tmp_path / "set.json"
    review_set.write_text(json.dumps([
        {"id": "q1", "prompt": "first prompt"},
        {"id": "q2", "prompt": "second prompt"},
    ]))
    replies = tmp_path / "replies"
    calls = []

    def fake_call(mid, eff, prompt, cwd):
        calls.append(prompt)
        return {"text": "```json\n{\"verdict\": \"correct\"}\n```", "finish_reason": "stop", "in_tok": 1, "out_tok": 1,
                "reasoning_tok": 0, "wall_s": 0.1, "cost_usd": 0.0001, "max_tokens": None, "error": None, "http_status": 200}, ""

    monkeypatch.setattr(review_track, "SET", str(review_set))
    monkeypatch.setattr(review_track.run, "call_bedrock", fake_call)
    review_track.ask_bedrock("us.amazon.ergo-1.0", str(replies), 0.00005)
    assert calls == ["first prompt"]
    assert "$0.0001" in capsys.readouterr().out
    review_track.ask_bedrock("us.amazon.ergo-1.0", str(replies), 0.00005)
    assert calls == ["first prompt"]


def test_ask_bedrock_rejects_duplicate_prompt_ids(tmp_path, monkeypatch):
    review_set = tmp_path / "set.json"
    review_set.write_text(json.dumps([
        {"id": "rv01", "prompt": "one"},
        {"id": "rv01", "prompt": "two"},
    ]))
    def fake_call(mid, eff, prompt, cwd):
        return {"text": "ok", "finish_reason": "stop", "in_tok": 1, "out_tok": 1, "reasoning_tok": 0,
                "wall_s": 0.1, "cost_usd": 0.0001, "max_tokens": None, "error": None, "http_status": 200}, ""
    monkeypatch.setattr(review_track, "SET", str(review_set))
    monkeypatch.setattr(review_track.run, "call_bedrock", fake_call)
    with pytest.raises(SystemExit, match="unique"):
        review_track.ask_bedrock("us.amazon.ergo-1.0", str(tmp_path / "replies"), 1.0)


def test_ask_bedrock_rejects_non_numeric_stop_at(tmp_path, monkeypatch):
    review_set = tmp_path / "set.json"
    review_set.write_text("[]")
    monkeypatch.setattr(review_track, "SET", str(review_set))
    with pytest.raises(SystemExit, match="STOP_AT_USD"):
        review_track.ask_bedrock("us.amazon.ergo-1.0", str(tmp_path / "replies"), "1")


def test_grade_replies_rejects_key_ids_with_path_separators(tmp_path, monkeypatch):
    key = tmp_path / "key.json"
    key.write_text(json.dumps({"bad/id": {"problem": "p01_overlap_minutes", "outcome": "pass", "grade_detail": ""}}))
    monkeypatch.setattr(review_track, "KEY", str(key))
    monkeypatch.setattr(review_track, "OUT", str(tmp_path))
    with pytest.raises(SystemExit, match="simple"):
        review_track.grade_replies("tester", str(tmp_path))


def test_pick_failed_key_write_leaves_set_and_key_untouched(tmp_path, monkeypatch):
    sol = tmp_path / "results" / "solutions"
    for pid in ("p01_overlap_minutes",):
        d = sol / pid
        d.mkdir(parents=True)
        (d / "index.md").write_text(
            "| config | phase | rep | outcome | grade detail | file | extra |\n"
            "|---|--|--|--|--|--|--|\n"
            "| luna-low | main | 1 | wrong | small case 0 | [main-r1.py](luna-low/main-r1.py) | x |\n"
            "| sol-high | main | 1 | pass |  | [main-r1.py](sol-high/main-r1.py) | x |\n")
        for sub in ("luna-low", "sol-high"):
            (d / sub).mkdir()
            (d / sub / "main-r1.py").write_text("def f():\n    return 1\n")
    out = tmp_path / "out"
    out.mkdir()
    set_path = out / "review-set.json"
    key_path = out / "review-key.json"
    set_path.write_text("old set")
    key_path.write_text("old key")
    monkeypatch.setattr(review_track, "ROOT", str(tmp_path))
    monkeypatch.setattr(review_track, "SOL", str(sol))
    monkeypatch.setattr(review_track, "OUT", str(out))
    monkeypatch.setattr(review_track, "SET", str(set_path))
    monkeypatch.setattr(review_track, "KEY", str(key_path))
    monkeypatch.setattr(review_track, "N_PROBLEMS", 1)
    monkeypatch.setattr(review_track.problems, "IDS", ["p01_overlap_minutes"])
    real_write = review_track.run.write_file_atomic
    writes = []

    def flaky_write(path, data, mode=0o644):
        writes.append(path)
        if len(writes) == 2:
            raise OSError("disk full")
        return real_write(path, data, mode)

    monkeypatch.setattr(review_track.run, "write_file_atomic", flaky_write)
    with pytest.raises(OSError, match="disk full"):
        review_track.pick()
    assert set_path.read_text() == "old set"
    assert key_path.read_text() == "old key"
    assert sorted(p.name for p in out.iterdir()) == ["review-key.json", "review-set.json"]


def test_write_pair_restores_the_first_file_when_the_second_replace_fails(tmp_path, monkeypatch):
    one, two = tmp_path / "set.json", tmp_path / "key.json"
    one.write_text("old set"); two.write_text("old key")
    real = review_track.os.replace

    def replace(src, dst, **kw):
        if str(dst) == str(two):
            raise OSError("rename failed")
        return real(src, dst, **kw)

    monkeypatch.setattr(review_track.os, "replace", replace)
    with pytest.raises(OSError, match="rename failed"):
        review_track._write_pair([(str(one), "new set"), (str(two), "new key")])
    assert (one.read_text(), two.read_text()) == ("old set", "old key")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["key.json", "set.json"]


def test_ask_bedrock_counts_a_reply_whose_prompt_left_the_set(tmp_path, monkeypatch):
    review_set = tmp_path / "set.json"
    review_set.write_text(json.dumps([{"id": "q2", "prompt": "second"}]))
    replies = tmp_path / "replies"
    replies.mkdir()
    (replies / "q1.json").write_text(json.dumps({"cost_usd": 1.0}))
    calls = []
    monkeypatch.setattr(review_track, "SET", str(review_set))
    monkeypatch.setattr(review_track.run, "call_bedrock", lambda *a, **k: calls.append(a))
    review_track.ask_bedrock("us.amazon.ergo-1.0", str(replies), 0.5)
    assert calls == []


def test_ask_bedrock_worst_case_reply_counts_input_allowance(tmp_path, monkeypatch):
    review_set = tmp_path / "set.json"
    review_set.write_text(json.dumps([{"id": "q2", "prompt": "second"}]))
    replies = tmp_path / "replies"
    replies.mkdir()
    (replies / "q1.json").write_text(json.dumps({"max_tokens": 131072}))
    calls = []
    monkeypatch.setattr(review_track, "SET", str(review_set))
    monkeypatch.setattr(review_track.run, "call_bedrock", lambda *a, **k: calls.append(a))
    review_track.ask_bedrock("us.amazon.ergo-1.0", str(replies), 0.44)
    assert calls == []


def test_grade_replies_scrubs_secrets_in_check_and_truth_detail(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "supersecretXYZ")
    key = tmp_path / "key.json"
    key.write_text(json.dumps({"rv01": {"problem": "p01_overlap_minutes", "outcome": "fail",
                                        "grade_detail": "bad supersecretXYZ", "file": "answer.py"}}))
    replies = tmp_path / "replies"
    replies.mkdir()
    (replies / "rv01.json").write_text(json.dumps(
        {"content": "```json\n{\"verdict\":\"wrong\",\"call\":\"f(1)\",\"expected\":\"2\"}\n```"}))
    (tmp_path / "answer.py").write_text("def f(x):\n    pass\n")

    class FakeProblem:
        FUNC = "f"

        def ref(self, x):
            return x

    monkeypatch.setattr(review_track, "KEY", str(key))
    monkeypatch.setattr(review_track, "OUT", str(tmp_path))
    monkeypatch.setattr(review_track, "ROOT", str(tmp_path))
    monkeypatch.setattr(review_track.problems, "load", lambda pid: FakeProblem())
    monkeypatch.setattr(review_track.grade, "run_sandbox",
                        lambda *a, **k: ([{"err": "RuntimeError: supersecretXYZ"}], "ok"))
    review_track.grade_replies("tester", str(replies))
    row = (tmp_path / "review-tester.jsonl").read_text()
    assert "supersecretXYZ" not in row and row.count("[REDACTED]") == 2
