# Independent review: 61e7930bd4..b0dd3eb47e (branch lane/rv-sec-dispatchbench-t010117-swarm)
Reviewed head b0dd3eb4; fix commit 26f868b7. Asked thing done: yes (explorer colour injection closed; batch runner env scrubbed and confined; grader confined), with two real defects fixed here.

Defects fixed (26f868b7):
- bench/grade.py used `--unshare-cgroup`, so real bwrap aborted on this kernel with "Cannot create new cgroup namespace because the kernel does not support it". Changed to `--unshare-cgroup-try` (no /sys or /proc was mounted, so this namespace gave no isolation).
- Grader did not unshare the PID namespace and mounted no /proc; on this host the sandbox's own worker/candidate subprocess.Popen hung (real bwrap: run_sandbox returned timeout). Added `--unshare-pid --proc /proc`, giving an isolated proc and preventing candidate signals to host PIDs. Updated the two PID-based tests in tests/test_grade_sandbox.py to check the child command-line token with pgrep; updated GRADER_SHA in bench/grade_all.py.
No new addresses, hosts, users or key files.

Commands and results:
- Host has no bwrap/boxrun. Extracted Debian bubblewrap 0.12 to /tmp/bwrap-real; ran:
  PATH=/tmp/bwrap-real/usr/bin:$PATH uv run --frozen python -m pytest tests/test_grade_sandbox.py tests/test_batch_exec_forgery.py tests/test_fast_gate.py tests/test_grade_pipeline.py tests/test_grader.py tests/test_inkling_grade.py -q -p no:cacheprovider
  -> 126 passed. PASS claims: test_grade_sandbox.py checks run_sandbox isolation/outcomes/scrub/process cleanup (not host signal isolation before fix, not all Python versions); test_batch_exec_forgery.py checks result transport/cleanup (not filesystem confinement directly); test_fast_gate.py checks visible batch cleanup (not network); test_grade_pipeline/test_grader/test_inkling_grade check grade cache/pipeline (not bwrap).
- node tests/pareto_runtime.cjs < /dev/null -> 340 scenarios pass, including effort injection -> var(--data-other); pytest tests/test_runtime.py::test_explorer_all_sets_views_prices_and_widths -> 1 passed.
- Broken-case on base 61e7930: new pareto_runtime.cjs fails with actual `var(--data-effort-x"><image href="missing" onerror="alert(1)">)`; base batch_exec returned host `/etc/passwd` contents and secret env while new returns FileNotFoundError/None.
- Did not run: full suite via boxrun (boxrun not installed on this host); full tests/test_runtime.py (only Chrome test fails, excluded by CI); make audit.

VERDICT: land, defects fixed and targeted tests pass.
