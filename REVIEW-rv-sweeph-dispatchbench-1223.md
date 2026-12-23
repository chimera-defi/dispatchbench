# Review: 9ccc9b17ab..HEAD (lane/rv-sweeph-dispatchbench-1223-swarm, adversarial)

VERDICT: land — the only real defect was a stale-base merge artifact (a duplicated reproduce step), now fixed; all real code/data changes pass their tests and the audit.

Reviewed the frozen diff at `de8286ed` (9ccc9b17ab..de8286ed), then committed the one fix as `d1dbef19`.

## Findings

1. `docs/readme.tmpl.md:69` / `README.md:69` (FIXED in d1dbef19) — stale-base damage from the
   `rv-pooltest-dispatchbench-1220-swarm` merge (`7cc18b44`). Main had already moved
   `python3 tools/price_speed.py > docs/PRICE_SPEED.md` to *after* `make report` (commit
   `40871a0b`); the older branch still carried it *before*, and the merge kept both, so the
   reproduce steps ran the command twice. Removed the pre-`make report` copy in the template
   and regenerated `README.md` with `python3 -m analysis.report`; the two files now match the
   base revision byte-for-byte and `make audit` is clean. Not a runtime bug, but a genuine
   wrong-content merge result, not style.

2. `reports/LANDING_VERDICT_1223.md:5` — report claims the 13 branches were merged with
   `--no-ff`, but each "Merge branch ..." commit is single-parent (e.g. `fefbbec4` and
   `7cc18b44` have exactly one `parent`), i.e. squash-style commits. The branch content is
   present and nothing was dropped, so this is a non-blocking factual inaccuracy in the report,
   not a code defect. Left as-is.

3. `bench/deadline.py:50` — the added
   `not isinstance(wall, (int, float)) or isinstance(wall, bool)` guard is redundant:
   `_finite_seconds` (`bench/deadline.py:19`) already rejects bool and non-numeric values, and
   for every accepted type the outcome is identical. No behavior change, no defect.

4. `tests/test_data.py:377` — new `test_usd_rounding_to_one_keeps_two_decimals` is correct:
   `analysis/dataset.py:271` rounds 0.999 to `Decimal("1.0")`, giving `$1.00` without `tick`
   and `$1` with it. Passes.

5. `uv.lock:58` — pygments 2.21.0 -> 2.21.1 is a genuine refresh, not a hand edit: the wheel
   sha256 `25abec17…`, size 1256096, and sdist sha256 `53c6f74d…`, size 5025033 match the live
   PyPI JSON for 2.21.1 exactly, and `uv lock --check` is clean. The `pytest==9.0.3` pin is
   unchanged and allows `pygments>=2.7.2`.

6. No silent deletions: `git diff --diff-filter=D` over the range is empty and the only removed
   lines are the 3 replaced pygments lock lines. `main` (9ccc9b17ab) is an ancestor of HEAD, so
   no main-side work is missing or reverted.

## Commands run

- `git log --oneline -10`, `git status`, `git diff --stat 9ccc9b17ab..HEAD`, `git diff 9ccc9b17ab..HEAD`
- `git branch -a`, `git merge-base HEAD main`, `git cat-file -p` on the merge commits (single parent)
- `git diff 9ccc9b17ab..HEAD --numstat` and `--diff-filter=D --name-only`
- `uv lock --check`
- `uv run python -m pytest -q tests/test_deadline.py` (15 passed)
- `uv run python -m pytest -q tests/test_data.py` (39 passed)
- `uv run python -m pytest -q tests/test_docs.py` (7 passed)
- `make audit` (contrast OK; `audit: OK, every committed number matches the data`)
- `python3 -c "urllib.request … https://pypi.org/pypi/pygments/2.21.1/json"` hash/size check
- after the fix: `uv run python -m analysis.report`, `git diff -- README.md docs/readme.tmpl.md`, `make audit`
