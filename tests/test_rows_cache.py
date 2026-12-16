"""Results files are history: write_rows appends and refuses to drop or alter a stored row; cache_state decides cached / retry / stop."""
import builtins
import json

from bench import run


def test_write_rows_appends_without_rewriting(tmp_path):
    p = tmp_path / "rows.jsonl"
    run.write_rows(str(p), ["a\n", "b\n"])
    run.write_rows(str(p), ["a\n", "b\n", "c\n"])
    assert p.read_text() == "a\nb\nc\n"


def test_write_rows_refuses_to_drop_an_existing_row(tmp_path):
    p = tmp_path / "rows.jsonl"
    run.write_rows(str(p), ["a\n", "b\n"])
    try:
        run.write_rows(str(p), ["a\n"])
    except SystemExit as e:
        assert "refusing to rewrite" in str(e)
    else:
        raise AssertionError("write_rows rewrote history")
    assert p.read_text() == "a\nb\n"


def test_write_rows_never_truncates_the_history_file(tmp_path, monkeypatch):
    p = tmp_path / "rows.jsonl"
    run.write_rows(str(p), ["a\n"])
    modes = []
    real_open = builtins.open

    def recording_open(file, mode="r", *args, **kwargs):
        if str(file) == str(p):
            modes.append(mode)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", recording_open)
    run.write_rows(str(p), ["a\n", "b\n"])
    assert modes and all(not m.startswith("w") for m in modes)
    assert p.read_text() == "a\nb\n"


def test_cache_state(tmp_path):
    fp = tmp_path / "k.json"
    assert run.cache_state(str(fp)) == (None, None)
    fp.write_text(json.dumps({"is_error": True, "error": "HTTP 429 quota", "retry_count": 0}))
    status, prior = run.cache_state(str(fp))
    assert status == "stopped: quota/rate limit" and prior["is_error"]
    fp.write_text(json.dumps({"is_error": True, "error": "connection reset", "error_type": "infrastructure", "retry_count": 0}))
    status, _ = run.cache_state(str(fp))
    assert status is None  # first infrastructure failure earns one retry
    fp.write_text(json.dumps({"is_error": True, "error": "connection reset", "error_type": "infrastructure", "retry_count": 1}))
    assert run.cache_state(str(fp))[0] == "cached"  # the retry already happened: do not loop forever
    fp.write_text(json.dumps({"is_error": False, "wall_s": 1.0}))
    assert run.cache_state(str(fp))[0] == "cached"
