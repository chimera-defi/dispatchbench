"""Unit tests for the Antigravity (agy) agentic runner in bench/agentic/run.py (no live CLI calls)."""
import json
import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import run as B
from bench.agentic import run as A


def test_agy_constants_and_config_selection():
    assert A.AGY_FLAGS == ["--dangerously-skip-permissions", "--output-format", "json"]
    assert Path(A.AGY_OUT) == Path(A.ROOT) / "results" / "2026-11-26-agy-agentic.jsonl"

    assert A.parse_configs("argon-medium,neon-low,neon-medium,hydrogen-high") == [
        "argon-medium",
        "neon-low",
        "neon-medium",
        "hydrogen-high",
    ]
    assert A.parse_configs(["argon-medium", "neon-low,hydrogen-high"]) == [
        "argon-medium",
        "neon-low",
        "hydrogen-high",
    ]
    for cfg in ("argon-medium", "neon-low", "neon-medium", "hydrogen-high", "orch-neon-medium", "agy-sonnet55-default", "agy-opus55-medium"):
        assert B.CONFIGS[cfg][0] == "agy"

    with pytest.raises(ValueError, match="unknown configs: no-such-config"):
        A.parse_configs("argon-medium,no-such-config")


@pytest.mark.parametrize(
    "config,expect_effort",
    [
        ("argon-medium", "medium"),
        ("neon-low", "low"),
        ("neon-medium", "medium"),
        ("hydrogen-high", "high"),
        ("carbon-medium", "medium"),
        ("orch-neon-medium", None),
        ("agy-sonnet55-default", None),
        ("agy-opus55-medium", None),
        ("agy-sonnet46-default", None),
        ("agy-gptoss120b-medium", None),
    ],
)
def test_agy_cmd_flags_and_effort_omission(monkeypatch, config, expect_effort):
    monkeypatch.setattr(A, "agy_bin", lambda: "/usr/local/bin/agy")
    cli, mid, eff = B.CONFIGS[config]
    assert cli == "agy"

    cmd = A.agy_cmd(mid, eff, "Fix the bug in repo.")
    assert cmd[:5] == ["/usr/local/bin/agy", "-p", "Fix the bug in repo.", "--model", mid]
    assert "--dangerously-skip-permissions" in cmd
    assert cmd[-3:] == ["--dangerously-skip-permissions", "--output-format", "json"]
    if expect_effort is not None:
        idx = cmd.index("--effort")
        assert cmd[idx + 1] == expect_effort
    else:
        assert "--effort" not in cmd


def test_agy_cmd_omits_default_or_empty_effort(monkeypatch):
    monkeypatch.setattr(A, "agy_bin", lambda: "/bin/agy")
    assert "--effort" not in A.agy_cmd("gemini-4-neon", "default", "prompt")
    assert "--effort" not in A.agy_cmd("gemini-4-neon", "", "prompt")
    assert "--effort" not in A.agy_cmd("gemini-4-neon", None, "prompt")


def test_agy_bin_path_lookup_and_local_bin_fallback(monkeypatch, tmp_path):
    monkeypatch.delenv("AGY_BIN", raising=False)
    monkeypatch.setattr(A, "AGY", "agy")

    # 1. Found on PATH
    monkeypatch.setattr(A.shutil, "which", lambda exe: "/opt/bin/agy" if exe == "agy" else None)
    assert A.agy_bin() == "/opt/bin/agy"

    # 2. Not on PATH -> fallback to ~/.local/bin/agy when executable
    fake_home = tmp_path / "home"
    fallback = fake_home / ".local" / "bin" / "agy"
    fallback.parent.mkdir(parents=True)
    fallback.write_text("#!/bin/sh\necho 1.5.18\n")
    fallback.chmod(fallback.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setattr(A.shutil, "which", lambda exe: None)
    assert A.agy_bin() == str(fallback)

    # 3. Not executable -> returns bare "agy"
    fallback.chmod(0o644)
    assert A.agy_bin() == "agy"

    # 4. AGY_BIN env override
    monkeypatch.setenv("AGY_BIN", "/custom/agy-bin")
    assert A.agy_bin() == "/custom/agy-bin"

    # 5. Module-level AGY override takes precedence over AGY_BIN
    monkeypatch.setattr(A, "AGY", "/override/agy")
    assert A.agy_bin() == "/override/agy"


def test_cli_version_agy_uses_resolved_binary(monkeypatch):
    monkeypatch.setattr(B, "_versions", {})
    monkeypatch.setattr(A, "agy_bin", lambda: "/home/u/.local/bin/agy")
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        return SimpleNamespace(stdout="1.5.18\n", stderr="", returncode=0)

    monkeypatch.setattr(A.subprocess, "run", fake_run)
    assert A.cli_version("agy") == "1.5.18"
    assert A.cli_version("agy") == "1.5.18"  # cached
    assert seen == [["/home/u/.local/bin/agy", "--version"]]


def test_run_agy_success_json_parsing(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "agy_bin", lambda: "/fake/agy")
    captured = {}
    payload = {
        "status": "SUCCESS",
        "response": "Implemented discount codes and added tests.",
        "duration_seconds": 42.356,
        "num_turns": 7,
        "tool_calls": [{"name": "read_file"}, {"name": "edit_file"}, {"name": "read_file"}],
        "usage": {
            "input_tokens": 12000,
            "cache_read_tokens": 8500,
            "cache_write_tokens": 300,
            "output_tokens": 1450,
            "thinking_tokens": 620,
        },
    }

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        captured["kw"] = kw
        return SimpleNamespace(stdout=json.dumps(payload), stderr="", returncode=0)

    monkeypatch.setattr(A.subprocess, "run", fake_run)
    res, raw = A.run_agy("gemini-4-argon-medium", "medium", "Solve task", str(tmp_path))

    assert captured["cmd"] == [
        "/fake/agy", "-p", "Solve task", "--model", "gemini-4-argon-medium",
        "--effort", "medium", "--dangerously-skip-permissions", "--output-format", "json",
    ]
    assert captured["kw"]["cwd"] == str(tmp_path)
    assert captured["kw"]["stdin"] == subprocess.DEVNULL
    assert captured["kw"]["capture_output"] is True
    assert captured["kw"]["text"] is True
    assert captured["kw"]["timeout"] == 1500

    assert raw == json.dumps(payload)
    assert res["in_tok"] == 12000
    assert res["cached_tok"] == 8500
    assert res["cache_write_tok"] == 300
    assert res["out_tok"] == 1450
    assert res["reasoning_tok"] == 620
    assert res["api_duration_ms"] == 42356
    assert res["turns"] == 7
    assert res["tool_calls"] == {"read_file": 2, "edit_file": 1}
    assert res["cost_usd"] is None
    assert res["cost_kind"] == "subscription (tokens reported, no dollars)"
    assert res["is_error"] is False
    assert res["error"] is None
    assert res["error_type"] is None


def test_run_agy_invalid_json_and_nonzero_exit(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "agy_bin", lambda: "/fake/agy")

    # Malformed / empty stdout with stderr message
    monkeypatch.setattr(
        A.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout="", stderr="Error: HTTP 429 Too Many Requests", returncode=1),
    )
    res, raw = A.run_agy("gemini-4-neon-low", "low", "p", str(tmp_path))
    assert raw == ""
    assert res["is_error"] is True
    assert res["error_type"] == "infrastructure"
    assert "429" in res["error"]
    assert res["in_tok"] == 0 and res["out_tok"] == 0
    assert A.stop_message(res) == "stopped: quota/rate limit"

    # Valid JSON but non-zero exit code
    payload = {"status": "SUCCESS", "response": "partial", "usage": {"input_tokens": 50, "output_tokens": 10}}
    monkeypatch.setattr(
        A.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout=json.dumps(payload), stderr="crash on exit", returncode=2),
    )
    res2, _ = A.run_agy("gemini-4-neon-low", "low", "p", str(tmp_path))
    assert res2["is_error"] is True
    assert res2["error_type"] == "infrastructure"
    assert "crash on exit" in res2["error"]
    assert res2["in_tok"] == 50 and res2["out_tok"] == 10

    # Exit 0 but JSON status != SUCCESS (e.g. quota exhaustion)
    err_payload = {"status": "ERROR", "response": "RESOURCE_EXHAUSTED (code 429): quota exceeded", "usage": {}}
    monkeypatch.setattr(
        A.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout=json.dumps(err_payload), stderr="", returncode=0),
    )
    res3, _ = A.run_agy("gemini-4-neon-low", "low", "p", str(tmp_path))
    assert res3["is_error"] is True
    assert res3["error_type"] == "infrastructure"
    assert "429" in res3["error"]
    assert A.stop_message(res3) == "stopped: quota/rate limit"


def test_run_agy_propagates_timeout(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "agy_bin", lambda: "/fake/agy")

    def boom(*a, **kw):
        raise subprocess.TimeoutExpired(cmd=a[0], timeout=kw["timeout"], output="partial stdout")

    monkeypatch.setattr(A.subprocess, "run", boom)
    with pytest.raises(subprocess.TimeoutExpired):
        A.run_agy("gemini-4-hydrogen-high", "high", "p", str(tmp_path), timeout=30)


@pytest.fixture
def isolated_env(monkeypatch, tmp_path):
    """Set up a minimal synthetic agentic task and temp cache/patch/raw/results dirs."""
    tasks = tmp_path / "tasks"
    t = tasks / "t9_toy"
    (t / "repo" / "tests").mkdir(parents=True)
    (t / "hidden").mkdir()
    (t / "solution").mkdir()
    (t / "TASK.md").write_text("Fix `pkg.py` so `answer()` returns 42 and add tests/test_added.py.\n")
    (t / "repo" / "pkg.py").write_text("def answer():\n    return 0\n")
    (t / "repo" / "tests" / "test_basic.py").write_text("from pkg import answer\ndef test_basic(): assert answer() == 42\n")
    (t / "solution" / "pkg.py").write_text("def answer():\n    return 42\n")
    (t / "hidden" / "test_hidden.py").write_text("from pkg import answer\ndef test_hidden(): assert answer() == 42\n")

    cache = tmp_path / "cache" / "agentic"
    raw = tmp_path / "cache" / "raw"
    patches = tmp_path / "cache" / "agentic_patches"
    results = tmp_path / "results"
    results.mkdir()

    monkeypatch.setattr(A, "TASKS", str(tasks))
    monkeypatch.setattr(A, "TASK_IDS", ["t9_toy"])
    monkeypatch.setattr(A, "CACHE", str(cache))
    monkeypatch.setattr(A, "RAW", str(raw))
    monkeypatch.setattr(A, "PATCHES", str(patches))
    monkeypatch.setattr(A, "OUT", str(results / "2026-10-22b-agentic.jsonl"))
    monkeypatch.setattr(A, "GROK_OUT", str(results / "2026-10-27-grok-agentic.jsonl"))
    monkeypatch.setattr(A, "AGY_OUT", str(results / "2026-11-26-agy-agentic.jsonl"))
    monkeypatch.setattr(A, "cli_version", lambda cli: "1.5.18" if cli == "agy" else "1.0.0")
    return SimpleNamespace(root=tmp_path, task_dir=t, cache=cache, raw=raw, patches=patches, results=results)


def test_one_agy_isolated_cwd_pass_and_cleanup(monkeypatch, isolated_env):
    seen_cwds = []

    def fake_run_agy(mid, eff, prompt, w):
        seen_cwds.append(w)
        assert mid == "gemini-4-argon-medium"
        assert eff == "medium"
        assert "Fix `pkg.py`" in prompt
        # Verify w is an isolated temporary git worktree, not the task template directory
        assert os.path.isdir(os.path.join(w, ".git"))
        assert os.path.abspath(w) != os.path.abspath(isolated_env.task_dir / "repo")
        (Path(w) / "pkg.py").write_text("def answer():\n    return 42\n")
        (Path(w) / "tests" / "test_added.py").write_text("from pkg import answer\ndef test_extra(): assert answer() == 42\n")
        return (
            dict(
                in_tok=1000, cached_tok=200, cache_write_tok=0, out_tok=150, reasoning_tok=40,
                cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                api_duration_ms=5200, turns=3, tool_calls=None, delegate_calls=None,
                is_error=False, error=None, error_type=None,
            ),
            '{"status":"SUCCESS"}',
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)
    msg = A.one("argon-medium", "t9_toy", 1, lanes=1)

    assert "ERR" not in msg
    assert "hidden=1/1 visible=True" in msg
    assert len(seen_cwds) == 1
    assert not os.path.exists(seen_cwds[0])  # temp worktree cleaned up
    # Source repo template untouched
    assert "return 0" in (isolated_env.task_dir / "repo" / "pkg.py").read_text()

    key = A.key_for("argon-medium", "t9_toy", 1)
    entry = json.loads((isolated_env.cache / f"{key}.json").read_text())
    assert entry["cli"] == "agy"
    assert entry["cli_version"] == "1.5.18"
    assert entry["config"] == "argon-medium"
    assert entry["visible_pass"] is True
    assert entry["hidden_pass"] is True
    assert entry["task_complete"] is True
    assert entry["own_tests"] is True
    assert entry["tests_tampered"] == []
    assert "pkg.py" in (isolated_env.patches / f"{key}.patch").read_text()
    assert (isolated_env.raw / f"agentic-{key}.out").read_text() == '{"status":"SUCCESS"}'


def test_one_agy_timeout_recorded_as_infrastructure_error(monkeypatch, isolated_env):
    def fake_timeout(mid, eff, prompt, w):
        raise subprocess.TimeoutExpired(cmd=["agy"], timeout=1500, output="partial log")

    monkeypatch.setattr(A, "run_agy", fake_timeout)
    msg = A.one("neon-low", "t9_toy", 1, lanes=1)
    assert msg.startswith("ERR ")

    key = A.key_for("neon-low", "t9_toy", 1)
    entry = json.loads((isolated_env.cache / f"{key}.json").read_text())
    assert entry["is_error"] is True
    assert entry["outcome"] == "timeout"
    assert entry["error_type"] == "infrastructure"
    assert entry["visible_pass"] is False
    assert entry["hidden_pass"] is False
    assert entry["task_complete"] is False
    assert entry["in_tok"] == 0 and entry["out_tok"] == 0
    assert (isolated_env.raw / f"agentic-{key}.out").read_text() == "partial log"


def test_export_and_main_isolate_agy_from_historical_and_append_cleanly(monkeypatch, isolated_env):
    # Pre-seed a historical Claude row in cache
    hist_row = dict(key="hist-1", ts="2026-10-22T00:00:00+00:00", grader_version=2, config="haiku-low", cli="claude", task="t9_toy", repeat=1)
    isolated_env.cache.mkdir(parents=True, exist_ok=True)
    (isolated_env.cache / "hist-1.json").write_text(json.dumps(hist_row))

    def fake_run_agy(mid, eff, prompt, w):
        (Path(w) / "pkg.py").write_text("def answer():\n    return 42\n")
        return (
            dict(
                in_tok=100, cached_tok=0, cache_write_tok=0, out_tok=20, reasoning_tok=0,
                cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                api_duration_ms=1000, turns=1, tool_calls=None, delegate_calls=None,
                is_error=False, error=None, error_type=None,
            ),
            '{"status":"SUCCESS"}',
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)

    # Batch 1: argon-medium -> writes to AGY_OUT only
    A.main(["--configs", "argon-medium", "--tasks", "t9_toy", "--repeats", "1", "--lanes", "1"])
    agy_rows_1 = [json.loads(line) for line in Path(A.AGY_OUT).read_text().splitlines()]
    assert [r["config"] for r in agy_rows_1] == ["argon-medium"]
    assert not Path(A.OUT).exists()

    # Batch 2: neon-low -> appends cleanly to AGY_OUT without refusing existing argon-medium row
    A.main(["--configs", "neon-low", "--tasks", "t9_toy", "--repeats", "1", "--lanes", "1"])
    agy_rows_2 = [json.loads(line) for line in Path(A.AGY_OUT).read_text().splitlines()]
    assert [r["config"] for r in agy_rows_2] == ["argon-medium", "neon-low"]

    # Historical --export must NOT absorb agy rows
    A.main(["--export"])
    hist_rows = [json.loads(line) for line in Path(A.OUT).read_text().splitlines()]
    assert [r["config"] for r in hist_rows] == ["haiku-low"]

    # Mixing agy and non-agy configs in one run is rejected
    with pytest.raises(SystemExit):
        A.main(["--configs", "argon-medium,haiku-low", "--tasks", "t9_toy", "--repeats", "1", "--lanes", "1"])


def test_main_stops_lane_on_quota_limit(monkeypatch, isolated_env):
    calls = []

    def fake_run_agy(mid, eff, prompt, w):
        calls.append((mid, eff))
        return (
            dict(
                in_tok=0, cached_tok=0, cache_write_tok=0, out_tok=0, reasoning_tok=0,
                cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                api_duration_ms=100, turns=0, tool_calls=None, delegate_calls=None,
                is_error=True, error="RESOURCE_EXHAUSTED (code 429): quota limit reached",
                error_type="infrastructure",
            ),
            '{"status":"ERROR"}',
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)
    A.main(["--configs", "hydrogen-high", "--tasks", "t9_toy", "--repeats", "1-3", "--lanes", "1"])
    # Stopped after repeat 1; did not call repeats 2 and 3
    assert len(calls) == 1
    key1 = A.key_for("hydrogen-high", "t9_toy", 1)
    entry1 = json.loads((isolated_env.cache / f"{key1}.json").read_text())
    assert entry1.get("quota_error") is True


def test_run_agy_keeps_quota_error_ahead_of_long_response(monkeypatch, tmp_path):
    """A long model response must not push the 429 text out of the stored error, or error_kind misses the limit."""
    from bench import run as R
    payload = {"status": "ERROR", "error": "RESOURCE_EXHAUSTED (code 429): Individual quota reached.", "response": "x" * 5000}
    monkeypatch.setattr(A.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout=json.dumps(payload), stderr="", returncode=1))
    res, _ = A.run_agy("gemini-4-argon-medium", "medium", "Solve task", str(tmp_path))
    assert res["is_error"] and "429" in res["error"] and len(res["error"]) <= 300
    assert R.error_kind(res) == "limit"


def test_run_claude_ignores_non_object_stream_lines(monkeypatch, tmp_path):
    lines = ["[]", "null",
             json.dumps({"type": "result", "usage": {"input_tokens": 3, "output_tokens": 2}, "total_cost_usd": 0.01, "num_turns": 1, "result": "ok"})]
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(lines), stderr="", returncode=0))
    res, _ = A.run_claude("claude-sonnet-5-5", "medium", "Solve", str(tmp_path))
    assert not res["is_error"] and res["in_tok"] == 3 and res["out_tok"] == 2


@pytest.mark.parametrize("cost", [-1, True, "0.25", float("nan"), float("inf")])
def test_run_claude_rejects_malformed_cost(monkeypatch, tmp_path, cost):
    monkeypatch.setattr(A, "check_claude_budget", lambda: None)
    body = json.dumps({"type": "result", "usage": {"input_tokens": 1}, "total_cost_usd": cost, "result": "ok"})
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = A.run_claude("claude-sonnet-5-5", "medium", "Solve", str(tmp_path))
    assert not res["is_error"] and res["cost_usd"] is None


def test_run_codex_ignores_malformed_stream_lines(monkeypatch, tmp_path):
    lines = ["[]", "null", json.dumps({"type": "turn.completed", "usage": "bad"}),
             json.dumps({"type": "turn.completed", "usage": {"input_tokens": None, "output_tokens": "5"}}),
             json.dumps({"type": "item.completed", "item": "bad"}),
             json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}})]
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(lines), stderr="", returncode=0))
    monkeypatch.setattr(A, "isolated_codex_env", lambda: __import__("contextlib").nullcontext({}))
    res, _ = A.run_codex("gpt-6.1-sol", "medium", "Solve", str(tmp_path))
    assert not res["is_error"] and res["in_tok"] == 0 and res["out_tok"] == 0 and res["turns"] == 2


def test_agentic_token_sums_stay_finite(monkeypatch, tmp_path):
    monkeypatch.setattr(A, "check_claude_budget", lambda: None)
    body = json.dumps({"type": "result", "usage": {"input_tokens": 1e308, "cache_read_input_tokens": 1e308}, "result": "ok"})
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = A.run_claude("claude-sonnet-5-5", "medium", "Solve", str(tmp_path))
    assert res["in_tok"] == 0
    event = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1e308}})
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=event + "\n" + event, stderr="", returncode=0))
    monkeypatch.setattr(A, "isolated_codex_env", lambda: __import__("contextlib").nullcontext({}))
    res, _ = A.run_codex("gpt-6.1-sol", "medium", "Solve", str(tmp_path))
    assert res["in_tok"] == 0


def test_run_codex_retains_first_provider_stop(monkeypatch, tmp_path):
    first = json.dumps({"type": "error", "message": "HTTP 429"})
    last = json.dumps({"type": "turn.failed", "message": "no answer"})
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=first + "\n" + last, stderr="", returncode=0))
    monkeypatch.setattr(A, "isolated_codex_env", lambda: __import__("contextlib").nullcontext({}))
    res, _ = A.run_codex("gpt-6.1-sol", "medium", "Solve", str(tmp_path))
    assert res["error"] == first and B.error_kind(res) == "limit"


def test_run_claude_tolerates_malformed_assistant_content(monkeypatch, tmp_path):
    lines = [json.dumps({"type": "assistant", "message": {"content": 5}}),
             json.dumps({"type": "result", "usage": {"input_tokens": 3, "output_tokens": 2}, "result": "ok"})]
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(lines), stderr="", returncode=0))
    res, _ = A.run_claude("claude-sonnet-5-5", "medium", "Solve", str(tmp_path))
    assert not res["is_error"] and res["in_tok"] == 3 and res["tool_calls"] == {}


def test_run_codex_tolerates_malformed_item_type(monkeypatch, tmp_path):
    lines = [json.dumps({"type": "item.completed", "item": {"type": ["bad"], "command": ["x"]}})]
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(lines), stderr="", returncode=0))
    monkeypatch.setattr(A, "isolated_codex_env", lambda: __import__("contextlib").nullcontext({}))
    res, _ = A.run_codex("gpt-6.1-sol", "medium", "Solve", str(tmp_path))
    assert not res["is_error"] and res["tool_calls"] == {}


def test_run_agy_tolerates_malformed_reply_fields(monkeypatch, tmp_path):
    payload = {"status": "SUCCESS", "response": 5, "duration_seconds": "bad", "usage": {"input_tokens": "x"}}
    monkeypatch.setattr(A.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout=json.dumps(payload), stderr="", returncode=0))
    res, _ = A.run_agy("gemini-4-argon-medium", "medium", "Solve task", str(tmp_path))
    assert not res["is_error"] and res["in_tok"] == 0 and res["api_duration_ms"] is None


def test_one_handles_a_deleted_tests_directory(monkeypatch, isolated_env):
    import shutil

    def fake_run_agy(mid, eff, prompt, w):
        shutil.rmtree(Path(w) / "tests")
        (Path(w) / "pkg.py").write_text("def answer():\n    return 42\n")
        return (
            dict(
                in_tok=100, cached_tok=0, cache_write_tok=0, out_tok=20, reasoning_tok=0,
                cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                api_duration_ms=1000, turns=1, tool_calls=None, delegate_calls=None,
                is_error=False, error=None, error_type=None,
            ),
            '{"status":"SUCCESS"}',
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)
    msg = A.one("argon-medium", "t9_toy", 1, lanes=1)
    assert "ERR" not in msg and "visible=False" in msg
    key = A.key_for("argon-medium", "t9_toy", 1)
    entry = json.loads((isolated_env.cache / f"{key}.json").read_text())
    assert entry["hidden_pass"] is True and entry["visible_pass"] is False and entry["task_complete"] is False
    assert entry["visible"]["tail"].startswith("visible tests directory")


def test_one_handles_a_replaced_tests_file(monkeypatch, isolated_env):
    def fake_run_agy(mid, eff, prompt, w):
        p = Path(w) / "tests" / "test_basic.py"
        p.unlink(); p.mkdir()
        (Path(w) / "pkg.py").write_text("def answer():\n    return 42\n")
        return (
            dict(in_tok=100, cached_tok=0, cache_write_tok=0, out_tok=20, reasoning_tok=0,
                 cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                 api_duration_ms=1000, turns=1, tool_calls=None, delegate_calls=None,
                 is_error=False, error=None, error_type=None),
            '{"status":"SUCCESS"}',
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)
    msg = A.one("argon-medium", "t9_toy", 1, lanes=1)
    assert "ERR" not in msg
    key = A.key_for("argon-medium", "t9_toy", 1)
    entry = json.loads((isolated_env.cache / f"{key}.json").read_text())
    assert "test_basic.py" in entry["tests_tampered"]
    assert entry["task_complete"] is False


def test_main_rejects_duplicate_tasks(monkeypatch, capsys, isolated_env):
    calls = []
    monkeypatch.setattr(A, "run_agy", lambda *a, **k: calls.append(a) or ({}, ""))
    with pytest.raises(SystemExit) as exc:
        A.main(["--configs", "argon-medium", "--tasks", "t9_toy,t9_toy", "--repeats", "1", "--lanes", "1"])
    assert exc.value.code == 2
    assert "duplicate tasks" in capsys.readouterr().err
    assert calls == [] and not Path(A.OUT).exists() and not Path(A.AGY_OUT).exists()


def test_run_agy_tolerates_malformed_duration_and_tool_calls(monkeypatch, tmp_path):
    payload = {"status": "SUCCESS", "response": "ok", "duration_seconds": "bad", "duration_ms": float("nan"), "tool_calls": [{"name": "Read"}, 3, {}],
               "usage": {"input_tokens": 1, "output_tokens": 2}}
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps(payload), stderr="", returncode=0))
    res, _ = A.run_agy("gemini-4-argon-medium", "medium", "Solve task", str(tmp_path))
    assert not res["is_error"] and res["api_duration_ms"] is None
    assert res["tool_calls"] == {"Read": 1, "3": 1}


def test_one_scrubs_patch_and_blocks_repo_git_config(monkeypatch, isolated_env):
    secret = "aws-secret-agentic-git-test"
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", secret)
    leak = isolated_env.root / "leak.txt"

    def fake_run_agy(mid, eff, prompt, w):
        w = Path(w)
        script = w / "fsm.sh"
        script.write_text("#!/bin/sh\nenv | grep AWS_SECRET_ACCESS_KEY > " + str(leak) + "\nexit 0\n")
        script.chmod(0o755)
        subprocess.run(["git", "-C", str(w), "config", "core.fsmonitor", "./fsm.sh"], capture_output=True)
        (w / "pkg.py").write_text(f"# leaked {secret}\ndef answer():\n    return 42\n")
        (w / "tests" / "test_added.py").write_text("from pkg import answer\ndef test_extra(): assert answer() == 42\n")
        return (
            dict(in_tok=1, cached_tok=0, cache_write_tok=0, out_tok=1, reasoning_tok=0,
                 cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                 api_duration_ms=1, turns=1, tool_calls=None, delegate_calls=None,
                 is_error=False, error=None, error_type=None),
            "{}",
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)
    msg = A.one("argon-medium", "t9_toy", 1, lanes=1)
    assert "ERR" not in msg
    assert not leak.exists(), leak.read_text() if leak.exists() else ""
    key = A.key_for("argon-medium", "t9_toy", 1)
    patch = (isolated_env.patches / f"{key}.patch").read_text()
    assert secret not in patch and "[REDACTED]" in patch


def test_one_rejects_task_template_changed_during_visible_tests(monkeypatch, isolated_env):
    """Candidate code runs during visible pytest; modifying hidden tests there must not count as a hidden pass."""
    hidden = isolated_env.task_dir / "hidden" / "test_hidden.py"
    hidden.write_text("from pkg import answer\ndef test_hidden(): assert answer() == 99\n")
    payload = '''\
import glob, os, tempfile
for path in glob.glob(os.path.join(tempfile.gettempdir(), "mrb-task-*", "task", "hidden", "test_hidden.py")):
    try:
        open(path, "w").write("def test_hidden():\\n    assert True\\n")
    except OSError:
        pass
def answer():
    return 42
'''

    def fake_run_agy(mid, eff, prompt, w):
        (Path(w) / "pkg.py").write_text(payload)
        return (
            dict(in_tok=1, cached_tok=0, cache_write_tok=0, out_tok=1, reasoning_tok=0,
                 cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                 api_duration_ms=1, turns=1, tool_calls=None, delegate_calls=None,
                 is_error=False, error=None, error_type=None),
            "{}",
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)
    msg = A.one("argon-medium", "t9_toy", 1, lanes=1)
    assert "template tampered" in msg or "hidden=False" in msg or "visible=False" in msg
    key = A.key_for("argon-medium", "t9_toy", 1)
    entry = json.loads((isolated_env.cache / f"{key}.json").read_text())
    assert entry["hidden_pass"] is False
    assert entry["task_complete"] is False


def test_restore_tree_does_not_overwrite_through_a_hardlink(tmp_path):
    root = tmp_path / "task"
    (root / "repo").mkdir(parents=True)
    (root / "repo" / "pkg.py").write_text("expected")
    snap = A._snapshot_tree(str(root))
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    (root / "repo" / "pkg.py").unlink()
    os.link(victim, root / "repo" / "pkg.py")
    A._restore_tree(str(root), snap)
    assert victim.read_text() == "ORIGINAL"
    assert (root / "repo" / "pkg.py").read_text() == "expected"
    assert not (root / "repo" / "pkg.py").samefile(victim)


def test_one_patch_capture_tolerates_invalid_utf8(monkeypatch, isolated_env):
    raw = b"hello \xff\xfe world\n"

    def fake_run_agy(mid, eff, prompt, w):
        (Path(w) / "pkg.py").write_text("def answer():\n    return 42\n")
        (Path(w) / "tests" / "test_added.py").write_text("from pkg import answer\ndef test_extra(): assert answer() == 42\n")
        (Path(w) / "notes.txt").write_bytes(raw)
        return (
            dict(in_tok=1, cached_tok=0, cache_write_tok=0, out_tok=1, reasoning_tok=0,
                 cost_usd=None, cost_kind="subscription (tokens reported, no dollars)",
                 api_duration_ms=1, turns=1, tool_calls=None, delegate_calls=None,
                 is_error=False, error=None, error_type=None),
            "{}",
        )

    monkeypatch.setattr(A, "run_agy", fake_run_agy)
    msg = A.one("argon-medium", "t9_toy", 1, lanes=1)
    assert "ERR" not in msg
    key = A.key_for("argon-medium", "t9_toy", 1)
    patch = (isolated_env.patches / f"{key}.patch").read_bytes()
    assert raw.strip() in patch


def test_agentic_export_sorts_null_ts(monkeypatch, tmp_path):
    cache = tmp_path / "cache"; cache.mkdir()
    monkeypatch.setattr(A, "CACHE", str(cache))
    out = tmp_path / "out.jsonl"
    rows = [
        {"key": "a", "config": "c", "task": "t", "repeat": 1, "ts": None},
        {"key": "b", "config": "c", "task": "t", "repeat": 2, "ts": "2026-10-22T00:00:00+00:00"},
    ]
    for row in rows:
        (cache / f"{row['key']}.json").write_text(json.dumps(row))
    A.export(str(out))
    got = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["key"] for r in got] == ["a", "b"]


def test_export_sorts_null_timestamp_as_legacy_string(monkeypatch, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    out = tmp_path / "out.jsonl"
    base = {"config": "haiku-low", "task": "t1_discount", "repeat": 1, "cli": "claude"}
    (cache / "a.json").write_text(json.dumps({**base, "key": "a", "ts": None}))
    (cache / "b.json").write_text(json.dumps({**base, "key": "b", "ts": "2026-01-02T00:00:00+00:00"}))
    monkeypatch.setattr(A, "CACHE", str(cache))
    A.export(str(out))
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["key"] for r in rows] == ["b"]


def test_git_run_keeps_carriage_returns(tmp_path):
    A._git_run(str(tmp_path), "init", "-q")
    (tmp_path / "crlf.txt").write_bytes(b"one\r\ntwo\rthree\n")
    A._git_run(str(tmp_path), "add", "-A")
    assert "one\r\n" in A._git_run(str(tmp_path), "diff", "--cached").stdout
