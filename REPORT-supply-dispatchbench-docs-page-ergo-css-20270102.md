# Security pass: input validation and permissions in docs/page/ergo.css

Module read: `docs/page/ergo.css` (9 rules, plain repo CSS, mode 100644, no symlink in the worktree). Callers read: `analysis/report.py:241` (the only production reader — inlines it into `<style>` inside `<main>` of the Ergo page), `tools/check_colours.py` (default scan `docs/page`, `check_file` refuses symlinked paths before its own hardened `read_regular`), generated `results/report/ergo.html` (consumed by `tests/test_page.py` ergo tests, `tools/check_colours.py`, `analysis/landcheck.py`). Existing fixes checked first: branch is exactly `main` (`b0c04509`), `git log --all -- docs/page/ergo.css` shows only page-shaping commits, no security fix to redo; the sibling lane's `b7659567`/`754e57e4` (symlinked reads in `docs/page/design-system/scripts/sync.py:105,113`) is a different module and its branch is not merged here — reported, not redone.

## Defect found and reproduced (input validation)

`analysis/report.py:241` inlined the CSS asset verbatim into `<style>…</style>` with no validation. Reproduced in a scratch copy (`git archive HEAD` to `/tmp/opencode/ergocopy`, not this worktree): with `docs/page/ergo.css` ending in `</style><script>window.PWNED=1</script><style>`, `report.render_ergo()` returned HTML containing the payload verbatim — `PWNED in html → True`, `</style><script> in html → True`. The breakout closes the style element and the script executes in the deployed Ergo page; nothing in the build (check_colours scans colour literals only) catches it.

## Fix

`analysis/report.py` `render_ergo` now reads the asset first and refuses it with a clean `SystemExit("ergo.css closes the style element; refusing to inline it")` when it contains `</style` (case-insensitive) before any inlining; fail closed, no other behaviour changed, no guards added anywhere else.

Commit: `e1061ab9dc903c32f42da9013164a3506f88584f` fix(security): refuse a style-element breakout in ergo.css before inlining (fix + the one test below, same commit).

Branch kept local (`lane/supply-dispatchbench-docs-page-ergo-css-20270102-swarm`); nothing merged or pushed.

## Proof commands (run locally, narrowest)

- `uv run --frozen python -m pytest tests/test_page.py tests/test_colours.py -q -p no:cacheprovider` → **65 passed**. These are the tests that cover `docs/page/ergo.css`: `test_page.py` ergo tests run `report.render_ergo()`, which reads and inlines the asset; `test_colours.py` scans `docs/page` including it. What they do NOT cover: they assert the rendered page equals `render_ergo()` and scan colour literals only; none injects markup into the asset except the new test.
- New `tests/test_page.py::test_ergo_css_breakout_is_refused_before_inlining` monkeypatches `report.read_regular` to return `</style><script>window.pwned=1</script>` for `ergo.css` and expects the refusal. Verified red: checked out pre-fix `analysis/report.py` (`git show HEAD:analysis/report.py > analysis/report.py`), the test **FAILED**, fix restored, passes with the fix.
- End-to-end scratch re-run after the fix: payload asset → `REFUSED: ergo.css closes the style element; refusing to inline it` before any output; clean asset → rules inlined (`overflow-wrap:anywhere` present), `PWNED` absent.
- Permissions/read side, no defect reproduces: `bench.fsutil.read_regular` (the exact reader at `report.py:241`) tested directly on crafted paths — symlinked file → `OSError [Errno 40] ELOOP`, hard link → `OSError refusing to read a linked or non-regular file`, FIFO → same refusal, no block. Write side (`write_file_atomic(ERGO_PAGE, …)`) already refuses symlinked directories (covered by existing `tests/test_output_symlinks.py`, not re-run here in full).

## Not run / left

- Full suite not run on this host (repo rule: `boxrun . 'uv run --frozen python -m pytest tests -q -n 8 -p no:cacheprovider'`); `make audit` / `make land-check` not run; no lint/typecheck command exists for this slice beyond the pytest run above.
- Left unchanged, same breakout shape but outside this module (one-defect rule): `analysis/report.py:240` (`ergo_script(read_regular(sort.js))`) and `:213` inline `docs/page/sort.js` raw into `<script>`, and `analysis/charts.py:66` / `shell.html __CSS__` inline CSS raw — same trust-the-asset convention; only the `ergo.css` inlining was in scope and is fixed.
- `docs/page/design-system/scripts/sync.py:105,113` plain `read_text()` reads: existing fix `b7659567` on the sibling lane, not merged here; out of this module, not redone.
