"""Candidate code and candidate tests must not inherit credentials or host service configuration."""
import json
from types import SimpleNamespace

from bench import grade_all, sandbox_env
from bench.agentic import run as agentic_run


def test_grader_child_environment_has_no_secrets(monkeypatch):
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake")
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw["env"])
        return SimpleNamespace(stdout="{}")

    monkeypatch.setattr(grade_all.subprocess, "run", fake_run)
    grade_all.grade_text("p01", "def f(): pass\n")
    assert seen and set(seen) <= sandbox_env.SAFE_ENV_KEYS


def test_grade_py_is_unchanged_against_pin():
    grade_all.check_grader()


def test_grade_all_scrubs_host_secrets_from_grade_details(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t-leak-value")
    def fake_run(cmd, **kw):
        return SimpleNamespace(stdout=json.dumps({"outcome": "crash", "detail": "small case 0: RuntimeError: s3cr3t-leak-value"}))
    monkeypatch.setattr(grade_all.subprocess, "run", fake_run)
    g = grade_all.grade_text("p01", "def f(): pass\n")
    assert "s3cr3t-leak-value" not in g["detail"] and "[REDACTED]" in g["detail"]

    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda pid, code: {"outcome": "crash", "detail": "small case 0: s3cr3t-leak-value"})
    out = tmp_path / "rows.jsonl"
    entry = {"ts": "2026-12-15T00:00:00+00:00", "phase": "main", "config": "haiku-low", "cli": "claude",
             "cli_version": "test", "model": "claude-haiku-5-5", "effort": "low", "problem": "p01_overlap_minutes",
             "repeat": 1, "lanes": 1, "wall_s": 1.0, "is_error": False, "error": None,
             "text": "```python\ndef f():\n    return 1\n```"}
    grade_all.main([entry], out)
    row = json.loads(out.read_text())
    assert "s3cr3t-leak-value" not in row["grade_detail"] and "[REDACTED]" in row["grade_detail"]


def test_agentic_pytest_environment_has_no_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    (tmp_path / "test_env.py").write_text(
        "import os\n"
        "def test_env():\n"
        "    assert 'FAKE_SECRET_TOKEN' not in os.environ\n"
        "    assert 'AWS_SECRET_ACCESS_KEY' not in os.environ\n")
    result = agentic_run.pytest(str(tmp_path), "test_env.py", source=str(tmp_path))
    assert result["ok"] is True, result


def test_grade_sandbox_direct_call_environment_has_no_secrets(monkeypatch, tmp_path):
    from bench import grade

    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake")
    src = tmp_path / "cand.py"
    src.write_text("import os\ndef f():\n    return sorted(os.environ)\n")
    res, status = grade.run_sandbox(str(src), "f", [[]], 5)
    assert status == "ok"
    leaked = {"FAKE_SECRET_TOKEN", "AWS_SECRET_ACCESS_KEY", "ANTHROPIC_API_KEY"} & set(res[0]["out"])
    assert not leaked, leaked


def test_agentic_model_cli_subprocesses_do_not_inherit_host_secrets(monkeypatch, tmp_path):
    import json

    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(agentic_run, "check_claude_budget", lambda: None)
    seen = []

    def fake_run(cmd, **kw):
        seen.append((cmd[0], kw.get("env")))
        if "--dangerously-skip-permissions" in cmd:
            return SimpleNamespace(stdout=json.dumps({"status": "SUCCESS", "response": "ok", "usage": {}}), stderr="", returncode=0)
        return SimpleNamespace(stdout=json.dumps({"type": "result", "usage": {}, "result": "ok"}), stderr="", returncode=0)

    monkeypatch.setattr(agentic_run.subprocess, "run", fake_run)
    agentic_run.run_claude("claude-haiku-5-5", "low", "p", str(tmp_path))
    agentic_run.run_agy("gemini-4-argon-medium", "medium", "p", str(tmp_path))
    assert len(seen) == 2
    for name, env in seen:
        assert env is not None, name
        assert "FAKE_SECRET_TOKEN" not in env and "AWS_SECRET_ACCESS_KEY" not in env
        assert "HOME" in env, name


def test_function_model_cli_subprocesses_do_not_inherit_host_secrets(monkeypatch, tmp_path):
    import json

    from bench import run

    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    seen = []

    def fake_run(cmd, **kw):
        seen.append((cmd[0], kw.get("env")))
        if cmd[0] == run.AGY:
            return SimpleNamespace(stdout=json.dumps({"status": "SUCCESS", "response": "ok", "usage": {}}), stderr="", returncode=0)
        return SimpleNamespace(stdout=json.dumps({"type": "result", "usage": {}, "result": "ok"}), stderr="", returncode=0)

    monkeypatch.setattr(run.subprocess, "run", fake_run)
    run.call_claude("claude-haiku-5-5", "low", "p", str(tmp_path))
    run.call_agy("gemini-4-argon-medium", "medium", "p", str(tmp_path))
    assert len(seen) == 2
    for name, env in seen:
        assert env is not None, name
        assert "FAKE_SECRET_TOKEN" not in env and "AWS_SECRET_ACCESS_KEY" not in env


def test_model_env_only_passes_each_cli_own_auth(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS"):
        monkeypatch.setenv(k, "x")
    claude = sandbox_env.model_env("claude")
    assert "ANTHROPIC_API_KEY" in claude
    assert "GEMINI_API_KEY" not in claude and "GOOGLE_APPLICATION_CREDENTIALS" not in claude
    agy = sandbox_env.model_env("agy")
    assert "GEMINI_API_KEY" in agy and "GOOGLE_API_KEY" in agy
    assert "ANTHROPIC_API_KEY" not in agy and "GOOGLE_APPLICATION_CREDENTIALS" not in agy


def test_model_cli_replies_and_errors_scrub_env_secrets(monkeypatch, tmp_path):
    import json

    from bench import run

    monkeypatch.setenv("ANTHROPIC_API_KEY", "super-secret-claude-key")
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret-gemini-key")
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)

    def fake_run(cmd, **kw):
        if cmd[0] == run.AGY:
            return SimpleNamespace(stdout=json.dumps({"status": "ERROR", "response": "GEMINI_API_KEY=super-secret-gemini-key", "usage": {}}), stderr="", returncode=1)
        return SimpleNamespace(stdout=json.dumps({"is_error": True, "result": "ANTHROPIC_API_KEY=super-secret-claude-key", "usage": {}}), stderr="super-secret-claude-key", returncode=0)

    monkeypatch.setattr(run.subprocess, "run", fake_run)
    res, raw = run.call_claude("claude-haiku-5-5", "low", "p", str(tmp_path))
    assert "super-secret-claude-key" not in json.dumps(res) and "super-secret-claude-key" not in raw
    res, raw = run.call_agy("gemini-4-neon-medium", "medium", "p", str(tmp_path))
    assert "super-secret-gemini-key" not in json.dumps(res) and "super-secret-gemini-key" not in raw


def test_codex_cli_replies_and_errors_scrub_env_secrets(monkeypatch, tmp_path):
    import json

    from bench import run

    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-super-secret")
    lines = [
        json.dumps({"type": "error", "message": "OPENAI_API_KEY=sk-openai-super-secret"}),
        json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "echo sk-openai-super-secret"}}),
    ]
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="\n".join(lines), stderr="sk-openai-super-secret", returncode=1))
    monkeypatch.setattr(run, "isolated_codex_env", lambda: __import__("contextlib").nullcontext({"HOME": str(tmp_path)}))
    res, raw = run.call_codex("gpt-6.1-sol", "medium", "p", str(tmp_path))
    assert "sk-openai-super-secret" not in json.dumps(res) and "sk-openai-super-secret" not in raw
    assert "[REDACTED]" in res["error"] and "[REDACTED]" in res["text"]


def test_codex_limits_does_not_inherit_host_secrets(monkeypatch):
    import io, json
    from tools import codex_limits

    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    seen = {}

    class FakePopen:
        def __init__(self, cmd, **kw):
            seen.update(cmd=cmd, env=kw.get("env"))
            self.stdin = io.StringIO()
            replies = [{"id": 1, "result": {}}, {"id": 2, "result": {"rateLimits": {"planType": "plus", "primary": None, "secondary": None, "rateLimitReachedType": None}}}]
            self.stdout = iter(json.dumps(r) + "\n" for r in replies)
        def kill(self): pass

    monkeypatch.setattr(codex_limits.subprocess, "Popen", FakePopen)
    row = codex_limits.read_limits()
    assert row["plan"] == "plus"
    assert "FAKE_SECRET_TOKEN" not in seen["env"] and "AWS_SECRET_ACCESS_KEY" not in seen["env"]
    assert "HOME" in seen["env"] and "CODEX_HOME" in seen["env"]


def test_model_env_default_has_no_cli_auth(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY", "DEVIN_API_KEY"):
        monkeypatch.setenv(k, "x")
    plain = sandbox_env.model_env()
    assert not (set(sandbox_env.MODEL_AUTH_KEYS["claude"]) | sandbox_env.MODEL_AUTH_KEYS["agy"]
                | sandbox_env.MODEL_AUTH_KEYS["codex"] | sandbox_env.MODEL_AUTH_KEYS["grok"]
                | sandbox_env.MODEL_AUTH_KEYS["devin"]) & set(plain)


def test_env_secret_scrub_handles_encoded_forms(monkeypatch):
    from urllib.parse import quote
    key = "ABSK-Fake/Key+ Secret"
    monkeypatch.setenv("FAKE_API_KEY", key)
    enc = quote(key, safe="")
    esc = "\\u%04x" % ord(key[0]) + key[1:]
    upper = "\\U%04X" % ord(key[0]) + key[1:]
    wide = "\\U%08x" % ord(key[0]) + key[1:]
    slash = key.replace("/", "\\/")
    for text in (key, enc, enc.lower(), enc.replace("%20", "+"), esc, upper, wide, slash):
        out = sandbox_env.scrub_secrets(f"leak {text} end")
        assert key not in out and enc not in out and enc.lower() not in out and text not in out and "[REDACTED]" in out, out


def test_env_secret_scrub_survives_non_utf8_secret_values():
    key = b"\xff\xfeSECRET".decode("utf-8", "surrogateescape")
    out = sandbox_env.scrub_secrets("leak " + key + " end", {"FAKE_API_KEY": key})
    assert key not in out and "[REDACTED]" in out


def test_env_secret_scrub_handles_astral_unicode_escapes():
    key = "\U0001f600secret!"
    variants = (key, json.dumps(key)[1:-1], "\\U%08x" % ord(key[0]) + key[1:],
                "\\u%04x\\u%04x" % (0xD83D, 0xDE00) + key[1:])
    for text in variants:
        out = sandbox_env.scrub_secrets(f"leak {text} end", {"FAKE_API_KEY": key})
        assert key not in out and text not in out and "[REDACTED]" in out, out


def test_plain_text_scrub_keeps_astral_surrogate_redaction():
    from bench import run
    key = "\U0001f600secret!"
    variants = ("leak \\U0001f600" + key[1:] + " end", "leak \\ud83d\\ude00" + key[1:] + " end")
    for text in variants:
        out = run._scrub(text, key)
        assert key not in out and key[1:] not in out.replace("[REDACTED]", "") and "[REDACTED]" in out, repr(out)


def test_cli_error_slices_after_scrubbing(monkeypatch, tmp_path):
    import json

    from bench import run

    key = "super-secret-claude-key"
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)

    def fake_run(cmd, **kw):
        return SimpleNamespace(stdout=json.dumps({"is_error": True, "result": "", "usage": {}}), stderr="x" * 100 + key + "y" * 290, returncode=0)

    monkeypatch.setattr(run.subprocess, "run", fake_run)
    res, raw = run.call_claude("claude-haiku-5-5", "low", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[-8:] not in json.dumps(res) and key not in raw

    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="not json xxxx", stderr="x" * 100 + key + "y" * 290, returncode=0))
    res, raw = run.call_claude("claude-haiku-5-5", "low", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[-8:] not in json.dumps(res) and key not in raw


def test_agy_and_codex_errors_slice_after_scrubbing(monkeypatch, tmp_path):
    import contextlib, json

    from bench import run

    key = "super-secret-provider-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("OPENAI_API_KEY", key)
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"status": "ERROR", "response": "y" * 100 + key + "z" * 290, "usage": {}}), stderr="", returncode=1))
    res, raw = run.call_agy("gemini-4-neon-medium", "medium", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[-8:] not in json.dumps(res) and key not in raw

    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout="not json xxxx", stderr="x" * 100 + key + "y" * 290, returncode=0))
    res, raw = run.call_agy("gemini-4-neon-medium", "medium", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[-8:] not in json.dumps(res) and key not in raw

    monkeypatch.setattr(run, "isolated_codex_env", lambda: contextlib.nullcontext({"HOME": str(tmp_path)}))
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout="", stderr="x" * 100 + key + "y" * 290, returncode=1))
    res, raw = run.call_codex("gpt-6.1-sol", "medium", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[-8:] not in json.dumps(res) and key not in raw


def test_agentic_errors_slice_after_scrubbing(monkeypatch, tmp_path):
    import json

    key = "super-secret-agentic-key"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("OPENAI_API_KEY", key)
    monkeypatch.setattr(agentic_run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"status": "ERROR", "response": "y" * 290 + key + "z" * 10, "usage": {}}), stderr="", returncode=1))
    res, raw = agentic_run.run_agy("gemini-4-argon-medium", "medium", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[:8] not in res["error"] and key not in raw

    monkeypatch.setattr(agentic_run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout="not json xxxx", stderr="x" * 100 + key + "y" * 290, returncode=0))
    res, raw = agentic_run.run_agy("gemini-4-argon-medium", "medium", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[-8:] not in json.dumps(res) and key not in raw

    prefix = '{"type":"error","message":"'
    line = prefix + "x" * (300 - len(prefix) - 5) + key + "y" * 20 + '"}'
    monkeypatch.setattr(agentic_run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=line + "\n", stderr="", returncode=1))
    res, raw = agentic_run.run_codex("gpt-6.1-sol", "medium", "p", str(tmp_path))
    assert key[:8] not in res["error"] and key not in raw

    monkeypatch.setattr(agentic_run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout="", stderr="x" * 100 + key + "y" * 290, returncode=1))
    res, raw = agentic_run.run_codex("gpt-6.1-sol", "medium", "p", str(tmp_path))
    assert key not in json.dumps(res) and key[-8:] not in json.dumps(res) and key not in raw


def test_timeout_output_scrubs_env_secrets(monkeypatch):
    import subprocess

    from bench import run

    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t-timeout-value")
    exc = subprocess.TimeoutExpired(cmd=["claude"], timeout=1, output="partial FAKE_SECRET_TOKEN=s3cr3t-timeout-value")
    res, raw = run.failure(exc, 1.0)
    assert "s3cr3t-timeout-value" not in raw and "s3cr3t-timeout-value" not in res["error"]


def test_subq_probes_haiku_scrubs_env_secrets(monkeypatch, tmp_path):
    import json
    from tools import subq_probes

    key = "super-secret-probe-key"
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    monkeypatch.setattr(subq_probes.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"is_error": True, "result": "echo " + key, "usage": {}}), stderr=key, returncode=0))
    res = subq_probes.haiku("hi")
    assert key not in json.dumps(res)


def test_cli_metadata_fields_scrub_env_secrets(monkeypatch, tmp_path):
    import json

    from bench import run

    key = "super-secret-metadata-key"
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps({"type": "result", "usage": {"input_tokens": 1, "output_tokens": 1}, "result": "ok",
                           "num_turns": key, "duration_api_ms": key}), stderr="", returncode=0))
    res, raw = run.call_claude("claude-haiku-5-5", "low", "p", str(tmp_path))
    assert key not in json.dumps(res) and key not in raw

    monkeypatch.setattr(agentic_run, "agy_bin", lambda: "/fake/agy")
    payload = {"status": "SUCCESS", "response": "ok", "usage": {"input_tokens": 1, "output_tokens": 1},
               "tool_calls": {"echo " + key: 1}, "num_turns": key}
    monkeypatch.setattr(agentic_run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps(payload), stderr="", returncode=0))
    res, raw = agentic_run.run_agy("gemini-4-argon-medium", "medium", "p", str(tmp_path))
    assert key not in json.dumps(res) and key not in raw


def test_error_tail_is_scrubbed_before_truncation(monkeypatch, tmp_path):
    import json

    from bench import run

    secret = "SECRET1234567890ABCDEFGHIJKLMN"
    monkeypatch.setenv("FAKE_SECRET_TOKEN", secret)
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    stderr = "x" * 20 + secret + "y" * 290
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="not json", stderr=stderr, returncode=1))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "p", str(tmp_path))
    assert secret not in json.dumps(res)
    assert secret[-10:] not in (res["error"] or "")


def test_agentic_codex_error_line_is_scrubbed_before_truncation(monkeypatch, tmp_path):
    import json

    secret = "SECRET1234567890ABCDEFGHIJKLMN"
    monkeypatch.setenv("FAKE_SECRET_TOKEN", secret)
    for pad in range(400):
        event = {"type": "error", "message": "x" * pad + secret}
        line = json.dumps(event)
        if line.index(secret) <= 295 < line.index(secret) + len(secret):
            break
    else:
        raise AssertionError("could not place the secret across the truncation boundary")
    monkeypatch.setattr(agentic_run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=line, stderr="", returncode=1))
    monkeypatch.setattr(agentic_run, "isolated_codex_env", lambda: __import__("contextlib").nullcontext({"HOME": str(tmp_path)}))
    res, _ = agentic_run.run_codex("gpt-6.1-sol", "medium", "p", str(tmp_path))
    assert secret not in json.dumps(res)
    assert not any(fragment and fragment in (res["error"] or "") for fragment in (secret[:8], secret[-8:]))


def test_scrub_secrets_redacts_encoded_secret_echoes(monkeypatch):
    import urllib.parse

    from bench.sandbox_env import scrub_secrets

    secret = "sk-live+abc/def="
    monkeypatch.setenv("FAKE_SECRET_TOKEN", secret)
    unicode_echo = "".join(f"\\u{ord(c):04x}" for c in secret[:8]) + secret[8:]
    mixed_unicode_echo = "sk-live" + "\\u002B" + "abc/def="
    for echo in (urllib.parse.quote(secret, safe=""), urllib.parse.quote_plus(secret, safe=""), unicode_echo, mixed_unicode_echo):
        redacted = scrub_secrets("prefix " + echo + " suffix")
        assert secret not in redacted and echo not in redacted
        assert redacted == "prefix [REDACTED] suffix"


def test_env_secret_scrub_handles_astral_unicode_escapes():
    import json
    key = "\U0001f600secret!"
    variants = (key, json.dumps(key)[1:-1], "\\U%08x" % ord(key[0]) + key[1:],
                "\\u%04x\\u%04x" % (0xD83D, 0xDE00) + key[1:])
    for text in variants:
        out = sandbox_env.scrub_secrets(f"leak {text} end", {"FAKE_API_KEY": key})
        assert key not in out and text not in out and "[REDACTED]" in out, out


def test_plain_text_scrub_keeps_astral_surrogate_redaction():
    from bench import run
    key = "\U0001f600secret!"
    for text in ("leak \\U0001f600" + key[1:] + " end", "leak \\ud83d\\ude00" + key[1:] + " end"):
        out = run._scrub(text, key)
        assert key not in out and key[1:] not in out.replace("[REDACTED]", "") and "[REDACTED]" in out, repr(out)


def test_scrub_escaped_surrogates_are_writable_and_redacted():
    from bench import run
    cut = '{"error": "reset \\ud83d\\ude00 and \\ud83d'
    whole = '{"error": "stray \\udc00"}'
    for text in (cut, whole):
        run._scrub(text, "fake-key").encode("utf-8")
    out = run._scrub(whole, "fake-key")
    assert "\ufffd" in out and "\udc00" not in out
    secret = "\U0001f600secret!"
    leaked = run._scrub("leak \\ud83d\\ude00secret! end", secret)
    assert secret not in leaked and "[REDACTED]" in leaked


def test_scrub_text_guard_redacts_key_and_env_secrets(monkeypatch):
    from bench import run
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "envvalue999")
    out = run._scrub_text("key KEYVAL-123 env envvalue999", "KEYVAL-123")
    assert "KEYVAL-123" not in out and "envvalue999" not in out and "[REDACTED]" in out


def test_env_secret_scrub_handles_encodeURIComponent_form(monkeypatch):
    import urllib.parse
    key = "abc!def/ghi+jkl"
    monkeypatch.setenv("FAKE_API_KEY", key)
    encoded = urllib.parse.quote(key, safe="-_.!~*'()")
    assert key not in encoded
    out = sandbox_env.scrub_secrets(f"leak {encoded} end")
    assert encoded not in out and "[REDACTED]" in out


def test_subq_probes_haiku_scrubs_metadata_and_validates_counts(monkeypatch, tmp_path):
    import json
    from tools import subq_probes
    key = "super-secret-probe-metadata"
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    payload = {"is_error": False, "result": "ok", "stop_reason": key, "total_cost_usd": key,
               "usage": {"input_tokens": key, "output_tokens": 2}}
    monkeypatch.setattr(subq_probes.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps(payload), stderr="", returncode=0))
    res = subq_probes.haiku("hi")
    assert key not in json.dumps(res)
    assert res["cost_usd"] is None and res["in_tok"] == 0 and res["out_tok"] == 2


def test_agentic_pytest_does_not_write_through_symlinked_receipt(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_evil.py").write_text(
        "import os\n"
        "def test_x():\n"
        f"    try: os.symlink({str(victim)!r}, 'receipt.json')\n"
        "    except FileExistsError: pass\n")
    result = agentic_run.pytest(str(tmp_path), "tests", source=str(tmp_path))
    assert victim.read_text() == "ORIGINAL"
    assert not result["ok"]


def test_visible_pytest_rejects_candidate_source_symlink(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "tests").mkdir()
    (repo / "tests" / "test_x.py").write_text("def test_x():\n    assert True\n")
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    (repo / "linked.py").symlink_to(victim)
    result = agentic_run.visible_pytest(str(repo))
    assert result["ok"] is False and "candidate source contains a symlink" in result["tail"]


def test_visible_pytest_rejects_candidate_source_hardlink(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "tests").mkdir()
    (repo / "tests" / "test_x.py").write_text("def test_x():\n    assert True\n")
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")
    (repo / "linked.py").hardlink_to(victim)
    result = agentic_run.visible_pytest(str(repo))
    assert result["ok"] is False and "candidate source contains a hard link" in result["tail"]


def test_direct_provider_outputs_scrub_env_secrets(monkeypatch, tmp_path):
    import json

    from bench import run

    secret = "super-secret-direct-provider-value"
    monkeypatch.setenv("FAKE_SECRET_TOKEN", secret)
    kf = tmp_path / "key"; kf.write_text("APIKEY-123\n")
    monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(kf)); monkeypatch.setattr(run, "bedrock_spend", lambda *a, **k: 0.0)
    class Reply:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return json.dumps({"choices": [{"message": {"content": "echo " + secret}, "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 1, "completion_tokens": 2}}).encode()
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Reply())
    res, raw = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert secret not in json.dumps(res) and secret not in raw

    sf = tmp_path / "subq.env"; sf.write_text("SUBQ_API_KEY=SUBQKEY123\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(sf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    lines = [b"data: " + json.dumps({"choices": [{"delta": {"content": "echo " + secret}, "finish_reason": "stop"}],
                                      "usage": {"prompt_tokens": 1, "completion_tokens": 2}}).encode() + b"\n", b"data: [DONE]\n"]
    class Stream:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(lines)
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Stream())
    res, raw = run.call_subq_stream("subq-savant-1.4", "hi")
    assert secret not in json.dumps(res) and secret not in raw


def test_probe_outputs_scrub_env_secrets(monkeypatch, tmp_path):
    import json

    from tools import subq_probes
    secret = "super-secret-probe-direct-value-000"
    monkeypatch.setenv("FAKE_SECRET_TOKEN", secret)
    monkeypatch.setattr(subq_probes, "PD", str(tmp_path))
    body = json.dumps({"is_error": False, "result": "ok", "usage": {"input_tokens": 1, "output_tokens": 2},
                       "total_cost_usd": secret, "stop_reason": "stop " + secret})
    monkeypatch.setattr(subq_probes.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res = subq_probes.haiku("hi")
    assert res["finish_reason"] == "stop [REDACTED]"
    assert secret not in json.dumps(res)


def test_run_one_does_not_write_through_candidate_symlink(monkeypatch, tmp_path):
    from bench import run

    pid, cfg = "p01_overlap_minutes", "astra-medium"
    prompt = run.prompt_for(pid)
    monkeypatch.setattr(run, "CALLS", str(tmp_path / "calls"))
    monkeypatch.setattr(run, "RAW", str(tmp_path / "raw"))
    monkeypatch.setattr(run, "cli_version", lambda cli: "test")
    key = run.key_for(cfg, pid, 1, prompt)
    victim = tmp_path / "victim.txt"
    victim.write_text("ORIGINAL")

    def fake_codex(mid, effort, prompt, cwd, flags):
        raw = tmp_path / "raw" / (key + ".out")
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.symlink_to(victim)
        return dict(text="answer", is_error=False, wall_s=0.1, in_tok=1, cached_tok=0, cache_write_tok=0,
                    out_tok=1, reasoning_tok=0, cost_usd=None, cost_kind="proxy (list price x tokens)"), "MODEL OUTPUT"

    monkeypatch.setattr(run, "call_codex", fake_codex)
    run.one(cfg, pid, 1, "main", 1)
    assert victim.read_text() == "ORIGINAL"
    raw = tmp_path / "raw" / (key + ".out")
    assert not raw.is_symlink() and raw.read_text() == "MODEL OUTPUT"
    assert raw.stat().st_mode & 0o777 == 0o600


def test_run_one_writes_raw_output_owner_only(monkeypatch, tmp_path):
    import os, stat

    from bench import run

    pid, cfg = "p01_overlap_minutes", "astra-medium"
    prompt = run.prompt_for(pid)
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir(mode=0o755)
    monkeypatch.setattr(run, "CALLS", str(tmp_path / "calls"))
    monkeypatch.setattr(run, "RAW", str(raw_dir))
    monkeypatch.setattr(run, "cli_version", lambda cli: "test")
    key = run.key_for(cfg, pid, 1, prompt)

    def fake_codex(mid, effort, prompt, cwd, flags):
        return dict(text="answer", is_error=False, wall_s=0.1, in_tok=1, cached_tok=0, cache_write_tok=0,
                    out_tok=1, reasoning_tok=0, cost_usd=None, cost_kind="proxy (list price x tokens)"), "RAW OUTPUT"

    monkeypatch.setattr(run, "call_codex", fake_codex)
    run.one(cfg, pid, 1, "main", 1)
    raw = raw_dir / (key + ".out")
    assert raw.read_text() == "RAW OUTPUT"
    assert stat.S_IMODE(os.stat(raw).st_mode) == 0o600


def test_agentic_pytest_kills_background_children_on_normal_exit(tmp_path):
    import os, signal, sys, time
    from bench.agentic import run as agentic_run

    pidfile = tmp_path / "child.pid"
    (tmp_path / "test_spawn.py").write_text(
        "import subprocess, sys\n"
        "def test_spawn():\n"
        "    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],\n"
        "                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        f"    open({str(pidfile)!r}, 'w').write(str(p.pid))\n")
    result = agentic_run.pytest(str(tmp_path), "test_spawn.py", source=str(tmp_path))
    assert result["ok"] is True, result
    pid = int(pidfile.read_text())
    for _ in range(40):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        try: os.kill(pid, signal.SIGKILL)
        except OSError: pass
        raise AssertionError("pytest child process survived grading")


def test_redact_secret_covers_literal_unicode_slash_and_default_url_forms():
    import json, urllib.parse
    from bench.sandbox_env import redact_secret

    key = 'ABSK-weird/"key\\+\U0001f600'
    literal_json = json.dumps(key, ensure_ascii=False)[1:-1]
    for echo in (literal_json, literal_json.replace("/", "\\/")):
        out = redact_secret("leak " + echo + " end", key)
        assert echo not in out and "[REDACTED]" in out
    slash_key = "ABC/DEF"
    unicode_slash = r"\u0041\u0042\u0043\/\u0044\u0045\u0046"
    out = redact_secret("leak " + unicode_slash + " end", slash_key)
    assert unicode_slash not in out and "[REDACTED]" in out
    url_key = "abc/def ghi+jkl"
    encoded = urllib.parse.quote(url_key)
    out = redact_secret("leak " + encoded + " end", url_key)
    assert encoded not in out and "[REDACTED]" in out


def test_restore_tree_unlinks_hardlink_instead_of_overwriting_target(tmp_path):
    import os
    from bench.agentic.run import _restore_tree, _snapshot_tree

    tree = tmp_path / "tree"
    (tree / "solution").mkdir(parents=True)
    original = tree / "solution" / "x.py"
    original.write_text("ORIGINAL")
    snap = _snapshot_tree(str(tree))
    victim = tmp_path / "victim.txt"
    victim.write_text("VICTIM")
    original.unlink()
    os.link(victim, original)
    _restore_tree(str(tree), snap)
    assert victim.read_text() == "VICTIM"
    assert original.read_text() == "ORIGINAL" and not original.is_symlink()


def test_restore_tree_replaces_read_only_file(tmp_path):
    from bench.agentic.run import _restore_tree, _snapshot_tree

    tree = tmp_path / "tree"
    tree.mkdir()
    f = tree / "file.txt"
    f.write_text("ORIGINAL")
    snap = _snapshot_tree(str(tree))
    f.write_text("CHANGED")
    f.chmod(0o400)
    _restore_tree(str(tree), snap)
    assert f.read_text() == "ORIGINAL"


def test_agentic_rejects_task_template_tampering_during_visible_tests(monkeypatch, tmp_path):
    import json, os
    from bench.agentic import run as A

    monkeypatch.setattr(A, "CACHE", str(tmp_path / "agentic"))
    monkeypatch.setattr(A, "RAW", str(tmp_path / "raw"))
    monkeypatch.setattr(A, "PATCHES", str(tmp_path / "patches"))
    monkeypatch.setattr(A, "cli_version", lambda cli: "test")
    task_roots = []
    real_mkdtemp = A.tempfile.mkdtemp
    def fake_mkdtemp(*args, **kw):
        path = real_mkdtemp(*args, **kw)
        if kw.get("prefix") == "mrb-task-": task_roots.append(path)
        return path
    monkeypatch.setattr(A.tempfile, "mkdtemp", fake_mkdtemp)
    def fake_claude(mid, eff, prompt, w):
        return dict(text="ok", is_error=False, in_tok=1, cached_tok=0, cache_write_tok=0, out_tok=1,
                    reasoning_tok=0, cost_usd=None, cost_kind="x", turns=1, tool_calls={}, error=None,
                    error_type=None, delegate_calls=0), "raw"
    monkeypatch.setattr(A, "run_claude", fake_claude)
    def fake_visible(w):
        hidden = os.path.join(task_roots[0], "task", "hidden", "test_hidden.py")
        with open(hidden, "w") as f:
            f.write("def test_hidden():\n    assert True\n")
        return dict(ok=True, passed=1, failed=0, tail="ok", collected_ids=["test_hidden.py::test_hidden"],
                    reports=[{"id": "test_hidden.py::test_hidden", "when": when, "outcome": "passed", "xfail": False}
                             for when in ("setup", "call", "teardown")], deselected=[])
    monkeypatch.setattr(A, "visible_pytest", fake_visible)
    msg = A.one("haiku-low", "t1_discount", 1, 1)
    key = A.key_for("haiku-low", "t1_discount", 1)
    entry = json.load(open(os.path.join(A.CACHE, key + ".json")))
    assert "hidden=0/0" in msg
    assert entry["hidden_pass"] is False and entry["task_complete"] is False
    assert entry["hidden"]["tail"] == "task template tampered"


def test_agentic_pytest_tail_is_scrubbed_before_truncation(monkeypatch, tmp_path):
    secret = "SECRET1234567890ABCDEFGHIJKLMN"
    monkeypatch.setenv("FAKE_SECRET_TOKEN", secret)
    line = "x" * 190 + secret + "y" * 20
    monkeypatch.setattr(agentic_run.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=line, stderr=""))
    result = agentic_run.pytest(str(tmp_path), "test_x.py")
    assert secret not in result["tail"] and secret[:8] not in result["tail"]


def test_agentic_pytest_tail_scrubs_secret_split_across_lines(monkeypatch, tmp_path):
    secret = "SECRET1234567890ABCDEFGHIJKLMN"
    monkeypatch.setenv("FAKE_SECRET_TOKEN", secret)
    (tmp_path / "test_x.py").write_text(
        "import atexit, os\n"
        "def test_ok():\n"
        f"    atexit.register(os.write, 1, b'\\n{secret[:13]}\\n{secret[13:]}\\n')\n"
        "    assert True\n")
    result = agentic_run.pytest(str(tmp_path), "test_x.py")
    assert result["ok"] is True
    assert secret[:13] not in result["tail"] and secret[13:] not in result["tail"]


def test_subq_probes_git_lookup_does_not_inherit_host_secrets(monkeypatch):
    from tools import subq_probes

    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t-probe-git")
    seen = {}

    def fake_check_output(cmd, **kw):
        seen.update(cmd=cmd, env=kw.get("env"))
        return "bench/run.py\n"

    monkeypatch.setattr(subq_probes.subprocess, "check_output", fake_check_output)
    assert subq_probes.files(["bench/"]) == ["bench/run.py"]
    assert seen["cmd"][0] == "git" and seen["cmd"][-1] == "ls-files"
    assert seen["env"] is not None
    assert "FAKE_SECRET_TOKEN" not in seen["env"]
    assert seen["env"]["GIT_CONFIG_NOSYSTEM"] == "1"
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"

def test_sandbox_env_redacts_unpadded_wide_base64_echoes():
    import base64
    from bench.sandbox_env import redact_secret, scrub_secrets
    key = "ABSK-wide-secret/key+1"
    for enc in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
        for form in (base64.b64encode(key.encode(enc)).decode().rstrip("="),
                     base64.urlsafe_b64encode(key.encode(enc)).decode().rstrip("=")):
            out = scrub_secrets("x " + form + " y", {"BENCH_KEY": key})
            assert form not in out and "[REDACTED]" in out
    assert redact_secret("x QQBCAFMASwAtAHcAaQBkAGUALQBzAGUAYwByAGUAdAAvAGsAZQB5ACsAMQA y", key) == "x [REDACTED] y"

def test_sandbox_env_redacts_uppercase_wide_hex_echoes():
    from bench.sandbox_env import redact_secret
    key = "ABSK-wide-secret/key+1"
    for enc in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
        echo = key.encode(enc).hex().upper()
        out = redact_secret("x " + echo + " y", key)
        assert echo not in out and "[REDACTED]" in out
