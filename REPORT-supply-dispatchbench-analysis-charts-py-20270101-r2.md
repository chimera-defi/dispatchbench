# Security pass: analysis/charts.py (input validation and permissions)

Scope: analysis/charts.py only, read with its callers (analysis/report.py, page.py, audit.py, og.py, docs_index.py, tests/test_charts.py, tests/test_output_symlinks.py). AGENTS.md read; no CLAUDE.md exists in this checkout.

## What reproduced and was fixed

**Permissions defect: privilege bits preserved on rewrite of an existing chart.**

`analysis/charts.py:_write_mode` (line 614 before the fix) returned `stat.S_IMODE(st.st_mode)` for an existing regular file. `S_IMODE` is `mode & 0o7777`, so setuid (04000), setgid (02000) and sticky (01000) survived a rewrite of `results/report/charts/*.svg`, while the sibling generator `analysis/docs_index.py:300` deliberately masks them (`(stat.S_IMODE(st.st_mode) & 0o777)`, docstring "privilege bits dropped"). A setgid chart file therefore stayed setgid after `charts.main()` rewrote it.

Reproduction (before the fix), in a scratch dir with `charts.OUT` monkeypatched and `build` stubbed:

    chmod 2644 charts/pareto.svg   # setgid
    charts.main()                  # rewrite
    -> mode after rewrite: 0o2644, setgid kept: True
    chmod 4644 charts/pareto.svg   # setuid
    -> mode after rewrite: 0o4644, setuid kept: True

Fix (commit 232f0711, branch lane/supply-dispatchbench-analysis-charts-py-20270101-r2-swarm, local only, not pushed): mask to `& 0o777` exactly like docs_index, docstring aligned ("own rwx permissions, privilege bits dropped"). After the fix the same repro gives `0o644, setgid kept: False`; a pre-existing `0600` chart still rewrites as `0600` (rwx perms preserved) and a fresh file still gets `0644`.

## Input validation: nothing reproduced, nothing changed

Checked the module's input surface: every dataset-controlled string rendered into SVG goes through `escape()` (element content) or `attr()` (attributes, quote-escaped); numeric fields are formatted with `:.Nf`/`{:,}`; `read_regular` already refuses symlinks, hard links (nlink>1) and non-regular files and refuses symlinked parents (`bench/fsutil.py:29-43`), covered by tests/test_output_symlinks.py; `write_file_atomic` refuses symlinked directories and never follows a symlink at the target (`bench/run.py:178-193`). `charts.main`'s argparse accepts no flags, so stray argv is rejected, not silently used. No unescaped caller-controlled sink and no reproducible input-validation defect was found in this module; per the brief I changed nothing there. Left alone as harmless: the duplicated `from bench.fsutil import read_regular` at analysis/charts.py:14 and :16.

## Commands that prove it

- Fix repro (before/after) as above, scratch dir, `uv run --frozen python -c ...` with `charts.OUT` monkeypatched.
- `uv run --frozen python -m pytest -q tests/test_charts.py tests/test_output_symlinks.py -p no:cacheprovider` -> 24 passed. PASS: charts renderers still draw and the symlink-refusal tests still pass. NOT covered: no test asserts `_write_mode` privilege-bit masking; the 24 tests do not exercise setuid/setgid/sticky on rewrite.
- `uv run --frozen python -m pytest -q tests/test_data.py -p no:cacheprovider` -> 60 passed. PASS: `charts.build()` renders all ten charts from the real dataset end to end. NOT covered: write modes; test_data renders in memory.
- `uv run --frozen python -m analysis.charts` -> all ten charts written to results/report/charts, `git status --short results/` empty (byte-identical output; repo chart modes are 0644). End-to-end real run of `main()` including the `_write_mode` path.
- What I did NOT run: the full suite (`boxrun . 'uv run --frozen python -m pytest tests -q -n 8 -p no:cacheprovider'`) per the brief's full-suite rule; no lint/typecheck command exists in Makefile or pyproject (grep for lint/ruff empty), so none ran.

## Left

Commit 232f0711 on the local branch only; nothing merged or pushed. The privilege-bit masking is the only change; no docs, no reviews, no new tests (the repro was scratch, not committed).
