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


def test_parse_codex_ignores_non_string_item_type():
    parsed = run.parse_codex(json.dumps({"type": "item.completed", "item": {"type": ["bad"]}}))
    assert parsed["tool_items"] == 0
    parsed = run.parse_codex(json.dumps({"type": "item.completed", "item": {"type": "tool_call"}}))
    assert parsed["tool_items"] == 1


@pytest.mark.parametrize("usage", [{"input_tokens": None}, {"input_tokens": "5"}, {"output_tokens": True, "reasoning_output_tokens": []}])
def test_parse_codex_tolerates_non_numeric_usage(usage):
    parsed = run.parse_codex(json.dumps({"type": "turn.completed", "usage": usage}))
    assert (parsed["in_tok"], parsed["out_tok"], parsed["reasoning_tok"]) == (0, 0, 0)


@pytest.mark.parametrize("usage", [
    {"input_tokens": -1},
    {"cached_input_tokens": float("inf")},
    {"output_tokens": float("nan")},
    {"reasoning_output_tokens": -0.5},
])
def test_parse_codex_rejects_impossible_token_counts(usage):
    parsed = run.parse_codex(json.dumps({"type": "turn.completed", "usage": usage}))
    assert (parsed["in_tok"], parsed["cached_tok"], parsed["out_tok"], parsed["reasoning_tok"]) == (0, 0, 0, 0)


def test_parse_codex_ignores_non_string_message_text():
    parsed = run.parse_codex(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": None}}))
    assert parsed["text"] == ""


def test_call_claude_rejects_non_object_json(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="[]", stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert res["is_error"] and res["error_type"] == "infrastructure"


def test_call_claude_is_error_with_exit_zero_is_infrastructure(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    body = json.dumps({"is_error": True, "result": "boom", "usage": {}})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert res["is_error"] and res["error_type"] == "infrastructure"
    fp = tmp_path / "row.json"; fp.write_text(json.dumps(res))
    assert run.cache_state(str(fp))[0] is None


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


def test_call_claude_tolerates_malformed_result(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    body = json.dumps({"is_error": True, "result": None, "usage": {"input_tokens": 1}})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert res["is_error"] and res["text"] == "" and res["in_tok"] == 1


def test_call_agy_tolerates_malformed_reply_fields(monkeypatch, tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": 5, "duration_seconds": "bad", "usage": {}})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["text"] == "" and res["api_duration_ms"] is None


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
    res, _ = _bedrock_reply(monkeypatch, tmp_path, {"choices": [{"message": {"content": 5, "reasoning": 7}, "finish_reason": "stop"}],
                                                    "usage": {"prompt_tokens": 1, "completion_tokens": 2,
                                                              "prompt_tokens_details": {"cached_tokens": "bad"}}})
    assert not res["is_error"] and res["text"] == "" and res["cached_tok"] == 0 and res["reasoning_chars"] == 0


def test_subq_stream_ignores_non_object_sse_and_null_usage(monkeypatch, tmp_path):
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    lines = [b"data: []\n", b"data: null\n",
             b"data: " + json.dumps({"choices": 5, "usage": None}).encode() + b"\n",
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


def test_cli_version_handles_missing_binary_and_short_output(monkeypatch):
    monkeypatch.setattr(run, "_versions", {})

    def missing(*a, **k):
        raise FileNotFoundError("no such CLI")

    monkeypatch.setattr(run.subprocess, "run", missing)
    with pytest.raises(SystemExit, match="cannot run"):
        run.cli_version("claude")

    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="grok\n", stderr="", returncode=0))
    with pytest.raises(SystemExit, match="no version token"):
        run.cli_version("grok")

    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="grok 1.0.70\n", stderr="", returncode=0))
    assert run.cli_version("grok") == "1.0.70"


def test_claude_spend_tolerates_null_cost_kind(tmp_path):
    row = tmp_path / "row.json"; row.write_text(json.dumps({"cost_kind": None, "cost_usd": 0.5}))
    assert run.claude_spend(str(tmp_path)) == 0.0


def test_malformed_cache_rows_fail_cleanly_in_state_and_spend(tmp_path):
    bad = tmp_path / "bad.json"; bad.write_text("{oops")
    with pytest.raises(SystemExit, match="cannot read cache row"):
        run.cache_state(str(bad))
    for fn in (run.claude_spend, run.subq_spend, run.bedrock_spend):
        with pytest.raises(SystemExit, match="cannot read cache row"):
            fn(str(tmp_path))

    clean = tmp_path / "clean"; clean.mkdir()
    not_object = clean / "list.json"; not_object.write_text("[1, 2]")
    with pytest.raises(SystemExit, match="expected a JSON object"):
        run.cache_state(str(not_object))
    assert run.claude_spend(str(clean)) == 0.0


@pytest.mark.parametrize("row", [
    {"is_error": True, "error_type": "infrastructure", "error": "x", "retry_count": "1"},
    {"is_error": True, "error_type": "infrastructure", "error": ["x"], "retry_count": 0},
])
def test_cache_state_rejects_malformed_field_types(tmp_path, row):
    fp = tmp_path / "row.json"
    fp.write_text(json.dumps(row))
    with pytest.raises(SystemExit, match="cannot read cache row"):
        run.cache_state(str(fp))


@pytest.mark.parametrize("bad_cost", [-0.01, float("nan"), float("inf"), "0.1", True])
@pytest.mark.parametrize("cli,model,spend", [
    ("claude", "claude-haiku-5-5", run.claude_spend),
    ("bedrock", "us.amazon.ergo-1.0", run.bedrock_spend),
    ("subq", "subq-savant-1.4", run.subq_spend),
])
def test_spend_ledgers_reject_impossible_cost_rows(tmp_path, cli, model, spend, bad_cost):
    row = {"cli": cli, "model": model, "cost_usd": bad_cost}
    (tmp_path / "row.json").write_text(json.dumps(row))
    with pytest.raises(SystemExit, match="cannot read cache row"):
        spend(str(tmp_path))


def test_spend_ledgers_reject_impossible_cost_in_previous_attempt(tmp_path):
    row = {"cli": "bedrock", "model": "us.amazon.ergo-1.0", "cost_usd": 0.1,
           "previous_attempt": {"cli": "bedrock", "model": "us.amazon.ergo-1.0", "cost_usd": -0.1}}
    (tmp_path / "row.json").write_text(json.dumps(row))
    with pytest.raises(SystemExit, match="cannot read cache row"):
        run.bedrock_spend(str(tmp_path))


def test_call_subq_stream_ignores_non_list_choices(monkeypatch, tmp_path):
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    lines = [b"data: " + json.dumps({"choices": 5, "usage": None}).encode() + b"\n",
             b"data: [DONE]\n"]
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(lines)
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Response())
    res, _ = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["text"] == "" and not res["is_error"] and res["usage_missing"]


def test_call_bedrock_truncated_stream_is_a_clean_failure(monkeypatch, tmp_path):
    import http.client
    kf = tmp_path / "bedrock_key"; kf.write_text("fake-key\n")
    monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "bedrock_spend", lambda *a, **k: 0.0)
    class Truncated:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): raise http.client.IncompleteRead(b"partial")
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Truncated())
    res, raw = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert res["is_error"] and res["outcome"] == "harness_error" and "IncompleteRead" in res["error"] and raw == ""


def test_parse_codex_keeps_text_when_later_event_is_malformed():
    lines = [json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}}),
             json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": 5}})]
    parsed = run.parse_codex("\n".join(lines))
    assert parsed["text"] == "ok" and not parsed["error"]


def test_call_agy_tolerates_malformed_duration(monkeypatch, tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": "ok", "duration_seconds": "bad"})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None


def test_agentic_cli_rejects_empty_duplicate_and_unsupported_configs(capsys):
    from bench.agentic import run as A
    for argv in (["--configs", ""], ["--configs", "haiku-low,haiku-low", "--tasks", "t1_discount", "--repeats", "1"],
                 ["--configs", "devin16slow-default", "--tasks", "t1_discount", "--repeats", "1"]):
        with pytest.raises(SystemExit) as exc:
            A.main(argv)
        assert exc.value.code == 2
        assert "usage:" in capsys.readouterr().err
    with pytest.raises(ValueError, match="duplicate configs"):
        A.parse_configs("haiku-low,haiku-low")
    with pytest.raises(ValueError, match="at least one config"):
        A.parse_configs("")


def test_agentic_run_claude_tolerates_non_list_content(monkeypatch, tmp_path):
    from bench.agentic import run as A
    lines = [json.dumps({"type": "assistant", "message": {"content": 123}}),
             json.dumps({"type": "assistant", "message": {"content": "plain text"}}),
             json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}),
             json.dumps({"type": "result", "usage": {}, "result": "ok"})]
    monkeypatch.setattr(A, "check_claude_budget", lambda: None)
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(lines), stderr="", returncode=0))
    res, _ = A.run_claude("claude-haiku-5-5", "low", "Solve", str(tmp_path))
    assert not res["is_error"] and res["tool_calls"] == {"Bash": 1}


def test_agentic_run_codex_ignores_non_string_item_type(monkeypatch, tmp_path):
    import contextlib
    from bench.agentic import run as A
    lines = [json.dumps({"type": "item.completed", "item": {"type": ["bad"], "command": "x"}}),
             json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}})]
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(lines), stderr="", returncode=0))
    monkeypatch.setattr(A, "isolated_codex_env", lambda: contextlib.nullcontext({}))
    res, _ = A.run_codex("gpt-6.1-sol", "medium", "Solve", str(tmp_path))
    assert not res["is_error"] and res["tool_calls"] == {}


def test_agentic_run_agy_tolerates_malformed_durations(monkeypatch, tmp_path):
    from bench.agentic import run as A
    monkeypatch.setattr(A, "agy_bin", lambda: "/fake/agy")
    for duration in ({"duration_seconds": "bad"}, {"duration_seconds": True}, {"duration_ms": {"bad": 1}}):
        body = json.dumps({"status": "SUCCESS", "response": "ok", **duration})
        monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
        res, _ = A.run_agy("gemini-4-neon-low", "low", "p", str(tmp_path))
        assert not res["is_error"] and res["api_duration_ms"] is None


def test_agentic_pytest_rejects_malformed_receipt(monkeypatch, tmp_path):
    from bench.agentic import run as A
    class FakePopen:
        def __init__(self, cmd, **kw):
            self.args = cmd
            self.returncode = 0
            self.pid = 0
            self.stdout = self.stderr = None
        def communicate(self, input=None, timeout=None): return "", ""
    monkeypatch.setattr(A.subprocess, "Popen", lambda *a, **k: FakePopen(*a, **k))
    monkeypatch.setattr(A, "_kill_group", lambda p: None)
    receipt = tmp_path / "receipt.json"
    receipt.write_text("{oops")
    res = A.pytest(str(tmp_path), "test_x.py")
    assert res["ok"] is False and res["tail"].startswith("invalid pytest receipt")
    receipt.write_text(json.dumps({"collected_ids": ["t"], "reports": [{"id": "t", "when": "call", "outcome": "bogus"}], "deselected": []}))
    res = A.pytest(str(tmp_path), "test_x.py")
    assert res["ok"] is False and res["tail"].startswith("invalid pytest receipt")
    receipt.write_text(json.dumps({"collected_ids": "not-a-list", "reports": [], "deselected": []}))
    res = A.pytest(str(tmp_path), "test_x.py")
    assert res["ok"] is False and res["tail"].startswith("invalid pytest receipt")


def test_agentic_export_rejects_malformed_cache_rows(monkeypatch, tmp_path):
    from bench.agentic import run as A
    cache = tmp_path / "cache"; cache.mkdir()
    monkeypatch.setattr(A, "CACHE", str(cache))
    out = tmp_path / "out.jsonl"
    (cache / "bad.json").write_text("{oops")
    with pytest.raises(SystemExit, match="cannot read cached agentic row"):
        A.export(str(out))
    (cache / "bad.json").write_text(json.dumps({"key": "k"}))
    with pytest.raises(SystemExit, match="missing required fields"):
        A.export(str(out))
    assert not out.exists()


def test_grade_all_cli_and_loader_reject_bad_input(monkeypatch, tmp_path):
    import subprocess, sys
    from bench import grade_all
    for args in (["--repeats", "abc"], ["--repeats", ""], ["--configs", ""], ["--phases", ","]):
        r = subprocess.run([sys.executable, "-m", "bench.grade_all", *args], capture_output=True, text=True)
        assert r.returncode == 2 and "usage:" in r.stderr

    monkeypatch.setattr(grade_all, "CALLS", str(tmp_path / "absent"))
    assert grade_all.load_calls() == []

    calls = tmp_path / "calls"; calls.mkdir()
    monkeypatch.setattr(grade_all, "CALLS", str(calls))
    (calls / "bad.json").write_text("{oops")
    with pytest.raises(SystemExit, match="cannot read cache row"):
        grade_all.load_calls()
    (calls / "bad.json").write_text(json.dumps({"config": "haiku-low"}))
    with pytest.raises(SystemExit, match="missing required fields"):
        grade_all.load_calls()


def test_grade_all_grade_text_rejects_invalid_grader_output(monkeypatch):
    from bench import grade_all
    monkeypatch.setattr(grade_all.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="not json"))
    with pytest.raises(SystemExit, match="invalid JSON"):
        grade_all.grade_text("p01_overlap_minutes", "def f(): pass\n")


def test_grade_all_main_sorts_null_timestamps(monkeypatch, tmp_path):
    from bench import grade_all
    monkeypatch.setattr(grade_all, "GRADES", str(tmp_path / "grades"))
    monkeypatch.setattr(grade_all, "grade_text", lambda *a: {"outcome": "pass"})
    def entry(ts, config):
        return {"ts": ts, "phase": "main", "config": config, "cli": "claude", "cli_version": "t", "model": "m", "effort": "low",
                "problem": "p01_overlap_minutes", "repeat": 1, "lanes": 1, "wall_s": 1.0, "is_error": False, "error": None, "text": ""}
    out = tmp_path / "out.jsonl"
    grade_all.main([entry(None, "b"), entry("2026-01-01", "a")], str(out))
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["config"] for r in rows] == ["b", "a"]


def test_deadline_targets_skips_malformed_rows_and_reports_missing_baseline(tmp_path):
    from bench import deadline
    path = tmp_path / "source.jsonl"
    path.write_text("{broken\n" + json.dumps(None) + "\n" + json.dumps({"config": "sonnet-medium", "problem": "p", "phase": "main", "repeat": 1, "wall_s": 30, "is_error": False}) + "\n"
                    + json.dumps({"config": "haiku-low", "problem": "p", "phase": "main", "repeat": 1, "wall_s": 45, "is_error": False}) + "\n")
    assert deadline.targets(path) == {"p": dict(sonnet_s=30, haiku_s=45, limit_s=60)}
    with pytest.raises(SystemExit, match="cannot read deadline baseline"):
        deadline.targets(tmp_path / "missing.jsonl")


def test_summarize_load_reports_malformed_rows(tmp_path):
    from analysis import summarize
    path = tmp_path / "rows.jsonl"
    path.write_text(json.dumps({"ok": 1}) + "\n{bad\n")
    with pytest.raises(SystemExit, match="rows.jsonl:2: invalid JSON row"):
        summarize.load(str(path))
    assert summarize.load(str(tmp_path / "absent.jsonl")) == []


def test_summarize_load_skips_blank_lines_and_rejects_non_object_rows(tmp_path):
    from analysis import summarize
    path = tmp_path / "rows.jsonl"
    path.write_text('{"ok": 1}\n\n{"ok": 2}\n')
    assert summarize.load(str(path), skip_blank=True) == [{"ok": 1}, {"ok": 2}]
    path.write_text('[1, 2]\n')
    with pytest.raises(SystemExit, match="rows.jsonl:1: invalid JSON row: expected a JSON object"):
        summarize.load(str(path))


def test_summarize_agentic_block_tolerates_null_task_complete():
    from analysis import summarize
    row = {"config": "haiku-low", "task": "t1", "task_complete": None, "visible_pass": True, "hidden_pass": True,
           "hidden": {"passed": 1, "failed": 0}, "wall_s": 1.0, "cli": "claude", "model": "m",
           "in_tok": 1, "cached_tok": 0, "out_tok": 1, "own_tests": False, "tests_tampered": False,
           "is_error": False}
    block = summarize.agentic_block([row])
    assert block["haiku-low"]["task_complete"] == 0 and block["haiku-low"]["hidden_pass"] == 1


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


def test_agy_callers_tolerate_infinite_duration(monkeypatch, tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": "ok", "usage": {}, "duration_seconds": float("inf")})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None
    from bench.agentic import run as A
    monkeypatch.setattr(A, "agy_bin", lambda: "/fake/agy")
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = A.run_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None


def test_agy_tools_ignores_non_string_names():
    from bench.agentic import run as A
    assert A._parse_agy_tools([{"name": ["not", "a", "name"]}, {"name": "read_file"}, "edit_file"]) == {"read_file": 1, "edit_file": 1}


def test_parse_reps_rejects_huge_range_without_allocating():
    with pytest.raises(ValueError, match="range exceeds"):
        run.parse_reps("1-100000000")
    assert run.parse_reps(f"1-{run.MAX_REPEATS}")[-1] == run.MAX_REPEATS


def test_grade_all_repairs_corrupt_grade_cache_atomically(monkeypatch, tmp_path):
    import hashlib
    from bench import grade_all as ga, problems
    grades = tmp_path / "grades"; grades.mkdir()
    monkeypatch.setattr(ga, "GRADES", str(grades))
    entry = dict(ts="2026-01-01T00:00:00+00:00", config="haiku-low", problem="p01_overlap_minutes", repeat=1,
                 is_error=False, text="```python\ndef f():\n    return 1\n```")
    ph = hashlib.sha256(open(problems.path(entry["problem"]), "rb").read()).hexdigest()[:16]
    code = ga.extract(entry["text"])
    gk = hashlib.sha256((ph + "\0" + code).encode()).hexdigest()
    gp = grades / (gk + ".json")
    gp.write_text("{corrupt")
    calls = []
    monkeypatch.setattr(ga, "grade_text", lambda pid, text: calls.append(text) or {"outcome": "pass", "cases": 1})
    out = tmp_path / "out.jsonl"
    ga.main([entry], str(out))
    assert calls == [code]
    assert json.loads(gp.read_text()) == {"outcome": "pass", "cases": 1}
    row = json.loads(out.read_text().strip())
    assert row["outcome"] == "pass" and row["passed"] is True
    assert not list(grades.glob("*.tmp"))


def test_spend_accepts_null_cost_kind_and_rejects_bad_cost_values(tmp_path):
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"cli": None, "model": None, "cost_kind": None, "cost_usd": 0.25}))
    assert run.claude_spend(tmp_path) == 0.0
    legacy.unlink()
    row = tmp_path / "claude.json"
    row.write_text(json.dumps({"cli": "claude", "cost_kind": "measured", "cost_usd": 0.25}))
    assert run.claude_spend(tmp_path) == 0.25
    row.unlink()
    for bad in ("0.25", -1, True, float("nan"), 10**400):
        row = tmp_path / "bad.json"
        row.write_text(json.dumps({"cli": "claude", "cost_kind": "measured", "cost_usd": bad}))
        with pytest.raises(SystemExit, match="cannot read cache row"):
            run.claude_spend(tmp_path)
        row.unlink()


def test_spend_rejects_unpriced_unknown_bedrock_model(tmp_path):
    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps({"cli": "bedrock", "model": "no-such-model", "cost_usd": None}))
    with pytest.raises(SystemExit, match="unknown model"):
        run.bedrock_spend(tmp_path)


@pytest.mark.parametrize("max_tokens", [-1, True, "32000", float("nan"), 1e308, 10**400])
def test_bedrock_spend_rejects_malformed_max_tokens(tmp_path, max_tokens):
    row = tmp_path / "row.json"
    row.write_text(json.dumps({"cli": "bedrock", "model": "us.amazon.ergo-1.0", "cost_usd": None, "max_tokens": max_tokens}))
    with pytest.raises(SystemExit, match="cannot read cache row"):
        run.bedrock_spend(tmp_path)


def test_spend_rejects_unpriced_unknown_subq_model(tmp_path):
    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps({"cli": "subq", "model": "no-such-model", "cost_usd": None}))
    with pytest.raises(SystemExit, match="unknown model"):
        run.subq_spend(tmp_path)


def test_rawindex_repo_task_counts_skips_malformed_and_non_object_rows(tmp_path):
    from analysis import rawindex
    results = tmp_path / "results"; results.mkdir()
    rows = [
        json.dumps({"config": "haiku-low", "visible_pass": True, "hidden_pass": True, "task_complete": True}),
        "{not json",
        "[]",
        json.dumps({"config": "", "visible_pass": True, "hidden_pass": True}),
        json.dumps({"config": "haiku-low", "visible_pass": False, "hidden_pass": False}),
    ]
    rows += [json.dumps({"config": 5, "visible_pass": True, "hidden_pass": True})]
    (results / "2026-10-22b-agentic.jsonl").write_text("\n".join(rows) + "\n")
    counts = rawindex.repo_task_counts(tmp_path)
    assert counts == ["| 2026-10-22b-agentic | haiku-low | 1/2 | 1/2 |"]
    assert rawindex.lanes([{"cli": 5, "config": "haiku-low"}, {"cli": "claude-code"}]) == "claude"


def test_review_track_cli_usage_errors(capsys):
    from tools import review_track
    for argv in ([], ["bogus"], ["pick", "extra"], ["grade", "only"], ["ask-bedrock", "m", "f"],
                 ["ask-bedrock", "m", "f", "abc"], ["ask-bedrock", "m", "f", "nan"],
                 ["ask-bedrock", "us.amazon.ergo-1.0", "f", "-1"]):
        with pytest.raises(SystemExit) as exc:
            review_track.main(argv)
        assert str(exc.value) and "usage:" in capsys.readouterr().err


def test_review_track_grade_handles_malformed_and_missing_replies(monkeypatch, tmp_path):
    from tools import review_track
    key = tmp_path / "key.json"; key.write_text(json.dumps({
        "rv01": {"problem": "p01", "outcome": "pass", "grade_detail": "ok"},
        "rv02": {"problem": "p01", "outcome": "pass", "grade_detail": "ok"},
        "rv03": {"problem": "p01", "outcome": "pass", "grade_detail": "ok"},
    }))
    replies = tmp_path / "replies"; replies.mkdir()
    (replies / "rv01.json").write_text("{broken")
    (replies / "rv02.json").write_text("[]")
    (replies / "rv03.json").write_text(json.dumps({"content": '```json\n{"verdict": "correct"}\n```'}))
    out = tmp_path / "out"; out.mkdir()
    monkeypatch.setattr(review_track, "KEY", str(key))
    monkeypatch.setattr(review_track, "OUT", str(out))
    review_track.grade_replies("tester", str(replies))
    rows = [json.loads(line) for line in (out / "review-tester.jsonl").read_text().splitlines()]
    assert [r["id"] for r in rows] == ["rv01", "rv02", "rv03"]
    assert rows[0]["result"] == "malformed reply" and rows[1]["result"] == "malformed reply"
    assert rows[2]["result"] == "correct accept"


def test_review_track_ask_bedrock_rejects_bad_model_and_missing_set(monkeypatch, tmp_path):
    from tools import review_track
    monkeypatch.setattr(review_track, "SET", str(tmp_path / "absent.json"))
    with pytest.raises(SystemExit, match="unknown Bedrock model"):
        review_track.ask_bedrock("no-such-model", str(tmp_path / "replies"), 1.0)
    with pytest.raises(SystemExit, match="cannot read"):
        review_track.ask_bedrock("us.amazon.ergo-1.0", str(tmp_path / "replies"), 1.0)


def test_cli_cost_duration_and_turn_fields_are_sanitized(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    body = json.dumps({"result": "ok", "usage": {}, "total_cost_usd": "bad", "duration_api_ms": -5, "num_turns": "x"})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert (res["cost_usd"], res["api_duration_ms"], res["turns"]) == (None, None, None)

    from bench.agentic import run as A
    monkeypatch.setattr(A, "check_claude_budget", lambda: None)
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"type": "result", "usage": {}, "total_cost_usd": float("inf"), "num_turns": True}) + "\n", stderr="", returncode=0))
    res, _ = A.run_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert (res["cost_usd"], res["turns"]) == (None, None)


def test_agy_callers_tolerate_overflowing_duration(monkeypatch, tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": "ok", "usage": {}, "duration_seconds": 1e308})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None
    from bench.agentic import run as A
    monkeypatch.setattr(A, "agy_bin", lambda: "/fake/agy")
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = A.run_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None

def test_cache_state_rejects_malformed_retry_count_and_non_string_error(tmp_path):
    fp = tmp_path / "row.json"
    for retry in ("0", None, [], True):
        fp.write_text(json.dumps({"is_error": True, "error": "x", "error_type": "infrastructure", "retry_count": retry}))
        with pytest.raises(SystemExit, match="cannot read cache row"):
            run.cache_state(str(fp))
    fp.write_text(json.dumps({"is_error": True, "error": 500, "error_type": "infrastructure", "retry_count": 0}))
    with pytest.raises(SystemExit, match="cannot read cache row"):
        run.cache_state(str(fp))


def test_cut_by_old_cap_rejects_malformed_prior_values():
    assert run.cut_by_old_cap([]) is False
    assert run.cut_by_old_cap({"cli": "bedrock", "finish_reason": "length", "max_tokens": 32000}) is False
    assert run.cut_by_old_cap({"cli": "bedrock", "model": "us.amazon.ergo-1.0", "finish_reason": "length", "max_tokens": "32000"}) is False
    assert run.cut_by_old_cap({"cli": "bedrock", "model": "us.amazon.ergo-1.0", "finish_reason": "length", "max_tokens": -1}) is False


def test_agentic_export_sorts_null_grader_version_as_legacy(monkeypatch, tmp_path):
    from bench.agentic import run as A
    cache = tmp_path / "cache"; cache.mkdir()
    out = tmp_path / "out.jsonl"
    base = {"config": "haiku-low", "task": "t1_discount", "repeat": 1, "cli": "claude"}
    (cache / "a.json").write_text(json.dumps({**base, "key": "a", "ts": "2026-01-01", "grader_version": None}))
    (cache / "b.json").write_text(json.dumps({**base, "key": "b", "ts": "2026-01-02", "grader_version": 3}))
    monkeypatch.setattr(A, "CACHE", str(cache))
    A.export(str(out))
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["key"] for r in rows] == ["b"]


def test_agentic_export_tolerates_null_ts_and_key(monkeypatch, tmp_path):
    from bench.agentic import run as A
    cache = tmp_path / "cache"; cache.mkdir()
    out = tmp_path / "out.jsonl"
    base = {"config": "haiku-low", "task": "t1_discount", "repeat": 1, "cli": "claude"}
    (cache / "a.json").write_text(json.dumps({**base, "key": None, "ts": None}))
    (cache / "b.json").write_text(json.dumps({**base, "task": "t2", "repeat": 2, "key": "b", "ts": "2026-01-02"}))
    (cache / "c.json").write_text(json.dumps({**base, "task": "t3", "repeat": 3, "key": "c", "ts": "2026-01-03", "grader_version": 10**400}))
    monkeypatch.setattr(A, "CACHE", str(cache))
    A.export(str(out))
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert {r["key"] for r in rows} == {None, "b", "c"}


def test_fast_gate_visible_reports_short_or_non_list_sandbox_results(monkeypatch):
    from types import SimpleNamespace
    from analysis import fast_gate
    monkeypatch.setattr(fast_gate.problems, "load", lambda pid: SimpleNamespace(FUNC="f", EXAMPLES=[([], 1), ([], 2)]))
    monkeypatch.setattr(fast_gate, "run_sandbox", lambda *a, **k: ([], "ok"))
    ok, detail = fast_gate.visible("p99", "def f(): return 1")
    assert ok is False and "sandbox returned 0 results" in detail
    monkeypatch.setattr(fast_gate, "run_sandbox", lambda *a, **k: ({"bad": 1}, "ok"))
    ok, detail = fast_gate.visible("p99", "def f(): return 1")
    assert ok is False and detail == "sandbox returned a non-list result"

@pytest.mark.parametrize("usage", [
    {"prompt_tokens": -1, "completion_tokens": 1},
    {"prompt_tokens": float("nan"), "completion_tokens": 1},
    {"prompt_tokens": 1, "completion_tokens": float("inf")},
    {"prompt_tokens": 1e308, "completion_tokens": 1e308},
    {"prompt_tokens": 10**400, "completion_tokens": 1},
])
def test_call_bedrock_rejects_nonfinite_or_negative_usage(monkeypatch, tmp_path, usage):
    res, _ = _bedrock_reply(monkeypatch, tmp_path, {"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}], "usage": usage})
    assert not res["is_error"] and res["usage_missing"] and res["cost_usd"] is None


def test_call_claude_rejects_negative_cost(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    body = json.dumps({"result": "ok", "usage": {}, "total_cost_usd": -1})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert not res["is_error"] and res["cost_usd"] is None


def test_claude_and_codex_overflowing_token_sums_stay_finite(monkeypatch, tmp_path):
    assert run._valid_cost(10**400) is False and run._finite_count(10**400) is False
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    body = json.dumps({"result": "ok", "usage": {"input_tokens": 1e308, "cache_read_input_tokens": 1e308}})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert res["in_tok"] == 0
    event = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1e308}})
    parsed = run.parse_codex(event + "\n" + event)
    assert parsed["in_tok"] == 0
    from tools import subq_probes
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    body = json.dumps({"result": "ok", "usage": {"input_tokens": 1e308, "cache_read_input_tokens": 1e308}})
    monkeypatch.setattr(subq_probes.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    assert subq_probes.haiku("hi")["in_tok"] == 0


def test_agy_huge_finite_duration_does_not_overflow(monkeypatch, tmp_path):
    from bench.agentic import run as A
    body = json.dumps({"status": "SUCCESS", "response": "ok", "usage": {}, "duration_seconds": 1e308})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    assert run.call_agy("gemini-4-neon-medium", "medium", "hi", str(tmp_path))[0]["api_duration_ms"] is None
    monkeypatch.setattr(A, "agy_bin", lambda: "/fake/agy")
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    assert A.run_agy("gemini-4-argon-medium", "medium", "hi", str(tmp_path))[0]["api_duration_ms"] is None

def test_rawindex_repo_task_counts_keeps_unicode_line_separators(tmp_path):
    from analysis import rawindex
    results = tmp_path / "results"; results.mkdir()
    row = {"config": "haiku-low", "visible_pass": True, "hidden_pass": True, "task_complete": True, "note": "a\u2028b\u2029c\x85d"}
    (results / "2026-10-22b-agentic.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    assert rawindex.repo_task_counts(tmp_path) == ["| 2026-10-22b-agentic | haiku-low | 1/1 | 1/1 |"]


def test_token_totals_survive_mixed_huge_int_and_float():
    assert run._token_sum(10**400, 1.0) == 0
    lines = "\n".join(json.dumps({"type": "turn.completed", "usage": {"input_tokens": n}}) for n in (10**400, 1.0))
    assert run.parse_codex(lines)["in_tok"] == 0


def test_load_calls_accepts_null_ts_and_still_requires_the_field(monkeypatch, tmp_path):
    from bench import grade_all
    monkeypatch.setattr(grade_all, "CALLS", str(tmp_path))
    row = {"ts": None, "config": "c", "phase": "main", "repeat": 1, "problem": "p01_overlap_minutes"}
    (tmp_path / "a.json").write_text(json.dumps(row))
    assert grade_all.load_calls() == [row]
    del row["ts"]
    (tmp_path / "a.json").write_text(json.dumps(row))
    with pytest.raises(SystemExit, match="missing required fields"):
        grade_all.load_calls()


def test_parse_codex_keeps_unicode_line_separators_inside_events():
    sep = "a\u2028b\u2029c"
    stdout = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": sep}}, ensure_ascii=False)
    parsed = run.parse_codex(stdout)
    assert parsed["text"] == sep


def test_agentic_stream_parsers_keep_unicode_line_separators(monkeypatch, tmp_path):
    from bench.agentic import run as agentic
    sep = "a\u2028b"
    body = json.dumps({"type": "result", "usage": {"input_tokens": 3, "output_tokens": 2}, "result": sep}, ensure_ascii=False)
    monkeypatch.setattr(agentic, "check_claude_budget", lambda: None)
    monkeypatch.setattr(agentic.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = agentic.run_claude("claude-haiku-5-5", "low", "Solve", str(tmp_path))
    assert not res["is_error"] and res["in_tok"] == 3 and res["out_tok"] == 2
    event = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 4, "output_tokens": 5}}, ensure_ascii=False)
    monkeypatch.setattr(agentic.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=event, stderr="", returncode=0))
    monkeypatch.setattr(agentic, "isolated_codex_env", lambda: __import__("contextlib").nullcontext({}))
    res, _ = agentic.run_codex("gpt-6.1-sol", "medium", "Solve", str(tmp_path))
    assert not res["is_error"] and res["in_tok"] == 4 and res["out_tok"] == 5
