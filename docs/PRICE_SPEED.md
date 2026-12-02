# Price and speed: Claude 5.5 against the new lanes (2026-12-02)

Set: DispatchBench function track, repeats 1-3. **Main** = p01-p12 (L1-L6, easy to hard), n=36 per model. **L7** = p13-p15 (hardest), n=9 where run. Same prompts, hidden-test grading, tools off. All numbers measured on this host unless marked assumed. Rows from `results/*.jsonl`; regenerate with `python3 tools/price_speed.py > docs/PRICE_SPEED.md`.

## Table 1: main ladder (n=36) and L7 (n=9)

| model | pass main | pass L7 | median s | p90 s | mean tok in / out | $ per task | list $ per 1M in / out | lanes in flight |
|---|---|---|---|---|---|---|---|---|
| Claude Opus 5.5 (medium) | 36/36 | 9/9 | 10.4 | 16.4 | 3632 / 1070 | $0.0275 | $4 / $20 | 1 |
| Claude Sonnet 5.5 (medium) | 36/36 | 9/9 | 10.1 | 22.5 | 3719 / 970 | $0.0126 | $2 / $10 | 4 |
| Claude Haiku 5.5 (medium) | 35/36 | 7/9 | 12.9 | 26.8 | 4497 / 2656 | $0.0015 | $0.1 / $0.5 | 4 |
| Amazon Ergo-1.0 | 30/36 | 7/9 | 28.2 | 78.3 | 548 / 10863 | $0.0331 | $1 / $3 | 1,4 |
| Devin SWE-2 Flash (medium, free tier) | 29/36 | not run | 17.4 | 222.2 | not reported | $0 effective | none (subscription) | 1 |
| Gemini 4 Neon (medium) | 36/36 | 9/9 | 37.2 | 79.5 | 10746 / 5889 | $0 effective | none (subscription) | 2 |
| Gemini 4 Argon (medium) | 35/36 | 9/9 | 12.1 | 23.4 | 18083 / 720 | $0 effective | none (subscription) | 2,3,4 |
| GPT-6.2 Sol (high, Fast) | 36/36 | 9/9 | 13.6 | 30.2 | 15277 / 824 | $0.0338 | $4 / $20 (list x2 Fast) | 4 |
| GPT-6.2 Astra (high, Fast) | 36/36 | 9/9 | 41.8 | 69.3 | 16280 / 733 | $0.1432 | $16 / $80 (list x2 Fast) | 4,12 |

Dollar basis per row: Claude Opus 5.5 (medium): API list; CLI-measured $; Claude Sonnet 5.5 (medium): API list; CLI-measured $; Claude Haiku 5.5 (medium): API list; CLI-measured $; Amazon Ergo-1.0: Bedrock; operator-supplied list; tokens x list; Devin SWE-2 Flash (medium, free tier): subscription (Free); tokens not reported; Gemini 4 Neon (medium): subscription (agy); tokens reported, no list price found; Gemini 4 Argon (medium): subscription (agy); tokens reported, no list price found; GPT-6.2 Sol (high, Fast): Codex subscription; list x2 (Fast) x tokens as proxy; GPT-6.2 Astra (high, Fast): Codex subscription; list x2 (Fast) x tokens as proxy.

## Table 2: closest Claude tier by pass rate (main ladder)

| model | pass | closest Claude tier(s) by pass rate | $ per task vs tier | median s vs tier |
|---|---|---|---|---|
| Amazon Ergo-1.0 | 30/36 | Claude Haiku 5.5 (medium) (35/36) | 22.34x ($0.0331 vs $0.0015) | 2.18x (28.2 vs 12.9) |
| Devin SWE-2 Flash (medium, free tier) | 29/36 | Claude Haiku 5.5 (medium) (35/36) | $0 effective (sub.) vs $0.0015 | 1.34x (17.4 vs 12.9) |
| Gemini 4 Neon (medium) | 36/36 | Claude Opus 5.5 (medium) (36/36) | $0 effective (sub.) vs $0.0275 | 3.57x (37.2 vs 10.4) |
| Gemini 4 Neon (medium) | 36/36 | Claude Sonnet 5.5 (medium) (36/36) | $0 effective (sub.) vs $0.0126 | 3.67x (37.2 vs 10.1) |
| Gemini 4 Argon (medium) | 35/36 | Claude Haiku 5.5 (medium) (35/36) | $0 effective (sub.) vs $0.0015 | 0.94x (12.1 vs 12.9) |
| GPT-6.2 Sol (high, Fast) | 36/36 | Claude Opus 5.5 (medium) (36/36) | 1.23x ($0.0338 vs $0.0275) | 1.31x (13.6 vs 10.4) |
| GPT-6.2 Sol (high, Fast) | 36/36 | Claude Sonnet 5.5 (medium) (36/36) | 2.68x ($0.0338 vs $0.0126) | 1.35x (13.6 vs 10.1) |
| GPT-6.2 Astra (high, Fast) | 36/36 | Claude Opus 5.5 (medium) (36/36) | 5.21x ($0.1432 vs $0.0275) | 4.01x (41.8 vs 10.4) |
| GPT-6.2 Astra (high, Fast) | 36/36 | Claude Sonnet 5.5 (medium) (36/36) | 11.36x ($0.1432 vs $0.0126) | 4.13x (41.8 vs 10.1) |

## Not measured, and why

- **Devin SWE-2.1: not available, not measured.** Re-checked 2026-12-02 with `devin --model swe-2-1-low --permission-mode auto -p ...` from a trusted workspace: `Error: Upgrade to Pro to access this model (https://devin.ai/pricing)`. `devin models` lists it at $2 in / $0.2 cached / $10 out per 1M (SWE-2.1) and $5 / $0.5 / $25 (Ultrafast), but the Free plan cannot call it (same error on 2026-11-25, PLAN.md deviation 28). What runs free is SWE-2 Flash Medium (listed "262K context, Free"), shown above; it says nothing about SWE-2.1.
- **Grok 4.x:** no model added in the last two weeks (4.7 dates from October; old rows in `docs/REPORT.md`); not rerun. **SubQ:** no key in `~/secrets`, not run. No new accounts or spend.
- Other recent models already in the repo (Hydrogen, Carbon, GPT-6.2 other efforts, Luna/Terra) are left out to keep the table small; see `docs/REPORT.md`.

## Read this before comparing

- **Pass rate is near ceiling.** With 36 tries most models sit at 29-36 passes, so the "closest tier" is often a tie or decided by one or two tries; ranges are wide (n=36, n=9 for L7).
- **Seconds are not equal-footing.** `lanes in flight` is how many calls ran at once; Astra's 12-lane cells ran while the Codex weekly window was closing (PLAN.md deviation 35). Neon runs through a subscription queue. Devin has a heavy tail (8 of 36 main calls took over 60 s, up to 328 s). Ergo's time is HTTP wall time with no CLI start-up, so it is not like-for-like with CLI lanes. Sonnet and Haiku rows are from 2026-10-22 (CLI 2.1.308, 4 lanes); Opus rows are 2026-12-02 (CLI 2.1.325, 1 lane).
- **Dollars.** Claude = CLI-measured `total_cost_usd` (includes the CLI system prompt and caching). Ergo = tokens x operator-supplied $1 / $3 per 1M; its cost is output-heavy (mean ~10.9k output tokens, mostly reasoning), so it lands near Opus per task despite a 6.7x lower output price than Opus ($3 vs $20). Codex = list price from `results/prices.json` x2 for Fast, a proxy: on a subscription the effective dollars are $0 and the quota burned is tracked in `results/2026-12-02-codex62-quota.json`. Neon, Argon and Devin Free are $0 effective; their quota burn is in the `results/*quota*.json` files, not per-task.
- Claude list prices: https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-02 (Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, Haiku 5.5 $0.10/$0.50, up to 100K prompt).
- New rows in this PR: Opus 5.5 via the Claude CLI, 45 calls, 0 errors, $1.28 measured. No Ergo calls were made (Bedrock spend unchanged); the other models reuse existing graded rows.

