# Review: a21a4241fd..HEAD (branch lane/rv-merged-sw-dispatchbench-641613-swarm)

Was the asked thing done? Partly. `e1a22122` fixes a real secret leak in `codex_limits.read_limits`; `9b0dc667` changed repo-task counting wrongly and is reverted in `f195c8be`.

- PASS `e1a22122`: `tests/test_grade_pipeline.py::test_read_limits_redacts_secrets_in_non_string_error_messages` (whole file: 182 tests pass across test_grade_pipeline, test_index_audit, test_edge_cases). Base run printed raw `sk-live-secret123`; HEAD prints `{"detail": "key [REDACTED]"}`. Test does not cover list/numeric error payloads or `err` as a non-dict string, though the code handles them.
- REVERTED `9b0dc667`: new test passed only because it asserted null/false `task_complete` should be overridden by visible+hidden. Old/new grid: false+true+true old 0 -> new 1; null+true+true old 0 -> new 1; absent/true+true both 1; absent+false+true both 0. Wrong: `task_complete: false` is authoritative (harness sets it false when tests are tampered), docs derive only when the key is absent, and `test_summarize_agentic_block_tolerates_null_task_complete` expects null -> 0.
- No addresses, hosts, users or key files added to code (only test env var `CODEX_API_KEY`).

Not run: full suite via `boxrun` (not present on host; checked `command -v boxrun` and usual bin dirs). Targeted files run: `uv run --frozen python -m pytest -q tests/test_grade_pipeline.py tests/test_index_audit.py tests/test_edge_cases.py -p no:cacheprovider`.
