# Review: rv-rnl-dispatchbench 1223

Range resolution note: the two tip SHAs in the brief (`7cac15f`, `410d3ee`) are not in this
worktree's object store and are not fetchable from `origin`. The matching lane content is
present on `origin/fix/render-landcheck-guards-1223`, which merges
`lane/rnl-dispatchbench-1-1223-swarm` and `lane/rnl-dispatchbench-2-1223-swarm`; I reviewed
those two lane diffs (base `fb153ea`).

## 1. rv-rnl-dispatchbench-1-1223

Diff: `analysis/landcheck.py` widens the merge-drop `SRC` filter from `tools/.*\.py` to
`tools/.*`; `tests/test_landcheck.py` adds a case where a merge drops a line from
`tools/run_codex62.sh`.

Review: `SRC` is only used by `merge_drops` (analysis/landcheck.py:114). The only non-Python
files under `tools/` are the two shell launchers, both text, so `_show_path` (`git show`) and
the `-U0` diff stay text-safe; binary paths would not produce `+` lines and are ignored.
The new test exercises exactly the previously-silent case. No defect found.

Tests: `uv run --frozen pytest -q tests/test_landcheck.py` -> 8 passed.

VERDICT: land - the merge-drop guard now covers the tools shell launchers and the new test pins it; no defect found.

Commands run:
- `git log --oneline fb153ea..origin/fix/render-landcheck-guards-1223`
- `git diff ca46e05 2e5a8d51 | git apply --check`
- `uv run --frozen pytest -q tests/test_landcheck.py`

## 2. rv-rnl-dispatchbench-2-1223

Diff: `analysis/page.py` guards three edge cases (empty L7 set in `grid`, a very slow speed
axis in `speed_cost`, a 0/0 inkling rate in `short_table`); `tests/test_page_edges.py` is new
and covers each.

Review:
- `grid`: `if hard and p == hard[0]` avoids indexing an empty list; `hard` is a sorted set,
  so the separator still appears once when non-empty.
- `speed_cost`: the step list is extended to 500 and the `next(..., fallback)` default
  `max(5, ceil((xmax-xmin)/8))` keeps the axis at <= 9 labels for any span; `math` is already
  imported and `xmax >= xmin` because `xmin` is floored and `xmax` ceiled to 5 s blocks.
- `short_table`: `finished_passes / finished if finished else 0.0` avoids ZeroDivisionError
  while leaving the normal path unchanged.

No defect found.

Tests: `uv run --frozen pytest -q tests/test_page_edges.py` -> 3 passed.
Regression: `uv run --frozen pytest -q tests/test_landcheck.py tests/test_page.py tests/test_page_edges.py` -> 47 passed.

VERDICT: land - three real render crashes on valid edge data are guarded and covered by tests; no defect found.

Commands run:
- `git diff ca46e05 afd44415 | git apply --check`
- `uv run --frozen pytest -q tests/test_page_edges.py`
- `uv run --frozen pytest -q tests/test_landcheck.py tests/test_page.py tests/test_page_edges.py`
