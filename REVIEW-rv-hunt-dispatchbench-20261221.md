# Review: 28392b52a8..HEAD (adversarial)

VERDICT: land. The single-line change is correct and fixes two real defects; no silent deletions or stale-base damage found.

## Diff

Only `bench/agentic/run.py:418` changed:

```diff
-        try: return read_regular(path)
+        try: return read_regular(path, binary=True)
```

`read_file` is used only to snapshot `tests/` and to re-read it for tamper
detection (`orig_tests`, `tampered`, bench/agentic/run.py:425 and :450). Nothing
downstream expects `str`, so returning `bytes` is safe.

## Findings

1. `bench/agentic/run.py:418` - fixed a real crash. In text mode a non-UTF-8
   test asset raises `UnicodeDecodeError`, which is a `ValueError`, not the
   `OSError` the helper catches, so the whole run aborts. Verified with a
   temporary test containing `tests/data.bin = b"\xff\xfe\x00bad"`: old code
   raised `UnicodeDecodeError`, new code completes with
   `tests_tampered == []`.
2. `bench/agentic/run.py:418` - fixed a tamper-detection bypass. Text mode uses
   universal newlines, so an agent rewriting a test from CRLF to LF (or the
   reverse) produced an equal `str` and was not flagged. Verified with a
   temporary test: old code left `tests_tampered == []`, new code reports
   `test_basic.py`.
3. `tests/test_runtime.py:45` - environment-only failure, unrelated to this
   diff: the Node runtime test cannot find the `playwright` module. All other
   tests pass.

No committed regression test covers cases 1 and 2, but the brief says to skip
extra tests; the behavior was proven with throwaway tests that were removed.

## Commands run

- `git diff 28392b52a8..HEAD` and `git log --oneline --graph 28392b52a8..HEAD`
- `PATH=$PWD/.venv/bin:$PATH .venv/bin/python -m pytest -q tests/test_agentic_agy.py tests/test_grader.py tests/test_security_env.py tests/test_edge2_hardening.py` -> 90 passed
- temporary `tests/test_rv_tmp.py` with the two scenarios above, run against the new code (2 passed) and against the reverted text-mode line (2 failed); removed afterwards
- `PATH=$PWD/.venv/bin:$PATH .venv/bin/python -m pytest -q tests` -> 415 passed, 1 skipped, 1 failed (playwright missing)
- `make audit` -> not run: `make` is not installed in this environment

VERDICT: land - the one-line binary read removes a crash and closes a tamper bypass with no behavioral regression.
