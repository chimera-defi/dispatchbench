"""Share card: results/report/og.png (1200x630), the hero chart beside the title and the takeaway, drawn by headless Chrome.
Skipped with a message, keeping the committed PNG, when Chrome is missing or fails. Run by `make report`."""
import argparse
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zlib
from html import escape
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from analysis import dataset
from bench.fsutil import read_regular
from bench.run import write_file_atomic
from bench.sandbox_env import sandbox_env
OUT = os.path.join(ROOT, "results", "report", "og.png")
KEYWORD = b"og-input-key"
TITLE = "DispatchBench: which model should a coding task go to?"
MAX_BYTES = 300_000


def takeaway(facts):
    """The one-line takeaway: the three Winner picks, as the page words them."""
    return " ".join(facts[k] for k in ("winner_default", "winner_budget", "winner_speed"))


def card_html(facts, ds):
    from analysis import charts, page
    s = dataset.view(ds)
    svg = page.hero_svg(page.main_ladder_rows(s), 760, 520)
    svg = svg.replace(">", ">" + charts.token_style(), 1)
    return f"""<!doctype html><html data-theme="light"><meta charset="utf-8">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&amp;family=JetBrains+Mono:wght@600&amp;display=block"><style>
*{{box-sizing:border-box}}html,body{{margin:0;width:1200px;height:630px;background:var(--bg);color:var(--fg);
font-family:Inter,system-ui,-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;overflow:hidden}}
.card{{display:flex;height:630px;padding:40px 36px 40px 48px;gap:28px;align-items:center}}
.txt{{width:370px;flex:none}}.kick{{font:600 15px/1 'JetBrains Mono',monospace;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 18px}}
h1{{font-size:40px;line-height:1.12;margin:0 0 22px;font-weight:700}}p{{font-size:21px;line-height:1.4;margin:0;color:var(--fg)}}
.chart{{flex:none;width:720px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px}}.chart svg{{width:100%;height:auto;display:block}}
</style><div class="card"><div class="txt"><p class="kick">Chimeric Labs</p><h1>{escape(TITLE)}</h1><p>{escape(takeaway(facts))}</p></div>
<div class="chart">{svg}</div></div>"""


def card_key(facts, ds):
    """Hash of exactly what the card draws: the HTML Chrome renders."""
    import hashlib
    return hashlib.sha256(card_html(facts, ds).encode("utf-8")).hexdigest()


def png_chunks(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return []
    i, out = 8, []
    while i + 12 <= len(data):
        (ln,) = struct.unpack(">I", data[i:i + 4])
        typ = data[i + 4:i + 8]
        if i + 12 + ln > len(data):
            break
        body = data[i + 8:i + 8 + ln]
        (crc,) = struct.unpack(">I", data[i + 8 + ln:i + 12 + ln])
        if crc != (zlib.crc32(typ + body) & 0xFFFFFFFF):
            return []
        out.append((typ, body))
        i += 12 + ln
        if typ == b"IEND":
            break
    return out


def stored_key(data):
    chunks = png_chunks(data)
    types = [typ for typ, _ in chunks]
    if not types or types[0] != b"IHDR" or types[-1] != b"IEND" or b"IDAT" not in types:
        return None
    for typ, body in chunks:
        if typ == b"tEXt":
            keyword, sep, value = body.partition(b"\x00")
            if sep and keyword == KEYWORD:
                return value.decode("utf-8", "replace")
    return None


def with_key(data, key):
    """The PNG plus a tEXt chunk naming the input key it was drawn from."""
    if len(data) < 12:
        raise ValueError("truncated PNG")
    (ihdr_ln,) = struct.unpack(">I", data[8:12])
    ihdr_end = 8 + 12 + ihdr_ln
    if ihdr_end > len(data):
        raise ValueError("truncated PNG")
    if data[12:16] != b"IHDR" or ihdr_ln != 13:
        raise ValueError("malformed IHDR")
    (crc,) = struct.unpack(">I", data[ihdr_end - 4:ihdr_end])
    if crc != (zlib.crc32(data[12:ihdr_end - 4]) & 0xFFFFFFFF):
        raise ValueError("IHDR checksum mismatch")
    types = [typ for typ, _ in png_chunks(data)]
    if not types or types[0] != b"IHDR" or types[-1] != b"IEND" or b"IDAT" not in types:
        raise ValueError("malformed PNG")
    body = KEYWORD + b"\x00" + key.encode()
    chunk = struct.pack(">I", len(body)) + b"tEXt" + body
    chunk += struct.pack(">I", zlib.crc32(b"tEXt" + body) & 0xFFFFFFFF)
    return data[:ihdr_end] + chunk + data[ihdr_end:]


def card_mode(path):
    """Keep an existing card's own rwx when rewriting it; a fresh card gets 0o644."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0o644
    return stat.S_IMODE(st.st_mode) & 0o777 if stat.S_ISREG(st.st_mode) else 0o644


def build():
    ds = dataset.read()
    facts = ds["facts"]
    key = card_key(facts, ds)
    try:
        existing = read_regular(OUT, binary=True)
    except OSError:
        existing = b""
    if existing and stored_key(existing) == key:
        print("og.png: card inputs unchanged; kept the existing file"); return 0
    chrome = next((p for p in (shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser")) if p), None)
    if not chrome:
        print("og.png: Chrome not found; kept the existing file"); return 0
    with tempfile.TemporaryDirectory() as d:
        src, png = os.path.join(d, "card.html"), os.path.join(d, "og.png")
        open(src, "w").write(card_html(facts, ds))
        env = sandbox_env(HOME=d, XDG_CONFIG_HOME=os.path.join(d, "config"), XDG_CACHE_HOME=os.path.join(d, "cache"),
                          XDG_DATA_HOME=os.path.join(d, "data"), XDG_STATE_HOME=os.path.join(d, "state"), TMPDIR=d)
        try:
            r = subprocess.run([chrome, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--window-size=1200,630", "--virtual-time-budget=10000",
                                f"--screenshot={png}", "file://" + src], capture_output=True, text=True, timeout=120, env=env)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print("og.png: Chrome failed; kept the existing file:", str(exc)[-200:]); return 0
        if r.returncode or not os.path.exists(png):
            print("og.png: Chrome failed; kept the existing file:", r.stderr.strip()[-200:]); return 0
        data = open(png, "rb").read()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        print("og.png: Chrome produced no PNG; kept the existing file"); return 0
    try:
        data = with_key(data, key)
    except ValueError as exc:
        print("og.png: Chrome produced no valid PNG; kept the existing file:", str(exc)[-200:]); return 0
    if len(data) > MAX_BYTES:
        print(f"og.png: {len(data):,} bytes is over {MAX_BYTES:,}; kept the existing file"); return 1
    write_file_atomic(OUT, data, mode=card_mode(OUT))
    print(f"og.png: {len(data):,} bytes -> {os.path.relpath(OUT, ROOT)}"); return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args([] if argv is None else argv)
    return build()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
