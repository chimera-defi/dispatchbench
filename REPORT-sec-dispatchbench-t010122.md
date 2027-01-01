# Security pass: changed files (branch lane/sec-dispatchbench-t010122-swarm)

Reviewed the listed changed files (analysis/page.py, effort_pairs.py, docs_index.py, audit.py, tools/price_speed.py, bench/grade.py, grade_all.py, batch_exec.py, and their tests). Reproduced and fixed three flaws:

1. `analysis/docs_index.py` (commit 4bec38b7): `render()` and `main --check` used `open(path)` directly on `results/README.md` / `docs/SETUP.md`, following symlinks and accepting non-regular files. A symlink to another file with the generated markers made `render()` return that file's content (reproduced: victim with `TOPSECRET` plus markers, symlink `README.md` -> victim; `render` returned `TOPSECRET...`), and `main` would rewrite the symlink with that content. Switched both reads to `read_regular`, which refuses symlinks/non-regular files. Also added an iterative nesting guard so deeply nested JSONL row values no longer raise `RecursionError` during `str()` in `lane_rows`/`results_index` (reproduced with a 50k-deep `config` object).
   - Test added: `tests/test_docs.py::test_render_refuses_symlinked_generated_doc` (checks `render` refuses the symlink). It does not cover `main --check` or non-regular devices directly.

2. `analysis/effort_pairs.py` (commit bf20018b): a valid receipt with a deeply nested extra field under `effective` passed `validate_row`, then `analyze()` raised an uncaught `RecursionError` from `json.dumps(..., sort_keys=True)` with a huge traceback; `main()` only caught `ValueError`. Reproduced via CLI with a 50k-deep `effective.extra`; now `_effective_text` converts it to a clean `ValueError` and `main` also converts `RecursionError` from manifest validation to `SystemExit` with a short message.

3. `tools/price_speed.py` (commit 503fd7d0): a rerun row with `repeat: []` (or a results row with non-string config/problem) raised uncaught `TypeError: unhashable type: 'list'` from set membership. Reproduced via `rows()`; now field types are validated and reported as `SystemExit` cleanly.

No reproducible flaw found in analysis/page.py, analysis/audit.py, bench/grade.py, bench/grade_all.py, bench/batch_exec.py, or the changed test files beyond the above.

Commands run / results:
- `uv run --frozen python -m pytest tests/test_docs.py tests/test_effort_pairs.py -q -p no:cacheprovider` -> 41 passed. Covers docs index symlink/deep-row test and effort-pairs suite; does not cover bwrap sandbox tests.
- `uv run --frozen python -m pytest tests/test_page.py -q -p no:cacheprovider` -> 45 passed. Covers page/price_speed tests; does not run Chrome runtime tests.
- `uv run --frozen python -m pytest tests/test_page.py -q -p no:cacheprovider -k price_speed` -> 9 passed.
- `uv run --frozen python -m analysis.docs_index --check` -> results/README.md, docs/SETUP.md checked.
- CLI repro commands for the three flaws were run before/after the fixes (effort_pairs deep effective now exits `effort_pairs: ... effective settings are nested too deeply`; price_speed exits `... rerun row has invalid field types`; docs_index exits `cannot read ...: [Errno 40] Too many levels of symbolic links` (symlink refused)).

Not run: full suite via `boxrun` (boxrun not installed on this host); bwrap-based sandbox test files (no bwrap installed); `make audit` full rebuild.

VERDICT: fix, three reproduced input/file-handling flaws fixed and targeted tests pass; commands: `uv run --frozen python -m pytest tests/test_docs.py tests/test_effort_pairs.py -q -p no:cacheprovider`, `uv run --frozen python -m pytest tests/test_page.py -q -p no:cacheprovider`, `uv run --frozen python -m analysis.docs_index --check`, plus the three CLI repro scripts.
