"""The grading pipeline: reply extraction, the sandbox runner, the results-history guard and quota parsing.

These decide pass/fail and protect results/*.jsonl from silent rewrites, so they are tested without model calls."""
import hashlib
import io
import json
import os

import pytest

from bench import grade, grade_all, problems, run
from tools import codex_limits

PID = problems.IDS[0]


def entry(**kw):
    e = {"ts": "2026-12-15T00:00:00+00:00", "phase": "main", "config": "haiku-low", "cli": "claude",
         "cli_version": "test", "model": "claude-haiku-5-5", "effort": "low", "problem": PID, "repeat": 1,
         "lanes": 1, "wall_s": 1.0, "is_error": False, "error": None,
         "text": "```python\ndef f():\n    return 1\n```"}
    e.update(kw)
    return e


# --- bench.grade_all.extract: which fenced block becomes the graded source ---

@pytest.mark.parametrize("text,expected", [
    ("def f():\n    return 1\n", "def f():\n    return 1\n"),          # no fence: whole reply
    ("```python\ndef f(): return 1\n```", "def f(): return 1\n"),
    ("```\ndef f(): return 2\n```", "def f(): return 2\n"),              # bare fence counts
    ("```py\ndef f(): return 3\n```", "def f(): return 3\n"),
    ("```python3\ndef f(): return 4\n```", "def f(): return 4\n"),
    ("```Python\ndef f(): return 5\n```", "def f(): return 5\n"),        # capitalised language
    ("```PYTHON\ndef f(): return 6\n```", "def f(): return 6\n"),
    ("```python linenums\ndef f(): return 7\n```", "def f(): return 7\n"),  # info string after the language
    ("```python\r\ndef f(): return 8\r\n```", "def f(): return 8\r\n"),    # CRLF reply
    ("```\r\ndef f(): return 9\r\n```", "def f(): return 9\r\n"),          # bare CRLF fence
    ("```  \r\ndef f(): return 10\r\n```", "def f(): return 10\r\n"),       # bare CRLF fence with spaces
    ("```python\ndef f(): return 1\n```\nthen\n```python\ndef f(): return 2\n```",
     "def f(): return 2\n"),                                             # last block wins
    ("```bash\necho hi\n```", "```bash\necho hi\n```"),                  # non-python fence is not code
    ("```bash\necho hi\n```\n```python\ndef f(): return 11\n```", "def f(): return 11\n"),  # earlier non-python block skipped whole
    ("```text\nnote\n```\n```\ndef f(): return 12\n```", "def f(): return 12\n"),
    ("Use ``` to open a fence:\n```python\ndef f(): return 13\n```", "def f(): return 13\n"),  # stray inline fence does not swallow the code
    ("Use ``` to open a fence:\n```\ndef f(): return 14\n```", "def f(): return 14\n"),  # nor a bare-fenced code block
    ("```python\ndef f():\n    s = \'\'\'\n    ```\n    still\'\'\'\n    return 15\n```", "def f():\n    s = \'\'\'\n    ```\n    still\'\'\'\n    return 15\n"),  # 4-space indent is code, not a closing fence
    ("```python\ndef f():\n    s = \'\'\'\n```note\nstill\'\'\'\n    return 16\n```", "def f():\n    s = \'\'\'\n```note\nstill\'\'\'\n    return 16\n"),  # an info line inside code is not a close
    ("no code at all", "no code at all"),
    (None, ""),
    ("", ""),
])
def test_extract_picks_the_last_python_block(text, expected):
    assert grade_all.extract(text) == expected


# --- bench.grade.run_sandbox / _norm ---

def test_extract_does_not_close_a_fence_at_inline_backticks():
    text = "```python\ndef f():\n    return '```'\n```"
    assert grade_all.extract(text) == "def f():\n    return '```'\n"


@pytest.mark.parametrize("text,expected", [
    ("````python\ndef f():\n    return 1\n````", "def f():\n    return 1\n"),
    ("````python\ndef f():\n    return 1\n`````", "def f():\n    return 1\n"),
    ("````python\ns = '```'\ndef f():\n    return 2\n````", "s = '```'\ndef f():\n    return 2\n"),
    ("~~~python\ndef f():\n    return 3\n~~~", "def f():\n    return 3\n"),
    ("~~~python\ndef f():\n    return 3\n~~~~", "def f():\n    return 3\n"),
    ("````python\ndef f():\n    return 4\n```", "````python\ndef f():\n    return 4\n```"),
])
def test_extract_accepts_longer_fence_markers_and_tildes(text, expected):
    assert grade_all.extract(text) == expected


def test_run_sandbox_returns_outputs_and_timings(tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("def add(a, b):\n    return a + b\n")
    res, status = grade.run_sandbox(str(src), "add", [[1, 2], [3, 4]], wall_s=30)
    assert status == "ok"
    assert [r["out"] for r in res] == [3, 7]
    assert all(r["s"] >= 0 for r in res)


def test_run_sandbox_reports_case_errors_not_crashes(tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("def f(x):\n    if x:\n        raise ValueError('boom')\n    return x\n")
    res, status = grade.run_sandbox(str(src), "f", [[0], [1]], wall_s=30)
    assert status == "ok"
    assert res[0]["out"] == 0 and "ValueError" in res[1]["err"]


def test_run_sandbox_missing_function_is_a_load_crash(tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("X = 1\n")
    res, status = grade.run_sandbox(str(src), "missing", [[1]], wall_s=30)
    assert res is None and status.startswith("crash:") and "missing" in status


def test_run_sandbox_syntax_error_is_a_load_crash(tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("def f(:\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], wall_s=30)
    assert res is None and status.startswith("crash:")


def test_run_sandbox_wall_limit_is_a_timeout(tmp_path):
    src = tmp_path / "cand.py"
    src.write_text("def f(x):\n    return x\n")
    res, status = grade.run_sandbox(str(src), "f", [[1]], wall_s=0.001)
    assert res is None and status == "timeout"


def test_norm_flattens_containers_like_the_reference_cache():
    assert grade._norm({"a": (1, 2), "b": [[3]]}) == {"a": [1, 2], "b": [[3]]}


# --- bench.run.write_rows: results are history ---

def test_write_rows_appends_and_preserves_existing_bytes(tmp_path):
    p = tmp_path / "rows.jsonl"
    run.write_rows(str(p), ['{"a": 1}\n'])
    run.write_rows(str(p), ['{"a": 1}\n', '{"b": 2}\n'])
    assert p.read_text() == '{"a": 1}\n{"b": 2}\n'


def test_write_rows_is_idempotent(tmp_path):
    p = tmp_path / "rows.jsonl"
    lines = ['{"a": 1}\n', '{"b": 2}\n']
    run.write_rows(str(p), lines)
    run.write_rows(str(p), lines)
    assert p.read_text() == '{"a": 1}\n{"b": 2}\n'


def test_write_rows_refuses_to_drop_an_existing_row(tmp_path):
    p = tmp_path / "rows.jsonl"
    run.write_rows(str(p), ['{"a": 1}\n', '{"b": 2}\n'])
    with pytest.raises(SystemExit, match="refusing to rewrite"):
        run.write_rows(str(p), ['{"a": 1}\n', '{"b": 3}\n'])
    assert p.read_text() == '{"a": 1}\n{"b": 2}\n'


def test_write_rows_does_not_duplicate_a_repeated_new_line(tmp_path):
    p = tmp_path / "rows.jsonl"
    run.write_rows(str(p), ['{"a": 1}\n', '{"a": 1}\n', '{"b": 2}\n'])
    assert p.read_text() == '{"a": 1}\n{"b": 2}\n'


# --- bench.grade_all.check_grader: cached grades die with the grader ---

def test_check_grader_refuses_stale_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADER_SHA", {"grade.py": "0" * 64})
    monkeypatch.setattr(grade_all, "GRADES", tmp_path)
    (tmp_path / "cached.json").write_text("{}")
    with pytest.raises(SystemExit, match="clear cache/grades"):
        grade_all.check_grader()


def test_check_grader_allows_empty_cache_and_matching_hash(tmp_path, monkeypatch):
    empty = tmp_path / "empty"; empty.mkdir()
    monkeypatch.setattr(grade_all, "GRADES", empty)
    grade_all.check_grader()  # no cached grades: nothing to protect
    real = hashlib.sha256(open(os.path.join(os.path.dirname(grade_all.__file__), "grade.py"), "rb").read()).hexdigest()
    monkeypatch.setattr(grade_all, "GRADER_SHA", {"grade.py": real})
    (tmp_path / "cached.json").write_text("{}")
    monkeypatch.setattr(grade_all, "GRADES", tmp_path)
    grade_all.check_grader()


# --- bench.grade_all.main: entries -> graded rows ---

def test_main_replaces_lone_surrogates_before_hashing_and_grading(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    seen = []
    monkeypatch.setattr(grade_all, "grade_text",
                        lambda pid, code: seen.append(code) or {"outcome": "crash", "detail": "bad unicode"})
    out = tmp_path / "rows.jsonl"
    text = "```python\ndef f():\n    return '" + chr(0xD800) + "'\n```"
    grade_all.main([entry(text=text)], out)
    assert len(seen) == 1 and chr(0xD800) not in seen[0] and "\ufffd" in seen[0]
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["outcome"] == "crash"


def test_main_maps_outcomes_and_never_grades_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    calls = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: calls.append(code) or {"outcome": "pass"})
    entries = [entry(is_error=True, error="HTTP 500", text=None),
               entry(config="sonnet-medium", ts="2026-12-15T00:00:01+00:00", text=""),
               entry(config="haiku-low", repeat=2, ts="2026-12-15T00:00:02+00:00")]
    out = tmp_path / "rows.jsonl"
    grade_all.main(entries, out)
    rows = [json.loads(l) for l in out.read_text().splitlines()]
    assert [r["outcome"] for r in rows] == ["harness_error", "no_code", "pass"]
    assert [r["passed"] for r in rows] == [False, False, True]
    assert calls == ["def f():\n    return 1\n"]  # only the gradeable entry reached the grader
    assert rows[0]["grade_detail"] == "HTTP 500"
    assert all(r["rung"] == problems.load(PID).RUNG for r in rows)


def test_main_uses_the_grade_cache_for_identical_code(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    calls = []
    monkeypatch.setattr(grade_all, "grade_text",
                        lambda pid, code: calls.append(code) or {"outcome": "wrong", "detail": "small case 0", "case": 0})
    same = "```python\nprint(1)\n```"
    grade_all.main([entry(config="haiku-low", repeat=1, text=same),
                    entry(config="sonnet-medium", repeat=1, ts="2026-12-15T00:00:01+00:00", text=same)],
                   tmp_path / "rows.jsonl")
    assert len(calls) == 1
    rows = [json.loads(l) for l in (tmp_path / "rows.jsonl").read_text().splitlines()]
    assert all(r["outcome"] == "wrong" and r["passed"] is False for r in rows)
    assert rows[0]["grade_detail"] == "small case 0" and rows[1]["grade_detail"] == "small case 0"


def test_main_carries_previous_attempt_for_bedrock_reruns(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    prev = {"ts": "t0", "phase": "main", "max_tokens": 32000, "finish_reason": "length",
            "out_tok": 32000, "reasoning_tok": 1, "wall_s": 9.0, "cost_usd": 0.01, "is_error": False, "secret": "dropped"}
    grade_all.main([entry(cli="bedrock", previous_attempt=prev)], tmp_path / "rows.jsonl")
    row = json.loads((tmp_path / "rows.jsonl").read_text())
    assert row["previous_attempt"] == {k: prev[k] for k in
                                     ("ts", "phase", "max_tokens", "finish_reason", "out_tok", "reasoning_tok", "wall_s", "cost_usd", "is_error")}


def test_main_skips_calls_already_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    graded = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: graded.append(code) or {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    grade_all.main([entry(key="k1")], out)
    before = out.read_text().splitlines()
    grade_all.main([entry(key="k1", codex_home="isolated")], out)  # the same call regraded; its row bytes drift
    after = out.read_text().splitlines()
    assert after == before
    assert len(graded) == 1  # the regrade never reached the grader


def test_main_skips_calls_recorded_in_the_appendix(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    graded = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: graded.append(code) or {"outcome": "pass"})
    app = tmp_path / "appendix"
    app.mkdir()
    monkeypatch.setattr(grade_all, "APPENDIX", app)
    out = tmp_path / "rows.jsonl"
    (app / "harness_bias.jsonl").write_text(json.dumps({"key": "k1"}) + "\n")
    grade_all.main([entry(key="k1")], out)  # recorded by key: skipped, never graded
    assert out.read_text() == ""
    assert not graded
    (app / "harness_bias.jsonl").write_text(json.dumps(
        {"config": "haiku-low", "phase": "main", "problem": PID, "repeat": 1, "prompt_sha": "ps"}) + "\n")
    grade_all.main([entry(key="k2", prompt_sha="ps")], out)  # re-fired: fresh key, same cell
    assert out.read_text() == ""
    assert not graded
    grade_all.main([entry(key="k2", prompt_sha="ps", previous_attempt={"ts": "t0"})], out)  # a rerun still grades
    assert len(graded) == 1
    assert len(out.read_text().splitlines()) == 1


def test_main_refuses_a_symlinked_grade_cache(tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o755)
    elsewhere.chmod(0o755)
    (tmp_path / "grades").symlink_to(elsewhere)
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    with pytest.raises(OSError, match="symlinked"):
        grade_all.main([], tmp_path / "rows.jsonl")
    assert elsewhere.stat().st_mode & 0o777 == 0o755


def test_main_still_records_reruns_of_recorded_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    prev = {"ts": "t0", "phase": "main", "max_tokens": 32000, "finish_reason": "length",
            "out_tok": 32000, "reasoning_tok": 1, "wall_s": 9.0, "cost_usd": 0.01, "is_error": False}
    out = tmp_path / "rows.jsonl"
    grade_all.main([entry(key="k1")], out)
    grade_all.main([entry(key="k1", cli="bedrock", previous_attempt=prev)], out)
    rows = [json.loads(l) for l in out.read_text().splitlines()]
    assert len(rows) == 2
    assert rows[1]["previous_attempt"]["ts"] == "t0"


def test_main_keeps_a_later_retry_and_not_a_regrade_of_the_same_one(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    first = entry(key="k1", cli="bedrock", previous_attempt={"ts": "t0"})
    second = entry(key="k1", cli="bedrock", previous_attempt={"ts": "t1"}, ts="2026-12-15T00:00:09+00:00")
    grade_all.main([first], out)
    grade_all.main([first], out)
    grade_all.main([second], out)
    assert len(out.read_text().splitlines()) == 2


def test_main_keeps_optional_call_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    e = entry(finish_reason="stop", max_tokens=131072, http_status=200,
              limit_s=60, sonnet_s=30, haiku_s=20, within_limit=True)
    grade_all.main([e], tmp_path / "rows.jsonl")
    row = json.loads((tmp_path / "rows.jsonl").read_text())
    for k in ("finish_reason", "max_tokens", "http_status", "limit_s", "sonnet_s", "haiku_s", "within_limit"):
        assert row[k] == e[k]


def test_grade_all_rejects_partial_deadline_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda *a: {"outcome": "pass"})
    with pytest.raises(SystemExit, match="limit fields"):
        grade_all.main([entry(limit_s=60)], tmp_path / "rows.jsonl")


# --- tools.codex_limits.read_limits: quota parsing, no account data kept ---

class _FakeStdin:
    def __init__(self): self.buf = io.StringIO()
    def write(self, s): return self.buf.write(s)
    def flush(self): pass


class _FakeProc:
    def __init__(self, lines):
        self.stdout = iter(lines)
        self.stdin = _FakeStdin()
        self.killed = False
    def kill(self): self.killed = True


def _reply(rid, payload):
    return json.dumps({"id": rid, "result": payload}) + "\n"


def test_read_limits_parses_windows_and_kills_the_server(monkeypatch):
    lines = ["not json\n", "[]\n", "null\n",
             _reply(1, {"ok": True}),
             _reply(99, {"ignored": True}),
             _reply(2, {"rateLimits": {"planType": "pro",
                                      "primary": {"usedPercent": 42.5, "windowDurationMins": 10080, "resetsAt": 1767225600},
                                      "secondary": None, "rateLimitReachedType": None}})]
    proc = _FakeProc(lines)
    monkeypatch.setattr(codex_limits.subprocess, "Popen", lambda *a, **k: proc)
    out = codex_limits.read_limits()
    assert proc.killed
    assert out["plan"] == "pro"
    assert out["primary"]["used_percent"] == 42.5
    assert out["primary"]["window_mins"] == 10080
    assert out["primary"]["resets_at"].startswith("2026-01-01")
    assert out["secondary"] is None and out["limit_reached"] is None
    # only the limit fields survive: no account ids from the reply
    assert set(out) == {"plan", "primary", "secondary", "limit_reached"}


def test_read_limits_exits_when_the_server_closes_early(monkeypatch):
    proc = _FakeProc([_reply(1, {"ok": True})])
    monkeypatch.setattr(codex_limits.subprocess, "Popen", lambda *a, **k: proc)
    with pytest.raises(SystemExit, match="closed without a reply"):
        codex_limits.read_limits()
    assert proc.killed


def test_read_limits_redacts_secrets_in_non_string_error_messages(monkeypatch):
    monkeypatch.setenv("CODEX_API_KEY", "sk-live-secret123")
    lines = [_reply(1, {"ok": True}),
             json.dumps({"id": 2, "error": {"code": -32000, "message": {"detail": "key sk-live-secret123"}}}) + "\n"]
    proc = _FakeProc(lines)
    monkeypatch.setattr(codex_limits.subprocess, "Popen", lambda *a, **k: proc)
    with pytest.raises(SystemExit) as exc:
        codex_limits.read_limits()
    assert "[REDACTED]" in str(exc.value) and "sk-live-secret123" not in str(exc.value)


@pytest.mark.parametrize("code", ["sk-live-secret123", {"detail": "sk-live-secret123"}])
def test_read_limits_redacts_secrets_in_error_codes(monkeypatch, code):
    monkeypatch.setenv("CODEX_API_KEY", "sk-live-secret123")
    lines = [_reply(1, {"ok": True}),
             json.dumps({"id": 2, "error": {"code": code, "message": "bad"}}) + "\n"]
    proc = _FakeProc(lines)
    monkeypatch.setattr(codex_limits.subprocess, "Popen", lambda *a, **k: proc)
    with pytest.raises(SystemExit) as exc:
        codex_limits.read_limits()
    assert "[REDACTED]" in str(exc.value) and "sk-live-secret123" not in str(exc.value)


@pytest.mark.parametrize("err", [{}, 0, "", False])
def test_read_limits_fails_on_falsy_error_members(monkeypatch, err):
    lines = [_reply(1, {"ok": True}),
             json.dumps({"id": 2, "error": err, "result": {"rateLimits": {"planType": "pro"}}}) + "\n"]
    proc = _FakeProc(lines)
    monkeypatch.setattr(codex_limits.subprocess, "Popen", lambda *a, **k: proc)
    with pytest.raises(SystemExit, match="codex app-server error"):
        codex_limits.read_limits()
    assert proc.killed


def test_read_limits_ignores_non_object_json_lines(monkeypatch):
    lines = ["[]\n", "null\n", _reply(1, {"ok": True}),
             _reply(2, {"rateLimits": {"primary": None, "secondary": None, "planType": "pro"}})]
    proc = _FakeProc(lines)
    monkeypatch.setattr(codex_limits.subprocess, "Popen", lambda *a, **k: proc)
    assert codex_limits.read_limits()["plan"] == "pro"


@pytest.mark.parametrize("expected,actual", [(1, True), ([1], [True]), ({"a": 1}, {"a": True})])
def test_grade_source_distinguishes_booleans_from_numbers(monkeypatch, tmp_path, expected, actual):
    from types import SimpleNamespace
    src = tmp_path / "cand.py"
    src.write_text(f"def solve(x):\n    return {actual!r}\n")
    monkeypatch.setattr(grade.problems, "load", lambda pid: SimpleNamespace(FUNC="solve"))
    monkeypatch.setattr(grade, "cases_for", lambda pid: ([[1]], []))
    monkeypatch.setattr(grade, "expected_for", lambda pid: {"small": [expected], "big": [], "ref_s": []})
    got = grade.grade_source("p99", str(src))
    assert got["outcome"] == "wrong", got


@pytest.mark.parametrize("payload", [
    {},
    {"rateLimits": True},
    {"rateLimits": {"planType": "pro", "primary": ["bad"], "secondary": {"usedPercent": 1}}},
    {"rateLimits": {"planType": "pro", "primary": {"usedPercent": 1, "windowDurationMins": 10080, "resetsAt": 1e308}}},
    {"rateLimits": {"planType": "pro", "primary": {"usedPercent": 10**400, "windowDurationMins": 10080, "resetsAt": 1}}},
])
def test_read_limits_tolerates_malformed_quota_fields(monkeypatch, payload):
    proc = _FakeProc([_reply(1, {}), _reply(2, payload)])
    monkeypatch.setattr(codex_limits.subprocess, "Popen", lambda *a, **k: proc)
    out = codex_limits.read_limits()
    assert out["primary"] is None and out["secondary"] is None

def test_main_tolerates_non_string_errors_and_malformed_previous_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    e1 = entry(is_error=True, error=500, text=None)
    e2 = entry(config="sonnet-medium", cli="bedrock", previous_attempt=["bad"], ts="2026-12-15T00:00:01+00:00")
    out = tmp_path / "rows.jsonl"
    grade_all.main([e1, e2], out)
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert rows[0]["grade_detail"] == "500" and rows[1]["outcome"] == "pass" and "previous_attempt" not in rows[1]


def test_main_skips_recorded_rows_with_unicode_separators(tmp_path, monkeypatch):
    sep = "a\u2028b"
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "APPENDIX", tmp_path / "no-appendix")
    graded = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: graded.append(code) or {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    row = entry(key="k1")
    row["grade_detail"] = sep
    out.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    before = out.read_text(encoding="utf-8")
    grade_all.main([entry(key="k1", codex_home="isolated")], out)
    assert graded == []
    assert out.read_text(encoding="utf-8") == before


def test_main_skips_appendix_rows_with_unicode_separators(tmp_path, monkeypatch):
    sep = "a\u2028b"
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    app = tmp_path / "appendix"
    app.mkdir()
    (app / "harness_bias.jsonl").write_text(
        json.dumps({"key": "k2", "note": sep}, ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setattr(grade_all, "APPENDIX", str(app))
    graded = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: graded.append(code) or {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    grade_all.main([entry(key="k2")], out)
    assert graded == []
    assert not out.exists() or out.read_text() == ""


def test_main_rejects_non_string_prompt_sha_without_traceback(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    with pytest.raises(SystemExit, match="prompt_sha must be a string"):
        grade_all.main([entry(prompt_sha=["ps"])], tmp_path / "rows.jsonl")
    app = tmp_path / "appendix"; app.mkdir()
    (app / "rows.jsonl").write_text(json.dumps({"prompt_sha": ["ps"]}) + "\n")
    monkeypatch.setattr(grade_all, "APPENDIX", str(app))
    grade_all.main([entry(prompt_sha="ps")], tmp_path / "rows.jsonl")
    assert len((tmp_path / "rows.jsonl").read_text().splitlines()) == 1


def test_main_tolerates_malformed_recorded_identity_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    app = tmp_path / "appendix"; app.mkdir()
    (app / "bad.jsonl").write_text(json.dumps({"config": [], "prompt_sha": "ps"}) + "\n")
    (app / "raw.jsonl").write_bytes(b"\xff\xfe\n")
    monkeypatch.setattr(grade_all, "APPENDIX", str(app))
    out = tmp_path / "rows.jsonl"
    out.write_text(json.dumps({"config": [], "problem": PID}) + "\n")
    grade_all.main([entry(key="k2", prompt_sha="ps")], out)
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(rows) == 2 and rows[-1]["key"] == "k2" and rows[-1]["outcome"] == "pass"


def test_main_tolerates_non_utf8_existing_results(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "APPENDIX", tmp_path / "no-appendix")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    out.write_bytes(b"\xff\xfe\n")
    grade_all.main([entry(key="k2")], out)
    assert out.read_bytes().startswith(b"\xff\xfe\n")
    rows = [json.loads(line) for line in out.read_bytes().splitlines()[1:]]
    assert len(rows) == 1 and rows[0]["key"] == "k2" and rows[0]["outcome"] == "pass"


def test_main_reads_recorded_appendix_rows_past_non_utf8_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    app = tmp_path / "appendix"; app.mkdir()
    (app / "harness_bias.jsonl").write_bytes(
        b'{"key":"k1","note":"bad \xff"}\n' +
        json.dumps({"key": "k2"}).encode() + b"\n")
    monkeypatch.setattr(grade_all, "APPENDIX", str(app))
    graded = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: graded.append(code) or {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    grade_all.main([entry(key="k2")], out)
    assert graded == []
    assert not out.exists() or out.read_text() == ""


def test_appendix_rows_with_unhashable_fields_are_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    app = tmp_path / "appendix"; app.mkdir()
    (app / "bad.jsonl").write_text(
        json.dumps({"config": ["x"], "phase": "main", "problem": PID, "repeat": 1, "prompt_sha": "ps"}) + "\n" +
        json.dumps({"config": "haiku-low", "phase": "main", "problem": PID, "repeat": [1], "prompt_sha": "ps"}) + "\n")
    monkeypatch.setattr(grade_all, "APPENDIX", str(app))
    graded = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: graded.append(code) or {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    grade_all.main([entry(key="k1", prompt_sha="ps")], out)
    assert len(graded) == 1 and len(out.read_text().splitlines()) == 1


def test_main_does_not_skip_originals_recorded_only_by_an_appendix_rerun(tmp_path, monkeypatch):
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    app = tmp_path / "appendix"; app.mkdir()
    (app / "reruns.jsonl").write_text(
        json.dumps({"key": "kr", "ts": "t0", "previous_attempt": {"ts": "t-1"}}) + "\n" +
        json.dumps({"key": "kfresh", "config": "haiku-low", "phase": "main", "problem": PID, "repeat": 1,
                    "prompt_sha": "ps", "previous_attempt": {"ts": "t-1"}}) + "\n")
    monkeypatch.setattr(grade_all, "APPENDIX", str(app))
    graded = []
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: graded.append(code) or {"outcome": "pass"})
    out = tmp_path / "rows.jsonl"
    grade_all.main([entry(key="kr"), entry(key="korig", prompt_sha="ps")], out)
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(graded) == 1 and [r["key"] for r in rows] == ["kr", "korig"]


def test_extract_ignores_an_inline_backtick_triple_that_is_not_a_fence():
    text = "```python\nprint(1)\n```\n```python``` prints one.\n```python\nprint(2)\n```\n"
    assert grade_all.extract(text) == "print(2)\n"
