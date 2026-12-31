# Fix report: ergo recompute validation

Merged lane/supply-dispatchbench-tools-ergo-recompute-py-20261230-swarm (33929b36) and
lane/rv-supply-dispatchbench-tools-ergo-recompute-py-20261230-swarm (2bc4afa2); main was already an ancestor.
The reviewed finding was already fixed in 33929b36 / rv commit 2bc4afa2 (review-fix fb6a07c3): rerun rows
missing rung, passed, or cost_usd now fail with SystemExit from _rows() before any output. Verified current
tools/ergo_recompute.py validates missing input files, required old/new row keys, previous_attempt shape and
values, duplicate rerun cells, old cell count/uniqueness, and rerun-to-old cell matching.

Test run: `uv run --frozen python -m pytest tests/test_page.py -q -p no:cacheprovider` (42 passed).
Not run: full suite via boxrun (boxrun absent on this host); tests/test_core_coverage.py not rerun here.
