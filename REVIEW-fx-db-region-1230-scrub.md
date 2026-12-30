# Review: lane/rv-fx-db-region-1230-swarm (7e60ae1b91..HEAD)

Asked thing done: yes. `bench/run.py:415` now uses absolute `m2.end()` instead of `tail + m2.end()` in `_region_spans`, removing the double-counted match end for wrapped base64/base85 secret candidates. Test added at `tests/test_run_scrub.py:406`.

Test run (whole touched file): `uv run --frozen python -m pytest tests/test_run_scrub.py -q -p no:cacheprovider` -> 35 passed, 289 warnings.

Base check: new test copied onto base 7e60ae1b91 fails:
`uv run --frozen python -m pytest tests/test_run_scrub.py::test_scrub_secrets_wrapped_base85_does_not_over_redact_trailing_text -q -p no:cacheprovider`
-> fails `assert '[REDACTED]' in ...`; wrapped base85 secret echo is left unredacted on base.
Against HEAD, the same input returns `'gateway [REDACTED]\nERROR happened'`; trailing text is preserved and secret removed.

Diff adds no address, host, user, or key file name.
No report file was present on the branch (note only).
Not run: full suite, `make audit`, `boxrun` (not available; no code commit made).
Verdict: land.
