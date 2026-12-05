# results/ index

Path | what | produced by | read by. Cache (`cache/`, 15 MB) holds raw call transcripts and is not indexed per file.

## Raw run rows (jsonl)
- `2026-10-22b-function.jsonl` function track, all configs, phases main/exploratory/escalation/fastmode/hard/calibration | bench runner | summarize, dataset
- `2026-10-22b-agentic.jsonl` repo tasks | bench runner | summarize, dataset
- `2026-10-25-isolated-agentic.jsonl` clean-home rerun of the repo tasks (the headline repo-task rows; patches in `cache/isolated/agentic_patches/`) | bench runner | summarize, dataset
- `2026-10-26-grok-function.jsonl`, `2026-10-28-grok-spectrum-function.jsonl` Grok function track (first run, then the full spectrum) | bench runner | summarize, dataset, grok
- `2026-10-27-grok-agentic.jsonl` Grok repo tasks (patches in `cache/agentic_patches/`) | bench runner | dataset (source `grok-repo`), grok
- `2026-10-28-t1-hidden-v2-regrade.jsonl` every stored t1_discount patch regraded against the stricter hidden suite (grader_version 3; no model calls; the 10-22 main run stored no patches) | [bench/regrade_t1.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/regrade_t1.py) | dataset (facts t1v2_*, table t1_regrade)
- `2026-10-28-terra-function.jsonl` gpt-5.6-terra function track | bench runner | summarize, dataset
- `2026-10-28-devin-function.jsonl` Devin function track (one repeat, free tier, no dollars) | devin runner | summarize, dataset
- `2026-11-01-hetzner-function.jsonl` Hetzner streaming calibration (24 graded rows: two configs, one repeat on 12 problems; measured input/output tokens, free experimental tier with no published list price) | bench runner | summarize, dataset
- `2026-11-01-hetzner-notes.json` operator-supplied gateway observation and service note; the first non-streaming attempt is not in the repo cache | operator run note | dataset (sourced prose; separate from measured streaming rows)
- `2026-11-25-agy-function.jsonl` Gemini 4 Hydrogen low/medium/high, Gemini 3.8 Flash low, Claude Sonnet 4.6, Claude Opus 4.6 and GPT-OSS 120B via the Antigravity CLI (`agy`), p01-p12, partial ladders (runs stopped on the account's 429 quota, PLAN.md deviation 29); 85 graded rows, tokens but no dollars | `bench/run.py` (`call_agy`) + `bench.grade_all` | summarize, dataset, page; `analysis/agy_slice.py` (slices, stops, tokens used; `make report` writes `report/agy_slice.md`, `make audit` compares it)
- `2026-11-22-inkling-function.jsonl` Inkling 2 Mini (local CPU model, llama.cpp b12600, IQ4_NL; cost estimated from box-hours at the Hetzner eth2-3 rate, EUR 0.0701 an hour), p01-p15, one repeat, max_tokens 12288: the primary result; latency is not comparable with the API lanes | `results/inkling/runner.py` + `bench/inkling_export.py` | summarize, dataset, page
- `2026-11-22-inkling-retry-function.jsonl` Inkling 2 Mini retry ladder on the 8 tasks capped at 12288 (configs inkling2mini-medium16k, -low16k, -default24k; 11 rows; secondary, not a single-configuration score) | `results/inkling/runner.py` + `bench/inkling_export.py` | summarize, dataset, page
- `2026-11-25-inkling-colab-l4-function.jsonl` Inkling 2 Mini on a Google Colab L4 GPU (llama.cpp b12600 CUDA 12.8, same IQ4_NL GGUF, -ngl 99, config inkling2mini-colab-l4, cli llama.cpp-cuda), p01-p15, one repeat, max_tokens 12288: 9/15, wall 1.15 h; cost estimated from Colab compute units (2.33 units an hour x $0.0999 a unit, list price third-party reported and unverified) | `results/inkling/runner_colab_l4.py`, raw files in `results/inkling/colab-l4/`, rows via `python3 -m bench.inkling_export --colab results/inkling/colab-l4` | humans, analysis
- `inkling-mini.md` readable results (aggregate, per-task time, tokens/s, memory, load) for that run; `inkling/` holds the runner, the settings sources (`SETTINGS_NOTES.md`), the tuning log, the p01 attempt-1 record and raw model outputs (`raw-*`) | bench/inkling_export.py | humans
- `2026-10-22b-trim.jsonl` Codex harness trim probe | [bench/trim_probe.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/trim_probe.py) | summarize, dataset
- `2026-10-22-pilot.jsonl`, `2026-10-22-pilot-agentic.jsonl` early pilot | bench runner | dataset, report appendix
- `quality.jsonl`, `quality_meta.json` readability grades | quality step | report.quality_table
- `agentic_tests.json` hidden repo-task tests | agentic export | agentic grader

## Prices and summaries
- `prices.json` list prices and fast-mode multiplier | hand-kept | summarize, dataset
- `dataset.json` the one file every renderer reads: rows (config x set, with the pass rule), facts, tables, design, annotations, generated_from (jsonl + sha256) | analysis.dataset (`make report`) | charts, report, page, grok, raw_runs, audit
- `manifest.json` run provenance | summarize | audit

## Appendix experiments
- `appendix/luna_rescue.jsonl` rescue pipeline arms on 7 hard problems | bench rescue | luna_rescue, dataset
- `appendix/blind_readability.json` | blind grading | report
- `appendix/harness_bias.jsonl`, `codex_harness.jsonl` harness-bias runs | bench harness-bias runner | analysis.harness_bias, dataset

## Generated report (do not edit)
- `report/page.html`, `report/charts/*.svg` (9), `report/tables.md`, `report/luna_rescue.md` | analysis.report, charts, luna_rescue | readers, audit

## Research and reviews
- `solutions/` model answers kept for grading | bench | graders
- `research/review-sol61/REVIEW.md` independent review of the bench and page (branch review-sol61) | a reviewer session | humans; findings tracked in the page work
- `research/review-astra/REVIEW.md` second review (branch review-astra); both were root REVIEW.md files, moved here to avoid the name clash | a reviewer session | humans
- `review-sol61/probe.py`, `probe.json`, `audit.txt` offline fairness and harness probes and their output | probe.py (offline, no model calls) | REVIEW.md, receipt.json
- `review-sol61/receipt.json` historical hashes of the reviewed files | the reviewer | nobody at run time; receipt.json still names the old root path REVIEW.md and the removed bundle
- `review-sol61/review.bundle` was removed from the tree on 2026-10-28 because it contains a local home path and needs a parent commit outside public history, so it cannot be imported. Older commits still contain it; read `research/review-sol61/REVIEW.md` instead.
- `review-astra/probe.json` output of `bench/review_probe.py` | [bench/review_probe.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/review_probe.py) | research/review-astra/REVIEW.md
- `codex-own-harness` is merged (via fairness-qa): `appendix/harness_bias.jsonl`, `appendix/codex_harness.jsonl` | analysis/harness_bias.py | dataset, page Q&A

## Proposed moves (none made)
- `quality*.json*` and `agentic_tests.json` into `results/inputs/`; `prices.json` stays.
- `appendix/*` stays; reviews already live in `results/research/<branch>/`.
Each move needs its readers rewritten, then `make report`, `python3 -m analysis.audit`, `python3 -m pytest -q tests`.

summary.json is gone: the summary is computed in memory and folded into dataset.json. Add a config to `analysis/configs.py` when a new run lands; audit enforces it.
- `2026-11-02-terra-priority-function.jsonl`, `2026-11-02-terra-noise-function.jsonl`, `2026-11-02-terra-priority-repo.jsonl` gpt-6.1-terra priority tier, noise check, repo track (PLAN.md deviation 25) | bench runners | analysis/terra_priority.py (appendix and the page's Terra section); the priority function rows are in the main ladder, the repo rows are dataset source `repo-later` (repo tasks set, explorer and "Everything we tried"); the noise repeats are pooled in the Terra noise check only
- `2026-11-02-terra-followup-function.jsonl`, `2026-11-02-terra-followup-repo.jsonl` gpt-6.1-terra follow-up, standard tier (PLAN.md deviation 26): 90 function rows (terra61 L7 repeats 1-5, p04 repeats 16-35 for terra61 and sol61-high) and 40 repo rows | bench runners | analysis/terra_priority.py; the 30 L7 rows join the L7 set (summarize.function_rows), the p04 repeats stay in the appendix; the repo rows are dataset source `repo-later`
- `2026-12-02-astra-function.jsonl` astra-low-fast and astra-high-fast, p01-p15 x 5 (150 graded rows, PLAN.md deviation 34) | bench runner | dataset source `astra-neon` (set "side comparisons": Astra vs Neon section, explorer, "Everything we tried"; off the Winner and frontier charts)
- `2026-12-02-opus-function.jsonl` opus-medium, p01-p15 x 3 (45 graded rows, PLAN.md deviation 36) | bench runner | dataset source `price-speed` (set "side comparisons"), tools/price_speed.py
- `2026-11-25-devin-flash-function.jsonl` Devin swe-2-flash-medium (Free tier), function track p01-p12 x 5, devinflash-medium, exploratory (PLAN.md deviation 28; SWE-2.1 itself is refused on the Free plan, so no swe-2-1 rows) | bench runner (Devin caller restored locally, not committed) | analysis/summarize.py, dataset
- `devin-2-1.md`, `devin/` the Devin access map, comparison table and three real-task receipts (diffs, outputs, times) | by hand from the run | not in the page
- `../reruns/2026-12-03/review-ergo.jsonl`, `review-inkling.jsonl` reviewer track (PLAN.md deviation 38): each reviewer read the same 12 graded answers once (6 failing, 6 passing; set in `review-set.json`, truth in `review-key.json`, replies in `review-ergo/` and `review-inkling/`) and said pass or fail; 12 rows each, no cost field (the Ergo review pass cost $0.4220, recorded in PLAN.md) | `tools/review_track.py` | tools/price_speed.py (fit column of docs/PRICE_SPEED.md and the Ergo page), dataset (facts review_track, p06_ref_note)
- `../reruns/2026-12-03/ergo-caprerun-function.jsonl`, `inkling-colab-l4-64k-function.jsonl` the cap reruns of deviation 38 (Ergo's 10 cut cells at 131,072; Inkling's 15 cells at 63,488 on the Colab L4) | bench runners | tools/price_speed.py, dataset
