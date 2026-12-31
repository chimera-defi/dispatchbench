"""Harness-family bias analysis (pre-registered): paired bootstrap helpers kept for the page's harness comparison.
results/appendix/harness_bias.{jsonl,md} are recorded outputs; the old runner that wrote them is at commit
7e946a6. Nothing here reads or writes results/."""
import random
from datetime import datetime, timezone

PROBS = ["p03_ledger", "p04_taller_within", "p08_recur", "p09_k_machine_schedule", "p11_best_average", "p12_sheet"]
CFGS = ["luna-low", "haiku-low"]
REPS = range(11, 21)  # 10 fresh repeats, as pre-registered


def boot(cells, fn, n=10000, seed=1):
    """cells: {problem: {(harness,cfg): [values by repeat]}} paired; fn(per-problem list of paired tuples)->stat"""
    rng = random.Random(seed)
    randrange = rng.randrange
    groups = [(pairs := cells[p], len(pairs)) for p in cells]
    out = []
    append = out.append
    if fn is interaction:
        total = sum(lp for _, lp in groups)
        prepared = [([(t[0]["passed"], t[1]["passed"], t[2]["passed"], t[3]["passed"]) for t in pairs], lp)
                    for pairs, lp in groups]
        for _ in range(n):
            s0 = s1 = s2 = s3 = 0
            for vals, lp in prepared:
                for _ in range(lp):
                    a, b, c, d = vals[randrange(lp)]
                    s0 += a; s1 += b; s2 += c; s3 += d
            a0 = s0 / total; a1 = s1 / total; a2 = s2 / total; a3 = s3 / total
            append((a1 - a0) - (a3 - a2))
        out.sort()
        return out[int(0.025 * n)], out[int(0.975 * n) - 1]
    for _ in range(n):
        tot = []
        extend = tot.extend
        for pairs, lp in groups:
            extend([pairs[randrange(lp)] for _ in range(lp)])
        append(fn(tot))
    out.sort()
    return out[int(0.025 * n)], out[int(0.975 * n) - 1]


def _parse_ts(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _cell_key(r):
    """Validate one result row before it keys the dedupe index; refuse malformed rows cleanly."""
    if not isinstance(r, dict):
        raise SystemExit(f"harness_bias: bad row {r!r}: expected a JSON object")
    for field in ("harness", "config", "problem"):
        value = r.get(field)
        if not isinstance(value, str) or not value:
            raise SystemExit(f"harness_bias: bad row: {field} must be a non-empty string: {value!r}")
    repeat = r.get("repeat")
    if isinstance(repeat, bool) or not isinstance(repeat, int):
        raise SystemExit(f"harness_bias: bad row: repeat must be an integer: {repeat!r}")
    passed = r.get("passed")
    if not isinstance(passed, bool):
        raise SystemExit(f"harness_bias: bad row: passed must be a boolean: {passed!r}")
    return (r["harness"], r["config"], r["problem"], repeat)


def _idx(rows):
    idx = {}
    for r in rows:
        k = _cell_key(r)
        prev = idx.get(k)
        ts = _parse_ts(r.get("ts"))
        prev_ts = _parse_ts(prev.get("ts")) if isinstance(prev, dict) else None
        if prev is None or (ts is not None and (prev_ts is None or ts < prev_ts)):
            idx[k] = r
    return idx


def dedupe(rows):
    """One row per (harness, config, problem, repeat): the earliest ts wins, ts-less rows only fill a missing key."""
    return list(_idx(rows).values())


def paired_cells(rows):
    """Complete problem/repeat pairs in the pre-registered cell order; no grading or writes."""
    idx = _idx(rows)
    H = ["claude-one-shot", "codex-tool-loop"]
    cells = {}
    missing = 0
    for p in PROBS:
        lst = []
        for rep in REPS:
            ks = [(h, c, p, rep) for c in CFGS for h in H]
            if all(k in idx for k in ks):
                lst.append(tuple(idx[k] for k in ks))  # order: luna-C, luna-X, haiku-C, haiku-X
            else:
                missing += 1
        cells[p] = lst
    return cells, missing


def interaction(tot, f=lambda r: float(r["passed"])):
    """Change in the luna-minus-Haiku gap from Claude's harness to Codex's."""
    n = len(tot)
    s0 = s1 = s2 = s3 = 0.0
    for t in tot:
        s0 += f(t[0]); s1 += f(t[1]); s2 += f(t[2]); s3 += f(t[3])
    a0 = s0 / n; a1 = s1 / n; a2 = s2 / n; a3 = s3 / n
    return (a1 - a0) - (a3 - a2)


def pass_summary(rows):
    """Read-only pass comparison using the appendix's paired bootstrap method."""
    cells, missing = paired_cells(rows)
    flat = [t for p in PROBS for t in cells[p]]
    if not flat:
        raise ValueError("harness comparison has no complete pairs")
    return dict(diff=interaction(flat), ci=boot(cells, interaction), missing=missing)

