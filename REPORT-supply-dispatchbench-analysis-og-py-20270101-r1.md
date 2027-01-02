# Independent review: lane/supply-dispatchbench-analysis-og-py-20270101-r1-swarm @ 2ba65ca5aa7e4e4c285b3ff03ae8fdd2f8f8c0c1 vs main

Reviewer model: not INTELLECT-4. Diff vs main is only `analysis/og.py` (+16/-1: `import stat`, IHDR validation in `with_key`, new `card_mode`, and `write_file_atomic(OUT, data, mode=card_mode(OUT))` replacing the hard-coded `mode=0o644`). The only deleted line is that one replaced call; nothing on main is reverted, and the earlier review-report file is absent from the final tree (`git diff main...HEAD --stat` = analysis/og.py only).

## Reproductions (base = `git show main:analysis/og.py`, branch = worktree HEAD)

Malformed IHDR, `with_key(data, "k")` on crafted PNGs:
- first chunk type != IHDR: base returned 84 bytes (tEXt inserted at a bogus offset -> corrupt card), branch `ValueError(malformed IHDR)`
- ihdr_ln != 13: base returned 92 bytes (corrupt), branch `ValueError(malformed IHDR)`
- IHDR CRC bad: base returned 93 bytes (corrupt), branch `ValueError(IHDR checksum mismatch)`
- truncated IHDR: both `ValueError(truncated PNG)` (pre-existing check kept first)

On base each accepted case would let `build()` write the corrupt PNG over the committed card (data loss); branch keeps the existing file, return 0, message `og.png: Chrome produced no valid PNG: ...`.

Permissions, end-to-end `build()` with mocked Chrome writing a valid PNG to a pre-existing card of mode 0o750:
- base: new_mode 0o644 (card's rwx lost on rewrite)
- branch: new_mode 0o750 (preserved)
`card_mode` unit edges: 0o4750 -> 0o750 (privilege bits dropped, rwx kept), 0o777 -> 0o777, 0o444 -> 0o444, 0o000 -> 0o000 (literal preserve per brief), missing file -> 0o644, symlink at OUT -> 0o644 fallback (write replaces the link, victim untouched).

## PASS claims (test that showed it, and what it does NOT cover)

- `tests/test_og.py::test_key_round_trips`, `test_truncated_or_malformed_png_has_no_key`, `test_bad_chunk_crc_has_no_key`, `test_committed_card_is_current`, `test_build_keeps_the_card_when_chrome_fails_to_run[2 params]` — all pass on the branch. They do NOT cover the IHDR-type/length/CRC refusal itself (no test feeds `with_key` a malformed IHDR), nor the mode-preservation rewrite (no Chrome-success path in the suite).
- `tests/test_output_symlinks.py` (10 tests, incl. `test_asset_and_manifest_reads_refuse_linked_files` og.png symlink case) — pass; covers symlinked-`OUT` refusal-to-write-through only with Chrome missing, not with Chrome succeeding.
- Command: `uv run --frozen python -m pytest tests/test_og.py tests/test_output_symlinks.py -q -p no:cacheprovider` -> 16 passed, clean tree after removing my temporary base-module copy.

## Defects found

None blocking. Notes, not findings: (1) an existing card at mode 0o000/0o444 keeps that mode after rewrite (literal brief compliance; heal-to-644 was the old behavior) — no reader of og.png depends on owner-read in-repo (`audit.py` explicitly does not compare og.png); (2) a symlinked card falls back to 0o644 rather than the target's mode, which is safe (no write-through, link replaced) and matches the symlink tests' intent; (3) IHDR CRC mismatch is refused under the same keep-existing path although the brief words only "malformed IHDR" — stricter, no false refusal for well-formed Chrome output.

No wrong logic, no data loss on the branch, no leak (card_mode reads only path metadata; with_key embeds only the existing key hash).
