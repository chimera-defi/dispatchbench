# results/ index

For anyone looking for a run's rows or wondering what a file is. Every file is listed once below, with its row count.

- The table is generated from the files themselves by `make report`; `make audit` fails if a file has no line here or a count is off.
- To add a file: land it, add its note to `NOTES` in `analysis/docs_index.py`, register its configs in `analysis/configs.py`, run `make report`.
- Raw call transcripts live in `cache/` and are not indexed per file; [docs/RAW_RUNS.md](../docs/RAW_RUNS.md) hashes them by folder.

## Index

<!-- generated:index begin (python3 -m analysis.docs_index; do not edit) -->
Rows = non-empty lines, as in [docs/RAW_RUNS.md](../docs/RAW_RUNS.md), which adds the hashes. Configs = distinct `config` values. Dates = first and last `ts` in the file. Some appendix files repeat rows of another (see their notes), so the total counts stored lines, not calls. Dataset source = the source id in `analysis/configs.py` SOURCES; blank means the file is read directly by the code named in the last column.

### Row files (54 files, 7822 rows)

| File | Rows | Configs | Dates | Dataset source | What | Made by | Read by |
|---|---:|---:|---|---|---|---|---|
| `reruns/2026-12-03/ergo-caprerun-function.jsonl` | 10 | 1 | 2026-12-02 |  | Ergo's cut cells rerun at the larger output cap (PLAN.md deviation 38) | `bench/run.py` (`call_bedrock`) | dataset, tools/price_speed.py, tools/ergo_recompute.py |
| `reruns/2026-12-03/inkling-colab-l4-64k-function.jsonl` | 15 | 1 | 2026-12-02 to 2026-12-03 |  | Inkling on the Colab L4 rerun at the larger cap (PLAN.md deviation 38) | `results/inkling/colab_gen.py` + `tools/inkling_grade.py` | summarize, dataset, tools/price_speed.py |
| `reruns/2026-12-03/review-ergo.jsonl` | 12 |  |  |  | Reviewer track: Ergo read graded answers once and said pass or fail (PLAN.md deviation 38); no cost field | `tools/review_track.py` | dataset (facts review_track, p06_ref_note), tools/price_speed.py |
| `reruns/2026-12-03/review-inkling.jsonl` | 12 |  |  |  | Reviewer track: the same answers read by Inkling | `tools/review_track.py` | dataset, tools/price_speed.py |
| `results/2026-10-22-pilot-agentic.jsonl` | 6 |  | 2026-10-22 | pilot-agentic | Pilot repo task with builder and reviewer pipelines | pilot runner (not kept) | report appendix |
| `results/2026-10-22-pilot.jsonl` | 205 | 18 | 2026-10-22 | pilot | Pilot function problems | pilot runner (not kept) | report appendix |
| `results/2026-10-22b-agentic.jsonl` | 84 | 7 | 2026-10-22 to 2026-10-24 | agentic | Repo tasks, first run | `bench/agentic/run.py` | summarize |
| `results/2026-10-22b-function.jsonl` | 1261 | 17 | 2026-10-22 to 2026-10-24 | main | Function track for the Claude and Codex configs: phases main, exploratory, escalation, fastmode, hard, calibration, warmup | `bench/run.py` | summarize |
| `results/2026-10-22b-trim.jsonl` | 69 | 13 | 2026-10-22 | trim | Codex harness trim probe | [bench/trim_probe.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/trim_probe.py) | summarize |
| `results/2026-10-25-isolated-agentic.jsonl` | 48 | 4 | 2026-10-25 |  | Clean-home rerun of the Codex repo tasks: the headline repo-task rows (patches in `cache/isolated/agentic_patches/`) | [bench/isolated.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/isolated.py) | summarize, dataset |
| `results/2026-10-26-grok-function.jsonl` | 87 | 4 | 2026-10-26 | main | Grok function track, first staged run | retired Grok caller (docs/SETUP.md) | summarize, grok |
| `results/2026-10-27-grok-agentic.jsonl` | 16 | 2 | 2026-10-27 | grok-repo | Grok repo tasks (patches in `cache/agentic_patches/`) | retired Grok caller | grok |
| `results/2026-10-28-devin-function.jsonl` | 12 | 1 | 2026-10-28 | main | Devin swe-1-6-slow on the Free tier, one repeat, no dollars | retired Devin caller | summarize |
| `results/2026-10-28-grok-spectrum-function.jsonl` | 114 | 3 | 2026-10-27 to 2026-10-28 | main | Grok function track, full spectrum | retired Grok caller | summarize, grok |
| `results/2026-10-28-t1-hidden-v2-regrade.jsonl` | 37 | 9 |  |  | Every stored t1_discount patch regraded against the stricter hidden suite; no model calls | [bench/regrade_t1.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/regrade_t1.py) | dataset (facts t1v2_*, table t1_regrade) |
| `results/2026-10-28-terra-function.jsonl` | 144 | 4 | 2026-10-27 to 2026-10-28 | main | gpt-5.6-terra and gpt-6.1-terra function track at low and high, standard tier (most rows are gpt-6.1-terra) | `bench/run.py` | summarize |
| `results/2026-11-01-hetzner-function.jsonl` | 24 | 2 | 2026-11-01 | main | Hetzner gateway streaming calibration, two Qwen configs, one repeat; free experimental tier with no list price | retired Hetzner caller | summarize |
| `results/2026-11-02-terra-followup-function.jsonl` | 90 | 3 | 2026-11-02 |  | gpt-6.1-terra follow-up at standard tier: L7 repeats and extra p04 repeats (PLAN.md deviation 26) | `bench/run.py` | terra_priority; summarize takes the terra61 L7 rows into the L7 set, the p04 repeats stay in the appendix |
| `results/2026-11-02-terra-followup-repo.jsonl` | 40 | 2 | 2026-11-02 | repo-later | gpt-6.1-terra and sol61-high repo tasks, follow-up (PLAN.md deviation 26) | `bench/agentic/run.py` | terra_priority |
| `results/2026-11-02-terra-l7-fast-function.jsonl` | 15 | 1 | 2026-11-02 | main | gpt-6.1-terra at priority tier on L7 (PLAN.md deviation 27) | `bench/run.py` | summarize, terra_priority |
| `results/2026-11-02-terra-noise-function.jsonl` | 240 | 2 | 2026-11-02 |  | Noise check for the Terra priority comparison (PLAN.md deviation 25); pooled in the Terra noise check only | `bench/run.py` | terra_priority, dataset (spend) |
| `results/2026-11-02-terra-priority-function.jsonl` | 120 | 2 | 2026-11-02 | main | gpt-6.1-terra at priority tier, main ladder (PLAN.md deviation 25); these rows are on the page's main ladder | `bench/run.py` | summarize, terra_priority |
| `results/2026-11-02-terra-priority-repo.jsonl` | 60 | 3 | 2026-11-02 | repo-later | Repo tasks at priority tier (PLAN.md deviation 25) | `bench/agentic/run.py` | terra_priority |
| `results/2026-11-22-inkling-function.jsonl` | 15 | 1 | 2026-11-22 | main | Inkling 2 Mini on a local CPU (llama.cpp), one repeat: the primary Inkling result; latency is not comparable with API lanes | `results/inkling/runner.py` + `bench/inkling_export.py` | summarize |
| `results/2026-11-22-inkling-retry-function.jsonl` | 11 | 3 | 2026-11-22 | main | Inkling 2 Mini retry stages on the tasks cut at the first cap; secondary, not one configuration's score | `results/inkling/runner.py` + `bench/inkling_export.py` | summarize |
| `results/2026-11-25-agy-function.jsonl` | 355 | 9 | 2026-11-25 | main | Antigravity CLI rounds 1 and 2 on the main ladder: Gemini 4 Hydrogen, Neon, Flash, and the Claude and GPT-OSS models agy serves; tokens, no dollars (PLAN.md deviations 29 to 31) | `bench/run.py` (`call_agy`) + `bench.grade_all` | summarize, agy_slice |
| `results/2026-11-25-devin-flash-function.jsonl` | 60 | 1 | 2026-11-25 | main | Devin swe-2-flash-medium on the Free tier (PLAN.md deviation 28) | retired Devin caller | summarize |
| `results/2026-11-25-inkling-colab-l4-function.jsonl` | 15 | 1 | 2026-11-25 | main | Inkling 2 Mini on a Colab L4 GPU, one repeat; cost estimated from compute units | `results/inkling/runner_colab_l4.py` + `bench.inkling_export --colab` | summarize |
| `results/2026-11-26-agy-hard-function.jsonl` | 19 | 2 | 2026-11-26 | main | Antigravity CLI on L7, round 3 (PLAN.md deviation 32) | `bench/run.py` | summarize, agy_slice |
| `results/2026-11-26-gemini-r3-function.jsonl` | 113 | 3 | 2026-11-26 | main | Antigravity CLI round 3 top-ups on the main ladder (PLAN.md deviation 32) | `bench/run.py` | summarize, agy_slice |
| `results/2026-11-26-neon-function.jsonl` | 72 | 6 | 2026-11-26 | main | Gemini 4 Neon low and Argon on the main ladder (PLAN.md deviation 31) | `bench/run.py` | summarize, agy_slice |
| `results/2026-12-02-astra-function.jsonl` | 150 | 2 | 2026-12-02 | astra-neon | gpt-6-astra at low and high, priority tier (PLAN.md deviation 34): side comparison, off the Winner and frontier charts | `bench/run.py` | astra_neon |
| `results/2026-12-02-bedrock-open-function.jsonl` | 60 | 5 | 2026-12-02 | main | Five open-weights models on Bedrock, main ladder, one repeat (PLAN.md deviation 37) | `bench/run.py` (`call_bedrock`) | summarize, tools/price_speed.py |
| `results/2026-12-02-bedrock-open-hard-function.jsonl` | 15 | 5 | 2026-12-02 | main | The same five models on L7 | `bench/run.py` (`call_bedrock`) | summarize, tools/price_speed.py |
| `results/2026-12-02-codex62-function.jsonl` | 299 | 6 | 2026-12-02 | main | GPT-6.2 Sol and Astra at high, xhigh and ultra, priority tier, main ladder (PLAN.md deviation 35) | `tools/run_codex62.sh` | summarize, codex62 |
| `results/2026-12-02-codex62-hard-function.jsonl` | 89 | 6 | 2026-12-02 | main | The same six configs on L7 | `tools/run_codex62.sh` | summarize, codex62 |
| `results/2026-12-02-ergo-function.jsonl` | 61 | 1 | 2026-12-02 | main | Amazon Ergo-1.0 on Bedrock, main ladder (PLAN.md deviation 33) | `bench/run.py` (`call_bedrock`) | summarize, tools/price_speed.py |
| `results/2026-12-02-ergo-hard-function.jsonl` | 15 | 1 | 2026-12-02 | main | Ergo-1.0 on L7 | `bench/run.py` (`call_bedrock`) | summarize, tools/price_speed.py |
| `results/2026-12-02-neon-hard-function.jsonl` | 41 | 3 | 2026-12-02 | main | Gemini 4 Neon on L7, round 4 | `bench/run.py` | summarize, agy_slice |
| `results/2026-12-02-opus-function.jsonl` | 45 | 1 | 2026-12-02 | price-speed | Claude Opus 5.5 at medium (PLAN.md deviation 36): side comparison | `bench/run.py` | tools/price_speed.py |
| `results/2026-12-03-subq-function.jsonl` | 15 | 1 | 2026-12-03 | main | SubQ Savant 1.4, all function problems, one pass (PLAN.md deviation 40) | `bench/run.py` (`call_subq_stream`) | summarize, tools/price_speed.py |
| `results/2026-12-03-subq-probes.jsonl` | 10 |  | 2026-12-03 |  | SubQ strengths probes and one Ergo math probe (PLAN.md deviation 41); written up in docs/SUBQ_PROBES.md | `tools/subq_probes.py` | dataset (spend only) |
| `results/2026-12-12-astra63-function.jsonl` | 150 | 2 | 2026-12-12 | main | GPT-6.3 Astra at medium and high, priority tier, main ladder and L7, 5 repeats (PLAN.md deviation 53) | `bench/run.py` | summarize |
| `results/2026-12-12-astra63-std-function.jsonl` | 30 | 2 | 2026-12-12 | main | The same two efforts on the standard tier, 1 repeat, for the fast-mode comparison | `bench/run.py` | summarize |
| `results/2026-12-14-astra63-deadline-function.jsonl` | 90 | 6 | 2026-12-14 | deadline | GPT-6.3 Astra with a verbal deadline, one pass per effort plus high on priority (PLAN.md deviation 54) | `bench/deadline.py` via `bench/run.py` | dataset |
| `results/appendix/codex_harness.jsonl` | 138 | 3 | 2026-10-24 | harness-bias | Codex-designed harness runs, both families | [bench/codex_harness.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/codex_harness.py) | harness_bias |
| `results/appendix/harness_bias.jsonl` | 240 | 2 | 2026-10-24 | harness-bias | Harness-bias cells; repeats part of `codex_harness.jsonl`, counted once in spend | [bench/codex_harness.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/codex_harness.py) | harness_bias |
| `results/appendix/isolation/function.jsonl` | 935 | 13 | 2026-10-25 |  | Clean-home reruns of function cells (holds the rows of `main.jsonl` and `hard.jsonl`) | [bench/isolated.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/isolated.py) | dataset (isolation comparison, spend) |
| `results/appendix/isolation/hard.jsonl` | 15 | 1 | 2026-10-25 |  | Clean-home L7 cells | [bench/isolated.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/isolated.py) | dataset |
| `results/appendix/isolation/harness_bias.jsonl` | 60 | 1 | 2026-10-25 |  | Clean-home harness-bias cells | [bench/isolated.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/isolated.py) | dataset |
| `results/appendix/isolation/main.jsonl` | 60 | 1 | 2026-10-25 |  | Clean-home main-ladder cells | [bench/isolated.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/isolated.py) | dataset |
| `results/appendix/isolation/rescue.jsonl` | 258 | 8 |  |  | Clean-home rescue cells | [bench/isolated.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/isolated.py) | dataset |
| `results/appendix/luna_rescue.jsonl` | 525 | 15 |  | rescue | Rescue pipeline arms on the hard problems luna missed | appendix arm runners (B to E in tools/codex_prune/; F and G removed, see PLAN.md) | luna_rescue |
| `results/quality.jsonl` | 1140 | 16 |  |  | Code-quality measurements of passing solutions, scored once | [bench/quality/](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/quality/run.py) (removed; PLAN.md deviation 17) | dataset (quality table) |

### Other files and folders (30)

| Path | Size | What | Made by | Read by |
|---|---|---|---|---|
| `reruns/2026-12-03/ergo-corrected.json` |  | Ergo figures recomputed after the cap rerun | `tools/ergo_recompute.py` | dataset |
| `reruns/2026-12-03/inkling-logs/` | 7 files | Server and generation logs of that Inkling rerun | the rerun session | humans |
| `reruns/2026-12-03/inkling-replies/` | 15 files | Raw replies of that Inkling rerun | `results/inkling/colab_gen.py` | tools/inkling_grade.py |
| `reruns/2026-12-03/review-ergo/` | 12 files | Ergo's reply to each review item | `tools/review_track.py` | humans |
| `reruns/2026-12-03/review-inkling/` | 12 files | Inkling's reply to each review item | `tools/review_track.py` | humans |
| `reruns/2026-12-03/review-key.json` |  | Truth for the review set | `tools/review_track.py` | tools/review_track.py |
| `reruns/2026-12-03/review-set.json` |  | The graded answers shown to both reviewers | `tools/review_track.py` | tools/review_track.py |
| `results/2026-11-01-hetzner-notes.json` |  | Operator-supplied gateway observation and service note; the first non-streaming attempt is not in the cache | operator run note | dataset (sourced prose) |
| `results/2026-11-25-agy-quota.json` |  | Google AI Pro quota readings and plan price for round 1 | operator readings | dataset (agy facts), tools/price_speed.py |
| `results/2026-11-26-agy-quota-r3.json` |  | Quota readings for round 3 | operator readings | dataset (agy facts), tools/price_speed.py |
| `results/2026-11-26-agy-quota.json` |  | Quota readings for round 2 | operator readings | humans; a record, no code reads it |
| `results/2026-12-02-agy-quota-astra-neon.json` |  | Quota readings for the Astra vs Neon run | operator readings | astra_neon, dataset |
| `results/2026-12-02-codex62-quota.json` |  | Codex weekly quota readings around the GPT-6.2 run | `tools/codex_limits.py` | codex62, dataset, tools/price_speed.py |
| `results/agentic_tests.json` |  | Transcript metrics kept from the first repo-task runs | agentic export (removed) | dataset, rawindex |
| `results/annotations.json` |  | Hand notes attached to dataset rows; empty today | hand-kept | dataset |
| `results/appendix/blind_readability.json` |  | Blind readability grades | blind grading session | dataset |
| `results/appendix/harness_bias.md` |  | Readable result of the harness-bias run | the harness-bias session | humans; dataset quotes its source line |
| `results/dataset.json` |  | The one file every renderer reads: rows (config x set, with the pass rule), facts, tables, generated_from (jsonl + sha256). Generated | analysis.dataset (`make report`) | charts, report, page, grok, raw_runs, audit |
| `results/devin/` | 12 files | Three real-task receipts for the Devin access check (diffs, outputs, times) | by hand from the run | humans; not on the page |
| `results/devin-2-1.md` |  | Devin access map and comparison table | by hand from the run | humans; not on the page |
| `results/inkling/` | 64 files | Inkling runners, settings sources (`SETTINGS_NOTES.md`), tuning log, the p01 attempt-1 record and raw model outputs (`raw-*`, `colab-l4/`) | the Inkling sessions | bench/inkling_export.py, tools/inkling_grade.py |
| `results/inkling-mini.md` |  | Readable Inkling results: aggregate, per-task time, tokens per second, memory, load | `bench/inkling_export.py` | humans |
| `results/manifest.json` |  | Run provenance: model IDs, CLI versions, harness flags, input hashes. Generated | analysis.summarize (`make report`) | audit |
| `results/prices.json` |  | List prices per model with source URL and read date, and the fast-mode multiplier | hand-kept | summarize, dataset, tools/price_speed.py |
| `results/quality_meta.json` |  | Tool versions and host for the quality run | the same quality step | dataset |
| `results/report/` | 18 files | Generated report, do not edit: `page.html`, `ergo.html`, `og.png`, `tables.md`, `facts_used.json`, `luna_rescue.md`, `terra_priority.md`, `agy_slice.md` and `charts/*.svg` | `make report` | readers, audit |
| `results/research/` | 2 files | Two independent reviews of the bench and page: `review-sol61/REVIEW.md`, `review-astra/REVIEW.md` | reviewer sessions | humans |
| `results/review-astra/` | 1 files | `probe.json`, output of the second review's probe | [bench/review_probe.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/review_probe.py) | research/review-astra/REVIEW.md |
| `results/review-sol61/` | 4 files | First review's offline probe (`probe.py`), its outputs and `receipt.json` (historical hashes; it still names the old root path REVIEW.md and a bundle removed on 2026-10-28) | the reviewer; no model calls | research/review-sol61/REVIEW.md |
| `results/solutions/` | 1209 files | Graded answers kept on disk, one folder per problem with an index | [analysis/export_solutions.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/analysis/export_solutions.py) (removed) | humans, raw_runs |
<!-- generated:index end -->

## Notes the table does not carry

<details><summary>History and proposed moves</summary>

- `summary.json` is gone: the summary is computed in memory and folded into `dataset.json`.
- `review-sol61/review.bundle` was removed from the tree on 2026-10-28 because it contains a local home path and needs a parent commit outside public history, so it cannot be imported. Older commits still contain it; read `research/review-sol61/REVIEW.md` instead.
- Both reviews were root `REVIEW.md` files; they moved to `research/<branch>/` to avoid the name clash.
- The `codex-own-harness` branch is merged (via fairness-qa): its rows are `appendix/harness_bias.jsonl` and `appendix/codex_harness.jsonl`.
- No SWE-2.1 rows exist: the Free plan refuses that model, so the Devin rows are swe-1-6-slow and swe-2-flash-medium (PLAN.md deviation 28).
- The Ergo review pass has no cost field in its rows; its cost is recorded in PLAN.md deviation 38.
- Proposed, not made: move `quality*.json*` and `agentic_tests.json` into `results/inputs/`. Each move needs its readers rewritten, then `make report`, `make audit` and `python3 -m pytest -q tests`.

</details>
