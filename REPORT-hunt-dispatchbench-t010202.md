REPORT: Bug Fix Summary

## What was found

**Bug**: In `bench/grade_all.py`, the `_recorded` function (changed in commits `8ee1f65b` and `9723cb5f`) modified the deduplication behavior such that rows with `previous_attempt` are no longer added to `recorded`. Instead, they are only added to `rerun_recorded`. This means that when the existing output file has a row with `previous_attempt`, re-grading the same call without `previous_attempt` is NOT skipped by the deduplication logic, potentially causing duplicate entries.

**Root cause**: The `_recorded` function was changed to conditionally add entries to `recorded` (if `previous_attempt is None`) or `rerun` (if `previous_attempt is not None`). However, the main function's deduplication logic in `main()` only checked `recorded` in the second condition (for entries without `previous_attempt`), but not `rerun_recorded`. This created an inconsistency where:

- Row with `previous_attempt` → in `rerun_recorded` only
- Row without `previous_attempt` → in `recorded` only
- Re-grading same call without `previous_attempt` when existing has `previous_attempt` → NOT skipped (bug)

**Fix**: Added `or (_call_of(e), e.get("ts")) in rerun_recorded` to the second deduplication condition in `main()` at `bench/grade_all.py:232`. This ensures that entries without `previous_attempt` are also skipped if their `(call, ts)` identity is in `rerun_recorded`, which handles the edge case where the existing output has a row with `previous_attempt`.

**Change**: `bench/grade_all.py` line 232, adding one line:
```python
or (_call_of(e), e.get("ts")) in rerun_recorded):
```

## Verification

- All 56 grade_pipeline tests pass
- Test case 1: Re-grading same call without `previous_attempt` when existing has `previous_attempt` is NOW SKIPPED (1 row, grade_text not called) ✓
- Test case 2: Re-grading same call with `previous_attempt` when existing has no `previous_attempt` still correctly adds a rerun row (2 rows, grade_text called) ✓

## Commit

- `365e339f` fix: also check rerun_recorded in second deduplication condition
- `bench/grade_all.py` - 2 insertions, 0 deletions

VERDICT: fix
