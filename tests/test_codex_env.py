"""isolated_codex_env: a throwaway Codex home that carries auth and the transport allowlist, nothing else."""
import os
from pathlib import Path
import pytest
from bench import codex_env

def _fake_home(monkeypatch, tmp_path):
    host = tmp_path / "host"
    (host / ".codex").mkdir(parents=True)
    monkeypatch.setattr(codex_env.Path, "home", classmethod(lambda cls: host))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return host

def test_env_is_allowlisted_and_home_points_at_auth(monkeypatch, tmp_path):
    host = _fake_home(monkeypatch, tmp_path)
    (host / ".codex" / "auth.json").write_text("{}")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-fake")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-fake")
    with codex_env.isolated_codex_env() as env:
        home = Path(env["HOME"])
        assert env["CODEX_HOME"] == str(home / ".codex")
        assert env["OPENAI_API_KEY"] == "sk-fake" and env["HTTPS_PROXY"] == "http://proxy.invalid:1"
        assert env["SHELL"] == "/bin/bash" and env["LANG"] == "C.UTF-8" and env["TMPDIR"] == "/tmp"
        assert "ANTHROPIC_API_KEY" not in env and "AWS_SECRET_ACCESS_KEY" not in env
        assert set(env) <= set(codex_env.ENV_KEYS) | {"HOME", "CODEX_HOME", "SHELL", "LANG", "TMPDIR"}
        auth = home / ".codex" / "auth.json"
        assert auth.is_symlink() and os.readlink(auth) == str(host / ".codex" / "auth.json")
        assert sorted(p.name for p in (home / ".codex").iterdir()) == ["auth.json"]  # no host config copied
    assert not home.exists()

def test_auth_comes_from_host_codex_home_not_home(monkeypatch, tmp_path):
    host = _fake_home(monkeypatch, tmp_path)
    (host / ".codex" / "auth.json").write_text("home")
    custom = tmp_path / "custom-codex-home"; custom.mkdir()
    (custom / "auth.json").write_text("custom")
    monkeypatch.setenv("CODEX_HOME", str(custom))
    with codex_env.isolated_codex_env() as env:
        isolated_auth = Path(env["CODEX_HOME"]) / "auth.json"
        assert env["CODEX_HOME"] != str(custom)  # the subprocess still gets the throwaway home
        assert os.readlink(isolated_auth) == str(custom / "auth.json")
        assert isolated_auth.read_text() == "custom"

def test_home_is_removed_when_the_body_raises(monkeypatch, tmp_path):
    _fake_home(monkeypatch, tmp_path)
    seen = {}
    with pytest.raises(RuntimeError, match="codex died"):
        with codex_env.isolated_codex_env() as env:
            seen["home"] = Path(env["HOME"])
            raise RuntimeError("codex died")
    assert not seen["home"].exists()

def test_ca_paths_resolve_before_home_changes(monkeypatch, tmp_path):
    host = _fake_home(monkeypatch, tmp_path)
    (host / "ca.pem").write_text("cert")
    monkeypatch.setenv("HOME", str(host))
    monkeypatch.setenv("SSL_CERT_FILE", "~/ca.pem")
    monkeypatch.setenv("CURL_CA_BUNDLE", "certs/host.pem")
    with codex_env.isolated_codex_env() as env:
        assert env["SSL_CERT_FILE"] == str(host / "ca.pem")
        assert env["CURL_CA_BUNDLE"] == str((Path.cwd() / "certs/host.pem").resolve())

def test_missing_auth_is_not_read(monkeypatch, tmp_path):
    host = _fake_home(monkeypatch, tmp_path)  # no auth.json on the host: nothing is linked, nothing is opened
    with codex_env.isolated_codex_env() as env:
        auth = Path(env["CODEX_HOME"]) / "auth.json"
        assert not auth.exists() and not auth.is_symlink()
        auth.write_text("must stay isolated")
    assert not (host / ".codex" / "auth.json").exists()
