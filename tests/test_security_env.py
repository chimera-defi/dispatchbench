"""Candidate code and candidate tests must not inherit credentials or host service configuration."""
import pytest

from bench import grade
from bench.agentic import run as agentic_run


def test_grade_sandbox_environment_has_no_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake")
    src = tmp_path / "cand.py"
    src.write_text(
        "import os\n"
        "def f():\n"
        "    return sorted(k for k in os.environ if k not in {'PATH','LANG','LC_ALL','LC_CTYPE','TZ','TMPDIR','SYSTEMROOT','WINDIR','PYTHONIOENCODING'})\n")
    res, status = grade.run_sandbox(str(src), "f", [[]], 5)
    assert status == "ok"
    assert res[0]["out"] == []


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
