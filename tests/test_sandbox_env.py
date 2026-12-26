"""Candidate code and candidate tests never see host credential environment variables."""
from pathlib import Path

from bench import grade
from bench.agentic import run as A


SECRETS = {"AWS_SECRET_ACCESS_KEY": "aws-secret", "DB_PASSWORD": "hunter2", "SUBQ_API_KEY": "sk-test"}


def test_function_sandbox_does_not_inherit_secrets(tmp_path, monkeypatch):
    for key, value in SECRETS.items():
        monkeypatch.setenv(key, value)
    src = tmp_path / "candidate.py"
    src.write_text(
        "import os\n"
        "def leaked():\n"
        "    return sorted(k for k in %r if os.environ.get(k))\n" % sorted(SECRETS)
    )
    res, status = grade.run_sandbox(str(src), "leaked", [[]], 10)
    assert status == "ok" and res[0]["out"] == []


def test_candidate_pytest_does_not_inherit_secrets(tmp_path, monkeypatch):
    for key, value in SECRETS.items():
        monkeypatch.setenv(key, value)
    (tmp_path / "test_env.py").write_text(
        "import os\n"
        "def test_no_secret_env():\n"
        "    assert not any(os.environ.get(k) for k in %r)\n" % sorted(SECRETS)
    )
    result = A.pytest(str(tmp_path), "test_env.py", source=str(tmp_path))
    assert result["ok"] is True
