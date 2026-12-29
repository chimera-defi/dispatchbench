"""Turn results/*.jsonl into the in-memory summary that analysis.dataset folds into results/dataset.json. No model calls.

Every number in the README and the report comes from dataset.json, and every summary number is computed here
from rows in results/. Codex dollar figures are proxies (token counts x list price); Claude and Grok dollar figures are the
CLI's measured total_cost_usd."""
import argparse
import hashlib
import io
import json
import os
import statistics
import sys
from collections import Counter, defaultdict

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
from analysis.stats import hier_boot, paired_boot_many, p90
from analysis.labels import DISP, plabel, pshort, span
from analysis.rawindex import read_bytes
from analysis.configs import AGY_CONFIGS, TIMED_FAST, CODEX62_CONFIGS, CODEX62_PARTIAL, RAW_API_CONFIGS, ONE_PASS_CONFIGS, COLAB_CONFIG, INKLING_LADDER, DEVIN_CONFIGS, DEVIN_FLASH, HETZNER_CONFIGS, INKLING_CONFIGS, GROK_CONFIGS, ONE_REPEAT, FIRST_GROK_FILE, SOURCES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
FUNC = os.path.join(RES, "2026-10-22b-function.jsonl")
AGENT = os.path.join(RES, "2026-10-22b-agentic.jsonl")
PILOT = os.path.join(RES, "2026-10-22-pilot.jsonl")
TRIM = os.path.join(RES, "2026-10-22b-trim.jsonl")
BASE = ["haiku-low", "haiku-medium", "sonnet-medium", "luna-low", "luna-medium", "sol61-medium"]
ESCALATE = {"haiku-high": "haiku-medium", "sonnet-high": "sonnet-medium", "luna-high": "luna-medium", "sol61-high": "sol61-medium"}
PAIRS = [("haiku-medium", "haiku-low"), ("luna-medium", "luna-low"), ("sonnet-medium", "haiku-medium"),
         ("sol61-medium", "luna-medium"), ("haiku-low", "luna-low"), ("sonnet-medium", "sol61-medium")]
BREAK_AT = 0.40


LOADED = set()  # every results file the loaders have read this run; dataset.json marks them used


_LOAD_CACHE = {}


def _raw_rows(p, *, skip_blank=False):
    ap = os.path.abspath(p)
    cache_key = (ap, skip_blank)
    LOADED.add(ap)
    if not os.path.exists(p): return []
    try:
        raw = read_bytes(ap)
    except OSError as exc:
        raise SystemExit(f"cannot read {os.path.relpath(p, ROOT)}: {exc}")
    stamp = hashlib.sha256(raw).digest()
    hit = _LOAD_CACHE.get(cache_key)
    if hit is None or hit[0] != stamp:
        rows = []
        try:
            lines = io.StringIO(raw.decode(), newline=None)
        except UnicodeDecodeError as exc:
            raise SystemExit(f"cannot read {os.path.relpath(p, ROOT)}: {exc}")
        for no, line in enumerate(lines, 1):
            if skip_blank and not line.strip():
                continue
            try: row = json.loads(line)
            except ValueError as exc:
                raise SystemExit(f"{os.path.relpath(p, ROOT)}:{no}: invalid JSON row: {exc}")
            if not isinstance(row, dict):
                raise SystemExit(f"{os.path.relpath(p, ROOT)}:{no}: invalid JSON row: expected a JSON object")
            rows.append(row)
        hit = (stamp, rows)
        _LOAD_CACHE[cache_key] = hit
    return hit[1]


def load(p, *, skip_blank=False):
    return [dict(r) for r in _raw_rows(p, skip_blank=skip_blank)]


def _sourced(path):
    rel = os.path.relpath(path, ROOT)
    return [dict(r, _file=rel) for r in _raw_rows(path)]


_DERIVED_CACHE = {}


def _stat_key(p):
    try:
        return hashlib.sha256(read_bytes(os.path.join(RES, p))).digest()
    except OSError:
        return None


def _memoized(key, paths, compute):
    ck = (key, tuple((p, _stat_key(p)) for p in paths))
    hit = _DERIVED_CACHE.get(ck)
    if hit is None:
        hit = compute()
        _DERIVED_CACHE[ck] = hit
    return [dict(r) for r in hit]


def selected_rows(rows, tracks, cell_fields, item_fields):
    """Prefer complete isolated cells, identified from row metadata, in track order.

    Missing reruns leave historical cells intact. A present but partial or invalid
    cell is rejected, so an early stopped rerun cannot silently change its scope.
    """
    cell = lambda r: tuple(r.get(k) for k in cell_fields)
    identity = lambda r: tuple(r.get(k) for k in (*cell_fields, *item_fields))
    for track in tracks:
        path = os.path.join(RES, f"2026-10-25-isolated-{track}.jsonl")
        replacements = _sourced(path)
        grouped = defaultdict(list)
        for r in replacements: grouped[cell(r)].append(r)
        for key, new in grouped.items():
            old = [r for r in rows if cell(r) == key]
            ids = [identity(r) for r in new]
            assert old and len(ids) == len(set(ids)) and set(map(identity, old)) == set(ids), "replacement coverage differs"
            assert all(r.get("codex_home") == "isolated" and r.get("cli", "codex") == "codex" for r in new), "replacement is not isolated"
            rows = [r for r in rows if cell(r) != key] + new
    return rows


TERRA_L7_FOLLOWUP = "2026-11-02-terra-followup-function.jsonl"  # standard-tier terra61 L7 (p13-p15, repeats 1-5) plus p04 repeats 16-35, PLAN.md deviation 26
TERRA_L7_CONFIGS = ("terra61-low", "terra61-high")


def function_rows():
    # Clean-home replacements apply only to repo tasks.
    from bench import problems
    def compute():
        rows = [dict(row, phase="hard") if name == "2026-11-02-terra-l7-fast-function.jsonl" else row
                for name in SOURCES["main"] for row in _sourced(os.path.join(RES, name))
                if row["config"] not in INKLING_CONFIGS + (COLAB_CONFIG,)  # Inkling has its own block (inkling_rows, colab_rows), outside the per-config statistics
                and name not in ("2026-11-02-terra-priority-function.jsonl", "2026-11-02-terra-l7-fast-function.jsonl")
                or (row["config"] in ("terra61-low-fast", "terra61-high-fast")
                    and row["problem"] in (problems.HARD if name == "2026-11-02-terra-l7-fast-function.jsonl" else problems.MAIN) and row["repeat"] in range(1, 6))]
        # The follow-up file's L7 rows join the L7 set the same way (relabelled in memory; raw rows untouched).
        # Its p04 repeats 16-35 and its sol61-high rows stay out: they are the Terra appendix's noise check.
        return rows + [dict(row, phase="hard") for row in _sourced(os.path.join(RES, TERRA_L7_FOLLOWUP))
                       if row["config"] in TERRA_L7_CONFIGS and row["problem"] in problems.HARD and row["repeat"] in range(1, 6)]
    return _memoized("function", tuple(SOURCES["main"]) + (TERRA_L7_FOLLOWUP,), compute)


def inkling_rows():
    return _memoized("inkling", SOURCES["main"], lambda: [r for name in SOURCES["main"] for r in _sourced(os.path.join(RES, name)) if r["config"] in INKLING_CONFIGS])


def colab_rows():
    """The Colab L4 lane, kept apart from inkling_rows: the ladder sums every row it is handed per task, and the CPU rows are priced from box-hours."""
    return _memoized("colab", SOURCES["main"], lambda: [r for name in SOURCES["main"] for r in _sourced(os.path.join(RES, name)) if r["config"] == COLAB_CONFIG])


INKLING_64K = os.path.join(ROOT, "reruns", "2026-12-03", "inkling-colab-l4-64k-function.jsonl")  # the Colab lane again at a 63,488 cap (PLAN.md deviation 38)
INKLING_64K_CONFIG = "inkling2mini-colab-l4-64k"


def inkling_64k_rows():
    """The 63,488-cap Colab rerun, one try per task. Read at report time only: the file sits outside results/ and no row is copied."""
    rows = [json.loads(line) for line in read_bytes(INKLING_64K).decode("utf-8").split("\n") if line.strip()] if os.path.exists(INKLING_64K) else []
    return [r for r in rows if r["config"] == INKLING_64K_CONFIG and r["repeat"] == 1 and not r.get("is_error")]


def cut_split(rows):
    """Finished and cut counts for a one-try lane, under the same not_measured rule as every other lane."""
    cut = sorted(r["problem"] for r in rows if not_measured(r))
    return {"finished": len(rows) - len(cut), "finished_passes": sum(r["passed"] for r in rows if not not_measured(r)), "cut": len(cut), "cut_problems": cut}


def inkling_ladder_rows(rows=None):
    """The retry ladder as one lane, one row per task: it passes if any stage passed, and its time is the sum over the stages that ran it."""
    rows = inkling_rows() if rows is None else rows
    by = {}
    for r in rows: by.setdefault(r["problem"], []).append(r)
    out = []
    for _p, rr in sorted(by.items()):
        prim = next(r for r in rr if r["config"] == INKLING_CONFIGS[0])
        last = max(rr, key=lambda r: INKLING_CONFIGS.index(r["config"]))  # the last stage that ran the task decides whether the ladder finished it
        won = any(r["passed"] for r in rr)
        out.append(dict(prim, config=INKLING_LADDER, passed=won, wall_s=sum(r["wall_s"] for r in rr),
                        in_tok=sum(r["in_tok"] for r in rr), out_tok=sum(r["out_tok"] for r in rr), outcome="pass" if won else last["outcome"],
                        finish_reason="stop" if won else last.get("finish_reason"), max_tokens=None))
    return out


def agentic_rows():
    paths = (os.path.basename(AGENT), "2026-10-25-isolated-agentic.jsonl")
    return _memoized("agentic", paths, lambda: selected_rows(_sourced(AGENT), ("agentic",), ("config",), ("task", "repeat")))


AGENTIC_SETS = (("original run", "2026-10-22b-agentic.jsonl"), ("isolated rerun", "2026-10-25-isolated-agentic.jsonl"),
                ("Grok repo tasks", "2026-10-27-grok-agentic.jsonl"))


def agentic_counts():
    """Both pass rules per config for each repo-task file, from the raw rows: hidden = our hidden tests pass; complete =
    hidden and visible tests both pass (older rows lack task_complete, so it is derived), plus failed visible tests per red run."""
    out = {}
    for label, name in AGENTIC_SETS:
        rows = load(os.path.join(RES, name)); d = {}
        for c in sorted({r["config"] for r in rows}):
            rr = [r for r in rows if r["config"] == c]
            done = [bool(r.get("task_complete", r["visible_pass"] and r["hidden_pass"])) for r in rr]
            d[c] = {"n": len(rr), "hidden_pass": sum(bool(r["hidden_pass"]) for r in rr), "task_complete": sum(done),
                    "red_visible": sorted((r["task"], r["repeat"], r["visible"]["failed"]) for r, ok in zip(rr, done, strict=True) if not ok)}
        out[label] = {"file": "results/" + name, "configs": d}
    return out


def rescue_rows():
    return _memoized("rescue", ("appendix/luna_rescue.jsonl",), lambda: load(os.path.join(RES, "appendix", "luna_rescue.jsonl")))


def harness_rows(rows=None):
    if rows is None: rows = load(os.path.join(RES, "appendix", "harness_bias.jsonl"))
    return rows


def _prices():
    path = os.path.join(RES, "prices.json")
    try:
        return json.loads(read_bytes(path))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read {os.path.relpath(path, ROOT)}: {exc}")


PRICES_ALL = _prices()
PRICES = PRICES_ALL["models"]


FAST_CONFIGS = ("sol61-high-fast", "astra-medium-fast", "terra61-low-fast", "terra61-high-fast", "astra-low-fast", "astra-high-fast", *CODEX62_CONFIGS, "astra63-medium-fast", "astra63-high-fast", TIMED_FAST)  # Codex priority tier: billed at the published fast-mode multiplier


def cost(r):
    """Cost with the fast-mode multiplier applied to priority-tier configs; list_cost is the unscaled price."""
    return scale(list_cost(r), fast_mult(r))


def not_measured(r):
    """A generation stopped by the runner, not a solution that failed grading."""
    if r.get("phase") == "warmup":  # one rule for every lane (PLAN.md deviation 44 ends the Inkling carve-out of deviation 42)
        return None
    if r.get("finish_reason") == "length":
        return "output cap"
    error = r.get("error") if isinstance(r.get("error"), str) else ""
    if r.get("is_error") and ("wall cap" in error
                              or (r.get("cli") == "grok" and r.get("outcome") == "timeout"
                                  and "timed out after 1200 seconds" in error)):
        return "wall limit"
    return None


def cut_fields(reasons, passes, dollars, problems=()):
    """Keep the original denominator and price alongside any corrected aggregate; problems names the cells that were dropped."""
    counts = Counter(reasons)
    if not counts:
        return {}
    return {"not_measured": sum(counts.values()), "not_measured_reasons": dict(sorted(counts.items())),
            "not_measured_problems": sorted({p.split("_")[0] for p in problems}),
            "graded_passes": passes, "graded_n": len(dollars), "graded_pass_rate": round(passes / len(dollars), 4),
            "usd_per_pass_all_calls": usd(dollars, passes)}


def calls_made(v):
    return v.get("graded_n", v["n"])


def finished_text(v, default):
    cuts = {"output cap": "cut at cap", "wall limit": "killed at wall limit"}
    if not v.get("not_measured"):
        return default
    why = ", ".join(f"{n} {cuts[reason]}" for reason, n in v["not_measured_reasons"].items())
    where = f" on {span(v['not_measured_problems'])}" if v.get("not_measured_problems") else ""  # the dropped cells, so the rate is read beside what it left out
    return f"{v['passes']}/{v['n']} finished calls; {why}{where}, not measured"


def list_cost(r):
    """CLI-measured for Claude and Grok; token-price proxy for Codex."""
    if measured(r):
        got = r.get("cost_usd") if r.get("cost_usd") is not None else r.get("total_cost_usd")
        # A killed Grok call returns no bill; the recorded all-call spend excludes unknown charges.
        return 0.0 if got is None and r["cli"] == "grok" and r.get("is_error") else got
    if r.get("is_error") or r["cli"] in ("devin", "agy", "hetzner", "llama.cpp", "llama.cpp-cuda"): return None  # free tiers have no published list price
    p = PRICES[r["model"]]
    return ((r["in_tok"] - r["cached_tok"]) * p["input"] + r["cached_tok"] * p["cached_input"] + r["out_tok"] * p["output"]) / 1e6


def cost_uncached(r):
    """Remove the Codex prompt-cache discount; keep CLI-measured costs unchanged."""
    return scale(_uncached(r), fast_mult(r))


def _uncached(r):
    if measured(r):
        return list_cost(r)
    if r.get("is_error") or r["cli"] in ("devin", "agy", "hetzner", "llama.cpp", "llama.cpp-cuda"): return None
    p = PRICES[r["model"]]
    return (r["in_tok"] * p["input"] + r["out_tok"] * p["output"]) / 1e6


def measured(r):
    return r["cli"].startswith("claude") or r["cli"] == "grok"


def usd(values, divisor=1, digits=6):
    values = list(values)
    if not divisor or any(v is None for v in values): return None
    total = sum(values) / divisor
    return round(total, digits) if digits is not None else total


def money(value):
    """The page's one $ format (analysis.dataset.usd); imported late because dataset imports this module."""
    from analysis.dataset import usd
    return usd(value)


def scale(value, factor):
    return None if value is None else value * factor


def ci_text(k, n, ci, clusters):
    """Bootstrap CI, except when every attempt passed: the bootstrap then collapses to 100-100, so report the exact
    one-sided 95% lower bound 0.05^(1/m) over the m problems or tasks. Using clusters, not attempts, keeps it conservative
    when attempts at one problem are correlated."""
    if n and k == n:
        return f"≥{pct(0.05 ** (1 / clusters))} (all passed)"
    return f"{pct(ci[0])}–{pct(ci[1])}"


def ci_clusters(v, default):
    """Problems behind a row's interval. A row with cut calls counts only the problems with a finished call, so a cap-limited lane
    never borrows the bound of a full ladder."""
    if v.get("not_measured"):
        return sum(1 for t in v["tries_by_problem"].values() if t)
    return len(v.get("by_problem") or ()) or default


def cells(rows, rungs=None):
    c = defaultdict(list)
    for r in rows:
        if rungs is None or r["rung"] in rungs:
            c[r["problem"]].append(1 if r["passed"] else 0)
    return dict(c)


def prefill_hier_boot(row_groups):
    """Warm the hier_boot cache for config_block calls, computing distinct cells across processes."""
    from analysis.stats import hier_boot_many
    wanted = []
    for rr in row_groups:
        observed = cells([r for r in rr if not not_measured(r)])
        if observed: wanted.append(observed)
    hier_boot_many(wanted)


def inkling_block(rows):
    """Inkling 2 Mini: the frozen primary run and the labelled secondary retry ladder, from the rows alone (no per-config statistics: stages are 1 to 15 tasks)."""
    by = {c: {r["problem"]: r for r in rows if r["config"] == c} for c in INKLING_CONFIGS}
    prim = by[INKLING_CONFIGS[0]]
    if not prim: return {}
    tasks = sorted(prim)
    stages = [{"config": c, "effort": next(iter(by[c].values()))["effort"], "max_tokens": next(iter(by[c].values()))["max_tokens"],
               "passes": sum(r["passed"] for r in by[c].values()), "n": len(by[c]), "wall_s": round(sum(r["wall_s"] for r in by[c].values()), 1), **cut_split(list(by[c].values())),
               "tasks": {p: {"passed": r["passed"], "outcome": r["outcome"], "wall_s": r["wall_s"], "cut": bool(not_measured(r))} for p, r in sorted(by[c].items())}}
              for c in INKLING_CONFIGS[1:] if by[c]]
    final = {p: any(by[c][p]["passed"] for c in INKLING_CONFIGS if p in by[c]) for p in tasks}
    cum = {p: sum(by[c][p]["wall_s"] for c in INKLING_CONFIGS if p in by[c]) for p in tasks}  # a task's time on the ladder: every stage that ran it
    lad_rows = inkling_ladder_rows(rows)
    return {"n": len(tasks), "primary": {**cut_split(list(prim.values())), "passes": sum(r["passed"] for r in prim.values()), "wall_s": round(sum(r["wall_s"] for r in prim.values()), 1),
            "median_s": statistics.median(r["wall_s"] for r in prim.values()), "max_s": max(r["wall_s"] for r in prim.values()),
            "max_tokens": prim[tasks[0]]["max_tokens"], "effort": prim[tasks[0]]["effort"], "model": prim[tasks[0]]["model"], "cli_version": prim[tasks[0]]["cli_version"],
            "tasks": {p: {"passed": r["passed"], "outcome": r["outcome"], "wall_s": r["wall_s"], "out_tok": r["out_tok"], "finish_reason": r.get("finish_reason"),
                          "gen_tok_per_s": r.get("gen_tok_per_s"), "cut": bool(not_measured(r))} for p, r in prim.items()}},
            "stages": stages, "ladder": {**cut_split(lad_rows), "cut_tasks": {r["problem"]: bool(not_measured(r)) for r in lad_rows}, "passes": sum(final.values()), "tasks": final, "task_wall_s": cum, "median_s": statistics.median(cum.values()), "max_s": max(cum.values()),
            "wall_s": round(sum(r["wall_s"] for c in INKLING_CONFIGS for r in by[c].values()), 1)}}


def colab_block(rows):
    """Colab L4 lane summary, same shape as the CPU primary block."""
    by = {r["problem"]: r for r in rows}
    return {**cut_split(rows), "passes": sum(r["passed"] for r in rows), "n": len(rows), "wall_s": round(sum(r["wall_s"] for r in rows), 1), "median_s": statistics.median(r["wall_s"] for r in rows),
            "max_s": max(r["wall_s"] for r in rows), "max_tokens": rows[0]["max_tokens"], "effort": rows[0]["effort"], "model": rows[0]["model"], "cli_version": rows[0]["cli_version"],
            "gen_tok_per_s": statistics.median(r["gen_tok_per_s"] for r in rows),
            "tasks": {p: {"passed": r["passed"], "outcome": r["outcome"], "wall_s": r["wall_s"], "out_tok": r["out_tok"], "finish_reason": r.get("finish_reason"),
                          "gen_tok_per_s": r.get("gen_tok_per_s"), "cut": bool(not_measured(r))} for p, r in sorted(by.items())}}


def config_block(rows):
    walls = [r["wall_s"] for r in rows]; dollars = [cost(r) for r in rows]
    finished = [r for r in rows if not not_measured(r)]; passes = sum(r["passed"] for r in finished)
    observed = cells(finished)
    pt, lo, hi = hier_boot(observed) if observed else (0, 0, 0)
    by_rung = {}
    for g in sorted({r["rung"] for r in rows}):
        rr = [r for r in finished if r["rung"] == g]
        by_rung[f"L{g}"] = {"passed": sum(r["passed"] for r in rr), "n": len(rr)}
    broke = next((k for k, v in by_rung.items() if v["n"] and v["passed"] / v["n"] <= BREAK_AT), None)
    outcomes = defaultdict(int)
    for r in finished: outcomes[r["outcome"]] += 1
    l12 = [r for r in finished if r["rung"] in (1, 2)]
    cuts = cut_fields((reason for r in rows if (reason := not_measured(r))), sum(r["passed"] for r in rows), dollars,
                      [r["problem"] for r in rows if not_measured(r)])
    if cuts:
        cuts["tries_by_problem"] = {p: len(observed.get(p, ())) for p in sorted({r["problem"] for r in rows})}
    return {
        **cuts, "cli": rows[0]["cli"], "model": rows[0]["model"], "effort": rows[0]["effort"], "n": len(finished), "passes": passes,
        "pass_at_1": round(pt, 4), "ci95": [round(lo, 4), round(hi, 4)], "by_rung": by_rung, "breaking_point": broke,
        "outcomes": dict(outcomes),
        "latency_s": {"median": round(statistics.median(walls), 2), "p25": round(statistics.quantiles(walls, n=4)[0], 2), "p75": round(statistics.quantiles(walls, n=4)[2], 2), "p90": round(p90(walls), 2), "max": round(max(walls), 2)},
        "tokens_mean": {k: round(statistics.mean(r[k] or 0 for r in rows)) for k in ("in_tok", "cached_tok", "out_tok", "reasoning_tok")},
        "input_floor": min((r["in_tok"], r["cached_tok"]) for r in rows),
        "usd_per_call": usd(dollars, len(dollars)), "usd_total": usd(dollars, digits=4),
        "usd_per_pass": usd(map(cost, finished), passes),
        "usd_per_pass_L1_L2": usd(map(cost, l12), sum(r["passed"] for r in l12)) if l12 and any(r["passed"] for r in l12) else None,
        "pass_L1_L2": [sum(r["passed"] for r in l12), len(l12)],
        "cost_kind": "free-tier" if rows[0]["cli"] == "hetzner" else "unmetered" if rows[0]["cli"] in ("devin", "agy") else "measured" if measured(rows[0]) else "proxy",
    }


def pareto(points):
    """Configs not dominated on ($ per pass, pass@1): no other config is at least as cheap and at least as accurate,
    and strictly better on one of the two."""
    out = []
    for a, (x, y) in points.items():
        if not any((x2 <= x and y2 >= y) and (x2 < x or y2 > y) for b, (x2, y2) in points.items() if b != a):
            out.append(a)
    return sorted(out, key=lambda k: points[k][0])


def agentic_block(rows):
    out = {}
    for c in sorted({r["config"] for r in rows}):
        rr = [r for r in rows if r["config"] == c]
        by_task = {}
        for t in sorted({r["task"] for r in rr}):
            tt = [r for r in rr if r["task"] == t]
            by_task[t] = {"hidden_pass": sum(r["hidden_pass"] for r in tt), "n": len(tt),
                          "hidden_tests": [f"{r['hidden']['passed']}/{r['hidden']['passed'] + r['hidden']['failed']}" for r in tt]}
        pt, lo, hi = hier_boot({t: [1 if r["hidden_pass"] else 0 for r in rr if r["task"] == t] for t in by_task})
        dollars = [cost(r) for r in rr]; walls = [r["wall_s"] for r in rr]
        out[c] = {
            "cli": rr[0]["cli"], "model": rr[0]["model"], "n": len(rr), "hidden_pass": sum(r["hidden_pass"] for r in rr),
            "hidden_pass_rate": round(pt, 4), "ci95": [round(lo, 4), round(hi, 4)],
            "visible_pass": sum(r["visible_pass"] for r in rr), "task_complete": sum(bool(r.get("task_complete", r["visible_pass"] and r["hidden_pass"])) for r in rr), "own_tests_written": sum(r["own_tests"] for r in rr),
            "tests_tampered_runs": sum(bool(r["tests_tampered"]) for r in rr), "delegate_calls": sum(r.get("delegate_calls") or 0 for r in rr),
            "errors": sum(r["is_error"] for r in rr), "by_task": by_task,
            "latency_s": {"median": round(statistics.median(walls), 1), "p90": round(p90(walls), 1)},
            "input_floor": min((r["in_tok"], r["cached_tok"]) for r in rr),
            "tokens_mean": {k: round(statistics.mean(r[k] or 0 for r in rr)) for k in ("in_tok", "cached_tok", "out_tok")},
            "usd_per_run": usd(dollars, len(dollars), 5), "usd_total": usd(dollars, digits=4),
            "usd_per_hidden_pass": usd(dollars, sum(r["hidden_pass"] for r in rr), 5) if any(r["hidden_pass"] for r in rr) else None,
            "cost_kind": "measured" if rr[0]["cli"] == "claude" else "proxy",
        }
    return out


def failures(rows):
    """Problems x configs, for every problem at least one config failed at least once. Each cell: passes, attempts and
    the outcome of each failed attempt (wrong answer, crash, timeout, no code)."""
    order = BASE + sorted({r["config"] for r in rows} - set(BASE))
    out = {}
    for p in sorted({r["problem"] for r in rows}):
        pr = [r for r in rows if r["problem"] == p]
        if all(r["passed"] for r in pr): continue
        cell = {}
        for c in order:
            cr = [r for r in pr if r["config"] == c]
            if cr:
                fails = defaultdict(int)
                for r in cr:
                    if not r["passed"]: fails[r["outcome"]] += 1
                cell[c] = {"passed": sum(r["passed"] for r in cr), "n": len(cr), "fails": dict(fails)}
        out[p] = {"rung": pr[0]["rung"], "cells": cell}
    return out


def priority_codex(r):
    return r.get("cli", "").startswith("codex") and (r.get("service_tier") or "").startswith("priority")


def pilot_reprice():
    """The pilot priced priority-tier Codex rows at 1.5x list; the published multiplier is 2x. Recompute both."""
    mult = _prices()["fast_mode_multiplier"]
    rows = [r for r in load(PILOT) if priority_codex(r)]
    base = sum(list_cost(r) for r in rows)
    # Before F, dataset._mult applied the multiplier only to phase == "pilot".
    already = sum(r["phase"] == "pilot" for r in rows)
    return {"rows": len(rows), "newly_multiplied_rows": len(rows) - already, "previously_multiplied_rows": already,
            "usd_at_1_5x": round(1.5 * base, 4), "usd_at_2x": round(mult * base, 4), "multiplier_source": "results/prices.json"}


def pilot_block():
    """Pilot (2026-10-22) per config. Each cell carries its n; n differs between configs (3 to 19 runs), so the table flags n != 9."""
    rows = load(PILOT); out = {}
    mult = _prices()["fast_mode_multiplier"]
    for c in dict.fromkeys(r["config"] for r in rows):
        rr = [r for r in rows if r["config"] == c]
        dollars = [r["cost_usd"] if r["cli"].startswith("claude") else scale(cost(r), mult if priority_codex(r) else 1) for r in rr]
        out[c] = {"cli": rr[0]["cli"], "model": rr[0]["model"], "effort": rr[0]["effort"], "passes": sum(bool(r["passed"]) for r in rr), "n": len(rr),
                  "problems": len({r["problem"] for r in rr}), "service_tier": rr[0].get("service_tier"), "ladder": rr[0]["phase"] == "ladder",
                  "input_floor": min(r["in_tok"] for r in rr), "median_s": round(statistics.median(r["wall_s"] for r in rr), 2),
                  "usd_per_call": usd(dollars, len(dollars))}
    return out


def pilot_fast():
    """Codex fast mode (priority tier) against the default tier: same model, harness and pilot problems, 3 rounds each."""
    rows = load(PILOT); mult = _prices()["fast_mode_multiplier"]
    probs = {r["problem"] for r in rows if r["config"] == "sol61-low-defa"}; out = {}
    for name, d, f in (("sol61-low", "sol61-low-defa", "sol61-low-prio"), ("luna-low", "luna-low-defa", "luna-low")):
        for tier, c, m in (("default", d, 1), ("fast", f, mult)):
            rr = [r for r in rows if r["config"] == c and r["problem"] in probs]
            out[f"{name}/{tier}"] = {"passes": sum(bool(r["passed"]) for r in rr), "n": len(rr), "median_s": round(statistics.median(r["wall_s"] for r in rr), 2),
                                     "usd_per_call": usd((scale(cost(r), m) for r in rr), len(rr))}
    return out


def fast_mult(r):
    """Priority-tier (fast mode) calls bill at the published multiplier."""
    return PRICES_ALL["fast_mode_multiplier"] if r["config"] in FAST_CONFIGS else 1


def fastmode_block(rows):
    """sol61-high in fast mode (priority tier) and at xhigh effort on the rescue set, against a default-tier sol61-high control run alongside them (repeats 6-10)."""
    out = {}
    for c in ("sol61-high", "sol61-high-fast", "sol61-xhigh"):
        rr = [r for r in rows if r["phase"] == "fastmode" and r["config"] == c]
        if not rr: continue
        ps = sum(r["passed"] for r in rr)
        out[c] = {"passes": ps, "n": len(rr), "repeats": sorted({r["repeat"] for r in rr}), "median_s": round(statistics.median(r["wall_s"] for r in rr), 2),
                  "out_median": statistics.median(r["out_tok"] for r in rr), "usd_per_pass": usd(map(cost, rr), ps),
                  "usd_per_pass_list": usd(map(list_cost, rr), ps)}
    return out


def trim_block():
    """Codex input-floor probe on the pilot problems: per trim level, and the 3x3 pair step against haiku-low (tools off)."""
    rows = load(TRIM); out = {"floor": {}, "pair": {}}
    for r in rows:
        if r["step"] == "floor":
            out["floor"][r["config"]] = {"in_tok": r["in_tok"], "cached_tok": r["cached_tok"], "passed": r["passed"]}
    for c in dict.fromkeys(r["config"] for r in rows if r["step"] == "pair"):
        # the floor step's fizzbuzz round-1 call has the same cache key as the pair step's, so it is the same call and counts here
        rr = [r for r in rows if r["config"] == c]; dollars = [cost(r) for r in rr]
        out["pair"][c] = {"cli": rr[0]["cli"], "model": rr[0]["model"], "level": rr[0].get("level"), "passes": sum(r["passed"] for r in rr), "n": len(rr),
                          "errors": sum(bool(r["is_error"]) for r in rr), "uncached_calls": sum(r["cached_tok"] == 0 for r in rr), "in_median": round(statistics.median(r["in_tok"] for r in rr)),
                          "in_min": min(r["in_tok"] for r in rr), "cached_median": round(statistics.median(r["cached_tok"] or 0 for r in rr)),
                          "out_median": round(statistics.median(r["out_tok"] for r in rr)), "median_s": round(statistics.median(r["wall_s"] for r in rr), 2),
                          "p90_s": round(p90([r["wall_s"] for r in rr]), 2), "usd_per_call": usd(dollars, len(dollars)),
                          "cost_kind": "measured" if rr[0]["cli"] == "claude" else "proxy"}
    return out


def build():
    """Everything summarize writes, computed in memory: (summary, tables.md text, manifest). make audit calls this too."""
    rows = function_rows(); agent = agentic_rows()
    main_rows = [r for r in rows if r["phase"] == "main" and r["config"] not in GROK_CONFIGS]
    s = {"generated_from": sorted({r["_file"] for r in rows + agent}), "configs": {}, "phases": {}}
    for ph in sorted({r["phase"] for r in rows}):
        s["phases"][ph] = len([r for r in rows if r["phase"] == ph])
    base_groups = [(c, [r for r in main_rows if r["config"] == c]) for c in BASE]
    gr = [r for r in rows if r["config"] in GROK_CONFIGS and r["phase"] in ("main", "exploratory") and r["repeat"] <= 5]
    first = [r for r in gr if r.get("_file", FIRST_GROK_FILE) == FIRST_GROK_FILE]
    xr = [r for r in rows if (r["phase"] == "exploratory" and r["config"] not in GROK_CONFIGS + INKLING_CONFIGS)
          or (r["phase"] == "calibration" and r["config"] in HETZNER_CONFIGS)]
    xr_rows = [(c, [r for r in rows if r["config"] == c and (r["phase"] in ("exploratory", "escalation") or (r["phase"] == "fastmode" and c == "sol61-high-fast")
               or (r["phase"] == "calibration" and c in HETZNER_CONFIGS))]) for c in sorted({r["config"] for r in xr})]
    hr = [r for r in rows if r["phase"] == "hard"]
    hr_groups = [(c, [r for r in hr if r["config"] == c]) for c in sorted({r["config"] for r in hr}, key=lambda c: (-sum(r["passed"] for r in hr if r["config"] == c), c))]
    blocks = [rr for _, rr in base_groups if rr] + [rr for _, rr in xr_rows] + [rr for _, rr in hr_groups]
    if gr:
        blocks += [[r for r in gr if r["config"] == c] for c in GROK_CONFIGS]
        blocks += [[r for r in first if r["config"] == c] for c in GROK_CONFIGS]
    prefill_hier_boot(blocks)
    for c, rr in base_groups:
        if rr: s["configs"][c] = config_block(rr)
    s["problems"] = {}
    for p in sorted({r["problem"] for r in main_rows}):
        s["problems"][p] = {"rung": next(r["rung"] for r in main_rows if r["problem"] == p),
                            **{c: sum(r["passed"] for r in main_rows if r["problem"] == p and r["config"] == c) for c in BASE}}
    paired_jobs = []; paired_meta = []
    for a, b in PAIRS:
        ca = cells([r for r in main_rows if r["config"] == a]); cb = cells([r for r in main_rows if r["config"] == b])
        if ca and cb:
            paired_jobs.append((ca, cb)); paired_meta.append((a, b))
    esc = [r for r in rows if r["phase"] == "escalation"]
    esc_jobs = []; esc_meta = []
    for c in sorted({r["config"] for r in esc}):
        er = [r for r in esc if r["config"] == c]; probs = sorted({r["problem"] for r in er}); base = ESCALATE[c]
        br = [r for r in main_rows if r["config"] == base and r["problem"] in probs]
        esc_jobs.append((cells(er), cells(br))); esc_meta.append((c, er, probs, base, br))
    s["paired"] = []; s["escalation"] = []
    if gr:
        s["grok"] = {}
        for c in GROK_CONFIGS:
            rr = [r for r in gr if r["config"] == c]
            if rr:
                blk = config_block(rr)
                blk["by_problem"] = {p: sum(r["passed"] for r in rr if r["problem"] == p) for p in sorted({r["problem"] for r in rr})}
                s["grok"][c] = blk
        # The earlier 2-repeat run on p01-p06 (2026-10-26), kept as its own labelled block.
        s["grok_first"] = {}
        for c in GROK_CONFIGS:
            rr = [r for r in first if r["config"] == c]
            if rr:
                blk = config_block(rr)
                blk["by_problem"] = {p: sum(r["passed"] for r in rr if r["problem"] == p) for p in sorted({r["problem"] for r in rr})}
                s["grok_first"][c] = blk
    s["exploratory"] = {}
    s["hetzner"] = {}
    xr_groups = []
    for c, rr in xr_rows:
        # an exploratory config that the escalation step already ran on some problems reuses those cached calls
        blk = config_block(rr); blk["vs"] = []
        xr_groups.append((c, rr, blk))
    xr_jobs = []; xr_meta = []
    for c, rr, blk in xr_groups:
        if not blk.get("not_measured"):
            cr = cells(rr)
            for base in ("luna-low", "haiku-low", "luna-medium"):
                cb = cells([r for r in main_rows if r["config"] == base])
                if cb:
                    xr_jobs.append((cr, cb)); xr_meta.append((c, base))
    boot_results = paired_boot_many(paired_jobs + esc_jobs + xr_jobs)
    boot_iter = iter(boot_results)
    for (a, b) in paired_meta:
        d, lo, hi, n = next(boot_iter)
        s["paired"].append({"a": a, "b": b, "diff": round(d, 4), "ci95": [round(lo, 4), round(hi, 4)], "problems": n})
    for c, er, probs, base, br in esc_meta:
        d, lo, hi, n = next(boot_iter)
        s["escalation"].append({"config": c, "vs": base, "problems": probs, "passes": sum(r["passed"] for r in er), "n": len(er),
                                "base_passes": sum(r["passed"] for r in br), "base_n": len(br), "diff": round(d, 4), "ci95": [round(lo, 4), round(hi, 4)],
                                "median_latency_s": round(statistics.median(r["wall_s"] for r in er), 2),
                                "usd_total": usd(map(cost, er), digits=4), "cost_kind": "measured" if er[0]["cli"] == "claude" else "proxy"})
    vs_by_config = {c: [] for c, _, _ in xr_groups}
    for (c, base) in xr_meta:
        d, lo, hi, n = next(boot_iter)
        vs_by_config[c].append({"b": base, "diff": round(d, 4), "ci95": [round(lo, 4), round(hi, 4)], "problems": n})
    for c, rr, blk in xr_groups:
        blk["vs"] = vs_by_config[c]
        blk["usd_per_pass_uncached"] = usd((cost_uncached(r) for r in rr if not not_measured(r)), blk["passes"])
        blk["by_problem"] = {p: sum(r["passed"] for r in rr if r["problem"] == p) for p in sorted({r["problem"] for r in rr})}  # heatmap columns
        if c in AGY_CONFIGS + CODEX62_PARTIAL + ("astra63-medium", "astra63-high"): blk["tries_by_problem"] = {p: sum(r["problem"] == p for r in rr) for p in blk["by_problem"]}  # partial ladder: the heatmap cell says passes/tries
        (s["hetzner"] if c in HETZNER_CONFIGS else s["exploratory"])[c] = blk
    s["inkling"] = inkling_block(inkling_rows())
    if s["inkling"] and colab_rows(): s["inkling"]["colab"] = colab_block(colab_rows())
    if s["inkling"] and inkling_64k_rows(): s["inkling"]["colab64k"] = colab_block(inkling_64k_rows())
    s["hard"] = {}
    for c, rr in hr_groups:
        blk = config_block(rr)
        blk["by_problem"] = {p: sum(r["passed"] for r in rr if r["problem"] == p) for p in sorted({r["problem"] for r in rr})}
        if c in AGY_CONFIGS + CODEX62_PARTIAL + ONE_PASS_CONFIGS + ("astra63-medium", "astra63-high"): blk["tries_by_problem"] = {p: sum(r["problem"] == p for r in rr) for p in blk["by_problem"]}  # partial L7 (quota stop): cells say passes/tries
        s["hard"][c] = blk
    s["failures"] = failures([r for r in rows if r["config"] not in GROK_CONFIGS and r["config"] not in DEVIN_CONFIGS + DEVIN_FLASH + AGY_CONFIGS + RAW_API_CONFIGS + CODEX62_CONFIGS and
                              (r["phase"] in ("main", "exploratory", "escalation", "hard")
                               or (r["phase"] == "fastmode" and r["config"] == "sol61-high-fast"))])  # full-ladder configs only
    cfg = s["configs"]
    s["pareto"] = pareto({c: (v["usd_per_pass"], v["pass_at_1"]) for c, v in cfg.items() if v["usd_per_pass"] and not v.get("not_measured")})
    s["agentic"] = agentic_block(agent) if agent else {}
    s["agentic_counts"] = agentic_counts()
    s["pilot_reprice"] = pilot_reprice()
    s["pilot"] = pilot_block()
    s["pilot_fast"] = pilot_fast()
    s["trim"] = trim_block()
    s["fastmode"] = fastmode_block(rows)
    claude_all = [r for r in rows if r["cli"] == "claude"] + [r for r in agent if r["cli"] == "claude"]
    s["spend"] = {"claude_measured_usd": usd((r.get("cost_usd") for r in claude_all), digits=4),
                  "claude_function_usd": usd((r.get("cost_usd") for r in rows if r["cli"] == "claude"), digits=4),
                  "claude_agentic_usd": usd((r.get("cost_usd") for r in agent if r["cli"] == "claude"), digits=4),
                  "codex_proxy_usd": usd((cost(r) for r in rows + agent if r["cli"] == "codex"), digits=4),
                  "codex_fastmode_usd": usd((cost(r) for r in rows if r["phase"] == "fastmode"), digits=4),
                  "calls": {"function": len(rows), "agentic": len(agent)}}
    if gr: s["spend"]["grok_measured_usd"] = usd(map(cost, gr), digits=4)
    s["hypotheses"] = hypotheses(s)
    return s, tables(s), manifest(rows, agent, s)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args([] if argv is None else argv)
    from bench.run import write_file_atomic
    s, tab, man = build()
    write_file_atomic(os.path.join(RES, "report", "tables.md"), tab)
    write_file_atomic(os.path.join(RES, "manifest.json"), json.dumps(man, indent=1))
    print(f"summary: {s['phases'].get('main', 0)} main rows, {s['phases'].get('escalation', 0)} escalation rows, {len(load(AGENT))} agentic rows -> results/report/tables.md (dataset.json is the only number file)")


def manifest(rows, agent, s):
    """What produced the rows: CLI versions, harness flags, models, lanes, dates, call counts, errors (verbatim)."""
    from bench import run as R
    from bench.agentic import run as A
    allr = rows + agent
    errs = [{"key": r["key"][:12], "config": r["config"], "error": r["error"]} for r in allr if r.get("is_error") or r.get("error")]
    out = {"experiment": "2026-10-22b", "pre_registration": "PLAN.md (committed before any model call)",
            "cli_versions": sorted({f"{r['cli']} {r['cli_version']}" for r in allr}),
            "configs": {c: {"cli": v[0], "model": v[1], "effort": v[2]} for c, v in R.CONFIGS.items() if any(r["config"] == c for r in allr)},
            "flags": {"function": {"claude": R.CLAUDE_FLAGS, "codex": R.CODEX_FLAGS}, "agentic": {"claude": A.CLAUDE_FLAGS, "codex": A.CODEX_FLAGS}},
            "lanes": sorted({r["lanes"] for r in allr if r.get("lanes")}),
            "first_call_utc": min(r["ts"] for r in allr) if allr else None, "last_call_utc": max(r["ts"] for r in allr) if allr else None,
            "rows_by_phase": s["phases"], "agentic_runs": len(agent), "claude_budget_cap_usd": R.CLAUDE_BUDGET_USD, "spend": s["spend"],
            "errors": errs, "prices": "results/prices.json", "generated_from": s["generated_from"], "exploratory": exploratory_manifest()}
    out["models_ran"] = sorted({r["model"] for r in allr if r.get("model")})
    for c, v in s.get("grok", {}).items():
        out["configs"][c] = {k: v[k] for k in ("cli", "model", "effort")}
    return out


def exploratory_manifest():
    """Provenance for exploratory inputs, including the post-hoc appendix and pilots."""
    import glob
    from bench.arms import BUILDERS, PLANNER
    from bench.arms import CONFIGS

    def entry(path, rows, script, configs=None, models=None):
        if configs is None:
            configs = {r["config"] for r in rows if r.get("config")}
            if not configs:
                configs = {"/".join(x for x in (r.get("pipeline"), r.get("builder")) if x) for r in rows}
        out = {"file": os.path.relpath(path, ROOT), "configs": sorted(configs),
               "producing_script": script}
        if any("ts" in r for r in rows):
            stamps = [r["ts"] for r in rows if r.get("ts")]
            if stamps:
                from datetime import datetime
                stamp_key = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))
                out.update(first_timestamp=min(stamps, key=stamp_key), last_timestamp=max(stamps, key=stamp_key))
        versions = sorted({f"{k}={r[k]}" for r in rows for k in ("claude_cli", "codex_cli", "cli_version") if r.get(k)})
        if versions: out["cli_versions"] = versions
        if models is not None: out["models_efforts"] = models
        return out

    out = {}
    paths = [TRIM] + sorted(glob.glob(os.path.join(RES, "2026-10-22-pilot*.jsonl")))
    scripts = {TRIM: "bench/trim_probe.py", PILOT: "bench/pilot/bench.py",
               os.path.join(RES, "2026-10-22-pilot-agentic.jsonl"): "bench/pilot/agentic/e2e.py"}
    for path in paths:
        rr = load(path)
        if os.path.exists(path): out[os.path.relpath(path, ROOT)] = entry(path, rr, scripts.get(path, "none: rows only"))
    appendix = os.path.join(RES, "appendix", "luna_rescue.jsonl")
    grouped = defaultdict(list)
    for r in load(appendix):
        arm = r.get("arm", "unknown")
        # Historical B contains the two separately configured B1/B2 arms.
        if arm == "B": arm = next((x for x in ("B1", "B2") if str(r.get("config", "")).endswith(x)), "B")
        grouped[arm].append(r)
    for arm, rr in sorted(grouped.items()):
        key = f"{os.path.relpath(appendix, ROOT)}#{arm}"
        script = {"F": "bench/plan_first.py", "G": "bench/gated_repair.py"}.get(arm, "none: rows only")
        models = None
        if arm == "F": models = {"planner": {"model": PLANNER[0], "effort": PLANNER[1]},
                                  "builders": {c: {"model": v[0], "effort": v[1]} for c, v in BUILDERS.items()}}
        if arm == "G": models = {c: {"model": v[0], "effort": v[1]} for c, v in CONFIGS.items()}
        out[key] = entry(appendix, rr, script, models=models)
    return out


def hypotheses(s):
    cfg = s["configs"]; h = {}
    if not cfg: return h
    l12 = {c: v["pass_L1_L2"] for c, v in cfg.items()}
    h["H1"] = {"claim": "every base config >= 80% on L1-L2", "holds": all(n and p / n >= 0.8 for p, n in l12.values()),
               "data": {c: f"{p}/{n}" for c, (p, n) in l12.items()}}
    bp = {c: v["breaking_point"] for c, v in cfg.items()}
    pairs = [(a, b) for a, b in [("haiku-low", "haiku-medium"), ("luna-low", "luna-medium")] if a in bp and b in bp]
    rank = lambda x: 99 if x is None else int(x[1:])
    tested = []
    for a, b in pairs:
        if bp[a] is None and bp[b] is None:
            continue
        tested.append(bp[b] is None if bp[a] is None else rank(bp[b]) > rank(bp[a]))
    if not tested:
        h["H2"] = {"claim": "within a model, higher effort moves the breaking point up by at least one rung, or removes it", "holds": None, "note": "not testable: no config in these pairs has a breaking point", "data": bp}
    else:
        h["H2"] = {"claim": "within a model, higher effort moves the breaking point up by at least one rung, or removes it", "holds": all(tested), "data": bp}
    perfect = {c: v["usd_per_pass_L1_L2"] for c, v in cfg.items()
               if v["pass_L1_L2"][1] and v["pass_L1_L2"][0] == v["pass_L1_L2"][1]}
    priced = {c: v for c, v in perfect.items() if v is not None}
    h["H3"] = {"claim": "among configs with 100% on L1-L2, luna-low has the lowest $ per pass there",
               "holds": "luna-low" in priced and min(priced, key=priced.get) == "luna-low", "data": perfect}
    if "luna-low" not in perfect and "luna-low" in cfg:
        h["H3"]["note"] = f"luna-low was not 100% on L1-L2 ({'/'.join(map(str, cfg['luna-low']['pass_L1_L2']))}), so it is not in the set"
    low = {c: b for c, b in bp.items() if b is not None and int(b[1:]) <= 5}
    h["H4"] = {"claim": "at least one config breaks at or below L5", "holds": bool(low), "data": bp}
    ag = s.get("agentic") or {}
    codex = [v["input_floor"][0] for v in ag.values() if v["cli"] == "codex"]
    claude = [v["input_floor"][0] for v in ag.values() if v["cli"] == "claude"]
    if codex and claude:
        cx, cl = min(codex), min(claude)
        h["H5"] = {"claim": "agentic Codex min input tokens > Claude's", "holds": cx > cl, "data": {"codex_min_in": cx, "claude_min_in": cl}}
    return h


def pct(x):
    return f"{100 * x:.0f}%"


FAST_COLS = ('sol61-high', 'sol61-high-fast', 'astra-medium', 'astra-medium-fast', 'terra61-low', 'terra61-low-fast', 'terra61-high', 'terra61-high-fast')  # default tier beside fast mode


def tables(s):
    from analysis.dataset import usd as dataset_usd
    L = ["# Tables", "", "Generated by `analysis/summarize.py` from `results/`. Codex $ are proxies (tokens × list price); Claude $ are measured.", ""]
    L += ["## Function track, main run", "", "| config | pass@1 | 95% CI | breaking point | median s | p90 s | $/call | $/pass | $ kind |", "|---|---|---|---|---|---|---|---|---|"]
    for c, v in s["configs"].items():
        L.append(f"| {c} | {pct(v['pass_at_1'])} ({v['passes']}/{v['n']}) | {ci_text(v['passes'], v['n'], v['ci95'], ci_clusters(v, len(s['problems'])))} | {v['breaking_point'] or ('not reached' if c in AGY_CONFIGS else 'none ≤ L6')} | "
                 f"{v['latency_s']['median']} | {v['latency_s']['p90']} | {money(v['usd_per_call'])} | {money(v['usd_per_pass'])} | {v['cost_kind']} |")
    ex = s.get("exploratory") or {}
    fast_cols = {c: ex[c] for c in FAST_COLS if c in ex}  # the Codex pairs: default tier next to fast mode
    L += ["", "## Fast mode (⚡, Codex priority tier) against the default tier: same model and effort", "",
          "Fast-mode $ use the published multiplier (results/prices.json). Main ladder = p01–p12 (L1–L6), 60 calls each; L7 set = p13–p15, 15 calls each.", "",
          "| config | main ladder passed | $/pass | median s | L7 set passed | $/pass | median s |", "|---|---|---|---|---|---|---|"]
    for c, v in fast_cols.items():
        h = s["hard"].get(c)
        L.append(f"| {DISP(c)} | {v['passes']}/{v['n']} | {money(v['usd_per_pass'])} | {v['latency_s']['median']} | "
                 + (f"{h['passes']}/{h['n']} | {money(h['usd_per_pass'])} | {h['latency_s']['median']} |" if h else "not run | – | – |"))
    rungs = sorted({g for v in s["configs"].values() for g in v["by_rung"]})
    byrung = {**s["configs"], **fast_cols}
    L += ["", "## Passes by rung (out of 10: 2 problems × 5 repeats)", "", "| config | " + " | ".join(rungs) + " |", "|---|" + "---|" * len(rungs)]
    for c, v in byrung.items():
        L.append(f"| {DISP(c)} | " + " | ".join(f"{v['by_rung'][g]['passed']}/{v['by_rung'][g]['n']}" for g in rungs) + " |")
    L += ["", "## Passes per problem (out of 5)", "", "| problem | " + " | ".join(DISP(c) for c in byrung) + " |", "|---|" + "---|" * len(byrung)]
    for p, v in s["problems"].items():
        L.append(f"| {plabel(p, v['rung'])} | " + " | ".join(str(v[c]) if c in v else str(fast_cols[c]["by_problem"][p]) for c in byrung) + " |")
    if s.get("grok"):
        cover = {c: len(v["by_problem"]) for c, v in s["grok"].items()}
        wide = max(cover.values())
        part = [c for c in cover if cover[c] < wide]
        L += ["", f"## Grok (all {wide} problems" + (f"; {', '.join(part)} p01–p06 only)" if part else ")") if wide == len(s["problems"])
              else f"## Grok (first half, {wide} of {len(s['problems'])} problems)", "",
              "Exploratory function lane, added 2026-10-26 at operator request and completed 2026-10-28 (PLAN.md deviation 23): "
              "p01–p12 (L1–L6), 5 repeats per problem for every config except grok47-medium, which stayed on p01–p06 and was not extended. "
              "CLI-reported cost; list price not used. Cuts are not measured. Median wall times and total costs include all calls.", "",
              "| config | coverage | passed | $ per pass | total $ | median s |", "|---|---|---|---|---|---|"]
        for c, v in s["grok"].items():
            rate = finished_text(v, f"{pct(v['pass_at_1'])} ({v['passes']}/{v['n']})")
            L.append(f"| {DISP(c)} | {len(v['by_problem'])} of {len(s['problems'])} problems | {rate} | "
                     f"{money(v['usd_per_pass'])}{' (finished calls only)' if v.get('not_measured') else ''} | {money(v['usd_total'])} | {v['latency_s']['median']} |")
    L += ["", "## Paired differences in pass@1 (a − b, same problems)", "", "| a | b | diff | 95% CI |", "|---|---|---|---|"]
    for d in s["paired"]:
        L.append(f"| {d['a']} | {d['b']} | {100 * d['diff']:+.1f} pts | {100 * d['ci95'][0]:+.1f} to {100 * d['ci95'][1]:+.1f} |")
    L += ["", "## Tokens per call (mean) and input floor (minimum over calls)", "", "| config | input | of which cached | output | of which reasoning | input floor (cached) |", "|---|---|---|---|---|---|"]
    for c, v in s["configs"].items():
        t = v["tokens_mean"]
        L.append(f"| {c} | {t['in_tok']} | {t['cached_tok']} | {t['out_tok']} | {t['reasoning_tok']} | {v['input_floor'][0]} ({v['input_floor'][1]}) |")
    if s["escalation"]:
        L += ["", "## Escalation (subset only)", "",
              "The problems were chosen because the base config failed them, so this is a descriptive count on a selected subset, "
              "with no interval: three clusters are too few for a bootstrap, and the base rate is biased low by the selection.", "",
              "| config | vs | problems | passes | base passes | diff |", "|---|---|---|---|---|---|"]
        for e in s["escalation"]:
            L.append(f"| {e['config']} | {e['vs']} | {', '.join(pshort(q) for q in e['problems'])} | {e['passes']}/{e['n']} | {e['base_passes']}/{e['base_n']} | "
                     f"{100 * e['diff']:+.0f} pts |")
    for c, v in {**s.get("exploratory", {}), **s.get("hetzner", {})}.items():
        from bench.run import TRIM_LEVEL
        what = f"Codex trim level {TRIM_LEVEL[c]}" if c in TRIM_LEVEL else "stock harness"
        L += ["", f"## Exploratory, not pre-registered: {DISP(c)} ({what}, {'one repeat on the full ladder' if c in ONE_REPEAT + HETZNER_CONFIGS else 'partial ladder, n per cell in the results table' if c in AGY_CONFIGS else 'full ladder'})", "",
              "By rung: " + ", ".join(f"{g} {b['passed']}/{b['n']}" for g, b in v["by_rung"].items()), "",
              "| config | pass@1 | 95% CI | breaking point | median s | p90 s | mean input | $/call | $/pass | $/pass, no cache discount | $ kind |", "|---|---|---|---|---|---|---|---|---|---|---|",
              f"| {DISP(c)} | {finished_text(v, f'{pct(v["pass_at_1"])} ({v["passes"]}/{v["n"]})')} | {ci_text(v['passes'], v['n'], v['ci95'], ci_clusters(v, len(s['problems'])))} | {v['breaking_point'] or ('not reached' if c in AGY_CONFIGS or v.get('not_measured') else 'none ≤ L6')} | "
              f"{v['latency_s']['median']} | {v['latency_s']['p90']} | {v['tokens_mean']['in_tok']} | {'free tier' if c in HETZNER_CONFIGS else money(v['usd_per_call'])} | {'free tier' if c in HETZNER_CONFIGS else money(v['usd_per_pass']) + (' (finished calls only)' if v.get('not_measured') else '')} | {'free tier' if c in HETZNER_CONFIGS else money(v['usd_per_pass_uncached'])} | {v['cost_kind']} |", "",
              "| a | b | diff | 95% CI |", "|---|---|---|---|"]
        for d in v["vs"]:
            L.append(f"| {DISP(c)} | {d['b']} | {100 * d['diff']:+.1f} pts | {100 * d['ci95'][0]:+.1f} to {100 * d['ci95'][1]:+.1f} |")
    if s.get("hard"):
        probs = sorted({p for v in s["hard"].values() for p in v["by_problem"]})
        L += ["", "## L7, added after the main run (3 problems × 5 attempts)", "",
              "Not pre-registered (PLAN.md, deviation 16), so it is reported apart from L1–L6 and does not change any number above.", "",
              "| config | pass@1 | 95% CI | " + " | ".join(plabel(q, 7) for q in probs) + " | outcomes | median s | p90 s | mean reasoning tokens | $/call | $/pass | $ kind |",
              "|---|---|---|" + "---|" * len(probs) + "---|---|---|---|---|---|---|"]
        for c, v in s["hard"].items():
            oc = ", ".join(f"{k} {n}" for k, n in sorted(v["outcomes"].items()))
            rate = finished_text(v, f"{pct(v['pass_at_1'])} ({v['passes']}/{v['n']})")
            L.append(f"| {DISP(c)} | {rate} | {ci_text(v['passes'], v['n'], v['ci95'], len(probs))} | "
                     + " | ".join(("–" if p not in v.get("tries_by_problem", {p: 5}) else f"{v['by_problem'].get(p, 0)}/{v.get('tries_by_problem', {p: 5})[p]}") for p in probs)
                     + f" | {oc} | {v['latency_s']['median']} | {v['latency_s']['p90']} | {v['tokens_mean']['reasoning_tok']} | {money(v['usd_per_call'])} | "
                     + ((money(v["usd_per_pass"]) + (" (finished calls only)" if v.get("not_measured") else "")) if v["passes"] else "no pass") + f" | {v['cost_kind']} |")
    if s.get("failures"):
        cfgs = list(dict.fromkeys(c for f in s["failures"].values() for c in f["cells"]))
        L += ["", "## Where they fail", "",
              "Every problem on which at least one config failed at least once, over all phases (main, escalation, exploratory, L7). "
              "Cells show passes/attempts and, for the failures, the outcome: w = wrong answer, c = crash, t = timeout, n = no code. A dash means not run.", "",
              "| problem | " + " | ".join(DISP(c) for c in cfgs) + " |", "|---|" + "---|" * len(cfgs)]
        ab = {"wrong": "w", "crash": "c", "timeout": "t", "no_code": "n"}
        def cell(x):
            if not x: return "–"
            f = " ".join(f"{n}{ab.get(k, k)}" for k, n in sorted(x["fails"].items()))
            return f"{x['passed']}/{x['n']}" + (f" ({f})" if f else "")
        for p, f in s["failures"].items():
            L.append(f"| {plabel(p, f['rung'])} | " + " | ".join(cell(f["cells"].get(c)) for c in cfgs) + " |")
    if s["agentic"]:
        L += ["", "## Agentic track (headline: task complete)", "",
              "Task complete (the headline rule) = our hidden suite and the delivered `tests/` directory (including tests the agent added) both pass. Passed our hidden tests = our hidden suite alone, the secondary count.", "",
              "| config | task complete (headline) | passed our hidden tests | 95% CI (hidden) | visible suite, incl. agent's own tests | median s | input floor | $/run | $ kind |", "|---|---|---|---|---|---|---|---|---|"]
        for c, v in s["agentic"].items():
            L.append(f"| {c} | {v['task_complete']}/{v['n']} | {v['hidden_pass']}/{v['n']} | {ci_text(v['hidden_pass'], v['n'], v['ci95'], len(v['by_task']))} | {v['visible_pass']}/{v['n']} | {v['latency_s']['median']} | "
                     f"{v['input_floor'][0]} | {money(v['usd_per_run'])} | {v['cost_kind']} |")
        for label, blk in s["agentic_counts"].items():
            L += ["", f"{label} (`{blk['file']}`):", "", "| config | passed our hidden tests | task complete (hidden and visible pass) |", "|---|---|---|"]
            L += [f"| {c} | {v['hidden_pass']}/{v['n']} | {v['task_complete']}/{v['n']} |" for c, v in blk["configs"].items()]
        tasks = sorted({t for v in s["agentic"].values() for t in v["by_task"]})
        L += ["", "| config | " + " | ".join(tasks) + " |", "|---|" + "---|" * len(tasks)]
        for c, v in s["agentic"].items():
            L.append(f"| {c} | " + " | ".join(f"{v['by_task'][t]['hidden_pass']}/{v['by_task'][t]['n']} (tests {', '.join(v['by_task'][t]['hidden_tests'])})" for t in tasks) + " |")
    t = s.get("trim") or {}
    if t.get("floor"):
        L += ["", "## Codex input floor by trim level (fizzbuzz, one call each, low effort)", "",
              "Levels are cumulative. base = the function-track harness. nodoc = project_doc_max_bytes=0. noctx = environment and permission context off. "
              "nofeat = tool-adding features and web search off. mininst = one-line model_instructions_file (no longer stock Codex). noshell = shell and exec tools off.", "",
              ]
        from bench.arms import LEVELS
        levels = [lv for lv in LEVELS if any(k.endswith("/" + lv) for k in t["floor"])]
        L += ["| model | " + " | ".join(levels) + " |", "|---|" + "---|" * len(levels)]
        for m in dict.fromkeys(k.split("/")[0] for k in t["floor"]):
            L.append(f"| {m} | " + " | ".join(f"{t['floor'][f'{m}/{lv}']['in_tok']:,}" if f"{m}/{lv}" in t["floor"] else "–" for lv in levels) + " |")
    if t.get("pair"):
        L += ["", "## Pilot problems, 3 rounds × 3 problems: stripped Codex vs haiku-low (tools off)", "",
              "| config | level | passes | median input | of which cached | min input | median output | median s | p90 s | $/call | $ kind |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for c, v in t["pair"].items():
            L.append(f"| {c} | {v['level'] or '–'} | {v['passes']}/{v['n']} | {v['in_median']:,} | {v['cached_median']:,} | {v['in_min']:,} | {v['out_median']:,} | {v['median_s']} | {v['p90_s']} | "
                     f"{money(v['usd_per_call'])} | {v['cost_kind']} |")
    if s.get("pilot"):
        L += ["", "## Pilot (2026-10-22), for reference", "",
              "Well-known problems, so every config passed everything. Cells show passes/runs; † marks a cell whose n is not 9, so it does not read as a 9/9 equivalent. "
              "Priority-tier Codex $ use the published 2× fast-mode multiplier.", "",
              "| config | model | effort | passes | problems | tier | input floor | median s | $/call |", "|---|---|---|---|---|---|---|---|---|"]
        for c, v in s["pilot"].items():
            L.append(f"| {c} | {v['model']} | {v['effort']} | {v['passes']}/{v['n']}{'' if v['n'] == 9 else ' †'} | {v['problems']} | {v['service_tier']} | "
                     f"{v['input_floor']:,} | {v['median_s']} | {money(v['usd_per_call'])} |")
        L += ["", "† n ≠ 9: these configs ran a different number of rounds or problems (3 problems × 3 rounds = 9 is the common cell).", "",
              "The pilot's Codex ladder records only the levels that were actually tested. Every model passed at low effort, so nothing escalated, "
              "and the ladder is not an intelligence ranking."]
    L += ["", "## Hypotheses", ""]
    for k, v in s["hypotheses"].items():
        verdict = {True: "holds", False: "does not hold", None: "not testable"}[v["holds"]]
        L.append(f"- {k} ({v['claim']}): {verdict}. Data: `{json.dumps(v['data'])}`" + (f" {v['note']}." if v.get("note") else ""))
    sp = s["spend"]
    L += ["", "## Spend", "", "Auxiliary runs and pilot excluded from the function + agentic totals.", "", f"- Claude CLI-reported cost (list basis), function + agentic only: {money(sp['claude_measured_usd'])} (function {money(sp['claude_function_usd'])}, agentic {money(sp['claude_agentic_usd'])}).",
          f"- Codex token-price estimate, function + agentic only: {money(sp['codex_proxy_usd'])}.",
          f"- Pilot repricing: {s['pilot_reprice']['rows']} priority rows; {s['pilot_reprice']['newly_multiplied_rows']} newly at 2× "
          f"({s['pilot_reprice']['previously_multiplied_rows']} already multiplied). Those Codex rows cost {dataset_usd(s['pilot_reprice']['usd_at_1_5x'])} "
          f"at the pilot's 1.5× and {dataset_usd(s['pilot_reprice']['usd_at_2x'])} at the published 2×.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main(sys.argv[1:])
