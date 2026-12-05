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
