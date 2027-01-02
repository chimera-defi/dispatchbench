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

## Review (independent, different model) of commit 501bf166 on lane/supply-dispatchbench-docs-page-ergo-css-20270102-swarm

Asked thing done: yes within scope — fail-closed refusal of a style-element breakout in ergo.css before inlining (analysis/report.py:241-244, check before `body +=` at :244), plus the one test, plus this report file. Permissions side: no defect reproduces (bench/fsutil.py read_regular refuses links/FIFO; write side tests/test_output_symlinks.py whole = 10 passed).

Tests run whole, by name: tests/test_page.py 46 passed (contains the new test); tests/test_colours.py 19 passed; tests/test_effort_pairs.py 30 passed; tests/test_output_symlinks.py 10 passed; tests/test_landcheck.py 11 passed; tests/test_data.py 57 passed, 3 failed — environmental only (`SystemExit: bubblewrap (bwrap) is required`, host lacks bwrap), pre-existing, untouched by this diff (diff touches render_ergo only); file named as partially runnable here. 46+19=65 matches the report's pass claim.

New test on base code: `git show b0c04509:analysis/report.py > analysis/report.py` (temp) → tests/test_page.py::test_ergo_css_breakout_is_refused_before_inlining FAILED (red), fix restored, whole file green. Bug on base another way: scratch `git archive HEAD` copy + base report.py + ergo.css payload `</style><script>window.PWNED=1</script><style>` → `report.render_ergo()` html: PWNED True, breakout True; also `a{content:"</style>"}<script>window.pwned=1</script>` closes the style html-wise inside the CSS string (script outside style element: True). Changed behaviour on broken case with the fix: same payload → SystemExit `ergo.css closes the style element; refusing to inline it`, nothing inlined; clean asset renders (overflow-wrap present, PWNED absent).

Grid old vs new validator, same 13 generated cases (command: patched read_regular per case, render_ergo, regex `</style\s*>\s*<script` case-insens): clean/escaped/spaced `< /style>` unchanged (inline clean / harmless marker, guard correctly absent). Changed cases, all payload→REFUSED: `</style><script>`, `</STYLE >`, `</StYlE\n>`, `</style\n>`, `</style >`, data-URI `</style>`, `</style><img onerror>` were old-breakout (script/onerror outside style) → refused, correct. `/* </style> */<script>` and string `"</style>"<script>` were old-breakout (raw text closes on `</style>` regardless of CSS comment/string) → refused, correct. Over-refusal false positives, safe direction only: `</stylex>`, `</STYLES>` do not close the style element html-wise (tag names stylex/styles ≠ style) yet are refused — fail-closed abort of generation on harmless CSS containing such a substring; noted, not a wrong-logic defect.

Report claims opened: only production reader of ergo.css is report.py:241 (grep); tools/check_colours.py:122-126 refuses symlink before its read_regular:130; tests/test_page.py:310 `ergo == report.render_ergo()`; analysis/landcheck.py:215 + ERGO_PAGE results/report/ergo.html:18 consumed. New test asserts what is claimed (refusal raised; code order puts the check before inlining); it does NOT cover other assets (sort.js) or non-`</style` shapes.

Report inaccuracies (notes, not defects): cited fix sha e1061ab9dc90… is not an object in this repo — the fix lives in 501bf166 itself; sibling-lane shas b7659567/754e57e4 are not present locally, unverifiable here.

main already has the same change another way? No — main:analysis/report.py still inlines raw, no guard; branch base is main tip b0c04509, merging adds only, nothing on main reverted (821855c5 already ancestor of main). No address, host, user or key file name added by the diff. Left unchanged per one-defect scope: report.py:240 sort.js inlined raw into <script> (same breakout shape, `</script`), charts.py:66 inline CSS — not asked, not added.

Commands ran: `uv run --frozen python -m pytest tests/test_page.py -q -p no:cacheprovider` (46 passed); same for test_colours.py/test_effort_pairs.py/test_output_symlinks.py/test_landcheck.py/test_data.py; `git show b0c04509:analysis/report.py > analysis/report.py && uv run --frozen python -m pytest tests/test_page.py::test_ergo_css_breakout_is_refused_before_inlining -q -p no:cacheprovider` (FAILED, red on base); scratch-copy `uv run --frozen python -c "from analysis import report; ..."` payload/clean re-runs; grid scripts /tmp/opencode/grid3.py old vs new. Not run: whole suite via boxrun (no code committed, report-only commit); make audit/make land-check not run.
