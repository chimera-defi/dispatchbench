# Price and speed: Claude 5.5 against the new lanes (2026-12-03)

Function track, repeats 1-3. Main = p01-p12 (n=36 per model; Inkling, SubQ and the five Bedrock open-weights models n=12, one pass), L7 = p13-p15 (n=9; those rows n=3), hidden-test grading. Rows from `results/*.jsonl`, with Ergo's 10 cut cells replaced by their reruns and a separate Inkling 63,488-cap row from `reruns/2026-12-03/`; regenerate with `python3 tools/price_speed.py > docs/PRICE_SPEED.md`.

## Results

| model | n main + L7 | main | L7 | median s | p90 s | median tok/s | median out tok (reas.) | max output cap | lanes in flight |
|---|---|---|---|---|---|---|---|---|---|
| Claude Opus 5.5 (medium) | 36 + 9 | 36/36 | 9/9 | 10.4 | 15.9 | 103.1 | 1,123 (215) | none set; largest reply 3,262 | 1 |
| Claude Sonnet 5.5 (medium) | 36 + 9 | 36/36 | 9/9 | 10.1 | 19.9 | 73.2 | 818 (238) | none set; largest reply 3,106 | 4 |
| Claude Haiku 5.5 (medium) | 36 + 9 | 35/36 | 7/9 | 12.9 | 24.5 | 147.0 | 1,904 (1,375) | none set; largest reply 12,166 | 4 |
| Amazon Ergo-1.0 | 36 + 9 | 35 finished, 35 passed; 1 cut at cap (p11), not measured | 9 finished, 8 passed | 28.2 | 96.2 | 268.2 | 6,868 (6,203) | 131,072, the documented max (first run 32,000; its cut cells were rerun once) | 1,4 |
| Qwen3 Coder 480B A35B | 12 + 3 | 12 finished, 4 passed | 3 finished, 0 passed | 5.5 | 13.1 | 144.1 | 1,006 (0) | 32,000 on every graded call, none cut (later calls would use the documented max minus 2,048, PLAN.md 37b) | 1 |
| Mistral Large 3 (675B) | 12 + 3 | 12 finished, 4 passed | 3 finished, 0 passed | 3.5 | 6.5 | 147.5 | 473 (0) | 32,000 on every graded call, none cut (later calls would use the documented max minus 2,048, PLAN.md 37b) | 1 |
| DeepSeek V3.2 | 12 + 3 | 12 finished, 7 passed | 3 finished, 0 passed | 28.4 | 126.8 | 51.2 | 1,010 (0) | 32,000 on every graded call, none cut (later calls would use the documented max minus 2,048, PLAN.md 37b) | 1 |
| gpt-oss-120b | 12 + 3 | 12 finished, 10 passed | 3 finished, 1 passed | 23.2 | 49.3 | 80.0 | 1,946 (0) | 32,000 on every graded call, none cut (later calls would use the documented max minus 2,048, PLAN.md 37b) | 1 |
| Kimi K2.5 | 12 + 3 | 12 finished, 9 passed | 3 finished, 1 passed | 10.6 | 169.0 | 114.6 | 1,192 (0) | 32,000 on every graded call, none cut (later calls would use the documented max minus 2,048, PLAN.md 37b) | 1 |
| SubQ Savant 1.4 | 12 + 3 | 12/12 | 3/3 | 150.2 | 440.5 | 58.2 | 5,758 (5,065) | none sent: SubQ documents no maximum (4M window shared with input) | 1 |
| Gemini 4 Neon (medium) | 36 + 9 | 36/36 | 9/9 | 37.2 | 73.5 | 120.7 | 4,428 (3,558) | none set; largest reply 21,486 | 2 |
| Gemini 4 Argon (medium) | 36 + 9 | 35/36 | 9/9 | 12.1 | 22.3 | 45.8 | 532 (0) | none set; largest reply 2,344 | 2,3,4 |
| Devin SWE-2 Flash (medium, free tier) | 36 | 29/36 | not run | 17.4 | 196.6 | — | — | none set; tokens not reported | 1 |
| GPT-6.2 Sol (high, Fast) | 36 + 9 | 36/36 | 9/9 | 13.6 | 25.4 | 51.7 | 702 (174) | none set; largest reply 3,217 | 4 |
| GPT-6.1 Terra (low, Fast) | 36 + 9 | 36/36 | 8/9 | 6.2 | 8.4 | 74.6 | 462 (0) | none set; largest reply 2,061 | 2 |
| GPT-6.2 Astra (high, Fast) | 36 + 9 | 36/36 | 9/9 | 41.8 | 68.3 | 12.8 | 526 (82) | none set; largest reply 3,814 | 4,12 |
| Inkling 2 Mini, local CPU (cap-limited, not comparable) | 12 + 3 | 7 finished, 7 passed; 5 cut at cap (p06, p09–p12), not measured | none finished; 3 cut at cap (p13–p15), not measured | 1935.1 | 2996.9 | 4.4 | 8,383 (—) | 12,288 | 1 |
| Inkling 2 Mini, Colab L4 (cap-limited, not comparable) | 12 + 3 | 9 finished, 9 passed; 3 cut at cap (p10–p12), not measured | none finished; 3 cut at cap (p13–p15), not measured | 319.5 | 385.7 | 31.9 | 10,208 (—) | 12,288 | 1 |
| Inkling 2 Mini, Colab L4 (63,488 cap) | 12 + 3 | 12 finished, 11 passed | 2 finished, 2 passed; 1 cut at cap (p15), not measured | 255.6 | 800.5 | 32.7 | 8,370 (—) | 63,488 | 1 |

## Dollars per task, by basis

| model | API list-price equivalent per task, main ladder only (mean) | basis | subscription basis (assumed) |
|---|---|---|---|
| Claude Opus 5.5 (medium) | $0.0275 | CLI total_cost_usd | plan price assumed (see notes); no per-task figure |
| Claude Sonnet 5.5 (medium) | $0.0126 | CLI total_cost_usd | plan price assumed (see notes); no per-task figure |
| Claude Haiku 5.5 (medium) | $0.0015 | CLI total_cost_usd | plan price assumed (see notes); no per-task figure |
| Amazon Ergo-1.0 | $0.0506 (cap-limited) | tokens x $1.1 in / $3.3 out per 1M (US CRIS) | pay per token on AWS; no subscription |
| Qwen3 Coder 480B A35B | $0.0022 | tokens x $0.45 in / $1.8 out per 1M (AWS list) | pay per token on AWS; no subscription |
| Mistral Large 3 (675B) | $0.0012 | tokens x $0.5 in / $1.5 out per 1M (AWS list) | pay per token on AWS; no subscription |
| DeepSeek V3.2 | $0.0043 | tokens x $0.62 in / $1.85 out per 1M (AWS list) | pay per token on AWS; no subscription |
| gpt-oss-120b | $0.0016 | tokens x $0.15 in / $0.6 out per 1M (AWS list) | pay per token on AWS; no subscription |
| Kimi K2.5 | $0.0167 | tokens x $0.6 in / $3 out per 1M (AWS list) | pay per token on AWS; no subscription |
| SubQ Savant 1.4 | $0.0043 | tokens x $0.1 in / $0.5 out per 1M; cached input $0.01 per 1M (provider list) | pay per token; no subscription |
| Gemini 4 Neon (medium) | $0.1206 | tokens x $3 in / $15 out per 1M (unverified: page summarizer, 2026-12-03, no saved copy) | CA$0.0073 per call (assumed; arithmetic in notes) |
| Gemini 4 Argon (medium) | $0.0867 | tokens x $4 in / $20 out per 1M (unverified: page summarizer, 2026-12-03, no saved copy) | CA$0.0091 per call (assumed; arithmetic in notes) |
| Devin SWE-2 Flash (medium, free tier) | no price | none: tokens not reported | free tier; tokens not reported |
| GPT-6.2 Sol (high, Fast) | $0.0338 | tokens x $4 in / $20 out per 1M (list x2 Fast) | plan price assumed (see notes); weekly quota burned: 9 points over 75 calls (rough, shared login) |
| GPT-6.1 Terra (low, Fast) | $0.0108 | tokens x $2 in / $10 out per 1M (list x2 Fast) | plan price assumed (see notes); quota burn not read |
| GPT-6.2 Astra (high, Fast) | $0.1432 | tokens x $16 in / $80 out per 1M (list x2 Fast) | plan price assumed (see notes); quota burn not separable: shared window, PLAN.md deviation 35 |
| Inkling 2 Mini, local CPU | no price (cap-limited) | none: no list price | own hardware or Colab units; not metered |
| Inkling 2 Mini, Colab L4 | no price (cap-limited) | none: no list price | own hardware or Colab units; not metered |
| Inkling 2 Mini, Colab L4 (63,488 cap) | no price | none: no list price | own hardware or Colab units; not metered |

## Fit and failure mode

| model | misses (n as in Results) | cut at cap | fit |
|---|---|---|---|
| Claude Opus 5.5 (medium) | no misses on this set | none | not measured |
| Claude Sonnet 5.5 (medium) | no misses on this set | none | not measured |
| Claude Haiku 5.5 (medium) | 1 crashed, 1 timed out, 1 wrong answer | none | not measured |
| Amazon Ergo-1.0 | 1 crashed | 1 cut at cap, not measured | after the rerun at the 131,072 maximum only one call is still cut (p11), and it is not measured; the first run at 32,000 had cut 7 of 45. Reviewer fit, one pass over 12 graded answers (PLAN.md deviation 38): caught 6 of 6 failing ones, 1 false alarm on the 6 passing ones. n=12, so a first look, not a rate |
| Qwen3 Coder 480B A35B | 1 crashed, 3 timed out, 7 wrong answer | none | one pass (n=12 + 3), so a gap of one or two tries is noise. Not measured: reviewer fit, repeat stability |
| Mistral Large 3 (675B) | 2 crashed, 1 timed out, 8 wrong answer | none | one pass (n=12 + 3), so a gap of one or two tries is noise. Not measured: reviewer fit, repeat stability |
| DeepSeek V3.2 | 2 crashed, 1 timed out, 5 wrong answer | none | one pass (n=12 + 3), so a gap of one or two tries is noise. Not measured: reviewer fit, repeat stability |
| gpt-oss-120b | 3 crashed, 1 timed out | none | one pass (n=12 + 3), so a gap of one or two tries is noise. Not measured: reviewer fit, repeat stability |
| Kimi K2.5 | 2 timed out, 3 wrong answer | none | one pass (n=12 + 3), so a gap of one or two tries is noise. Not measured: reviewer fit, repeat stability |
| SubQ Savant 1.4 | no misses on this set | none | one pass (n=12 + 3), so a gap of one or two tries is noise. Not measured: reviewer fit, repeat stability |
| Gemini 4 Neon (medium) | no misses on this set | none | not measured |
| Gemini 4 Argon (medium) | 1 crashed | none | not measured |
| Devin SWE-2 Flash (medium, free tier) | 3 crashed, 1 timed out, 3 wrong answer | none | not measured |
| GPT-6.2 Sol (high, Fast) | no misses on this set | none | not measured |
| GPT-6.1 Terra (low, Fast) | 1 wrong answer | none | not measured |
| GPT-6.2 Astra (high, Fast) | no misses on this set | none | not measured |
| Inkling 2 Mini, local CPU | no misses on this set | 8 cut at cap, not measured | finishes easy tasks; the rest hit the 12,288-token cap. Retries on this local CPU lane went up to 16,384 and 24,576 (the 16,384 config is inkling2mini-medium16k): 5 passed (p06, p09, p10, p13, p14), p15 finished and failed, p11 and p12 cut again. Lane stopped; fit not measured |
| Inkling 2 Mini, Colab L4 | no misses on this set | 6 cut at cap, not measured | finishes easy tasks; the rest hit the 12,288-token cap. Lane stopped; fit not measured |
| Inkling 2 Mini, Colab L4 (63,488 cap) | 1 crashed | 1 cut at cap, not measured | Good for: 13 of 15 coding tasks passed in one try, including two L7 tasks. How it fails: p06 crashed; p15 hit the cap and was not measured. Delegate: one-pass coding results only; repeat stability not measured. Reviewer, one pass over 12 graded answers (PLAN.md deviation 38): caught 5 of 6 failing ones, 1 false alarm on the 6 passing ones. n=12, so a first look, not a rate. |

Sources and dates:

- Claude: the CLI's `total_cost_usd`. It is an API list-price equivalent, because we pay a subscription. Prices: https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-02.
- Ergo: AWS Bedrock US CRIS list, https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.md, read 2026-12-03 (the run used the us. profile; Global is $1.00 / $3.00). Tokens are the stored ones; the dollars use the first-run calls plus the 10 cap-rerun calls of PLAN.md deviation 38.
- Recorded Bedrock function-call cost (stored list-price estimate): $4.90 across 161 calls, original attempts and reruns included. The main page's Bedrock total is $5.08: it also counts 1 probe call.
- Gemini Neon and Argon: Standard list $3 / $15 and $4 / $20 per 1M, https://ai.google.dev/gemini-api/docs/pricing. Unverified: read through a page summarizer on 2026-12-03, no saved copy. Thinking tokens bill as output. No cached-input discount is applied, so these are upper bounds.
- Codex: `results/prices.json` x2 for Fast, each model's own source and date: gpt-6.2-sol https://developers.openai.com/api/docs/models/gpt-6.2-sol (2026-12-02); gpt-6.1-terra https://developers.openai.com/api/docs/models/gpt-6.1-terra (2026-10-28); gpt-6.2-astra https://developers.openai.com/api/docs/models/gpt-6.2-astra (2026-12-02).
- Subscription basis is assumed. Google AI Pro is CA$26.99 a month; CA$30.50 was charged on 2026-11-25 with tax (both in `results/2026-11-25-agy-quota.json`). Claude and Codex plan prices are not in the repo. The operator said about $20 or $100 a month on 2026-12-03. Only Devin Free is free.
- Gemini subscription arithmetic is rough: quota reads are +-1 point, and the shared account pushes the figure up.
- Gemini 4 Neon: 2026-11-25-agy-quota.json: neon-medium 60 calls, weekly 19:21Z to 21:11Z, 91% to 84% = 7 points; CA$26.99 x 12 / 52 = CA$6.23 a week; x 7% / 60 calls.
- Gemini 4 Argon: 2026-11-26-agy-quota-r3.json: argon-medium 48 calls, weekly 22:17Z to 22:28Z, 40% to 33% = 7 points; CA$26.99 x 12 / 52 = CA$6.23 a week; x 7% / 48 calls.

Dollar means include capped calls for the capped rows.

## Not measured, and why

- **Cap-limited (Ergo-1.0, Inkling):** calls that ended with `finish_reason=length` hit the output cap, so they measure the cap, not the model. They are not counted as losses and stay out of the frontier. The cut cells are named beside each rate: they are the hardest problems, so a finished-call rate is not like-for-like with a row that finished every problem. The full report applies the same rule to Inkling (PLAN.md deviation 44). Ergo's first run used a 32,000 cap; its 7 cut cells in this set were rerun once at the documented 131,072 and replace the old cells here (one, p11 repeat 2, was cut again). Inkling’s separate Colab L4 rerun uses a 63,488 cap; one call was cut again.
- **Wall-clock kills:** Qwen3.8 (two rows, 1800 s) and Grok 4.7 high p12 r5 (1200 s) were stopped by the harness, not graded on merit. Neither lane is in this table.
- **Devin SWE-2.1: not measured.** `devin --model swe-2-1-low` returned `Error: Upgrade to Pro to access this model (https://devin.ai/pricing)` on 2026-11-25 and 2026-12-02 (PLAN.md deviation 28). Only SWE-2 Flash runs on the free tier.
- **SubQ Savant 1.4 transport:** 5 non-streaming first attempts were dropped by the gateway at exactly 340.0 s (the cause is not shown; the reruns took 34 to 316 s) (5 `RemoteDisconnected`, 1 HTTP 502 of 15 cells, infrastructure faults, not wrong answers). Those 6 cells reran once over streaming (PLAN.md deviation 40); the other 9 stayed non-streaming. Seconds mix both transports. No output cap was sent (none documented) and every call ended `stop`.
- **Grok 4.x:** not rerun, not in this table. Other recent models (Hydrogen, Carbon, other GPT-6.2 efforts, Luna) are left out to keep it small; see `docs/REPORT.md`.

## Read this before comparing

- **Standard library only was not in the prompt.** Answers run on the grading host's Python, which has no third-party packages. One answer in this table failed only on `import sortedcontainers` (DeepSeek V3.2, p15); it finished, so it stays a graded miss. `docs/REPORT.md` (Where conditions differed) names both such rows and gives the run conditions lane by lane.
- **Output caps.** Ergo, Inkling and the five open-weights models set one; SubQ sends none (none documented); the CLI lanes none. The CLI lanes do not record finish_reason, so "no cap hit" there rests on the largest reply shown, not on a stop reason.
- **Unequal footing.** Time depends on calls in flight (last column). Astra ran 12 at once as the Codex weekly window closed (PLAN.md deviation 35). Ergo time is HTTP time with no CLI start-up. n differs per row (shown).
- **Same model, different harness.** luna-low moved 11 of 60 rows (36/60 to 47/60), haiku-low 3 of 60 (57/60 to 60/60). The file's own rule reads NOT 'yes' (`results/appendix/harness_bias.md`).
- **Dollars are on two bases.** API list-price equivalent is the common basis. Claude is the CLI's own figure; Ergo, Gemini and Codex are stored tokens x list price. Subscription basis is assumed, per row. Codex plan price is not in the repo.

