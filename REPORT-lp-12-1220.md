# DispatchBench read-only audit (lane lp-12-1220-cont)

Sources read: README.md, bench/run.py, bench/agentic/run.py, analysis/dataset.py.

## Architecture summary (~250 words)

DispatchBench is a routing benchmark: it compares 78 model-and-effort configs on 15 fresh Python function problems (rungs L1-L7) and 4 small repository tasks, scored by pass rate, $ per pass and median seconds. Three layers: two independent run tracks, then offline analysis that never re-calls models.

Function track (bench/run.py). A config is (vendor CLI, model, effort). bench.run sends each cell - config x problem x repeat - as a tool-free prompt and caches every call at cache/calls/<sha256>.json keyed on config, model, effort, CLI version, flags, prompt, problem and repeat, so cached successes never re-call a model; infrastructure failures get one retry, quota stops halt the lane, and budget guards (Claude $8 measured, others list-price) stop spend. Secrets are scrubbed before any write, results rows are append-only and refuse rewrites, and grading (bench.grade_all) is separate so lanes never compete with timed test runs.

Agentic track (bench/agentic/run.py). Each config edits a copied task repo with tools on under matched per-CLI flags; hidden tests are copied in only after the agent exits. Visible pytest runs in the worktree; the hidden suite runs in a clean temp dir with expected ids pinned against the reference; task complete = hidden green AND the run's own visible suite green AND no tampering. Patches are captured via bare-git diff; export dedupes to results/*.jsonl.

Analysis (analysis/dataset.py). results/*.jsonl becomes results/dataset.json: one tidy row per (config, set), sets mutually exclusive. Charts read only dataset.json plus analysis/configs.py; metrics live in summarize/stats; need() assertions fail if template wording drifts from the data; make report rebuilds from cache with no model calls.

## One concrete risk

Cut calls change the denominator. Output-cap and harness wall-limit stops are excluded ("finished calls only") from pass rates and $ per pass, and the cuts concentrate on the hardest cells (27 of 30 on rungs L5-L7), so a cut lane's rate and price are computed over an easier, cheaper subset while latency and total spend still count every graded call. Cross-config picks ("never missed", cheapest per pass) therefore mix finished-only denominators with lanes that finished everything - README.md itself warns this is not like-for-like, and dataset.py's FINISHED_ONLY label makes it structural rather than incidental: dataset._row counts passes over finished rows only while spend sums every known row.
