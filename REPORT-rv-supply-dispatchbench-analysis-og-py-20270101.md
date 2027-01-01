# Review: 0ffb9e3ccc..1a2ce2d5e5e029ccc6bccdb7160d322aa8829d60 (analysis/og.py truncated PNG)

Asked thing: keep the committed card when Chrome returns a truncated PNG. Done in bceb734a (analysis/og.py only): with_key raises ValueError("truncated PNG") on len<12 or ihdr_end>len(data); build() catches it, prints "og.png: Chrome produced no valid PNG; kept the existing file: ...", returns 0 without touching results/report/og.png. 1a2ce2d5 adds only the report file REPORT-supply-dispatchbench-analysis-og-py-20270101.md.

## Bug shown on base (0ffb9e3c, worktree /tmp/opencode/basewt)
- og.with_key(b"\x89PNG\r\n\x1a\n","k") -> struct.error: unpack requires a buffer of 4 bytes; og.build() dies at base analysis/og.py:124 before keeping the card.
- ihdr-past-EOF: with_key(sig+b"\xff\xff\xff\xffIHDR"+8 zeros,"k") returned "ok" on base; simulated Chrome returning it made build() silently overwrite the committed card (50-byte file, card kept False, stored_key None) - data loss of the committed card. Fixed code: ValueError -> build rc 0, card kept True both cases.

## Whole test files run (fixed code, this worktree)
`uv run --frozen python -m pytest -q tests/test_og.py tests/test_output_symlinks.py tests/test_data.py -p no:cacheprovider` -> 76 passed (16 + 60, matching the report's counts). tests/test_og.py + tests/test_output_symlinks.py alone -> 16 passed exactly as the report claims. PASS claims: test_key_round_trips/test_truncated_or_malformed_png_has_no_key cover chunk CRC/truncation/key round-trip only on hand-built PNGs, NOT real Chrome output or the build() ValueError branch; test_build_keeps_the_card_when_chrome_fails_to_run covers subprocess OSError/TimeoutExpired only - it does NOT cover the truncated-PNG path (no suite test does; my simulation does); test_output_symlinks.py:197-226 covers og.build refusing a symlinked OUT (victim untouched) with Chrome not found, not the PNG path. test_data.py's RENDERERS AST check covers og.py string literals only.

## Broken-case simulation (Chrome stubbed to write the broken PNG, OUT pre-filled ORIGINAL-CARD)
Fixed: rc 0, stdout "og.png: Chrome produced no valid PNG; kept the existing file: truncated PNG", card kept True (truncated sig-only and ihdr-past-EOF inputs). Base: struct.error crash (sig-only) / card overwritten (ihdr-past-EOF). Command: uv run --frozen python /tmp/opencode/sim_trunc.py and sim_past.py against both worktrees.

## Old vs new with_key grid (23 cases: valid, truncations at 0/4/8/9/11/12/40/-4 bytes, ihdr fields, 12 seeded mutations)
9 answers changed, all intended: 5 short buffers struct.error->ValueError; sig12, ihdr_len_past, mut1, mut5 old silently spliced/appended the tEXt chunk at/past EOF (corrupt card, stored_key None) -> ValueError. No case where old was correct and new broke; valid PNG and in-bounds IHDR byte-identical (verified first-20-byte hex equal on all unchanged cases).

## Report citations opened
report.py:219 og.takeaway ok; Makefile:37 analysis.og ok; tests/test_output_symlinks.py:197-226 ok; ancestors 8c57ce24, d5af457b, bcb31ab2, e827b834 all ancestors of HEAD ok; sandbox_env SAFE_ENV_KEYS only, no host secrets in env. Defect found: the report cited fix commit 820ab12618bc9c6179c58e0b21d68c0ff8ccbf38 / branch lane/supply-...-swarm - object absent from this repo's odb (bad object), unopenable; actual fix is bceb734a on lane/rv-supply-dispatchbench-analysis-og-py-20270101-swarm with the identical diff. Fixed in commit d7c56c41 (report sha/branch corrected, 1 line).

## Not run
Full suite boxrun, make audit, make report (no Chrome on this host; og.png not redrawn; committed card test test_committed_card_is_current passed in the 76). ruff absent locally (command -v ruff empty), so no lint run; no typecheck config for this change.

Diff adds no address, host, user or key file name to code.
VERDICT: land - the fix keeps the committed card on truncated Chrome PNGs exactly as asked, bug reproduced on base both ways, no regression on the grid, only defect (stale commit sha/branch in the report) fixed here in d7c56c41; commands: uv run --frozen python -m pytest -q tests/test_og.py tests/test_output_symlinks.py tests/test_data.py -p no:cacheprovider (76 passed), uv run --frozen python /tmp/opencode/sim_trunc.py, /tmp/opencode/sim_past.py, /tmp/opencode/grid.py.
