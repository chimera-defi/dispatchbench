import io, json, urllib.error
from urllib.parse import quote

from bench import run


def test_redact_removes_raw_json_and_url_encoded_key():
    key = 'fake"key/secret'
    error = f'raw={key} json={json.dumps(key)[1:-1]} url={quote(key, safe="")}'
    assert run.redact(error, key) == 'raw=[REDACTED] json=[REDACTED] url=[REDACTED]'
    assert run.redact('unchanged', '') == 'unchanged'


def test_stream_http_error_scrubs_escaped_key(tmp_path, monkeypatch):
    key = "ABSK-fake/key+with=chars=="
    kf = tmp_path / "k.env"; kf.write_text(f"SUBQ_API_KEY={key}\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    esc = "\\u%04x" % ord(key[0]) + key[1:]
    body = ('{"error": "echo ' + esc + '"}').encode()
    def boom(req, timeout):
        raise urllib.error.HTTPError(run.SUBQ_URL, 403, "Forbidden", {}, io.BytesIO(body))
    monkeypatch.setattr(run.urllib.request, "urlopen", boom)
    res, _ = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["is_error"] and res["http_status"] == 403
    assert key not in res["error"] and esc not in res["error"] and "[REDACTED]" in res["error"]


def test_stream_plain_text_http_error_scrubs_escaped_key(tmp_path, monkeypatch):
    key = "ABSK-fake/key+with=chars=="
    kf = tmp_path / "k.env"; kf.write_text(f"SUBQ_API_KEY={key}\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    esc = "\\u%04x" % ord(key[0]) + key[1:]
    body = ("Forbidden: echo " + esc).encode()
    def boom(req, timeout):
        raise urllib.error.HTTPError(run.SUBQ_URL, 403, "Forbidden", {}, io.BytesIO(body))
    monkeypatch.setattr(run.urllib.request, "urlopen", boom)
    res, _ = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["is_error"] and res["http_status"] == 403
    assert key not in res["error"] and esc not in res["error"] and "[REDACTED]" in res["error"]


def test_subq_spend_counts_previous_attempts(tmp_path):
    row = {"cli": "subq", "cost_usd": 1.25, "previous_attempt": {
        "cli": "subq", "cost_usd": 0.75, "previous_attempt": {"cli": "subq", "cost_usd": 0.5}}}
    (tmp_path / 'row.json').write_text(json.dumps(row))
    assert run.subq_spend(tmp_path) == 2.5


def test_subq_stream_text_is_not_json_reformatted(tmp_path, monkeypatch):
    content = '{"a":1,"b":[2,3]}'
    kf = tmp_path / "k.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    event = {"choices": [{"delta": {"content": content}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    lines = [b"data: " + json.dumps(event).encode() + b"\n", b"data: [DONE]\n"]
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _stream(lines))
    res, _ = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["text"] == content


def test_stream_text_is_redacted(tmp_path, monkeypatch):
    key = "fake-subq-key"
    kf = tmp_path / "k.env"; kf.write_text(f"SUBQ_API_KEY={key}\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    lines = [b"data: " + json.dumps({"choices": [{"delta": {"content": f"echo {key}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode() + b"\n", b"data: [DONE]\n"]
    class R:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(lines)
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: R())
    res, _ = run.call_subq_stream("subq-savant-1.4", "hi")
    assert key not in res["text"] and "[REDACTED]" in res["text"]


def test_subq_spend_charges_unpriced_calls_at_worst_case(tmp_path):
    worst = run.SUBQ_PRICE["subq-savant-1.4"][1] * 0.2 + 0.01  # 200k output tokens + $0.01
    rows = [{"cli": "subq", "model": "subq-savant-1.4", "cost_usd": None, "http_status": None},
            {"cli": "subq", "model": "subq-savant-1.4", "cost_usd": None, "http_status": 200},
            {"cli": "subq", "model": "subq-savant-1.4", "cost_usd": None, "http_status": 500},
            {"cli": "claude", "model": "claude-haiku-5-5", "cost_usd": None}]
    for i, r in enumerate(rows): (tmp_path / f"{i}.json").write_text(json.dumps(r))
    assert abs(run.subq_spend(tmp_path) - (2 * worst)) < 1e-9


def _stream(lines):
    class R:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self): return iter(lines)
    return R()


def _subq_stream_setup(tmp_path, monkeypatch, usage):
    kf = tmp_path / "k.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    events = [{"choices": [{"delta": {"content": "x"}, "finish_reason": "stop"}]}, {"usage": usage}]
    lines = [b"data: " + json.dumps(e).encode() + b"\n" for e in events] + [b"data: [DONE]\n"]
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _stream(lines))
    return run.call_subq_stream("subq-savant-1.4", "hi")


def test_subq_stream_bills_reasoning_only_when_outside_completion(tmp_path, monkeypatch):
    # Reasoning inside completion_tokens is already billed; outside it bills on top (docs: reasoning bills as output).
    res, _ = _subq_stream_setup(tmp_path, monkeypatch, {"prompt_tokens": 1000, "completion_tokens": 500,
                                                        "completion_tokens_details": {"reasoning_tokens": 200}})
    assert res["out_tok"] == 500 and res["reasoning_tok"] == 200
    assert abs(res["cost_usd"] - (1000 * 0.10 + 500 * 0.50) / 1e6) < 1e-9
    res, _ = _subq_stream_setup(tmp_path, monkeypatch, {"prompt_tokens": 1000, "completion_tokens": 500,
                                                        "completion_tokens_details": {"reasoning_tokens": 800}})
    assert res["out_tok"] == 1300
    assert abs(res["cost_usd"] - (1000 * 0.10 + 1300 * 0.50) / 1e6) < 1e-9


def test_subq_stream_prices_cached_input_at_cached_rate(tmp_path, monkeypatch):
    res, _ = _subq_stream_setup(tmp_path, monkeypatch, {"prompt_tokens": 1000, "completion_tokens": 500,
                                                        "prompt_tokens_details": {"cached_tokens": 800}})
    expected = ((1000 - 800) * 0.10 + 800 * run.SUBQ_CACHED_INPUT_PRICE + 500 * 0.50) / 1e6
    assert res["cached_tok"] == 800 and abs(res["cost_usd"] - expected) < 1e-9


def test_subq_bedrock_path_prices_cached_input_at_cached_rate(tmp_path, monkeypatch):
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    body = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 500,
                      "prompt_tokens_details": {"cached_tokens": 800}}}
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps(body).encode()
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: Response())
    res, _ = run.call_bedrock("subq-savant-1.4", "default", "hi", str(tmp_path), cli="subq")
    expected = ((1000 - 800) * 0.10 + 800 * run.SUBQ_CACHED_INPUT_PRICE + 500 * 0.50) / 1e6
    assert res["cached_tok"] == 800 and abs(res["cost_usd"] - expected) < 1e-9


def test_subq_stream_impossible_usage_stays_unpriced(tmp_path, monkeypatch):
    for usage in ({"prompt_tokens": -1, "completion_tokens": 500},
                  {"prompt_tokens": 1000, "completion_tokens": float("inf")},
                  {"prompt_tokens": 1000, "completion_tokens": 500, "prompt_tokens_details": {"cached_tokens": 1001}}):
        res, _ = _subq_stream_setup(tmp_path, monkeypatch, usage)
        assert res["cost_usd"] is None and res["usage_missing"] and not res["is_error"], usage


def test_subq_stream_missing_usage_stays_unpriced(tmp_path, monkeypatch):
    res, _ = _subq_stream_setup(tmp_path, monkeypatch, None)
    assert res["cost_usd"] is None and res["usage_missing"] and not res["is_error"]


def test_redact_removes_lowercase_percent_encoding():
    key = "fake/key+secret"
    lower = quote(key, safe="").lower()
    assert lower != quote(key, safe="")
    assert run.redact(f"url={lower}", key) == "url=[REDACTED]"


def test_redact_removes_lowercase_and_plus_percent_encodings():
    key = "ABSK-Fake/Key+ Secret"
    upper = quote(key, safe="")
    lower = upper.lower()
    assert lower != upper
    assert run.redact(f"url={lower}", key) == "url=[REDACTED]"
    mixed = upper.replace("%2F", "%2f").replace("%2B", "%2b")
    assert run.redact(f"url={mixed}", key) == "url=[REDACTED]"
    plus = quote(key, safe="").replace("%20", "+")
    assert run.redact(f"form={plus}", key) == "form=[REDACTED]"


def test_plain_text_http_error_scrubs_unicode_escaped_key(tmp_path, monkeypatch):
    key = "ABSK-fake/key+with=chars=="
    kf = tmp_path / "k.env"; kf.write_text(f"SUBQ_API_KEY={key}\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    esc = "\\u%04x" % ord(key[0]) + key[1:]
    body = ("Forbidden: echo " + esc).encode()
    def boom(req, timeout):
        raise urllib.error.HTTPError(run.SUBQ_URL, 403, "Forbidden", {}, io.BytesIO(body))
    monkeypatch.setattr(run.urllib.request, "urlopen", boom)
    res, _ = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["is_error"] and res["http_status"] == 403
    assert key not in res["error"] and esc not in res["error"] and "[REDACTED]" in res["error"]


def test_subq_stream_missing_prompt_tokens_stays_unpriced(tmp_path, monkeypatch):
    res, _ = _subq_stream_setup(tmp_path, monkeypatch, {"completion_tokens": 500})
    assert res["cost_usd"] is None and res["usage_missing"] and res["in_tok"] == 0 and not res["is_error"]


def test_subq_probe_budget_charges_unpriced_rows_at_worst_case(tmp_path, monkeypatch):
    from tools import subq_probes
    out = tmp_path / "probes.jsonl"
    out.write_text("".join(json.dumps(r) + "\n" for r in [
        {"cli": "subq", "model": "subq-savant-1.4", "cost_usd": None, "http_status": None},
        {"cli": "subq", "model": "subq-savant-1.4", "cost_usd": None, "http_status": 429},
        {"cli": "subq", "model": "subq-savant-1.4", "cost_usd": 1.25},
        {"cli": "claude", "cost_usd": 9.0},
    ]))
    monkeypatch.setattr(subq_probes, "OUT", str(out))
    monkeypatch.setattr(subq_probes.run, "subq_spend", lambda *a, **k: 0.5)
    assert abs(subq_probes.spent() - (0.5 + 0.11 + 0 + 1.25)) < 1e-9


def test_subq_stream_finish_reason_and_raw_are_redacted(tmp_path, monkeypatch):
    key = "ABSK-subq-secret/key+"
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=" + key + "\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    event = {"choices": [{"delta": {"content": "ok"}, "finish_reason": key}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    lines = [b"data: " + json.dumps(event).encode() + b"\n", b"data: [DONE]\n"]
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _stream(lines))
    res, raw = run.call_subq_stream("subq-savant-1.4", "hi")
    assert key not in str(res["finish_reason"]) and key not in raw


def test_subq_stream_non_string_finish_reason_cannot_leak_key(tmp_path, monkeypatch):
    key = "ABSK-subq-nonstring-finish-key"
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=" + key + "\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    event = {"choices": [{"delta": {"content": "ok"}, "finish_reason": {"echo": key}}],
             "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    lines = [b"data: " + json.dumps(event).encode() + b"\n", b"data: [DONE]\n"]
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _stream(lines))
    res, raw = run.call_subq_stream("subq-savant-1.4", "hi")
    assert key not in json.dumps(res) and key not in raw
    assert res["finish_reason"] is None


def test_subq_stream_error_event_is_a_scrubbed_failure(tmp_path, monkeypatch):
    key = "ABSK-subq-stream-error-key"
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=" + key + "\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    event = {"error": {"message": "overloaded: echo " + key}}
    lines = [b"data: " + json.dumps(event).encode() + b"\n", b"data: [DONE]\n"]
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _stream(lines))
    res, raw = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["is_error"] and res["error_type"] == "infrastructure" and res["cost_usd"] is None
    assert "overloaded" in res["error"] and "overloaded" in raw
    assert key not in json.dumps(res) and key not in raw


def test_subq_stream_error_event_scrubs_json_escaped_key_with_non_ascii(tmp_path, monkeypatch):
    key = 'ABSK-weird/"key\\+\U0001f600'
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=" + key + "\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf)); monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    event = {"error": {"message": "overloaded: echo " + key}}
    lines = [b"data: " + json.dumps(event).encode() + b"\n", b"data: [DONE]\n"]
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda *a, **k: _stream(lines))
    res, raw = run.call_subq_stream("subq-savant-1.4", "hi")
    assert "[REDACTED]" in res["error"] and "[REDACTED]" in raw
    assert key not in json.loads(res["error"])["message"]
    assert key not in json.loads(raw)["error"]["message"]


def test_scrub_escaped_surrogates_stay_writable_as_utf8():
    # A cut-off error body with an escaped emoji used to decode to lone surrogates, so one() crashed writing the raw file.
    cut = run._scrub('{"error": "reset \\ud83d\\ude00 and \\ud83d', "fake-key")
    whole = run._scrub('{"error": "stray \\udc00"}', "fake-key")
    for text in (cut, whole):
        text.encode("utf-8")


def test_call_agy_keeps_quota_error_ahead_of_long_response(monkeypatch, tmp_path):
    from types import SimpleNamespace
    payload = {"status": "ERROR", "error": "RESOURCE_EXHAUSTED (code 429): Individual quota reached.",
               "response": "x" * 5000, "usage": {}}
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=json.dumps(payload), stderr="", returncode=1))
    res, _ = run.call_agy("gemini-4-argon-medium", "medium", "Solve task", str(tmp_path))
    assert res["is_error"] and "429" in res["error"] and len(res["error"]) <= 300
    assert run.error_kind(res) == "limit"
    assert run.stop_message(res) == "stopped: quota/rate limit"


def test_cli_text_normalizes_lone_surrogates(monkeypatch, tmp_path):
    import json
    from types import SimpleNamespace
    from bench import run
    monkeypatch.setattr(run, "check_claude_budget", lambda: None)
    body = json.dumps({"result": "cut \ud83d and pair \U0001f600", "usage": {}})
    monkeypatch.setattr(run.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=body, stderr="", returncode=0))
    res, _ = run.call_claude("claude-haiku-5-5", "low", "hi", str(tmp_path))
    assert "\ud83d" not in res["text"]
    assert "\U0001f600" in res["text"]
    res["text"].encode("utf-8")


def _encoders():
    import base64, codecs
    return {
        "b64": lambda s: base64.b64encode(s.encode()).decode(),
        "ub64": lambda s: base64.urlsafe_b64encode(s.encode()).decode(),
        "b32": lambda s: base64.b32encode(s.encode()).decode(),
        "b85": lambda s: base64.b85encode(s.encode()).decode(),
        "pct": lambda s: "".join(f"%{b:02x}" for b in s.encode()),
        "ent": lambda s: "".join(f"&#{ord(c)};" for c in s),
        "rot13": lambda s: codecs.encode(s, "rot13"),
    }


def test_scrub_secrets_redacts_single_and_nested_encodings():
    enc = _encoders()
    for key in ("ABSK-test-secret/key+123", "ABSK-secret?key"):
        env = {"SUBQ_API_KEY": key}
        chains = [(a,) for a in enc] + [(a, b) for a in enc for b in enc if (a, b) != ("rot13", "rot13")]
        missed = []
        for chain in chains:
            echo = key
            for name in chain:
                echo = enc[name](echo)
            if echo in run.scrub_secrets(f"x {echo} y", env):
                missed.append(chain)
        assert not missed, (key, missed)


def test_scrub_secrets_redacts_rot13_echo_of_non_ascii_key():
    import codecs
    key = "ABSK-café-key+1"
    echo = codecs.encode(key, "rot13")
    out = run.scrub_secrets(f"x {echo} y", {"SUBQ_API_KEY": key})
    assert echo not in out and "[REDACTED]" in out


def test_scrub_secrets_redacts_space_split_base64_echo_next_to_a_word():
    import base64
    key = "ABSK-test-secret/key+123"
    b64 = base64.b64encode(key.encode()).decode()
    echo = " ".join(b64[i:i + 6] for i in range(0, len(b64), 6))
    out = run.scrub_secrets(f"gateway {echo} end", {"BENCH_KEY": key})
    assert echo not in out and "[REDACTED]" in out and out.endswith("end")


def test_scrub_secrets_keeps_ordinary_text_and_non_strings():
    env = {"SUBQ_API_KEY": "ABSK-test-secret/key+123"}
    enc = _encoders()
    for text in ["def add(a, b):\n    return a + b", "50% off &amp; more"] + [f("an ordinary sentence") for f in enc.values()]:
        assert run.scrub_secrets(text, env) == text
    for value in (None, 7, ["x"], {"a": 1}):
        assert run.scrub_secrets(value, env) is value


def test_scrub_secrets_redacts_partial_html_entity_encoding():
    key = "ABSK-test-secret/key+123"
    env = {"SUBQ_API_KEY": key}
    for echo in ("&#65;" + key[1:], key.replace("+", "&#43;"),
                 "&#065;" + key[1:], key.replace("+", "&#x002b;")):
        out = run.scrub_secrets(f"x {echo} y", env)
        assert echo not in out and "[REDACTED]" in out


def test_scrub_secrets_redacts_reversed_echoes():
    import base64
    key = "ABSK-test-secret/key+123"
    env = {"SUBQ_API_KEY": key}
    enc = {
        "b64": lambda s: base64.b64encode(s.encode()).decode(),
        "ub64": lambda s: base64.urlsafe_b64encode(s.encode()).decode(),
        "b32": lambda s: base64.b32encode(s.encode()).decode(),
        "b85": lambda s: base64.b85encode(s.encode()).decode(),
        "pct": lambda s: "".join(f"%{b:02x}" for b in s.encode()),
        "ent": lambda s: "".join(f"&#{ord(c)};" for c in s),
    }
    for name, f in enc.items():
        echo = f(key)[::-1]
        out = run.scrub_secrets(f"x {echo} y", env)
        assert echo not in out and "[REDACTED]" in out, name


def test_scrub_secrets_redacts_mixed_plus_space_encoding():
    key = "ABSK-Key Secret"
    out = run.scrub_secrets("x A%42SK-Key+Secret y", {"SUBQ_API_KEY": key})
    assert out == "x [REDACTED] y"


def test_scrub_secrets_redacts_encoded_secret_after_equals():
    import base64, urllib.parse
    key = "ABSK-test-secret/key+123"
    echo = base64.b64encode(urllib.parse.quote(key, safe="").encode()).decode()
    out = run.scrub_secrets(f"token={echo}", {"SUBQ_API_KEY": key})
    assert echo not in out and out.endswith("[REDACTED]")


def test_scrub_secrets_redacts_wide_encoded_echoes():
    import base64
    key = "ABSK-wide-secret/key+1"
    enc = {
        "utf16 b64": lambda s: base64.b64encode(s.encode("utf-16-le")).decode(),
        "utf16 hex": lambda s: s.encode("utf-16-le").hex(),
        "utf16be b64": lambda s: base64.b64encode(s.encode("utf-16-be")).decode(),
        "utf32 urlsafe": lambda s: base64.urlsafe_b64encode(s.encode("utf-32-le")).decode(),
        "utf16 b32": lambda s: base64.b32encode(s.encode("utf-16-le")).decode(),
        "utf16 b85": lambda s: base64.b85encode(s.encode("utf-16-le")).decode(),
        "pct utf16hex": lambda s: "".join(f"%{b:02x}" for b in s.encode("utf-16-le").hex().encode()),
    }
    for name, f in enc.items():
        echo = f(key)
        out = run.scrub_secrets(f"x {echo} y", {"SUBQ_API_KEY": key})
        assert echo not in out and "[REDACTED]" in out, name
    from bench.sandbox_env import redact_secret
    assert "[REDACTED]" in redact_secret(f"echo {enc['utf16 b64'](key)} end", key)


def test_scrub_secrets_redacts_line_wrapped_base64_echo():
    import base64, textwrap
    key = "sk-fake-key-1234567890ABCDEFGHIJ"
    b64 = base64.b64encode(key.encode()).decode()
    wrapped = "\n".join(textwrap.wrap(b64, 20))
    out = run.scrub_secrets(f"gateway error: {wrapped}", {"TEST_SECRET_KEY": key})
    assert key not in out
    assert wrapped not in out
    assert "[REDACTED]" in out


def test_scrub_secrets_redacts_key_echo_split_by_separators():
    key = "sk-fake-key-123456"
    for sep in (" ", "\n", "%20", "&#32;", "&#x20;", ":"):
        echo = sep.join(key)
        out = run.scrub_secrets(f"echo {echo} end", {"BENCH_KEY": key})
        assert echo not in out and "[REDACTED]" in out, repr(sep)

def test_scrub_secrets_redacts_key_split_by_separators_with_encoded_chars():
    key = "sk-fake-key-123456"
    from urllib.parse import quote
    for echo in ("%73" + " " + " ".join(key[1:]), quote(key[0]) + " " + " ".join(key[1:])):
        out = run.scrub_secrets(f"echo {echo} end", {"BENCH_KEY": key})
        assert echo not in out and "[REDACTED]" in out


def test_scrub_secrets_redacts_key_chars_escaped_as_x_hex():
    key = "sk-fake-key-123456"
    for echo in ("sk-fake-\\x6bey-123456", "sk-fake-\\x6Bey-123456",
                 "\\x73k-fake-key-123456", "sk-fake-\\x6b ey-123456"):
        out = run.scrub_secrets(f"echo {echo} end", {"BENCH_KEY": key})
        assert echo not in out and "[REDACTED]" in out


def test_scrub_secrets_redacts_key_echo_split_by_escaped_separators():
    key = "sk-fake-key-123456"
    expected = json.dumps({"error": "echo [REDACTED] end"})
    for sep in ("\\n", "\\t", "\\x20", "\\u0020"):
        text = json.dumps({"error": "echo " + sep.join(key) + " end"})
        assert run.scrub_secrets(text, {"BENCH_KEY": key}) == expected, repr(sep)
        assert run._scrub(text, key) == expected, repr(sep)


def test_scrub_secrets_does_not_backtrack_on_separator_split_echoes():
    import signal
    key = "1" * 14
    text = " ".join(f"&#{ord(c)};" for c in "sk-fake-key-123456")
    def timeout(*_):
        raise TimeoutError("scrub_secrets backtracked")
    old = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(2)
    try:
        assert run.scrub_secrets(f"echo {text} end", {"BENCH_KEY": key}) == f"echo {text} end"
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def test_scrub_secrets_wrapped_base85_does_not_over_redact_trailing_text():
    import base64
    key = "sk-fake-key-1234567890ABCDEFGHIJ"
    b85 = base64.b85encode(key.encode()).decode()
    wrapped = f"{b85[:20]}\n{b85[20:37]}\n{b85[37:]}"
    out = run.scrub_secrets(f"gateway {wrapped}\nERROR happened", {"TEST_SECRET_KEY": key})
    assert "[REDACTED]" in out
    assert out.endswith("happened")


def test_scrub_secrets_wrapped_base85_redacts_short_symbol_tail():
    import base64, textwrap
    key = "sk-S6z7Xpd+TReCFk5wJFGZGwUf9v4CSRDYVdMVEJd2"
    wrapped = "\n".join(textwrap.wrap(base64.b85encode(key.encode()).decode(), 16))
    out = run.scrub_secrets(f"gateway {wrapped}\nERROR happened", {"TEST_SECRET_KEY": key})
    assert key not in out and "[REDACTED]" in out
    assert out.endswith("happened")


def test_scrub_secrets_wrapped_base85_redacts_short_lines():
    import base64, textwrap
    key = "sk-S6z7Xpd+TReCFk5wJFGZGwUf9v4CSRDYVdMVEJd2"
    wrapped = "\n".join(textwrap.wrap(base64.b85encode(key.encode()).decode(), 7))
    out = run.scrub_secrets(f"gateway {wrapped}\nERROR happened", {"TEST_SECRET_KEY": key})
    assert "[REDACTED]" in out and out.endswith("happened")
    assert not any(line in out for line in wrapped.splitlines())


def test_scrub_secrets_redacts_line_wrapped_base64_next_to_long_words():
    import base64, textwrap
    key = "sk-fake-key-1234567890ABCDEFGHIJ"
    b64 = base64.b64encode(key.encode()).decode()
    wrapped = "\n".join(textwrap.wrap(b64, 20))
    out = run.scrub_secrets(f"password {wrapped}\nEND", {"TEST_SECRET_KEY": key})
    assert key not in out and b64 not in out.replace("\n", "")
    assert "[REDACTED]" in out and out.endswith("END")


def test_scrub_secrets_redacts_short_line_wrapped_base64_echo():
    import base64
    key = "sk-fake-key-1234567890ABCDEFGHIJ"
    wrapped = "\n".join(base64.b64encode(key.encode()).decode()[i:i+4] for i in range(0, 44, 4))
    out = run.scrub_secrets(f"pre {wrapped} post", {"TEST_SECRET_KEY": key})
    assert key not in out and wrapped not in out
    assert out == "pre [REDACTED] post"


def test_scrub_secrets_handles_5000_words_and_split_secrets_quickly():
    import base64, signal, textwrap
    key = "ABSK-test-secret/key+123"
    b64 = base64.b64encode(key.encode()).decode()
    split = " ".join(b64[i:i + 6] for i in range(0, len(b64), 6))
    key2 = "sk-fake-key-1234567890ABCDEFGHIJ"
    wrapped85 = "\n".join(textwrap.wrap(base64.b85encode(key2.encode()).decode(), 16))
    text = (" ".join(["lorem"] * 5000)
            + f"\ngateway {split} end\nwrapped {wrapped85}\nERROR happened")
    env = {"BENCH_KEY": key, "TEST_SECRET_KEY": key2}
    def timeout(*_):
        raise TimeoutError("scrub_secrets took too long")
    old = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(5)
    try:
        out = run.scrub_secrets(text, env)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    assert key not in out and split not in out and key2 not in out
    assert wrapped85 not in out
    assert "[REDACTED]" in out and out.endswith("happened")
    assert out.count("lorem") == 5000


def test_scrub_secrets_redacts_every_repeated_wrapped_echo():
    import base64
    for key in ("AB", "ABCDE"):
        encoded = " ".join(f"&#{ord(c)};" for c in base64.b64encode(key.encode()).decode())
        for repeats in (2, 3, 4):
            text = " ".join([encoded] * repeats)
            out = run.redact(text, key)
            assert encoded not in out and "[REDACTED]" in out, (key, repeats)


def test_scrub_secrets_handles_undecodable_secret_bytes():
    key = "ABSK-\udcff-secret"
    env = {"BENCH_KEY": key}
    assert run.scrub_secrets("hello world", env) == "hello world"
    out = run.scrub_secrets(f"x {key} y", env)
    assert key not in out and out == "x [REDACTED] y"
