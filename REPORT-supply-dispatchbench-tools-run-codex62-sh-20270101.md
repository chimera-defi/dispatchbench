# Fix report: run_codex62 config validation

Security pass on input validation and permissions in tools/run_codex62.sh (callers: tools/codex_limits.py
for the quota readings, bench/run.py for the launched slice processes). Defect reproduced in a sandbox
(stub tools/codex_limits.py that appends quota rows, stub bench/run.py that records launches):
`bash tools/run_codex62.sh bogus` printed the per-config banner, recorded quota rows labeled
"before bogus"/"after bogus", and launched bench.run processes with `--configs bogus`, exiting 0;
bench.run rejects unknown configs. Fix: tools/run_codex62.sh now rejects each config argument not in
the six CODEx62 config names (stderr "run_codex62: unknown config 'bogus'", exit 2) before any quota
reading or launch. One test added: tests/test_codex62.py::test_driver_rejects_unknown_config (fails
without the fix: RC 0, no error, launches recorded).
Proof: `uv run --frozen python -m pytest -q tests/test_codex62.py -p no:cacheprovider` -> 8 passed
(7 before, new test redacts the repro). shellcheck tools/run_codex62.sh -> clean.
Lane check: no lane/* changes tools/run_codex62.sh relative to the merge base; spot checks show the
lane fixes for the other named files (bench/run.py redaction, bench/grade.py _same, bench/grade_all.py
fences, tools/codex_limits.py non-object lines) are already in this branch.
Left: lane/bugs-dispatchbench-41fc82-swarm's bench/batch_exec.py token-hiding part (job tag moved out of Python-reachable memory) is not merged; the rc==0 ok requirement and the token check are present.
