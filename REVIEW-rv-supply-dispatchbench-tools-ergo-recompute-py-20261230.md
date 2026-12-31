# Review: a21a4241fd..HEAD (lane/rv-supply-dispatchbench-tools-ergo-recompute-py-20261230-swarm)

Asked thing: validate required input files and rerun rows in tools/ergo_recompute.py. HEAD 33929b36 did it for missing files and most rerun keys, replacing asserts with SystemExit; the new test covers missing NEW and a row missing all keys.

Defect found and fixed in fb6a07c3: rerun rows missing rung, passed or cost_usd passed validation, then crashed with KeyError 'rung' after printing partial output. Added those required keys to the rerun validation; rerun rows missing them now exit cleanly before output (verified by grid).

Validator changes (old a21a4241fd vs new, same generated grid):
- missing old/new file: old silently returned [] (missing NEW wrote output OK); new SystemExit.
- old row (incl. warmup) missing key: old KeyError or OK; new SystemExit row missing.
- new row missing previous_attempt/outcome/rung/passed/cost_usd: old KeyError; new SystemExit.
- previous_attempt not dict / wrong finish / wrong max_tokens: old TypeError or AssertionError; new SystemExit.
- duplicate rerun cell: old accepted and overwrote silently; new SystemExit duplicate.
- new extra cell / 74 old cells: old AssertionError; new SystemExit.
- malformed JSON / non-object row: unchanged SystemExit from shared loader.
- valid grid case unchanged (OK, wrote output).

Broken-case command: `python3 /tmp/opencode/grid.py "$PWD"` and `/tmp/ergo-base` (base worktree a21a4241fd):
new missing_new_file -> SystemExit "missing rerun file"; base -> OK wrote=True.
new new_missing_rung -> SystemExit "row missing rung"; base -> KeyError 'rung'.
before fix, real rerun row minus rung -> KeyError 'rung' after partial table.

Tests run whole: `uv run --frozen python -m pytest tests/test_page.py -q -p no:cacheprovider` (42 passed); `uv run --frozen python -m pytest tests/test_core_coverage.py -q -p no:cacheprovider` (19 passed). New test fails on base (missing file base OK, malformed base KeyError). Not run: full suite via boxrun (boxrun absent on this host); no -k/single-test filters used. No hosts/addresses/users/keys added.

Branch: lane/rv-supply-dispatchbench-tools-ergo-recompute-py-20261230-swarm; review-fix sha fb6a07c3.
VERDICT: fix, missing rerun-row key validation fixed in fb6a07c3; commands: grid.py new+base, targeted pytest files above.
