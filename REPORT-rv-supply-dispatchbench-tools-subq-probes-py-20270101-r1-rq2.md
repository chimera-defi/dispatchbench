Review of branch lane/rv-supply-dispatchbench-tools-subq-probes-py-20270101-r1-rq2-swarm at 52809ee94fc11bca8e0ece27ea2af2a92581eec5 against main (0ffb9e3c).

Asked thing done: yes. The diff combines the r1 malformed-input/answer-key hardening (rows, spent, grade, haiku, append_row, cell) with the 20270101 prompt-budget fix that orders bench/run.py and PLAN.md first in the A prompt so deviation 40 survives truncation. Both new tests fail on base 0ffb9e3c (prompt-budget test shows "40. SubQ Savant" missing from A; malformed-inputs test shows uncaught UnicodeDecodeError) and pass on the branch.

Tests run whole (all pass): tests/test_core_coverage.py (25), tests/test_edge_cases.py (108), tests/test_jsonl_unicode_separators.py (1), tests/test_run_scrub.py (47), tests/test_security_env.py (46). None unrun. Full suite not run (no code committed).

Changed validators old vs new on same generated grid:
- rows: valid unchanged; non-object JSON now SystemExit "expected a JSON object" instead of accepted; deep nesting RecursionError now SystemExit; bad UTF-8 UnicodeDecodeError now SystemExit "cannot read"; bad JSON unchanged.
- spent: valid unchanged; non-object row now SystemExit instead of silently counted 0; deep nesting, bad cost_usd, nested previous_attempt bad cost, bad UTF-8 now SystemExit instead of uncaught exceptions.
- grade M key: valid unchanged; a_eth zero/string, missing gross_profit_eth now SystemExit instead of ZeroDivisionError/TypeError/KeyError; nan/inf/bool key values now SystemExit malformed instead of silently grading wrong. Deep-brace answer unchanged (no_answer).

No addresses, hosts, users or key files added to code. No real defect found; no code fix needed.

VERDICT: land — branch implements both requested fixes cleanly, all tool test files pass, new tests fail on base. Commands: git diff main...52809ee9; uv run --frozen python -m pytest tests/test_core_coverage.py -q; same for test_edge_cases.py, test_jsonl_unicode_separators.py, test_run_scrub.py, test_security_env.py; pytest new tests in /tmp/base worktree; /tmp/compare.py old-vs-new validator grid.
