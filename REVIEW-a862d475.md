# Review of a862d4756df3e2374ba13e4eeeff43e79bb25344 (base f8be96dedf)

Asked thing (classify CPU timeout only when the limit actually fired): done.
wait_child now returns child CPU (wait4 rusage utime+stime); read_result classifies
timeout only when rc in (-9,-24) AND child_cpu >= cpu_soft = int(wall_s)+1, which equals
the child's RLIMIT_CPU soft (int(cpu_s)+1) set in main(). The spoofable stderr
("CPU time limit" in err_text) and bare rc checks are gone. This ports the rule
bench/grade.py:62-69 already applies on main to batch_exec; main tip == base, so
merging adds only, reverts nothing; lane/sec-dispatchbench-20261228-swarm tip is this commit.

Bug shown on base: new test fails on base worktree f8be96de (status 'timeout', expected
crash:rc=-9), passes at HEAD -> the commit's test proves the bug on base itself.

Grid old vs new (same jobs.json per case, wall_s per case; old = /tmp/opencode/basewt/bench/batch_exec.py,
new = bench/batch_exec.py at HEAD). Changed answers:
- A self SIGKILL + fake stderr, tiny CPU, wall 5: old timeout -> new crash:rc=-9 (correct; the commit's case).
- B self SIGXCPU rc=-24 low CPU: old timeout -> new crash:rc=-24 (correct).
- C fake stderr then normal exit 0 with valid out.json: old timeout -> new ok (old bug: a finishing candidate scored timeout).
- D fake stderr + os._exit(3): old timeout -> new crash:rc=3 (correct).
- J self SIGKILL after 1.5 s CPU burn, wall 8 (soft 9): old timeout -> new crash:rc=-9 (correct, limit not fired).
- K self SIGXCPU after 1.5 s burn: old timeout -> new crash:rc=-24 (correct).
Unchanged: E genuine multithread CPU-soft death -> timeout both (probe: SIGXCPU rc=-24 cpu 4.019 >= soft 4,
no rounding regression); F SIGXCPU ignored -> hard-limit SIGKILL timeout both; G wall deadline timeout both;
H normal ok both; I catch-SIGXCPU-then-exit ok both; L same as E.

Defects: none found. Threshold cpu_soft matches the child soft limit exactly; genuine limit deaths
(soft SIGXCPU, hard SIGKILL) still classify timeout; wall-timeout path untouched. Diff adds no
address/host/user/key file names (test imports bench.sandbox_env, an existing module).

Commands run: python3 -m pytest -q tests/test_fast_gate.py (7 passed at HEAD; the new test FAILS on base
worktree f8be96de with AssertionError status 'timeout'); python3 -m pytest -q tests (664 passed at HEAD);
grid harness /tmp/opencode/grid/cases.py comparing old vs new statuses. Not run: make audit, lint.
VERDICT: land - the spoofable stderr/rc timeout classification is replaced by a CPU-consumption proof that
matches bench/grade.py on main; no wrong logic, data loss or leak found.
