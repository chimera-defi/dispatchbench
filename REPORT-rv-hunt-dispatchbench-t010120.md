# Review: 5573d16962..9723cb5fad25e88ea6019e954bff0b37b223dbee

Branch: lane/rv-hunt-dispatchbench-t010120-swarm
Commit reviewed: 9723cb5fad25e88ea6019e954bff0b37b223dbee (single commit, bench/grade_all.py only)

Was the asked thing done? Yes. In `main()`, rerun entries (`previous_attempt` set) no longer add their `_call_of` identity to `recorded`; only originals do, while reruns still add `(call, ts)` to `rerun_recorded`. This prevents a rerun sorted before an original with the same key/identity from suppressing that original's graded row.

Diff check: 3 insertions, 2 deletions; no added address, host, user, or key file name; no check/limit/validator changed.

Broken-case run (base vs fixed, same generated entries):
`uv run --frozen python - <<'PY' ...` loading `git show 5573d169:bench/grade_all.py` vs current `bench.grade_all`, entries `[rerun(key=k1, ts=00:00:00, previous_attempt={ts:t0}), original(key=k1, ts=00:00:05)]`.
Result: base wrote 1 row (rerun only; original lost); fixed wrote 2 rows (rerun + original). Bug confirmed on base and fixed here.

Tests run whole (PASS):
- `tests/test_grade_pipeline.py` (77 passed) — covers extract, main skip/rerun/cache/appendix behaviour; does NOT cover CLI load_calls duplicates or production cache/calls duplicate keys.
- `tests/test_edge_cases.py` (108 passed), `tests/test_edge2_hardening.py` (21 passed), `tests/test_core_coverage.py` (23 passed), `tests/test_security_env.py` (46 passed), `tests/test_deadline.py` (16 passed) — broad grade_all-importing suites; none assert the new rerun-before-original same-batch ordering.
- `tests/test_codex_prune.py` (6 passed), `tests/test_codex_prune_arm.py` (4 passed) — import grade_all.extract only; do NOT cover grade_all.main.

Not run: full suite via boxrun (no code committed here). No new tests were added by the commit; the ordering bug is shown by the base-vs-fixed reproduction above.

VERDICT: land, correct one-line identity fix with base-vs-fixed reproduction and all grade_all-touching test files passing, commands: `uv run --frozen python -m pytest -q tests/test_grade_pipeline.py tests/test_edge_cases.py tests/test_edge2_hardening.py tests/test_core_coverage.py tests/test_security_env.py tests/test_deadline.py tests/test_codex_prune.py tests/test_codex_prune_arm.py -p no:cacheprovider` (run per file) and the base-vs-fixed python repro.
