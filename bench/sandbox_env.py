"""Environment allowlists for untrusted candidate code and model CLIs (shared by bench/grade.py too)."""
import os
import re

SAFE_ENV_KEYS = {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "SYSTEMROOT", "WINDIR", "PYTHONIOENCODING"}
MODEL_ENV_KEYS = SAFE_ENV_KEYS | {
    "HOME", "USER", "LOGNAME", "SHELL", "TERM", "COLORTERM", "NO_COLOR", "FORCE_COLOR", "CLICOLOR", "CLICOLOR_FORCE",
    "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
    "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "all_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS",
}
MODEL_AUTH_KEYS = {
    "claude": {"CLAUDE_CONFIG_DIR", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN"},
    "agy": {"GEMINI_API_KEY", "GOOGLE_API_KEY"},
    "codex": {"OPENAI_API_KEY", "CODEX_API_KEY"},
    "grok": {"XAI_API_KEY", "GROK_API_KEY"},
    "devin": {"DEVIN_API_KEY"},
}
SECRET_ENV_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASS|CREDENTIAL|AUTH)", re.I)


def sandbox_env(**overrides):
    """No credentials, tokens or host service configuration."""
    env = {k: v for k, v in os.environ.items() if k in SAFE_ENV_KEYS}
    env.update(overrides)
    return env


def model_env(cli=None, **overrides):
    """Environment for a model CLI: its own home, terminal and authentication, no unrelated host secrets."""
    keys = MODEL_ENV_KEYS | (set().union(*MODEL_AUTH_KEYS.values()) if cli is None else MODEL_AUTH_KEYS.get(cli, set()))
    env = {k: v for k, v in os.environ.items() if k in keys}
    env.update(overrides)
    return env


def secret_values(environ=None):
    """Values of secret-looking environment variables, longest first, for redacting CLI echoes."""
    env = os.environ if environ is None else environ
    values = {v for k, v in env.items() if isinstance(v, str) and len(v) >= 6 and SECRET_ENV_NAME.search(k)}
    return sorted(values, key=len, reverse=True)


def scrub_secrets(text, environ=None):
    if not isinstance(text, str): return text
    for value in secret_values(environ):
        text = text.replace(value, "[REDACTED]")
    return text
