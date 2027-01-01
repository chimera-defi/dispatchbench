# Security pass: analysis/og.py input validation and permissions

Module: analysis/og.py (share card, results/report/og.png). Callers read: analysis/report.py:219 (`og.takeaway` for og_desc), Makefile:37 (`python3 -m analysis.og`), tests/test_og.py, tests/test_output_symlinks.py:197-226. Chrome subprocess isolation (sandbox_env HOME/XDG/TMPDIR) and the symlink-refusing write (write_file_atomic mode 0o644) were already in history (8c57ce24, d5af457b, both ancestors of HEAD), so permissions needed no change.

## Defect found and fixed (reproduced)

`og.with_key` unpacked `data[8:12]` without a length check. A Chrome screenshot that starts with the 8-byte PNG signature but is shorter than 12 bytes made `build()` die with `struct.error: unpack requires a buffer of 4 bytes` instead of keeping the committed card — breaking the module's own invariant (every Chrome failure keeps the committed PNG). A second, same-root cause: an IHDR length field running past EOF (`ihdr_end > len(data)`) spliced the tEXt chunk past IEND and silently wrote a card whose key `stored_key` can never read back.

Repro before the fix:
`og.with_key(b"\x89PNG\r\n\x1a\n", "k")` -> struct.error (crash), and a 5000-trial byte-mutate fuzz of `png_chunks`/`stored_key`/`with_key` crashed only in `with_key` on short/truncated buffers.

Fix (commit bceb734aad1f1bcc383cb8817576f074d6466eff, branch lane/rv-supply-dispatchbench-analysis-og-py-20270101-swarm, only analysis/og.py):
- `with_key` raises `ValueError("truncated PNG")` when `len(data) < 12` or `ihdr_end > len(data)`.
- `build()` catches that ValueError around `with_key`, prints `og.png: Chrome produced no valid PNG; kept the existing file: ...`, and returns 0 without touching results/report/og.png — same shape as the existing Chrome-failure branches (bcb31ab2, e827b834).

## Verification

Fuzz re-run after the fix: 5000 mutated PNGs through `png_chunks`, `stored_key`, `with_key` (ValueError accepted) -> 0 crashes.
Tests covering analysis/og.py, run locally on this host:
- `python3 -m pytest -q tests/test_og.py tests/test_output_symlinks.py` -> 16 passed. test_og.py covers chunk CRC/truncation/key round-trip and build-keeps-card-on-Chrome-failure (monkeypatched; it does NOT run real Chrome or touch the committed og.png write path beyond the symlink case). test_output_symlinks.py:197-226 covers og.build refusing a symlinked OUT (victim file untouched).
- `python3 -m pytest -q tests/test_data.py` -> 60 passed (its renderer AST check covers analysis/og.py's string literals).
Not run: the full suite (`boxrun . 'uv run --frozen python -m pytest tests -q -n 8 -p no:cacheprovider'`) and `make audit`/`make report` (no Chrome on this host; og.png was not redrawn). No lint binary (ruff) present locally.

## What is left

No other crash surfaced in the fuzz; `png_chunks` bounds, CRC gate and `stored_key` NUL-keyword split held up under mutation. `card_html`'s `svg.replace(">", ">" + charts.token_style(), 1)` inserts repo-owned CSS after the SVG's first `>` unchecked — left alone: the SVG comes from the repo's own charts/page, not user input, and report.py:63 strips the same style when embedding. Chrome's stderr tail is printed (-200 chars) after sandbox_env scrubbing; env carries no host secrets (SAFE_ENV_KEYS only), left as is.
