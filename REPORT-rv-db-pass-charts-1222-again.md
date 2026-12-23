# Review: b2a6eaa470..HEAD (lane rv-db-pass-charts-1222-again)

## Scope

Reviewed `analysis/charts.py`, the regenerated chart SVGs (`pareto.svg`, `heatmap.svg`, `pass_by_rung.svg`) and the added chart-geometry tests in `tests/test_charts.py`.

## What the diff does

- `pareto_chart`: drops the unused README-hero mode, starts the pass-rate axis at 50% so CI bars whose 95% lower bound is below 60% are no longer pinned at the old baseline, and keeps Grok on the main plot.
- `nearest_free_spot`: adds an in-bounds fallback so labels are not silently dropped when no collision-free slot exists. (A stale earlier definition remains at `analysis/charts.py:120` but is shadowed by the later definition at line 156; no behavioral effect.)
- `rung_chart`: widens the viewBox from 742 to 782 so the rotated problem labels on the rightmost rung stay inside it.
- `heatmap`: wraps and relocates the caption beside the title, widens the viewBox for the last rotated column header, and shifts the viewBox up 12 px so the longest header is not clipped.
- Tests cover label/viewBox bounds and collisions, CI baseline clamping, zero-width bars, XML escaping of explorer names, and rotated header/caption geometry.

## Verification

- Chart SVGs parse as XML; every generated chart matches the committed `results/report/charts/*.svg` byte-for-byte via `charts.build()`.
- All tests in `tests/test_charts.py` and `tests/test_page.py` pass (42 passed).
- `python -m analysis.audit` passes: all 25 generated files match the data.
- No wrong logic, data loss, or secret/data leaks found in the range. No code fixes were needed.

## Commands run

- `git diff b2a6eaa470..HEAD -- analysis/charts.py tests/test_charts.py`
- `uv run pytest -q tests/test_charts.py`
- `uv run pytest -q tests/test_page.py tests/test_charts.py`
- `uv run pytest -q tests/test_data.py tests/test_labels.py`
- `uv run python -m analysis.audit`
- `uv run python` script comparing `charts.build()` to committed SVGs and parsing every generated chart

VERDICT: land — chart geometry fixes are correct, generated SVGs match the code, and chart tests plus audit pass.
