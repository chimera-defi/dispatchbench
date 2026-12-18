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


def test_write_rows_does_not_truncate_history_if_the_write_fails(tmp_path, monkeypatch):
    import builtins
    p = tmp_path / "rows.jsonl"
    run.write_rows(str(p), ["a\n"])
    real_open = builtins.open

    class BadFile:
        def __init__(self, *a, **k): self.f = real_open(*a, **k)
        def __enter__(self): return self
        def __exit__(self, *a): self.f.close()
        def __getattr__(self, name): return getattr(self.f, name)
        def writelines(self, lines): raise RuntimeError("disk full")

    def fake_open(file, mode="r", *a, **k):
        if str(file) == str(p) and "a+" in mode: return BadFile(file, mode, *a, **k)
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr("builtins.open", fake_open)
    try:
        run.write_rows(str(p), ["a\n", "b\n"])
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected the simulated write to fail")
    monkeypatch.undo()
    assert p.read_text() == "a\n"


def test_write_rows_separates_new_row_when_history_lacks_trailing_newline(tmp_path):
    p = tmp_path / "rows.jsonl"
    p.write_text('{"a": 1}')
    run.write_rows(str(p), ['{"a": 1}\n', '{"b": 2}\n'])
    assert p.read_text() == '{"a": 1}\n{"b": 2}\n'
