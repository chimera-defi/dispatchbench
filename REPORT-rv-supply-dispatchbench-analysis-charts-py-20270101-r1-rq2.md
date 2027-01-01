# Review: branch lane/rv-supply-dispatchbench-analysis-charts-py-20270101-r1-rq2-swarm @ 353fec832be320688535ad19e59ef09a9dfac801 vs main

Asked thing done? Yes. `analysis/charts.py` cost_time_chart now labels a cut Grok lane with `passes/n finished; $ of finished calls only` (matching the existing main-lane `cut_label` and pareto_chart Grok label), and `results/report/charts/cost_time.svg` is regenerated with `grok47-high (57/59 finished; $ of finished calls only)` instead of `grok47-high (57%)`.

Broken case on base: ran cost_time_chart on dataset.view(dataset.read()) in a clean main worktree; base label was `grok47-high (97%)` (hides 2 cut calls and that $ covers finished calls only), branch label is `grok47-high (57/59 finished; $ of finished calls only)`. No new tests shipped in the diff.

PASS: `tests/test_charts.py` (whole file, 14 passed). It checks geometry/collision for charts but does not test the cut-lane label text, so the base bug was shown by the direct base-vs-branch label check above. Diff adds no address, host, user or key file to code; no check/limit/validator changed.

Report file committed; no code changes needed; full suite not run (no code commit).

VERDICT: land, correct one-line label fix matching existing cut-lane convention; commands: `uv run --frozen python -m pytest tests/test_charts.py -q -p no:cacheprovider` (14 passed), base-vs-branch cost_time_chart grok47-high label comparison AT 353fec83.
