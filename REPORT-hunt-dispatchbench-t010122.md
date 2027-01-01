# Review: lane/hunt-dispatchbench-t010122-swarm vs main

Existing fix already on the branch: commit 92030c4d "fix(grade_all): read recorded appendix rows past non-UTF-8 lines" — reported instead of redoing.

## Was the asked thing done?
Yes. `bench/grade_all.py` `appendix_calls()` now reads appendix `.jsonl` files with `_read_existing` (surrogateescape fallback, per-line `json.loads` with `ValueError: continue`) instead of the old `try: read_regular(...) except (OSError, UnicodeDecodeError): continue`, which dropped the whole file on one bad byte. `tests/test_grade_pipeline.py` adds `test_main_reads_recorded_appendix_rows_past_non_utf8_lines`.

## Tests run
- `uv run --frozen python -m pytest tests/test_grade_pipeline.py -q -p no:cacheprovider` whole file, no -k: **8 failed, 70 passed** on the branch. Same 8 failures on base (`git checkout main -- bench/grade_all.py tests/test_grade_pipeline.py` rerun: 8 failed, 69 passed) — pre-existing, cause is `bwrap` missing on this host (`shutil.which("bwrap")` empty; every failure raises `SystemExit("bubblewrap (bwrap) is required...")` in `bench/grade.py:141` / sandbox setup). Files/tests I could not run on this host: `test_run_sandbox_returns_outputs_and_timings`, `test_run_sandbox_reports_case_errors_not_crashes`, `test_run_sandbox_missing_function_is_a_load_crash`, `test_run_sandbox_syntax_error_is_a_load_crash`, `test_run_sandbox_wall_limit_is_a_timeout`, `test_grade_source_distinguishes_booleans_from_numbers[1-True]`, `[expected1-actual1]`, `[expected2-actual2]` — all bwrap/environment, identical on base, unrelated to the diff. Full suite not run locally per host rules (`boxrun . 'uv run --frozen python -m pytest tests -q -n 8 -p no:cacheprovider'`).

## Bug claim check (new test on base code)
`git checkout main -- bench/grade_all.py` (keep the branch's test file) then `uv run --frozen python -m pytest tests/test_grade_pipeline.py::test_main_reads_recorded_appendix_rows_past_non_utf8_lines -q -p no:cacheprovider` → **FAILED on base**. Bug shown by the new test itself; no "drop: no bug shown" needed. On the branch the same test passes.

## Changed behaviour on the broken case (direct)
Command: `uv run python` script building `appendix/harness_bias.jsonl` = `b'{"key":"k1","note":"bad \xff"}\n' + json.dumps({"key":"k2"}).encode() + b"\n"`, then `ga.APPENDIX = app; ga.appendix_calls()`. Result: on the branch `("key","k2") in calls` → **True**; on base (`git checkout main -- bench/grade_all.py`) → **False** (whole file skipped on the first line's bad byte, so a recorded k2 would be regraded and double-counted). Files restored with `git checkout HEAD --` afterwards; tree clean.

## PASS claims and what each test does NOT cover
- `test_main_reads_recorded_appendix_rows_past_non_utf8_lines` (branch) passes; it shows a recorded row after a non-UTF-8 line is skipped from grading. It does NOT cover: rows *before* a bad line in the same file, several bad lines, a bad byte outside a JSON string (line unparseable → `ValueError: continue` path), the `prompt_sha` cell-dedup path past non-UTF-8, or non-UTF-8 inside identity fields matching clean entry fields.
- Whole-file run: the other 69 branch passes cover existing behaviour (e.g. `test_main_tolerates_non_utf8_existing_results`, `test_main_tolerates_malformed_recorded_identity_fields`) but none of them exercise appendix rows past a mid-file bad line except the new test.

## Defects, secrets, names
No wrong logic, data loss or leak found in the diff: `OSError` still skips the file (empty text, same effect as before), surrogates from `surrogateescape` inside JSON strings parse (`json.loads('{"note":"bad \\udcff"}')` verified OK), unparseable lines are skipped per line, rows before/after bad lines survive. No address, host, user or key file name added to code; the test references the pre-existing data filename `harness_bias.jsonl`, already in `results/appendix/` (and that real file is valid UTF-8 today, so the fix is defensive for future/broken appendix files). No extra checks, hooks or guards added by the diff.

VERDICT: land, one reason: the asked change is done by 92030c4d, its new test fails on base (bug shown) and passes on the branch, whole `tests/test_grade_pipeline.py` differs from base only by that pass, and the 8 host failures are pre-existing missing-bwrap environment failures identical on base; commands run: `uv run --frozen python -m pytest tests/test_grade_pipeline.py -q -p no:cacheprovider`, same on base checkout, new-test-on-base run, direct appendix_calls repro on branch and base.
