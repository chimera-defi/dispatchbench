# Landing verdict 1223

main 9ccc9b17aba0; 212 lane/land branches have commits not in main (brief said 155 - stale count).
Classes: in-main 17, copy-of 29, report-only 27, superseded-by 11, held 0, LAND 7, UNSURE 121.
Merged 13 branches into lane/sweeph-dispatchbench-1223-swarm (oldest first, --no-ff, all clean, none dropped):
  real content 4: audit-dispatchbench-r3-1221c-rs (test_data), gaps-dispatchbench-t12170-rs (deadline), rv-pooltest-dispatchbench-1220-swarm (README template), rv-deps-dispatchbench-1223-swarm (uv.lock);
  report artifacts only 6: rv-hunt-20261221, rv-db-argv-guard, rv-db-ci-audit, rv-db-converge-sol, rv-db-pass-charts, rv-db-pass-page;
  duplicates/no tree change 3: audit-...-1221c-train, audit-...-1221c-swarm, gaps-...-t12170-swarm.
Checks after merges: pytest tests/test_data.py -k usd_rounding (2 passed), tests/test_deadline.py (15 passed), uv lock --check ok.
Left unmerged: UNSURE 121 - merge-tree conflicts with main (source/test overlap, needs manual resolution); report-only 27 - no source contribution; copy-of 29 - same tree as canonical branch; superseded-by 11 - changed blobs contained in a later branch; in-main 17 - merge-tree proof.
The earlier sweepland ledger worktree branches now classify report-only (they only add reports/LANDING_LEDGER_1223.tsv); that ledger was not trusted.
