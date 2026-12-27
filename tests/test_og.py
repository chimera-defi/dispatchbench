"""The share card is redrawn only when its inputs change (analysis/og.py)."""
import struct
import zlib

from analysis import og


def _chunk(typ, body):
    return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body))


PNG = (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
       + _chunk(b"IDAT", zlib.compress(b"\x00\x00")) + _chunk(b"IEND", b""))


def test_key_round_trips():
    assert og.stored_key(og.with_key(PNG, "abc")) == "abc"
    assert og.stored_key(PNG) is None


def test_truncated_or_malformed_png_has_no_key():
    keyed = og.with_key(PNG, "abc")
    assert og.stored_key(keyed[:-12]) is None
    assert og.stored_key(b"not a png") is None
    bare = PNG[:33] + _chunk(b"tEXt", og.KEYWORD) + PNG[33:]
    assert og.stored_key(bare) is None


def test_incomplete_png_is_refused_not_stamped():
    """A truncated or header-only screenshot cannot be stamped, so the good card stays."""
    assert og.with_key(b"", "abc") is None
    assert og.with_key(b"\x89PNG\r\n\x1a\n", "abc") is None
    assert og.with_key(PNG[:-12], "abc") is None
    assert og.with_key(b"not a png", "abc") is None
    assert og.stored_key(og.with_key(PNG, "abc")) == "abc"


def test_committed_card_is_current():
    ds = og.dataset.read()
    with open(og.OUT, "rb") as f:
        assert og.stored_key(f.read()) == og.card_key(ds["facts"], ds)
