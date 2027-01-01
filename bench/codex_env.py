"""Per-invocation Codex home: authentication only, no host customizations."""
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile


# Match codex_harness's transport allowlist; never log environment values.
CA_ENV_KEYS = ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
               "NODE_EXTRA_CA_CERTS")
ENV_KEYS = ("PATH", "OPENAI_API_KEY", "CODEX_API_KEY", "HTTPS_PROXY", "HTTP_PROXY",
            "ALL_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "all_proxy", "no_proxy") + CA_ENV_KEYS


@contextmanager
def isolated_codex_env():
    # Resolve the host location before replacing HOME. Do not open/copy auth.
    # Codex itself honours CODEX_HOME, so host auth may live there, not under HOME.
    host_codex_home = os.environ.get("CODEX_HOME")
    auth = (Path(host_codex_home).expanduser() if host_codex_home else Path.home() / ".codex") / "auth.json"
    if not auth.is_absolute():  # a relative symlink target would resolve inside the temp home
        auth = (Path.cwd() / auth).resolve()
    with tempfile.TemporaryDirectory(prefix="mrb-codex-home-") as home:
        codex = Path(home) / ".codex"
        codex.mkdir()
        if auth.is_file():
            (codex / "auth.json").symlink_to(auth)
        env = {k: os.environ[k] for k in ENV_KEYS if k in os.environ}
        for k in CA_ENV_KEYS:
            if env.get(k):  # resolve before HOME moves: ~ and relative paths must keep pointing at the host files
                env[k] = str(Path(env[k]).expanduser().resolve())
        env.update(HOME=home, CODEX_HOME=str(codex), SHELL="/bin/bash", LANG="C.UTF-8", TMPDIR="/tmp")
        yield env
