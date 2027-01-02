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


def test_committed_card_is_current():
    ds = og.dataset.read()
    with open(og.OUT, "rb") as f:
        assert og.stored_key(f.read()) == og.card_key(ds["facts"], ds)


def test_bad_chunk_crc_has_no_key():
    keyed = bytearray(og.with_key(PNG, "abc"))
    i = 8
    while i < len(keyed):
        ln = struct.unpack(">I", keyed[i:i + 4])[0]
        if keyed[i + 4:i + 8] == b"tEXt":
            keyed[i + 8 + ln] ^= 0xFF
            break
        i += 12 + ln
    assert og.stored_key(bytes(keyed)) is None


import subprocess
import pytest


@pytest.mark.parametrize("exc", [
    subprocess.TimeoutExpired(["chrome"], 120),
    OSError("chrome disappeared"),
])
def test_build_keeps_the_card_when_chrome_fails_to_run(tmp_path, monkeypatch, exc):
    out = tmp_path / "og.png"
    out.write_bytes(b"ORIGINAL")
    monkeypatch.setattr(og, "OUT", str(out))
    monkeypatch.setattr(og.dataset, "read", lambda: {"facts": {}})
    monkeypatch.setattr(og, "card_key", lambda *a: "k")
    monkeypatch.setattr(og, "card_html", lambda *a: "<html>")
    monkeypatch.setattr(og.shutil, "which", lambda name: "/usr/bin/chrome")

    def fail(*a, **k):
        raise exc

    monkeypatch.setattr(og.subprocess, "run", fail)
    assert og.build() == 0
    assert out.read_bytes() == b"ORIGINAL"


def test_build_keeps_card_when_chrome_writes_malformed_png(tmp_path, monkeypatch):
    out = tmp_path / "og.png"
    out.write_bytes(b"ORIGINAL")
    monkeypatch.setattr(og, "OUT", str(out))
    monkeypatch.setattr(og.dataset, "read", lambda: {"facts": {}})
    monkeypatch.setattr(og, "card_key", lambda *a: "k")
    monkeypatch.setattr(og, "card_html", lambda *a: "<html>")
    monkeypatch.setattr(og.shutil, "which", lambda name: "/usr/bin/chrome")
    malformed = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x00NOTIHDR!junk"

    def fake_run(cmd, **kwargs):
        path = next(arg.split("=", 1)[1] for arg in cmd if arg.startswith("--screenshot="))
        with open(path, "wb") as f:
            f.write(malformed)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(og.subprocess, "run", fake_run)
    assert og.build() == 0
    assert out.read_bytes() == b"ORIGINAL"
