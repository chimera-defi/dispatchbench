# Security pass: analysis/og.py (input validation, permissions)

Branch lane/supply-dispatchbench-analysis-og-py-20270101-r1-swarm, worktree clean except the two fix commits below. Chrome is absent on this host, so both defects were reproduced end to end through `build()` with a fake `google-chrome` on PATH that copies a prepared PNG to `--screenshot=` (driver kept OUT in /tmp, never touching results/report).

## Finding 1 (permissions): rebuild clobbered the existing card's own mode to world-readable 0644
`build()` wrote the card with `write_file_atomic(OUT, data, mode=0o644)` unconditionally. A card deliberately kept at 0600 came back 0644 on the next redraw. Repo convention preserves an existing file's permissions on rewrite (`charts._write_mode`, docs_index keeps 0600).

Reproduced: pre-place OUT as a regular 0600 file with no key, fake Chrome returns a valid PNG -> before the fix `build()` printed success and `stat` showed 0o644; the committed card had been made world-readable.

Fix commit 7ecfdda8 `fix(og): keep the existing card's own permissions when rewriting it`: new `card_mode(OUT)` keeps an existing regular card's rwx (privilege bits dropped, like docs_index's rewrite test), a fresh card still gets 0644, symlink/dir/missing -> 0644 (write replaces the link, per tests/test_output_symlinks.py convention). After the fix the same repro keeps 0o600; 0644 stays 0644; 04755 -> 0755.

## Finding 2 (input validation): a Chrome PNG with a bogus IHDR length was spliced and written as a success
`with_key` only bounds-checked `ihdr_ln`; it never checked that bytes 8..8+12+ihdr_ln are a well-formed IHDR chunk. A PNG padded so a fake IHDR length of 1100 keeps `ihdr_end <= len` passed, the tEXt key chunk was inserted inside the image data, and `build()` printed `og.png: 1,356 bytes -> ...` rc 0 while the written card was corrupt (`png_chunks` invalid, `stored_key` None), so the input-key guard can never match again and every later `make report` redraws a broken card.

Fix commit 015e18a4 `fix(og): refuse a Chrome PNG whose IHDR chunk is not a well-formed IHDR`: `with_key` now requires type `IHDR`, the spec's 13-byte length and a matching chunk checksum, else `ValueError`, which `build()` already converts to `Chrome produced no valid PNG; kept the existing file: malformed IHDR` rc 0. Same repro now keeps the existing card; a valid PNG still round-trips (fake-Chrome happy path writes 156 bytes, mode preserved, rc 0).

## Proof commands (run in this worktree)
- `uv run --frozen python -m pytest -q tests/test_og.py tests/test_output_symlinks.py -p no:cacheprovider` -> 16 passed, before and after both fixes.
  - PASS claims: tests/test_og.py::test_key_round_trips, test_truncated_or_malformed_png_has_no_key, test_bad_chunk_crc_has_no_key cover stored_key/with_key on well-formed and truncated PNGs only - none feeds a bogus IHDR length, and none asserts file mode. tests/test_output_symlinks.py::test_asset_and_manifest_reads_refuse_linked_files covers only the Chrome-missing symlink keep (og.build()==0 with which->None), not the write path or modes. tests/test_og.py::test_committed_card_is_current passed, so results/report/og.png still matches its input key; it does not exercise Chrome or permissions.
- Repro drivers (fake chrome, OUT under /tmp): before 7ecfdda8 mode 0o644 after rebuild of a 0600 card; after 0o600. Before 015e18a4 corrupt-PNG build rc 0 with stored_key None; after rc 0 keep-existing with the malformed-IHDR message.

## What I did not run
Full suite (`boxrun . 'uv run --frozen python -m pytest tests -q -n 8 -p no:cacheprovider'`) - not run on this host per lane rules; only the two files covering analysis/og.py. `make audit` not run (report generation, not this module's tests). No lint/typecheck command exists in pyproject/Makefile. Real Chrome render not exercised (Chrome absent); both fixes verified with the fake-Chrome driver instead.

## Left as is
- `build()` swallows `OSError` from reading OUT (`except OSError: existing = b""`), so a symlinked unchanged card redraws instead of keeping; the write then replaces the link per the repo's own symlink convention (victim untouched, tests pass) - no change made.
- A hardlinked OUT is replaced by a fresh inode on rebuild (the other link keeps the old card); write_file_atomic has no nlink>1 refusal, matching charts/main - not changed, nothing in the brief asks for it.
