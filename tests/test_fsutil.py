"""read_regular decodes JSON/text as UTF-8 regardless of the process locale."""
import locale
from bench.fsutil import read_regular


def test_read_regular_text_is_utf8_independent_of_locale(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_bytes('{"v": "caf\u00e9"}\n'.encode("utf-8"))
    old = locale.setlocale(locale.LC_CTYPE)
    try:
        try:
            locale.setlocale(locale.LC_CTYPE, "C")
        except locale.Error:
            pass
        assert read_regular(str(path)) == '{"v": "caf\u00e9"}\n'
    finally:
        locale.setlocale(locale.LC_CTYPE, old)
    assert read_regular(str(path), binary=True) == '{"v": "caf\u00e9"}\n'.encode("utf-8")
