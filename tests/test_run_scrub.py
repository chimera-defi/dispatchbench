import json
from urllib.parse import quote

from bench import run


def test_redact_removes_raw_json_and_url_encoded_key():
    key = 'fake"key/secret'
    error = f'raw={key} json={json.dumps(key)[1:-1]} url={quote(key, safe="")}'
    assert run.redact(error, key) == 'raw=[REDACTED] json=[REDACTED] url=[REDACTED]'
    assert run.redact('unchanged', '') == 'unchanged'


def test_subq_spend_counts_previous_attempts(tmp_path):
    row = {"cli": "subq", "cost_usd": 1.25, "previous_attempt": {
        "cli": "subq", "cost_usd": 0.75, "previous_attempt": {"cli": "subq", "cost_usd": 0.5}}}
    (tmp_path / 'row.json').write_text(json.dumps(row))
    assert run.subq_spend(tmp_path) == 2.5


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
