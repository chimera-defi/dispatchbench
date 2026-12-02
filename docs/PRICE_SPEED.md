# Price and speed: Claude 5.5 against the new lanes (2026-12-03)

Function track, repeats 1-3. Main = p01-p12 (n=36 per model; Inkling n=12), L7 = p13-p15 (n=9; Inkling n=3), hidden-test grading. Rows from `results/*.jsonl`; regenerate with `python3 tools/price_speed.py > docs/PRICE_SPEED.md`.

## Results

| model | n main + L7 | main | L7 | median s | p90 s | max output cap | lanes in flight |
|---|---|---|---|---|---|---|---|
| Claude Opus 5.5 (medium) | 36 + 9 | 36/36 | 9/9 | 10.4 | 16.4 | none set (largest reply 3,262) | 1 |
| Claude Sonnet 5.5 (medium) | 36 + 9 | 36/36 | 9/9 | 10.1 | 22.5 | none set (largest reply 3,106) | 4 |
| Claude Haiku 5.5 (medium) | 36 + 9 | 35/36 | 7/9 | 12.9 | 26.8 | none set (largest reply 12,166) | 4 |
| Amazon Ergo-1.0 | 36 + 9 | 30 of 30 finished; 6 cut at cap: not measured | 7 of 8 finished; 1 cut at cap: not measured | 28.2 | 78.3 | 32,000 (documented max 131,072) | 1,4 |
| Gemini 4 Neon (medium) | 36 + 9 | 36/36 | 9/9 | 37.2 | 79.5 | none set (largest reply 21,486) | 2 |
| Gemini 4 Argon (medium) | 36 + 9 | 35/36 | 9/9 | 12.1 | 23.4 | none set (largest reply 2,344) | 2,3,4 |
| Devin SWE-2 Flash (medium, free tier) | 36 | 29/36 | not run | 17.4 | 222.2 | none set (tokens not reported) | 1 |
| GPT-6.2 Sol (high, Fast) | 36 + 9 | 36/36 | 9/9 | 13.6 | 30.2 | none set (largest reply 3,217) | 4 |
| GPT-6.1 Terra (low, Fast) | 36 + 9 | 36/36 | 8/9 | 6.2 | 8.7 | none set (largest reply 2,061) | 2 |
| GPT-6.2 Astra (high, Fast) | 36 + 9 | 36/36 | 9/9 | 41.8 | 69.3 | none set (largest reply 3,814) | 4,12 |
| Inkling 2 Mini, local CPU (cap-limited, not comparable) | 12 + 3 | 7 of 7 finished; 5 cut at cap: not measured | none finished; 3 cut at cap: not measured | 1935.1 | 3005.3 | 12,288 (retries 16,384) | 1 |
| Inkling 2 Mini, Colab L4 (cap-limited, not comparable) | 12 + 3 | 9 of 9 finished; 3 cut at cap: not measured | none finished; 3 cut at cap: not measured | 319.5 | 385.8 | 12,288 (retries 16,384) | 1 |

## Dollars per task, by basis

| model | API list-price equivalent per task (mean) | basis | subscription basis (assumed) |
|---|---|---|---|
| Claude Opus 5.5 (medium) | $0.0275 | CLI total_cost_usd | plan price not in repo (operator: about $20 or $100 a month, assumed); no per-task figure |
| Claude Sonnet 5.5 (medium) | $0.0126 | CLI total_cost_usd | plan price not in repo (operator: about $20 or $100 a month, assumed); no per-task figure |
| Claude Haiku 5.5 (medium) | $0.0015 | CLI total_cost_usd | plan price not in repo (operator: about $20 or $100 a month, assumed); no per-task figure |
| Amazon Ergo-1.0 | $0.0365 (cap-limited) | tokens x $1.1 in / $3.3 out per 1M (US CRIS) | pay per token on AWS; no subscription |
| Gemini 4 Neon (medium) | $0.1206 | tokens x $3 in / $15 out per 1M | CA$0.0073 per call (assumed; arithmetic below) |
| Gemini 4 Argon (medium) | $0.0867 | tokens x $4 in / $20 out per 1M | CA$0.0091 per call (assumed; arithmetic below) |
| Devin SWE-2 Flash (medium, free tier) | no price | none: tokens not reported | free tier; tokens not reported |
| GPT-6.2 Sol (high, Fast) | $0.0338 | tokens x $4 in / $20 out per 1M (list x2 Fast) | plan price not in repo (operator: about $20 or $100 a month, assumed); weekly quota burned: 9 points over 75 calls |
| GPT-6.1 Terra (low, Fast) | $0.0108 | tokens x $2 in / $10 out per 1M (list x2 Fast) | plan price not in repo (operator: about $20 or $100 a month, assumed); quota burn not read |
| GPT-6.2 Astra (high, Fast) | $0.1432 | tokens x $16 in / $80 out per 1M (list x2 Fast) | plan price not in repo (operator: about $20 or $100 a month, assumed); weekly quota burned: 26 points over 75 calls |
| Inkling 2 Mini, local CPU | no price (cap-limited) | none: no list price | own hardware or Colab units; not metered |
| Inkling 2 Mini, Colab L4 | no price (cap-limited) | none: no list price | own hardware or Colab units; not metered |

## Fit and failure mode

| model | misses (n as in Results) | fit |
|---|---|---|
| Claude Opus 5.5 (medium) | no misses on this set | not measured |
| Claude Sonnet 5.5 (medium) | no misses on this set | not measured |
| Claude Haiku 5.5 (medium) | 1 crashed, 1 timed out, 1 wrong answer | not measured |
| Amazon Ergo-1.0 | 1 crashed, 7 cut off at cap | fast and cheap on short tasks; runs out of 32,000 tokens on the hardest. Reviewer fit: not tested |
| Gemini 4 Neon (medium) | no misses on this set | thinks long, passed every try here. Delegate fit: candidate when uncapped (audit view) |
| Gemini 4 Argon (medium) | 1 crashed | not measured |
| Devin SWE-2 Flash (medium, free tier) | 3 crashed, 1 timed out, 3 wrong answer | small edits; real code errors on some tries (audit view). Reviewer fit: not measured |
| GPT-6.2 Sol (high, Fast) | no misses on this set | not measured |
| GPT-6.1 Terra (low, Fast) | 1 wrong answer | not measured |
| GPT-6.2 Astra (high, Fast) | no misses on this set | not measured |
| Inkling 2 Mini, local CPU | 8 cut off at cap | finishes easy tasks, cut off on the rest within the cap. Fit: not measured, lane stopped |
| Inkling 2 Mini, Colab L4 | 6 cut off at cap | finishes easy tasks, cut off on the rest within the cap. Fit: not measured, lane stopped |

Sources and dates:

- Claude: dollars are the CLI's `total_cost_usd`, an API list-price equivalent (we pay a subscription). List prices: https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-02.
- Ergo: AWS Bedrock US CRIS list, https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.md, read 2026-12-03 (the run used the us. profile; Global is $1.00 / $3.00). Tokens are the stored ones; no new calls.
- Gemini Neon and Argon: Standard list $3 / $15 and $4 / $20 per 1M at https://ai.google.dev/gemini-api/docs/pricing (redirects to aistudio.google.com/docs/pricing), read 2026-12-03 through a page summarizer. Thinking tokens bill as output. No cached-input discount applied, so these are upper bounds.
- Codex: `results/prices.json` x2 for Fast, each model's own source and date: gpt-6.2-sol https://developers.openai.com/api/docs/models/gpt-6.2-sol (2026-12-02); gpt-6.1-terra https://developers.openai.com/api/docs/models/gpt-6.1-terra (2026-10-28); gpt-6.2-astra https://developers.openai.com/api/docs/models/gpt-6.2-astra (2026-12-02).
- Subscription basis is assumed: Google AI Pro CA$26.99 a month (`~/.config/crss/staffing.md`, charged 2026-11-25). Claude and Codex plan prices are not in the repo; the operator said about $20 or $100 a month on 2026-12-03. Only Devin Free is free.
- Gemini subscription arithmetic (rough: one shared account, 1-point quota resolution, so upper bounds): Gemini 4 Neon: 2026-11-25-agy-quota.json: neon-medium 60 calls, weekly 19:21Z to 21:11Z, 91% to 84% = 7 points; CA$26.99 x 12 / 52 = CA$6.23 a week; x 7% / 60 calls; Gemini 4 Argon: 2026-11-26-agy-quota-r3.json: argon-medium 48 calls, weekly 22:17Z to 22:28Z, 40% to 33% = 7 points; CA$26.99 x 12 / 52 = CA$6.23 a week; x 7% / 48 calls.

Dollar means include capped calls for the capped rows.

## Not measured, and why

- **Cap-limited (Ergo-1.0, Inkling):** calls that ended with `finish_reason=length` hit the output cap, so they measure the cap, not the model. They are not counted as losses and stay out of the frontier. Ergo's rerun at a higher cap is pending.
- **Wall-clock kills:** Qwen3.8 (two rows, 1800 s) and Grok 4.7 high p12 r5 (1200 s) were stopped by the harness, not graded on merit. Neither lane is in this table.
- **Devin SWE-2.1: not measured.** `devin --model swe-2-1-low` returned `Error: Upgrade to Pro to access this model (https://devin.ai/pricing)` on 2026-11-25 and 2026-12-02 (PLAN.md deviation 28). Only SWE-2 Flash runs on the free tier.
- **Grok 4.x, SubQ:** not rerun, not in this table. Other recent models (Hydrogen, Carbon, other GPT-6.2 efforts, Luna) are left out to keep it small; see `docs/REPORT.md`.

## Read this before comparing

- **Output caps.** Only Ergo and Inkling set one. The CLI lanes do not record finish_reason, so "no cap hit" there rests on the largest reply shown, not on a stop reason.
- **Unequal footing.** Time depends on calls in flight (last column). Astra ran 12 at once as the Codex weekly window closed (PLAN.md deviation 35). Ergo time is HTTP time with no CLI start-up. n differs per row (shown).
- **Same model, different harness: results moved by 11 of 60 rows** (luna-low 36/60 against 47/60, `results/appendix/harness_bias.md`). Cross-family gaps carry that.
- **Dollars are on two bases, never $0.** API list-price equivalent is the common basis. Claude is the CLI's own figure; Ergo, Gemini and Codex are stored tokens x list price. Subscription basis is assumed, per row. Codex plan price is not in the repo.

