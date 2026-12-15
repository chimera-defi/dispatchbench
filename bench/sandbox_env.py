"""Environment for untrusted candidate code. Kept out of bench/grade.py, whose source hash pins cache/grades."""
import os

SAFE_ENV_KEYS = {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "SYSTEMROOT", "WINDIR", "PYTHONIOENCODING"}


def sandbox_env(**overrides):
    """No credentials, tokens or host service configuration."""
    env = {k: v for k, v in os.environ.items() if k in SAFE_ENV_KEYS}
    env.update(overrides)
    return env
