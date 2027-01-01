"""Ergo-1.0 old vs corrected (PLAN.md deviation 38). Reads graded rows only; writes reruns/2026-12-03/ergo-corrected.json and prints a table.

  python3 -m tools.ergo_recompute

Old = the first run (max_tokens 32,000). Corrected = the same rows with each cut-off cell replaced by its rerun at 131,072.
Seconds, tokens and dollars are over p01-p12 (the convention of docs/PRICE_SPEED.md), with L7 beside them. Dollars are shown twice: as stored
in the rows (old rows at $1 / $3 per 1M, rerun rows at $1.10 / $3.30) and all at the price of the profile that was called ($1.10 / $3.30)."""
import argparse, json, os, statistics as st, sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
from analysis.stats import p90
from analysis.summarize import ROOT, load as _load

OLD = [os.path.join(ROOT, "results", f) for f in ("2026-12-02-ergo-function.jsonl", "2026-12-02-ergo-hard-function.jsonl")]
NEW = os.path.join(ROOT, "reruns", "2026-12-03", "ergo-caprerun-function.jsonl")
PRICE = (1.10, 3.30)  # US cross-Region profile, per 1M input / output


def load(p):
    return _load(p, skip_blank=True)


def _rows(path, label, keys):
    rel = os.path.relpath(path, ROOT)
    if not os.path.exists(path):
        raise SystemExit(f"ergo_recompute: missing {label} file: {rel}")
    rows = load(path)
    for no, r in enumerate(rows, 1):
        missing = [k for k in keys if k not in r]
        if missing:
            raise SystemExit(f"ergo_recompute: {rel}:{no}: row missing {', '.join(missing)}")
    return rows


def usd(r):
    return (r["in_tok"] * PRICE[0] + r["out_tok"] * PRICE[1]) / 1e6


def stats(rows):
    """Seconds, tokens and dollars are over p01-p12 only, as on docs/PRICE_SPEED.md; the L7 set gets its own figures."""
    main = [r for r in rows if r["rung"] <= 6]; hard = [r for r in rows if r["rung"] == 7]
    cut = [r for r in rows if r.get("finish_reason") == "length"]

    def part(rs):
        return {"median_s": round(st.median(r["wall_s"] for r in rs), 1), "p90_s": round(p90([r["wall_s"] for r in rs]), 1),
                "mean_out_tok": round(st.mean(r["out_tok"] for r in rs)), "max_out_tok": max(r["out_tok"] for r in rs),
                "usd_per_task_stored": round(st.mean(r["cost_usd"] for r in rs), 4), "usd_per_task_us_price": round(st.mean(usd(r) for r in rs), 4)}
    return {"n_main": len(main), "pass_main": sum(r["passed"] for r in main), "n_l7": len(hard), "pass_l7": sum(r["passed"] for r in hard),
            "cut_off": len(cut), "wrong_or_crash": sum(not r["passed"] and r.get("finish_reason") != "length" for r in rows), **part(main), "l7": part(hard),
            "usd_total_us_price": round(sum(usd(r) for r in rows), 4)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args([] if argv is None else argv)
    old = []
    for p in OLD:
        old.extend(r for r in _rows(p, "result", ("phase", "repeat", "problem", "rung", "passed", "wall_s", "out_tok", "in_tok", "cost_usd"))
                   if r["phase"] != "warmup" and r["repeat"] >= 1)
    new = {}
    rel = os.path.relpath(NEW, ROOT)
    for no, r in enumerate(_rows(NEW, "rerun", ("problem", "repeat", "previous_attempt", "outcome", "finish_reason", "rung", "passed", "out_tok", "wall_s", "in_tok", "cost_usd")), 1):
        pa = r["previous_attempt"]
        if not isinstance(pa, dict) or "finish_reason" not in pa or "max_tokens" not in pa:
            raise SystemExit(f"ergo_recompute: {rel}:{no}: rerun row has invalid previous_attempt")
        if pa["finish_reason"] != "length" or pa["max_tokens"] != 32000:
            raise SystemExit(f"ergo_recompute: {rel}:{no}: rerun row was not cut off at 32,000")
        key = (r["problem"], r["repeat"])
        if key in new:
            raise SystemExit(f"ergo_recompute: {rel}:{no}: duplicate rerun cell {key}")
        new[key] = r
    corrected = [new.get((r["problem"], r["repeat"]), r) for r in old]
    if len(old) != 75 or len({(r["problem"], r["repeat"]) for r in old}) != 75:
        raise SystemExit("ergo_recompute: expected 75 unique old cells")
    if set(new) != {(r["problem"], r["repeat"]) for r in old if r.get("finish_reason") == "length"}:
        raise SystemExit("ergo_recompute: rerun cells do not match the cut-off old cells")
    out = {"cells_rerun": [{"problem": p, "repeat": k, "old": "cut off at 32,000", "new_outcome": r["outcome"], "new_finish": r["finish_reason"], "new_out_tok": r["out_tok"],
                            "new_wall_s": round(r["wall_s"], 1), "new_usd": round(usd(r), 4)} for (p, k), r in sorted(new.items())],
           "rerun_usd": round(sum(usd(r) for r in new.values()), 4), "price_per_1m": PRICE}
    print("| set | run | pass p01-p12 | pass L7 | cut off | wrong or crash | p01-p12 median s | p90 s | mean out tok | $ per task (as stored) | $ per task ($1.10/$3.30) "
          "| L7 median s | L7 mean out tok | L7 $ per task ($1.10/$3.30) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for label, reps in (("repeats 1-3 (the page's set)", (1, 2, 3)), ("repeats 1-5 (all rows)", (1, 2, 3, 4, 5))):
        for name, rows in (("old, cap 32,000", old), ("corrected, cap 131,072", corrected)):
            s = stats([r for r in rows if r["repeat"] in reps]); out.setdefault(label, {})[name] = s
            print(f"| {label} | {name} | {s['pass_main']}/{s['n_main']} | {s['pass_l7']}/{s['n_l7']} | {s['cut_off']} | {s['wrong_or_crash']} | {s['median_s']} | {s['p90_s']} | "
                  f"{s['mean_out_tok']} | ${s['usd_per_task_stored']:.4f} | ${s['usd_per_task_us_price']:.4f} | "
                  f"{s['l7']['median_s']} | {s['l7']['mean_out_tok']} | ${s['l7']['usd_per_task_us_price']:.4f} |")
    print(f"\nrerun: {len(new)} cells, ${out['rerun_usd']:.4f} at $1.10/$3.30")
    for c in out["cells_rerun"]:
        print(f"- {c['problem']} r{c['repeat']}: {c['new_outcome']} ({c['new_finish']}, {c['new_out_tok']} tok, {c['new_wall_s']} s, ${c['new_usd']:.4f})")
    from bench.run import write_file_atomic
    write_file_atomic(os.path.join(ROOT, "reruns/2026-12-03/ergo-corrected.json"), json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
