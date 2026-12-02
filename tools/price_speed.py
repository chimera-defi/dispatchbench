"""Price/speed comparison table from graded rows. No model calls.

python3 tools/price_speed.py > docs/PRICE_SPEED.md
Set: repeats 1-3 of the main ladder p01-p12 (n=36 per model) and, where run, the L7 problems p13-p15 (n=9).
Dollars: Claude = CLI total_cost_usd (measured); Ergo = tokens x operator-supplied list price; Codex = tokens x results/prices.json
(x2 for the priority tier, as listed); subscription lanes (agy, Devin free tier) = effective $0, tokens shown where reported."""
import glob, json, statistics as st, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPS = {1, 2, 3}
PRICES = json.load(open(os.path.join(ROOT, "results", "prices.json")))["models"]
# name: (config, family, list $/1M in/out or None, lane note)
MODELS = [
    ("Claude Opus 5.5 (medium)", "opus-medium", "claude-opus-5-5", (4.0, 20.0), "API list; CLI-measured $"),
    ("Claude Sonnet 5.5 (medium)", "sonnet-medium", "claude-sonnet-5-5", (2.0, 10.0), "API list; CLI-measured $"),
    ("Claude Haiku 5.5 (medium)", "haiku-medium", "claude-haiku-5-5", (0.10, 0.50), "API list; CLI-measured $"),
    ("Amazon Ergo-1.0", "ergo10-default", "us.amazon.ergo-1.0", (1.0, 3.0), "Bedrock; operator-supplied list; tokens x list"),
    ("Devin SWE-2 Flash (medium, free tier)", "devinflash-medium", None, None, "subscription (Free); tokens not reported"),
    ("Gemini 4 Neon (medium)", "neon-medium", None, None, "subscription (agy); tokens reported, no list price found"),
    ("Gemini 4 Argon (medium)", "argon-medium", None, None, "subscription (agy); tokens reported, no list price found"),
    ("GPT-6.2 Sol (high, Fast)", "sol62-high-fast", "gpt-6.2-sol", None, "Codex subscription; list x2 (Fast) x tokens as proxy"),
    ("GPT-6.2 Astra (high, Fast)", "astra62-high-fast", "gpt-6.2-astra", None, "Codex subscription; list x2 (Fast) x tokens as proxy"),
]


def rows():
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "results", "*.jsonl"))):
        for l in open(f):
            r = json.loads(l)
            if r.get("problem") and r.get("repeat") in REPS and not r.get("is_error") and "wall_s" in r and "passed" in r and "config" in r:
                out.setdefault(r["config"], {})[(r["problem"], r["repeat"])] = r
    return out


def cost(r, fam, lst):
    if r.get("cost_usd") is not None:
        return r["cost_usd"]
    if fam in PRICES and r.get("in_tok") is not None:
        p = PRICES[fam]; k = 2.0 if "fast" in r["config"] else 1.0
        fresh = r["in_tok"] - (r.get("cached_tok") or 0)
        return k * (fresh * p["input"] + (r.get("cached_tok") or 0) * p["cached_input"] + r["out_tok"] * p["output"]) / 1e6
    return None


def p90(v):
    v = sorted(v); return v[min(len(v) - 1, int(round(0.9 * (len(v) - 1))))]


def stats(rs, fam, lst):
    if not rs: return None
    w = [r["wall_s"] for r in rs]; c = [cost(r, fam, lst) for r in rs]
    t_in = [r["in_tok"] for r in rs if r.get("in_tok") is not None]; t_out = [r["out_tok"] for r in rs if r.get("out_tok") is not None]
    return dict(n=len(rs), k=sum(bool(r["passed"]) for r in rs), med=st.median(w), p90=p90(w),
                usd=(sum(c) / len(c)) if all(x is not None for x in c) else None,
                tin=st.mean(t_in) if t_in else None, tout=st.mean(t_out) if t_out else None, lanes=sorted({r.get("lanes") for r in rs}))


NOTES = """## Not measured, and why

- **Devin SWE-2.1: not available, not measured.** Re-checked 2026-12-02 with `devin --model swe-2-1-low --permission-mode auto -p ...` from a trusted workspace: `Error: Upgrade to Pro to access this model (https://devin.ai/pricing)`. `devin models` lists it at $2 in / $0.2 cached / $10 out per 1M (SWE-2.1) and $5 / $0.5 / $25 (Ultrafast), but the Free plan cannot call it (same error on 2026-11-25, PLAN.md deviation 28). What runs free is SWE-2 Flash Medium (listed "262K context, Free"), shown above; it says nothing about SWE-2.1.
- **Grok 4.x:** no model added in the last two weeks (4.7 dates from October; old rows in `docs/REPORT.md`); not rerun. **SubQ:** no key in `~/secrets`, not run. No new accounts or spend.
- Other recent models already in the repo (Hydrogen, Carbon, GPT-6.2 other efforts, Luna/Terra) are left out to keep the table small; see `docs/REPORT.md`.

## Read this before comparing

- **Pass rate is near ceiling.** With 36 tries most models sit at 29-36 passes, so the "closest tier" is often a tie or decided by one or two tries; ranges are wide (n=36, n=9 for L7).
- **Seconds are not equal-footing.** `lanes in flight` is how many calls ran at once; Astra's 12-lane cells ran while the Codex weekly window was closing (PLAN.md deviation 35). Neon runs through a subscription queue. Devin has a heavy tail (8 of 36 main calls took over 60 s, up to 328 s). Ergo's time is HTTP wall time with no CLI start-up, so it is not like-for-like with CLI lanes. Sonnet and Haiku rows are from 2026-10-22 (CLI 2.1.308, 4 lanes); Opus rows are 2026-12-02 (CLI 2.1.325, 1 lane).
- **Dollars.** Claude = CLI-measured `total_cost_usd` (includes the CLI system prompt and caching). Ergo = tokens x operator-supplied $1 / $3 per 1M; its cost is output-heavy (mean ~10.9k output tokens, mostly reasoning), so it lands near Opus per task despite a 6.7x lower output price than Opus ($3 vs $20). Codex = list price from `results/prices.json` x2 for Fast, a proxy: on a subscription the effective dollars are $0 and the quota burned is tracked in `results/2026-12-02-codex62-quota.json`. Neon, Argon and Devin Free are $0 effective; their quota burn is in the `results/*quota*.json` files, not per-task.
- Claude list prices: https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-02 (Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, Haiku 5.5 $0.10/$0.50, up to 100K prompt).
- New rows in this PR: Opus 5.5 via the Claude CLI, 45 calls, 0 errors, $1.28 measured. No Ergo calls were made (Bedrock spend unchanged); the other models reuse existing graded rows.
"""


def main():
    data = rows(); res = {}
    L = ["# Price and speed: Claude 5.5 against the new lanes (2026-12-02)", "",
         "Set: DispatchBench function track, repeats 1-3. **Main** = p01-p12 (L1-L6, easy to hard), n=36 per model. **L7** = p13-p15 (hardest), n=9 where run. "
         "Same prompts, hidden-test grading, tools off. All numbers measured on this host unless marked assumed. Rows from `results/*.jsonl`; regenerate with `python3 tools/price_speed.py > docs/PRICE_SPEED.md`.", ""]
    for name, cfg, fam, lst, note in MODELS:
        d = data.get(cfg, {})
        main_rs = [r for (p, _), r in d.items() if int(p[1:3]) <= 12]; l7 = [r for (p, _), r in d.items() if int(p[1:3]) > 12]
        res[name] = (stats(main_rs, fam, lst), stats(l7, fam, lst))
    f = lambda x, s="": "–" if x is None else f"{x:.2f}{s}"
    d4 = lambda x: "–" if x is None else f"${x:.4f}"
    L += ["## Table 1: main ladder (n=36) and L7 (n=9)", "",
          "| model | pass main | pass L7 | median s | p90 s | mean tok in / out | $ per task | list $ per 1M in / out | lanes in flight |", "|---|---|---|---|---|---|---|---|---|"]
    for name, cfg, fam, lst, note in MODELS:
        m, h = res[name]
        if not m: continue
        pr = lst or ((PRICES[fam]["input"] * (2 if "fast" in cfg else 1), PRICES[fam]["output"] * (2 if "fast" in cfg else 1)) if fam in PRICES else None)
        ps = (f"${pr[0]:g} / ${pr[1]:g}" + (" (list x2 Fast)" if "fast" in cfg else "")) if pr else "none (subscription)"
        tok = f"{m['tin']:.0f} / {m['tout']:.0f}" if m["tin"] is not None else "not reported"
        usd = d4(m["usd"]) if m["usd"] is not None else "$0 effective"
        L.append(f"| {name} | {m['k']}/{m['n']} | {f'{h['k']}/{h['n']}' if h else 'not run'} | {m['med']:.1f} | {m['p90']:.1f} | {tok} | {usd} | {ps} | {','.join(map(str, m['lanes']))} |")
    L += ["", "Dollar basis per row: " + "; ".join(f"{n}: {note}" for n, c, fa, l, note in MODELS) + ".", ""]
    L += ["## Table 2: closest Claude tier by pass rate (main ladder)", "",
          "| model | pass | closest Claude tier(s) by pass rate | $ per task vs tier | median s vs tier |", "|---|---|---|---|---|"]
    claude = [(n, res[n][0]) for n, c, *_ in MODELS if c in ("opus-medium", "sonnet-medium", "haiku-medium")]
    for name, cfg, *_ in MODELS:
        if cfg in ("opus-medium", "sonnet-medium", "haiku-medium"): continue
        m = res[name][0]
        if not m: continue
        rate = m["k"] / m["n"]; gap = min(abs(rate - c["k"] / c["n"]) for _, c in claude)
        best = [(n, c) for n, c in claude if abs(rate - c["k"] / c["n"]) == gap]
        for n, c in best:
            dv = "$0 effective (sub.) vs " + d4(c["usd"]) if m["usd"] is None else f"{m['usd'] / c['usd']:.2f}x ({d4(m['usd'])} vs {d4(c['usd'])})"
            L.append(f"| {name} | {m['k']}/{m['n']} | {n} ({c['k']}/{c['n']}) | {dv} | {m['med'] / c['med']:.2f}x ({m['med']:.1f} vs {c['med']:.1f}) |")
    L.append("")
    L.append(NOTES)
    print("\n".join(L))


if __name__ == "__main__":
    main()
