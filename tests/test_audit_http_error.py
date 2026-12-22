"""Provider HTTP errors with unreadable bodies fail cleanly instead of raising."""
import http.client
import urllib.error

from bench import run


class _BrokenBody:
    def read(self):
        raise http.client.IncompleteRead(b"partial")

    def close(self):
        pass


def test_bedrock_http_error_with_unreadable_body_is_a_clean_failure(monkeypatch, tmp_path):
    kf = tmp_path / "key"
    kf.write_text("fake-key\n")
    monkeypatch.setattr(run, "BEDROCK_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "bedrock_spend", lambda *a, **k: 0.0)

    def boom(req, timeout):
        raise urllib.error.HTTPError(run.BEDROCK_URL, 502, "Bad Gateway", {}, _BrokenBody())

    monkeypatch.setattr(run.urllib.request, "urlopen", boom)
    res, raw = run.call_bedrock("us.amazon.ergo-1.0", "default", "hi", str(tmp_path))
    assert res["is_error"] and res["http_status"] == 502
    assert "IncompleteRead" in res["error"] and raw == ""


def test_subq_stream_http_error_with_unreadable_body_is_a_clean_failure(monkeypatch, tmp_path):
    kf = tmp_path / "subq.env"
    kf.write_text("SUBQ_API_KEY=fake\n")
    monkeypatch.setattr(run, "SUBQ_KEY_FILE", str(kf))
    monkeypatch.setattr(run, "subq_spend", lambda *a, **k: 0.0)

    def boom(req, timeout):
        raise urllib.error.HTTPError(run.SUBQ_URL, 503, "Unavailable", {}, _BrokenBody())

    monkeypatch.setattr(run.urllib.request, "urlopen", boom)
    res, raw = run.call_subq_stream("subq-savant-1.4", "hi")
    assert res["is_error"] and res["http_status"] == 503
    assert "IncompleteRead" in res["error"] and raw == ""
