# Security pass: input validation and permissions in analysis/effort_pairs.py

## What was found (reproduced)

`analysis/effort_pairs.py:main()` (lines 248-265 before the fix) let every bad CLI input reach the user as a raw Python traceback instead of a clean error, breaking the module's own `ValueError`/`OSError` contract and the convention every other analysis module follows (`analysis/agy_slice.py:79` raises `SystemExit(f"...: {exc}")`). Reproduced four ways before the fix:

- truncated JSON manifest: `uv run --frozen python -m analysis.effort_pairs --manifest /tmp/bad.json` (content `[`) -> `json.decoder.JSONDecodeError` traceback, exit 1.
- directory as manifest: `--manifest docs` -> `OSError: refusing to read a linked or non-regular file` traceback.
- deeply nested manifest (200k `[`): `--manifest /tmp/deep.json` -> `RecursionError` traceback while decoding.
- bad receipt row: `--rows fireworks-nexus-ultra-fast=/tmp/row.jsonl` with `{"job_id": []}` -> `ValueError: unknown or malformed job receipt` traceback from `validate_row` (analysis/effort_pairs.py:34).

A fifth, latent input-validation ordering defect: `manifest["provider_name"]` was indexed before `analyze()` could run `validate_manifest`, so a non-dict manifest (e.g. `[1,2]`) died with `AttributeError`/`KeyError` instead of the validation error.

Permissions were otherwise clean: reads go through `bench.fsutil.read_regular` (symlinked parents refused, `O_NOFOLLOW`, hard links and FIFOs refused) both for manifests and for rows via `read_rows`; the analysis writes nothing. `read_rows` keeps raising `OSError` for linked rows files because `tests/test_output_symlinks.py:215` pins that contract; the fix converts at the CLI boundary only.

## Fix (commit 0d173c59, branch lane/supply-dispatchbench-analysis-effort-pairs-py-20270101-r2-swarm)

`analysis/effort_pairs.py:main()` now wraps the `--rows` read, each `--manifest` read/parse, and the `analyze()` call; unreadable or malformed input exits 1 with `effort_pairs: ...` on stderr, and `ValueError` from `validate_row`/`validate_manifest`/`read_rows` is reported as `effort_pairs: <message>` instead of a traceback. The manifest provider name is read only when the manifest is a dict so `validate_manifest`'s "manifest must be a JSON object" is what fires. No validation rule, permission check, or report content was changed; no hooks, guards or gates added elsewhere.

## Commands that prove it (run after the fix, exit codes in parentheses)

- `uv run --frozen python -m analysis.effort_pairs --manifest /tmp/bad.json` -> `effort_pairs: cannot read manifest /tmp/bad.json: Expecting value: line 1 column 2 (char 1)` (1)
- `uv run --frozen python -m analysis.effort_pairs --manifest docs` -> `effort_pairs: cannot read manifest docs: refusing to read a linked or non-regular file` (1)
- `uv run --frozen python -m analysis.effort_pairs --manifest /tmp/deep.json` -> `effort_pairs: cannot read manifest /tmp/deep.json: Stack overflow ... while decoding` (1)
- `uv run --frozen python -m analysis.effort_pairs --manifest docs/effort_pairs_28020/fireworks-nexus-ultra-fast.manifest.json --rows fireworks-nexus-ultra-fast=/tmp/row.jsonl` -> `effort_pairs: unknown or malformed job receipt: []` (1)
- `echo '[1,2]' > /tmp/arr.json; uv run --frozen python -m analysis.effort_pairs --manifest /tmp/arr.json` -> `effort_pairs: manifest must be a JSON object` (1)
- Happy path, documented command shape from docs/EFFORT_PAIRS_28020.md with empty receipt files: exit 0, report rendered; bare `uv run --frozen python -m analysis.effort_pairs` exit 0.
- Tests: `uv run --frozen python -m pytest -q tests/test_effort_pairs.py tests/test_output_symlinks.py tests/test_jsonl_unicode_separators.py -p no:cacheprovider` -> **41 passed**. These cover `validate_row` rejection paths, `analyze`/`render`, symlink refusal of `read_rows`/`load_archive` (OSError contract preserved), and JSONL row parsing; they do NOT cover `analysis.effort_pairs` CLI exit codes or messages - the reproduction commands above are the proof for those.
- Full suite (`python3 -m pytest -q tests`) was NOT run on this host per AGENTS.md (`boxrun . 'uv run --frozen python -m pytest tests -q -n 8 -p no:cacheprovider'`); `make audit` not run.

## What is left

Nothing found beyond the CLI boundary leak; `validate_row`/`analyze` field-by-field checks held up under the pass (unknown job ids, mismatched fields, non-isolated checkouts, bad counts, retry over limit, non-finite wall/cost, bool tokens, wrong quota plan all raise `ValueError` before use). Report committed as REPORT-supply-dispatchbench-analysis-effort-pairs-py-20270101-r2.md alongside fix commit 0d173c59.
