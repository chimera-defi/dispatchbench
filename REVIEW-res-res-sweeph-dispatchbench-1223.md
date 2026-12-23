# Independent review: fb153ea9d2..HEAD (lane/res-res-sweeph-dispatchbench-1223-swarm)

Scope: commits fb153ea9d2..HEAD (33 commits, single-parent chain) on lane/res-res-sweeph-dispatchbench-1223-swarm;
net diff fb153ea9d2..HEAD = 13 files, +455/-0, purely additive.

## Net diff contents
- bench/deadline.py:50 `or not isinstance(wall, (int, float)) or isinstance(wall, bool)` in targets() (via merge of lane/gaps-dispatchbench-t12170-rs).
- tests/test_data.py: new test_usd_rounding_to_one_keeps_two_decimals with asserts identical to the adjacent main test test_usd_rounding_up_to_one_dollar_keeps_two_decimals (via merge of lane/audit-dispatchbench-r3-1221c-rs).
- README.md + docs/readme.tmpl.md: duplicate `python3 tools/price_speed.py > docs/PRICE_SPEED.md` before `make report` (via merge of lane/rv-pooltest-dispatchbench-1220-swarm).
- uv.lock: no net delta vs fb153ea9d2 or main (pygments 2.21.1 already at base).
- Report artifacts only: REPORT-db-ci-audit-1222.md, REPORT-rv-db-argv-guard-1222.md, REPORT-rv-db-pass-charts-1222-again.md, REPORT-rv-deps-dispatchbench-1223.md, REVIEW-db-pass-page-1222-again.md, REVIEW-rv-hunt-dispatchbench-20261221.md, REVIEW.md, reports/LANDING_LEDGER_1223.tsv, reports/LANDING_VERDICT_1223.md.

## Checks run (all green)
- uv run python -m pytest -q tests/test_data.py tests/test_deadline.py tests/test_deadline_bugs.py -> 59 passed, 1 skipped.
- uv run python -m pytest -q tests/test_data.py -k usd_rounding -> 2 passed.
- uv run python -m pytest -q tests/test_deadline.py -> 16 passed.
- uv run python -m pytest -q tests/test_docs.py -> 7 passed.
- make audit -> contrast ok, "audit: OK, every committed number matches the data" (25 generated files).
- uv lock --check -> exit 0, lock consistent.

## Findings
- bench/deadline.py guard is correct (bool excluded before int-subclass use, non-numbers short-circuit before `wall <= 0`) but redundant: _finite_seconds already returns False for bool/non-(int,float) and guards `wall <= 0`. Defense in depth matching the main-side guard style; no wrong logic, no behavior change on any input I could construct (old and new skip the same rows).
- tests/test_data.py duplicate test: same body as the test directly above it; harmless, both pass. Extra test kept per brief (skip extra tests).
- README/docs duplicate price_speed invocation: idempotent, harmless duplication; main already rebuilds docs/PRICE_SPEED.md in the same reproduce block after `make report`.
- Intermediate churn in-range (937c823 deleted ~5.5k lines incl. tests/analysis files, POOLTEST.md added then removed by 23e575a, af575e1 downgraded uv.lock pygments 2.21.1->2.21.0) is fully restored by later commits; net diff has 0 deletions, no file net-removed vs fb153ea9d2, POOLTEST.md absent exactly as on main.
- No secrets/leaks in the diff (only public package hashes/URLs, branch names, shas).
- Ledger shas (reports/LANDING_LEDGER_1223.tsv column 2) are not resolvable in this fresh worktree (branch tips not reachable/refs absent), so per-row sha verification was not possible here; the merged content itself was verified through the net diff and per-merge diffs.

## main already has the same change another way?
- uv.lock pygments 2.21.0->2.21.1: main already has it via 4ecb56c "build: refresh pygments 2.21.0 to 2.21.1 in uv.lock" (ancestor of fb153ea9d2, on main); merging lane/rv-deps-dispatchbench-1223-swarm content adds no uv.lock delta (HEAD uv.lock == main uv.lock byte-identical).
- README reproduce rebuild of docs/PRICE_SPEED.md: main already invokes `python3 tools/price_speed.py > docs/PRICE_SPEED.md` after `make report` (fb153ea9d2 README.md:70); the branch's before-`make report` line is a redundant duplicate.
- usd-rounding coverage: main's test_usd_rounding_up_to_one_dollar_keeps_two_decimals (tests/test_data.py:372) asserts the identical values; the branch's test_usd_rounding_to_one_keeps_two_decimals is an exact duplicate under another name.
- lane/rv-hunt binary-read fix (bench/agentic/run.py read_regular(path, binary=True)) reviewed in REVIEW-rv-hunt-dispatchbench-20261221.md is already on main another way (main bench/agentic/run.py:432); merging that lane adds only its report file.
- bench/deadline.py wall-type guard: NOT on main another way (git grep main empty; main relies on _finite_seconds alone). It is the branch's only novel code change, and it is correct/redundant-safe.

## Merge safety vs main (main = 16c7b8e)
- git merge-tree --write-tree main HEAD exits 0, clean, no conflicts.
- Merged tree vs main differs by exactly the branch's 13 files (+455/-0); vs HEAD it adds only main's post-base work (analysis/landcheck.py, analysis/page.py, tests/test_landcheck.py, tests/test_page_edges.py from PR #148 / rnl merges).
- git log fb153ea9d2..main -- <all 13 branch files> is empty: main has not touched any branch file since the base, so merging removes or reverts nothing already on main.

VERDICT: land - net diff is additive and green (guard correct though redundant, duplicate test and duplicate docs line harmless, uv.lock/reports no-op or report-only), no wrong logic, no data loss, no leaks, merge into main is clean and reverts nothing.

Commands ran: git log/diff fb153ea9d2..HEAD; git diff --stat fb153ea9d2..HEAD; per-merge diffs 40edd72/9e561e7/2d7b9e5/f59e86b/edf53cd/7027961/d37a022 ^..commit; git diff main HEAD --stat; git merge-tree --write-tree main HEAD; git log fb153ea9d2..main -- <branch files>; uv run python -m pytest -q tests/test_data.py tests/test_deadline.py tests/test_deadline_bugs.py; uv run python -m pytest -q tests/test_data.py -k usd_rounding; uv run python -m pytest -q tests/test_deadline.py; uv run python -m pytest -q tests/test_docs.py; make audit; uv lock --check.
