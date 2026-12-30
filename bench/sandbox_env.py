"""Environment allowlists for untrusted candidate code and model CLIs (shared by bench/grade.py too)."""
import base64, json, os, re, urllib.parse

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
SECRET_ENV_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASS|CREDENTIAL|AUTH|(?<!NO_)PROXY)", re.I)


def sandbox_env(**overrides):
    """No credentials, tokens or host service configuration."""
    env = {k: v for k, v in os.environ.items() if k in SAFE_ENV_KEYS}
    env.update(overrides)
    return env


def model_env(cli=None, **overrides):
    """Environment for a model CLI: its own home, terminal and authentication, no unrelated host secrets."""
    keys = MODEL_ENV_KEYS | MODEL_AUTH_KEYS.get(cli, set())
    env = {k: v for k, v in os.environ.items() if k in keys}
    env.update(overrides)
    return env


def _unicode_echo_pattern(key):
    parts = []
    for ch in key:
        code = ord(ch)
        if code <= 0xFFFF:
            escaped = rf"\\[uU](?:0000)?{code:04x}"
            if ch == "/":
                escaped = rf"(?:{escaped}|\\/)"
        else:
            wide = ch.encode("utf-16-be")
            escaped = "".join(rf"\\[uU]{int.from_bytes(wide[i:i + 2], 'big'):04x}" for i in range(0, len(wide), 2))
            escaped = rf"(?:{escaped}|\\[uU]{code:08x})"
        brace = rf"\\[uU]\{{0*{code:x}\}}"
        parts.append(f"(?:{re.escape(ch)}|{escaped}|{brace})")
    return "".join(parts)


def _encoded_echoes(key):
    try:
        raw = key.encode("utf-8")
    except UnicodeEncodeError:
        return []
    std = base64.b64encode(raw).decode("ascii")
    safe = base64.urlsafe_b64encode(raw).decode("ascii")
    hexes = raw.hex()
    echoes = [std, std.rstrip("="), safe, safe.rstrip("="), hexes, hexes.upper(),
              "".join("\\x%02x" % c for c in raw), "".join("\\x%02X" % c for c in raw),
              "".join("\\%03o" % c for c in raw), "".join("\\%o" % c for c in raw), key[::-1]]
    for enc in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"):
        try:
            wide = key.encode(enc)
        except UnicodeEncodeError:
            continue
        for form in (base64.b64encode(wide).decode("ascii"), base64.urlsafe_b64encode(wide).decode("ascii")):
            echoes += [form, form.rstrip("=")]
        echoes += [wide.hex(), wide.hex().upper()]
    return [e for e in echoes if e]


def redact_secret(text, key):
    """Remove a secret and its common encoded echoes (JSON, URL percent/plus, unicode escapes, base64/hex/byte-escape/reversed)."""
    if not isinstance(text, str) or not key: return text
    escaped_json = json.dumps(key)[1:-1]
    literal_json = json.dumps(key, ensure_ascii=False)[1:-1]
    variants = {key, escaped_json, escaped_json.replace("/", "\\/"), literal_json,
                literal_json.replace("/", "\\/"), key.replace("/", "\\/")}
    for variant in sorted((v for v in variants if v), key=len, reverse=True):
        text = text.replace(variant, "[REDACTED]")
    try:
        key.encode("utf-8")
        quoted = {urllib.parse.quote(key, safe=""), urllib.parse.quote(key), urllib.parse.quote_plus(key, safe=""), urllib.parse.quote(key, safe="-_.!~*'()")}
    except UnicodeEncodeError:  # an env value can carry undecodable bytes (lone surrogates); quote() cannot encode them
        quoted = set()
    for form in quoted:
        if form: text = re.sub(re.escape(form), "[REDACTED]", text, flags=re.IGNORECASE)
    for echo in _encoded_echoes(key):
        text = text.replace(echo, "[REDACTED]")
    if "\\u" in text or "\\U" in text:
        text = re.sub(_unicode_echo_pattern(key), "[REDACTED]", text, flags=re.IGNORECASE)
    return text


def secret_values(environ=None):
    """Values of secret-looking environment variables, longest first, for redacting CLI echoes."""
    env = os.environ if environ is None else environ
    values = {v for k, v in env.items() if isinstance(v, str) and len(v) >= 6 and SECRET_ENV_NAME.search(k)}
    return sorted(values, key=len, reverse=True)


def scrub_secrets(text, environ=None):
    if not isinstance(text, str): return text
    for value in secret_values(environ):
        text = redact_secret(text, value)
    return text
