"""Candidate code and candidate tests must not inherit credentials or host service configuration."""
import pytest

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
