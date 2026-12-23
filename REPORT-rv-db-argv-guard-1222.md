# Review: db-argv-guard-1222

Scope: commits `d28775ab2c..HEAD` (single commit `3345bdf`). Read-only review except for this report; no benchmark/model calls.

## What changed

The commit adds argparse-based argument validation to three report-chain entry points that previously ignored or misread unknown arguments:

- `tools/price_speed.py`: keeps the optional positional output path, rejects unknown flags.
- `tools/ergo_recompute.py`: rejects unknown flags; also fixes direct `python3 tools/ergo_recompute.py` execution by putting the repo root on `sys.path`.
- `analysis/astra_neon.py`: rejects unknown flags; same direct-execution `sys.path` fix.
- `tests/test_core_coverage.py`: covers all three tools both as direct scripts and as `-m` modules.

## Findings

No blocking defects found.

- Argument parsing happens before any reads/writes in `ergo_recompute.main` and `price_speed.main`, so `--nope` exits with status 2 before `reruns/2026-12-03/ergo-corrected.json` or an output file can be touched.
- The guarded tools keep their existing programmatic call forms used in the repo (`price_speed.main()` in `tests/test_page.py`, `main([...])` for tests), and the `__main__` blocks pass `sys.argv[1:]`.
- `price_speed.py`'s optional output path still reproduces `docs/PRICE_SPEED.md` byte-for-byte; `make audit` remains clean.
- The `sys.path` insertion is the same pattern already used by `price_speed.py`; it makes the documented direct-script invocations work without changing module imports.

Non-blocking observation (pre-existing, out of scope): other report-chain scripts (`analysis/luna_rescue.py`, `analysis/terra_priority.py`, `analysis/agy_slice.py`) still treat an unknown first token as an output filename. This commit neither introduces nor worsens that behavior, and its stated targets are fully guarded.

## Commands run

```bash
uv run --no-project --with pytest==9.0.3 python -m pytest -q tests/test_core_coverage.py::test_report_chain_cli_tools_reject_unknown_arguments
uv run --no-project --with pytest==9.0.3 python -m pytest -q tests/test_core_coverage.py
uv run --no-project --with pytest==9.0.3 python -m pytest -q tests/test_page.py -k "price_speed or ergo_recompute or ergo_cap"
uv run --no-project --with pytest==9.0.3 python -m pytest -q tests/test_page.py
uv run --no-project --with pytest==9.0.3 python -m pytest -q tests/test_data.py
uv run --no-project python -m analysis.audit
.venv/bin/python -m pytest -q tests/test_core_coverage.py::test_report_chain_cli_tools_reject_unknown_arguments
# manual CLI checks: each tool with --nope exits 2 and prints "unrecognized arguments: --nope"
# and `tools/price_speed.py <tmpfile>` matches docs/PRICE_SPEED.md
```

All passed (`12` core-coverage, `29` page, `33 passed/1 skipped` data, audit OK).

VERDICT: land — the guard works for both direct-script and `-m` invocations, exits before writing, and leaves existing report output and tests unchanged.
