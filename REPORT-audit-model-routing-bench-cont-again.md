# DispatchBench audit (lane audit-model-routing-bench-cont-again)

Modules read: `bench/agentic/run.py`, `bench/grade.py`, `analysis/fast_gate.py` (with its `bench/batch_exec.py` worker).

## Defects reproduced and fixed

1. `analysis/fast_gate.py::_verdict` raised `ValueError` on a result-count mismatch because `zip(..., strict=True)` ran before the explicit count check; malformed non-dict entries also raised `TypeError`. The count check was unreachable. Fix checks the result type/length first and reports malformed entries as failures.
   - Commit: `fbb3f159`
   - Test: `tests/test_fast_gate.py::test_verdict_reports_mismatched_and_malformed_results`

2. `bench/batch_exec.py` fell back to `os.kill(pid, SIGKILL)` after `wait_child` had already reaped the child; when `os.killpg` raised (empty group), the reaped PID could be recycled and signal another process. Fix removes the fallback after reaping, matching the single-case sandbox.
   - Commit: `fbb3f159`
   - Test: `tests/test_fast_gate.py::test_batch_exec_does_not_signal_reaped_child_when_group_is_gone`

3. `bench/grade.py` accepted a sandbox result list shorter than the case list: `zip(res, exp["small"])` silently skipped missing cases, so a candidate that wrote a truncated `out.json` and exited could pass small cases; a short large-case result raised `IndexError`. Fix requires exact result counts and dict entries.
   - Commit: `b6f99218`
   - Test: `tests/test_grade_sandbox.py::test_grade_source_rejects_missing_and_malformed_sandbox_results`

4. `bench/grade.py::_kill_group` (also used by `bench/agentic/run.py::pytest`) fell back to `p.kill()` after the process was reaped, risking a signal to a recycled PID. Fix only falls back while `returncode is None`.
   - Commit: `b6f99218`
   - Test: `tests/test_grade_sandbox.py::test_kill_group_does_not_signal_a_reaped_process`
   - Pin updated: `bench/grade_all.py::GRADER_SHA` for the edited `grade.py`.

5. `bench/agentic/run.py::export` accepted cached rows with `"ts": null` in validation, then sorted `None` against strings and crashed with `TypeError`. Fix sorts null as an empty string (legacy-first).
   - Commit: `61a7cd18`
   - Test: `tests/test_agentic_agy.py::test_export_sorts_null_timestamp_as_legacy_string`

## Proof commands

```
uv run --no-project --with pytest==9.0.3 python -m pytest -q tests/test_fast_gate.py tests/test_grade_sandbox.py tests/test_agentic_agy.py::test_export_sorts_null_timestamp_as_legacy_string tests/test_security_env.py::test_grade_py_is_unchanged_against_pin tests/test_edge2_hardening.py
uv run --no-project --with pytest==9.0.3 python -m pytest -q tests/test_grade_pipeline.py
make audit
```

All passed (29 passed; 50 passed; `audit: OK, every committed number matches the data`).

## Left

No uncommitted changes. The full `tests/test_agentic_agy.py` suite is slow in this environment because pytest 9.0.3 with `-c /dev/null` spins CPU for several seconds per invoked subprocess; the changed export path is covered by the targeted test above.
