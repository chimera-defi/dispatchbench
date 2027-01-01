# Review: 5573d16962..9723cb5fad25e88ea6019e954bff0b37b223dbee

Branch: lane/rv-hunt-dispatchbench-t010120-swarm
Reviewed commit: 9723cb5fad25e88ea6019e954bff0b37b223dbee (single commit, bench/grade_all.py only)

Was the asked thing done? Yes. In `main()`, rerun entries (`previous_attempt` set) no longer add their `_call_of` identity to `recorded`; only originals do, while reruns still add `(call, ts)` to `rerun_recorded`. This stops a rerun sorted before an original with the same identity from suppressing that original's graded row.
Diff check: 3 insertions, 2 deletions; no added address, host, user, or key file name; no check/limit/validator changed.

Broken-case run: `uv run --frozen python - <<'PY' ...` loading base `git show 5573d169:bench/grade_all.py` vs current `bench.grade_all` with `[rerun(key=k1, ts=00:00:00, previous_attempt={ts:t0}), original(key=k1, ts=00:00:05)]`.
Result: base wrote 1 row (rerun only; original lost); fixed wrote 2 rows (rerun + original). Bug shown on base, fixed here.

Tests run whole (PASS):
- `tests/test_grade_pipeline.py` (77 passed) — extract and main skip/rerun/cache/appendix; does NOT cover CLI duplicate cache keys.
- `tests/test_edge_cases.py` (108), `test_edge2_hardening.py` (21), `test_core_coverage.py` (23), `test_security_env.py` (46), `test_deadline.py` (16) — broad grade_all suites; none assert rerun-before-original same-batch ordering.
- `tests/test_codex_prune.py` (6), `tests/test_codex_prune_arm.py` (4) — import grade_all.extract only; do NOT cover grade_all.main.

Not run: full suite via boxrun (no code committed). Commit added no tests; ordering bug shown by base-vs-fixed reproduction.

VERDICT: land, correct identity fix with base-vs-fixed reproduction and all grade_all-touching test files passing; commands: per-file `uv run --frozen python -m pytest -q <file> -p no:cacheprovider` for the 8 test files named above, plus the base-vs-fixed python repro.
