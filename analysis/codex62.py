"""GPT-6.2 Sol and Astra at high, xhigh and ultra on the priority tier (PLAN.md deviation 35), beside the GPT-6.1 baselines.

Reads results/2026-12-02-codex62-*.jsonl, the earlier rows of the baseline configs and the quota readings. No model calls.
Prints markdown. Run: python3 -m analysis.codex62"""
import json, math, os, statistics
from bench import problems
from analysis.summarize import ROOT, list_cost, load, function_rows
from analysis.rawindex import read_bytes

RES = os.path.join(ROOT, "results")
FILES = ("2026-12-02-codex62-function.jsonl", "2026-12-02-codex62-hard-function.jsonl")
QUOTA = os.path.join(RES, "2026-12-02-codex62-quota.json")
NEW = [f"{fam}62-{e}-fast" for e in ("high", "xhigh", "ultra") for fam in ("sol", "astra")]
BASE = ["terra61-low-fast", "terra61-high-fast", "sol61-high", "sol61-high-fast"]
try:
    FAST_MULT = json.loads(read_bytes(os.path.join(RES, "prices.json")))["fast_mode_multiplier"]
except (OSError, ValueError) as exc:
    raise SystemExit(f"cannot read {os.path.relpath(os.path.join(RES, 'prices.json'), ROOT)}: {exc}")


def new_rows():
    return [r for f in FILES if os.path.exists(os.path.join(RES, f)) for r in load(os.path.join(RES, f)) if r["config"] in NEW]


def cells(rows, config, pids):
    """One graded row per (problem, repeat 1-5) of one config on one problem set."""
    seen = {}
    for r in rows:
        if r["config"] == config and r["problem"] in pids and r["repeat"] in range(1, 6) and not r.get("is_error"): seen[(r["problem"], r["repeat"])] = r
    return list(seen.values())


def usd(r):
    c = list_cost(r)
    return None if c is None else c * (FAST_MULT if r["config"].endswith("-fast") else 1)


def stats(rs):
    if not rs: return None
    k = sum(r["passed"] for r in rs); spend = [usd(r) for r in rs]
    return dict(n=len(rs), k=k, lanes=sorted({r.get("lanes") for r in rs if r.get("lanes")}), med=statistics.median(r["wall_s"] for r in rs), out=statistics.mean(r["out_tok"] for r in rs),
                usd_pass=sum(spend) / k if k and None not in spend else None, spend=None if None in spend else sum(spend))


def quota_reads():
    """Weekly-window readings for the whole login (they include the rest of the fleet, so they are not split per config)."""
    if not os.path.lexists(QUOTA):
        return []
    try:
        return json.loads(read_bytes(QUOTA))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read {os.path.relpath(QUOTA, ROOT)}: {exc}")


def table():
    rows = new_rows(); base = function_rows()
    out = []
    for c in NEW + BASE:
        src = rows if c in NEW else base
        out.append((c, stats(cells(src, c, problems.MAIN)), stats(cells(src, c, problems.HARD))))
    return out


def frac(s): return f"{s['k']}/{s['n']}" if s else "–"  # tries shown, so a cut ladder reads as one


def main():
    print("| config | L1–L6 | L7 | median s L1–L6 | median s L7 | mean output tokens L1–L6 | $ per pass L1–L6 (list, ⚡ 2×) | in flight |")
    print("|---|---|---|---|---|---|---|---|")
    dash = lambda v, f: "–" if v is None else f(v)
    for c, m, h in table():
        m, h = m or {}, h or {}
        print(f"| {c} | {frac(m)} | {frac(h)} | {dash(m.get('med'), '{:.1f}'.format)} | {dash(h.get('med'), '{:.1f}'.format)} | "
              f"{dash(m.get('out'), '{:.0f}'.format)} | {dash(m.get('usd_pass'), '${:.4f}'.format)} | {'/'.join(map(str, sorted(set(m.get('lanes', [])) | set(h.get('lanes', [])))))} |")
    rows = new_rows()
    costs = [usd(r) for r in rows]
    spend = "unknown" if None in costs else f"${sum(costs):.2f}"
    def _window(q):
        if not isinstance(q, dict) or not isinstance(q.get("read_at"), str) or not isinstance(q.get("label"), str):
            return None
        pr = q.get("primary")
        u = pr.get("used_percent") if isinstance(pr, dict) else None
        if isinstance(u, bool) or not isinstance(u, (int, float)) or not math.isfinite(u):
            return None
        return f"{q['read_at'][11:16]}Z {q['label']} {u}%"
    print("\nWeekly window, whole login: " + "; ".join(p for p in (_window(q) for q in quota_reads()) if p))
    print(f"List-price proxy for all {len(rows)} GPT-6.2 rows at ⚡ 2×: {spend}. Error rows: {sum(bool(r['is_error']) for r in rows)}.")


if __name__ == "__main__":
    main()
