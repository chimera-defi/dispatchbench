"""Bedrock caller: the key never reaches a row, usage maps to tokens and $, and the spend ledger charges unbilled-unknown calls at worst case."""
import io, json, urllib.error

from bench import run

FAKE = "ABSK-fake/key+with=chars=="


def _setup(tmp_path, monkeypatch):
    kf = tmp_path / "key"; kf.write_text(FAKE + "\n")
    monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "CALLS", str(tmp_path / "calls"))


def test_http_error_is_scrubbed(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    body = json.dumps({"error": {"message": f"bad token {FAKE}"}}).encode()
    def boom(req, timeout):
        assert req.get_header("Authorization") == "Bearer " + FAKE
        raise urllib.error.HTTPError(run.BEDROCK_URL, 403, "Forbidden", {}, io.BytesIO(body))
    monkeypatch.setattr(run.urllib.request, "urlopen", boom)
    res, raw = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert res["is_error"] and res["http_status"] == 403
    for s in (res["error"], raw, json.dumps(res)):
        assert FAKE not in s and json.dumps(FAKE)[1:-1] not in s


def test_usage_maps_to_cost(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    reply = {"choices": [{"message": {"content": "```python\ndef f(): pass\n```"}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 369, "completion_tokens": 2312, "total_tokens": 2681, "completion_tokens_details": {"reasoning_tokens": 2163}}}
    class R(io.BytesIO):
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
    sent = {}
    def ok(req, timeout):
        sent.update(json.loads(req.data)); return R(json.dumps(reply).encode())
    monkeypatch.setattr(run.urllib.request, "urlopen", ok)
    res, _ = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert not res["is_error"] and res["finish_reason"] == "stop"
    assert (res["in_tok"], res["out_tok"], res["reasoning_tok"]) == (369, 2312, 2163)
    assert abs(res["cost_usd"] - (369 * 1.10 + 2312 * 3.30) / 1e6) < 1e-6  # rounded to 6 places; US cross-Region profile price (deviation 38)
    assert sent["max_tokens"] == res["max_tokens"] == 131072  # the documented maximum output, not the first run's 32000
    assert set(sent) == {"model", "messages", "max_tokens"}  # nothing else is sent: effort and sampling stay the server's defaults


def test_recap_picks_only_rows_cut_by_a_lower_cap():
    base = {"cli": "bedrock", "model": "us.amazon.ergo-1.0"}
    assert run.cut_by_old_cap({**base, "finish_reason": "length", "max_tokens": 32000})
    assert not run.cut_by_old_cap({**base, "finish_reason": "stop", "max_tokens": 32000})  # a wrong answer is not a cap fault
    assert not run.cut_by_old_cap({**base, "finish_reason": "length", "max_tokens": 131072})  # already at the maximum: no second rerun
    assert not run.cut_by_old_cap({"cli": "agy", "model": "x", "finish_reason": "length"}) and not run.cut_by_old_cap(None)
    assert not run.cut_by_old_cap("bedrock")  # truthy non-object cache row
    assert not run.cut_by_old_cap({"cli": "bedrock", "finish_reason": "length", "max_tokens": 32000})  # missing model
    assert not run.cut_by_old_cap({**base, "finish_reason": "length", "max_tokens": "32000"})  # malformed cap
    assert not run.cut_by_old_cap({**base, "finish_reason": "length", "max_tokens": False})  # bool is not a cap


def test_spend_ledger_worst_case(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    (tmp_path / "calls").mkdir()
    rows = [{"cli": "bedrock", "model": "us.amazon.ergo-1.0", "cost_usd": 0.5},
            {"cli": "bedrock", "model": "us.amazon.ergo-1.0", "cost_usd": None, "http_status": 429},
            {"cli": "bedrock", "model": "us.amazon.ergo-1.0", "cost_usd": None, "http_status": None,
             "previous_attempt": {"cli": "bedrock", "model": "us.amazon.ergo-1.0", "cost_usd": 0.25}},
            {"cli": "claude", "cost_usd": 9.0}]
    for i, r in enumerate(rows): (tmp_path / "calls" / f"{i}.json").write_text(json.dumps(r))
    worst = 3.30 * run.BEDROCK_MAX_TOKENS / 1e6 + 0.01  # a row with no max_tokens falls back to the first run's cap
    assert abs(run.bedrock_spend() - (0.5 + 0 + worst + 0.25)) < 1e-9


def _reply(monkeypatch, payload):
    class R(io.BytesIO):
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(run.urllib.request, "urlopen", lambda req, timeout: R(payload.encode()))


def test_escaped_echo_is_scrubbed(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    esc = "\\u%04x" % ord(FAKE[0]) + FAKE[1:]  # JSON escape of the first character
    _reply(monkeypatch, '{"choices": [{"message": {"content": "echo ' + esc + '"}, "finish_reason": "stop"}], '
                        '"usage": {"prompt_tokens": 1, "completion_tokens": 1}}')
    res, raw = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert FAKE not in res["text"] and FAKE not in raw and "[REDACTED]" in res["text"]


def test_missing_usage_stays_unpriced(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _reply(monkeypatch, json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}]}))
    res, _ = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert res["cost_usd"] is None and res["usage_missing"] and not res["is_error"]


def test_null_optional_usage_details_are_treated_as_zero(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    for extra in ({"completion_tokens_details": {"reasoning_tokens": None}},
                  {"prompt_tokens_details": {"cached_tokens": None}}):
        body = json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 100, "completion_tokens": 50, **extra}})
        _reply(monkeypatch, body)
        res, _ = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
        assert not res.get("usage_missing") and (res["in_tok"], res["out_tok"], res["cached_tok"], res["reasoning_tok"]) == (100, 50, 0, 0)
        assert abs(res["cost_usd"] - (100 * 1.10 + 50 * 3.30) / 1e6) < 1e-9


def test_missing_prompt_tokens_stays_unpriced(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    body = json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                       "usage": {"completion_tokens": 10}})
    _reply(monkeypatch, body)
    res, _ = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert res["cost_usd"] is None and res["usage_missing"] and res["in_tok"] == 0 and not res["is_error"]


def test_auth_header_is_not_forwarded_on_redirect(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    seen = {}
    class R(io.BytesIO):
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
    def ok(req, timeout):
        seen["headers"] = req.headers
        seen["unredirected"] = req.unredirected_hdrs
        return R(json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                             "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode())
    monkeypatch.setattr(run.urllib.request, "urlopen", ok)
    run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert seen["unredirected"]["Authorization"] == "Bearer " + FAKE
    assert "Authorization" not in seen["headers"]


def test_impossible_usage_stays_unpriced(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    cases = [
        {"prompt_tokens": -1, "completion_tokens": 10},
        {"prompt_tokens": 1, "completion_tokens": float("nan")},
        {"prompt_tokens": 1.5, "completion_tokens": 10},
        {"prompt_tokens": 1, "completion_tokens": 10.5},
        {"prompt_tokens": 1, "completion_tokens": 10, "completion_tokens_details": {"reasoning_tokens": 0.5}},
        {"prompt_tokens": 1, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 2}},
        {"prompt_tokens": 1, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 0.5}},
        {"prompt_tokens": 1, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": "bad"}},
    ]
    for usage in cases:
        body = json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}], "usage": usage})
        _reply(monkeypatch, body)
        res, _ = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
        assert res["cost_usd"] is None and res["usage_missing"] and not res["is_error"], usage


def test_subq_cached_input_is_priced_at_the_cached_rate(tmp_path, monkeypatch):
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    body = json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 1000, "completion_tokens": 500,
                                 "prompt_tokens_details": {"cached_tokens": 900}}})
    _reply(monkeypatch, body)
    res, _ = run.call_bedrock("subq-savant-1.4", "default", "hi", str(tmp_path), cli="subq")
    want = (100 * 0.10 + 900 * 0.01 + 500 * 0.50) / 1e6
    assert abs(res["cost_usd"] - want) < 1e-9


def test_impossible_cached_usage_stays_unpriced(tmp_path, monkeypatch):
    kf = tmp_path / "subq.env"; kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)
    for cached in (-1, 1001, 0.5, "900"):
        body = json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 1000, "completion_tokens": 500,
                                     "prompt_tokens_details": {"cached_tokens": cached}}})
        _reply(monkeypatch, body)
        res, _ = run.call_bedrock("subq-savant-1.4", "default", "hi", str(tmp_path), cli="subq")
        assert res["cost_usd"] is None and res["usage_missing"] and not res["is_error"], cached


def test_provider_key_files_refuse_links_and_non_regular_files(tmp_path, monkeypatch):
    import os, pytest
    victim = tmp_path / "victim"
    victim.write_text("SUBQ_API_KEY=VICTIM\n")
    link = tmp_path / "key"
    link.symlink_to(victim)
    hard = tmp_path / "hard"
    os.link(victim, hard)
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    for path in (link, hard, fifo):
        monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(path))
        with pytest.raises(SystemExit, match="cannot read Bedrock key file"):
            run.bedrock_key()
        monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(path))
        with pytest.raises(SystemExit, match="cannot read SubQ key file"):
            run.subq_key()
