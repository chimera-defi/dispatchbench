"""Malformed CLI arguments, empty CLI output, malformed provider replies and missing cache dirs fail cleanly."""
import json
from types import SimpleNamespace

import pytest

from bench import grade_all, run


def test_parse_reps_accepts_ranges_and_rejects_malformed():
    assert run.parse_reps("2") == [2]
    assert run.parse_reps("1-3") == [1, 2, 3]
    assert run.parse_reps("0") == [0]  # historical repeat 0 rows exist
    for bad in ("", "3-1", "abc", "1-", "-2", "1-2-3"):
        with pytest.raises(ValueError):
            run.parse_reps(bad)


@pytest.mark.parametrize("argv", [
    ["run", "--phase", "main", "--configs", "haiku-low", "--repeats", "5-1"],
    ["run", "--phase", "main", "--configs", "haiku-low", "--lanes", "0"],
    ["run", "--phase", "main", "--configs", "no-such-config"],
    ["run", "--phase", "main", "--configs", "haiku-low,haiku-low"],
    ["run", "--phase", "main", "--configs", "haiku-low", "--problems", "p99"],
    ["run", "--phase", "main", "--configs", ""],
])
def test_run_cli_rejects_bad_input_with_usage_error(argv, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as exc:
        run.main()
    assert exc.value.code == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_version_refuses_empty_output(monkeypatch):
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=""))
    monkeypatch.setattr(run, "_versions", {})
    with pytest.raises(SystemExit) as exc:
        run.cli_version("claude")
    assert "claude" in str(exc.value)


def test_parse_codex_ignores_non_object_json_lines(monkeypatch):
    out = "\n".join(["[]", "null", '"text"', '{"type":"turn.completed","usage":"bad"}',
                     '{"type":"item.completed","item":"bad"}', '{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}'])
    parsed = run.parse_codex(out)
    assert parsed["text"] == "ok" and parsed["in_tok"] == 0 and not parsed["error"]


@pytest.mark.parametrize("usage", [{"input_tokens": None}, {"input_tokens": "5"}, {"output_tokens": True, "reasoning_output_tokens": []}])
def test_parse_codex_tolerates_non_numeric_usage(usage):
    parsed = run.parse_codex(json.dumps({"type": "turn.completed", "usage": usage}))
    assert (parsed["in_tok"], parsed["out_tok"], parsed["reasoning_tok"]) == (0, 0, 0)


def test_call_claude_rejects_non_object_json(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="[]", stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert res["is_error"] and res["error_type"] == "infrastructure"


@pytest.mark.parametrize("usage", ["bad", ["x"], {"input_tokens": None}, {"output_tokens_details": "bad"}])
def test_call_claude_tolerates_malformed_usage(monkeypatch, tmp_path, usage):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    body = json.dumps({"result": "ok", "usage": usage})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert not res["is_error"] and res["text"] == "ok" and res["in_tok"] == 0 and res["reasoning_tok"] == 0


def test_call_agy_tolerates_malformed_usage(monkeypatch, tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": "ok", "usage": "bad"})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["text"] == "ok" and res["in_tok"] == 0


def _fake_response(body):
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return body.encode()
    return Response()


def _bedrock_reply(monkeypatch, tmp_path, body):
    kf = tmp_path / "bedrock_key"; kf.write_text("fake-key\n")
    monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "bedrock_spend", lambda *a, **k: 0.0)
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _fake_response(json.dumps(body)))
    return run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))


def test_call_bedrock_malformed_shapes_do_not_raise(monkeypatch, tmp_path):
    res, _ = _bedrock_reply(monkeypatch, tmp_path, {"choices": [None]})
    assert res["is_error"] and "unparseable reply" in res["error"]
    res, _ = _bedrock_reply(monkeypatch, tmp_path, {"choices": [{"message": "oops", "finish_reason": "stop"}]})
    assert not res["is_error"] and res["usage_missing"]
    res, _ = _bedrock_reply(monkeypatch, tmp_path, {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                                                    "usage": {"prompt_tokens": 1, "completion_tokens": None}})
    assert not res["is_error"] and res["usage_missing"] and res["cost_usd"] is None


def test_subq_stream_ignores_non_object_sse_and_null_usage(monkeypatch, tmp_path):
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    lines = [b"data: []\n", b"data: null\n",
             b"data: " + json.dumps({"choices": [None, {"delta": {"content": "hi"}}], "usage": None}).encode() + b"\n",
             b"data: " + json.dumps({"usage": {"prompt_tokens": 1, "completion_tokens": None}}).encode() + b"\n",
             b"data: [DONE]\n"]
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(lines)
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Response())
    res, _ = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["text"] == "hi" and not res["is_error"] and res["usage_missing"]


def test_malformed_key_files_fail_with_message(monkeypatch, tmp_path):
    empty = tmp_path / "empty"; empty.write_text("")
    monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(empty))
    with pytest.raises(SystemExit, match="empty key file"):
        run.bedrock_key()
    bad = tmp_path / "subq.env"; bad.write_text("OTHER=1\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(bad))
    with pytest.raises(SystemExit, match="missing SUBQ_API_KEY"):
        run.subq_key()


def test_check_grader_handles_missing_grades_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(grade_all, "GRADES", str(tmp_path / "absent"))
    monkeypatch.setitem(grade_all.GRADER_SHA, "grade.py", "not-the-real-hash")
    grade_all.check_grader()  # no cached grades yet: a changed grader is not stale history


def test_cli_and_provider_replies_with_non_string_fields_do_not_crash(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"is_error": True, "result": None}), stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert res["is_error"] and res["error"] == "" and res["text"] == ""
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"is_error": False, "result": ["not", "text"], "usage": {}}), stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert not res["is_error"] and res["text"] == ""
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"status": "SUCCESS", "response": {"not": "text"}, "usage": {}}), stderr="", returncode=0))
    res, _ = run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["text"] == ""


def test_bedrock_content_and_codex_text_must_be_strings(monkeypatch, tmp_path):
    kf = tmp_path / "key"; kf.write_text("fake-key\n")
    monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "bedrock_spend", lambda *a, **k: 0.0)
    body = json.dumps({"choices": [{"message": {"content": ["not", "text"]}, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _fake_response(body))
    res, _ = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert res["text"] == "" and grade_all.extract(res["text"]) == ""
    parsed = run.parse_codex(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": ["bad"]}}))
    assert parsed["text"] == ""
    assert grade_all.extract(["bad"]) == ""


@pytest.mark.parametrize("duration", ["1.2", {"x": 1}, ["1"], True])
def test_agy_callers_tolerate_malformed_duration(monkeypatch, tmp_path, duration):
    body = json.dumps({"status": "SUCCESS", "response": "ok", "usage": {}, "duration_seconds": duration})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None
    from bench.agentic import run as A
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = A.run_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None


def test_agy_tools_ignores_non_string_names():
    from bench.agentic import run as A
    assert A._parse_agy_tools([{"name": ["not", "a", "name"]}, {"name": "read_file"}, "edit_file"]) == {"read_file": 1, "edit_file": 1}
