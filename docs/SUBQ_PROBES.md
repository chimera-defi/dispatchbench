# SubQ Savant 1.4: what to use it for (first look, n=1 per cell)

Written 2026-12-03 from PLAN.md deviation 41; raw rows in `results/2026-12-03-subq-probes.jsonl`; harness `tools/subq_probes.py`. One pass, repeat 1: a first look, not a ranking. Dollars: SubQ and Ergo are list price x tokens (SubQ $0.10 in / $0.50 out per 1M); Haiku is the Claude CLI's measured `total_cost_usd`. "Pass" on M is the numeric answer only; its advice sentence was not graded.

**Credit (read 2026-12-03 from console.subq.ai, read-only):** $15.00 granted 12/3/2026 1:16 AM, $15.00 remaining at the read (the console lagged our earlier $0.07), no expiry date shown, no payment method on file. Limits: 250 requests/min, 10 concurrent, 5M input tokens/min, 4M-token window. The docs say free credit "can expire", so spend it deliberately. This probe used $0.111 of it (including the superseded A call).

| Cell | Input | SubQ | Haiku 5.5 low | Ergo-1.0 |
| --- | --- | --- | --- | --- |
| A: repo facts (3 lookups in code and PLAN) | 119k SubQ tokens | pass, 6 s, $0.012 | pass, 6 s, $0.170 | not run |
| B: same style, whole repo and results | 696k SubQ tokens | pass 3/3, 25 s, $0.070 | not measured (over its window) | not run |
| C: count and max over 1,396 log lines | 93k SubQ tokens | no_answer (no ANSWER prefix) and wrong in content, 3 s, $0.009 (879 vs 1,271, 7 vs 8, wrong line) | 2 of 3 right; declined to count by eye, 10 s, $0.121 | not run |
| M: sandwich math, closed answer | 0.3k | pass, 373 s, $0.006 | pass, 26 s, $0.004 | pass, 128 s, $0.186 |

How the cells went wrong or were redone: A's first input cut off `bench/run.py`, so both models correctly said the figures were absent; both were rerun on a fixed input (the first rows stay in the file marked `superseded`). B's first grade rejected "8.00" as a string; the answer was right and is regraded. SubQ's C reply omitted the `ANSWER` prefix and was wrong in content too.

## Use SubQ for / not for
| Use SubQ for | Not for |
| --- | --- |
| Lookups of named facts in a very large input: 700k tokens answered in 25 s for $0.07; Haiku cannot take that input at all. Same lookup at 120k tokens is 14x cheaper than Haiku here ($0.012 vs $0.170). | Counting or aggregating over many lines (C): it answered fast and wrong. Run `grep -c` or a script instead. |
| Proposed, not tested: a cheap first read of a repo or document set, with a stronger model then working on the part it points at. | Anything where an unverified number is acted on. At n=1 per cell, treat every answer as a lead and check it. |
| Candidate for long-input lookups where time does not matter; quality on bulk summarizing was not tested. | Long reasoning answers where time matters: M took 373 s, 14x Haiku. Stream the call, as the gateway drops long non-streaming ones at about 340 s. |

Fits as: delegate for read-and-locate over large inputs; not yet a reviewer (the C miss, and no review-style probe was run).

## Ergo-1.0 for MEV research
The probe was our own constant-product sandwich calculation (simulated pool, no live target). All three models answered it and none refused, so this probe does not show Claude blocking and does not show Ergo avoiding blocks. Ergo was correct but spent 56,332 output tokens and $0.186 on it, 47x Haiku's cost for the same answer. A real comparison of blocks needs a prompt that Claude actually refuses; none was tried.

## Lane proposal for `~/.config/crss/staffing.md` (proposal only, not edited)
`SubQ Savant 1.4 (api.subq.ai, key ~/secrets/subq.env, stream the call): read-and-locate over inputs above 200k tokens, about $0.07 per 700k-token question; verify any count or figure it returns; do not use for aggregation or review.`
