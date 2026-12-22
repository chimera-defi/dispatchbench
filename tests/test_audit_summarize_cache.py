"""Derived row caches must notice same-size rewrites whose mtime was restored."""
import json
import os


def test_function_rows_cache_invalidates_when_same_size_rewrite_keeps_mtime(tmp_path, monkeypatch):
    from analysis import summarize
    monkeypatch.setattr(summarize, "RES", str(tmp_path))
    monkeypatch.setattr(summarize, "SOURCES", {"main": ["a.jsonl"]})
    monkeypatch.setattr(summarize, "_DERIVED_CACHE", {})
    monkeypatch.setattr(summarize, "_LOAD_CACHE", {})
    path = tmp_path / "a.jsonl"
    path.write_text(json.dumps({"config": "aaaa", "phase": "main"}) + "\n")
    assert summarize.function_rows()[0]["config"] == "aaaa"
    st = path.stat()
    path.write_text(json.dumps({"config": "bbbb", "phase": "main"}) + "\n")
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert summarize.function_rows()[0]["config"] == "bbbb"
