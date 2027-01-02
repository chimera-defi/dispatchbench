# Security pass: input validation and permissions in docs/page/design-system/components/patterns.css

Module read: `docs/page/design-system/components/patterns.css` (9 rules, pinned SHA 2109b3b…4fb, matching `SOURCE.json`). Callers read: `docs/page/design-system/styles.css` (@import), `docs/page/design-system/scripts/sync.py` (`adapt`/`PATTERN_SELECTORS`, topbar extraction, `write_atomic`), `docs/page/topbar.css`, `docs/page/style.css` (stale FABLE block, page slice, out of scope), `analysis/page.py` (bundles `docs/page/style.css` via `read_regular`), site-guide/SKILL docs. Existing fix checked first: `8d35aa9d` (write-side symlink refusal) is already in history on this branch — not redone.

## Defect found and reproduced

`sync.py` read two local inputs with plain `Path.read_text()`:
- `docs/page/design-system/scripts/sync.py:105` `(DS / 'tokens/dispatchbench.css').read_text()`
- `docs/page/design-system/scripts/sync.py:113` `(PAGE / 'topbar.css').read_text()`

Reproduced (scratch script under /tmp, monkeypatched `DS`/`PAGE`): with `tokens/dispatchbench.css` symlinked to a victim `:root{--x:1}` file, `sync.build` spliced the victim's declarations into the generated `docs/page/tokens.css`; with `page/topbar.css` symlinked to a victim containing `/* Scoped integration: SECRET-TAIL */`, the victim's tail was spliced into the generated `topbar.css`. A FIFO at either path would block the read forever. The write side already refuses symlinks (`8d35aa9d`); the read side followed them — a permissions hole in the patterns.css sync slice, against the repo's own `bench/fsutil.read_regular` convention (refuses symlinks, hard links, non-regular files, never blocks on FIFO).

## Fix

`docs/page/design-system/scripts/sync.py` now imports `bench.fsutil.read_regular` (repo-root sys.path bootstrap, same pattern as `tools/check_contrast.py`) and uses it for both reads. No other behaviour changed; no extra guards added.

Commit: `b7659567` fix(security): refuse symlinked reads when syncing design-system assets
Commit: `754e57e4` test: sync refuses symlinked source reads (one test, new file untouched otherwise)

Branch kept local (`lane/supply-dispatchbench-docs-page-design-system-com-c32723-20270102-swarm`); nothing merged or pushed.

## Proof commands (run locally, narrowest)

- `uv run --frozen python -m pytest tests/test_output_symlinks.py -q -p no:cacheprovider` → **11 passed** (was 10; the new `test_sync_refuses_symlinked_source_reads` fails against pre-fix `sync.py` — checked by `git checkout b0c04509 -- docs/page/design-system/scripts/sync.py`, test FAILED, then restored HEAD — and passes with the fix).
- End-to-end refusal re-run of the repro script after the fix: `sync.build` raises `OSError` before any write and the victim file is byte-identical; nothing was written through the links.
- `uv run --frozen python docs/page/design-system/scripts/sync.py` (no args) still prints argparse usage, so the module imports cleanly under the Makefile invocation.

What the passing test does NOT cover: it proves refusal for the two symlinked reads in `build` only; it does not exercise the `gh api` fetch path, `--source-repo`, FIFO timing, or hard links.

## Not run / left

- Full suite not run on this host (per repo rules: `boxrun . 'uv run --frozen python -m pytest tests -q -n 8 -p no:cacheprovider'`); `make audit` not run.
- Left untouched, same slice, not part of the one reproduced defect: `sync.py:166` `check_output(...).decode()` and `main()`'s fetch crash with a traceback on undecodable upstream bytes; `sync.py:113` `split('/* Scoped integration:', 1)[1]` raises IndexError (traceback) when the local `topbar.css` lacks the marker; `--source-repo` is not validated as a directory (bad path surfaces as a git error traceback). Per the brief (one defect, no unasked checks) these stay as findings, unchanged.
- `docs/page/style.css` FABLE block is stale (pinned c56032f…) versus `components/patterns.css` (2109b3b…); page-slice integration is out of this module's scope and was not touched.
