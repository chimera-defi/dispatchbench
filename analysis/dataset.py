"""The dataset: one tidy table built from results/*.jsonl, one row per (config, set), plus an "all runs" roll-up per config.

Every chart and table should read this table (results/dataset.json) and the registry (analysis/configs.py), not recompute metrics from raw rows.
Metric code is not duplicated here: cost, fast-mode pricing and the bootstrap come from analysis.summarize and analysis.stats.
Sets (mutually exclusive; every row lands in exactly one, or this module raises):
  main ladder     rungs L1-L6, repeats 1-5, for a config that covers all 12 problems x 5 repeats (phases main, exploratory, escalation, fastmode)
  partial ladder  the same rows for a config that does not cover them all (for example sol61-xhigh, run on the rescue problems only)
  extra repeats   repeats 6-10 (the default-tier control for the fast-mode comparison)
  L7 set          phase hard
  calibration     phase calibration (one-repeat Hetzner API probes use partial ladder); warmup rows are dropped
  repo tasks      the agentic track; later repo runs (sources repo-later, grok-repo) join the set under their own source ids
  side comparisons  function rows run for one side question (sources astra-neon, price-speed): listed, never ranked with the ladder
  rescue arms     appendix/luna_rescue.jsonl (35 attempts per arm on the rescue problems)
  pilot, pilot repo task, trim probe, harness bias   one set per file
A set in DERIVED (rescue set: a main-run config restricted to the 7 rescue problems, repeats 1-5) repeats rows already in another set, is flagged\nderived: true and is excluded from "all runs".\nColumns: id, derived, source, config, display, family, category, what, set, passes, n, pass_rate, ci95, usd_per_pass, claude_usd_per_pass,
codex_usd_per_pass, usd_per_call, spend, spend_claude, spend_codex, unknown_usd, median_s, median_s_raw (unrounded presentation evidence), p25_s, p75_s, tokens_in_mean, tokens_out_mean,
cost_kind, by_rung ({L1: [passed, n]}), groups (problems or tasks). No model calls. Run: python3 -m analysis.dataset"""
import glob, html, json, os, statistics
from collections import Counter, defaultdict

from analysis import configs, grok, stats
from analysis.luna_rescue import PIDS, claude_usd
from analysis.summarize import RES, ROOT, cost, load, scale

PATH = os.path.join(RES, "dataset.json")
FACTS_USED = os.path.join(RES, "report", "facts_used.json")  # facts the page renders; landcheck compares it with base
SEMI_URL = "https://newsletter.semianalysis.com/p/anthropic-subscriptions-offer-5x"

import re, copy, math
from datetime import datetime
from fractions import Fraction
from decimal import Decimal
from analysis import fast_gate, harness_bias, luna_rescue, rawindex, summarize
from analysis.labels import pshort, plabel, DISP
from analysis.summarize import FAST_CONFIGS, FUNC, calls_made, ci_text, cost_uncached, finished_text, pct

HOST_AGENTS_MD = "1.3k"  # host AGENTS.md, measured once by hand (bytes / 4)
BENCH_BUILD_HISTORY = {
    "sandbox_bugs": 2,
    "source": "71884b6:docs/page.tmpl.md#fair (recorded bench-build history, not graded rows)",
}
MIN_PASS = 0.90
QUALITY = os.path.join(RES, "quality.jsonl")
NEW_CODEX = ("sol61-high", "sol56-high", "astra-medium", "luna56-high", "luna56-low")
GROWTH_MARGIN = 0.3
TERRA_TRIGGER = {"gap_points": 10, "ratio": (0.5, 2.0)}  # PLAN.md deviation 23: run terra high in fast mode only if this fires

REPORT_PROBLEMS = 12; REPEATS = 5
DERIVED = ("rescue set",)  # slices of rows that are also in another set; never summed into "all runs"
# "all runs" pools only function-run sets: main/partial ladder, extra repeats,
# L7 set and calibration. Repo tasks, pilot, rescue arms, trim and harness-bias
# retain their own set names; the overlapping derived rescue set is excluded.
ALL_RUN_SETS = ("main ladder", "partial ladder", "extra repeats", "L7 set", "calibration")


def _mult(r):
    """Fast-mode multiplier: summarize.cost already applies it to the fast configs; pilot rows carry their tier, and every
    priority-tier Codex pilot row is priced at the published multiplier (the pilot itself used 1.5x), as summarize.pilot_block does."""
    if summarize.priority_codex(r):
        return json.load(open(os.path.join(RES, "prices.json")))["fast_mode_multiplier"]
    return 1


def _usd(r, source):
    if source in ("rescue", "harness-bias") and r.get("cost_usd") is not None: return r["cost_usd"]
    if source == "pilot-agentic":
        c = r.get("builder_cost_usd")
        if c is None:
            from analysis.summarize import PRICES
            p = PRICES[r["builder"]]; c = ((r["builder_in"] - r["builder_cached"]) * p["input"] + r["builder_cached"] * p["cached_input"] + r["builder_out"] * p["output"]) / 1e6
        return c + ((r.get("review") or {}).get("cost_usd") or 0)
    if "cli" not in r: return r.get("cost_usd")
    return scale(cost(r), _mult(r) if source == "pilot" else 1)


def _claude(r, source, usd):
    if usd is None: return None
    if source == "rescue": return claude_usd(r)
    if source == "pilot-agentic": return usd if r["builder_kind"] == "claude" else (r.get("review") or {}).get("cost_usd") or 0
    return usd if str(r.get("cli", "")).startswith("claude") else 0.0


def _harness_rows():
    return summarize.harness_rows(load(os.path.join(RES, "appendix", "harness_bias.jsonl")))


def _rows():
    """[(source, name, set, row dict with _usd/_claude/_pass/_sec/_group)] from every results file."""
    out = []
    def add(src, name, st, r, ok, sec, group, usd, tin, tout, tc=None, hid=None):
        out.append((src, name, st, {"ok": bool(ok), "sec": sec, "group": group, "usd": usd, "claude": _claude(r, src, usd), "in": tin, "out": tout, "cached": r.get("cached_tok") or r.get("builder_cached") or 0, "reasoning": r.get("reasoning_tok") or 0, "model": r.get("model", r.get("builder")), "effort": r.get("effort"), "service_tier": r.get("service_tier"), "cli": r.get("cli", r.get("builder_kind", "")), "rung": r.get("rung"), "file": r.get("_file"), "tc": tc, "hid": hid, "key": r.get("key"), "run_id": f"{r.get('_file', '')}#{r.get('key', '')[:12]}" if r.get("key") else None}))
        if reason := summarize.not_measured(r):
            out[-1][3]["cut"] = reason
    func = [r for r in summarize.function_rows() if r["phase"] != "warmup"]
    cover = defaultdict(set)
    for r in func:
        if r["rung"] <= 6 and r["repeat"] <= REPEATS and r["phase"] != "calibration": cover[r["config"]].add((r["problem"], r["repeat"]))
    for r in func:
        c = r["config"]
        if r["phase"] == "hard": st = "L7 set"
        elif r["phase"] == "calibration": st = "partial ladder" if c in configs.HETZNER_CONFIGS else "calibration"
        elif r["repeat"] > REPEATS: st = "extra repeats"
        else: st = "main ladder" if c not in configs.GROK_CONFIGS and c not in configs.AGY_CONFIGS and len(cover[c]) == REPORT_PROBLEMS * REPEATS else "partial ladder"
        add("main", c, st, r, r["passed"], r["wall_s"], r["problem"], _usd(r, "main"), r["in_tok"], r["out_tok"])
        if c not in configs.GROK_CONFIGS and r["problem"] in PIDS and r["phase"] in ("main", "exploratory", "fastmode") and r["repeat"] <= REPEATS:  # the same rows again, as the rescue-set baseline
            add("main", c, "rescue set", r, r["passed"], r["wall_s"], r["problem"], _usd(r, "main"), r["in_tok"], r["out_tok"])
    for r in summarize.inkling_rows() + summarize.inkling_ladder_rows() + summarize.colab_rows():  # local CPU lane (primary, retry stages, and the ladder as one lane) and the Colab L4 lane: p01–p15, outside the ladder statistics, listed as partial-ladder rows
        add("main", r["config"], "partial ladder", r, r["passed"], r["wall_s"], r["problem"], configs.est_usd(r), r["in_tok"], r["out_tok"])  # estimated from box-hours (CPU) or Colab compute units
    for r in summarize.agentic_rows():
        done = bool(r.get("task_complete", r["visible_pass"] and r["hidden_pass"]))  # the headline repo-task rule: hidden and the run's own visible suite both green
        add("agentic", r["config"], "repo tasks", r, done, r["wall_s"], r["task"], _usd(r, "agentic"), r["in_tok"], r["out_tok"], tc=done, hid=bool(r["hidden_pass"]))
    for r in load(os.path.join(RES, configs.SOURCES["trim"][0])):
        add("trim", r["config"], "trim probe", r, r["passed"], r["wall_s"], r["problem"], _usd(r, "trim"), r["in_tok"], r["out_tok"])
    for r in load(os.path.join(RES, configs.SOURCES["pilot"][0])):
        add("pilot", r["config"], "pilot", r, r["passed"], r["wall_s"], r["problem"], _usd(r, "pilot"), r["in_tok"], r["out_tok"])
    for r in summarize.rescue_rows():
        add("rescue", r["config"], "rescue arms", r, r["passed"], r["wall_s"], r["problem"], _usd(r, "rescue"), r["in_tok"], r["out_tok"])
    for r in load(os.path.join(RES, configs.SOURCES["pilot-agentic"][0])):
        add("pilot-agentic", f"pipeline {r['pipeline']}", "pilot repo task", r, r["hidden_pass"], r["builder_wall_s"], f"round {r['round']}", _usd(r, "pilot-agentic"), r["builder_in"], r["builder_out"])
    for f in configs.SOURCES["harness-bias"]:
        for r in (_harness_rows() if f == configs.SOURCES["harness-bias"][0] else load(os.path.join(RES, f))):
            add("harness-bias", f"{r['config']} / {'Codex' if r['phase'] == 'codex_harness' else 'Claude'} harness", "harness bias", r, r["passed"], r["wall_s"], r["problem"], _usd(r, "harness-bias"), r["in_tok"], r["out_tok"])
    # Later repo-task runs keep their own source ids: the canonical agentic population (and the Winner statistics on it) is unchanged.
    for src in configs.LATER_REPO_SOURCES:
        for f in configs.SOURCES[src]:
            for r in summarize._sourced(os.path.join(RES, f)):
                done = bool(r.get("task_complete", r["visible_pass"] and r["hidden_pass"]))
                add(src, r["config"], "repo tasks", r, done, r["wall_s"], r["task"],
                    _usd(r, "main"), r["in_tok"], r["out_tok"], tc=done, hid=bool(r["hidden_pass"]))
    # Side comparisons (Astra vs Neon, price and speed): one set of their own, so they are listed and explorable
    # but stay off the Winner, the static frontier and the $ charts.
    for src in configs.SIDE_SOURCES:
        for f in configs.SOURCES[src]:
            for r in summarize._sourced(os.path.join(RES, f)):
                add(src, r["config"], configs.SIDE_SET, r, r["passed"], r["wall_s"], r["problem"], _usd(r, "main"), r["in_tok"], r["out_tok"])
    return out


def _quart(xs):
    q = statistics.quantiles(xs, n=4) if len(xs) > 1 else [xs[0]] * 3
    return q[0], q[2]


RULE_FUNCTION, RULE_HIDDEN, RULE_COMPLETE = "function tests (reference + brute force)", "hidden tests", "task_complete"
RULES = (RULE_FUNCTION, RULE_HIDDEN, RULE_COMPLETE)


def _rule_fields(src, rr):
    """Every pass count names the rule that decided it. Repo-task rows count task complete (hidden and the run's own visible suite both green)
    in passes/pass_rate and carry the hidden-suite count beside it; runs where task complete is false are listed so annotations can label them."""
    if src == "pilot-agentic": return {"rule": RULE_HIDDEN}  # pilot pipelines: their hidden suite is the only repo-task check recorded
    if rr[0]["tc"] is None: return {"rule": RULE_FUNCTION}
    red = sorted(x["run_id"] for x in rr if not x["tc"] and x["run_id"])
    return {"rule": RULE_COMPLETE, "hidden_pass": sum(x["hid"] for x in rr), "hidden_rule": RULE_HIDDEN, "task_complete": sum(x["tc"] for x in rr), "red_runs": red}


def _row(src, name, st, rr):
    boxed = rr[0]["cli"] in ("llama.cpp", configs.COLAB_CLI)  # Inkling's cost is a rate estimate (box-hours, Colab units): no Codex spend, no money spent
    finished = [x for x in rr if not x.get("cut")]; k = sum(x["ok"] for x in finished); n = len(finished)
    known = [x["usd"] for x in rr if x["usd"] is not None]
    dollars = [x["usd"] for x in finished]
    cuts = summarize.cut_fields((x["cut"] for x in rr if x.get("cut")), sum(x["ok"] for x in rr), [x["usd"] for x in rr], [x["group"] for x in rr if x.get("cut")])
    cl = [x["claude"] for x in rr if x["claude"] is not None]; secs = [x["sec"] for x in rr]
    complete = len(known) == len(rr); e = configs.entry(src, name) if (src, name) in configs.REGISTRY else {"id": f"{src}/{name}", "display": configs.display(name), "family": configs.family(name), "category": "?", "files": [], "what": ""}
    cells = defaultdict(list)
    for x in finished: cells[x["group"]].append(1 if x["ok"] else 0)
    ci = None
    if len(cells) > 1 and 0 < k < n: _, lo, hi = stats.hier_boot(dict(cells)); ci = [round(lo, 4), round(hi, 4)]
    by_rung = {}
    for x in rr:
        if x["rung"] is not None:
            g = by_rung.setdefault(f"L{x['rung']}", [0, 0])
            if not x.get("cut"): g[0] += x["ok"]; g[1] += 1
    p25, p75 = _quart(secs)
    spend = sum(known); sc = sum(cl)
    sg = sum(x["usd"] for x in rr if x["cli"] == "grok" and x["usd"] is not None)
    sb = sum(x["usd"] for x in rr if x["cli"] in ("bedrock", "subq") and x["usd"] is not None)  # Ergo API spend is not Codex spend, so the quota view keeps it
    codex = spend - sc - sg - sb
    per_pass = summarize.usd(dollars, k)
    claude_per_pass = summarize.usd([x["claude"] for x in finished], k)
    cut_codex = sum(x["usd"] or 0 for x in rr if x.get("cut") and x["claude"] == 0
                    and x["cli"] not in ("grok", "bedrock", "subq"))
    codex_per_pass = 0.0 if boxed and k else round((codex - cut_codex) / k, 6) if per_pass is not None else None
    by_group = {g: {"passes": sum(v), "n": len(v)} for g, v in cells.items()}
    for x in rr:
        if x.get("cut"):
            group = by_group.setdefault(x["group"], {"passes": 0, "n": 0})
            group["not_measured"] = group.get("not_measured", 0) + 1
    return {"id": e["id"], "source": src, "config": name, "display": e["display"], "family": e["family"], "category": e["category"], "what": e["what"], "set": st, "derived": st in DERIVED, "files": sorted({x["file"] for x in rr if x["file"]}) or e["files"],
            "model": next((x["model"] for x in rr if x.get("model")), None),
            "effort": next((x["effort"] for x in rr if x.get("effort")), None),
            "service_tier": next((x["service_tier"] for x in rr if x.get("service_tier")), None),
            **cuts, "passes": k, "n": n, "pass_rate": round(k / n, 4) if n else 0, "ci95": ci, "groups": len(by_group),
            "usd_per_pass": per_pass, "claude_usd_per_pass": claude_per_pass, "codex_usd_per_pass": codex_per_pass,
            "usd_per_call": round(spend / len(rr), 6) if complete else None,
            "spend": round(spend, 6), "spend_claude": round(sc, 6), "spend_codex": 0.0 if boxed else round(codex, 6), "unknown_usd": len(rr) - len(known),
            **({"spend_grok": round(sg, 6)} if rr[0]["cli"] == "grok" else {}),
            "median_s_raw": statistics.median(secs),
            "median_s": round(statistics.median(secs), 2), "p25_s": round(p25, 2), "p75_s": round(p75, 2),
            "tokens_in_mean": round(statistics.mean(x["in"] or 0 for x in rr)), "tokens_out_mean": round(statistics.mean(x["out"] or 0 for x in rr)),
            "tokens_cached_mean": round(statistics.mean(x["cached"] for x in rr)),
            "tokens_reasoning_mean": round(statistics.mean(x["reasoning"] for x in rr)),
            "input_floor": list(min((x["in"] or 0, x["cached"]) for x in rr)),
            "p90_s": round(stats.p90(secs), 2), "max_s": round(max(secs), 2),
            "by_group": by_group,
            "misses": n - k, "ci95_plot": ci or ([0.05 ** (1 / len(cells)), 1.0] if n and k == n else [0.0, 0.0]),
            "usd_saved_per_pass": codex_per_pass,
            "usd_per_1k_tokens": (1000 * round(spend / len(rr), 6) / (round(statistics.mean(x["in"] or 0 for x in rr)) + round(statistics.mean(x["out"] or 0 for x in rr)))) if complete and any((x["in"] or 0) + (x["out"] or 0) for x in rr) else None,
            **_rule_fields(src, rr),
            "by_rung": dict(sorted(by_rung.items())), "cost_kind": "free-tier" if rr[0]["cli"] == "hetzner" else "box-hours" if rr[0]["cli"] == "llama.cpp" else configs.COLAB_COST_KIND if rr[0]["cli"] == configs.COLAB_CLI else "unmetered" if rr[0]["cli"] in ("devin", "agy") else "measured" if summarize.measured(rr[0]) else "proxy"}


def _prefill_ci(row_groups):
    wanted = []
    for rr in row_groups:
        finished = [x for x in rr if not x.get("cut")]
        k = sum(x["ok"] for x in finished); n = len(finished)
        if not (0 < k < n):
            continue
        c = defaultdict(list)
        for x in finished:
            c[x["group"]].append(1 if x["ok"] else 0)
        if len(c) > 1:
            wanted.append(dict(c))
    stats.hier_boot_many(wanted)


def _base():
    groups = defaultdict(list)
    for src, name, st, x in _rows(): groups[(src, name, st)].append(x)
    allr = defaultdict(list)
    for (src, name, st), rr in groups.items():
        if src == "main" and st in ALL_RUN_SETS: allr[(src, name)] += rr
    _prefill_ci(list(groups.values()) + list(allr.values()))
    rows = [_row(src, name, st, rr) for (src, name, st), rr in groups.items()]
    need(all(not r["unknown_usd"] or r["config"] in configs.FREE_TIER_CONFIGS for r in rows), "every priced table row has complete measured or proxy costs; free tiers have no published price")
    rows += [_row(src, name, "all runs", rr) for (src, name), rr in allr.items()]
    row_keys = [(r["config"], r["set"]) for r in rows]
    assert len(row_keys) == len(set(row_keys)), "duplicate (config, set) keys"
    order = {c: i for i, c in enumerate(configs.CATEGORIES)}
    rows.sort(key=lambda r: (r["set"] == "all runs", order.get(r["category"], 99), r["source"], r["set"], list(configs.REGISTRY).index((r["source"], r["config"])) if (r["source"], r["config"]) in configs.REGISTRY else 999))
    gen = [{"path": e["path"], "sha256": e["sha256"], "rows": e["rows"], "date": e["date"], "lanes": e["lanes"]} for e in rawindex.file_index()]
    return {"generated_from": gen, "sets": sorted({r["set"] for r in rows}), "rows": rows}


def keys(ds):
    return {(r["source"], r["config"]) for r in ds["rows"]}


def catalog_rows(ds):
    """One row per registry entry: function roll-ups, other sources' named sets."""
    return [r for r in ds["rows"] if r["set"] == "all runs" or r["source"] != "main" and not r["derived"]]


def get(ds, config, set_, source="main"):
    """The one row for (config, set); KeyError if the config never ran in that set."""
    return next(r for r in ds["rows"] if r["source"] == source and r["config"] == config and r["set"] == set_)


def usd(v, sig=2, tick=False):
    """Two decimals from $1; otherwise `sig` significant figures.

    Values keep trailing zeros so neighbours read at the same precision ($0.00090 beside $0.00089).
    Axis ticks (tick=True) drop them. Use sig=3 when a comparison needs the extra distinction.
    """
    if v is None: return "–"
    if v == 0: return "$0"
    if v >= 1: return f"${v:,.2f}"
    d = Decimal(f"{v:.{sig}g}")
    value = format(d, "f")
    if tick:
        return "$" + (value.rstrip("0").rstrip(".") if "." in value else value)
    places = max(0, sig - 1 - d.adjusted())
    return f"${d:.{places}f}"



class Facts(dict):
    def __missing__(self, k):
        raise KeyError(f"template uses unknown fact {{{{{k}}}}}")


def need(cond, why):
    """A sentence in the template depends on this holding. If the data change so that it no longer does, fail instead of printing a false sentence."""
    if not cond:
        raise AssertionError(f"template wording no longer matches the data: {why}")


def median_seconds(v):
    """Unrounded median for presentation; historical plotting values stay intact."""
    if "latency_s" in v:
        latency = v["latency_s"]
        return latency.get("median_raw", latency["median"])
    return v.get("median_s_raw", v["median_s"])


def latency_text(config, time):
    """Hetzner's free service queues calls, so its wall time is not model speed."""
    return "not comparable" if config in configs.HETZNER_CONFIGS else f"{time:.1f}"


def price_text(row, value):
    """Free experimental access is a label, never a published zero-dollar price."""
    return "est. " + usd(value) + " from " + ("compute units" if row["cost_kind"] == configs.COLAB_COST_KIND else "box-hours") if row["cost_kind"] in configs.ESTIMATED_COST_KINDS and value is not None else "local, no price" if row["cost_kind"] == "local" else "free tier" if row["cost_kind"] == "free-tier" else usd(value)


FINISHED_ONLY = " (finished calls only)"  # the label every cut lane's $ per pass carries: the cut calls, often the dearest, are not in it


def pass_price_text(row):
    """$ per pass as shown in a table. For a lane with cut calls the figure covers finished calls only, and says so beside the number."""
    text = price_text(row, row["usd_per_pass"])
    return text + FINISHED_ONLY if row.get("not_measured") and row["usd_per_pass"] is not None and row["cost_kind"] not in ("free-tier", "unmetered", "local") else text


def p1(d):
    """Signed points with one decimal and a real minus sign: +18.3, −3.3."""
    v = round(100 * d, 1)
    return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v):.1f}"


def ci_pts(ci):
    return f"{p1(ci[0])} to {p1(ci[1])}"


def n(v):
    return f"{v:,}"


def x(a, b, d=1, *, money=False, sig=2):
    # money/sig are kept for call sites; the ratio uses raw values so it matches the dataset
    return f"{a / b:.{d}f}×"


def about(v, step=10):
    return n(int(round(v / step) * step))


def paired(s, a, b):
    for d in s["paired"]:
        if (d["a"], d["b"]) == (a, b): return d
    raise KeyError((a, b))


def vs(s, c, b):
    return next(d for d in s["exploratory"][c]["vs"] if d["b"] == b)


def fairness_facts():
    """Page facts from committed appendix rows; never regenerate or grade the experiment."""
    rows = _harness_rows()
    result = harness_bias.pass_summary(rows)
    lo, hi = result['ci']
    need(result['missing'] == 0, "harness comparison has complete pairs")
    diff = result['diff']
    if lo <= 0 <= hi:
        answer = f"No bias of about {max(abs(lo), abs(hi)):.1f} or more was detectable."
        detail = "The confidence interval contains zero."
        takeaway = "The data do not establish a change in the models' pass-rate gap."
        uncertainty = "The interval includes zero bias."
    else:
        need(0 < lo and 0 < diff < 0.15, "harness-bias result is a positive tilt below the 0.15 bias threshold")
        answer = "Slightly."
        lifts = {}
        for config in harness_bias.CFGS:
            rates = {}
            for harness in ('claude-one-shot', 'codex-tool-loop'):
                cell = [r for r in rows if (r['harness'], r['config']) == (harness, config)]
                rates[harness] = sum(r['passed'] for r in cell) / len(cell)
            lifts[config] = rates['codex-tool-loop'] - rates['claude-one-shot']
        need(all(v > 0 for v in lifts.values()) and lifts['luna-low'] > lifts['haiku-low'],
             "both agent loops beat the one-shot runner, luna more")
        takeaway = "Both vendor agent CLIs improved pass rates. Codex CLI helped luna-low more."
        detail = (f"The pass-rate gap moved by {100 * diff:.0f} points. "
                  f"We pre-set {100 * .15:.0f} points as the bar for calling it bias.")
        uncertainty = "The interval excludes zero. " + (
            "It also permits bias above our threshold." if hi > 0.15 else "It stays below our threshold.")
    facts = dict(hb_answer=answer, hb_detail=detail, hb_diff=f"{diff:+.3f}", hb_takeaway=takeaway, hb_uncertainty=uncertainty, hb_ci=f"{lo:+.3f} to {hi:+.3f}",
                 hb_n_problems=str(len({r['problem'] for r in rows})),
                 hb_repeats=str(len({r['repeat'] for r in rows})))
    for harness, prefix in (('claude-one-shot', 'claude'), ('codex-tool-loop', 'codex')):
        for config in harness_bias.CFGS:
            cell = [r for r in rows if (r['harness'], r['config']) == (harness, config)]
            facts[f"hb_{prefix}_{config.replace('-', '_')}"] = f"{sum(r['passed'] for r in cell)}/{len(cell)}"
    improved = all(int(facts[f"hb_codex_{c.replace('-', '_')}"].split('/')[0]) >
                   int(facts[f"hb_claude_{c.replace('-', '_')}"].split('/')[0]) for c in harness_bias.CFGS)
    facts.update(hb_diff_points=f"{100 * diff:.0f}", hb_bar_points=f"{100 * .15:.0f}",
                 hb_range_points=f"{100 * lo:.0f} to {100 * hi:.0f}")
    for c in harness_bias.CFGS:
        one = [r for r in rows if r['config'] == c and r['harness'] == 'claude-one-shot']
        agent = [r for r in rows if r['config'] == c and r['harness'] == 'codex-tool-loop']
        key = c.replace('-', '_')
        facts[f'hb_{key}_gain'] = str(sum(r['passed'] for r in agent) - sum(r['passed'] for r in one))
        facts[f'hb_{key}_change'] = f"{sum(r['passed'] for r in one)}→{sum(r['passed'] for r in agent)}"
        facts[f'hb_{key}_n'] = str(len(one))
    if lo > 0:
        facts['hb_answer'] = (f"Slightly: luna-low gained {facts['hb_luna_low_gain']} of {facts['hb_luna_low_n']} passes and haiku-low {facts['hb_haiku_low_gain']} of {facts['hb_haiku_low_n']}, "
                              f"so the gap moved {facts['hb_diff_points']} percentage points.")
        facts['hb_takeaway'] = (
            f"luna-low: {facts['hb_luna_low_change']} of {facts['hb_luna_low_n']} inside Codex CLI. "
            f"haiku-low: {facts['hb_haiku_low_change']} of {facts['hb_haiku_low_n']} inside Claude Code.")
        facts['hb_detail'] = (
            f"Gap moved {facts['hb_diff_points']} percentage points "
            f"({95}% range {facts['hb_range_points']}); bias threshold was {facts['hb_bar_points']}.")
        facts['hb_uncertainty'] = "A bigger bias is possible."
    facts['hb_summary'] = " ".join(facts[k] for k in ('hb_takeaway', 'hb_detail'))
    facts['hb_qa'] = ([f"A: {facts['hb_answer']}",
        f"Inside Codex CLI, luna-low went from {facts['hb_claude_luna_low'].split('/')[0]} "
        f"to {facts['hb_codex_luna_low'].split('/')[0]} passes.",
        f"Inside Claude Code, haiku-low went from {facts['hb_claude_haiku_low'].split('/')[0]} "
        f"to {facts['hb_codex_haiku_low'].split('/')[0]} passes.",
        f"The gap moved {facts['hb_diff_points']} percentage points, below our {facts['hb_bar_points']}-point bias threshold.",
        f"The {95}% range is {facts['hb_range_points']} percentage points.",
        "A larger bias is possible."] if lo > 0 else [facts['hb_answer']])
    facts['hb_conclusion'] = ("Vendor agent CLIs improved both models." if improved
                              else "The runner comparison uses paired attempts.")
    for harness, key in (('claude-one-shot', 'one'), ('codex-tool-loop', 'agent')):
        for oc in ('wrong', 'crash'):
            facts[f'hb_luna_{oc}_{key}'] = str(sum(r['outcome'] == oc for r in rows if (r['harness'], r['config']) == (harness, 'luna-low')))
    need(int(facts['hb_luna_wrong_agent']) < int(facts['hb_luna_wrong_one']) and int(facts['hb_luna_crash_agent']) < int(facts['hb_luna_crash_one']),
         "the tool loop cut luna-low's wrong outputs and crashes")
    need(all(int(facts[f'hb_{h}_haiku_low'].split('/')[0]) > int(facts[f'hb_{h}_luna_low'].split('/')[0]) for h in ('claude', 'codex')),
         "haiku-low led luna-low in both runners")
    codex = [r for r in rows if r['harness'] == 'codex-tool-loop']
    facts['hb_errors'] = str(sum(r['outcome'] == 'harness_error' for r in codex))
    facts['hb_full_calls'] = str(len(rows))
    facts["hb_repeat_cap_lines"] = "two"
    facts["hb_repeat_cap_source"] = "c6528128a7a66fdc0ecd4031a9228ce8b53f5a98"
    need(len(rows) == sum(len([r for r in rows if r['config'] == c and r['harness'] == h])
                         for c in harness_bias.CFGS for h in ('claude-one-shot', 'codex-tool-loop')),
         "full harness run counts every paired call")
    need(not any(r['outcome'] == 'timeout' or re.search(r'timeout|timed out|exceeded', r.get('error') or '', re.I)
                 for r in codex), "agent-CLI run had no timeouts")
    # Codex harness ts is recorded before invocation; wall_s is that invocation's duration.
    start = min(datetime.fromisoformat(r['ts']).timestamp() for r in codex)
    end = max(datetime.fromisoformat(r['ts']).timestamp() + r['wall_s'] for r in codex)
    facts['hb_minutes'] = f"{(end - start) / 60:.0f}"
    return facts


REGRADE = os.path.join(RES, "2026-10-28-t1-hidden-v2-regrade.jsonl")


def t1_regrade():
    """Rows of the t1_discount regrade under the stricter hidden suite (bench/regrade_t1.py), no model calls."""
    return load(REGRADE)


def terra_priority_facts():
    from analysis.terra_priority import page_summary
    t = page_summary()
    low, high = (t["pooled"][c] for c in ("terra61-low", "terra61-high"))
    lo, hi = t["noise_interval"]
    need((low["k"], low["n"], high["k"], high["n"]) == (179, 180, 177, 180) and lo < 0 < hi,
         "pooled Terra effort gap is noise; neither effort wins on pass rate")
    need(all(t["fast"][c]["k"] == t["standard"][c]["k"] and t["fast"][c]["n"] == t["standard"][c]["n"] == 60
             for c in t["fast"]), "priority tier leaves observed Terra accuracy unchanged on 60 tries per arm")
    need(all(40 < cut < 60 for cut in t["time_cuts"]), "Terra priority cuts function wall time by about 40–60 percent")
    l7, repo, p04 = (t["followup"][k] for k in ("L7", "repo", "p04"))
    miss = l7["terra61-low"]["n"] - l7["terra61-low"]["k"]
    need(miss == 1 and all(l7[c]["k"] == l7[c]["n"] == 15 for c in ("terra61-high", "sol61-high")),
         "Terra low has one L7 miss; high and Sol have none")
    from analysis.terra_priority import rows, L7_FAST_FN, followup_sets
    fast_l7 = t["l7_fast"]
    misses = {r["problem"] for r in rows(L7_FAST_FN) + followup_sets()["L7"]["terra61-low"] if not r["passed"]}
    need((fast_l7["k"], fast_l7["n"]) == (14, 15) and misses == {"p15_paint_erase"}, "Terra low misses p15 on L7 at both tiers")
    need(all(v["k"] == v["n"] == (12 if c == "sol61-high" else 20) for c, v in repo.items()),
         "both Terra arms and the earlier Sol repo comparison pass every task")
    hm = t["high_misses"]
    need(len(hm) == high["n"] - high["k"] and len(set(hm)) == 1, "every pooled terra61-high miss is on one problem")
    fast_repo = t["fast_repo"]
    need(all(v["k"] == v["n"] == 20 for v in fast_repo.values()), "all three ⚡ repo arms pass every task, 20 runs each")
    plo, phi = t["p04_interval"]
    need((p04["terra61-low"]["k"], p04["terra61-low"]["n"], p04["sol61-high"]["k"], p04["sol61-high"]["n"]) == (34, 35, 30, 30) and plo < 0 < phi,
         "p04 weak spot is not established by the fixed interval rule")
    cheaper = t["sol_fast"]["usd_pass"] / t["fast"]["terra61-low"]["usd_pass"]
    need(3 < cheaper < 4, "Terra low priority costs about three times less per pass than Sol priority")
    cuts = "–".join(sorted({f"{cut:.0f}" for cut in t["time_cuts"]}))
    counts = lambda v: f"{v['k']}/{v['n']}"
    line = lambda group, note={}: "; ".join(f"{c} {counts(v)}, {v['med']:.1f} s{note.get(c, '')}" for c, v in group.items())
    return dict(
        terra_noise_caveat=f"low/high gap is noise at n={low['n']}",
        terra_low_l7_miss=str(miss), terra_low_l7_clause="both p15", terra_fast_cheaper=f"{cheaper:.0f}×",
        terra_priority_noise=f"Low {counts(low)} vs high {counts(high)}; interval {100 * lo:+.1f} to {100 * hi:+.1f} points: no effort wins on pass rate.",
        terra_priority_speed=f"⚡ leaves observed accuracy unchanged and cuts median function wall time by {cuts}%.",
        terra_priority_l7="L7, standard tier: " + line(l7) + f". L7, ⚡: terra61-low {counts(fast_l7)}, {fast_l7['med']:.1f} s. Both terra61-low L7 misses (one per tier) are p15.",
        terra_priority_repo="Repo tasks, standard tier: " + line(repo, {"sol61-high": " (original 2026-10-22 run; the clean-home rerun used elsewhere on this page is slower)"}) + ". Repo tasks, ⚡ (a later run): " + line(fast_repo) + ". Times are indicative on a loaded host.",
        sol_fast_repo=counts(fast_repo["sol61-high"]),
        pooled_interval_note=("The Terra and Astra vs Neon tables use Wilson and Newcombe intervals on pooled attempts. These treat attempts on one problem "
                              f"as independent, so they are narrower when misses cluster on a problem (terra61-high: {len(hm)} of {len(hm)} pooled misses on {hm[0][:3]})."),
        terra_priority_p04=f"p04 weak spot not established: low {counts(p04['terra61-low'])} vs Sol {counts(p04['sol61-high'])}; interval {100 * plo:+.1f} to {100 * phi:+.1f} points.",
        terra_priority_cost=f"Low ⚡ cost per pass is about {cheaper:.0f}× lower than sol61-high ⚡ (list price, priority multiplier included).")


def _facts(s, arms):
    F = Facts(); cfg, ex, ag, hard = s["configs"], {**s["exploratory"], **s.get("hetzner", {})}, s["agentic"], s["hard"]
    rows = summarize.function_rows(); agent = summarize.agentic_rows(); main_rows = [r for r in rows if r["phase"] == "main"]
    every = {**cfg, **{c: v for c, v in ex.items() if c not in configs.ONE_REPEAT + configs.FREE_TIER_CONFIGS + configs.RAW_API_CONFIGS + configs.CODEX62_CONFIGS}}  # full-repeat Claude and Codex comparison only; free-tier lanes have no published dollar price; Ergo and GPT-6.2 have their own sections
    nprob = len(s["problems"]); ntask = len(next(iter(ag.values()))["by_task"])
    F.update(n_ladder_configs=str(len(every)), n_problems=str(nprob), n_tasks=str(ntask), n_configs=str(len(cfg)), n_l7=str(len({p for v in hard.values() for p in v["by_problem"]})),
             repeats=str(cfg["haiku-low"]["n"] // nprob), n_calls=str(cfg["haiku-low"]["n"]), n_all_problems=str(nprob + len({p for v in hard.values() for p in v["by_problem"]})),
             agent_repeats=str(next(iter(ag.values()))["n"] // ntask), n_rungs=str(len(cfg["haiku-low"]["by_rung"])), per_rung=str(nprob // len(cfg["haiku-low"]["by_rung"])))
    need(all(calls_made(v) == calls_made(cfg["haiku-low"]) for v in every.values()), "every function-track config has the same number of calls")
    F.update(fairness_facts())
    # Models and versions: one CLI version per vendor across the function track.
    by_cli = defaultdict(set)
    for r in rows:
        if r["config"] not in configs.GROK_CONFIGS + configs.CODEX62_CONFIGS and not r["config"].startswith(("terra", "astra63")) and r["cli"] not in ("devin", "agy", "hetzner", "bedrock", "subq", "llama.cpp", configs.COLAB_CLI): by_cli[r["cli"], r["cli_version"]].add(r["model"])
    need(len({cli for cli, _ in by_cli}) == len(by_cli) == 2, "one CLI version per vendor")
    vers = dict(by_cli)
    F["versions_claude"] = next(f"Main bench, Claude Code {v}: {', '.join(sorted(m))}." for (c, v), m in vers.items() if c == "claude")
    F["versions_codex"] = next(f"Main bench, Codex CLI {v}: {', '.join(sorted(m))}." for (c, v), m in vers.items() if c == "codex")
    terra = defaultdict(set)  # the Terra rows (2026-10-28) ran on a later Codex build
    for r in rows:
        if r["config"].startswith("terra"): terra[r["cli_version"]].add(r["model"])
    F["versions_codex"] += "".join(f" Terra rows, Codex CLI {v}: {', '.join(sorted(m))}." for v, m in sorted(terra.items()))
    a63 = defaultdict(set)  # GPT-6.3 Astra rows (2026-12-12) ran on a later Codex build
    for r in rows:
        if r["config"].startswith("astra63"): a63[r["cli_version"]].add(r["model"])
    F["versions_codex"] += "".join(f" GPT-6.3 Astra rows, Codex CLI {v}: {', '.join(sorted(m))}." for v, m in sorted(a63.items()))
    # The Codex-built bench (Whose bench?) also ran newer CLI builds.
    norm = lambda v: v.replace("codex-cli ", "").replace(" (Claude Code)", "")
    extra = defaultdict(set)
    for name in ("harness_bias", "codex_harness"):
        for r in load(os.path.join(RES, "appendix", f"{name}.jsonl")):
            v = norm(r["cli_version"])
            if (r["cli"], v) not in by_cli: extra[r["cli"]].add(v)
    need(set(extra) == {"claude", "codex"}, "Codex-built bench used other CLI builds on both sides")
    F["versions_extra"] = (f"Whose bench? also used Codex CLI {', '.join(sorted(extra['codex']))}"
                           f" and Claude Code {', '.join(sorted(extra['claude']))}.")
    dated = rows + agent + summarize.inkling_rows() + summarize.colab_rows() + [r for source, paths in configs.SOURCES.items() if source not in ("main", "agentic")
                            for path in paths for r in load(os.path.join(RES, path))]
    days = sorted(r["ts"][:10] for r in dated if r.get("ts"))
    F["run_dates"] = f"All calls ran {days[0]} to {days[-1]}."
    F["cite"] = f"Cite as: DispatchBench ({days[-1][:4]}), github.com/chimera-defi/dispatchbench."
    # Function-track Codex calls never used a tool, so none could read the reference solutions.
    # Warm-up rows are left out, so these counts use the same rows as the "Run conditions by lane" table.
    terra_rows = [r for r in rows if r["cli"] == "codex" and r["config"].startswith("terra") and r["phase"] != "warmup"]
    func = [r for r in rows if r["cli"] == "codex" and not r["config"].startswith("terra") and r["phase"] != "warmup"]
    need(all(isinstance(r.get("tool_items"), int) for r in func + terra_rows), "every function-track Codex row records tool_items")
    need(not any(r["tool_items"] for r in func), "no function-track Codex call used a tool")
    F["codex_tool_free"] = f"{n(len(func))} of {n(len(func))}"
    logged = [r for r in terra_rows if r["tool_items"]]  # the raw event type was not kept, only the count
    F["terra_tool_note"] = (f"Terra (added later) is the exception: {len(logged)} of {len(terra_rows)} calls logged one item that was not a message or reasoning, "
                            f"so a tool may have run. {sum(r['passed'] for r in logged)} of those {len(logged)} passed. The raw item type was not kept." if logged else "")
    # Held-out router: per problem, the cheapest config that passed tries 1-3; scored on tries 4-5.
    ladder = [r for r in rows if r["config"] in every and r["phase"] in ("main", "exploratory", "fastmode") and r["repeat"] <= REPEATS and r["rung"] <= 6]
    cell = defaultdict(list)
    for r in ladder: cell[(r["config"], r["problem"])].append(r)
    full = {c for c in {c for c, _ in cell} if sum(len(v) for (cc, _), v in cell.items() if cc == c) == REPORT_PROBLEMS * REPEATS}
    FIT = 3; F["router_fit"] = f"1–{FIT}"; F["router_held"] = f"{FIT + 1}–{REPEATS}"
    k = tot = spent = 0
    for p in sorted({p for _, p in cell}):
        sure = [(statistics.mean(_usd(r, "main") for r in cell[(c, p)] if r["repeat"] <= FIT), c) for c in full
                if all(r["passed"] for r in cell[(c, p)] if r["repeat"] <= FIT)]
        test = [r for r in cell[(min(sure)[1], p)] if r["repeat"] > FIT]
        k += sum(r["passed"] for r in test); tot += len(test); spent += sum(_usd(r, "main") for r in test)
    hh = [r for (c, _), v in cell.items() if c == "haiku-high" for r in v]
    need(all(r["passed"] for r in hh), "haiku-high, the reference, never missed on the main ladder")
    need(tot == REPORT_PROBLEMS * (REPEATS - FIT), "the router is scored on every held-out try")
    F["router_k"] = f"{k}/{tot}"; F["router_share"] = f"{round(100 * (spent / k) / (sum(_usd(r, 'main') for r in hh) / len(hh)), -1):.0f}%"
    # Smallest paired gap that separated from zero; every smaller gap did not.
    sep = [d for d in s["paired"] if d["ci95"][0] > 0 or d["ci95"][1] < 0]
    need(sep and all(abs(d["diff"]) < min(abs(x["diff"]) for x in sep) for d in s["paired"] if d not in sep), "paired gaps separate only above a threshold")
    F["sep_gap"] = f"{round(100 * min(abs(d['diff']) for d in sep))}"
    F["nosep_gap"] = f"{round(100 * max(abs(d['diff']) for d in s['paired'] if d not in sep))}"
    F.update(main_set_label=configs.set_label("main ladder"), l7_set_label=configs.set_label("L7 set"))
    F["l7_n"] = str(len({p for v in hard.values() for p in v["by_problem"]}) * int(F["repeats"]))
    F["n_rescue_problems"] = str(len(luna_rescue.PIDS))
    rule = ('luna-low', 'luna-medium', 'luna-low-bare')
    raw = rows
    missed = {r['problem'] for r in raw if r["config"] in rule and r['problem'] in s['problems'] and not r['passed']}
    need(missed == set(luna_rescue.PIDS), "the rescue set is exactly the problems luna-low, luna-medium or luna-low-bare missed")
    F["rescue_rule"] = "luna-low, luna-medium or luna-low-bare missed"
    F["older_generation"] = "5.6"
    F["quality_fast_note"] = quality_fast_note(s)
    F["quality_fast_items"] = "".join(f"<li>{part}</li>" for part in quality_fast_parts(s))
    F["exploratory_items"] = "".join(f"<li>{DISP(c)}</li>" for c in ex)
    F["l7_problem_items"] = "".join(f"<li>{plabel(p)}</li>" for p in sorted({p for v in hard.values() for p in v["by_problem"]}))
    F["p90_percent"] = pct(0.90)
    F["host_agents_md"] = HOST_AGENTS_MD; F["min_pass"] = pct(MIN_PASS)
    F["rung_attempts"] = str(cfg["haiku-low"]["by_rung"]["L1"]["n"])
    sp = s["spend"]
    F["claude_usd"] = usd(sp['claude_measured_usd']); F["codex_usd"] = usd(sp['codex_proxy_usd'])
    F["agentic_fast_caption"] = ("⚡ configs are included" if any(c.endswith("-fast") for c in ag) else "No ⚡ repo-task data")
    for c, v in every.items():
        k = c.replace("-", "_")
        F[f"{k}_pass"] = pct(v["pass_at_1"]); F[f"{k}_k"] = f"{v['passes']}/{v['n']}"; F[f"{k}_upp"] = usd(v["usd_per_pass"])
        F[f"{k}_med"] = f"{median_seconds(v):.1f}"; F[f"{k}_rsn"] = n(v["tokens_mean"]["reasoning_tok"]); F[f"{k}_rsn10"] = about(v["tokens_mean"]["reasoning_tok"])
        F[f"{k}_in"] = n(v["tokens_mean"]["in_tok"])
    F["model_names"] = f"luna = {cfg['luna-low']['model']}, sol61 = {ex['sol61-high']['model']}, astra = {ex['astra-medium']['model']}"
    F["ref_unit"] = f"{1:.2f}"
    missed = statistics.mean(1 - every[c]["pass_at_1"] for c in ("luna-low", "luna-low-bare", "luna-medium"))
    need(abs(missed - 1 / 4) < .04, "the cheapest points miss about a quarter")
    fraction = Fraction(missed).limit_denominator(4)
    F["cheap_miss_words"] = f"{fraction.numerator} answer in {fraction.denominator}"
    p04 = [r for r in rows if r["problem"] == "p04_taller_within" and r["phase"] in ("main", "exploratory")]
    counts = [sum(r["passed"] for r in p04 if r["config"] == c) for c in ("luna-low", "luna-medium", "luna-low-bare")]
    need(len(set(counts)) == 1, "three cheap luna configs have equal p04 passes")
    F["p04_passes"] = str(counts[0])
    # finding 1: effort budgets
    hl, ll, lm, _lh = cfg["haiku-low"], cfg["luna-low"], cfg["luna-medium"], ex["luna-high"]
    need(ll["tokens_mean"]["reasoning_tok"] < 50 and lm["tokens_mean"]["reasoning_tok"] < 50, "luna low/medium barely reason")
    d = paired(s, "haiku-low", "luna-low"); F["hl_vs_ll"] = p1(d["diff"]); F["hl_vs_ll_ci"] = ci_pts(d["ci95"])
    d = vs(s, "luna-high", "haiku-low"); need(d["diff"] < 0, "luna-high below haiku-low")
    F["lh_below_hl"] = f"{abs(round(100 * d['diff'], 1)):.1f}"; F["lh_vs_hl_ci"] = ci_pts(d["ci95"])
    # finding 2: three problems
    for p in ("p04_taller_within", "p11_best_average", "p12_sheet"):
        F[f"{p[:3]}_luna"] = f"{s['problems'][p]['luna-low'] + s['problems'][p]['luna-medium']}/{2 * cfg['luna-low']['n'] // nprob}"
    e = next(e for e in s["escalation"] if e["config"] == "luna-high")
    F["escalation_problem_items"] = "".join(f"<li>{plabel(p)}</li>" for p in e["problems"])
    F["esc_k"] = f"{e['passes']}/{e['n']}"; F["esc_base"] = f"{e['base_passes']}/{e['base_n']}"; F["esc_vs"] = e["vs"]
    d = vs(s, "luna-high", "luna-medium"); F["lh_vs_lm"] = p1(d["diff"]); F["lh_vs_lm_ci"] = ci_pts(d["ci95"])
    # finding 3 and the token callout: stripped harness
    lb = ex["luna-low-bare"]
    F["in_cut"] = pct(1 - lb["tokens_mean"]["in_tok"] / ll["tokens_mean"]["in_tok"])
    need(1 - lb["tokens_mean"]["in_tok"] / ll["tokens_mean"]["in_tok"] > 0.5, "stripping the harness cuts input by more than half")
    d = vs(s, "luna-low-bare", "haiku-low"); F["lb_vs_hl"] = p1(d["diff"]); F["lb_vs_hl_ci"] = ci_pts(d["ci95"]); need(d["ci95"][1] == 0, "CI upper end touches zero")
    d = vs(s, "luna-low-bare", "luna-low"); F["lb_vs_ll"] = p1(d["diff"]); F["lb_vs_ll_ci"] = ci_pts(d["ci95"]); need(d["ci95"][0] < 0 < d["ci95"][1], "stripping changes nothing")
    need(lb["usd_per_pass"] < hl["usd_per_pass"] < lb["usd_per_pass_uncached"], "stripped luna cheaper than haiku only with the cache")
    F["lb_upp_nocache"] = usd(lb["usd_per_pass_uncached"]); F["lb_nocache_above"] = pct(lb["usd_per_pass_uncached"] / hl["usd_per_pass"] - 1)
    # finding 4: agentic
    need(all(v["hidden_pass"] == v["n"] for v in ag.values()), "every agentic run passed our hidden tests")
    mark = lambda v: f"{v['task_complete']}/{v['n']} complete ({v['hidden_pass']}/{v['n']} hidden)"  # the one repo-task marker: headline rule first, hidden suite in brackets
    F["ag_k"] = mark(ag["luna-low"]); F["ag_runs"] = str(sum(v["n"] for v in ag.values()))
    ac = s["agentic_counts"]; orig, iso, grk = (ac[k]["configs"] for k in ("original run", "isolated rerun", "Grok repo tasks"))
    kk = lambda v, f: f"{v[f]}/{v['n']}"
    short = lambda blk: sorted(c for c, v in blk.items() if v["task_complete"] < v["n"])
    need(short(orig) == ["luna-low"] and short(iso) == ["luna-low"] and short(grk) == [], "luna-low is the only repo-task config short of task complete")
    need(all(v["hidden_pass"] == v["n"] for blk in (orig, iso, grk) for v in blk.values()), "every repo-task run in every file passed our hidden tests")
    need(all(v["task_complete"] == v["n"] for c, v in ag.items() if c != "luna-low") and ag["luna-low"]["task_complete"] < ag["luna-low"]["n"],
         "every selected repo-task config except luna-low is task complete on every run")
    need(not ag["luna-low"]["tests_tampered_runs"] and not ag["luna-low"]["errors"] and all(f for _, _, f in iso["luna-low"]["red_visible"]),
         "luna-low's red-suite runs are untampered, error-free, with failed visible tests")
    F["ag_hidden_rule"] = "hidden = our hidden suite only"; F["ag_complete_rule"] = "complete = hidden and the run's own visible suite both green"
    F["repo_legend"] = f"{F['ag_complete_rule']}; {F['ag_hidden_rule']}"
    F["ag_tc_luna_orig_k"] = kk(orig["luna-low"], "task_complete"); F["ag_tc_luna_iso_k"] = kk(iso["luna-low"], "task_complete")
    F["ag_hidden_luna_iso_k"] = kk(iso["luna-low"], "hidden_pass")
    F["ag_mark_luna_orig"] = mark(orig["luna-low"]); F["ag_mark_luna_iso"] = mark(iso["luna-low"])
    F["ag_tc_luna_miss_orig"] = str(orig["luna-low"]["n"] - orig["luna-low"]["task_complete"]); F["ag_tc_luna_miss_iso"] = str(iso["luna-low"]["n"] - iso["luna-low"]["task_complete"])
    fails = [f for _, _, f in iso["luna-low"]["red_visible"]]; F["ag_red_lo"], F["ag_red_hi"] = str(min(fails)), str(max(fails))
    F["ag_red_runs"] = str(len(fails))
    F["ag_red_runs_all"] = str(len(fails) + orig["luna-low"]["n"] - orig["luna-low"]["task_complete"])
    F["ag_red_cases_iso"] = str(sum(fails))
    F["ag_tc_all_k"] = f"{ag['sol61-high']['task_complete']}/{ag['sol61-high']['n']}"
    F["ag_tc_line"] = (f"{F['ag_complete_rule']}: luna-low {F['ag_mark_luna_orig']} in the original run and {F['ag_mark_luna_iso']} in the clean-home rerun the page uses; "
                       f"every other config completes every run")
    # Why luna's visible suites are red. From the rows: every failing test id of the clean-home red runs sits in a test file the run added.
    shipped = {os.path.basename(f) for task in os.listdir(os.path.join(ROOT, "bench", "agentic", "tasks"))
               for f in os.listdir(os.path.join(ROOT, "bench", "agentic", "tasks", task, "repo", "tests"))}
    red_ids = [rep["id"] for r in agent if r["config"] == "luna-low" and r.get("visible_pass") is False and r.get("visible", {}).get("reports")
               for rep in r["visible"]["reports"] if rep["outcome"] == "failed"]
    need(len(red_ids) == int(F["ag_red_cases_iso"]) and not any(i.split("::")[0].split("/")[-1] in shipped for i in red_ids),
         "every failing visible test in luna-low's clean-home red runs is in a file the run added, none in a shipped test file")
    F["ag_red_added_cases"] = str(len(red_ids))
    F["ag_tampered_runs"] = str(sum(v["tests_tampered_runs"] for v in ag.values()))
    # The split below is one reader's classification from an earlier audit session, not computed from the rows. Its notes (stage2b/FORENSICS.md) are not in this repo
    # and no label was ever written to results/annotations.json, so the page calls it unconfirmed and says which parts the rows do support.
    F["audit_wrong_tests"] = "5"; F["audit_wrong_code"] = "1"; F["audit_red_total"] = "6"
    need(F["audit_red_total"] == F["ag_red_runs_all"] and int(F["audit_wrong_tests"]) + int(F["audit_wrong_code"]) == int(F["audit_red_total"]),
         "the audit's 6 red runs are the 6 red runs in the data")
    F["ag_why_red"] = (f"All {F['ag_red_added_cases']} failing tests in the {F['ag_red_runs']} clean-home red runs are tests luna-low itself added, none a shipped test, and {F['ag_tampered_runs']} runs edited the shipped tests. "
                       f"One reader then classified the {F['audit_red_total']} red runs (clean-home and original): {F['audit_wrong_tests']} as wrong tests (the cache tests insert both entries at the same time, so both expire; the config tests expect behaviour the task does not ask for) "
                       f"and {F['audit_wrong_code']} as wrong code that the hidden suite missed (t1_discount accepts a boolean percentage). "
                       f"Checked from the rows: whose tests failed in the {F['ag_red_runs']} clean-home runs, and the t1_discount bug (the stricter-suite regrade below). "
                       f"Not checked: the wrong-test reading of the other {F['audit_wrong_tests']} runs has no second reader, the reader's notes are not in this repo, and the original-run red run stores no failing test ids. "
                       "The labelling pass planned for results/annotations.json was never done, so every count stays raw and those cells read 'cause unconfirmed'.")
    orig_red = [r for r in load(os.path.join(RES, configs.SOURCES["agentic"][0])) if r["config"] == "luna-low" and (r.get("task_complete") is False or r.get("visible_pass") is False)]
    need(len(orig_red) == 1 and not (orig_red[0].get("visible") or {}).get("reports") and int(F["ag_red_runs"]) + 1 == int(F["audit_red_total"]) and not annotations(),
         "one original-run red run with no stored failing test ids; no annotation labels exist")
    rg = t1_regrade(); done = [r for r in rg if r["status"] == "regraded"]; flips = [r for r in done if r["old_hidden_pass"] != r["new_hidden_pass"]]
    need(rg and all(r["replay_v1_hidden_pass"] == r["old_hidden_pass"] for r in done), "the regrade replay reproduces every stored hidden_pass")
    need(all(r["task_complete"] == (r["new_hidden_pass"] and r["replay_visible_pass"]) for r in done), "task complete under v2 is v2-hidden and visible")
    F["t1v2_graded"] = str(len(done)); F["t1v2_nopatch"] = str(sum(r["status"] == "no patch stored" for r in rg))
    F["t1v2_flip_n"] = str(len(flips)); F["t1v2_table_n"] = str(sum(r["config"] not in configs.GROK_CONFIGS for r in done)); F["t1v2_other_n"] = str(len(done) - int(F["t1v2_table_n"]))
    need(not any(r["config"] in configs.GROK_CONFIGS for r in flips), "no Grok run flips, so the Grok runs stay out of the table")
    F["t1v2_flips"] = ", ".join(f"{r['config']} repeat {r['repeat']} ({'clean-home rerun' if 'isolated' in r['file'] else 'original run'})" for r in flips)
    lowiso = [r for r in flips if r["config"] == "luna-low" and "isolated" in r["file"]]
    F["t1v2_luna_hidden_k"] = f"{iso['luna-low']['hidden_pass'] - len(lowiso)}/{iso['luna-low']['n']}"
    F["t1v2_line"] = (f"Stricter hidden suite (t1_discount now rejects a boolean percentage): {F['t1v2_graded']} stored t1 patches regraded with no model calls ({F['t1v2_table_n']} in the table; the other {F['t1v2_other_n']} are in results/2026-10-28-t1-hidden-v2-regrade.jsonl and none flips); "
                      f"{F['t1v2_flip_n']} run flips from hidden pass to fail: {F['t1v2_flips']}, which leaves luna-low at {F['t1v2_luna_hidden_k']} hidden in the clean-home rerun. "
                      f"The {F['t1v2_nopatch']} t1 runs of the 10-22 main run stored no patch and cannot be regraded. Headline counts stay on the suite each run was graded with. "
                      "The task text says \"pct: int\", which does not say whether a boolean counts; the reference rejects it, so the gap was in our hidden suite.")
    for c, v in ag.items():
        k = c.replace("-", "_"); F[f"ag_{k}_usd"] = usd(v['usd_per_run']) if v["usd_per_run"] is not None and v["usd_per_run"] < 0.01 else usd(v['usd_per_run'])
        F[f"ag_{k}_med"] = f"{v['latency_s']['median']:.0f}"
    AG_BASE = ("luna-low", "haiku-low", "sonnet-medium", "sol61-medium")  # the four first run; sol61-high and astra-medium added 2026-10-23
    usds = [ag[c]["usd_per_run"] for c in AG_BASE]; F["ag_spread"] = f"{max(usds) / min(usds):.0f}×"
    others = [ag[c]["latency_s"]["median"] for c in ("haiku-low", "sonnet-medium")]
    need(max(others) - min(others) < 2 and ag["luna-low"]["latency_s"]["median"] < min(others),
         "the two Claude medians are close; luna-low is faster")
    F["ag_other_med"] = f"{statistics.mean(others):.0f}"
    need(not any(v["tests_tampered_runs"] for v in ag.values()), "no run edited the original tests")
    # routing rule
    sm = cfg["sonnet-medium"]; smh = hard["sonnet-medium"]
    need(sm["passes"] == sm["n"] and smh["passes"] == smh["n"], "sonnet-medium never failed")
    F["sm_all"] = f"{sm['passes'] + smh['passes']}/{sm['n'] + smh['n']}"; F["sm_vs_hl_x"] = f"{sm['usd_per_pass'] / hl['usd_per_pass']:.0f}×"
    # harness floor
    pr = s["trim"]["pair"]
    F["terra_call"] = usd(pr["terra/noshell"]["usd_per_call"]); F["terra_x"] = f"{pr['terra/noshell']['usd_per_call'] / pr['haiku']['usd_per_call']:.0f}×"
    # L7
    probs = sorted({p for v in hard.values() for p in v["by_problem"]})
    hh = hard["haiku-low"]; need(hh["outcomes"] == {"pass": hh["passes"], "timeout": hh["n"] - hh["passes"]}, "haiku-low L7 misses are all timeouts")
    hrows = [r for r in rows if r["phase"] == "hard" and r["config"] == "haiku-low" and not r["passed"]]
    need(len({r["problem"] for r in hrows}) == 1 and len({r["grade_detail"] for r in hrows}) == 1, "same p15 case")
    F["l7_hl_fail"] = str(len(hrows)); F["l7_hl_pass_p15"] = str(hh["by_problem"]["p15_paint_erase"])
    for c in ("luna-high", "sol61-medium", "sonnet-medium", "haiku-low"):
        F[f"l7_{c.replace('-', '_')}_upp"] = usd(hard[c]["usd_per_pass"]); F[f"l7_{c.replace('-', '_')}_med"] = f"{hard[c]['latency_s']['median']:.0f}"
    lo, hi = sorted([hard["sol61-medium"]["usd_per_pass"], hard["sonnet-medium"]["usd_per_pass"]]); F["l7_dear"] = f"{usd(lo)}–{usd(hi)}"
    L7_BASE = ("luna-high", "sol61-medium", "sonnet-medium", "haiku-low")  # the pre-registered L7 configs; the 2026-10-23 Codex additions are reported apart
    need(min(L7_BASE, key=lambda c: hard[c]["latency_s"]["median"]) == "sonnet-medium", "sonnet-medium fastest on L7")
    for c, base in (("haiku-low", cfg["haiku-low"]), ("luna-high", ex["luna-high"])):
        k = c.replace("-", "_"); a, b = base["tokens_mean"]["reasoning_tok"], hard[c]["tokens_mean"]["reasoning_tok"]
        F[f"l7_{k}_rsn_x"] = x(b, a); F[f"l7_{k}_rsn_a"] = n(a); F[f"l7_{k}_rsn_b"] = n(b)
    # where they fail
    lun = [r for r in rows if r["problem"] == "p12_sheet" and r["config"] in ("luna-low", "luna-medium", "luna-low-bare") and r["phase"] in ("main", "exploratory")]
    crash = [r for r in lun if r["outcome"] == "crash"]; rec = [r for r in crash if "RecursionError" in (r["grade_detail"] or "")]
    F["p12_luna_n"] = str(len(lun)); F["p12_parse"] = str(len(crash) - len(rec)); F["p12_rec"] = str(len(rec))
    need(all(r["grade_detail"].startswith("small") for r in crash if r not in rec), "parse errors are on small cases")
    hlp12 = [r for r in main_rows if r["problem"] == "p12_sheet" and r["config"] == "haiku-low" and not r["passed"]]
    need(len(hlp12) == 1 and "RecursionError" in hlp12[0]["grade_detail"], "haiku-low's p12 miss is the recursion limit")
    w04 = [r for r in rows if r["problem"] == "p04_taller_within" and r["config"] in ("luna-low", "luna-medium", "luna-low-bare") and r["outcome"] == "wrong" and r["phase"] in ("main", "exploratory")]
    F["p04_wrong"] = str(len(w04)); F["p04_wrong_ex1"] = str(sum(r["grade_detail"] == "small case 0" for r in w04))
    hl_all = [r for r in rows if r["config"] == "haiku-low" and r["phase"] in ("main", "hard")]
    oc = {k: sum(r["outcome"] == k for r in hl_all) for k in ("timeout", "crash", "wrong")}; need(oc["wrong"] == 0, "haiku-low never wrong")
    for name, phase in (("main", "main"), ("l7", "hard")):
        rr = [r for r in hl_all if r["phase"] == phase]
        F[f"hl_{name}_failures"] = f"{sum(r['outcome'] == 'timeout' for r in rr)} too slow, {sum(r['outcome'] == 'crash' for r in rr)} crash in {len(rr)} tries"
    worst = max(s["failures"], key=lambda p: sum(v["passed"] < v["n"] for v in s["failures"][p]["cells"].values()))
    misses = sum(v["passed"] < v["n"] for v in s["failures"][worst]["cells"].values())
    need(misses > 0 and worst in s["problems"], "the worst failure problem belongs to the main ladder")
    F["worst_failure"] = f"{plabel(worst)} has misses in {misses} of {len(every)} full-ladder Claude and Codex configs"
    F["hl_main_timeouts"] = str(sum(r["outcome"] == "timeout" for r in hl_all if r["phase"] == "main"))
    F["hl_main_misses"] = str(hl["n"] - hl["passes"])
    F["hl_main_crashes"] = str(sum(r["outcome"] == "crash" for r in hl_all if r["phase"] == "main"))
    F["hl_timeouts"] = str(oc["timeout"]); F["hl_crashes"] = str(oc["crash"]); F["hl_attempts"] = str(len(hl_all))
    hm = [r for r in main_rows if r["config"] == "haiku-medium" and not r["passed"]]
    need(len(hm) == 1 and hm[0]["outcome"] == "wrong" and hm[0]["problem"].startswith("p05"), "haiku-medium's one miss")
    # method and limitations
    F["bound_problems"] = pct(0.05 ** (1 / nprob)); F["bound_tasks"] = pct(0.05 ** (1 / ntask))
    from analysis.summarize import BREAK_AT; from analysis.stats import N_BOOT
    F["break_at"] = pct(BREAK_AT); F["n_boot"] = n(N_BOOT)
    F["lb_l2"] = f"{lb['by_rung']['L2']['passed']}/{lb['by_rung']['L2']['n']}"; F["lb_l3"] = f"{lb['by_rung']['L3']['passed']}/{lb['by_rung']['L3']['n']}"
    need(lb["breaking_point"] == "L2" and ll["breaking_point"] == "L6", "breaking points as described")
    p06 = [r for r in rows if r["config"] == "luna-low-bare" and r["problem"] == "p06_calc"]
    big = max(p06, key=lambda r: r["cached_tok"]); F["cache_max"] = f"{big['cached_tok'] / 1000:.1f}k"; need(min(r["cached_tok"] for r in p06) == 0, "some p06 call had no cache"); F["cache_min"] = str(min(r["cached_tok"] for r in p06))
    F["cache_swing"] = f"{max(cost_uncached(r) / cost(r) for r in rows if r['cli'] == 'codex' and cost(r)):.1f}×"  # largest over every Codex call
    F["lanes"] = str(max(r["lanes"] for r in rows if r.get("lanes")))
    # appendix: luna rescue
    a = arms; F["rescue_n"] = str(a["luna-low"]["n"])
    for c, v in a.items():
        k = re.sub(r"\W", "_", c); F[f"r_{k}_k"] = f"{v['passes']}/{v['n']}"; F[f"r_{k}_upp"] = usd(v["usd_per_pass"]); F[f"r_{k}_s"] = f"{v['median_s']:.0f}s"
    b0, b1, b2, sc, ee = a["luna-low"], a["luna-low-noshell-B1"], a["luna-low-noshell-B2"], a["luna-low-selftest"], a["luna-low+haiku-low-repair"]
    F["r_b1_gain"] = str(b1["passes"] - b0["passes"]); F["r_b2_loss"] = str(b1["passes"] - b2["passes"])
    F["r_c_cost_x"] = x(sc["usd_per_pass"], b0["usd_per_pass"]); F["r_c_time_x"] = x(sc["median_s"], b0["median_s"])
    need(sc["usd_per_pass"] > a["haiku-low"]["usd_per_pass"] and sc["passes"] < a["haiku-low"]["passes"], "self-test costs more than haiku for fewer passes")
    F["r_e_luna"] = f"{sum(r['luna_passed'] for r in ee['rows'])}/{ee['n']}"; F["r_e_changed"] = str(sum(r["haiku_changed"] for r in ee["rows"]))
    F["r_e_haiku_share"] = pct(sum(r["haiku_cost_usd"] for r in ee["rows"]) / ee["usd_total"])
    F["orchestrator"] = "Claude Opus 5.5"  # the model that designed, ran and checked this benchmark; not a measured config
    need(F["orchestrator"].startswith("Claude ")
         and any(r.get("harness") == "codex-designed" for r in load(os.path.join(RES, "appendix", "codex_harness.jsonl"))),
         "Claude designed and ran the bench; Codex built its own harness, not the whole experiment")
    F["bench_authorship"] = "Claude designed and ran this bench; Codex built only its own harness."
    hr, lr, hv, sm = a["luna-high-bare+haiku-on-fail"], a["luna-low+haiku-on-fail"], a["luna-high-bare+haiku-review-all"], a["sonnet-medium"]
    need(hv["passes"] == hv["n"] == sm["passes"], "luna-high + Haiku review and sonnet-medium never failed on the rescue set")
    hm = a["haiku-medium"]; need(hm["passes"] == hm["n"] and hm["usd_per_pass"] < hv["usd_per_pass"], "haiku-medium alone: no miss, cheaper than the pipeline")
    F["hm_vs_pipe_x"] = x(hv["usd_per_pass"], hm["usd_per_pass"])
    F["sm_vs_hh_x"] = x(cfg["sonnet-medium"]["usd_per_pass"], ex["haiku-high"]["usd_per_pass"], money=True)
    hm7 = hard["haiku-medium"]; F["hm_l7_k"] = f"{hm7['passes']}/{hm7['n']}"
    F["hm_l7_miss"] = " and ".join(f"{v} {k}" for k, v in sorted(hm7["outcomes"].items()) if k != "pass") or "none"
    F["g_hi_fixed"] = str(sum(r["repaired"] for r in hr["rows"]))
    need(all(r["passed"] for r in hr["rows"] if r["repaired"]), "Haiku fixed every answer whose sample tests failed")
    fixed = int(F["g_hi_fixed"])
    F["g_hi_fixed_words"] = "both" if fixed == 2 else f"all {fixed}"
    F["g_hi_bad"] = str(sum(r["repaired"] for r in hr["rows"]) + hr["n"] - hr["passes"])
    need(a["haiku-low-plan+luna-high-bare"]["passes"] == a["luna-high-bare"]["passes"], "plan first leaves luna-high-bare passes unchanged")
    need(a["haiku-low-plan+luna-low"]["passes"] > a["luna-low"]["passes"], "planning helps luna-low")
    need(all(a["haiku-low-plan+" + c]["usd_per_pass"] > a[c + "+haiku-on-fail"]["usd_per_pass"] for c in ("luna-low", "luna-high-bare")), "both plan-first arms cost more than their corresponding check-after arms")
    F["g_hi_missed"] = str(hr["n"] - hr["passes"]); F["g_lo_fixed"] = str(sum(r["repaired"] for r in lr["rows"]))
    need(int(F["g_lo_fixed"]) > fixed and lr["passes"] - a["luna-low"]["passes"] > hr["passes"] - a["luna-high-bare"]["passes"] > 0,
         "luna-low triggers more sample-test repairs and gains more passes than luna-high-bare")
    # appendix: the pilot (results/2026-10-22-pilot.jsonl) and the trim probe's pair step on three of its problems
    pl = s["pilot"]; prow = load(os.path.join(RES, "2026-10-22-pilot.jsonl"))
    need(all(v["passes"] == v["n"] for v in pl.values()), "every pilot run passed")
    F["pilot_configs"] = str(len(pl)); F["pilot_runs"] = str(sum(v["n"] for v in pl.values())); F["pilot_problems"] = str(len({r["problem"] for r in prow}))
    pf = s["pilot_fast"]; F["fast_mult"] = f'{json.load(open(os.path.join(RES, "prices.json")))["fast_mode_multiplier"]:g}×'
    F["fast_problems"] = str(len({r["problem"] for r in prow if r["config"] == "sol61-low-defa"})); F["fast_rounds"] = str(pf["sol61-low/default"]["n"] // int(F["fast_problems"]))
    assert all(v["passes"] == v["n"] for v in pf.values()), "fast-mode text says every call passed"
    for k, v in pf.items(): F[f"fast_{k.split('-')[0].rstrip('0123456789')}_{'def' if k.endswith('default') else 'fast'}"] = f"{median_seconds(v):.1f}"
    F["fast_luna_change"] = (f"stayed at {F['fast_luna_def']} s" if F["fast_luna_def"] == F["fast_luna_fast"]
                             else f"changed from {F['fast_luna_def']} s to {F['fast_luna_fast']} s")
    F["pilot_r2_configs"] = str(sum(1 for v in pl.values() if v["problems"] > 3))
    need(all(v["passes"] == v["n"] for v in pr.values()), "every trim-probe pair config passed")
    F["pair_problems"] = str(len({r["problem"] for r in load(os.path.join(RES, "2026-10-22b-trim.jsonl")) if r["step"] == "pair"}))
    nf = pr["luna/nofeat"]; need(nf["usd_per_call"] > pr["luna/base"]["usd_per_call"], "tool features off costs more per call than stock")
    need(nf["uncached_calls"] > nf["n"] / 2 and pr["luna/base"]["uncached_calls"] == 0, "the costlier level is the one that missed the cache")
    F["nofeat_nocache"] = str(nf["uncached_calls"]); F["nofeat_calls"] = str(nf["n"])
    need(all(cfg[c]["by_rung"]["L1"]["passed"] == cfg[c]["by_rung"]["L1"]["n"] > cfg[c]["by_rung"]["L2"]["passed"] for c in ("luna-low", "luna-medium")), "luna low/medium pass L1 and already fail at L2")
    F["pilot_luna_call"] = usd(pr["luna/noshell"]["usd_per_call"]); F["pilot_haiku_call"] = usd(pr["haiku"]["usd_per_call"])
    F["pilot_luna_k"] = f"{pr['luna/noshell']['passes']}/{pr['luna/noshell']['n']}"
    SLOW_X = 10
    q = [r for r in quality_rows() if r["outcome"] == "pass" and r["phase"] in ("main", "exploratory", "escalation") and r.get("time_ratio") is not None]
    F["q_date"] = json.load(open(os.path.join(RES, "quality_meta.json")))["generated"][:10]
    F["q_rows"] = str(len([r for r in quality_rows() if r["outcome"] == "pass" and r["phase"] in ("main", "exploratory", "escalation")]))
    if q:
        w = max(q, key=lambda r: r["time_ratio"])
        F["q_worst_x"] = f"{w['time_ratio']:.0f}×"; F["q_worst_problem"] = plabel(w["problem"]); F["q_worst_cfg"] = DISP(w["config"])
        slow = [r for r in q if r["problem"] == w["problem"] and r["time_ratio"] >= SLOW_X]  # 10x: one config's extreme outlier must not hide the rest
        F["q_slow_bar"] = f"{SLOW_X}×"; F["q_slow_n"] = str(len(slow)); F["q_slow_cfgs"] = str(len({r["config"] for r in slow})); F["q_slow_lo"] = f"{min(r['time_ratio'] for r in slow):.0f}×"
        need(w["ref_time_exp"] < 0.2, "the slowest problem's reference is near constant time"); F["q_worst_ref_exp"] = f"{w['ref_time_exp']:.2f}"
        need(len({r["config"] for r in slow}) > 1, "the slowest problem is slow across configs, not one config's outlier")
    fm = s.get("fastmode") or {}
    if len(fm) == 3:
        c0, cf, cx = fm["sol61-high"], fm["sol61-high-fast"], fm["sol61-xhigh"]
        need(c0["passes"] == cf["passes"] == cx["passes"] == c0["n"], "fast mode and xhigh pass every hard-set attempt, like the control")
        need(cf["median_s"] < c0["median_s"] < cx["median_s"], "fast mode is the quickest and xhigh the slowest")
        F["fm_n"] = str(c0["n"]); F["fm_rep_lo"] = str(min(c0["repeats"])); F["fm_rep_hi"] = str(max(c0["repeats"]))
        F["fm_ctrl_s"] = f"{c0['median_s']:.1f}"; F["fm_fast_s"] = f"{cf['median_s']:.1f}"; F["fm_x_s"] = f"{cx['median_s']:.1f}"
        F["fm_faster"] = f"{(1 - cf['median_s'] / c0['median_s']) * 100:.0f}%"
        need({r["problem"] for r in rows if r["phase"] == "fastmode"} == set(luna_rescue.PIDS), "the fast-mode runs use the retest problems")
        F["fm_mult"] = f"{json.load(open(os.path.join(RES, 'prices.json')))['fast_mode_multiplier']:g}×"
        qx = {c: [r for r in quality_rows() if r.get("phase") == "fastmode" and r.get("outcome") == "pass" and r["config"] == c] for c in ("sol61-high", "sol61-xhigh")}
        med = lambda c, k: statistics.median(r[k] for r in qx[c])
        need(all(med("sol61-xhigh", k) >= med("sol61-high", k) for k in ("loc", "cc_max", "lint_warnings")), "xhigh code is no better: LOC, complexity and lint no lower than high")
        F["fm_x_cost"] = x(cx["usd_per_pass"], c0["usd_per_pass"], money=True, sig=3); F["fm_x_out"] = f"{cx['out_median'] / c0['out_median']:.1f}×"
        b = json.load(open(BLIND)) if os.path.exists(BLIND) else None
        if b:
            F["bl_n"] = str(len(b["items"])); F["bl_probs"] = str(len({i["problem"] for i in b["items"]})); F["bl_cfgs"] = str(len({i["config"] for i in b["items"]}))
            blk = {i["config"] for i in b["items"] if i["block"]}
            need(blk == {"sonnet-medium"}, "every solution the blind reader would block came from sonnet-medium")
            F["bl_blocks"] = str(sum(i["block"] for i in b["items"]))
            counts = {c: sum(i["config"] == c for i in b["items"]) for c in {i["config"] for i in b["items"]}}
            need(len(set(counts.values())) == 1, "blind read has the same sample size per config")
            sentence_case = lambda t: ". ".join(part[0].upper() + part[1:] for part in t.split("; "))
            method = b['method'].replace("; the reviewer saw code only", "").replace("A-E", "A–E")
            scale = re.sub(r";?\s*block =[^;]*", "", b["scale"]).replace("1-10", "1–10")
            need("block = would not merge as is" in b["scale"], "blind-review blocks mean would not merge as is")
            F["blind_caption"] = (f"Reader: {b['reviewer']}. Method: {sentence_case(method)}. "
                                  f"Score: {sentence_case(scale)}. {next(iter(counts.values()))} solutions per config. "
                                  "Would block = would not merge as is.")
            scores = {c: statistics.mean(i['score'] for i in b['items'] if i['config'] == c) for c in counts}
            others = [v for c, v in scores.items() if c != 'sonnet-medium']
            F['bl_sonnet_score'] = f"{scores['sonnet-medium']:.1f}/{10}"
            F['bl_other_scores'] = f"{min(others):g}–{max(others):g}"
            need(scores['sonnet-medium'] < min(others), 'Sonnet scored lowest in the blind read')
    # fast mode on the main ladder and L7 (exploratory, 2026-10-24): same model and effort, priority tier
    for k, (b0, b1) in {"s61": ("sol61-high", "sol61-high-fast"), "ast": ("astra-medium", "astra-medium-fast")}.items():
        d, f = ex[b0], ex[b1]; dh, fh = hard[b0], hard[b1]
        need(d["passes"] == d["n"] == f["passes"] == f["n"] and dh["passes"] == dh["n"] == fh["passes"] == fh["n"], f"{b1} and {b0} never failed on the main ladder or L7")
        need(f["latency_s"]["median"] < d["latency_s"]["median"] and fh["latency_s"]["median"] < dh["latency_s"]["median"], f"{b1} is quicker than {b0}")
        need(f["usd_per_pass"] > d["usd_per_pass"], f"{b1} costs more per pass than {b0}")
        F[f"ff_{k}_k"] = f"{f['passes']}/{f['n']}"; F[f"ff_{k}_hk"] = f"{fh['passes']}/{fh['n']}"
        F[f"ff_{k}_upp"] = usd(f["usd_per_pass"]); F[f"ff_{k}_dupp"] = usd(d["usd_per_pass"])
        F[f"ff_{k}_med"] = f"{f['latency_s']['median']:.1f}"; F[f"ff_{k}_dmed"] = f"{d['latency_s']['median']:.1f}"
        F[f"ff_{k}_faster"] = f"{(1 - f['latency_s']['median'] / d['latency_s']['median']) * 100:.0f}%"; F[f"ff_{k}_x"] = x(f["usd_per_pass"], d["usd_per_pass"])
        # Cached statement-example replay is the evidence for this counterfactual pipeline.
        checked = fast_gate.summary()
        for c in (b0, b1):
            need(checked[c]["all"]["failures"] == 0, f"{c} pipeline would need a Haiku call and was not run")
        pm, ph = checked[b1]["main"]["pipeline"], checked[b1]["hard"]["pipeline"]
        dm = checked[b0]["main"]["pipeline"]
        for source, derived in ((f, pm), (fh, ph), (d, dm)):
            need(source["passes"] == derived["passes"] and source["n"] == derived["n"]
                 and source["usd_per_pass"] == round(derived["usd_per_pass"], 6)
                 and source["latency_s"]["median"] == round(derived["median_s"], 2), "derived pipeline equals its builder's ff numbers")
        F[f"pf_{k}_k"] = f"{pm['passes']}/{pm['n']}"; F[f"pf_{k}_hk"] = f"{ph['passes']}/{ph['n']}"
        F[f"pf_{k}_upp"] = usd(pm["usd_per_pass"]); F[f"pf_{k}_med"] = f"{pm['median_s']:.1f}"
        F[f"pf_{k}_dupp"] = usd(dm["usd_per_pass"]); F[f"pf_{k}_dmed"] = f"{dm['median_s']:.1f}"
        F[f"pf_{k}_fails"] = str(checked[b1]["all"]["failures"])
        F[f"pf_{k}_n_all"] = str(checked[b1]["main"]["n"] + checked[b1]["hard"]["n"])
        F[f"pf_{k}_status"] = checked[b1]["all"]["status"]
        need(all(F[f"pf_{k}_{field}"] == F[f"ff_{k}_{field}"] for field in ("k", "hk", "upp", "med", "dupp", "dmed")), "pf facts equal ff facts")
    fastest = min((c for c, v in every.items() if v["passes"] == v["n"]), key=lambda c: every[c]["latency_s"]["median"])
    F["fastest_nomiss"] = DISP(fastest)
    F["fastest_nomiss_med"] = f"{every[fastest]['latency_s']['median']:.1f}"
    need(fastest == "terra61-low-fast", "terra61-low ⚡ is fastest among main-ladder configs with no misses")
    F.update(terra_priority_facts())
    F["growth_margin"] = str(GROWTH_MARGIN)
    F["n_solutions"] = str(sum(1 for _, _, fs in os.walk(os.path.join(RES, "solutions")) for f in fs if f.endswith(".py")))
    # Codex additions (exploratory, run after the report at the operator's request)
    nr = [r for r in rows if r["config"] in NEW_CODEX and r["phase"] != "fastmode"]; F["new_date"] = min(r["ts"] for r in nr)[:10]; F["n_new_codex"] = str(len(NEW_CODEX))
    nu = sum(map(cost, nr + [r for r in agent if r["config"] in NEW_CODEX]))  # function and repo-task runs alike
    ffu = sum(map(cost, [r for r in rows if (r["config"] in FAST_CONFIGS or r["config"] in configs.ASTRA63_CONFIGS) and r["phase"] != "fastmode"]))  # fast-mode runs on the main ladder and L7 (2026-10-24)
    F["codex_new_usd"] = usd(nu); F["ff_usd"] = usd(ffu); F["fx_usd"] = usd(sp['codex_fastmode_usd'] + ffu)
    # The rest of the Codex bill, bucketed by run date and kind so the buckets sum to codex_usd: the 2026-10-22 main run, the clean-home
    # repo-task rerun of the original configs, and the standard-tier Terra runs (gpt-5.6-terra and gpt-6.1-terra, 2026-10-27 and 2026-10-28).
    taken = {id(r) for r in nr} | {id(r) for r in agent if r["config"] in NEW_CODEX} | {id(r) for r in rows if r["config"] in FAST_CONFIGS or r["phase"] == "fastmode" or r["config"] in configs.ASTRA63_CONFIGS}
    rest = [r for r in rows + agent if r["cli"] == "codex" and id(r) not in taken]
    terra_rows = [r for r in rest if r["config"].startswith("terra")]
    orig_rows = [r for r in rest if not r["config"].startswith("terra") and r["ts"][:10] == "2026-10-22"]
    rerun_rows = [r for r in rest if not r["config"].startswith("terra") and r["ts"][:10] != "2026-10-22"]
    F["codex_orig_usd"] = usd(sum(map(cost, orig_rows))); F["codex_rerun_usd"] = usd(sum(map(cost, rerun_rows))); F["codex_terra_usd"] = usd(sum(map(cost, terra_rows)))
    F["codex_rerun_date"] = max(r["ts"] for r in rerun_rows)[:10] if rerun_rows else ""
    td = sorted({r["ts"][:10] for r in terra_rows}); F["terra_dates"] = ", ".join(td[:-1]) + (" and " if td[1:] else "") + td[-1]
    need(abs(sum(map(cost, orig_rows)) + sum(map(cost, rerun_rows)) + sum(map(cost, terra_rows)) + nu + ffu + sp['codex_fastmode_usd'] - sp['codex_proxy_usd']) < 1e-3, "the Codex spend buckets sum to the Codex total")
    F["date_last"] = days[-1]
    import glob as _glob
    gk = [r for f in sorted(_glob.glob(os.path.join(RES, "*grok*.jsonl"))) for r in load(f) if r.get("cli") == "grok"]
    F["grok_cli_usd"] = usd(sum(map(cost, gk)))
    aux = defaultdict(float); codex_aux = defaultdict(float); out_rows = _rows()
    for src_, _n, _st, r_ in out_rows:
        if src_ in ("pilot", "pilot-agentic", "rescue", "harness-bias", "trim"):
            aux[src_] += r_["claude"] or 0
            codex_aux[src_] += (r_["usd"] or 0) - (r_["claude"] or 0)
    # appendix/harness_bias.jsonl repeats 120 rows of appendix/codex_harness.jsonl (same call keys): count each call once.
    hb_keys = {r["key"] for r in load(os.path.join(RES, configs.SOURCES["harness-bias"][0]))}
    for r in load(os.path.join(RES, configs.SOURCES["harness-bias"][1])):
        if r["key"] in hb_keys:
            u_ = _usd(r, "harness-bias") or 0; c_ = _claude(r, "harness-bias", u_) or 0
            aux["harness-bias"] -= c_; codex_aux["harness-bias"] -= u_ - c_
    F["claude_pilot_usd"] = usd(aux["pilot"] + aux["pilot-agentic"]); F["claude_appendix_usd"] = usd(aux["rescue"] + aux["harness-bias"] + aux["trim"])
    F["claude_aux_usd"] = usd(sum(aux.values()))
    F["codex_pilot_usd"] = usd(codex_aux["pilot"] + codex_aux["pilot-agentic"])
    F["codex_appendix_usd"] = usd(codex_aux["rescue"] + codex_aux["harness-bias"] + codex_aux["trim"])
    F["codex_aux_usd"] = usd(sum(codex_aux.values()))
    F["claude_total_usd"] = usd(sp["claude_measured_usd"] + sum(aux.values()))
    F["codex_total_usd"] = usd(sp["codex_proxy_usd"] + sum(codex_aux.values()))
    pr_ = s["pilot_reprice"]; F["pilot_mult_used"] = "{:g}×".format(float(re.search(r"x([\d.]+) priority", next(r["cost_kind"] for r in load(os.path.join(RES, "2026-10-22-pilot.jsonl")) if "x1" in str(r.get("cost_kind")))).group(1))); F["pilot_usd_15x"] = usd(pr_["usd_at_1_5x"]); F["pilot_usd_2x"] = usd(pr_["usd_at_2x"]); F["pilot_reprice_rows"] = str(pr_["rows"])
    F["pilot_reprice_new_rows"] = str(pr_["newly_multiplied_rows"])
    F["pilot_reprice_already_rows"] = str(pr_["previously_multiplied_rows"])
    F["pilot_total_usd"] = usd(sum(r_["usd"] or 0 for src_, _n, _st, r_ in out_rows if src_ == "pilot"))
    for c in NEW_CODEX:
        k = "x_" + c.replace("-", "_"); e, h = ex[c], hard[c]
        F[k + "_k"] = f"{e['passes']}/{e['n']}"; F[k + "_upp"] = usd(e["usd_per_pass"]); F[k + "_med"] = f"{e['latency_s']['median']:.1f}"
        F[k + "_hk"] = f"{h['passes']}/{h['n']}"; F[k + "_hupp"] = usd(h["usd_per_pass"])
    for c in ("luna-high", "sol61-medium"):
        F["x_base_" + c.replace("-", "_") + "_hk"] = f"{hard[c]['passes']}/{hard[c]['n']}" if c in hard else "–"
    need(all(ex[c]["passes"] == ex[c]["n"] for c in ("sol56-high", "astra-medium")), "sol56-high and astra-medium never failed L1-L6")
    need(hard["luna-high"]["passes"] > hard["luna56-high"]["passes"] and ex["luna56-high"]["usd_per_pass"] > ex["luna-high"]["usd_per_pass"], "gpt-6 luna-high beats 5.6 luna-high on L7 and costs less")
    need(hard["astra-medium"]["passes"] == hard["astra-medium"]["n"] > hard["sol56-high"]["passes"], "astra perfect on L7, sol56-high not")
    F["x_sol56_vs_hm"] = f"{ex['sol56-high']['usd_per_pass'] / cfg['haiku-medium']['usd_per_pass']:.0f}×"
    sm_all = cfg["sonnet-medium"]["usd_per_pass"]; perfect = [c for c in list(cfg) + list(ex) if c not in configs.AGY_CONFIGS + configs.RAW_API_CONFIGS + configs.CODEX62_CONFIGS and (cfg.get(c) or ex[c])["passes"] == (cfg.get(c) or ex[c])["n"] and c in hard and hard[c]["passes"] == hard[c]["n"]]
    need(sorted(perfect) == ["astra-medium", "astra-medium-fast", "haiku-high", "sol61-high", "sol61-high-fast", "sonnet-medium"] and min(ex[c]["usd_per_pass"] for c in ("astra-medium", "sol61-high")) > sm_all > ex["haiku-high"]["usd_per_pass"],
         "haiku-high is the cheapest config with no miss anywhere, then sonnet-medium; astra-medium and sol61-high the only others (agy rows are unpriced partial ladders, not in this claim)")
    # haiku-high (exploratory, added 2026-10-24): the parity question, the cheapest config with no miss against the others
    hx, hxh, smh7 = ex["haiku-high"], hard["haiku-high"], hard["sonnet-medium"]
    F["hh_k"] = f"{hx['passes']}/{hx['n']}"; F["hh_hk"] = f"{hxh['passes']}/{hxh['n']}"; F["hh_upp"] = usd(hx["usd_per_pass"]); F["hh_hupp"] = usd(hxh["usd_per_pass"])
    F["hh_med"] = f"{hx['latency_s']['median']:.1f}"; F["hh_p90"] = f"{hx['latency_s']['p90']:.0f}"; F["hh_hmed"] = f"{hxh['latency_s']['median']:.0f}"
    F["hh_vs_hm"] = x(hx["usd_per_pass"], cfg["haiku-medium"]["usd_per_pass"]); F["hh_out_x"] = x(hx["tokens_mean"]["out_tok"], cfg["haiku-medium"]["tokens_mean"]["out_tok"])
    for k, c in (("sm", "sonnet-medium"), ("s61h", "sol61-high"), ("astra", "astra-medium")):
        v = cfg.get(c) or ex[c]; F[f"hh_{k}_x"] = f"{v['usd_per_pass'] / hx['usd_per_pass']:.0f}×"; F[f"hh_{k}_hx"] = f"{hard[c]['usd_per_pass'] / hxh['usd_per_pass']:.0f}×"
        F[f"l7_{k}_med"] = f"{hard[c]['latency_s']['median']:.0f}"
    need(hx["latency_s"]["median"] < min(ex[c]["latency_s"]["median"] for c in ("astra-medium", "sol61-high")) and hx["latency_s"]["median"] > cfg["sonnet-medium"]["latency_s"]["median"],
         "haiku-high is faster than both Codex flagships on L1-L6, slower than sonnet-medium")
    need(hxh["latency_s"]["median"] < min(hard[c]["latency_s"]["median"] for c in ("astra-medium", "sol61-high")) and hxh["latency_s"]["median"] > smh7["latency_s"]["median"],
         "haiku-high is faster than both Codex flagships on L7, slower than sonnet-medium")
    hmx = cfg["haiku-medium"]; need(hmx["passes"] < hmx["n"] and hm7["passes"] < hm7["n"], "haiku-medium misses on L1-L6 and L7; haiku-high is where parity starts")
    need(all(ag[c]["hidden_pass"] == ag[c]["n"] == ag[c]["task_complete"] for c in ("astra-medium", "sol61-high")), "both trusted Codex configs passed every repo task on both rules (hidden tests, and task complete)")
    F["x_s61h_vs_sm"] = x(ex["sol61-high"]["usd_per_pass"], sm_all)
    # Winner: the Codex pick against the Claude config that matches it (both perfect on L1-L6 and L7)
    for k, c in (("s61h", "sol61-high"), ("s61f", "sol61-high-fast")):
        v = ex[c]; need(v["passes"] == v["n"] and v["latency_s"]["median"] > hx["latency_s"]["median"] and v["usd_per_pass"] > hx["usd_per_pass"], f"{c} matches haiku-high's passes but is slower and dearer")
        F[f"{k}_hh_t"] = f"{v['latency_s']['median'] / hx['latency_s']['median']:.1f}×"; F[f"{k}_hh_c"] = f"{v['usd_per_pass'] / hx['usd_per_pass']:.0f}×"
    # trusted Codex builders: who bills what. Codex calls bill the Codex subscription, so their Claude $ is zero by construction.
    ah, sh = ex["astra-medium"], ex["sol61-high"]
    F["x_astra_vs_s61h"] = x(ah["usd_per_pass"], sh["usd_per_pass"])
    need(ah["latency_s"]["median"] < sh["latency_s"]["median"] and ag["astra-medium"]["latency_s"]["median"] < ag["sol61-high"]["latency_s"]["median"], "astra faster than sol61-high")
    F["ag_n"] = str(ag["sol61-high"]["n"]); F["claude_zero"] = usd(0)
    F["ag_hh_k"] = mark(ag["haiku-high"]); need(ag['haiku-high']['hidden_pass'] == ag['haiku-high']['n'] == ag['haiku-high']['task_complete'], "haiku-high passed every repo task on both rules")
    F["ag_claude_med"] = f"{statistics.mean(ag[c]['latency_s']['median'] for c in ('haiku-low', 'sonnet-medium')):.0f}"
    ga = arms
    for c in ("sol61-high+haiku-on-fail", "astra-medium+haiku-on-fail"):
        g = ga[c]; need(g["passes"] == g["n"] and not any(r["repaired"] for r in g["rows"]), f"{c} never failed and never called Haiku on the rescue set"); F["g_" + c.split("-")[0] + "_repairs"] = str(sum(r["repaired"] for r in g["rows"]))
        F["g_" + c.split("-")[0] + "_cupp"] = usd(g["claude_usd_per_pass"])
    F["x_astra_vs_sm"] = f"{ex['astra-medium']['usd_per_pass'] / sm_all:.0f}×"
    F["x_l56_vs_lh"] = x(ex["luna56-high"]["usd_per_pass"], ex["luna-high"]["usd_per_pass"])
    for k, c in (("hl", "haiku-low"), ("sm", "sonnet-medium")):
        F[f"l7_{k}_k"] = f"{hard[c]['passes']}/{hard[c]['n']}"
    F["ci_level"] = "95%"
    F["r_luna_high_bare_miss"] = str(a["luna-high-bare"]["n"] - a["luna-high-bare"]["passes"])
    F["n_exploratory"] = str(len(ex))
    expected = lambda rung: "Easy" if rung == 1 else "Medium" if rung <= 3 else "Hard"
    disagree = [p for p, v in s["problems"].items() if configs.LC[p] != expected(v["rung"])]
    need(disagree, "some LeetCode badges disagree with rung order")
    F["badge_disagreement_items"] = "".join(f"<li>{plabel(p, s['problems'][p]['rung'])} is {configs.LC[p]}.</li>" for p in disagree)
    low, medium = every['luna-low'], every['luna-medium']
    need(medium['usd_per_pass'] <= low['usd_per_pass'] and medium['passes'] > low['passes'],
         "luna-medium dominates luna-low")
    need(usd(medium['usd_per_pass'], sig=1) == usd(low['usd_per_pass'], sig=1), "luna prices round identically")
    F['frontier_caption'] = (
        f"luna-low is not a best trade-off: luna-medium costs the same, {usd(medium['usd_per_pass'], sig=1)} per pass. "
        f"It passes {medium['passes']}/{medium['n']} to luna-low's {low['passes']}/{low['n']}. "
        f"{configs.set_label('main ladder', capital=True)} only; every point counts.")
    if s.get("grok"):
        shown = [c for c in s["grok"] if c not in configs.CHART_HIDDEN]
        covered = sorted({p for c in shown for p in s["grok"][c].get("by_problem", {})})
        hidden = [c for c in s["grok"] if c in configs.CHART_HIDDEN]
        if covered:
            span = f"all {len(covered)} problems" if len(covered) == len(s["problems"]) else f"{len(covered)} of {len(s['problems'])} problems"
            part = ""
            if hidden:
                own = sorted({p for c in hidden for p in s["grok"][c]["by_problem"]})
                part = f" {', '.join(hidden)} ({own[0][:3]}–{own[-1][:3]} only) is not plotted."
            F["grok_chart_note"] = f"Grok: blue hexagons, {span}, outside the best-trade-off line.{part}"
            F["frontier_caption"] += " " + F["grok_chart_note"]
    F['winner_caption'] = (
        f"Numbers: the {nprob}-problem {configs.set_label('main ladder')}, {hl['n']} tries per config. "
        "Time = median seconds. ~ = estimated from tokens; Claude costs are measured.")
    F['winner_other_routes'] = [
        f"⚡ = fast mode: same pass rate, about {F['fm_mult']} list price, faster.",
]
    gap = every['haiku-high']['latency_s']['median'] - cfg['sonnet-medium']['latency_s']['median']
    need(gap > 0, "sonnet-medium is faster than the budget pick haiku-high")
    F['speed_why'] = f"{gap:.1f} s faster than haiku-high."
    tied = ('sol61-high', 'astra-medium', 'haiku-high', 'sonnet-medium')
    perfect = {c for c in every if every[c]['passes'] == every[c]['n'] and c in hard and hard[c]['passes'] == hard[c]['n']
               and c in ag and ag[c]['hidden_pass'] == ag[c]['n'] == ag[c]['task_complete']}
    need(perfect == set(tied), "exactly these configs pass every main, L7 and repo try")
    need(all(every[c]['passes'] == every[c]['n'] and hard[c]['passes'] == hard[c]['n'] for c in ('sol61-high-fast', 'astra-medium-fast')),
         "both ⚡ variants pass every main and L7 try")
    need(every['haiku-high']['usd_per_pass'] < min(every[c]['usd_per_pass'] for c in tied + ('sol61-high-fast', 'astra-medium-fast') if c != 'haiku-high'),
         "haiku-high is the cheapest of these")
    word = {3: "Three", 4: "Four", 5: "Five"}[len(tied)]
    sf = 'sol61-high-fast'
    n_orig = len([c for c in ag if "+" not in c])
    F['winner_intro'] = (f"Of the {n_orig} configs in the original repo-task run, {word.lower()} passed every try there, on the {configs.set_label('main ladder')} and on L7: "
                         "haiku-high, sonnet-medium, sol61-high and astra-medium. "
                         "Repo tasks counted as task complete: hidden and visible tests both pass. "
                         f"{DISP(sf)}, the Default pick, also passed every try it ran: {every[sf]['passes']}/{every[sf]['n']}, "
                         f"{hard[sf]['passes']}/{hard[sf]['n']} on L7 and {F['sol_fast_repo']} repo tasks in a later run.")
    F['winner_price'] = f"haiku-high is the cheapest, at {F['hh_upp']} per pass."
    F['winner_default'] = f"With Codex quota, use {DISP('sol61-high-fast')}."
    F['winner_checks'] = "Run sample tests; send a failed check to haiku-low."
    F['winner_budget'] = f"Cheapest without misses: {DISP('haiku-high')}."
    F['winner_speed'] = f"Fastest with no miss on any set: {DISP('sonnet-medium')}."
    nl7 = hard['sonnet-medium']['n']
    need(all(v['passes'] == v['n'] == nl7 for c, v in hard.items() if c in tied), "every tied config is perfect on the same number of L7 tries")
    F['l7_bound'] = f"{nl7}/{nl7}"; F['l7_lo'] = ci_text(nl7, nl7, None, len(probs)).split()[0].lstrip("≥")  # same bound as the tables: over problems, not tries
    need(all(v['hidden_pass'] == v['n'] for v in ag.values()) and [c for c, v in ag.items() if v['task_complete'] < v['n']] == ['luna-low'],
         "every repo-task run passed our hidden tests; under task complete only luna-low falls short, so repo tasks mostly rank cost and speed")
    F['budget_why'] = f"Cheapest with no misses. haiku-low costs less but misses {hl['n'] - hl['passes']} of {hl['n']}"
    F['model_names'] += (f". terra61 = {ex['terra61-low']['model']}. luna56 = {ex['luna56-high']['model']}, "
                         f"sol56 = {ex['sol56-high']['model']} (older generation)")
    need(a['luna-low-noshell-B1']['passes'] > a['luna-low']['passes'] > a['luna-low-noshell-B2']['passes'], "B1 improves over plain luna-low; B2 passes less often")
    F['noshell_comparison'] = (f"On the {configs.set_label('rescue set')}, B1 passed {a['luna-low-noshell-B1']['passes']}/{a['luna-low']['n']}. "
                               f"Plain luna-low passed {a['luna-low']['passes']}; B2 passed {a['luna-low-noshell-B2']['passes']}.")
    F['verdict_key'] = (
        "✓ pick = a Winner pick. 0 misses / missed N = raw miss count, no ranking. "
        "beaten = another row is as cheap and passes as often. "
        f"trade-off = pricier but passes more. avoid = below {F['min_pass']} on a full main ladder with no cut call, in any lane.")
    F['dropped_pipeline_models'] = " and ".join(dict.fromkeys(
        DISP(c.split('+')[0].removesuffix('-fast')) for c in configs.PLAIN_PIPELINE_DUPLICATES)) + " (normal and ⚡)"
    F['l7_config_count'] = str(len(hard))
    absent = [DISP(c) for c in every if c not in hard]
    F['l7_absent'] = ", ".join(absent[:-1]) + " and " + absent[-1] if len(absent) > 1 else "".join(absent)
    rung_configs = list(cfg) + [c for c in ("sol61-high", "sol61-high-fast", "astra-medium", "astra-medium-fast", "terra61-low", "terra61-low-fast", "terra61-high", "terra61-high-fast") if c in ex]
    at = {}
    for c in rung_configs:
        if every[c]['breaking_point']: at.setdefault(every[c]['breaking_point'], []).append(DISP(c))
    F['rung_breaks'] = "; ".join(f"{' and '.join(cs)} break{'s' if len(cs) == 1 else ''} at {b}" for b, cs in at.items())
    F['bare_rung_break'] = lb['breaking_point']
    F['rung_caption'] = (f"Passes per rung. Tint = a miss; red = {F['break_at']} or less, the breaking point. "
                         f"{configs.set_label('L7 set').split()[0]} excluded.")
    F['pipes_caption'] = (f"Bar length = passes out of {F['rescue_n']}. "
                          "Text by each bar = passes · $ per pass · median seconds.")
    sf, hf = every['sol61-high-fast'], hard['sol61-high-fast']
    need(sf['passes'] == sf['n'] and hf['passes'] == hf['n'], "sol61-high ⚡ passes every main and L7 try")
    F['default_route_scope'] = (f"Tested with plain sol61-high: {F['r_sol61_high_haiku_on_fail_k']} on the "
                                f"{configs.set_label('rescue set')}, one run; sample tests are a weak gate. Haiku never ran.")
    gain = {m: int(F[f'hb_codex_{m}'].split('/')[0]) - int(F[f'hb_claude_{m}'].split('/')[0]) for m in ('luna_low', 'haiku_low')}
    need(gain['luna_low'] > gain['haiku_low'] > 0, "Codex CLI lifted luna-low more than Claude Code lifted haiku-low")
    F['hb_conclusion_copy'] = (f"A Codex-built bench moved the luna-low to haiku-low gap by {F['hb_diff_points']} percentage points and changed no pick; "
                               'a larger bias is not ruled out (<a href="#fair">Whose bench?</a>).')
    F['hb_cause'] = (f"Bench and harness both differ, so the cause is not isolated. haiku-low was near its ceiling before the change ({F['hb_claude_haiku_low']}), which caps its gain at {int(F['hb_claude_haiku_low'].split('/')[1]) - int(F['hb_claude_haiku_low'].split('/')[0])}.")
    lo_pts, hi_pts = map(int, F['hb_range_points'].split(" to "))
    need(lo_pts < int(F['hb_bar_points']) < hi_pts and int(F['hb_diff_points']) < int(F['hb_bar_points']), "the bias point estimate is under the threshold and its range crosses it")
    F['l7_set_description'] = (f"{configs.set_label('L7 set')}: " + ", ".join(plabel(p) for p in probs)
                               + f"; scored separately. Added after every strong config passed L{max(v['rung'] for v in s['problems'].values())}.")
    return F


def md_table(head, rows, bold=None):
    """Persist table cells, including derived numbers, before rendering."""
    return {"head": head, "rows": rows}


ANNOTATIONS = os.path.join(RES, "annotations.json")


def annotations():
    """results/annotations.json: {run_id: {label, note, decided_by, date}}, run ids `<jsonl path>#<key[:12]>`. Reserved for a labelling pass that was never done; it is empty."""
    return json.load(open(ANNOTATIONS)) if os.path.exists(ANNOTATIONS) else {}


def audit_mark(run_ids):
    """' (cause unconfirmed)' when any red-suite run in the cell has no label. Totals stay raw either way."""
    ann = annotations()
    return " (cause unconfirmed)" if any(not ann.get(r, {}).get("label") for r in run_ids) else ""


def audit_footnote(ds_rows_red):
    ann = annotations(); unlabelled = [r for r in ds_rows_red if not ann.get(r, {}).get("label")]
    text = ("Red-suite runs (task_complete false) with no label in results/annotations.json show 'cause unconfirmed' beside their cells. "
            "Counts are raw: no run was dropped or reclassified. The labelling pass planned in October was not done; the Repo-task findings say what was and was not checked.")
    if not unlabelled: text = "Every red-suite run (task_complete false) carries an audit label in results/annotations.json; counts are raw."
    return text


def _inkling_blocks():
    """The two Inkling lanes as summary blocks, so the Results, detail and token tables list them like the Hetzner free lanes."""
    prim = [r for r in summarize.inkling_rows() if r["config"] == configs.INKLING_PRIMARY]
    lad = summarize.inkling_ladder_rows()
    cr = summarize.colab_rows()
    summarize.prefill_hier_boot([prim, lad] + ([cr] if cr else []))
    out = {}
    for c, rr in ((configs.INKLING_PRIMARY, prim), (configs.INKLING_LADDER, lad)):
        b = summarize.config_block(rr); total = sum(r["wall_s"] for r in rr) / 3600 * configs.BOX_USD_PER_HOUR  # estimated from box-hours
        out[c] = {**b, "cost_kind": "box-hours", "usd_per_1k_tokens": None, "usd_total": round(total, 4), "usd_per_call": round(total / len(rr), 6), **_est_per_pass(rr, b)}
    if cr:  # Colab L4: wall x units an hour x dollars a unit
        b = summarize.config_block(cr); total = sum(map(configs.est_usd, cr))
        out[configs.COLAB_CONFIG] = {**b, "cost_kind": configs.COLAB_COST_KIND, "usd_per_1k_tokens": None, "usd_total": round(total, 4), "usd_per_call": round(total / len(cr), 6), **_est_per_pass(cr, b)}
    return out


def _est_per_pass(rr, b):
    """Estimated $ per pass for a rate-priced lane, by the rule every cut lane follows: finished calls in the headline figure, every call beside it."""
    done = [configs.est_usd(r) for r in rr if not summarize.not_measured(r)]; every = [configs.est_usd(r) for r in rr]
    return {"usd_per_pass": round(sum(done) / b["passes"], 6) if b["passes"] else None,
            **({"usd_per_pass_all_calls": round(sum(every) / b["passes"], 6) if b["passes"] else None} if b.get("not_measured") else {})}


def _tables(s, arms):
    T = {}; cfg, ex = s["configs"], {**s["exploratory"], **s.get("hetzner", {}), **_inkling_blocks()}; nprob = len(s["problems"])
    if s.get("grok"):
        T["grok"] = md_table(["config", "coverage", "passed", "$ per pass", "total $ (CLI-measured)", "median s"],
            [[DISP(c), f'{len(v["by_problem"])} of {nprob} problems', finished_text(v, f'{pct(v["pass_at_1"])} ({v["passes"]}/{v["n"]})'),
              usd(v["usd_per_pass"]) + (FINISHED_ONLY if v.get("not_measured") else ""), usd(v["usd_total"]), f'{median_seconds(v):.1f}'] for c, v in s["grok"].items()])
    T["result"] = md_table(["config", "pass rate", "95% CI", "median s", "slow-call time s", "$ per pass", "total $ (all calls)", "$ kind"],
                           [[DISP(c) + (" †" if c in ex else ""), finished_text(v, f"{pct(v['pass_at_1'])} ({v['passes']}/{v['n']})"), ci_text(v["passes"], v["n"], v["ci95"], summarize.ci_clusters(v, nprob)),
                             latency_text(c, median_seconds(v)), latency_text(c, v['latency_s']['p90']), pass_price_text(v), price_text(v, v["usd_total"]), v["cost_kind"]]
                            for c, v in {**cfg, **ex}.items()])
    T["result_detail"] = md_table(["config", "tries", "pass rate 95% CI", "slow-call time s", "total $ (all calls)"],
                                  [[DISP(c) + (" †" if c in ex else ""), finished_text(v, f"{v['passes']}/{v['n']}"), ci_text(v["passes"], v["n"], v["ci95"], summarize.ci_clusters(v, nprob)),
                                    latency_text(c, v['latency_s']['p90']), "unmetered" if v["cost_kind"] == "unmetered" else ("~" if v["cost_kind"] == "proxy" else "") + price_text(v, v["usd_total"])]
                                   for c, v in sorted({**cfg, **ex}.items(), key=lambda pair: configs.low_context(pair[0]))])
    T["tokens"] = md_table(["config", "mean input", "of which cached", "mean output", "of which reasoning", "$ per 1k tokens"],
                           [[DISP(c) + (" †" if c in ex else "")] + (["–"] * 5 if v["cost_kind"] == "unmetered" and c not in configs.AGY_CONFIGS else [n(v["tokens_mean"]["in_tok"]), n(v["tokens_mean"]["cached_tok"]), n(v["tokens_mean"]["out_tok"]),
                             n(v["tokens_mean"]["reasoning_tok"]), price_text(v, v["usd_per_1k_tokens"])])
                            for c, v in {**cfg, **ex}.items()])
    from bench.arms import LEVELS
    fl = s["trim"]["floor"]; names = {"base": "stock harness", "nodoc": "+ no project docs", "noctx": "+ no env/permission context", "nofeat": "+ tool features off",
                                       "mininst": "+ one-line system prompt", "noshell": "+ shell tools off"}
    lv = [lv_ for lv_ in LEVELS if any(k.endswith("/" + lv_) for k in fl)]
    T["floor"] = md_table(["model"] + [names[lv_] for lv_ in lv],
                          [[{"luna": "gpt-6-luna", "terra": "gpt-5.6-terra"}[m]] + [n(fl[f"{m}/{lv_}"]["in_tok"]) for lv_ in lv] for m in dict.fromkeys(k.split("/")[0] for k in fl)])
    hard = s["hard"]; hp = sorted({p for v in hard.values() for p in v["by_problem"]})
    T["l7"] = md_table(["config", "passed", "95% CI"] + [plabel(p) for p in hp] + ["median s", "mean reasoning tokens", "$ per pass", "$ kind"],
                       [[c, finished_text(v, f"{v['passes']}/{v['n']}"), ci_text(v["passes"], v["n"], v["ci95"], len(hp))]
                        + [("–" if p not in v.get("tries_by_problem", {p: 5}) else f"{v['by_problem'].get(p, 0)}/{v.get('tries_by_problem', {p: 5})[p]}")
                           + (f"; {cut} cut at cap, not measured" if (cut := v["by_group"].get(p, {}).get("not_measured")) else "") for p in hp]
                        + [f"{median_seconds(v):.1f}", n(v["tokens_mean"]["reasoning_tok"]), f"{usd(v['usd_per_pass'])}" + (FINISHED_ONLY if v.get("not_measured") and v["usd_per_pass"] is not None else ""), v["cost_kind"]] for c, v in hard.items()])
    fail = s["failures"]; cols = list(dict.fromkeys(c for f in fail.values() for c in f["cells"]))
    ab = {"wrong": "w", "crash": "c", "timeout": "t", "no_code": "n"}

    def cell(d):
        if not d: return "–"
        f = " ".join(f"{k}{ab[o]}" for o, k in sorted(d["fails"].items()))
        k = f"**{d['passed']}**" if d["passed"] * REPEATS <= ESC_MAX * d["n"] else str(d["passed"])
        return k + (f" ({f})" if f else "")
    T["fail"] = md_table(["problem"] + cols, [[plabel(p, f["rung"])] + [cell(f["cells"].get(c)) for c in cols] for p, f in fail.items()])
    ag = s["agentic"]; selected_keys = {r["key"] for r in summarize.agentic_rows()}
    red = defaultdict(list)
    for r in summarize.agentic_rows():
        if not r.get("task_complete", r["visible_pass"] and r["hidden_pass"]): red[r["config"]].append(f"{r['_file']}#{r['key'][:12]}")
    at = [r for r in json.load(open(os.path.join(RES, "agentic_tests.json"))) if r["key"] in selected_keys]
    T["agentic"] = md_table(["config", "task complete (hidden alone in brackets)", "runs that wrote the requested test file", "test functions added", "median s", "$ per run", "$ per complete task", "$ kind"],
                            [[c, f"{v['task_complete']}/{v['n']} complete ({v['hidden_pass']}/{v['n']} hidden){audit_mark(red[c])}", f"{v['own_tests_written']}/{v['n']}",
                              (lambda rr: "no transcripts" if not rr else str(sum(r["test_functions_added"] for r in rr)) if all(r["test_functions_added"] is not None for r in rr)
                               else f"≥{sum(r['test_functions_lower_bound'] for r in rr)}")([r for r in at if r["config"] == c]),
                              f"{median_seconds(v):.1f}", f"{usd(v['usd_per_run'])}", usd(v["usd_per_pass"]), v["cost_kind"]] for c, v in sorted(ag.items(), key=lambda kv: (kv[1]["usd_per_run"] is None, kv[1]["usd_per_run"] or 0))])
    rg = t1_regrade(); byc = defaultdict(list)
    for r in rg:
        if r["status"] == "regraded" and r["config"] not in configs.GROK_CONFIGS: byc[(r["file"], r["config"])].append(r)  # Grok configs are named only in the Grok section
    T["t1_regrade"] = md_table(["config", "run set", "t1 runs regraded", "hidden as graded", "hidden under stricter suite", "task complete under stricter suite"],
                               [[c, "clean-home rerun", str(len(v)), f"{sum(r['old_hidden_pass'] for r in v)}/{len(v)}",
                                 f"{sum(r['new_hidden_pass'] for r in v)}/{len(v)}", f"{sum(r['task_complete'] for r in v)}/{len(v)}"]
                                for (f, c), v in sorted(byc.items())])
    a = arms
    T["rescue"] = md_table(["config", "passed", "$ per pass", "median s"], [[v["label"], f"{v['passes']}/{v['n']}", f"{usd(v['usd_per_pass'])}", f"{median_seconds(v):.1f}"] for v in a.values()])
    pr = s["trim"]["pair"]; lab = {"haiku": "haiku-low, tools off", "luna/base": "luna-low, stock harness", "luna/nofeat": "luna-low, tool features off", "luna/noshell": "luna-low, stripped"}
    T["pilot"] = md_table(["config", "passes", "median input", "median s", "$ per call", "$ kind"],
                          [[lab[c], f"{v['passes']}/{v['n']}", n(v["in_median"]), f"{median_seconds(v):.1f}", f"{usd(v['usd_per_call'])}", v["cost_kind"]] for c, v in pr.items() if c in lab])
    T["quality"] = quality_table(s)
    T["fastmode"], T["blind"] = fastmode_tables(s)
    T["configs"] = md_table(["config", "CLI", "model", "effort"], [[c, {"claude": "Claude Code", "codex": "Codex CLI"}[v["cli"]], v["model"], v["effort"]] for c, v in cfg.items()])
    return T


def method_appendix(ds):
    """Pooled harness outcomes and failure counts, with their scopes stated on the page."""
    identity = lambda r: tuple(r[k] for k in ("config", "phase", "problem", "repeat"))
    comparison = []
    for track, original in (("function", load(FUNC)), ("harness_bias", _harness_rows())):
        old = {identity(r): r for r in original}
        clean = load(os.path.join(RES, "appendix", "isolation", f"{track}.jsonl"))
        need(len({identity(r) for r in clean}) == len(clean), f"unique clean {track} calls")
        need(all(identity(r) in old for r in clean), f"clean {track} calls match original rows")
        comparison.extend((r, old[identity(r)]) for r in clean)
    isolation = {"calls_matched": len(comparison),
                 "passes_isolated": sum(r["passed"] for r, _ in comparison),
                 "passes_original": sum(r["passed"] for _, r in comparison)}
    for key, expected in (("calls_matched", 995), ("passes_isolated", 889), ("passes_original", 890)):
        need(isolation[key] == expected, f"computed isolation comparison {key} is {expected}")
        ds["facts"]["isolation_" + key] = str(isolation[key])
    # The paired run only (60 tries per cell), so both benches compare like for like.
    rows = _harness_rows()
    bench = {'claude-one-shot': "Claude's bench", 'codex-tool-loop': "Codex's bench"}
    cell, cells = {}, []
    for c in harness_bias.CFGS:
        for h, name in bench.items():
            rs = [r for r in rows if (r['harness'], r['config']) == (h, c)]
            cli = '' if h == 'claude-one-shot' else (' (Claude Code)' if c.startswith('haiku') else ' (Codex CLI)')
            passes = sum(r['passed'] for r in rs)
            need(passes > 0, f"{c} has passes on {h} for per-pass measures")
            cell[c, h] = dict(usd=sum(r['cost_usd'] for r in rs), seconds=sum(r['wall_s'] for r in rs), passes=passes)
            cell[c, h].update(upp=cell[c, h]['usd'] / passes, tpp=cell[c, h]['seconds'] / passes)
            cells.append([c, name + cli, f"{passes}/{len(rs)}",
                          ('~' if c.startswith('luna') else '') + usd(cell[c, h]['upp']),
                          f"{cell[c, h]['tpp']:.1f}"])
    ds['tables']['harness_strengths'] = md_table(['model', 'bench', 'passed', '$ per pass', 'time per pass (s)'], cells)
    one, loop = cell['luna-low', 'claude-one-shot'], cell['luna-low', 'codex-tool-loop']
    need(loop['upp'] > 2 * one['upp'] and loop['tpp'] > 2 * one['tpp'], "Codex's bench costs luna-low over 2x in $ and time per pass")
    # Codex's first step: replay a subset of our main-run cells before the paired run.
    sub = [r for r in load(os.path.join(RES, "appendix", "codex_harness.jsonl")) if r['repeat'] <= 2]
    ours = {(r['config'], r['problem'], r['repeat']): r['passed'] for r in summarize.function_rows() if r['phase'] == 'main'}
    need(sub and all(r['passed'] and ours[r['config'], r['problem'], r['repeat']] for r in sub),
         "every subset cell passed on both benches")
    ds['facts']['hb_subset'] = f"It first replayed {len(sub)} of our {' and '.join(sorted({r['config'] for r in sub}))} results. All passed on both."
    hh1, hh2 = cell['haiku-low', 'claude-one-shot'], cell['haiku-low', 'codex-tool-loop']
    need(0.8 < hh2['tpp'] / hh1['tpp'] < 1.25 and hh2['upp'] / hh1['upp'] < 1.5,
         "Codex's bench barely moved haiku-low's time and cost per pass")
    ds['facts']['hb_haiku_cost'] = (f"haiku-low cost {hh2['upp'] / hh1['upp']:.1f}× as much per pass. "
                                     f"Time per pass was {hh2['tpp'] / hh1['tpp']:.1f}× as long.")
    tot = lambda h: sum(cell[c, h]['usd'] for c in harness_bias.CFGS) / sum(cell[c, h]['passes'] for c in harness_bias.CFGS)
    ds['facts']['hb_total_x'] = f"{tot('codex-tool-loop') / tot('claude-one-shot'):.1f}×"
    ds['facts']['hb_luna_cost'] = (f"luna-low cost {loop['upp'] / one['upp']:.1f}× as much per pass. "
                                    f"Time per pass was {loop['tpp'] / one['tpp']:.1f}× as long.")
    s = ds['report']
    counts = []
    for key, label in (('configs', 'main ladder'), ('hard', 'L7 set')):
        v = s[key]['haiku-low']
        counts.append([configs.set_label(label), v['n'], v['outcomes'].get('timeout', 0),
                       v['outcomes'].get('crash', 0), v['outcomes'].get('wrong', 0)])
    ds['tables']['haiku_failures'] = md_table(['set', 'tries', 'too slow', 'crashes', 'wrong outputs'], counts)


def quality_rows():
    selected = {r["key"] for r in summarize.function_rows()}
    return [r for r in load(QUALITY) if r["key"] in selected]


def quality_fast_parts(s):
    """Keep main-ladder and separate subset scores apart."""
    q = [r for r in quality_rows() if r.get("outcome") == "pass"]
    names = ("sol61-high-fast", "astra-medium-fast")
    main = {c: sum(r["config"] == c and r["phase"] in ("main", "exploratory", "escalation") for r in q) for c in names}
    subset = {c: sum(r["config"] == c and r["phase"] == "fastmode" for r in q) for c in names}
    first = (f"{DISP(names[0])} and {DISP(names[1])}: main-ladder solutions not scored."
             if not any(main.values()) else " ".join(f"{DISP(c)}: {main[c]} main-ladder solutions scored." for c in names))
    short = configs.set_label('rescue set').removesuffix(' set')
    second = " ".join(f"{DISP(c)}'s {subset[c]}-attempt {short} run is scored below;" if subset[c]
                      else f"{DISP(c)} has no {short} scores." for c in names)
    return [first, second]


def quality_fast_note(s):
    return " ".join(quality_fast_parts(s))


def quality_table(s):
    q = [r for r in quality_rows() if r.get("phase") in ("main", "exploratory", "escalation") and r.get("outcome") == "pass"]
    if not q: return "_results/quality.jsonl not generated yet._"
    med = lambda xs: statistics.median(xs) if xs else None
    order = list(s["configs"]) + list(s["exploratory"])
    out = []
    for c in order:
        rr = [r for r in q if r["config"] == c]  # luna-high's 15 escalation calls are part of its full-ladder run (same cache keys)
        if not rr: continue
        need(len(rr) == (s["configs"].get(c) or s["exploratory"][c])["passes"], f"quality rows cover every passing {c} solution")
        tr = [r["time_ratio"] for r in rr if r.get("time_ratio") is not None]; mr = [r["mem_ratio"] for r in rr if r.get("mem_ratio") is not None]
        slow = sum(1 for r in rr if r.get("time_exp") is not None and r.get("ref_time_exp") is not None and r["time_exp"] - r["ref_time_exp"] > GROWTH_MARGIN)
        out.append([DISP(c) + (" †" if c in s["exploratory"] else ""), str(len(rr)), f"{med([r['loc'] for r in rr]):.0f}", f"{med([r['cc_max'] for r in rr]):.0f}",
                    f"{sum(r['lint_warnings'] for r in rr) / len(rr):.2f}", f"{med(tr):.2f}" if tr else "–", f"{slow}", f"{med(mr):.2f}" if mr else "–"])
    return md_table(["config", "passing solutions", "median LOC", "median max complexity", "lint warnings per solution", "time vs ref",
                     "worse growth", "mem vs ref"], out)


BLIND = os.path.join(ROOT, "results", "appendix", "blind_readability.json")
FM_LABEL = {"sol61-high": "sol61-high, default tier (separate control run, repeats {lo}-{hi})", "sol61-high-fast": "sol61-high ⚡", "sol61-xhigh": "sol61-xhigh, default tier"}


def fastmode_tables(s):
    fm = s.get("fastmode") or {}
    if not fm: return "_no fast-mode runs yet._", "_no blind read yet._"
    q = [r for r in quality_rows() if r.get("phase") == "fastmode" and r.get("outcome") == "pass"]; out = []
    for c, v in fm.items():
        rr = [r for r in q if r["config"] == c]; need(len(rr) == v["passes"], f"quality rows cover every passing fast-mode {c} solution")
        tr = [r["time_ratio"] for r in rr if r.get("time_ratio") is not None]
        out.append([FM_LABEL[c].format(lo=min(v["repeats"]), hi=max(v["repeats"])), f"{v['passes']}/{v['n']}", f"{v['median_s']:.1f}", n(v["out_median"]), f"{usd(v['usd_per_pass'], sig=3)}",
                    f"{statistics.median(r['loc'] for r in rr):.0f}", f"{statistics.median(r['cc_max'] for r in rr):.0f}",
                    f"{sum(r['lint_warnings'] for r in rr) / len(rr):.2f}", f"{statistics.median(tr):.2f}" if tr else "–"])
    t1 = md_table(["config", "passed", "median s", "median output tokens", "$ per pass (proxy)", "median LOC", "median max complexity",
                   "lint per solution", "time vs ref"], out)
    b = json.load(open(BLIND)) if os.path.exists(BLIND) else None
    if not b: return t1, "_no blind read yet._"
    cs = sorted({i["config"] for i in b["items"]}, key=lambda c: -statistics.mean(i["score"] for i in b["items"] if i["config"] == c))
    t2 = md_table(["config", "solutions read", "mean score (1 to 10)", "would block"],
                  [[c, str(sum(1 for i in b["items"] if i["config"] == c)), f"{statistics.mean(i['score'] for i in b['items'] if i['config'] == c):.2f}",
                    str(sum(i["block"] for i in b["items"] if i["config"] == c))] for c in cs])
    return t1, t2


def _project(ds, summary):
    """Enrich the canonical rows, then expose the historical layout as a read-only view.

    summarize supplies paired statistics and experiment-specific metadata, never
    a second on-disk input. Shared measurements always come from the tidy rows.
    """
    summary = copy.deepcopy(summary)
    for block, source, set_ in (("configs", "main", "main ladder"), ("exploratory", "main", "main ladder"),
                                ("hetzner", "main", "partial ladder"), ("hard", "main", "L7 set"), ("agentic", "agentic", "repo tasks"), ("grok", "main", "partial ladder")):
        for c, v in summary.get(block, {}).items():
            r = get(ds, c, "partial ladder" if block == "exploratory" and c in configs.ONE_REPEAT + configs.ONE_PASS_CONFIGS + configs.DEVIN_CONFIGS + configs.AGY_CONFIGS + configs.CODEX62_PARTIAL else set_, source)
            r.update({k: v[k] for k in ("cli", "model", "effort", "outcomes", "breaking_point") if k in v})
            v.update({"n": r["n"], "passes": r["passes"], "pass_at_1": r["pass_rate"], "misses": r["misses"],
                      "ci95": r["ci95"] or [r["pass_rate"], r["pass_rate"]], "ci95_plot": r["ci95_plot"],
                      "usd_per_pass": r["usd_per_pass"], "usd_text": pass_price_text(r), "usd_per_call": r["usd_per_call"], "usd_total": None if r["cost_kind"] in ("unmetered", "free-tier", "local") else r["spend"],
                      "claude_usd_per_pass": r["claude_usd_per_pass"], "usd_saved_per_pass": r["usd_saved_per_pass"],
                      "usd_per_1k_tokens": r["usd_per_1k_tokens"], "by_group": r["by_group"],
                      "input_floor": r["input_floor"], "cost_kind": r["cost_kind"],
                      "latency_s": {"median_raw": r["median_s_raw"], "median": r["median_s"], "p25": r["p25_s"], "p75": r["p75_s"], "p90": r["p90_s"], "max": r["max_s"]},
                      "tokens_mean": {"in_tok": r["tokens_in_mean"], "cached_tok": r["tokens_cached_mean"],
                                      "out_tok": r["tokens_out_mean"], "reasoning_tok": r["tokens_reasoning_mean"]},
                      "by_rung": {g: {"passed": k, "n": n} for g, (k, n) in r["by_rung"].items()}})
            if block == "agentic":
                v.update(hidden_pass=r["hidden_pass"], hidden_pass_rate=round(r["hidden_pass"] / r["n"], 4), usd_per_run=r["usd_per_call"])
            # Additional numeric evidence is retained on the canonical row too.
            r["details"] = {k: v[k] for k in v if k not in ("latency_s", "tokens_mean", "by_rung", "by_group")}
    return summary


def _rescue(ds, arms, checked):
    """Keep measured arms on their own rows; only derived fast arms use a builder slice."""
    out = {}
    for c, a in arms.items():
        source, set_ = ("rescue", "rescue arms") if ("rescue", c) in configs.REGISTRY else ("main", "rescue set")
        r = get(ds, c, set_, source)
        a.update({k: r[k] for k in ("passes", "n", "pass_rate", "usd_per_pass", "claude_usd_per_pass", "median_s", "median_s_raw",
                                  "p25_s", "p75_s", "misses", "usd_saved_per_pass")})
        a["usd_total"] = r["spend"]
        a["derived"] = r["derived"]
        a["metrics_from"] = {"source": source, "config": c, "set": set_}
        out[c] = {k: v for k, v in a.items() if k != "rows"}
    for c in ("sol61-high-fast", "astra-medium-fast"):
        evidence = checked[c]
        need(evidence["all"]["failures"] == 0, f"{c} would need a Haiku call; pipeline was not run")
        p = evidence["rescue"]["pipeline"]; r = get(ds, c, "rescue set")
        need(p is not None and p["passes"] == r["passes"] and p["n"] == r["n"]
             and round(p["usd_per_pass"], 6) == r["usd_per_pass"]
             and round(p["median_s"], 2) == r["median_s"], f"{c} derived pipeline equals its builder")
        out[c + "+haiku-on-fail"] = dict(out[c], derived=True, derived_note=evidence["rescue"]["status"],
                                         derived_from={"source": "main", "config": c, "set": "rescue set"})
    return out


def _currency_ticks(values):
    """Dollar axis labels for every subset of the explorer, formatted once here.

    Axis bounds depend only on the selected min/max and linear/log mode. Keep
    the browser's geometry interactive without giving it another dollar formatter.
    """
    labels = {0.0: usd(0)}
    for low in values:
        for high in values:
            if low > high: continue
            lo, hi = low / 1.5, high * 1.5
            for e in range(math.floor(math.log10(lo)), math.ceil(math.log10(hi)) + 1):
                for m in (1, 2, 5):
                    v = m * 10 ** e
                    if lo * .999 <= v <= hi * 1.001: labels[v] = usd(v)
            pad = (high - low or abs(high) or 1) * .12
            lo, hi = max(0, low - pad), high + pad
            step = 10 ** math.floor(math.log10((hi - lo) / 5))
            step *= next(m for m in (1, 2, 2.5, 5, 10) if (hi - lo) / (m * step) <= 6)
            v = math.ceil(lo / step) * step
            while v <= hi + 1e-12:
                v = float(f"{v:.10g}")
                labels[v] = usd(v)
                v += step
    return sorted(labels.items())


def joined_names(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _equivalents(ds):
    """Codex vs Claude: for each Claude config, the cheapest Codex config on the main ladder that passes at least as often."""
    rows = [r for r in ds["rows"] if r["source"] == "main" and r["set"] == "main ladder" and r["usd_per_pass"]]
    claude = sorted((r for r in rows if r["family"] == "Claude"), key=lambda r: (r["pass_rate"], r["usd_per_pass"]))
    codex = [r for r in rows if r["family"] == "Codex"]
    pct = lambda r: f'{r["pass_rate"]:.0%}'
    need(all(r["n"] == REPORT_PROBLEMS * REPEATS and not r.get("not_measured") for r in claude + codex), "every matched row has the same 60 finished calls")
    def noise(target, match, pool):
        """The match rests on a few calls when a cheaper other-vendor config is only 1 to NOISE_CALLS calls short of the target."""
        near = [q for q in pool if q["usd_per_pass"] < match["usd_per_pass"] and 0 < target["passes"] - q["passes"] <= NOISE_CALLS]
        if not near: return "–"
        q = min(near, key=lambda q: (target["passes"] - q["passes"], q["usd_per_pass"])); gap = target["passes"] - q["passes"]
        return f'within noise: {q["display"]} is {gap} call{"s" if gap > 1 else ""} short'
    out, pairs = [], []
    for r in claude:
        m = min((q for q in codex if q["pass_rate"] >= r["pass_rate"]), key=lambda q: q["usd_per_pass"])
        pairs.append((r, m))
        # one column per measure, "Claude → Codex", so both sides stay visible on a narrow screen
        out.append([f'{r["display"]} → {m["display"]}', f'{pct(r)} → {pct(m)}', f'{usd(r["usd_per_pass"])} → ~{usd(m["usd_per_pass"])}',
                    f'{r["median_s"]:.0f} → {m["median_s"]:.0f}', noise(r, m, codex)])
    ds["tables"]["equiv"] = md_table(["Claude → Codex match", "passed", "$ per pass", "median s", "rests on"], out)
    undercut = [(r, m) for r, m in pairs if m["usd_per_pass"] <= r["usd_per_pass"]]
    need(undercut and len(undercut) < len(pairs), "some, not all, cheapest Codex matches cost less per pass at list price")
    slower = [(r, m) for r, m in pairs if m["median_s"] > r["median_s"]]
    need(slower and len(slower) < len(pairs), "some, not all, cheapest Codex matches are slower")
    top = [r for r in claude if r["pass_rate"] == 1]
    tops = {m["config"] for r, m in pairs if r["pass_rate"] == 1}
    need(len(tops) == 1 and top, "the 100% Claude configs share one cheapest Codex match")
    tm = next(m for r, m in pairs if r["pass_rate"] == 1)
    F = ds["facts"]
    fast = min((q for q in codex if q["pass_rate"] == 1), key=lambda q: q["median_s"])
    need(fast["usd_per_pass"] > tm["usd_per_pass"], "the fastest 100% Codex config costs more than the cheapest")
    F["equiv_fastest"] = f'Fastest Codex at 100%: {fast["display"]}, {fast["median_s"]:.0f} s. It costs {usd(fast["usd_per_pass"])} per pass.'
    lo = claude[0]  # best Codex config at no more than 1.5x the weakest Claude config's price
    near = max((q for q in codex if q["usd_per_pass"] <= 1.5 * lo["usd_per_pass"]), key=lambda q: q["pass_rate"])
    need(near["pass_rate"] < lo["pass_rate"], f"{near['config']} passes less often than {lo['config']}")
    F["equiv_near"] = f'At {lo["display"]}\'s price, the best Codex is {near["display"]}: {pct(near)} to {pct(lo)}.'
    # The other way: every Codex config, matched to the cheapest Claude config that passes at least as often.
    back = []
    for q in sorted(codex, key=lambda q: (q["pass_rate"], q["usd_per_pass"])):
        m = min((r for r in claude if r["pass_rate"] >= q["pass_rate"]), key=lambda r: r["usd_per_pass"])
        back.append((q, m))
    ds["tables"]["equiv_back"] = md_table(["Codex → Claude match", "passed", "$ per pass", "median s", "rests on"],
        [[f'{q["display"]} → {m["display"]}', f'{pct(q)} → {pct(m)}', f'~{usd(q["usd_per_pass"])} → {usd(m["usd_per_pass"])}',
          f'{q["median_s"]:.0f} → {m["median_s"]:.0f}', noise(q, m, claude)] for q, m in back])
    ds["tables"]["equiv_all"] = md_table(["Config → cheapest match", "passed", "$ per pass", "median s", "rests on"],
                                         ds["tables"]["equiv_back"]["rows"] + out)
    marked = {r["config"] for r, m in pairs if noise(r, m, codex) != "–"} | {q["config"] for q, m in back if noise(q, m, claude) != "–"}
    total = REPORT_PROBLEMS * REPEATS
    F = ds["facts"]
    F["equiv_noise"] = (f"A match can turn on one call in {total}. {len(marked)} of the {len(pairs) + len(back)} rows are marked within noise: a cheaper other-vendor config is only 1 to {NOISE_CALLS} calls short of the target "
                        "and the intervals overlap, so read those matches as ties.")
    F["equiv_terra_note"] = "Terra prices in this table keep every call. " + F["terra_loop_cost"]
    forward = {r['config']: m for r, m in pairs}
    reverse = {q['config']: m for q, m in back}
    need({c: m['config'] for c, m in forward.items()} == {
        'haiku-low': 'terra61-high', 'haiku-medium': 'terra61-low',
        'haiku-high': 'terra61-low', 'sonnet-medium': 'terra61-low'},
         "Winner Claude-to-Codex summary covers every cheapest main-ladder pass-rate match")
    need(reverse['sol61-medium']['config'] == 'haiku-medium' and reverse['sol61-high']['config'] == 'haiku-high'
         and reverse['terra61-low']['config'] == 'haiku-high' and reverse['terra61-high']['config'] == 'haiku-medium',
         "Winner Codex-to-Claude summary uses the cheapest main-ladder pass-rate matches")
    groups = {}
    for r, m in pairs:
        groups.setdefault(m["display"], []).append(r["display"])
    shown = ('terra61-low', 'terra61-high', 'sol61-medium', 'sol61-high')
    need({r["config"] for r, _ in pairs} <= marked and set(shown) <= marked, "every Winner match line rests on 1 to 3 calls")
    rests = f" Each rests on 1 to {NOISE_CALLS} calls of {total}: within noise."
    F['winner_claude_to_codex'] = (
        "Cheapest main-ladder pass-rate matches, Claude → Codex: "
        + ". ".join(f"{joined_names(names)} → {match}" for match, names in groups.items()) + "." + rests)
    F['winner_codex_to_claude'] = (
        "Cheapest main-ladder pass-rate matches, Codex → Claude: "
        + "; ".join(f"{DISP(c)} → {reverse[c]['display']}" for c in shown) + "." + rests)
    cheaper = [q for q, m in back if m["usd_per_pass"] < q["usd_per_pass"]]
    dearer = [q for q, m in back if m["usd_per_pass"] >= q["usd_per_pass"]]
    need(dearer and all(q["display"].startswith("luna-") for q in dearer), "only luna configs undercut their Claude match on price")
    need(all(q["usd_per_pass"] < m["usd_per_pass"] for q, m in back if q in dearer),
         "every luna price exception strictly undercuts its Claude match")
    need(all(m["pass_rate"] > q["pass_rate"] for q, m in back if q in dearer), "and each of those passes less often than its match")
    need(len(pairs) == len(claude) and len(back) == len(codex), "the merged match table covers both vendors in both directions")
    need(cheaper and len(cheaper) + len(dearer) == len(back), "every reverse match has a pinned price comparison")
    tiers = {"gpt62": [q for q in codex if q["config"] in configs.CODEX62_CONFIGS], "fast": [q for q in codex if q["config"].endswith("-fast") and q["config"] not in configs.CODEX62_CONFIGS]}
    tiers["default"] = [q for q in codex if q not in tiers["gpt62"] + tiers["fast"]]  # the count below is of configs, so twins and GPT-6.2 lanes are named
    F["equiv_takeaway"] = (
        f'All {len(pairs)} Claude configs have Codex matches. {len(pairs) - len(undercut)} of {len(pairs)} cost more at list price; '
        + joined_names([f'{m["display"]} costs less than {r["display"]}' for r, m in undercut]) + ". "
        f'{len(slower)} of {len(pairs)} also run slower. '
        + " ".join(f'{m["display"]} runs faster than {joined_names(ns)}.' for m, ns in
                   ((m, [r["display"] for r2, m2 in pairs if m2 is m and m2["median_s"] <= r2["median_s"] for r in [r2]])
                    for m in {id(m): m for _, m in pairs}.values()) if ns) + " "
        f'All {len(back)} Codex configs ({len(tiers["default"])} default tier, {len(tiers["fast"])} fast-mode twins, {len(tiers["gpt62"])} GPT-6.2 fast lanes) have Claude matches. Claude is cheaper for {len(cheaper)}. '
        'Only luna undercuts its Claude match, with more misses.')
    F["equiv_back_takeaway"] = (f'Every Codex config has a Claude match. It is cheaper for {len(cheaper)} of {len(back)}. '
                                'Only luna (not luna56) costs less, and it misses more.')



def _interesting(ds):
    """Findings the operator flagged as worth sharing. Each line is computed and pinned."""
    F, ml = ds["facts"], "main ladder"
    hl, hh = (get(ds, c, ml) for c in ("haiku-low", "haiku-high"))
    need(hl["passes"] < hl["n"] == hh["n"] == hh["passes"] and hl["usd_per_pass"] < hh["usd_per_pass"],
         "haiku-high avoids cheaper haiku-low's main-ladder misses")
    F["winner_fallback"] = (f'Codex out? Use haiku-high: {hh["passes"]}/{hh["n"]} passed on the main ladder. '
                            f'It costs {usd(hh["usd_per_pass"])} per pass, cheapest among configs with no misses.')
    checks = ds["derived_pipelines"]
    need(all(checks[c]["all"]["n"] > 0 and checks[c]["all"]["failures"] == 0
             and checks[c]["rescue"]["pipeline"] is not None
             for c in ("sol61-high-fast", "astra-medium-fast")),
         "fast-mode pipelines equal their builders because every cached example check passed")
    repairs = sum(checks[c]["all"]["failures"] for c in ("sol61-high-fast", "astra-medium-fast"))
    need(repairs == 0, "Haiku made zero repairs in the derived fast-mode arms")
    F["fast_pipeline_note"] = ("Fast-mode pipelines equal their builders because every example check passed. "
                               f"Haiku made {repairs} repairs.")
    for c in ("sol61-high", "astra-medium"):
        pipe, plain = get(ds, c + "+haiku-on-fail", "rescue arms", "rescue"), get(ds, c, "rescue set")
        need(pipe["spend_claude"] == 0 and pipe["passes"] == plain["passes"], f"{c} →H fail: Haiku never ran and passes match the plain row")
    fast, old, new = (get(ds, c, ml) for c in ("sol61-high-fast", "sol56-high", "sol61-high"))
    need(fast["pass_rate"] == old["pass_rate"] == new["pass_rate"] == 1, "sol61-high, its ⚡ run and sol56-high all pass every main try")
    need(old["median_s"] < fast["median_s"] < new["median_s"], "older sol56-high beats sol61-high ⚡ on speed, which beats plain sol61-high")
    need(old["usd_per_pass"] < 1.25 * fast["usd_per_pass"], "sol56-high costs under 25% more than sol61-high ⚡")
    need(new["usd_per_pass"] < fast["usd_per_pass"] < old["usd_per_pass"], "plain sol61-high is the cheapest of the three, sol56-high the dearest")
    F["int_sol"] = " ".join([
        'sol56-high is a generation older than sol61-high. Both pass every main-ladder try.',
        f'sol56-high takes {old["median_s"]:.1f} s at ~{usd(old["usd_per_pass"])} per pass.',
        f'sol61-high takes {new["median_s"]:.1f} s at ~{usd(new["usd_per_pass"])}. ⚡ cuts that to {fast["median_s"]:.1f} s, at ~{usd(fast["usd_per_pass"])}.',
        'So the newer model is cheaper but slower. ⚡ does not close the gap.'])
    # Terra (2026-10-28, operator question). Fast mode is tried only if the pre-registered trigger fires (PLAN.md, deviation 23).
    tl, th, s56 = (get(ds, c, ml) for c in ("terra61-low", "terra61-high", "sol56-high"))
    gap = 100 * (tl["pass_rate"] - th["pass_rate"]); ratio = th["median_s"] / s56["median_s"]
    fired = abs(gap) >= TERRA_TRIGGER["gap_points"] or not TERRA_TRIGGER["ratio"][0] <= ratio <= TERRA_TRIGGER["ratio"][1]
    need(not fired and th["median_s"] < s56["median_s"] and th["pass_rate"] < s56["pass_rate"] == 1 and tl["pass_rate"] == 1 and tl["median_s"] < s56["median_s"],
         "terra61-high is faster than sol56-high but misses; terra61-low matches its pass rate and is faster; the fast-mode trigger did not fire")
    misses = sorted((r["problem"], r["repeat"]) for r in summarize.function_rows() if r["config"] == "terra61-high" and not r["passed"])
    miss_problems = sorted({p for p, _ in misses}); mplabel = ", ".join(pshort(p) for p in miss_problems)
    t56 = {c: get(ds, c, "partial ladder") for c in configs.ONE_REPEAT}
    F["int_terra"] = (f'terra61-high is faster than sol56-high, {th["median_s"]:.1f} s to {s56["median_s"]:.1f} s, but passes {th["passes"]}/{th["n"]} to {s56["passes"]}/{s56["n"]}. '
                      f'terra61-low matches sol56-high at {tl["passes"]}/{tl["n"]} and is faster, {tl["median_s"]:.1f} s '
                      '(<a href="#terra61-at-priority-tier-exploratory">Terra61 at priority tier</a>).')
    # The question, the misses, the costs and the pre-set trigger: shown once, collapsed, in the Terra61 block.
    F["terra_question"] = " ".join([
        "Why Terra was run: sol61-high ⚡ was slower than sol56-high, so we asked whether terra61-high matches or beats sol56-high on speed and pass rate. It is faster but misses.",
        f'The {th["n"] - th["passes"]} misses are on {mplabel} (repeats {", ".join(str(r) for _, r in misses)}); {F["terra_noise_caveat"]}.',
        f'Cost per pass, list-price estimates: terra61-low ~{usd(tl["usd_per_pass"])}, terra61-high ~{usd(th["usd_per_pass"])}, '
        f'sol56-high ~{usd(s56["usd_per_pass"])}.'])
    F["terra_trigger"] = (
        f'Fast mode was not tried in that first run. The trigger pre-set for it was a low/high gap of {TERRA_TRIGGER["gap_points"]} points or more, '
        f'or terra61-high outside {TERRA_TRIGGER["ratio"][0]:g}–{TERRA_TRIGGER["ratio"][1]:g}× of sol56-high\'s median. '
        f'The gap is {gap:.1f} points and the ratio is {ratio:.2f}×, so it did not fire. '
        f'Extra data, one repeat each: gpt-5.6-terra passed {t56["terra56-high"]["passes"]}/{t56["terra56-high"]["n"]} at high '
        f'and {t56["terra56-low"]["passes"]}/{t56["terra56-low"]["n"]} at low.')
    lo, hl = get(ds, "luna-low", ml), get(ds, "haiku-low", ml)
    need(lo["usd_per_pass"] < hl["usd_per_pass"] and lo["pass_rate"] < hl["pass_rate"], "luna-low is cheaper per pass than haiku-low but passes less")
    F["int_luna"] = (f'luna-low is cheaper per pass than haiku-low: ~{usd(lo["usd_per_pass"])} to {usd(hl["usd_per_pass"])}. '
                     f'But it passes {lo["pass_rate"]:.0%} to {hl["pass_rate"]:.0%}.')
    hh, sh = (get(ds, c, ml) for c in ("haiku-high", "sol61-high"))
    need(hh["pass_rate"] == sh["pass_rate"] == 1, "haiku-high and sol61-high pass every main-ladder try")
    need(0 < hh["usd_per_pass"] < sh["usd_per_pass"], "haiku-high costs less per pass than sol61-high on the main ladder")
    semi_repo = {c: get(ds, c, "repo tasks", "agentic") for c in
                 ("luna-low", "haiku-low", "haiku-high", "sonnet-medium", "sol61-medium", "sol61-high", "astra-medium")}
    need(all(semi_repo[c]["passes"] == semi_repo[c]["n"] for c in semi_repo if c != "luna-low") and semi_repo["luna-low"]["passes"] < semi_repo["luna-low"]["n"],
         "every repo-task config but luna-low is task complete on every run")
    rh, rs, rl = (semi_repo[c] for c in ("haiku-high", "sol61-high", "luna-low"))
    need(0 < rh["usd_per_pass"] < rs["usd_per_pass"], "haiku-high costs less per pass than sol61-high on repo tasks")
    cheapest = min(semi_repo, key=lambda c: semi_repo[c]["usd_per_pass"])
    need(cheapest == "haiku-low" and rl["usd_per_call"] < semi_repo["haiku-low"]["usd_per_call"] and rl["usd_per_pass"] > semi_repo["haiku-low"]["usd_per_pass"],
         "luna-low is cheapest per run but not per complete task; haiku-low is cheapest per complete task")
    main_gap, repo_gap = round(sh["usd_per_pass"] / hh["usd_per_pass"]), round(rs["usd_per_pass"] / rh["usd_per_pass"])
    F["ag_luna_low_upp"] = usd(rl["usd_per_pass"]); F["ag_haiku_low_upp"] = usd(semi_repo["haiku-low"]["usd_per_pass"])
    F["int_semi"] = (f'<a href="{SEMI_URL}">SemiAnalysis</a>: Anthropic plans give ~5× OpenAI\'s API-priced value at the Opus/Sol tier. '
                     'We price list-rate calls, not plan quotas, so we can’t test that. '
                     f'At list price, haiku-high beats sol61-high ~{main_gap}× per pass; tiers differ. '
                     f'On repo tasks the gap is ~{repo_gap}×. '
                     f'luna-low costs least per run, but it completes {rl["passes"]}/{rl["n"]} ({F["ag_hidden_luna_iso_k"]} hidden), '
                     f'so per complete task haiku-low is cheapest: {F["ag_haiku_low_upp"]} against luna-low\'s {F["ag_luna_low_upp"]}.')
    rp = {c: get(ds, c, "repo tasks", "agentic") for c in ("sol61-high", "astra-medium", "sonnet-medium", "haiku-low")}
    need(all(v["passes"] == v["n"] for v in rp.values()), "all four pass every repo task")
    need(min(rp["sol61-high"]["median_s"], rp["astra-medium"]["median_s"]) > 2 * max(rp["sonnet-medium"]["median_s"], rp["haiku-low"]["median_s"]),
         "both Codex configs take over twice the fast Claude medians on repo tasks")
    F["int_repo"] = (f'On repo edits, sol61-high took {rp["sol61-high"]["median_s"]:.0f} s; astra-medium took {rp["astra-medium"]["median_s"]:.0f} s. '
                     f'sonnet-medium and haiku-low took about {rp["sonnet-medium"]["median_s"]:.0f} s. '
                     'Both Codex configs took over twice as long. All four completed every run.')
    harness_rows = _harness_rows()
    comparisons = {}
    for c in harness_bias.CFGS:
        cells = []
        for h in ('claude-one-shot', 'codex-tool-loop'):
            rr = [r for r in harness_rows if (r['config'], r['harness']) == (c, h)]
            passed = sum(r['passed'] for r in rr)
            need(passed > 0, f"{c} has passes in {h}")
            cells.append(dict(passes=passed, n=len(rr), upp=sum(r['cost_usd'] for r in rr) / passed,
                              median=statistics.median(r['wall_s'] for r in rr)))
        one, loop = cells
        need(one['n'] == loop['n'] and loop['passes'] > one['passes'], f"Codex's bench improved {c}")
        comparisons[c] = one, loop, loop['upp'] / one['upp'], loop['median'] / one['median']
    lo, la, lc, lt = comparisons['luna-low']
    ho, ha, hc, ht = comparisons['haiku-low']
    need(2.5 <= lc < 3.5 and 2.5 <= lt < 3.5, "luna-low costs about three times per pass and takes about three times the median time")
    need(1 < hc < 1.2 and 0.95 < ht < 1.05, "haiku-low costs slightly more per pass with the same median time")
    # Shown once, under Whose bench?; the pass counts and cost multiples are already there.
    F["int_harness"] = f"Median call time on Codex's bench: ~{lt:.0f}× as long for luna-low, the same for haiku-low."
    # Recorded history from 71884b6:docs/page.tmpl.md#fair, not graded rows.
    # Keep the Interesting fact independent of the now-cut build-history prose.
    F["int_build"] = (f'Codex\'s bench dry runs missed {BENCH_BUILD_HISTORY["sandbox_bugs"]} sandbox bugs; a live call found them. '
                      'Its "plan and reorient" nudge changed no code.')
    cheap, dear = (get(ds, c, "L7 set") for c in ("luna-high", "sol56-high"))
    need(cheap["passes"] == cheap["n"] == dear["n"] > dear["passes"]
         and 0 < cheap["usd_per_pass"] < dear["usd_per_pass"],
         "luna-high beats sol56-high on L7 passes and estimated cost")
    F["int_l7"] = (f'On L7, luna-high passed {cheap["passes"]}/{cheap["n"]}; sol56-high missed. '
                   f'luna-high cost ~{usd(cheap["usd_per_pass"])} per pass versus sol56-high\'s ~{usd(dear["usd_per_pass"])}.')
    stock, trim = (get(ds, c, "trim probe", "trim") for c in ("luna/base", "luna/nofeat"))
    need(stock["passes"] == stock["n"] == trim["n"] == trim["passes"]
         and trim["tokens_in_mean"] < stock["tokens_in_mean"] and trim["usd_per_call"] > 2 * stock["usd_per_call"],
         "tool-feature trimming reduces mean input but more than doubles estimated call cost at equal passes")
    F["int_trim"] = (f'Disabling luna-low\'s tool features cut input {1 - trim["tokens_in_mean"] / stock["tokens_in_mean"]:.0%}, '
                     f'yet raised estimated cost {x(trim["usd_per_call"], stock["usd_per_call"])}.')


def repository_comparison():
    """The Grok repo-task block: the 16 preregistered Grok runs against the existing lanes on the same tasks. Historical report totals stay fixed."""
    source = "2026-10-27-grok-agentic.jsonl"
    grok_rows = summarize.load(os.path.join(summarize.RES, source))
    if not grok_rows:
        return {}
    tasks = sorted({r["task"] for r in grok_rows})
    expected = {(c, task, rep) for c in ("grok47-low", "grok47-high") for task in tasks for rep in (1, 2)}
    assert len(tasks) == 4 and len(grok_rows) == 16 and {
        (r["config"], r["task"], r["repeat"]) for r in grok_rows
    } == expected, "Grok repo experiment must contain all 16 preregistered runs"
    grouped = defaultdict(list)
    # agentic_rows selects complete isolated Codex replacements, retaining Claude.
    for r in grok_rows + [r for r in summarize.agentic_rows() if r["task"] in tasks]:
        grouped[r["config"]].append(r)
    metrics = {}
    for c, rr in grouped.items():
        passed = sum(bool(r.get("task_complete", r["hidden_pass"] and r["visible_pass"])) for r in rr)
        turns = [r["turns"] for r in rr if r.get("turns") is not None]
        red = sorted(f"{r.get('_file') or 'results/' + source}#{(r.get('key') or r['config'] + '/' + str(r['task']) + '/' + str(r['repeat']))[:12]}" for r in rr
                     if not bool(r.get("task_complete", r["hidden_pass"] and r["visible_pass"])))
        metrics[c] = dict(rule=RULE_COMPLETE, hidden_rule=RULE_HIDDEN, red_runs=red, passes=passed, hidden=sum(bool(r["hidden_pass"]) for r in rr), n=len(rr), median_s=statistics.median(r["wall_s"] for r in rr),
                          usd_per_pass=summarize.usd(map(summarize.cost, rr), passed, digits=None),
                          median_turns=statistics.median(turns) if len(turns) == len(rr) else None)
    return dict(source=source, tasks=tasks, metrics=metrics,
                grok=sorted({r["config"] for r in grok_rows}),
                sources=sorted({r.get("_file", "results/" + source) for rr in grouped.values() for r in rr}),
                total_usd=summarize.usd(map(summarize.cost, grok_rows), digits=None))


ESC_MAX = 2  # pre-registered escalation rule and the bold threshold of the failure table: passes <= ESC_MAX of REPEATS


def design_constants():
    """The method constants the prose states, each from the code constant where one exists. Where the constant is a literal
    inside bench code (pinned by grade_all's GRADER_SHA or a runner), `pin` names the file and a regex that must still match
    it: tests/test_single_source.py fails when the code and this table drift apart."""
    from bench import grade, run, selftest
    from bench.problems.p15_paint_erase import STATEMENT as p15
    from bench.problems.p13_xor_ring import STATEMENT as p13
    ci = 95
    c = lambda value, display, source, pin=None: {"value": value, "display": display, "source": source, **({"pin": pin} if pin else {})}
    return {
        "brute_inputs": c(selftest.N_AGREE, f"{selftest.N_AGREE:,}", "bench/selftest.py N_AGREE"),
        "ci_level": c(ci, str(ci), "analysis/stats.py hier_boot percentiles 2.5 and 97.5", ["analysis/stats.py", r"out\[int\(0\.025 \* n_boot\)\].*out\[int\(0\.975 \* n_boot\) - 1\]"]),
        "n_boot": c(stats.N_BOOT, n(stats.N_BOOT), "analysis/stats.py N_BOOT"),
        "mem_gb": c(grade.MEM_BYTES // 1024 ** 3, str(grade.MEM_BYTES // 1024 ** 3), "bench/grade.py MEM_BYTES"),
        "large_floor_s": c(2, "2", "bench/grade.py large-case limit max(2.0, 10 * rs)", ["bench/grade.py", r"max\(2\.0, 10 \* rs\)"]),
        "large_mult": c(10, "10", "bench/grade.py large-case limit max(2.0, 10 * rs)", ["bench/grade.py", r"max\(2\.0, 10 \* rs\)"]),
        "budget_usd": c(run.CLAUDE_BUDGET_USD, f"${run.CLAUDE_BUDGET_USD:g}", "bench/run.py CLAUDE_BUDGET_USD"),
        "lanes": c(4, "4", "bench/run.py: assert a.lanes <= 4", ["bench/run.py", r"assert a\.lanes <= 4"]),
        "esc_max": c(ESC_MAX, str(ESC_MAX), "bench/escalate.py: passes <= 2"),
        "selftest_min": c(12, "12", "measured by hand: make selftest on this host (about 12 minutes)"),
        "p15_comb": c(50_000, "50,000", "bench/problems/p15_paint_erase.py big(): m // 2 with m = 10**5", ["bench/problems/p15_paint_erase.py", r"m = 10\*\*5[\s\S]*range\(m // 2\)"]),
        "p15_n": c(10 ** 9, "10^9" if re.search(r"1 <= n <= 10\*\*9", p15) else need(False, "p15 statement bounds n by 10**9"), "bench/problems/p15_paint_erase.py STATEMENT"),
        "xor_bound": c(10, re.search(r"0 <= t <= ([^`]+)", p13).group(1).replace("**", "^"), "bench/problems/p13_xor_ring.py STATEMENT"),
        "ktok": c(1000, "1,000", "unit of the cost-per-token chart"),
        "ci_collapsed": c(100, "100–100%", "bootstrap interval when every attempt passes"),
        "bound_formula": c(1 - ci / 100, f"{1 - ci / 100:.2f}^(1/m)", "one-sided lower bound at the CI level"),
    }


PASS_HEAD = re.compile(r"\bpass(ed|es| rate)\b")


def name_rules(tables):
    """Every function-track pass-rate column says which rule decided it; repo-track columns already carry theirs per cell."""
    for spec in tables.values():
        if not isinstance(spec, dict): continue
        spec["head"] = [h if not PASS_HEAD.search(h) or any(r in h for r in ("hidden", "task complete")) else f"{h} (function tests)" for h in spec["head"]]



# The earlier charts retain their published, explicitly stated speed tolerance.
# The explorer uses strict_dominates only (no tolerance on any objective).
WINNER_PICKS = {"sol61-high-fast": "default", "haiku-high": "budget", "sonnet-medium": "speed"}


def front(pts, better):
    return [p for p in pts if not any(q is not p and better(q, p) and (q["x"], q["y"]) != (p["x"], p["y"]) for q in pts)]


def speed_dominates(a, b):
    """Earlier-chart compatibility: cost cannot rise; speed tolerance is data."""
    tolerance = min(configs.TIE_ABS_S, b["x"] * configs.TIE_REL)
    return (a["y"] < b["y"] and a["x"] <= b["x"] + tolerance or
            a["y"] == b["y"] and a["x"] <= b["x"] - tolerance)


EXPLORER_VIEWS = {
    "front": {"label": "Cost × Pass", "objectives": [["cost", -1], ["pass_rate", 1]]},
    "top": {"label": "Cost × Speed", "objectives": [["cost", -1], ["median_s", -1]], "min_pass": MIN_PASS},
    "side": {"label": "Speed × Pass", "objectives": [["median_s", -1], ["pass_rate", 1]]},
    "3d": {"label": "3D", "objectives": [["cost", -1], ["pass_rate", 1], ["median_s", -1]]},
    "par": {"label": "Parallel coordinates", "objectives": [["cost", -1], ["pass_rate", 1], ["median_s", -1]]},
}


def strict_dominates(a, b, objectives):
    """At least as good everywhere, strictly better somewhere; identical points tie."""
    return (all(a[k] * d >= b[k] * d for k, d in objectives)
            and any(a[k] * d > b[k] * d for k, d in objectives))


def explorer_provenance(r):
    """Describe declared provenance, without inferring chronology from a name."""
    if r["source"] in ("pilot", "pilot-agentic"):
        return "pilot (preceded the main run)"
    if r["source"] == "main" and r["category"] == "main ladder":
        return "pre-registered"
    # The registry notation defines exploratory entries as added after the main run.
    if r["category"] == "exploratory":
        return "later exploration"
    return "unknown"


def explorer_facets(r):
    c = r["config"]; base = c.split(" / ")[0]
    if "-plan+" in base: base = base.split("+", 1)[1]
    else: base = base.split("+", 1)[0]
    pipeline = "+" in c or c.startswith("pipeline ")
    mode = ("pipeline" if pipeline else "bare" if any(t in c for t in ("bare", "noshell", "nofeat", "mininst", "noctx", "nodoc", "lean"))
            else "fast" if "-fast" in c or "47fast" in c or c.endswith("-prio") or str(r.get("service_tier") or "").startswith("priority") else "normal")
    model_id = r.get("model") or ""
    model = next((m for m in ("haiku", "sonnet", "luna", "sol", "astra", "terra", "grok", "devin", "hetzner", "ergo") if m in (model_id + " " + base)), "other")
    if base.startswith("codex"): model = "sol"
    generation = ("5.6" if "56" in base or "5.6" in model_id else "6.1" if "61" in base or "6.1" in model_id
                  else "6.2" if "62" in base or "6.2" in model_id
                  else "6.3" if "6.3" in model_id
                  else "6.x" if model in ("luna", "sol", "astra", "terra") else model_id or model)
    effort = r.get("effort") or next((e for e in ("xhigh", "high", "medium", "low", "default") if re.search(r"(?:^|[-/])" + e + r"(?:$|[- /+])", base)), "low" if r["source"] == "trim" or base == "codex-bare" else "default")
    twin = c.removesuffix("-fast") if c.endswith("-fast") else c.replace("-prio", "-defa") if c.endswith("-prio") else "grok47-low" if c == "grok47fast-low" else None
    if twin is None and mode == "fast" and (r["source"], c + "-defa") in configs.REGISTRY:
        twin = c + "-defa"
    if "-fast+" in c: twin = c.replace("-fast+", "+")
    bare_of = (c.removesuffix("-bare") if c.endswith("-bare") else
               c.split("/")[0] + "/base" if "/" in c else
               c.split("-noshell")[0] if "-noshell" in c else
               c.removesuffix("-lean") if c.endswith("-lean") else None) if mode == "bare" else None
    if c == "codex-bare": bare_of = "codex-low"
    quota = None if r["cost_kind"] == "unmetered" or r["usd_per_pass"] is None else r["usd_per_pass"] if r["cost_kind"] in configs.ESTIMATED_COST_KINDS else round(r["usd_per_pass"] - r["codex_usd_per_pass"], 6)
    gate = ("plan" if "-plan+" in c else "retry" if "retry" in c else "review all" if "review-all" in c or "repair" in c
            else "on fail" if "on-fail" in c else "pilot") if pipeline else None
    return {"mode": mode, "generation": generation, "model_short": model, "effort": effort,
            "fast_twin": twin, "bare_of": bare_of,
            "prereg": explorer_provenance(r) == "pre-registered", "provenance": explorer_provenance(r),
            "quota_usd_per_pass": quota, "winner_pick": WINNER_PICKS.get(c), "winner_pricing": "list price" if c in WINNER_PICKS else None,
            "panel": "pipeline: " + gate if pipeline else model + (" · " + generation if r["family"] == "Codex" else ""),
            "cut_note": (f"cut on {summarize.span(r['not_measured_problems'])}" + ("; $ per pass covers finished calls only, a lower bound" if r["usd_per_pass"] is not None else "")) if r.get("not_measured") else None,
            "gate": gate, "coverage_note": (configs.HETZNER_NOTE if r["config"] in configs.HETZNER_CONFIGS else configs.BOX_NOTE if r["cost_kind"] == "box-hours" else configs.COLAB_NOTE if r["cost_kind"] == configs.COLAB_COST_KIND else (configs.GEMINI_NOTE if r["config"] in configs.AGY_CONFIGS else "Devin probe: " + (configs.DEVIN_FLASH_NOTE if r["config"] in configs.DEVIN_FLASH else configs.DEVIN_NOTE)) if r["cost_kind"] == "unmetered" else
                f"{r['groups']} problem/task groups; {r['n']} attempts"),
            "complete_marker": f"{r['task_complete']}/{r['n']} complete ({r['hidden_pass']}/{r['n']} hidden)" if "task_complete" in r else None}


def explorer_coverage(r):
    """(problems or tasks covered, fewest finished tries on any of them)."""
    groups = r["by_group"]
    return len(groups), min((g["n"] for g in groups.values()), default=0)


def explorer_unranked(rows, pooled=False):
    """{row key: reason} for rows that get no frontier mark in a set. One rule for every lane: a set compares rows at its
    reference coverage, the most common (problems, tries each) among its rows (ties go to the larger); a row with fewer
    problems or fewer tries on any problem is drawn but not ranked. A set that pools unlike tasks ranks nothing."""
    if pooled: return {r["key"]: "Not ranked: this set pools unlike tasks and coverage." for r in rows}
    if not rows: return {}
    seen = defaultdict(int)
    for r in rows: seen[explorer_coverage(r)] += 1
    ref = max(seen, key=lambda c: (seen[c], c))
    out = {}
    for r in rows:
        got = explorer_coverage(r)
        if got[0] < ref[0] or got[1] < ref[1]:
            out[r["key"]] = (f"Not ranked: {got[0]} problems or tasks, at least {got[1]} finished {'try' if got[1] == 1 else 'tries'} on each; "
                             f"this set compares at {ref[0]}, with {ref[1]} on each.")
    return out


def explorer_frontier(rows, view, quota=False, floor=0, unranked=()):
    spec = EXPLORER_VIEWS[view]; objectives = spec["objectives"]
    eligible = [dict(r, cost=r["quota_usd_per_pass"] if quota else r["usd_per_pass"]) for r in rows
                if r["pass_rate"] >= max(floor, spec.get("min_pass", 0)) and not r.get("not_measured") and r["key"] not in unranked
                and r["config"] not in configs.HETZNER_CONFIGS + configs.RAW_API_CONFIGS + configs.CODEX62_CONFIGS  # free lanes, raw API and GPT-6.2: off the frontier; Inkling joins it on its estimated box-hour cost
                and (not any(k == "cost" for k, _ in objectives) or r["cost_kind"] != "unmetered" and r["usd_per_pass"] is not None)]
    beaten = {r["key"]: [a["key"] for a in eligible if strict_dominates(a, r, objectives)] for r in eligible}
    return {r["key"]: {"eligible": r["key"] in beaten, "on_frontier": r["key"] in beaten and not beaten[r["key"]],
                        "beaten_by": beaten.get(r["key"], [])} for r in rows}


def explorer_extents(rows, quota=False):
    costs = [(r["quota_usd_per_pass"] if quota else r["usd_per_pass"]) for r in rows if r["cost_kind"] != "unmetered"]
    paid = [v for v in costs if v is not None and v > 0]
    rates = [v for r in rows for v in (*r["ci95_plot"], r["pass_rate"])]
    times = [r["median_s"] for r in rows if r["family"] != "Hetzner"]
    return {"cost": [min(paid) / 1.5, max(paid) * 1.5] if paid else None,
            "zero_lane": 0 in costs, "pass_rate": [max(0, min(rates) - .03), 1.03] if rates else None,
            "median_s": [min(times) / 1.5, max(times) * 1.12] if times and min(times) > 0 else None}


def explorer_data(ds):
    """All explorer measurements, facets and default frontiers. New rows need no page edit.

    Pooled values are rebuilt from original attempts (never averaged from per-set
    rates, and never count rescue slices or all-runs aggregates a second time).
    """
    for r in ds["rows"]: r.update(explorer_facets(r))
    rows = [dict(r, key=r["id"] + "@" + r["set"]) for r in ds["rows"] if r["config"] not in configs.INKLING_STAGES]  # Inkling: the primary and the ladder lanes plot like the Hetzner lanes; raw retry stages only inside the ladder
    for c, arm in ds["rescue"].items():
        if not arm.get("derived_from"): continue
        ref = arm["derived_from"]
        base = get(ds, ref["config"], ref["set"], ref["source"])
        r = dict(base, config=c, id="derived/" + c, display=configs.display(c), derived=True,
                 derived_note=arm["derived_note"], derived_from=ref)
        r.update(explorer_facets(r)); r["key"] = r["id"] + "@" + r["set"]; rows.append(r)
    pooled = defaultdict(list)
    for src, name, st, r in _rows():
        if name in configs.INKLING_CONFIGS + (configs.INKLING_LADDER, configs.COLAB_CONFIG): continue  # 15 tasks, one repeat: not pooled with the other sets
        if st not in DERIVED: pooled[(src, name)].append(r)
    for (src, name), rr in pooled.items():
        r = _row(src, name, "everything pooled", rr); r.update(explorer_facets(r))
        r.update(derived=True, key=r["id"] + "@everything pooled"); rows.append(r)
    full = REPORT_PROBLEMS * REPEATS
    sets = [{"id": "main", "label": "Main ladder + partial runs", "rows": [r["key"] for r in rows if r["set"] in ("main ladder", "partial ladder")],
             "note": f"This set adds complete {full}-try ladders from the Grok and Gemini lanes, and partial runs. Only full-coverage rows get a frontier mark."},
            {"id": "retest", "label": "Retest set + pipelines", "rows": [r["key"] for r in rows if r["set"] in ("rescue set", "rescue arms")],
             "note": "Chosen from luna's misses. Rates do not compare with the main ladder. Derived pipelines are flagged."}]
    labels = {"repo tasks": "Repo tasks (with tools)", "pilot": "Pilot (well-known problems)", "everything pooled": "Everything pooled (not ranked)",
              "all runs": "All runs (pooled)", configs.SIDE_SET: "Side comparisons (Astra low/high ⚡, Opus)"}
    nl7 = len({g for r in rows if r["set"] == "L7 set" for g in r["by_group"]})
    notes = {"everything pooled": "Pooled across unlike sets, rules and tasks: a rough map with no frontier marks. Sources remain separate.",
             "all runs": f"Pooled per config: main ladder, L7, extra repeats and calibration. Some rows include the {nl7} L7 problems, others do not. "
                         "Only rows that cover all of them get a frontier mark.",
             "partial ladder": f"Complete {full}-try ladders from the Grok and Gemini lanes, kept off the main frontier, plus partial runs.",
             "repo tasks": "The original run, plus later Terra, ⚡ and Grok runs under their own sources. Tries per task differ; see each config.",
             configs.SIDE_SET: "Run for the Astra vs Neon and price and speed questions. Kept off the Winner and the main frontier."}
    for st in sorted({r["set"] for r in rows} | {"repo tasks", "pilot", "trim probe", "everything pooled"}):
        sets.append({"id": st, "label": labels.get(st, configs.set_label(st, capital=True)), "rows": [r["key"] for r in rows if r["set"] == st],
                     "note": notes.get(st, "")})
    by_key = {r["key"]: r for r in rows}
    for st in sets:
        rr = [by_key[k] for k in st["rows"]]
        st["empty_reason"] = None if rr else "No recorded attempts for this problem set."
        st["unranked"] = explorer_unranked(rr, pooled=st["id"] == "everything pooled")
        st["views"] = {}
        for pricing in ("list", "quota"):
            quota = pricing == "quota"; views = {}
            for v in EXPLORER_VIEWS:
                membership = explorer_frontier(rr, v, quota, unranked=st["unranked"])
                panels = {}
                for panel in sorted({r["panel"] for r in rr}):
                    group = [r for r in rr if r["panel"] == panel]
                    frontier = [r for r in rr if membership[r["key"]]["on_frontier"]]
                    first = EXPLORER_VIEWS[v]["objectives"][0][0]
                    frontier.sort(key=lambda r: (r["quota_usd_per_pass"] if quota else r["usd_per_pass"]) if first == "cost" else r[first])
                    panels[panel] = {"on_frontier": sum(membership[r["key"]]["on_frontier"] for r in group), "total": len(group),
                                     "beaten": sum(bool(membership[r["key"]]["beaten_by"]) for r in group),
                                     "staircase": [[r["quota_usd_per_pass"] if quota else r["usd_per_pass"], r["pass_rate"], r["median_s"]] for r in frontier],
                                     "extents": explorer_extents(group, quota)}
                views[v] = {"membership": membership, "panels": panels}
            st["views"][pricing] = {"extents": explorer_extents(rr, quota), **views}
    return {"rows": rows, "sets": sets, "views": EXPLORER_VIEWS, "default_set": "main", "default_view": "front", "default_floor": 0,
            "floors": [0, MIN_PASS, 1], "tie": {"abs_s": configs.TIE_ABS_S, "rel": configs.TIE_REL},
            "rule": "Strict dominance: at least as good on every objective, strictly better on one; no tolerance.",
            "legacy_rule": f"Earlier charts only: speed gaps below both {configs.TIE_ABS_S:g} s and {configs.TIE_REL:.0%} count as ties.",
            "quota_tie": "Tied at $0 quota cost",
            "winner_picks": WINNER_PICKS, "winner_pricing": "Winner picks assume list price. On quota, Claude picks apply when Codex is out."}


def explorer_finding(exp):
    """Default chart takeaway, derived from the same eligible points and costs."""
    st = next(s for s in exp["sets"] if s["id"] == exp["default_set"])
    membership = st["views"]["list"]["front"]["membership"]
    rows = [r for r in exp["rows"] if r["key"] in st["rows"] and membership[r["key"]]["eligible"]]
    frontier = sorted((r for r in rows if membership[r["key"]]["on_frontier"]),
                      key=lambda r: (r["usd_per_pass"], r["key"]))
    if not frontier:
        return "Default view: no eligible cost and pass-rate trade-offs."
    top = max(r["pass_rate"] for r in rows)
    cheapest = min(r["usd_per_pass"] for r in rows if r["pass_rate"] == top)
    picks = sorted(r["display"] for r in rows if r["pass_rate"] == top and r["usd_per_pass"] == cheapest)
    return (", ".join(picks) + f" is cheapest at {top:.0%}, at {usd(cheapest)} per pass. "
            + "On the " + st["label"][0].lower() + st["label"][1:].replace(" + ", " plus ")
            + ", at list price, that is the top observed pass rate; the frontier is "
            + ", ".join(r["display"] for r in frontier) + ". "
            + st["note"])


def build(summary=None):
    from bench.problems.p13_xor_ring import STATEMENT as xor_statement
    ds = _base()
    if summary is None: summary, _, _ = summarize.build()
    s = _project(ds, summary)
    arms = luna_rescue.arms(); checked = fast_gate.summary()
    ds["rescue"] = _rescue(ds, arms, checked)
    for v in ds["rescue"].values(): v["rule"] = RULE_FUNCTION
    ds["derived_pipelines"] = checked
    for cfg in checked.values():
        for group in cfg.values(): group["rule"] = RULE_FUNCTION
    ds["design"] = {"rescue_problems": PIDS, "per_rung": len(s["problems"]) // len(s["configs"]["haiku-low"]["by_rung"]),
                    "fast_mode_multiplier": json.load(open(os.path.join(RES, "prices.json")))["fast_mode_multiplier"],
                    "host_agents_md": HOST_AGENTS_MD, "min_pass": MIN_PASS,
                    "xor_time_bound": re.search(r"0 <= t <= ([^`]+)", xor_statement).group(1).replace("**", "^"),
                    "usd_ticks": _currency_ticks([v["usd_per_pass"] for v in {**s["configs"], **s["exploratory"]}.values() if v["usd_per_pass"] is not None])}
    s["design"] = ds["design"]
    ds["categories"] = {cat: {"n_configs": len(rr), "spend": sum(r["spend"] for r in rr if r["cost_kind"] not in configs.ESTIMATED_COST_KINDS)}
                        for cat in configs.CATEGORIES
                        if (rr := [r for r in catalog_rows(ds) if r["category"] == cat])}
    ds["report"] = s
    ds["grok_repository"] = repository_comparison()
    ds["facts"] = _facts(s, arms)
    ds["facts"].update(rule_function=RULE_FUNCTION, rule_hidden=RULE_HIDDEN, rule_complete=RULE_COMPLETE)
    # Per-config call counts: most configs ran the nominal grid; the exceptions are named from the data, never typed.
    fr = [r for r in ds["rows"] if r["source"] == "main" and r["set"] in ("main ladder", "partial ladder")]
    nominal = get(ds, "haiku-low", "main ladder")["n"]
    odd = [r for r in fr if calls_made(r) != nominal and r["config"] not in configs.INKLING_CONFIGS + (configs.INKLING_LADDER, configs.COLAB_CONFIG)]  # Inkling ran p01–p15: described in its own section
    ds["facts"]["calls_exceptions"] = "; ".join(f"{r['config']} {calls_made(r)} calls" for r in odd)
    ds["facts"]["calls_exceptions_why"] = "; ".join(f"{r['config']} {calls_made(r)} calls ({'p01–p06 only' if r['config'] == 'grok47-medium' else 'one repeat' if calls_made(r) == int(ds['facts']['n_problems']) else 'a partial ladder'})" for r in odd)
    # One config count for README and REPORT. Every config with function-track rows outside the pilot and appendix arms: the ladder sets plus the
    # side comparisons. "Priced" = a dollar figure per call exists (CLI-reported or tokens at list price). The rest are FREE_TIER_CONFIGS:
    # Devin's free tier, the Antigravity CLI's subscription quota, Hetzner's free experimental tier and the local or Colab Inkling runs.
    fn_rows = fr + [r for r in ds["rows"] if r["source"] in configs.SIDE_SOURCES and r["set"] == configs.SIDE_SET]
    fn = {r["config"] for r in fn_rows}; unpriced = fn & set(configs.FREE_TIER_CONFIGS); prereg = int(ds["facts"]["n_configs"])
    need(all(not r["unknown_usd"] for r in fn_rows if r["config"] not in unpriced) and prereg <= len(fn - unpriced), "every config counted as priced has a dollar figure on each of its rows")
    ds["facts"].update(n_configs_function=str(len(fn)), n_configs_priced=str(len(fn - unpriced)), n_configs_unpriced=str(len(unpriced)), n_configs_added=str(len(fn) - prereg))
    odd_page = [r for r in odd if r["config"] not in configs.GROK_CONFIGS]
    ds["facts"]["calls_exceptions_page"] = "; ".join(f"{r['config']} {calls_made(r)} calls" for r in odd_page) + ("; the Grok configs are counted in the Grok section" if len(odd_page) != len(odd) else "")
    hm = [get(ds, "haiku-medium", st) for st in ("main ladder", "L7 set")]
    ds["facts"]["hm_all_k"] = f"{sum(r['passes'] for r in hm)}/{sum(r['n'] for r in hm)}"
    ds["facts"]["hm_main_k"] = f"{hm[0]['passes']}/{hm[0]['n']}"
    ds["annotations"] = annotations()
    ds["facts"]["audit_footnote"] = audit_footnote([x for r in ds["rows"] for x in r.get("red_runs", [])] + [x for v in ds["grok_repository"].get("metrics", {}).values() for x in v["red_runs"]])
    assert configs.PASS_FLOORS[-1] == MIN_PASS
    ds["design"]["explorer"] = {"floors": list(configs.PASS_FLOORS), "default_floor": MIN_PASS, "tie": {"abs_s": configs.TIE_ABS_S, "rel": configs.TIE_REL}}
    ds["design"]["constants"] = design_constants()
    ds["facts"].update({"d_" + k: v["display"] for k, v in ds["design"]["constants"].items() if k != "n_boot"})
    ds["facts"]["n_problems_all"] = str(int(ds["facts"]["n_problems"]) + int(ds["facts"]["n_l7"]))
    ds["tables"] = _tables(s, arms)
    # The earlier 2-repeat run on p01-p06, kept whole under its own label (its tests pin the original sentences and rows).
    comparison = grok.build(ds, s, "grok_first", first=True)
    if comparison:
        ds["grok_first"] = comparison
        lane = s["grok_first"]
        paragraphs, verdict = grok.prose(comparison, lane)
        ds["facts"].update(grok_summary="\n\n".join(paragraphs), grok_verdict=verdict,
                           grok_reach_note=grok.reach_note(comparison, lane))
        ds["tables"].update(grok.tables(comparison, lane, usd))
        probs = comparison["problems"]
        last = max(int(g[1:]) for v in lane.values() for g in v["by_rung"])
        ds["facts"]["grok_scope"] = (
            f"Same-problem comparisons use {probs[0][:3]}–{probs[-1][:3]} ({len(probs)} of {len(s['problems'])} problems), "
            "main + exploratory phases only. Warmup, calibration, fastmode, escalation and hard phases are excluded. "
            "In this first run Grok was run only through " + f"L{last}, so cleared L{last} is a floor here; the full-ladder runs above go to L{max(v['rung'] for v in s['problems'].values())} (only grok47-medium stays on {probs[0][:3]}–{probs[-1][:3]}). "
            "CLI-reported cost; list price not used for Grok. Codex dollars use tokens × list price with the fast-mode multiplier.")
        ds["facts"]["grok_match_rule"] = (
            f"A lane is comparable when it clears the same rungs and first misses at the same rung on the {len(s['problems'])}-problem "
            f"main ladder. If a Grok config never missed through L{last}, every lane that clears through L{last} counts, with its later results shown.")
        counts = [n for c in lane for rung in comparison["repeat_counts"][c].values() for n in rung.values()]
        ds["facts"]["grok_first_title"] = f"First run ({min(counts)} repeats, {probs[0][:3]}–{probs[-1][:3]})"
        rungs = sorted({v["rung"] for v in s["problems"].values()})
        ds["facts"]["grok_key"] = (f"A lane is an existing config: one model at one effort. Rungs L{min(rungs)}–L{max(rungs)} get harder step by step. "
                                   "Cleared through L2 means every call passed on L1 and L2.")
    # The full spectrum (2026-10-28): every problem, 5 repeats, for low, fast-low and high; medium stays on p01-p06.
    full = grok.build(ds, s)
    if full:
        ds["grok_comparison"] = full
        ds["tables"].update(grok.full_tables(full, s["grok"], usd))
        ds["tables"]["grok_lead"], ds["tables"]["grok_better"] = grok.full_lead(full, s["grok"], usd)
        ds["facts"]["grok_full_note"] = grok.full_note(full, s["grok"], summarize.function_rows())
        short = [c for c in s["grok"] if c not in grok.full_run(full, s["grok"])]
        ds["facts"]["grok_not_run"] = (
            (f"{', '.join(short)} covers {sorted(s['grok'][short[0]]['by_problem'])[0][:3]}–{sorted(s['grok'][short[0]]['by_problem'])[-1][:3]} only, "
             "so its cells for the other problems are dashes. ") if short else "") + "A dash means no attempt, not a failure."
    ds["tables"]["grok_catalog"] = md_table(["name", "what it was"],
        [[r["display"], r["what"]] for r in sorted(catalog_rows(ds), key=lambda r: r["source"] != "main") if r["config"] in configs.GROK_CONFIGS])
    _devin(ds, s)
    _hetzner(ds, s)
    _ergo(ds, s)
    cut = [r for r in ds["rows"] if r.get("not_measured") and r["set"] in ("main ladder", "partial ladder", "L7 set")]
    ds["tables"]["calls_not_measured"] = md_table(
        ["config", "calls made", "not measured (why)", "finished and passed", "$ per pass, finished calls", "$ per pass, all calls (as first published)"],
        [[r["config"] + (" (L7)" if r["set"] == "L7 set" else ""), calls_made(r),
          ", ".join(f"{n} ({why}: {summarize.span(r['not_measured_problems'])})" for why, n in r["not_measured_reasons"].items()), f"{r['passes']} of {r['n']}",
          price_text(r, r["usd_per_pass"]), price_text(r, r["usd_per_pass_all_calls"])] for r in cut])
    need(all(len(r["not_measured_reasons"]) == 1 and r["not_measured_problems"] for r in cut), "every cut row has one reason and names its problems")
    F = ds["facts"]
    before, after = (F[f"hb_{h}_luna_low"] for h in ("claude", "codex"))
    F["cut_harness_note"] = (f"The same model (luna-low) gained a net {F['hb_luna_low_gain']} passes over {after.split('/')[1]} rows between harnesses "
                             f"({before} to {after}), so a small gap between two CLIs cannot be put down to the model alone.")
    _gpt62(ds, s)
    _agy(ds, s)
    _astra_neon(ds, s)
    _deadline(ds)
    _inkling(ds, s)
    _fairness(ds, s)
    _stale(ds, s)
    _equivalents(ds)
    _interesting(ds)
    method_appendix(ds)
    name_rules(ds["tables"])
    read = {os.path.relpath(p, ROOT) for p in summarize.LOADED} | {f for r in ds["rows"] for f in r["files"]}
    for g in ds["generated_from"]: g["used"] = g["path"] in read  # a jsonl no loader opened is listed but unused
    ds["explorer"] = explorer_data(ds)
    ds["facts"]["explorer_finding"] = explorer_finding(ds["explorer"])
    return ds


def _devin(ds, s):
    """The Devin free-tier lane (PLAN.md deviation 24): facts and one table. It has no token or cost data, so it never gets a $ per pass."""
    F, lane = ds["facts"], {c: v for c, v in s["exploratory"].items() if c in configs.DEVIN_CONFIGS}
    F["devin_group"] = configs.DEVIN_GROUP
    if not lane: return
    c = next(iter(lane)); v = lane[c]
    rows = [r for r in summarize.function_rows() if r["config"] == c]
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    need(configs.DEVIN_UPGRADE_ERROR in plan and f"{configs.DEVIN_STAGE2_MIN}/12" in plan and v["model"] in plan, "PLAN.md deviation 24 holds the Devin error text, the stage-2 bar and the model")
    need(v["n"] == len(s["problems"]) == len(rows) and v["usd_per_pass"] is None and v["cost_kind"] == "unmetered", "Devin ran each problem once and has no $")
    by = {}
    for r in rows: by.setdefault(r["outcome"], []).append(r["problem"])
    names = lambda oc: ", ".join(pshort(p) for p in sorted(by.get(oc, []))) or "none"
    F["devin_k"], F["devin_n"] = str(v["passes"]), str(v["n"])
    F["devin_median_s"] = f'{median_seconds(v):.1f}'
    F["devin_model"] = v["model"]
    F["devin_error"] = configs.DEVIN_UPGRADE_ERROR
    F["devin_stage2_min"] = str(configs.DEVIN_STAGE2_MIN)
    F["devin_lead"] = (f"Devin ran each of the {v['n']} main-ladder problems once on {v['model']}. It passed {v['passes']}/{v['n']} (pass rate {pct(v['pass_at_1'])}), "
                       f"with a median {F['devin_median_s']} s per call. Timeouts: {names('timeout')}. Wrong answers: {names('wrong')}. Crashes: {names('crash')}. "
                       "It reports no tokens and no cost, so it has no $ per pass and appears on no $ chart, in no Winner pick and on no best-trade-offs line.")
    F["devin_why"] = (f"Only {v['model']} ran. The account is on the free tier, and every other Devin-native model (adaptive, swe-2-medium, swe-2-high, swe-2-max and the "
                      f"-lightning variants) returned exactly: {configs.DEVIN_UPGRADE_ERROR}")
    F["devin_bypass"] = ("The rows bypass devin-delegate, which has no model passthrough, wraps the prompt in an envelope, falls back to Codex on failure, "
                         "injects auto-context and caches results. The bench called the devin CLI directly in an empty directory, in auto permission mode, one repeat.")
    F["devin_stage2"] = (f"Stage 2 (repeats 2 to 5) needed at least {configs.DEVIN_STAGE2_MIN} of {v['n']} on stage 1. It got {v['passes']}, so it did not run.")
    outcome = {r["problem"]: r["outcome"] for r in rows}
    ds["tables"]["devin_reach"] = md_table(
        ["rung", "passed", "what happened"],
        [[g, f"{r['passed']}/{r['n']}", ", ".join(f"{pshort(p)} {outcome[p]}" for p in sorted(s["problems"]) if f"L{s['problems'][p]['rung']}" == g and outcome[p] != "pass") or "all passed"]
         for g, r in v["by_rung"].items()])


def _ergo_table(ds, F):
    """The Ergo page tables and chart points: the rows, bases and notes of docs/PRICE_SPEED.md (tools/price_speed.py)."""
    from tools import price_speed as ps
    data = ps.rows(); res = ps.tables(data)
    for _name, cfg, _fam, _short, kind in ps.MODELS:
        m, h = res[cfg]
        want = (12, 3) if kind in ("inkling", "bopen") else (36, None) if kind == "devin" else (36, 9)
        need(m and m["n"] == want[0] and (h["n"] if h else None) == want[1], f"{cfg}: n={want} on repeats 1-3 (or not run)")
    im, ih = res["inkling2mini-colab-l4-64k"]
    need((im["k"], im["cut"], ih["k"], ih["cut"], im["caps"], ih["caps"]) == (11, 0, 2, 1, [63488], [63488]),
         "Inkling Colab 64k rerun: one pass, with the L7 cap cut not measured")
    e, eh = res["ergo10-default"]
    need([(c, p) for c in sorted({m[1] for m in ps.MODELS}) for (p, _), r in data.get(c, {}).items() if "ModuleNotFoundError" in (r.get("grade_detail") or "")] == [("deepseek-v32-default", "p15_paint_erase")],
         "docs/PRICE_SPEED.md names the one answer in its set that failed on a third-party import")
    F["ergo_ps_task_usd"] = f"${e['usd']:.4f}"
    need((e["k"], e["cut"], eh["k"], eh["cut"], round(e["med"], 1), round(e["usd"], 4)) == (35, 1, 8, 0, 28.2, 0.0506), "Ergo repeats 1-3 row pinned after the cap rerun (PRICE_SPEED.md, US CRIS price)")
    need(sum(res[c][i]["cut"] for c in ("inkling2mini-default", "inkling2mini-colab-l4") for i in (0, 1)) == 14
         and all(not any(r.get("finish_reason") == "length" for r in data[c].values()) for _, c, _, _, k in ps.MODELS if k not in ("bedrock", "inkling")),
         "only Ergo and Inkling have length-stopped calls on this set")
    pts = []
    for name, cfg, _fam, short, kind in ps.MODELS:
        m, h = res[cfg]
        if m["usd"] is None: continue  # no list price: not plotted
        pts.append({"name": name, "short": short, "role": "ergo" if kind == "bedrock" else "", "family": cfg.split("-")[0].rstrip("0123456789"), "pass": round(m["rate"], 4),
                    "med": round(m["med"], 1), "usd": round(m["usd"], 4), "usd_label": f"${m['usd']:.4f} list-price equivalent", "p90": round(m["p90"], 1), "elig": m["cut"] == 0 and kind != "bopen"})
    eff = ps.pareto(pts)
    ep, sp = (next(q for q in pts if q["name"] == nm) for nm in ("Amazon Ergo-1.0", "Claude Sonnet 5.5 (medium)"))
    sm_, sh_ = res[next(cfg for name, cfg, *_ in ps.MODELS if name == sp["name"])]
    need(sm_["k"] == sm_["n"] and sh_["k"] == sh_["n"] and sm_["cut"] == sh_["cut"] == 0 and sp["usd"] < ep["usd"] and sp["med"] < ep["med"] and eh["k"] < eh["n"],
         "Sonnet medium passed every call on the Ergo page set, cheaper and quicker than Ergo, which missed on L7")
    F["ergo_route"] = (f"Choose {sp['name']} over Ergo for these tasks. Sonnet passed all {sm_['n'] + sh_['n']} calls. "
                       f"On the main ladder, Sonnet averaged ${sp['usd']:.4f} per task against Ergo’s ${ep['usd']:.4f}. "
                       f"Median times were {sp['med']:.1f} s for Sonnet and {ep['med']:.1f} s for Ergo.")
    for q in pts: q["eff"] = q["name"] in eff
    ds["tables"]["ergo_summary"] = md_table(
        ["model", "n main + L7", "main", "L7", "median s", "p90 s", "median tok/s", "median out tok (reas.)", "max output cap", "lanes in flight"],
        ps.result_rows(res))
    dollar_rows = ps.dollar_rows(res)
    ds["tables"]["ergo_dollars"] = md_table(["model", "API list-price equivalent per task, main ladder only", "basis", "subscription basis (assumed)"], dollar_rows)
    ds["tables"]["ergo_fit"] = md_table(["model", "misses", "cut at cap", "fit"], ps.fit_rows(data))
    ds["tables"]["price_speed"] = md_table(
        ["model / config", "n main + L7", "main pass rate", "L7 pass rate", "median s", "p90 s",
         "median tok/s", "median out tok (reas.)",
         "API list-price $ per task", "subscription basis", "max output cap", "lanes in flight"],
        [[*result[:8], f"{dollars[1]} · {dollars[2]}", dollars[3], *result[8:]]
         for result, dollars in zip(ps.result_rows(res, rates=True), dollar_rows, strict=True)])
    nm, om, s62 = res["neon-medium"][0], res["opus-medium"][0], res["sol62-high-fast"][0]
    need(nm["tps"] > om["tps"] > s62["tps"] and nm["med"] > s62["med"] > om["med"] and nm["med_out"] > om["med_out"] > s62["med_out"],
         "Neon streams faster per token than Opus 5.5 and Sol 6.2 Fast, yet finishes slower because it writes more output tokens")
    F["price_speed_toks_note"] = (
        f"Effective throughput (output tokens divided by total wall seconds) and wall seconds move separately: "
        f"Neon has higher effective throughput ({nm['tps']:.1f} tok/s) than Opus 5.5 ({om['tps']:.1f}) and Sol 6.2 Fast ({s62['tps']:.1f}), "
        f"while its median reply is longer at {nm['med']:.1f} s vs {om['med']:.1f} s and {s62['med']:.1f} s alongside "
        f"{nm['med_out'] / om['med_out']:.1f}×–{nm['med_out'] / s62['med_out']:.1f}× as many median output tokens "
        f"({nm['med_reas']:,.0f} median reasoning tokens vs {om['med_reas']:,.0f} and {s62['med_reas']:,.0f})."
    )
    for cfg in ("neon-medium", "opus-medium", "sonnet-medium", "sol62-high-fast", "astra62-high-fast"):
        cm, ch = res[cfg]
        need(cm["k"] == cm["n"] and ch["k"] == ch["n"] and cm["cut"] == ch["cut"] == 0, f"{cfg} hits 100% on main + L7")
    F["price_speed_ceiling_note"] = (
        "Main + L7 hits a 100% ceiling across Neon, Opus 5.5, Sonnet 5.5, Sol 6.2 Fast, and Astra 6.2 Fast, "
        "so this ladder separates them on speed and cost rather than pass rate."
    )
    F["ergo_chart_json"] = json.dumps(pts, separators=(",", ":"), ensure_ascii=False)
    elig = [q["short"] for q in pts if q["elig"]]
    F["ergo_chart_note"] = (f"Main ladder only, n=36 per row (n=12 for SubQ and the five open-weights models, one pass, plotted but outside the line); the pass rate counts finished calls only, so a cut call is not a miss. The dashed line joins the rows that no other row beats on both axes shown. It uses {len(elig)} rows that are measured, uncapped and have a list price. It is not a ranking. "
        f"Ergo (diamond) is cap-limited: plotted, outside the line. Devin and Inkling have no list price and are not plotted.")
    F["ergo_sources"] = "</li><li>".join(html.escape(x, quote=False) for x in ps.sources() + ps.gemini_note())
    F["ergo_basis"] = ("Same set for every row: main ladder p01–p12 and L7 p13–p15, repeats 1–3. n is uneven (Devin has no L7; Inkling, SubQ and the five open-weights models one try). "
        "Time depends on calls in flight, the number of calls running at once (last column). Ergo, SubQ and the five Bedrock open-weights rows are timed over the API, with no CLI start-up, so their seconds are not like-for-like with the CLI lanes. Ergo, Inkling and the five open-weights models set an output cap. "
        "The CLI lanes do not record finish_reason, so their \"no cap hit\" rests on the largest reply shown.")
    need((F["hb_claude_luna_low"], F["hb_codex_luna_low"], F["hb_claude_haiku_low"], F["hb_codex_haiku_low"]) == ("36/60", "47/60", "57/60", "60/60"), "harness comparison counts quoted on the Ergo page")
    F["ergo_harness"] = (f"A small gap between two CLIs is not a model gap: in another harness luna-low went {F['hb_claude_luna_low']} to {F['hb_codex_luna_low']} and haiku-low {F['hb_claude_haiku_low']} to {F['hb_codex_haiku_low']}, "
                         f"which moved the gap between them by {F['hb_diff_points']} percentage points ({F['ci_level']} range {F['hb_range_points']}). The point estimate is under the {F['hb_bar_points']}-point bias threshold, but the range crosses it "
                         '(<a href="./#fair">Whose bench?</a> on the main page; results/appendix/harness_bias.md).')
    F["ergo_wall"] = "Not measured (wall cap): Qwen3.8 (two rows killed at 1800 s) and Grok 4.7 high p12 r5 (killed at 1200 s). Neither is on this page."


def _ergo(ds, s):
    F = ds["facts"]
    raw = [r for r in summarize.function_rows() if r["config"] in configs.ERGO_CONFIGS]
    ladder = [r for r in raw if r["phase"] == "exploratory"]
    hard = [r for r in raw if r["phase"] == "hard"]
    warm = [r for r in raw if r["phase"] == "warmup"]
    for rows, problems, count in ((ladder, set(s["problems"]), 60), (hard, {r["problem"] for r in hard}, 15)):
        need(len(rows) == count and len(problems) * REPEATS == count and {(r["problem"], r["repeat"]) for r in rows} == {(p, i) for p in problems for i in range(1, REPEATS + 1)}, "Ergo complete problem and repeat coverage")
    need(len(warm) == 1 and len(raw) == 76 and all(r["cli"] == "bedrock" and math.isclose(r["cost_usd"], summarize.list_cost(r), abs_tol=1e-10) for r in raw), "Ergo proxy costs match every row including warmup")
    misses = [r for r in ladder + hard if not r["passed"]]
    need(sum(r["passed"] for r in ladder) == 51 and sum(r["passed"] for r in hard) == 12 and len(misses) == 12 and sum(r["finish_reason"] == "length" for r in misses) == 10, "Ergo passes and length stops pinned")
    need([sum(r["passed"] for r in ladder if r["rung"] == i) for i in range(1, 7)] == [9, 10, 8, 10, 10, 4], "Ergo rung results pinned")
    e = get(ds, "ergo10-default", "main ladder"); eh = get(ds, "ergo10-default", "L7 set")
    need(round(sum(r["cost_usd"] for r in raw), 2) == 2.64 and
         [(r["passes"], r["n"], r["graded_n"], r["usd_per_pass"], r["usd_per_pass_all_calls"], round(median_seconds(r), 1))
          for r in (e, eh)] == [(51, 52, 60, 0.023021, 0.038210, 27.0), (12, 13, 15, 0.041005, 0.057087, 45.2)],
         "Ergo finished and as-graded counts, costs and all-call medians pinned")
    cap = ladder[0]["max_tokens"]
    need(all(r["max_tokens"] == cap == 32000 for r in raw) and e["cost_kind"] == eh["cost_kind"] == "proxy", "Ergo cap and proxy pricing")
    from tools import price_speed as ps
    pi, po, _ = ps.PUBLIC[ladder[0]["model"]]
    price = summarize.PRICES[ladder[0]["model"]]
    F["cut_price_basis"] = (f"Ergo's stored rows use ${price['input']:g}/${price['output']:g} per 1M input/output tokens. "
                            f"AWS lists ${pi:.2f}/${po:.2f} for the US profile called.")
    reruns = json.load(open(os.path.join(ROOT, "reruns", "2026-12-03", "ergo-corrected.json")))
    fixed = {(r["problem"], r["repeat"]): r for r in reruns["cells_rerun"]}
    need(set(fixed) == {(r["problem"], r["repeat"]) for r in ladder + hard if summarize.not_measured(r)},
         "Ergo reruns match exactly the original cap stops")
    corrected = next(v for k, v in reruns["repeats 1-5 (all rows)"].items() if k.startswith("corrected"))
    cut_main, cut_l7 = (sum(r["new_finish"] == "length" and r["problem"] in {x["problem"] for x in group} for r in fixed.values())
                        for group in (ladder, hard))
    again = {(r["problem"], r["repeat"]): r for r in map(json.loads, open(os.path.join(ROOT, "reruns", "2026-12-03", "ergo-caprerun-function.jsonl")))}
    def rerun_price(group):  # list price per pass over finished calls, with the cut cells replaced by their reruns
        done = [r for r in (again.get((r["problem"], r["repeat"]), r) if summarize.not_measured(r) else r for r in group) if r["finish_reason"] != "length"]
        return usd(sum((r["in_tok"] * pi + r["out_tok"] * po) / 1e6 for r in done) / sum(r["passed"] for r in done))
    F["ergo_rerun_pp"] = rerun_price(ladder)
    lp = lambda r: (r["in_tok"] * pi + r["out_tok"] * po) / 1e6
    swapped = [again.get((r["problem"], r["repeat"]), r) if summarize.not_measured(r) else r for r in ladder]
    still = [r for r in swapped if r["finish_reason"] == "length"]
    need(len(still) == cut_main == 1, "one main-ladder rerun call is still cut")
    F["ergo_rerun_pp_all"] = usd(sum(map(lp, swapped)) / sum(r["passed"] for r in swapped))  # the same passes, with the still-cut call's dollars in
    F["ergo_still_cut"] = f"{still[0]['out_tok']:,} (${lp(still[0]):.2f})"
    F["cut_ergo_rerun"] = (f"Ergo's {len(fixed)} cut cells were rerun once at {max(r['new_out_tok'] for r in fixed.values()):,} "
                          f"(PLAN.md deviation 38): {corrected['pass_main']} of {corrected['n_main'] - cut_main} finished passed on p01–p12 "
                          f"({cut_main} still cut) and {corrected['pass_l7']} of {corrected['n_l7'] - cut_l7} on L7. "
                          f"With the reruns in, Ergo costs {rerun_price(ladder)} per pass on p01–p12 (finished calls only; {F['ergo_rerun_pp_all']} with the one call still cut) "
                          f"and {rerun_price(hard)} on L7 at US list price. "
                          f"The lower first-run figures cover only calls that fit in {cap:,} tokens, which left out the dearest tasks.")
    graded = ladder + hard; cut = sum(r["finish_reason"] == "length" for r in graded)
    F["ergo_lead"] = (f"Run through Bedrock's OpenAI-compatible API, model {ladder[0]['model']}. One user message, no tools, no effort setting. The first run used a {cap:,}-token output cap; "
        f"the AWS model card documents a maximum of 131,072 (read 2026-12-03), so the cut-off cells were rerun once at that maximum (PLAN.md deviation 38). Reasoning tokens bill as output.")
    dates = sorted({r["ts"][:10] for r in raw + list(again.values())})
    F["ergo_dates"] = " to ".join(dict.fromkeys((dates[0], dates[-1])))
    F["ergo_repeats"] = str(len(ps.REPS))
    first = [r for r in graded if r["repeat"] in ps.REPS]
    original_rows = [r for r in ladder if r["repeat"] in ps.REPS]
    original = ps.stats(original_rows)
    main = ps.stats([r for r in swapped if r["repeat"] in ps.REPS])
    l7 = ps.stats([again.get((r["problem"], r["repeat"]), r) for r in hard if r["repeat"] in ps.REPS])
    first_cut = sum(r["finish_reason"] == "length" for r in first)
    remaining = still[0]
    need(remaining["repeat"] in ps.REPS and main["cut"] + l7["cut"] == 1, "one unfinished Ergo comparison call")
    prior = next(r for r in original_rows if (r["problem"], r["repeat"]) == (remaining["problem"], remaining["repeat"]))
    need(remaining["outcome"] == "no_code" and lp(remaining) - lp(prior) > (main["usd"] - original["usd"]) * main["n"] / 2 > 0,
         "the remaining cut returned no code and explains most of the comparison cost increase")
    F["ergo_result"] = (f"Across all {REPEATS} tries per problem, the first run passed {sum(r['passed'] for r in graded)} of {len(graded) - cut} finished calls. "
        f"The cap stopped {cut} of {len(graded)} calls. After reruns, Ergo passed {corrected['pass_main']}/{len(ladder) - cut_main} finished main calls "
        f"and {corrected['pass_l7']}/{len(hard) - cut_l7} on L7. Mean main-ladder cost rose from ${ps.stats(ladder)['usd']:.4f} to ${ps.stats(swapped)['usd']:.4f} per task. "
        f"The tables use only the first {len(ps.REPS)} tries. See reruns/2026-12-03/ergo-corrected.json for both sets.")
    spend = sum((r["in_tok"] * pi + r["out_tok"] * po) / 1e6 for r in raw)
    rr = sum(json.loads(ln)["in_tok"] * pi / 1e6 + json.loads(ln)["out_tok"] * po / 1e6 for ln in open(os.path.join(ROOT, "reruns", "2026-12-03", "ergo-caprerun-function.jsonl")))
    F["ergo_cost"] = f"First-run calls, warm-up included: {usd(spend)} at US CRIS list price (${pi:g} in / ${po:g} out per 1M), 2026-12-03, from stored tokens. The {len(again)} reruns add {usd(rr)}. Not an invoice."
    F["ergo_verdict"] = (f"In the first {len(ps.REPS)} tries per problem, the original cap stopped {first_cut} of {len(first)} calls. "
                         f"After reruns, Ergo passed {main['k']}/{main['fin']} finished main calls and {l7['k']}/{l7['fin']} on L7.")
    F["ergo_verdict_why"] = (f"Mean main-ladder cost rose from ${original['usd']:.4f} to ${main['usd']:.4f} per task (USD). "
                             f"The one call still cut short ({remaining['problem'].split('_')[0]} repeat {remaining['repeat']}) accounted for most of the increase and returned no code.")
    _ergo_table(ds, F)


def _gpt62(ds, s):
    """GPT-6.2 Sol and Astra at high, xhigh and ultra on priority tier (PLAN.md deviation 35), pinned to codex62."""
    from analysis import codex62
    from bench import problems

    F = ds["facts"]
    all_func = summarize.function_rows()
    raw = [r for r in all_func if r["config"] in configs.CODEX62_CONFIGS]
    need(len(raw) == 388 and sum(bool(r["is_error"]) for r in raw) == 0 and round(sum(cost(r) for r in raw), 2) == 32.75,
         "GPT-6.2 has 388 graded rows, 0 error rows, and $32.75 list-price proxy spend at 2x fast")
    quota = codex62.quota_reads()
    need(quota and quota[-1]["primary"]["used_percent"] == 100 and quota[-1]["limit_reached"] == "rate_limit_reached",
         "Codex weekly quota window closed at 100%")
    close_utc = quota[-1]["read_at"][11:16] + "Z"
    need(close_utc == "03:58Z", "Codex weekly window closed at 03:58Z")

    ref_table = {c: (m, h) for c, m, h in codex62.table()}
    nprob = len(s["problems"])
    nhard = len({p for v in s["hard"].values() for p in v["by_problem"]})
    main_pids = set(problems.MAIN)
    hard_pids = set(problems.HARD)
    rows_by = {}
    table = []

    for c in (*configs.CODEX62_CONFIGS, "sol61-high-fast", "sol61-high"):
        src = raw if c in configs.CODEX62_CONFIGS else all_func
        m_raw = [r for r in src if r["config"] == c and r["problem"] in main_pids and r["repeat"] in range(1, REPEATS + 1)]
        h_raw = [r for r in src if r["config"] == c and r["problem"] in hard_pids and r["repeat"] in range(1, REPEATS + 1)]
        m_set = "partial ladder" if c in configs.CODEX62_PARTIAL else "main ladder"
        m_row = get(ds, c, m_set)
        h_row = get(ds, c, "L7 set")
        exp_m, exp_h = ref_table[c]
        for label, row, raw_list, exp in (("L1-L6", m_row, m_raw, exp_m), ("L7", h_row, h_raw, exp_h)):
            need(row["n"] == len(raw_list) == exp["n"] and row["passes"] == sum(r["passed"] for r in raw_list) == exp["k"],
                 f"{c} {label} passes and n match codex62")
            need(math.isclose(median_seconds(row), exp["med"], abs_tol=1e-9), f"{c} {label} median s matches codex62")
            need(row["tokens_out_mean"] == round(exp["out"]), f"{c} {label} mean output tokens match codex62")
            need(math.isclose(row["usd_per_pass"], exp["usd_pass"], abs_tol=1e-6), f"{c} {label} $ per pass matches codex62")
        lanes_list = sorted({r.get("lanes") for r in m_raw + h_raw if r.get("lanes")})
        at_once = lambda rr: " and ".join(map(str, sorted({r["lanes"] for r in rr if r.get("lanes")})))
        lanes_str = f"{at_once(m_raw)} / {at_once(h_raw)}"
        need(lanes_list == sorted(set(exp_m["lanes"]) | set(exp_h["lanes"])), f"{c} in-flight lanes match codex62")
        rows_by[c] = (m_row, h_row, m_raw, h_raw, lanes_str)

        tag = c.replace("-", "_")
        F[f"gpt62_{tag}_l6_k"] = f"{m_row['passes']}/{m_row['n']}"
        F[f"gpt62_{tag}_l7_k"] = f"{h_row['passes']}/{h_row['n']}"
        F[f"gpt62_{tag}_med"] = f"{median_seconds(m_row):.1f}"
        F[f"gpt62_{tag}_l7_med"] = f"{median_seconds(h_row):.1f}"
        F[f"gpt62_{tag}_out"] = n(m_row["tokens_out_mean"])
        F[f"gpt62_{tag}_upp"] = usd(m_row["usd_per_pass"], 3)
        table.append([
            DISP(c),
            f"{m_row['passes']}/{m_row['n']}{coverage(m_raw, nprob)}",
            f"{h_row['passes']}/{h_row['n']}{coverage(h_raw, nhard)}",
            f"{median_seconds(m_row):.1f}",
            usd(m_row["usd_per_pass"], 3),
            lanes_str,
        ])

    _sols = [rows_by[c][0] for c in configs.CODEX62_CONFIGS if c.startswith("sol62-")]
    need(all(rows_by[c][0]["passes"] == rows_by[c][0]["n"] == 60 and rows_by[c][1]["passes"] == rows_by[c][1]["n"] == 15
             for c in configs.CODEX62_CONFIGS if c.startswith("sol62-")), "sol62 passed 60/60 L1-L6 and 15/15 L7 at all three effort levels")
    need(all(rows_by[c][0]["passes"] == rows_by[c][0]["n"] and rows_by[c][1]["passes"] == rows_by[c][1]["n"]
             for c in configs.CODEX62_CONFIGS if c.startswith("astra62-")), "astra62 passed every attempt before the quota cut")
    s62h, _, s62h_m, s62h_h, _ = rows_by["sol62-high-fast"]
    _s62x = rows_by["sol62-xhigh-fast"][0]
    _s62u = rows_by["sol62-ultra-fast"][0]
    a62h, _, a62h_m, a62h_h, _ = rows_by["astra62-high-fast"]
    a62x = rows_by["astra62-xhigh-fast"][0]
    a62u = rows_by["astra62-ultra-fast"][0]
    s61f = rows_by["sol61-high-fast"][0]
    s61 = rows_by["sol61-high"][0]
    need(median_seconds(s62h) < median_seconds(s61f) and s62h["usd_per_pass"] < s61f["usd_per_pass"],
         "sol62-high-fast is faster and cheaper per pass than sol61-high-fast on L1-L6")
    need(round(a62h["usd_per_pass"] / s62h["usd_per_pass"]) == 4, "astra62-high-fast costs about 4x sol62-high-fast per pass")

    sol_high_l6_lanes = sorted({r["lanes"] for r in s62h_m})
    other_l6_lanes = sorted({r["lanes"] for c in configs.CODEX62_CONFIGS if c != "sol62-high-fast" for r in rows_by[c][2]})
    need(sol_high_l6_lanes == [4] and other_l6_lanes == [4, 12], "sol62-high ran 4 in flight on L1-L6; others ran 12 (plus 16 early astra62-high calls at 4)")
    a62h_early = sum(r.get("lanes") == 4 for r in a62h_m + a62h_h)
    need(a62h_early == 16, "astra62-high had 16 early calls at 4 in flight before switching to 12")

    F["gpt62_close_utc"] = close_utc
    F["gpt62_total_spend"] = usd(sum(cost(r) for r in raw))
    F["gpt62_lead"] = (
        f"sol62 passed every try at high, xhigh and ultra, on L1–L6 and on L7. astra62 passed every try it made before the Codex weekly window closed at {close_utc}, "
        f"so astra62-xhigh and astra62-ultra are partial."
    )
    F["gpt62_vs_sol61"] = (
        f"sol62-high ⚡ took {median_seconds(s62h):.1f} s and ~{usd(s62h['usd_per_pass'], 3)} per pass; sol61-high ⚡ took {median_seconds(s61f):.1f} s and ~{usd(s61f['usd_per_pass'], 3)}. "
        f"They ran on different days, so this is a rough comparison. Against default-tier sol61-high ({median_seconds(s61):.1f} s, ~{usd(s61['usd_per_pass'], 3)}), "
        f"sol62-high ⚡ halves the time at {s62h['usd_per_pass'] / s61['usd_per_pass']:.1f}× the cost per pass."
    )
    a62_lanes = Counter(r["lanes"] for r in a62h_m); words62 = {3: "three", 4: "four", 5: "five"}
    need(len(a62_lanes) == 2 and all({r["lanes"] for r in rows_by[c][2] + rows_by[c][3]} == {max(a62_lanes)} for c in configs.CODEX62_CONFIGS if c not in ("sol62-high-fast", "astra62-high-fast")),
         "astra62-high ⚡ changed calls in flight part-way; the other four GPT-6.2 configs ran at one setting")
    F["gpt62_astra_cost"] = (
        f"astra62 costs about {a62h['usd_per_pass'] / s62h['usd_per_pass']:.0f}× as much per pass at high (~{usd(a62h['usd_per_pass'], 3)}) and ~{usd(a62u['usd_per_pass'], 3)}–{usd(a62x['usd_per_pass'], 3)} at ultra and xhigh, "
        f"for the same pass rate on the tries it finished."
    )
    F["gpt62_load"] = (
        f"Calls at once (also written calls in flight) is how many calls ran at the same time; more at once can slow each call, so latency here is not like-for-like. "
        f"sol62-high ⚡ ran {sol_high_l6_lanes[0]} at once on L1–L6 and {rows_by['sol62-high-fast'][3][0]['lanes']} on L7; astra62-high ⚡ made {a62_lanes[min(a62_lanes)]} of its {len(a62h_m)} main-ladder calls at {min(a62_lanes)} and the rest at {max(a62_lanes)}; "
        f"the other {words62[len(configs.CODEX62_CONFIGS) - 2]} ran at {max(a62_lanes)}."
    )
    F["gpt62_spend"] = f"Total spend, list-price proxy: {F['gpt62_total_spend']}."
    F["gpt62_for"] = "For anyone deciding whether to move Codex tasks from sol61 to GPT-6.2 (sol62 or astra62)."
    F["gpt62_verdict"] = (
        f"sol62 passed every try, and sol62-high ⚡ was a little quicker and cheaper per pass than sol61-high ⚡. "
        f"astra62 passed as often for about {a62h['usd_per_pass'] / s62h['usd_per_pass']:.0f}× the cost per pass, on a set where both sit at the ceiling. "
        f"Both are kept off the Winner, frontier and Grok comparisons."
    )
    ds["tables"]["gpt62_summary"] = md_table(["config", "passed L1–L6", "passed L7", "median s", "$ per pass", "calls at once, L1–L6 / L7"], table)


def _hetzner(ds, s):
    """Exploratory streaming calibration; keep measured usage and sourced gateway observations apart."""
    from bench.run import HETZNER_BASE_URL
    F = ds["facts"]
    note = json.load(open(os.path.join(RES, "2026-11-01-hetzner-notes.json")))
    need(note["endpoint"] == HETZNER_BASE_URL and not note["first_attempt_rows_cached"],
         "the operator gateway note names the runner endpoint and declares the missing first-attempt cache")
    need((note["gateway_timeout_s"], note["gateway_status"], note["gateway_failures"], note["first_attempt_calls"]) == (300, 504, 21, 23),
         "the uncached first-attempt observation is pinned to the operator-supplied note")
    F["hetzner_endpoint"] = note["endpoint"]
    F["hetzner_gateway_note"] = (
        f"Operator note (results/2026-11-01-hetzner-notes.json): the first non-streaming attempt hit the gateway's {note['gateway_timeout_s']} s "
        f"HTTP {note['gateway_status']} on {note['gateway_failures']} of {note['first_attempt_calls']} calls. "
        "The first-attempt rows are not in the repo cache. Streaming bypassed that gateway limit.")
    table = []
    for c, expected_passes, expected_n, expected_median, expected_output in zip(configs.HETZNER_CONFIGS, (10, 9), (12, 10), (341.5, 820.6), (330518, 210746), strict=True):
        r = get(ds, c, "partial ladder")
        raw = [x for x in summarize.function_rows() if x["config"] == c]
        need(len(raw) == calls_made(r) == len(s["problems"]) == REPORT_PROBLEMS
             and {x["problem"] for x in raw} == set(s["problems"])
             and all(x["phase"] == "calibration" and x["repeat"] == 1 for x in raw),
             f"{c} covers the same main-ladder problems exactly once in calibration")
        need((r["passes"], r["n"]) == (expected_passes, expected_n) and r["cost_kind"] == "free-tier" and r["usd_per_pass"] is None
             and all(x["cli"] == "hetzner" and "no list price" in x["cost_kind"] for x in raw),
             f"{c} pass count is pinned and free-tier access has no published dollar price")
        need(all(isinstance(x["in_tok"], int) and isinstance(x["out_tok"], int) for x in raw)
             and sum(x["in_tok"] for x in raw) > 0 and sum(x["out_tok"] for x in raw) > 0,
             f"{c} has measured input and output usage")
        need(round(median_seconds(r), 1) == expected_median and sum(x["out_tok"] for x in raw) == expected_output,
             f"{c} median wall time and reported output total match the stored calibration")
        short = c.rsplit("-", 1)[1]
        F[f"hetzner_{short}_pass"] = finished_text(r, f"{r['passes']}/{r['n']}")
        F[f"hetzner_{short}_median_s"] = f"{median_seconds(r):.1f}"
        F[f"hetzner_{short}_output_tokens"] = n(sum(x["out_tok"] for x in raw))
        F[f"hetzner_{short}_input_tokens"] = n(sum(x["in_tok"] for x in raw))
        table.append([DISP(c), r["model"], F[f"hetzner_{short}_pass"], latency_text(c, median_seconds(r)),
                      F[f"hetzner_{short}_output_tokens"]])
    q = get(ds, "hetzner-qwen38", "partial ladder")
    timeouts = [r for r in raw if summarize.not_measured(r) == "wall limit"]
    need({(r["problem"][:3], r["repeat"]) for r in timeouts} == {("p11", 1), ("p12", 1)}
         and all(r["outcome"] == "harness_error" and 1800 <= r["wall_s"] < 1801 for r in timeouts)
         and (q["graded_passes"], q["graded_n"], q["not_measured"]) == (9, 12, 2),
         "Qwen3.8 has two 1800-second wall stops and one finished miss")
    F["hetzner_lead"] = (
        "Free experimental tier: no published list price or guarantees; may collect telemetry. "
        f"Measured input totals: Qwen3.6 {F['hetzner_qwen36_input_tokens']}, Qwen3.8 {F['hetzner_qwen38_input_tokens']}. "
        "Output totals include reasoning; wall-cap calls report no usage, so totals are lower bounds.")
    wall = round(min(r["wall_s"] for r in timeouts))
    F["hetzner_timing_note"] = "Qwen wall times include the free service's queueing, so they are not comparable as model speed."
    F["hetzner_scope"] = (
        f"Qwen3.8 passed {q['passes']} of {q['n']} finished calls. {len(timeouts)} were killed at the {wall} s wall limit and not measured. "
        f"{F['hetzner_timing_note']} The raw times over all calls remain in results/dataset.json.")
    F["hetzner_verdict"] = "Verdict: not measured well enough to say, with only one repeat. Off dollar charts, the Winner and the frontier."
    ds["tables"]["hetzner_summary"] = md_table(["config", "model", f"pass n/{len(s['problems'])}", "median wall s", "output tokens (total)"], table)


AGY_REVIEWED_UNTIL = "2026-11-27"  # rounds 1-3; later agy runs report their own quota stops


def agy_429s(calls, until=AGY_REVIEWED_UNTIL):
    """HTTP 429 attempts, retries included, in agy calls made before `until`."""
    out = []
    for d in calls:
        if d.get("cli") != "agy": continue
        while d:
            if d.get("is_error") and "code 429" in d.get("error", "") and d.get("ts", until) < until: out.append(d)
            d = d.get("previous_attempt")
    return out


def coverage(rows, nprob):
    """'' when the rows are whole repeats of the ladder, else a label saying which tries they cover."""
    by = defaultdict(set)
    for r in rows: by[r["repeat"]].add(r["problem"][:3])
    if all(len(p) == nprob for p in by.values()): return ""
    if len(by) == 1:
        p = sorted(next(iter(by.values())))
        return f" ({p[0]}–{p[-1]} only)" if [int(x[1:]) for x in p] == list(range(1, len(p) + 1)) else f" ({len(p)} of {nprob} problems)"
    full = sum(len(p) == nprob for p in by.values()); part = sorted(len(p) for p in by.values() if len(p) < nprob)
    return f" ({full} full repeat{'s' * (full != 1)}, then {', '.join(map(str, part))} of {nprob})"


def _agy(ds, s):
    """Gemini through the Antigravity CLI, rounds 1-3: pass rate, seconds per call and quota points per 12 calls beside the Codex and Claude rows."""
    F = ds["facts"]
    q = json.load(open(os.path.join(RES, "2026-11-25-agy-quota.json")))
    rd = q["readings"]; per = {}
    for b in q["batches"]:
        w = (rd[b["before"]]["weekly"] - rd[b["after"]]["weekly"]) * 12 / b["calls"]
        h = (rd[b["before"]]["five_hour"] - rd[b["after"]]["five_hour"]) * 12 / b["calls"]
        for c in b["configs"]: per[c] = (w, h, " (shared batch)" if len(b["configs"]) > 1 else "")
    old = dict(per); q3 = json.load(open(os.path.join(RES, "2026-11-26-agy-quota-r3.json"))); rd3 = q3["readings"]
    l7_calls = 0
    for b in q3["batches"]:  # round 3: a config's own L1-L6 slice replaces a missing or shared-batch reading (L7 slices run other problems)
        if "L7" in b["slice"]: l7_calls += b["calls"]; continue
        if any(c in per and not per[c][2] for c in b["configs"]): continue
        w = (rd3[b["before"]]["weekly"] - rd3[b["after"]]["weekly"]) * 12 / b["calls"]
        h = (rd3[b["before"]]["five_hour"] - rd3[b["after"]]["five_hour"]) * 12 / b["calls"]
        for c in b["configs"]: per[c] = (w, h, f" ({b['calls']} calls)" if b["calls"] < 12 else "")
    need(rd3[list(rd3)[-1]]["five_hour"] < 15, "round 3's last /usage reading is under the 15% five-hour stop rule")
    order = [c for c in configs.AGY_CONFIGS if c in s["exploratory"]]
    got = {c: get(ds, c, "partial ladder") for c in order}
    for c in ("haiku-low", "sonnet-medium", "terra61-low", "sol61-high"):
        got[c] = get(ds, c, "main ladder")
    hard = s["hard"]; plan = q["plan"]; nprob = len(s["problems"])
    med = lambda r: f"{median_seconds(r):.0f}"
    table = []; tries = defaultdict(list)
    for r in summarize.function_rows():
        if r["config"] in got and r["phase"] == "exploratory": tries[r["config"]].append(r)
    need(all(len(tries[c]) == got[c]["n"] for c in order), "agy tries match their summary rows")
    for c in sorted(order, key=lambda c: median_seconds(got[c])):
        r = got[c]; w, h, tag = per.get(c, (None, None, "")); lv_ = hard.get(c)
        table.append([DISP(c), f"{r['passes']}/{r['n']}{coverage(tries[c], nprob)}", f"{lv_['passes']}/{lv_['n']}" if lv_ else "–", f"{median_seconds(r):.1f}", "not read" if w is None else f"{w:.1f}{tag}", "not read" if h is None else f"{h:.1f}{tag}"])
    for c in ("haiku-low", "sonnet-medium", "terra61-low", "sol61-high"):
        r = got[c]; lv_ = hard.get(c)
        table.append([DISP(c), f"{r['passes']}/{r['n']}", f"{lv_['passes']}/{lv_['n']}" if lv_ else "–", f"{median_seconds(r):.1f}", "–", "–"])
    ds["tables"]["agy_summary"] = md_table(["config", "passes/tries", "L7", "median s", "weekly quota points / 12 calls", "5-hour quota points / 12 calls"], table)
    nl, nm, nh, am, hl, hh, fl, hk, tl = (got[c] for c in ("neon-low", "neon-medium", "neon-high", "argon-medium", "hydrogen-low", "hydrogen-high", "gemini38flash-low", "haiku-low", "terra61-low"))
    full = [c for c in configs.GEMINI_CONFIGS if c in got and got[c]["pass_rate"] == 1 and got[c]["n"] == 5 * nprob]
    need("neon-low" in full and median_seconds(nl) == min(median_seconds(got[c]) for c in full) and tl["pass_rate"] == 1 and median_seconds(tl) < median_seconds(nl), "Neon low is the fastest complete perfect Gemini; terra61-low is perfect and faster")
    need(nm["pass_rate"] == nh["pass_rate"] == 1 and median_seconds(nm) > 3 * median_seconds(tl), "Neon medium and high pass every try; medium is over three times slower than terra61")
    need(all(abs(median_seconds(got[c]) - median_seconds(tl)) < 2 for c in ("hydrogen-low", "gemini38flash-low", "haiku-low")) and hl["passes"] < hk["passes"] and fl["passes"] < hk["passes"], "Hydrogen low and Flash have similar time but fewer passes than haiku")
    w, h, _ = per["neon-low"]; measured = [c for c in full if c in per]
    need(all(w <= per[c][0] and h <= per[c][1] for c in measured), "Neon low uses the least measured quota among full perfect Gemini rows")
    hm = got["hydrogen-medium"]
    need(median_seconds(hl) < median_seconds(am) < median_seconds(hm) and hl["passes"] <= am["passes"] <= hm["passes"], "Argon medium lies between Hydrogen low and medium in time and passes")
    need(median_seconds(am) < median_seconds(nl) and am["passes"] < am["n"], "Argon medium is faster than Neon low and has misses")
    five = ("gemini38flash-low", "hydrogen-low", "hydrogen-medium", "hydrogen-high", "neon-medium", "argon-medium", "neon-low")
    need(all(got[c]["n"] == 5 * nprob for c in five) and nh["n"] == 3 * nprob, "five repeats for completed rows and three for Neon high")
    r2 = [c for c in order if c in configs.ROUND2 and c not in five]
    need(all(got[c]["n"] == nprob for c in r2), "other round-2 rows have one repeat")
    l7 = {c: hard[c] for c in ("argon-medium", "neon-low", "neon-medium", "neon-high")}; nl7 = l7["neon-low"]; al7 = l7["argon-medium"]
    need(set(c for c in hard if c in configs.AGY_CONFIGS) == set(l7) and all(v["n"] == 5 * len(v["by_problem"]) == 15 for v in l7.values())
         and all(l7[c]["passes"] == 15 for c in ("neon-low", "neon-medium", "neon-high")), "Argon and Neon low, medium and high completed L7; every Neon try passed")
    r3_l7 = [json.loads(line) for line in open(os.path.join(RES, "2026-11-26-agy-hard-function.jsonl"))]
    new_l7 = [json.loads(line) for line in open(os.path.join(RES, "2026-12-02-neon-hard-function.jsonl"))]
    q12 = json.load(open(os.path.join(RES, "2026-12-02-agy-quota-astra-neon.json"))); r12 = q12["readings"]
    need(l7_calls == len(r3_l7) == al7["n"] + 4 and sum(r["config"] == "neon-low" for r in r3_l7) == 4 and len(new_l7) == 41 and len({r["cli_version"] for r in new_l7}) == 1, "round-3 L7 slices match its L7 rows; 2026-12-02 added Neon's other 41")
    w12 = r12["03:12Z"]["weekly"] - r12["03:46Z"]["weekly"]; h12 = r12["03:12Z"]["five_hour"] - r12["03:46Z"]["five_hour"]
    need((w12, h12) == (7, 27) and "41 new Neon L7 calls" in q12["summary"], "2026-12-02 Neon L7 quota readings")
    hh_old = old["hydrogen-high"]; hh_quota = per["hydrogen-high"]
    need(hh_old[2] and hh_quota[0] > 3 * hh_old[0], "Hydrogen high round-3 reading exceeds shared average")
    hh_calls = next(b["calls"] for b in q3["batches"] if "hydrogen-high" in b["configs"] and "L7" not in b["slice"])
    k = sum(json.loads(line)["config"] == "hydrogen-high" for line in open(os.path.join(RES, "2026-11-25-agy-function.jsonl")))
    need(k < hh["n"], "round 3 finished Hydrogen high")
    F["agy_for"] = "For anyone on a Google AI Pro plan choosing which Gemini model to send coding tasks to through the Antigravity CLI (agy)."
    F["agy_answer"] = f"Neon low is the Gemini pick: {nl['passes']}/{nl['n']} at {med(nl)} s a call, the quickest Gemini model with no misses. A Codex reference is quicker: terra61-low passed {tl['passes']}/{tl['n']} at {med(tl)} s."
    F["agy_b_pick"] = f"Neon low also used the least quota of those models: {w:.1f} weekly and {h:.1f} five-hour points per 12 calls."
    F["agy_b_fast"] = f"Argon medium is the quick one: {am['passes']}/{am['n']} at {med(am)} s a call, and {al7['passes']}/{al7['n']} on L7."
    F["agy_b_neon"] = f"Neon at medium and high also passed every try ({nm['passes']}/{nm['n']} and {nh['passes']}/{nh['n']}) but takes {med(nm)} s and {med(nh)} s a call."
    need(0 < hk["passes"] - hl["passes"] <= NOISE_CALLS < hk["passes"] - fl["passes"], "Hydrogen low is within noise of haiku-low; 3.8 Flash is not")
    F["agy_b_flash"] = (f"Hydrogen low and 3.8 Flash are as quick as haiku-low, about {med(hk)} s a call. Hydrogen low passed {hl['passes']}/{hl['n']} against haiku-low's {hk['passes']}/{hk['n']}: "
                        f"no real difference. 3.8 Flash missed more ({fl['passes']}/{fl['n']}).")
    F["agy_b_l7"] = f"L7, the three hardest problems: Argon medium passed {al7['passes']}/{al7['n']}, and Neon passed every try at low, medium and high ({nl7['passes']}/{nl7['n']} each). Neon low's first 4 tries ran on 2026-11-26 before the 15% five-hour quota floor stopped that run; the rest ran on 2026-12-02."
    F["agy_lead"] = f"Price: one {plan['name']} subscription, {plan['currency']}{plan['renewal']:.2f} a month in the Canada store ({plan['currency']}{plan['first_month']:.2f} the first month). agy reports tokens, not dollars, so the table shows quota instead: the points of the account's Gemini allowance each 12 calls used, read from /usage between batches."
    stops = agy_429s(json.load(open(p)) for p in glob.glob(os.path.join(ROOT, "cache", "calls", "*.json")))
    def reset(d):
        m = re.search(r"Resets in (?:(\d+)h)?(\d+)m(\d+)s", d["error"]); need(m is not None, "429 reset parses")
        return tuple(int(x or 0) for x in m.groups())
    A = [d for d in stops if d["ts"].startswith("2026-11-25") and "Individual quota reached" in d["error"]]
    B = [d for d in stops if d["ts"].startswith("2026-11-26") and "Individual quota reached" in d["error"]]
    C = [d for d in stops if "Third-party quota reached" in d["error"]]
    key = lambda d: (d["config"], d["problem"], d["repeat"])
    need(len(A)+len(B)+len(C) == len(stops) and all(d["ts"] < "2026-11-26T19:30" for d in stops), "all 429s classified before round 3")
    need(A and B and C and len({reset(d)[0] for d in A}) == 1 and all(sum(x*y for x,y in zip(reset(d),(3600,60,1), strict=True)) < 600 for d in B) and len({reset(d)[:2] for d in C}) == 1, "quota reset times agree")
    graded = {(r["config"], r["problem"], r["repeat"]): r for r in summarize.function_rows()}
    need(all(key(d) in graded and graded[key(d)]["passed"] for d in B+C), "round-2 stopped cells passed on retry")
    hA = reset(A[0])[0]; mB = math.ceil(max(sum(x*y for x,y in zip(reset(d),(3600,60,1), strict=True)) for d in B)/60); hC, mC, _ = reset(C[0]); nA, nB, nC = (len({key(d) for d in group}) for group in (A,B,C))
    F["agy_stops"] = f'Quota stops (HTTP 429), exact text kept in the call cache: on 2026-11-25, before the plan moved to AI Pro, {nA} tasks stopped on "Individual quota reached" ({len(A)} attempts, counting retries), with a reset {hA} hours away. On 2026-11-26, {nB} Gemini calls hit the same message with a reset under {mB} minutes, and {nC} Claude 5.5 calls hit "Third-party quota reached" with a reset {hC} h {mC} min away; all {nB+nC} passed on retry. Round 3 had no 429.'
    F["agy_round1"] = f"Round 1, 2026-11-25 (agy 1.5.16, then 1.5.17): Hydrogen low, medium and high, 3.8 Flash, and Neon medium and high. Neon high stopped at {nh['n']} tries, 3 of 5 repeats, to stay above the 15% five-hour floor; Hydrogen high made {k} tries here and round 3 finished its {hh['n']}."
    F["agy_round2"] = "Round 2, 2026-11-26 (agy 1.5.18): Neon low, Argon medium, Carbon medium, the Neon orchestrator, and Claude Opus 5.5 and Sonnet 5.5 through the same login, one repeat each (" + ", ".join(f"{DISP(c)} {got[c]['passes']}/{got[c]['n']}" for c in r2) + '). The orchestrator takes no effort flag, so its "medium" is a label only.'
    F["agy_round3"] = f"Round 3, 2026-11-26 evening (agy 1.5.18): Hydrogen high, Argon medium and Neon low to 5 repeats ({hh['passes']}/{hh['n']}, {am['passes']}/{am['n']}, {nl['passes']}/{nl['n']}), then the L7 set."
    F["agy_round4"] = f"Neon L7, 2026-12-02 (agy {new_l7[0]['cli_version']}): the 11 Neon low tries left and all 15 at medium and high, one repeat at a time. The 40 batched calls used {w12} weekly and {h12} five-hour points, upper bounds since other use shared the account (results/2026-12-02-agy-quota-astra-neon.json; PLAN.md deviation 34)."
    F["agy_quota_note"] = f'''Quota readings move about a point between reads and include any other use of the account; the 100% start before the first batch was assumed, not read. Hydrogen low, Hydrogen medium and 3.8 Flash ran in one batch and show its average. Hydrogen high's figure comes from its own {hh_calls}-call slice in round 3; round 1's shared batch averaged {hh_old[0]:.1f} weekly and {hh_old[1]:.1f} five-hour. Argon medium and Neon low come from round 3's readings (results/2026-11-26-agy-quota-r3.json). Rows with no reading say "not read".'''
    F["agy_other_pool"] = "Claude and GPT-OSS models on the same login, the Claude 5.5 rows included, draw on a separate allowance, so no Gemini quota is shown for them. Sonnet 4.6, Opus 4.6 and GPT-OSS 120B ran only before the plan change and were not run again."
    F["agy_conclusion"] = f"On a Gemini plan, use Neon low ({nl['passes']}/{nl['n']}, {med(nl)} s a call). Argon medium is quicker at {med(am)} s but missed {am['n'] - am['passes']} of {am['n']}; that gap is within noise, so it does not separate the two."
    need(0 < am["n"] - am["passes"] <= NOISE_CALLS and nl["passes"] == nl["n"] == am["n"], "Argon medium trails Neon low by a few calls of the same number")


ASTRA_FILE = "2026-12-02-astra-function.jsonl"  # Astra low and high (priority tier), PLAN.md deviation 34; read here only, so they stay off the Winner, frontier and $ charts


def _deadline(ds):
    """Report verbal deadlines independently of the function grader (deviation 54)."""
    from bench.deadline import targets, prefix
    rows = summarize.load(os.path.join(RES, configs.SOURCES["deadline"][0]))
    limits = targets()
    by_cell = {(r["problem"], r["config"]): r for r in rows}
    need(len(by_cell) == len(rows) and all(r["repeat"] == 1 for r in rows), "one timed attempt per cell")
    for r in rows:
        t = limits[r["problem"]]
        need(all(r[k] == v for k, v in t.items()) and r["within_limit"] == (not r["is_error"] and r["wall_s"] <= t["limit_s"]),
             f"deadline and timing match the original rows for {r['key']}")
    n = len(rows)
    both = sum(r["passed"] and r["within_limit"] for r in rows)
    need({t["limit_s"] for t in limits.values()} == {60}, "all rounded limits agree with the one-minute heading")
    ds["facts"]["deadline_prompt"] = prefix(60).strip()
    ds["facts"]["deadline_date"] = max(r["ts"] for r in rows)[:10]
    ds["facts"]["deadline_method"] = (
        "For each problem we took the lowest wall time from the first attempts by Sonnet and Haiku, "
        "including incorrect answers, and rounded up to whole minutes. Every problem rounded to one minute. "
        "Times below are seconds including CLI startup and network delay. The prompt set the deadline. The grader still checks late answers. "
        "Astra cells flag test failures and late replies separately.")
    high, fast = configs.TIMED_FAST.removesuffix("-fast"), configs.TIMED_FAST
    paired = [(by_cell[p, high]["wall_s"], by_cell[p, fast]["wall_s"]) for p in limits
              if (p, high) in by_cell and (p, fast) in by_cell]
    quicker = sum(b < a for a, b in paired)
    ds["facts"]["deadline_answer"] = (f"{both} of {n} answers passed the tests and arrived on time. "
                                      f"At high effort, fast mode finished sooner on {quicker} of {len(paired)} problems.")
    previous = {(r["config"], r["problem"]): r for r in summarize.function_rows()
                if r["config"] in configs.ASTRA63_CONFIGS and r["repeat"] == 1}
    ds["facts"]["deadline_previous"] = max(r["ts"] for r in previous.values())[:10]
    summary, labels = [], []
    for cfg in configs.TIMED:
        rr = [r for r in rows if r["config"] == cfg]
        label = rr[0]["effort"] + (" ⚡" if cfg == configs.TIMED_FAST else "")
        labels.append(label)
        original = cfg.replace("-timed", "")
        before = [previous[original, r["problem"]]["wall_s"] for r in rr] if original in configs.ASTRA63_CONFIGS else []
        summary.append([label, f"{sum(r['passed'] for r in rr)}/{len(rr)}",
                        f"{sum(r['within_limit'] for r in rr)}/{len(rr)}",
                        f"{sum(r['passed'] and r['within_limit'] for r in rr)}/{len(rr)}",
                        f"{statistics.median(r['wall_s'] for r in rr):.1f}",
                        f"{statistics.median(before):.1f}" if before else "–"])
    ds["tables"]["deadline"] = md_table(["Effort", "Passed", "On time", "Both", "Median s", "Earlier median s"], summary)

    def cell(r):
        if not r: return "–"
        return f"{r['wall_s']:.1f}" + ("" if r["passed"] else " fail") + ("" if r["within_limit"] else " late")
    ds["tables"]["deadline_tasks"] = md_table(["Problem", "Sonnet", "Haiku", "Limit", *labels], [
        [plabel(p), f"{t['sonnet_s']:.1f}", f"{t['haiku_s']:.1f}", t["limit_s"],
         *(cell(by_cell.get((p, cfg))) for cfg in configs.TIMED)] for p, t in sorted(limits.items())])


def _astra_neon(ds, s):
    """gpt-6-astra (Codex, priority tier) against Gemini 4 Neon (agy) at the same effort label, L1-L6 and L7 (PLAN.md deviation 34).
    Cells come from the page's own rows; analysis.astra_neon (the PR's table script) must agree with every one."""
    from analysis import astra_neon as an
    F, hard = ds["facts"], s["hard"]
    rows = [r for r in summarize.load(os.path.join(RES, ASTRA_FILE)) if r["phase"] != "warmup"]
    rows += [r for r in summarize.function_rows() if r["config"] in ("astra-medium-fast", "neon-low", "neon-medium", "neon-high") and r["phase"] != "warmup"]
    script = an.all_rows()
    cells = []
    for eff, a, nn in an.PAIRS:
        for h in (False, True):
            reps = {1, 2, 3} if eff == "high" and not h else None  # Neon high has repeats 1-3 on L1-L6: pair on them (deviation 34c)
            ar, nr = an.cell(rows, a, h, reps), an.cell(rows, nn, h, reps)
            need(all(sorted(r["key"] for r in x) == sorted(r["key"] for r in an.cell(script, c, h, reps)) for x, c in ((ar, a), (nr, nn))), f"Astra vs Neon {eff} {h}: page rows match analysis.astra_neon")
            need(len(ar) == len(nr) == (15 if h else 36 if reps else 60) and all(r["passed"] for r in ar + nr), f"Astra vs Neon {eff} {'L7' if h else 'L1-L6'}: full cells, every try passed")
            ref = hard[nn] if h else get(ds, nn, "partial ladder")
            need(ref["n"] == (15 if h else 36 if eff == "high" else 60) and ref["passes"] == ref["n"], f"{nn} dataset row agrees")
            cells.append((eff, h, ar, nr))
    need(get(ds, "astra-medium-fast", "main ladder")["n"] == 60 and hard["astra-medium-fast"]["n"] == 15, "astra-medium-fast dataset rows agree")
    med = lambda rr: statistics.median(r["wall_s"] for r in rr)
    tok = lambda rr: statistics.median(r["out_tok"] for r in rr)  # both CLIs count reasoning inside output_tokens
    stalled = [r for r in rows if r["config"].startswith("astra") and r["wall_s"] > an.STALL_S]
    need(len(stalled) == 32 and {r["config"] for r in stalled} == {"astra-low-fast", "astra-high-fast"} and all(r["repeat"] <= 3 and not r["problem"].startswith(an.HARD) for r in stalled)
         and not any(r["wall_s"] > an.STALL_S for r in rows if r["cli"] == "agy"), "Astra stalls: 32, low and high, L1-L6 repeats 1-3 only; no Neon call over 300 s")
    l7 = {e: (med(ar), med(nr)) for e, h, ar, nr in cells if h}
    need(all(x < y for x, y in l7.values()), "Astra quicker on L7 at every effort")
    mid = next((ar, nr) for e, h, ar, nr in cells if e == "medium" and not h)
    need(med(mid[0]) < med(mid[1]) and not any(r["wall_s"] > an.STALL_S for r in mid[0]), "Astra medium quicker on L1-L6, no stalls")
    late = lambda c: [r for r in rows if r["config"] == c and not r["problem"].startswith(an.HARD) and r["repeat"] in (4, 5)]
    al, nl = late("astra-low-fast"), late("neon-low")
    need(len(al) == len(nl) == 24 and not any(r["wall_s"] > an.STALL_S for r in al) and med(al) > med(nl), "stall-free repeats 4-5: Neon low quicker than Astra low")
    e13 = [r for r in rows if r["config"] == "astra-low-fast" and not r["problem"].startswith(an.HARD) and r["repeat"] <= 3 and r["wall_s"] <= an.STALL_S]
    need(len(e13) == 20 and med(e13) < med(nl) < med(al), "Astra low: stall-free repeats 1-3 quicker than Neon low, repeats 4-5 slower")
    ah, nh = late("astra-high-fast"), next(nr for e, h, ar, nr in cells if e == "high" and not h)  # Neon high ran no L1-L6 repeats 4-5: compare with its repeats 1-3
    need(len(ah) == 24 and not late("neon-high") and not any(r["wall_s"] > an.STALL_S for r in ah) and med(ah) < med(nh), "stall-free repeats 4-5: Astra high quicker than Neon high's repeats 1-3")
    need(all(lo <= 0 <= hi for lo, hi in (an.newcombe(sum(r["passed"] for r in ar), len(ar), sum(r["passed"] for r in nr), len(nr)) for _, _, ar, nr in cells)), "every Astra - Neon Newcombe interval includes zero")
    ratios = [tok(nr) / tok(ar) for _, _, ar, nr in cells]
    need(all(r > 3 for r in ratios), "Astra uses fewer output tokens in every cell")
    need(all(summarize.cost(r) is not None for _, _, ar, _ in cells for r in ar), "every Astra row has a proxy cost")
    per_call = [statistics.mean(summarize.cost(r) for r in ar) for _, _, ar, _ in cells]
    ver = {c: sorted({r["cli_version"] for r in rows if r["config"] == c}) for c in ("astra-low-fast", "astra-medium-fast", "astra-high-fast")}
    need(all(len(v) == 1 for v in ver.values()) and ver["astra-low-fast"] == ver["astra-high-fast"], "one Codex version per Astra config")
    day = lambda c: sorted({r["ts"][:10] for r in rows if r["config"] == c})
    need(day("astra-low-fast") == day("astra-high-fast") == ["2026-12-02"] and len(day("astra-medium-fast")) == 1, "Astra run dates")
    q = json.load(open(os.path.join(RES, "2026-12-02-agy-quota-astra-neon.json")))["readings"]
    w, h5 = q["03:12Z"]["weekly"] - q["03:46Z"]["weekly"], q["03:12Z"]["five_hour"] - q["03:46Z"]["five_hour"]
    tot = sum(len(ar) for _, _, ar, _ in cells)
    st = sorted(r["ts"][11:16] for r in stalled)
    table = []
    for eff, h, ar, nr in cells:
        rung = "L7" if h else "L1–L6, repeats 1–3" if eff == "high" else "L1–L6"
        k = lambda rr: f"{sum(r['passed'] for r in rr)}/{len(rr)}"
        ms = lambda rr: f"{med(rr):.1f}" + (f" ({statistics.median(r['wall_s'] for r in rr if r['wall_s'] <= an.STALL_S):.1f}†)" if any(r["wall_s"] > an.STALL_S for r in rr) else "")
        table.append([eff, rung, k(ar), k(nr), ms(ar), ms(nr), f"{tok(ar):,.0f} / {tok(nr):,.0f}", usd(sum(summarize.cost(r) for r in ar) / sum(r["passed"] for r in ar), 3)])
    ds["tables"]["astra_neon"] = md_table(["effort", "problems", "Astra passed", "Neon passed", "Astra median s", "Neon median s", "median output tokens, Astra / Neon", "Astra $/pass (proxy)"], table)
    L = lambda e: f"{l7[e][0]:.0f} s against {l7[e][1]:.0f} s"
    F["astra_neon_for"] = "For anyone choosing between Codex's gpt-6-astra and Gemini 4 Neon for coding tasks at the same effort setting."
    F["astra_neon_answer"] = (f"Same level on passes: gpt-6-astra and Gemini 4 Neon each passed every try at low, medium and high, on L1–L6 and on L7 ({tot} paired tries each). "
        f"Both sit at the bench's ceiling, so it cannot rank them on passes. Astra was quicker on L7 at every effort and used {min(ratios):.0f}–{max(ratios):.0f}× fewer output tokens.")
    F["astra_neon_b1"] = f"L7 median call time: {L('low')} at low, {L('medium')} at medium and {L('high')} at high (Astra first)."
    F["astra_neon_b2"] = (f"L1–L6 at medium: Astra {med(mid[0]):.1f} s, Neon {med(mid[1]):.1f} s. At low and high, L1–L6 speed is unresolved: {len(stalled)} Astra calls stalled "
        "(† marks the median without them).")
    F["astra_neon_stalls"] = (f"The {len(stalled)} stalled Astra calls ran on 2026-12-02 ({st[0]}–{st[-1]} UTC). Each took "
        f"{min(r['wall_s'] for r in stalled):.0f}–{max(r['wall_s'] for r in stalled):.0f} s before a normal answer, so the low and high medians are not read as a speed result. "
        f"Stall-free repeats point both ways: on repeats 4–5, Astra low took {med(al):.1f} s against Neon low's {med(nl):.1f} s, and Astra high {med(ah):.1f} s against Neon high's {med(nh):.1f} s "
        f"(Neon high ran repeats 1–3 only). Astra low itself took {med(e13):.1f} s on its stall-free repeats 1–3 against {med(al):.1f} s on repeats 4–5, so its speed changed during the night.")
    F["astra_neon_b3"] = (f"Cost: Codex bills a subscription, not per call. At list price ×2 for the priority tier, an Astra call would cost ${min(per_call):.2f}–${max(per_call):.2f} on average by cell, a proxy, not money spent. "
        f"Neon has no dollar price: 40 of its 41 L7 calls on 2026-12-02 (all but one calibration call) used at most {w} weekly and {h5} five-hour points of a Google AI Pro plan's Gemini allowance.")
    F["astra_neon_b4"] = "Effort labels are each vendor's own setting, not equal budgets. Every Astra − Neon difference in pass rate has a 95% interval (Newcombe) that includes zero."
    F["astra_neon_note"] = (f"Exploratory, PLAN.md deviation 34. Astra low and high: Codex {ver['astra-low-fast'][0]}, priority tier, 2026-12-02, 5 repeats on p01–p15. "
        f"Astra medium: the existing priority-tier rows from {day('astra-medium-fast')[0]} (Codex {ver['astra-medium-fast'][0]}). Neon: the existing L1–L6 rows from 2026-11-25 and 11-26 and the L7 rows above. "
        f"The 300 s stall cut-off was set after the run.")


def _inkling(ds, s):
    """Inkling 2 Mini on a local CPU: the frozen primary run and the labelled retry ladder, each a separate fact; every number comes from the rows."""
    F, k = ds["facts"], s["inkling"]
    p, st, lad = k["primary"], k["stages"], k["ladder"]
    need(k["n"] == 15 and [x["config"] for x in st] == list(configs.INKLING_CONFIGS[1:]), "Inkling: 15 tasks and the three retry stages in ladder order")
    need(all(not p["tasks"][t]["passed"] and p["tasks"][t]["finish_reason"] == "length" for x in st[:1] for t in x["tasks"]),
         "Inkling: the first retry stage holds only tasks the primary run left at its token cap")
    hours = lambda sec: f"{sec / 3600:.2f} h"
    F["inkling_name"] = "Inkling 2 Mini"
    F["inkling_primary"] = f"{p['passes']}/{k['n']}"
    F["inkling_ladder"] = f"{lad['passes']}/{k['n']}"
    F["inkling_cap"] = n(p["max_tokens"])
    F["inkling_primary_wall"] = hours(p["wall_s"])
    F["inkling_retry_wall"] = hours(lad["wall_s"] - p["wall_s"])
    F["inkling_total_wall"] = hours(lad["wall_s"])
    stage = lambda x: f"{x['effort'].capitalize()} effort at {n(x['max_tokens'])} tokens: " + (
        f"{x['finished_passes']} of {x['finished']} finished calls passed; {x['cut']} cut at the cap, not measured." if x["cut"] else f"passed {x['passes']}/{x['n']}.")
    need(len(st) == 3, "Inkling: three retry stages")
    F["inkling_stage_a"], F["inkling_stage_b"], F["inkling_stage_c"] = (stage(x) for x in st)
    F["inkling_for"] = "For anyone weighing an open model for coding tasks, on a local box or a rented GPU."
    cut_v = lambda b: {"passes": b["finished_passes"], "n": b["finished"], "not_measured": b["cut"], "not_measured_reasons": {"output cap": b["cut"]},
                       "not_measured_problems": b["cut_problems"]} if b["cut"] else {}
    done = lambda b, total: finished_text(cut_v(b), f"{b['passes']}/{total}")  # the same wording as every other cut lane
    need((p["finished"], p["finished_passes"], p["cut"]) == (7, 7, 8) and lad["cut"] == 0 and lad["finished"] == k["n"],
         "Inkling primary: 7 finished and passed, 8 cut at the cap; the ladder finished every task")
    big = k.get("colab64k")
    need(big and (big["n"], big["finished"], big["finished_passes"], big["cut"], big["max_tokens"]) == (15, 14, 13, 1, 63488)
         and big["model"] == p["model"], "Inkling 63,488-cap Colab rerun: 13 of 14 finished calls passed, 1 cut")
    bm = [t for t in big["tasks"] if t in s["problems"]]; bh = [t for t in big["tasks"] if t not in s["problems"]]
    part = lambda ts: f"{sum(big['tasks'][t]['passed'] for t in ts if not big['tasks'][t]['cut'])} of {sum(not big['tasks'][t]['cut'] for t in ts)}"
    F["inkling_big_cap"] = n(big["max_tokens"])
    F["inkling_answer"] = (f"At a {F['inkling_big_cap']}-token cap on a Colab GPU, {F['inkling_name']} passed {big['finished_passes']} of the {big['finished']} calls it finished: "
                           f"{part(bm)} on the main ladder and {part(bh)} on L7, with {big['cut']} cut at the cap ({summarize.span(big['cut_problems'])}), not measured. "
                           f"The earlier {F['inkling_cap']}-cap runs are cap-limited: they measure the cap on the harder tasks, not the model.")
    F["inkling_b1"] = (f"Primary at a {F['inkling_cap']} cap, frozen before the full run: {p['finished_passes']} of {p['finished']} finished calls passed; "
                       f"{p['cut']} of {k['n']} were cut at the cap and are not measured. Wall time {F['inkling_primary_wall']}.")
    F["inkling_b2"] = f"Retry ladder, secondary: {F['inkling_ladder']} after re-running the cut tasks at larger caps; every task finished."
    big_usd = [configs.colab_usd(r["wall_s"]) for r in summarize.inkling_64k_rows() if not summarize.not_measured(r)]
    F["inkling_big_pp"] = usd(sum(big_usd) / big["finished_passes"])
    mins = lambda sec: f"{sec / 60:.0f} min"
    F["inkling_b3"] = f"Median time per task: {mins(p['median_s'])} primary, {mins(lad['median_s'])} ladder."
    F["inkling_cpu"] = "The box runs it on a CPU, so its times do not match API lanes."
    F["inkling_model"] = f"Model: {p['model']}, llama.cpp {p['cli_version']}, run on p01–p{k['n']} on this host's CPU, one call at a time. It has no list price; cost is estimated from box-hours."
    F["inkling_settings"] = f"Primary settings: default effort, {F['inkling_cap']}-token cap."
    F["inkling_retry_time"] = f"The retry added {F['inkling_retry_wall']} of wall time, {F['inkling_total_wall']} in all."
    F["inkling_caveat"] = "The ladder is secondary because its settings were chosen after seeing which tasks hit the cap."
    slow = max(lad["task_wall_s"], key=lad["task_wall_s"].get)
    F["inkling_slowest"] = f"Slowest on the ladder: {slow.split('_')[0]}, {mins(lad['task_wall_s'][slow])}."
    F["inkling_host"] = "Other work sometimes ran on the host, so times vary."
    ib = _inkling_blocks()
    F["inkling_price"] = f"Cost is estimated from box-hours on Hetzner auction box eth2-3, EUR {configs.BOX_EUR_PER_MONTH:.2f} a month."
    F["inkling_rate"] = f"That box costs EUR {configs.BOX_EUR_PER_HOUR:.4f} an hour, or ${configs.BOX_USD_PER_HOUR:.4f} an hour."
    F["inkling_fx"] = f"The exchange rate is {configs.EUR_USD} dollars per euro, from the ECB on {configs.EUR_USD_DATE}."
    F["inkling_pp_primary"], F["inkling_pp_ladder"] = (usd(ib[c]["usd_per_pass"]) for c in (configs.INKLING_PRIMARY, configs.INKLING_LADDER))
    F["inkling_pp_primary_all"] = usd(ib[configs.INKLING_PRIMARY]["usd_per_pass_all_calls"])
    F["inkling_price_pp"] = (f"Estimated per pass: {F['inkling_pp_primary']} primary over its {p['finished']} finished calls "
                             f"({F['inkling_pp_primary_all']} with the time of the {p['cut']} cut calls included), {F['inkling_pp_ladder']} ladder.")
    F["inkling_hetzner"] = "The Hetzner API lanes are free, so they have no price."
    free = {}  # the Hetzner and Inkling lanes side by side: the Hetzner Qwen calls (1 try per task) and the two Inkling lanes
    for _src, name, _st, x in _rows():
        if name in configs.HETZNER_CONFIGS: free.setdefault(name, []).append(x["sec"])
    lanes = [(DISP(c), s["hetzner"][c]["passes"], calls_made(s["hetzner"][c]), statistics.median(free[c]), sum(free[c])) for c in configs.HETZNER_CONFIGS if c in free]
    lanes += [(f"{F['inkling_name']} primary (frozen, {F['inkling_cap']} cap; cap-limited)", done(p, k["n"]), k["n"], p["median_s"], p["wall_s"]),
              (f"{F['inkling_name']} retry ladder (secondary)", done(lad, k["n"]), k["n"], lad["median_s"], lad["wall_s"])]
    lanes = [(a, b if isinstance(b, str) else finished_text(s["hetzner"].get(a, {}), f"{b}/{c}"), c, d, e) for a, b, c, d, e in lanes]
    col = k.get("colab")
    if col:  # Colab L4: the same GGUF on a GPU; its own lane, never part of the retry ladder
        IB = _inkling_blocks(); cb, pb = IB[configs.COLAB_CONFIG], IB[configs.INKLING_PRIMARY]; N = k["n"]
        need(col["n"] == N and col["model"] == p["model"] and col["max_tokens"] == p["max_tokens"] and col["effort"] == p["effort"], "Inkling Colab: same model, effort, cap and tasks as the CPU primary")
        lanes.append((f"{F['inkling_name']}, Colab L4 GPU ({F['inkling_cap']} cap; cap-limited)", done(col, N), N, col["median_s"], col["wall_s"]))
        lanes.append((f"{F['inkling_name']}, Colab L4 GPU ({F['inkling_big_cap']} cap)", done(big, N), N, big["median_s"], big["wall_s"]))
        F["inkling_speedup"] = f"{p['wall_s'] / col['wall_s']:.1f}×"
        F["inkling_colab_hr"], F["inkling_box_hr"] = f"${configs.COLAB_USD_PER_HOUR:.2f}", f"${configs.BOX_USD_PER_HOUR:.4f}"
        F["inkling_colab_pp"] = usd(cb["usd_per_pass"])
        p_tps = statistics.median(x["gen_tok_per_s"] for x in p["tasks"].values())
        F["inkling_colab"] = (f"Colab L4 GPU, same file: {F['inkling_speedup']} faster than the box ({hours(col['wall_s'])} against {hours(p['wall_s'])} for the 15 tasks). "
                              f"The GPU costs about {F['inkling_colab_hr']} an hour against the box's {F['inkling_box_hr']}, {configs.COLAB_USD_PER_HOUR / configs.BOX_USD_PER_HOUR:.0f}× more an hour but {F['inkling_speedup']} faster, so each task costs less: "
                              f"{usd(cb['usd_per_call'])} against {usd(pb['usd_per_call'])} estimated per call, and {usd(cb['usd_per_pass_all_calls'])} against {F['inkling_pp_primary_all']} per pass with cut calls included "
                              f"({F['inkling_colab_pp']} against {F['inkling_pp_primary']} over finished calls only). "
                              "The unit price is a third-party-reported list price, not verified on Google's page, and the units come bundled in a Google AI plan.")
        F["inkling_colab_quality"] = (f"At the {F['inkling_cap']} cap it finished and passed {col['finished_passes']} of {N} tasks against the box's {p['finished_passes']}; the cap cut the other {col['cut']} and {p['cut']}. "
                                      "That is the same model, quant and settings at temperature 1.0 with one repeat each, "
                                      "so the gap is noise, not a GPU quality gain. Speed is the solid comparison; the cost per hour rests on the unverified unit price.")
        F["inkling_colab_price"] = (f"Colab cost is estimated from compute units: {hours(col['wall_s'])} × {configs.COLAB_UNITS_PER_HOUR} units an hour × ${configs.COLAB_USD_PER_UNIT:.4f} a unit = ${cb['usd_total']:.2f}. "
                                    f"The ${configs.COLAB_USD_PER_UNIT * 100:.2f} per 100 units list price is third-party reported and not verified on Google's page; the units here came bundled in a Google AI plan, so the real marginal cost was zero until they run out. "
                                    f"The balance went from {configs.COLAB_UNITS_BEFORE:.2f} to {configs.COLAB_UNITS_AFTER:.2f} units ({configs.COLAB_UNITS_BEFORE - configs.COLAB_UNITS_AFTER:.2f}) over setup, debugging and the run.")
        F["inkling_colab_model"] = f"Colab run: same {col['model']}, llama.cpp {col['cli_version']} CUDA 12.8 on an L4 (23 GB), -ngl 99, -c 32768, default effort, {F['inkling_cap']}-token cap, one repeat; {col['gen_tok_per_s']:.1f} generated tokens a second (median per task) against {p_tps:.1f} on the CPU."
    ds["tables"]["inkling_lanes"] = md_table(["lane", "passed", "median min per task", "mean min per task", "total wall"],
                                             [[a, b, latency_text(a, d / 60), latency_text(a, e / c / 60), hours(e)] for a, b, c, d, e in sorted(lanes, key=lambda r: (r[0] in configs.HETZNER_CONFIGS, r[3]))])
    F["inkling_sec_a"] = f"Primary seconds per task: median {p['median_s']:,.0f}, mean {p['wall_s'] / k['n']:,.0f}."
    F["inkling_sec_b"] = f"Ladder seconds per task: median {lad['median_s']:,.0f}, mean {lad['wall_s'] / k['n']:,.0f}."
    short = lambda t: t.split("_")[0]
    rows = []
    for t, v in p["tasks"].items():
        later = [(x["effort"], x["max_tokens"], x["tasks"][t]) for x in st if t in x["tasks"]]
        what = lambda x: "pass" if x["passed"] else "cut at cap, not measured" if x["cut"] else x["outcome"]  # a cut call is never shown as a miss
        retry = " → ".join(f"{e} @ {n(m)}: {what(r)}" for e, m, r in later) or "–"
        rows.append([short(t), what(v), f"{v['wall_s'] / 60:.1f}", retry, "pass" if lad["tasks"][t] else "fail"]
                    + ([what(col["tasks"][t]), f"{col['tasks'][t]['wall_s'] / 60:.1f}", what(big["tasks"][t]), f"{big['tasks'][t]['wall_s'] / 60:.1f}"] if col else []))
    ds["tables"]["inkling_summary"] = md_table(["task", f"primary ({F['inkling_cap']} cap)", "primary minutes", "retry stages", "ladder"]
                                               + ([f"Colab L4 ({F['inkling_cap']} cap)", "Colab minutes", f"Colab L4 ({F['inkling_big_cap']} cap)", "minutes"] if col else []), rows)


HAIKU_CLI_RATES = {"input": 0.10, "cache_write": 0.20, "cache_read": 0.01, "output": 0.50}  # $ per 1M tokens; _fairness checks them against every Haiku row's CLI-reported cost
NOISE_CALLS = 3  # a match or pick that turns on this many calls or fewer out of 60 is labelled within noise
LANES = (("Claude Code CLI", ("claude",)), ("Codex CLI", ("codex",)), ("Grok CLI", ("grok",)), ("Antigravity CLI (agy)", ("agy",)), ("Devin CLI", ("devin",)),
         ("Hetzner API", ("hetzner",)), ("Bedrock API (Ergo and five open-weights models)", ("bedrock",)), ("SubQ API", ("subq",)),
         ("llama.cpp (Inkling, CPU box and Colab)", ("llama.cpp", configs.COLAB_CLI)))


def _cache_entry(r):
    path = os.path.join(ROOT, "cache", "calls", f"{r.get('key')}.json")
    return json.load(open(path)) if os.path.exists(path) else {}


def _fairness(ds, s):
    """Where conditions differed between lanes, stated beside the numbers they touch (page audit, PLAN.md deviation 44).
    Nothing here changes a grade or a pick: it applies one cut rule to every lane and writes the disclosures. Every number
    comes from the graded rows, the cached calls or the runner's own source."""
    import inspect
    from bench import run as R
    from analysis import terra_priority as tp
    F, T = ds["facts"], ds["tables"]
    rows = [r for r in summarize.function_rows() if r["phase"] != "warmup"]
    allr = rows + summarize.inkling_rows() + summarize.colab_rows()
    cache = {r["key"]: _cache_entry(r) for r in rows}
    short = lambda r: f"{r['config']} {r['problem'].split('_')[0]} r{r['repeat']}"
    both = lambda xs: joined_names(list(xs))

    # 1. The cut rule, for every lane, with what it leaves out.
    cut = [r for r in allr if summarize.not_measured(r)]
    hard_cut = sum(r["rung"] >= 5 for r in cut)
    need(len(cut) > 13 and min(r["rung"] for r in cut) >= 3 and hard_cut > 0.8 * len(cut), "cut calls sit on the harder rungs")
    easy = sorted({r["problem"] for r in cut if r["rung"] < 5}); easy_rungs = {r["rung"] for r in cut if r["rung"] < 5}
    need(len(easy_rungs) == 1 and 0 < len(cut) - hard_cut, "the cut calls below L5 sit on one rung")
    F["cut_rule"] = ("Output-cap and harness wall-limit stops are not measured, not losses, in every lane. Pass rates and cost per pass use finished calls for these lanes, "
                     "and each rate shows how many calls were cut and on which problems. "
                     f"The cut calls are mostly the hardest cells: {hard_cut} of {len(cut)} are on rungs L5–L7 ({summarize.span(r['problem'] for r in cut if r['rung'] >= 5)}); "
                     f"the other {len(cut) - hard_cut} are on {summarize.span(easy)} (L{easy_rungs.pop()}). "
                     "So a finished-call rate is not like-for-like with a lane that finished every problem, and a finished-call price leaves out the dearest calls. "
                     "Latency and total spend still include every graded call.")
    names = {"claude": "Claude", "codex": "Codex", "grok": "Grok", "agy": "agy", "devin": "Devin", "hetzner": "Hetzner", "bedrock": "Bedrock", "subq": "SubQ",
             "llama.cpp": "llama.cpp", configs.COLAB_CLI: "llama.cpp"}
    seen = {c: any(r.get("finish_reason") for r in allr if r["cli"] == c) for c in dict.fromkeys(r["cli"] for r in allr)}
    need(set(seen) <= set(names) and all(all(r.get("finish_reason") for r in allr if r["cli"] == c) for c, ok in seen.items() if ok), "a lane records a stop reason on every row or on none")
    with_reason = sum(bool(r.get("finish_reason")) for r in allr)
    need(all(r["out_tok"] is None for r in allr if r["cli"] == "devin"), "Devin rows carry no token counts")
    F["cut_stop_reason"] = (f"A cap stop can only be seen where a stop reason is recorded: the {both(dict.fromkeys(names[c] for c, ok in seen.items() if ok))} rows "
                            f"({n(with_reason)} of {n(len(allr))} function rows). The {both(dict.fromkeys(names[c] for c, ok in seen.items() if not ok))} lanes record none, "
                            "so \"no cap hit\" there rests on the largest reply, and Devin reports no token counts.")
    # Devin has neither a stop reason nor token counts, so the only trace of a cut would be a reply that stops after its code. One does: it is named, and its grade stays.
    trail = [r for r in rows if r["cli"] == "devin" and not r["passed"] and "```" in (t := cache[r["key"]].get("text") or "") and not t.rstrip().endswith("```")]
    need(len(trail) == 1 and trail[0]["outcome"] == "crash" and not summarize.not_measured(trail[0]), "one failing Devin reply carries text after its last code block; it was graded as a crash")
    last = cache[trail[0]["key"]]["text"].rstrip().rsplit(". ", 1)[-1]
    need(len(last) < 40 and last.endswith("."), "the trailing remark is one short sentence")
    F["cut_stop_reason"] += (f" One Devin reply ({short(trail[0])}) ends with the remark \"{last}\" after its code block. Its stop reason is unknown; "
                             f"the code it gave ran and crashed, so it stays a graded miss.")
    again = Counter(r["cli"] for r in rows if (cache[r["key"]].get("retry_count") or 0) > 0)
    killed = [r for r in rows if summarize.not_measured(r) == "wall limit"]
    need(all(r["config"] in configs.ERGO_CONFIGS and (cache[r["key"]].get("previous_attempt") or {}).get("finish_reason") == "length" for r in rows if r["cli"] == "bedrock" and cache[r["key"]].get("retry_count"))
         and set(again) == {"bedrock", "subq", "agy", "codex"} and all(not cache[r["key"]].get("retry_count") for r in killed),
         "re-called cells: Ergo cap stops, SubQ, agy and Codex; no wall-limit cell was retried")
    by_cfg = Counter(r["config"] for r in killed)
    F["cut_retries"] = (f"Re-calls after a stop were uneven. Ergo's {again['bedrock']} cap cells and SubQ's {again['subq']} gateway-dropped cells were called again once, "
                        f"The {again['agy']} agy cells had {sum(cache[r['key']].get('retry_count') or 0 for r in rows if r['cli'] == 'agy')} retries; their prior errors included quota, capacity and invalid orchestrator effort/model selections. "
                        f"{again['codex']} Codex cells that first ended in a quota or connection error were called again once. "
                        f"The {len(killed)} wall-limit cells ({both(f'{k} {c}' for c, k in sorted(by_cfg.items()))}) were not retried; those callers are retired.")
    cut_rows = [r for r in ds["rows"] if r.get("not_measured") and r["set"] in ("main ladder", "partial ladder", "L7 set")]
    need({r["config"] for r in cut_rows} >= {"ergo10-default", "grok47-high", "hetzner-qwen38", configs.INKLING_PRIMARY, configs.COLAB_CONFIG}, "every cut lane, Inkling included, is in the not-measured table")

    # 2. Third-party imports: one rule for both rows.
    missing = [r for r in allr if "ModuleNotFoundError" in (r.get("grade_detail") or "")]
    mods = {re.search(r"No module named '([^']+)'", r["grade_detail"]).group(1) for r in missing}
    need(len(missing) == 2 and len(mods) == 1 and "standard library" not in R.TEMPLATE.lower() and not any(summarize.not_measured(r) for r in missing),
         "two graded answers failed on one missing module, and the prompt does not restrict imports")
    F["stdlib_note"] = (f"Answers run on the grading host's Python, which has no third-party packages. \"Standard library only\" was not in the prompt. "
                        f"{len(missing)} graded answers failed only on importing {both(sorted(mods))}: {both(short(r) for r in missing)}. "
                        "One rule for both: the answer finished, so it stays a graded miss, and it is named here.")

    # 3. Run conditions by lane.
    src = lambda fn: inspect.getsource(fn)
    def timeout(fn):
        found = set(re.findall(r"timeout=(\d+)", src(fn))); need(len(found) == 1, f"{fn.__name__}: one timeout"); return f"{n(int(found.pop()))} s"
    lane_rows = {label: [r for r in allr if r["cli"] in clis] for label, clis in LANES}
    need(sum(map(len, lane_rows.values())) == len(allr), "every function row belongs to one lane")
    turns = lambda rr: sum(cache.get(r["key"], {}).get("turns") == 1 for r in rr)
    cx, cl, ag, bd = lane_rows["Codex CLI"], lane_rows["Claude Code CLI"], lane_rows["Antigravity CLI (agy)"], lane_rows[LANES[6][0]]
    tooled = [r for r in cx if r["tool_items"]]
    need(R.CLAUDE_FLAGS[R.CLAUDE_FLAGS.index("--tools") + 1] == "" and turns(cl) == len(cl), "Claude: tools off by flag, one turn on every call")
    need("read-only" in R.CODEX_FLAGS and all(isinstance(r["tool_items"], int) for r in cx) and all(r["config"].startswith("terra") for r in tooled), "Codex: read-only sandbox, tool items logged, only Terra logged any")
    need("--disallowed-tools" in R.GROK_FLAGS and "--max-turns" in R.GROK_FLAGS, "Grok: tools denied by flag")
    need("--tools" not in src(R.call_agy) and "disallowed" not in src(R.call_agy) and turns(ag) == len(ag) and all(r.get("tool_items") is None for r in ag),
         "agy: no tool-disabling flag, no tool log, one turn on every call")
    plan = open(os.path.join(ROOT, "PLAN.md")).read()
    need("--permission-mode auto -p" in plan and all(r.get("tool_items") is None for r in lane_rows["Devin CLI"]), "Devin: auto permission mode (PLAN.md deviation 24), no tool log")
    need('"tools"' not in src(R.call_bedrock) and '"tools"' not in src(R.call_subq_stream) and "system" not in re.findall(r"body = json\.dumps\((.*)\)\.encode", src(R.call_bedrock))[0],
         "Bedrock and SubQ: one user message, no tool definitions, no system prompt")
    runner = open(os.path.join(RES, "inkling", "runner.py")).read()
    ink_hours = re.search(r"timeout=(\d+)\*3600", runner)
    need("'tools'" not in runner and ink_hours, "Inkling runner: no tool definitions, one long call timeout")
    grok_kill = {m.group(1) for r in lane_rows["Grok CLI"] if (m := re.search(r"timed out after (\d+) seconds", r.get("error") or ""))}
    hz_kill = {m.group(1) for r in lane_rows["Hetzner API"] if (m := re.search(r"exceeded (\d+)s wall cap", r.get("error") or ""))}
    gone = configs.RETIRED_CALLERS
    need(grok_kill == {str(gone["grok_timeout_s"])} and hz_kill == {str(gone["hetzner_wall_s"])}, "the retired callers' limits match the kill messages on the rows")
    need("max_tokens" not in gone["hetzner_body_keys"] and "tools" not in gone["hetzner_body_keys"] and "auto" in gone["devin_argv"], "retired Hetzner body: no cap, no tools; Devin: auto permission mode")
    caps = lambda rr: sorted({r["max_tokens"] for r in rr if r.get("max_tokens")})
    need(caps(bd) == [R.BEDROCK_MAX_TOKENS] and not caps(lane_rows["SubQ API"]), "Bedrock graded rows share one cap; SubQ sent none")
    ergo_max = R.BEDROCK_MAX_OUT[next(r["model"] for r in bd if r["config"] in configs.ERGO_CONFIGS)]
    ink_caps = caps(lane_rows[LANES[8][0]]) + caps(summarize.inkling_64k_rows())
    reasoned = lambda rr: f"{n(sum((r.get('reasoning_tok') or 0) > 0 for r in rr))} of {n(len(rr))}"
    ergo_r, open_r = [r for r in bd if r["config"] in configs.ERGO_CONFIGS], [r for r in bd if r["config"] in configs.BEDROCK_OPEN_CONFIGS]
    need(len(ergo_r) + len(open_r) == len(bd) and not any(r.get("reasoning_tok") for r in open_r), "open-weights rows report no reasoning tokens")
    need('mid.startswith("gemini") and "orchestrator" not in mid' in src(R.call_agy), "agy sends --effort for Gemini models only")
    efforts = lambda rr: ", ".join(sorted({r["effort"] for r in rr}, key=lambda e: ("low", "medium", "high", "xhigh", "ultra", "default").index(e)))
    in_flight = lambda rr: ", ".join(str(x) for x in sorted({r["lanes"] for r in rr}))
    caller_gone = f"retired caller, commit {gone['commit']}^, docs/SETUP.md"
    spec = {
        "Claude Code CLI": (f"off by flag (--tools \"\"); one turn reported on {n(turns(cl))} of {n(len(cl))} calls", "none sent", timeout(R.call_claude), f"--effort {efforts(cl)}", "none"),
        "Codex CLI": (f"not disabled: read-only sandbox plus a do-not-use-tools instruction; the log shows no tool item on {n(len(cx) - len(tooled))} of {n(len(cx))} calls and one on {len(tooled)} Terra calls",
                      "none sent", timeout(R.call_codex), f"model_reasoning_effort {efforts(cx)}", f"{again['codex']} after connection errors"),
        "Grok CLI": (f"denied by flag (--disallowed-tools, --max-turns {R.GROK_FLAGS[R.GROK_FLAGS.index('--max-turns') + 1]}); not logged per call", "none sent",
                     f"{n(gone['grok_timeout_s'])} s ({caller_gone}; matches the kill message)", f"--reasoning-effort {efforts(lane_rows['Grok CLI'])}", f"none; {by_cfg['grok47-high']} killed call not retried"),
        "Antigravity CLI (agy)": (f"not disabled and not logged: an empty directory plus the same instruction; one turn reported on {n(turns(ag))} of {n(len(ag))} calls", "none sent", timeout(R.call_agy),
                                  "--effort for Gemini models only (not the orchestrator); for Claude and GPT-OSS ids the level is part of the model id", f"{again['agy']} after quota or model-id errors"),
        "Devin CLI": (f"not disabled and not logged: auto permission mode in an empty directory (PLAN.md deviation 24; {caller_gone})", "none sent; no token counts reported",
                      f"{n(gone['devin_timeout_s'])} s ({caller_gone})", "none sent (default)", "none"),
        "Hetzner API": (f"none offered: one user message over a streamed chat call, no tool definitions ({caller_gone})", "none sent",
                        f"{n(gone['hetzner_wall_s'])} s for the whole stream (matches the kill message)", "none sent (default)", f"none; {by_cfg['hetzner-qwen38']} killed calls not retried"),
        LANES[6][0]: ("none offered: one user message, no tool definitions, no system prompt (request body in bench/run.py)", f"{n(caps(bd)[0])} on every graded row; Ergo's cut cells were rerun at {n(ergo_max)}",
                      timeout(R.call_bedrock), f"none sent (server default); reasoning tokens reported on {reasoned(ergo_r)} Ergo calls and {reasoned(open_r)} open-weights calls",
                      f"{again['bedrock']} Ergo cap cells, rerun at the larger cap"),
        "SubQ API": ("none offered: one user message, no tool definitions", "none sent (none documented)", timeout(R.call_subq_stream), "none sent (server default)", f"{again['subq']} gateway-dropped cells, over streaming"),
        LANES[8][0]: ("none offered: one user message to a local llama-server (results/inkling/runner.py)", " / ".join(n(c) for c in ink_caps) + " (primary, retry stages, Colab rerun)",
                      f"{ink_hours.group(1)} h per call", f"{efforts(lane_rows[LANES[8][0]])} effort, by lane", "cut tasks retried at larger caps, each retry shown as its own lane"),
    }
    T["lane_conditions"] = md_table(
        ["lane", "configs, calls", "tools: state and how it is known", "output cap", "call timeout", "reasoning setting", "calls in flight", "stop reason recorded", "cells called again after a stop"],
        [[label, f"{len({r['config'] for r in rr})}, {n(len(rr))}", spec[label][0], spec[label][1], spec[label][2], spec[label][3], in_flight(rr),
          "yes" if rr[0].get("finish_reason") else "no", spec[label][4]] for label, rr in lane_rows.items()])
    F["conditions_for"] = "For anyone comparing lanes: they did not all run under the same conditions. The table says where, lane by lane."
    F["tools_note"] = (f"Tools were disabled by flag for Claude and Grok. Codex has no off switch: it ran in a read-only sandbox with a do-not-use-tools instruction, and its logs show no tool item on {F['codex_tool_free']} calls outside Terra. "
                       f"agy and Devin ran in an empty directory with the same instruction; their tools were not disabled and tool use was not logged (agy reported one turn on all {n(len(ag))} calls). "
                       "The API lanes (Bedrock, SubQ, llama.cpp) were sent no tool definitions.")
    opens = [r for r in ds["rows"] if r["config"] in configs.BEDROCK_OPEN_CONFIGS and r["set"] == "partial ladder"]
    need(len(opens) == len(configs.BEDROCK_OPEN_CONFIGS) and {r["repeat"] for r in open_r} == {1}, "five open-weights lanes, one try per problem")
    F["open_weights_note"] = (f"The {len(opens)} open-weights models ({both(r['display'] for r in opens)}) were called over Bedrock's OpenAI-compatible endpoint with one user message, no system prompt and no reasoning or sampling parameter "
                              "(server defaults), one try per problem. The endpoint reports no reasoning-token count for them, so their zero in that column is not a measurement. "
                              "Read them as default-settings single shots, not each model's best configuration.")
    F["ergo_lead"] += " Ergo's default reasoning effort, used when none is sent, is not documented."
    blocks = Counter(r["config"] for r in rows if len(re.findall(r"```(?:python|py|python3)?[ \t]*\n(.*?)```", cache[r["key"]].get("text") or "", re.S)) > 1)
    top, top_n = blocks.most_common(1)[0]
    need(sum(blocks.values()) == 15 and top == "kimi-k25-default", "replies with more than one code block")
    F["extraction_note"] = (f"The grader runs the last fenced python block of a reply, or the whole reply if there is none. {sum(blocks.values())} graded replies had more than one block "
                            f"({DISP(top)} on {top_n} of its {sum(r['config'] == top for r in rows)} calls) and were graded on the final one.")

    # 4. Notes beside the affected prices.
    main = lambda c: [r for r in rows if r["config"] == c and r["rung"] <= 6 and r["repeat"] <= REPEATS and r["phase"] in ("main", "exploratory", "escalation", "fastmode")
                      and not (r["phase"] == "fastmode" and not c.endswith("-fast"))]
    haiku = {c: main(c) for c in ("haiku-low", "haiku-medium", "haiku-high")}
    full = REPORT_PROBLEMS * REPEATS
    need(all(len(rr) == full for rr in haiku.values()), "Haiku main-ladder rows are complete")
    q = HAIKU_CLI_RATES
    need(all(math.isclose(((r["in_tok"] - r["cached_tok"] - r["cache_write_tok"]) * q["input"] + r["cache_write_tok"] * q["cache_write"] + r["cached_tok"] * q["cache_read"]
                           + r["out_tok"] * q["output"]) / 1e6, r["cost_usd"], abs_tol=5e-9) for rr in haiku.values() for r in rr), "the Haiku rates reproduce every CLI-reported cost")
    cold = {c: sum(r["cache_write_tok"] > r["cached_tok"] for r in rr) for c, rr in haiku.items()}  # a call that wrote more of its prompt to the cache than it read from it
    wrote = {c: n(round(statistics.mean(r["cache_write_tok"] for r in rr))) for c, rr in haiku.items()}
    hh = haiku["haiku-high"]
    warm = sum(r["cost_usd"] - r["cache_write_tok"] * (q["cache_write"] - q["cache_read"]) / 1e6 for r in hh) / sum(r["passed"] for r in hh)
    measured = sum(r["cost_usd"] for r in hh) / sum(r["passed"] for r in hh)
    hm_pp = sum(r["cost_usd"] for r in haiku["haiku-medium"]) / sum(r["passed"] for r in haiku["haiku-medium"])
    need(cold["haiku-high"] == full and cold["haiku-low"] <= 1 and cold["haiku-medium"] <= 1 and hm_pp < warm < measured and usd(measured) == F["hh_upp"],
         "haiku-high alone ran with a cold prompt cache; warm it still costs more than haiku-medium")
    hh_lanes, sib_lanes = in_flight(hh), in_flight(haiku["haiku-low"] + haiku["haiku-medium"])
    F["haiku_cache_note"] = (f"haiku-high's {F['hh_upp']} reflects cache state as well as effort: all {cold['haiku-high']} of its {full} calls wrote most of the prompt to the cache "
                             f"(mean {wrote['haiku-high']} tokens written, against {wrote['haiku-low']} and {wrote['haiku-medium']} for haiku-low and haiku-medium). It ran a day later, at {hh_lanes} calls in flight against {sib_lanes}. "
                             f"With those writes priced as cache reads it would cost about {usd(warm)} per pass. It is the cheapest config with no misses either way.")
    F["haiku_cache_short"] = f"haiku-high's price includes a cold prompt cache on every call; warm, about {usd(warm)} per pass."
    terra = {c: main(c) for c in ("terra61-low", "terra61-high")}
    loops = {c: [r for r in rr if r["tool_items"]] for c, rr in terra.items()}
    pp = lambda rr: usd(sum(summarize.cost(r) for r in rr) / sum(r["passed"] for r in rr))
    clean = {c: [r for r in rr if not r["tool_items"]] for c, rr in terra.items()}
    lo_share = sum(summarize.cost(r) for r in loops["terra61-low"]) / sum(summarize.cost(r) for r in terra["terra61-low"])
    need(all(len(rr) == full for rr in terra.values()) and sum(map(len, loops.values())) == len(tooled) and 0.45 < lo_share < 0.55 and all(r["passed"] for rr in loops.values() for r in rr),
         "the Terra calls that logged a tool item are on the main ladder, all passed, and carry about half of terra61-low's spend")
    big = statistics.mean(r["in_tok"] for rr in loops.values() for r in rr); usual = statistics.median(r["in_tok"] for rr in clean.values() for r in rr)
    F["terra_loop_cost"] = (f"The {len(tooled)} Terra calls that logged a tool item used about {n(int(round(big, -3)))} input tokens each (the others about {n(int(round(usual, -2)))}) and carry {lo_share:.0%} of terra61-low's spend. "
                            f"terra61-low costs {pp(terra['terra61-low'])} per pass with its {len(loops['terra61-low'])} such calls and {pp(clean['terra61-low'])} without; "
                            f"terra61-high {pp(terra['terra61-high'])} with its {len(loops['terra61-high'])} and {pp(clean['terra61-high'])} without. The published prices keep every call.")
    F["terra_tool_note"] += " " + F["terra_loop_cost"]

    # 5. Fast-mode speedups are not matched for calls in flight or day.
    day = lambda rr: "/".join(sorted({r["ts"][5:10] for r in rr}))
    pairs = []
    for d, f in (("sol61-high", "sol61-high-fast"), ("astra-medium", "astra-medium-fast"), ("terra61-low", "terra61-low-fast"), ("terra61-high", "terra61-high-fast")):
        a, b = main(d), main(f)
        need(len(a) == len(b) == full and not set(r["ts"][:10] for r in a) >= set(r["ts"][:10] for r in b) and in_flight(a) != in_flight(b), f"{f}: other days and calls in flight than {d}")
        pairs.append(f"{DISP(f)} ran {day(b)} at {in_flight(b)} in flight, {d} {day(a)} at {in_flight(a)}")
    noise = tp.rows(tp.NOISE_FN); fast_rows = {c: main(c + "-fast") for c in terra}
    same = {c: [r for r in noise if r["config"] == c] for c in terra}
    need(all({r["lanes"] for r in same[c]} == {r["lanes"] for r in fast_rows[c]} and {r["ts"][:10] for r in same[c]} == {r["ts"][:10] for r in fast_rows[c]} for c in terra),
         "the Terra noise rows ran the same day and at the same calls in flight as the ⚡ rows")
    med = lambda rr: statistics.median(r["wall_s"] for r in rr)
    matched = [100 * (1 - med(fast_rows[c]) / med(same[c])) for c in terra]; loose = [100 * (1 - med(fast_rows[c]) / med(terra[c])) for c in terra]
    need(max(matched) < min(loose), "the matched Terra speed cut is smaller than the unmatched one")
    rng = lambda xs: "–".join(dict.fromkeys(f"{x:.0f}" for x in sorted(xs)))
    lanes_fast = in_flight(fast_rows["terra61-low"])
    F["terra_priority_speed"] = (f"⚡ leaves observed accuracy unchanged. Against same-day default-tier runs at the same {lanes_fast} calls in flight ({len(same['terra61-low'])} calls each, medians "
                                 f"{med(same['terra61-low']):.1f} s and {med(same['terra61-high']):.1f} s) it cut median function time by {rng(matched)}%. "
                                 f"The {rng(loose)}% against the earlier runs at {in_flight(terra['terra61-low'])} in flight is not a matched comparison.")
    fm = [r for r in summarize.function_rows() if r["phase"] == "fastmode"]
    ctrl, fmf = [r for r in fm if r["config"] == "sol61-high"], [r for r in fm if r["config"] == "sol61-high-fast"]
    need(day(ctrl) == day(fmf) and in_flight(ctrl) != in_flight(fmf), "fast-mode control: same day, other calls in flight")
    F["fm_unmatched"] = f"Unmatched for load: the control ran at {in_flight(ctrl)} call in flight, ⚡ at {in_flight(fmf)}, the same day."
    F["fast_unmatched"] = ("Fast-mode speedups are unmatched for calls in flight and day, so read them as indicative: " + "; ".join(pairs) + ". "
                           f"The one matched check is Terra, where the cut shrinks from {rng(loose)}% to {rng(matched)}%.")
    F["fast_unmatched_short"] = "Speedups here are unmatched for calls in flight and day: indicative only (see Where conditions differed)."
    sm, hhm = main("sonnet-medium"), hh
    need(in_flight(sm) != in_flight(hhm), "the speed pick and the budget pick ran at different calls in flight")
    F["speed_why"] += f" Unmatched timing: {in_flight(sm)} calls in flight against {in_flight(hhm)}, on different days."

    # 6. Picks and matches that rest on a few calls.
    hl, hmm = haiku["haiku-low"], haiku["haiku-medium"]
    miss = lambda rr: len(rr) - sum(r["passed"] for r in rr)
    need(0 < miss(hmm) <= NOISE_CALLS and 0 < miss(hl) <= NOISE_CALLS and F["budget_why"].endswith(f"misses {miss(hl)} of {full}"), "the budget pick's lead over haiku-low and haiku-medium is 1 to 3 calls")
    F["budget_why"] += f", and haiku-medium {miss(hmm)}: within noise. Price includes a cold prompt cache (about {usd(warm)} warm)"
    F["winner_price"] += " " + F["haiku_cache_note"]
    F["picks_noise_short"] = f"The budget pick leads haiku-medium by {miss(hmm)} call in {full} and haiku-low by {miss(hl)}: within noise."

    # 7. Argon's effort label.
    argon = [r for r in rows if r["config"] == "argon-medium"]
    other = [r for r in ag if not r["model"].startswith("gemini")]
    need(argon and other and not any(r.get("reasoning_tok") for r in other) and all(r["effort"] == "medium" for r in argon), "agy reports no thinking tokens for non-Gemini models")
    F["agy_round2"] += (f" Argon medium was sent --effort medium but reported thinking tokens on only {sum((r.get('reasoning_tok') or 0) > 0 for r in argon)} of {len(argon)} calls, so its budget is unconfirmed. "
                        "agy sends no effort flag for the Claude and GPT-OSS models (the level is part of the model id) and reports no thinking tokens for them, so the reasoning-token column does not compare across agy models.")

    # 8. Ergo: the finished-call price is labelled wherever it is tabulated or plotted, and the two published bases are named.
    F["cut_ergo_rerun"] += (f" docs/PRICE_SPEED.md shows {F['ergo_ps_task_usd']}: that is per task over repeats 1–3 and includes the one call still cut at {F['ergo_still_cut']}. "
                            f"The {F['ergo_rerun_pp']} here is per pass over repeats 1–{REPEATS}. Both use the US list price.")


PICK_SETS = ("main ladder", "L7 set", "repo tasks")  # a Winner pick must have run all three and missed on none
PICK_RULES = {"default": "the fastest Codex config", "budget": "the cheapest config", "speed": "the fastest config"}  # each among pool configs with no miss on any set


def pick_pool(ds):
    """config -> {set: row} for every single-model config that ran all of PICK_SETS (repo tasks: the original run or a later one)."""
    by = defaultdict(dict)
    for r in ds["rows"]:
        if r["set"] in PICK_SETS and r["source"] in ("main", "agentic") + tuple(configs.LATER_REPO_SOURCES) and "+" not in r["config"] and r["family"] != "Grok":
            by[r["config"]][r["set"]] = r
    return {c: v for c, v in by.items() if len(v) == len(PICK_SETS)}


def pick_failures(ds, picks=None):
    """Why a hard-coded Winner pick is no longer supported by the rows; an empty list when every pick still is.
    The picks stay a typed dict (WINNER_PICKS); this is the check that fails when the data stop backing one."""
    picks = WINNER_PICKS if picks is None else picks
    pool = pick_pool(ds); clean = {c: v for c, v in pool.items() if all(r["passes"] == r["n"] for r in v.values())}
    main = lambda c: clean[c]["main ladder"]
    best = {"default": min((c for c in clean if main(c)["family"] == "Codex"), key=lambda c: median_seconds(main(c)), default=None),
            "budget": min(clean, key=lambda c: main(c)["usd_per_pass"], default=None),
            "speed": min(clean, key=lambda c: median_seconds(main(c)), default=None)}
    out = []
    for c, role in picks.items():
        if c not in pool: out.append(f"{role} pick {c} did not run all of {', '.join(PICK_SETS)}")
        elif c not in clean: out.append(f"{role} pick {c} missed on " + ", ".join(st for st, r in pool[c].items() if r["passes"] < r["n"]))
        elif best[role] != c: out.append(f"{role} pick {c} is no longer {PICK_RULES[role]} with no miss on any set: {best[role]} is")
    return out


SPEND_KINDS = (("claude", "Claude", "CLI-reported"), ("codex", "Codex", "tokens at list price, a proxy: the calls drew on a subscription"), ("grok", "Grok", "CLI-reported"),
               ("bedrock", "Bedrock", "tokens at list price"), ("subq", "SubQ", "tokens at list price"))


def spend_ledger():
    """[(file, kind, calls, usd)] for every call row under results/ and reruns/, each call once, priced the way its lane is priced.
    Claude and Grok: the CLI's own figure. Codex: tokens at list price (the pilot at the published priority multiplier). Bedrock and SubQ: the stored
    list-price figure. agy, Devin, Hetzner and Inkling rows record no dollars. Files with no call rows (quality, regrade, review verdicts) are skipped."""
    files = (sorted(glob.glob(os.path.join(RES, "*.jsonl"))) + sorted(glob.glob(os.path.join(RES, "appendix", "*.jsonl")))
             + sorted(glob.glob(os.path.join(RES, "appendix", "isolation", "*.jsonl")), key=lambda f: (not f.endswith("function.jsonl"), f))
             + sorted(glob.glob(os.path.join(ROOT, "reruns", "*", "*.jsonl"))))
    out, seen = [], set()
    for f in files:
        base, rel = os.path.basename(f), os.path.relpath(f, ROOT)
        if base == "quality.jsonl" or "regrade" in base or base.startswith("review-"): continue
        for r in map(json.loads, filter(str.strip, open(f))):
            if "appendix" in rel and r.get("key"):  # the appendix files repeat some rows: isolation/main and /hard are in /function, harness_bias repeats codex_harness
                if r["key"] in seen: continue
                seen.add(r["key"])
            cli = str(r.get("cli") or "")
            if base == configs.SOURCES["pilot-agentic"][0]:
                u = _usd(r, "pilot-agentic"); c = _claude(r, "pilot-agentic", u); out += [(rel, "claude", 1, c), (rel, "codex", 0, u - c)]
            elif not cli:  # pipeline rows (rescue arms): one row, a Codex builder and sometimes a Haiku step
                c = claude_usd(r); out += [(rel, "claude", 0, c), (rel, "codex", 1, r["cost_usd"] - c)]
            elif cli.startswith("claude"): out.append((rel, "claude", 1, r.get("cost_usd") or 0))
            elif cli.startswith("codex"): out.append((rel, "codex", 1, _usd(r, "pilot") if base == configs.SOURCES["pilot"][0] else cost(r)))
            elif cli in ("grok", "bedrock", "subq"): out.append((rel, cli, 1, r.get("cost_usd") or 0))
            else: out.append((rel, cli, 1, 0))
    return out


def _stale(ds, s):
    """Claims that later runs outdated, brought up to the rows (page audit, pass "stale-claims"). No grade and no pick changes here:
    the Winner pool and each pick's rule are stated and checked, every lane's spend is counted, and the Devin, versions and model-name text covers all lanes."""
    F = ds["facts"]
    words = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven"}

    # 1. The Winner picks: the pool they were chosen from, the rule each follows, and who was never eligible.
    need(not pick_failures(ds), "the hard-coded Winner picks are still supported by the rows: " + "; ".join(pick_failures(ds)))
    pool = pick_pool(ds); clean = [c for c, v in pool.items() if all(r["passes"] == r["n"] for r in v.values())]
    ladder = {r["config"]: r for r in ds["rows"] if r["source"] == "main" and r["set"] in ("main ladder", "partial ladder")}
    l7 = {r["config"]: r for r in ds["rows"] if r["source"] == "main" and r["set"] == "L7 set"}
    repo = {r["config"] for r in ds["rows"] if r["set"] == "repo tasks"}
    full = get(ds, "haiku-low", "main ladder")["n"]; perfect = lambda r: r["passes"] == r["n"]
    no_repo = [c for c, r in ladder.items() if r["n"] == full and perfect(r) and c in l7 and perfect(l7[c]) and l7[c]["n"] == l7["haiku-low"]["n"] and c not in repo]
    # Side-comparison configs are stored as one pooled row, so their coverage is read from the raw rows: every main-ladder and L7 cell, repeats 1-5, no miss.
    side_raw = defaultdict(list)
    for src in configs.SIDE_SOURCES:
        for f in configs.SOURCES[src]:
            for r in summarize._sourced(os.path.join(RES, f)):
                if r["phase"] != "warmup": side_raw[r["config"]].append(r)
    want = {(p, k) for p in s["problems"] for k in range(1, REPEATS + 1)} | {(p, k) for p in s["hard"]["haiku-low"]["by_problem"] for k in range(1, REPEATS + 1)}
    need(len(want) == full + l7["haiku-low"]["n"], "a full run is every main-ladder and L7 problem at repeats 1-5")
    side_no_repo = [c for c, rr in side_raw.items() if c not in ladder and c not in repo and {(r["problem"], r["repeat"]) for r in rr} >= want and all(r["passed"] for r in rr)]
    side_row = {r["config"]: r for r in ds["rows"] if r["set"] == configs.SIDE_SET}
    no_repo += side_no_repo
    pick = {role: c for c, role in WINNER_PICKS.items()}
    d = ladder[pick["default"]]
    need(all(side_row[c]["usd_per_pass"] > d["usd_per_pass"] for c in side_no_repo), "no side-comparison config with full coverage is cheaper per pass than the Default pick")
    beats_default = [c for c in no_repo if c in ladder and ladder[c]["usd_per_pass"] and ladder[c]["usd_per_pass"] < d["usd_per_pass"] and median_seconds(ladder[c]) < median_seconds(d)]
    need(len(clean) in words and set(WINNER_PICKS) <= set(clean) and no_repo and beats_default and all(ladder[c]["family"] == "Codex" for c in beats_default),
         "the pick pool has a few no-miss configs; some no-miss configs never ran the repo tasks, and a Codex one of them beats the Default pick on the main ladder")
    F["winner_pool"] = (f"The picks come from the {len(pool)} configs that ran all three sets: {configs.set_label('main ladder')}, L7 and repo tasks (the original run or a later one). "
                        f"{words[len(clean)]} of them never missed: {joined_names([DISP(c) for c in clean])}. "
                        f"Default is {PICK_RULES['default']} of those, Budget {PICK_RULES['budget']}, Speed {PICK_RULES['speed']}.")
    bd = "; ".join(f"{DISP(c)} ~{usd(ladder[c]['usd_per_pass'], 3)} and {median_seconds(ladder[c]):.1f} s" for c in beats_default)
    F["winner_not_eligible"] = (f"Never ran the repo tasks, so not eligible: {joined_names([DISP(c) for c in no_repo])}. Each passed every {configs.set_label('main ladder')} and L7 try. "
                                f"On the main ladder {joined_names([DISP(c) for c in beats_default])} {'is' if len(beats_default) == 1 else 'are'} cheaper and faster than the Default pick "
                                f"({bd}, against ~{usd(d['usd_per_pass'], 3)} and {median_seconds(d):.1f} s), on other days.")
    sp_ = ladder[pick["speed"]]
    quicker = sorted((c for c, r in ladder.items() if r["set"] == "main ladder" and perfect(r) and median_seconds(r) < median_seconds(sp_)), key=lambda c: median_seconds(ladder[c]))
    def why_not(c):
        if c not in pool: return "no repo-task run" if c not in repo else "no L7 run"
        return ", ".join(f"{r['n'] - r['passes']} {st.split()[0]} miss" for st, r in pool[c].items() if not perfect(r))
    need(quicker and not set(quicker) & set(clean), "configs quicker than the Speed pick exist on the main ladder, each outside the no-miss pool")
    F["speed_faster_note"] = "Quicker on the main ladder, but not picks: " + "; ".join(f"{DISP(c)} ({median_seconds(ladder[c]):.1f} s, {why_not(c)})" for c in quicker) + "."
    F["speed_why"] = f"Fastest of the {len(clean)} pool configs with no miss on any set. " + F["speed_why"] + " " + F["speed_faster_note"]
    tl = ladder["terra61-low-fast"]
    need(perfect(tl) and tl["usd_per_pass"] < d["usd_per_pass"] and median_seconds(tl) < median_seconds(d) and not perfect(l7["terra61-low-fast"]), "terra61-low ⚡ is cheaper and faster than the Default pick but misses on L7")
    F["terra_low_fast_note"] = (f"{DISP('terra61-low-fast')} is far cheaper and faster per pass and passed {tl['passes']}/{tl['n']} on the main ladder, but it missed {F['terra_low_l7_miss']} of "
                                f"{l7['terra61-low-fast']['n']} on L7 at each tier (see Terra61 at priority tier). Use {DISP(pick['default'])} when a miss costs more than the price gap.")

    # 2. Spend: every lane, each kind priced its own way, and what the first-published figures left out.
    led = spend_ledger()
    tot, calls = defaultdict(float), Counter()
    for _f, kind, k, u in led: tot[kind] += u or 0; calls[kind] += k
    grp = lambda kind, test: sum(u or 0 for f, k_, _, u in led if k_ == kind and test(f))
    f2 = lambda v: f"${v:,.2f}"
    need(abs(tot["grok"] - float(F["grok_cli_usd"].lstrip("$"))) < 0.01, "the ledger's Grok total is the Grok figure already published")
    outside = {
        "codex": (("the clean-home isolation reruns", lambda f: "isolation" in f), ("Astra low and high", lambda f: f.endswith(ASTRA_FILE)),
                  ("GPT-6.3 Astra with a deadline", lambda f: f.endswith(configs.SOURCES["deadline"][0])),
                  ("later repo-task runs", lambda f: any(f.endswith(x) for src in configs.LATER_REPO_SOURCES for x in configs.SOURCES[src] if "grok" not in x)),
                  ("the original repo-task run that the clean-home rerun replaced", lambda f: f.endswith(configs.SOURCES["agentic"][0])),
                  ("Terra noise and p04 repeats", lambda f: "terra-noise" in f or "terra-followup-function" in f)),
        "claude": (("Opus 5.5", lambda f: "opus-function" in f), ("probes", lambda f: "probes" in f), ("clean-home isolation reruns", lambda f: "isolation" in f)),
        "bedrock": (("the Ergo cap rerun", lambda f: "caprerun" in f), ("one probe", lambda f: "probes" in f)),
        "subq": (("probes", lambda f: "probes" in f),)}
    amt = {kind: [(label, grp(kind, test)) for label, test in groups] for kind, groups in outside.items()}
    base = {"claude": float(F["claude_total_usd"].lstrip("$")), "codex": float(F["codex_total_usd"].lstrip("$"))}
    rest = {k: tot[k] - base[k] for k in base}
    named = {k: sum(v for _, v in amt[k]) for k in base}
    # The Terra follow-up file is split: its 30 L7 rows are in the tables figure, its p04 repeats are not. The gap below is exactly those L7 rows.
    need(abs(rest["claude"] - named["claude"]) < 0.02 and 0 <= named["codex"] - rest["codex"] < 0.25, f"spend reconciles: tables figure plus the named later runs is the ledger total ({rest}, {named})")
    amt["codex"][-1] = (amt["codex"][-1][0], amt["codex"][-1][1] - (named["codex"] - rest["codex"]))
    review_usd = re.search(r"review pass \$([\d.]+)", open(os.path.join(ROOT, "PLAN.md")).read())
    need(review_usd is not None, "PLAN.md deviation 38 records the Ergo review-pass spend")
    F["spend_all"] = ("Recorded spend, every call under results/ and reruns/ counted once: "
                      + ", ".join(f"{label} {f2(tot[k])} ({how})" for k, label, how in SPEND_KINDS) + ".")
    F["spend_tables"] = (f"Of that, the runs behind the main tables are Claude {F['claude_usd']} and Codex {F['codex_usd']}; with the pilot and appendix arms, Claude {F['claude_total_usd']} and Codex {F['codex_total_usd']}.")
    listing = lambda k: ", ".join(f"{label} {f2(v)}" for label, v in sorted(amt[k], key=lambda x: -x[1]))
    F["spend_outside"] = (f"Later and side runs outside those two figures. Codex: {listing('codex')}. Claude: {listing('claude')}. "
                          f"Bedrock's total includes {listing('bedrock')}; SubQ's includes {listing('subq')}. "
                          f"Not in any row: ${float(review_usd.group(1)):.2f} for the Ergo review pass (PLAN.md deviation 38).")
    free = Counter()
    for _f, kind, k, _u in led:
        if kind not in tot or kind in ("agy", "devin", "hetzner") or kind.startswith("llama"): free["inkling" if kind.startswith("llama") else kind] += k
    need(set(free) == {"agy", "devin", "hetzner", "inkling"} and all(tot[k] == 0 for k in ("agy", "devin", "hetzner")), "four lanes record no dollars")
    F["spend_quota"] = (f"No dollars recorded: agy ({n(free['agy'])} calls, Gemini and others on a Google AI Pro plan's quota), Devin ({free['devin']}, free tier) and Hetzner ({free['hetzner']}, free tier). "
                        f"Inkling ({free['inkling']} calls on a local CPU and a Colab GPU) has an estimate from box-hours and compute units, not a bill. "
                        "Codex calls drew on a subscription's quota; their dollars are what the tokens would cost at list price.")
    F["spend_short"] = (", ".join(f"{label} {f2(tot[k])}" for k, label, _ in SPEND_KINDS) + ". Claude and Grok are CLI-reported; Codex, Bedrock and SubQ are tokens at list price, and Codex ran on a subscription. "
                        "agy, Devin and Hetzner ran on plan quota or a free tier and record no dollars; Inkling ran on local and Colab hardware.")

    # 3. Devin: both free-tier models.
    slow, flash = (ladder.get(c) for c in (configs.DEVIN_CONFIGS[0], configs.DEVIN_FLASH[0]))
    if slow and flash:
        fr = [r for r in summarize.function_rows() if r["config"] == flash["config"]]
        oc = Counter(r["outcome"] for r in fr); day = lambda rr: sorted({r["ts"][:10] for r in rr})[0]
        worst = Counter(r["problem"] for r in fr if not r["passed"]).most_common(1)[0]
        plan = open(os.path.join(ROOT, "PLAN.md")).read()
        later_refused = ("swe-2-1", "swe-2-flash-high", "swe-2-flash-max")
        need(len(fr) == flash["n"] == full and flash["usd_per_pass"] is None and all(x in plan for x in later_refused + (flash["model"],)) and sum(oc.values()) - oc["pass"] == flash["n"] - flash["passes"],
             "the second Devin lane ran the full ladder five times, unmetered; PLAN.md deviation 28 names the refused models")
        misses = ", ".join(f"{k} {w}" for w, k in (("crashes", oc["crash"]), ("wrong answers", oc["wrong"]), ("timeouts" if oc["timeout"] != 1 else "timeout", oc["timeout"])) if k)
        F["devin_lead"] = (f"Two free-tier Devin models ran the {slow['n']} main-ladder problems. {flash['model']} ({DISP(flash['config'])}, {day(fr)}) passed {flash['passes']}/{flash['n']} on "
                           f"{flash['n'] // flash['groups']} tries each (pass rate {pct(flash['pass_rate'])}), median {median_seconds(flash):.1f} s: {misses}; {worst[1]} of the misses are on {pshort(worst[0])}. "
                           + F["devin_lead"].replace(f"Devin ran each of the {slow['n']} main-ladder problems once on {slow['model']}. It passed", f"{slow['model']} ({DISP(slow['config'])}) ran each problem once and passed")
                           .replace("It reports no tokens and no cost, so it has no $ per pass and appears on no $ chart, in no Winner pick and on no best-trade-offs line.",
                                    "Neither reports tokens or cost, so neither has a $ per pass, and neither is on a $ chart, in a Winner pick or on a best-trade-offs line."))
        F["devin_why"] = F["devin_why"].replace(f"Only {slow['model']} ran. The account is on the free tier, and every other Devin-native model (adaptive, swe-2-medium, swe-2-high, swe-2-max and the -lightning variants)",
                                                f"{slow['model']} and {flash['model']} are the two models the free tier allows. Every other Devin-native model tried (adaptive, swe-2-medium, swe-2-high, swe-2-max, the -lightning variants and, on {day(fr)}, {joined_names(list(later_refused))})")
        need("two models the free tier allows" in F["devin_why"] and F["devin_lead"].count("Neither reports") == 1 and "ran each problem once and passed" in F["devin_lead"], "the Devin text was rewritten for both lanes")
        F["devin_bypass"] = F["devin_bypass"].replace("in auto permission mode, one repeat.", f"in auto permission mode: one repeat for {slow['model']}, {flash['n'] // flash['groups']} for {flash['model']}.")
        F["devin_stage2"] = f"{slow['model']}: " + F["devin_stage2"] + f" {flash['model']} ran all {flash['n'] // flash['groups']} repeats in one stage (PLAN.md deviation 28)."

    # 4. Versions, model names and price dates for every lane.
    shown = F["versions_claude"] + F["versions_codex"] + F["versions_extra"]
    later = defaultdict(set)
    side = [r for src in tuple(configs.LATER_REPO_SOURCES) + tuple(configs.SIDE_SOURCES) for f in configs.SOURCES[src] for r in summarize._sourced(os.path.join(RES, f))]
    for r in [r for r in summarize.function_rows() if r["phase"] != "warmup"] + summarize.agentic_rows() + side + summarize.inkling_rows() + summarize.colab_rows():
        later[r["cli"], str(r["cli_version"])].add(r["model"])
    cli_name = {"claude": "Claude Code", "codex": "Codex CLI", "grok": "Grok CLI", "devin": "Devin CLI", "agy": "Antigravity CLI (agy)", "llama.cpp": "llama.cpp", configs.COLAB_CLI: "llama.cpp (CUDA)"}
    api = sorted({c for c, _ in later} - set(cli_name)); need(api == ["bedrock", "hetzner", "subq"], "three lanes are plain HTTP APIs with no CLI build")
    parts = []
    for cli in cli_name:
        vs = sorted(v for c, v in later if c == cli and not (cli in ("claude", "codex") and f" {v}:" in shown))
        if not vs: continue
        if cli == "agy": parts.append(f"{cli_name[cli]} {vs[0]} to {vs[-1]}: the Gemini rows and the Claude and GPT-OSS rows on the same login")
        else: parts += [f"{cli_name[cli]} {v}: {', '.join(sorted(later[cli, v]))}" for v in vs]
    need(len(parts) >= 6, "later lanes ran on CLI builds the first list did not name")
    F["versions_later"] = "Later lanes. " + ". ".join(parts) + ". Bedrock, SubQ and Hetzner were called over HTTP, with no CLI."
    P = json.load(open(os.path.join(RES, "prices.json")))["models"]
    days = sorted(d for v in P.values() for d in re.findall(r"20\d\d-\d\d-\d\d", v.get("verified", "")))
    unchecked = [m for m, v in P.items() if "not checked" in v.get("verified", "")]
    need(days and unchecked == ["us.amazon.ergo-1.0"], "every list price carries a read date except Ergo's operator-supplied one")
    F["prices_read"] = (f"List prices were read between {days[0]} and {days[-1]}, one date per model in results/prices.json. "
                        "Ergo's stored price is operator-supplied; the Ergo page reprices it at the AWS list rate.")
    ex = {r["config"]: r for r in ds["rows"] if r["set"] in ("main ladder", "partial ladder", configs.SIDE_SET)}
    gem = {k: v.replace("Google ", "") for k, v in configs.AGY_NAMES.items() if v.startswith("Google Gemini") and "Orchestrator" not in v}
    F["model_names"] += (f". sol62 = {ex['sol62-high-fast']['model']}, astra62 = {ex['astra62-high-fast']['model']}, opus = {ex['opus-medium']['model']}. "
                         "Gemini rows: " + ", ".join(f"{k} = {v}" for k, v in gem.items()))

    count = lambda st: len({r["config"] for r in ds["rows"] if r["set"] == st and "+" not in r["config"] and r["source"] in ("main", "agentic") + tuple(configs.LATER_REPO_SOURCES)})
    F["method_scope"] = (f"Not every lane ran every set: {count('main ladder')} configs are in the {configs.set_label('main ladder')} set, {count('partial ladder')} more are listed apart as partial ladders "
                         f"(fewer problems or tries, or the agy, Grok and Inkling lanes), {count('L7 set')} ran L7 and {count('repo tasks')} ran the repo tasks. Vendors: Claude, Codex, Gemini and others through agy, Grok, Devin, Bedrock (Ergo and open weights), SubQ, Hetzner and Inkling.")

    # 5. The reviewer track that landed (PLAN.md deviation 38) and the reference bug it surfaced.
    from tools import price_speed as ps
    rv = {w: [json.loads(line) for line in open(os.path.join(ROOT, "reruns", "2026-12-03", f"review-{w}.jsonl"))] for w in ("ergo", "inkling")}
    count = lambda w, res: sum(r["result"] == res for r in rv[w])
    alarms = [r for w in rv for r in rv[w] if r["result"] == "false alarm"]
    bad = sum(r["truth"] == "fails" for r in rv["ergo"]); total = len(rv["ergo"])
    need(all(len(v) == total and sum(r["truth"] == "fails" for r in v) == bad for v in rv.values()) and len(alarms) == 2 and {r["problem"] for r in alarms} == {"p06_calc"} and len({r["id"] for r in alarms}) == 1,
         "both reviewers read the same answers; each raised one false alarm, on the same passing p06 answer")
    from bench.problems import p06_calc
    chain = 2000; bound = int(re.search(r"len\(expr\) <= (\d+)", p06_calc.STATEMENT).group(1))
    try: p06_calc.ref("-" * chain + "1"); deep = False
    except RecursionError: deep = True
    need(deep and chain < bound and ps.review_track("ergo") in ps.FIT["bedrock"], "p06's reference fails on a long unary-minus chain inside the stated bound; PRICE_SPEED reports the review track")
    F["review_track"] = (f"Reviewer track (PLAN.md deviation 38): Ergo and Inkling (Colab, {F['inkling_big_cap']} cap) each read the same {total} graded answers once, {bad} failing and {total - bad} passing, and said pass or fail. "
                         f"Ergo caught {count('ergo', 'catch')} of the {bad} failing ones; Inkling caught {count('inkling', 'catch')} and missed {count('inkling', 'missed')}. Each raised 1 false alarm, the same one. "
                         f"With n={total} this is a first look, not a rate.")
    F["p06_ref_note"] = (f"The reviewer track's one false alarm is a real gap in the bench: on a run of {n(chain)} unary minuses, inside {pshort('p06_calc')}'s stated limit of {n(bound)} characters, the passing answer and the bench's own reference both raise RecursionError. "
                         "No hidden test has such an input, so no grade depends on it.")

    # 6. Terra: why standard tier and ⚡ look the same price, and low dearer than high.
    fr = [r for r in summarize.function_rows() if r["rung"] <= 6 and r["repeat"] <= REPEATS and r["phase"] in ("main", "exploratory")]
    pp = lambda rr: sum(cost(r) for r in rr) / sum(r["passed"] for r in rr)
    std, fast = ([r for r in fr if r["config"] == c] for c in ("terra61-low", "terra61-low-fast"))
    quiet = [r for r in std if not r["tool_items"]]
    need(len(std) == len(fast) == full and not any(r["tool_items"] for r in fast) and 0.95 < pp(fast) / pp(std) < 1.1 and 1.9 < pp(fast) / pp(quiet) < 2.1 and usd(pp(std)) == F["terra61_low_upp"],
         "terra61-low ⚡ costs about the same per pass as standard with the tool-item calls kept, and twice as much without them")
    F["terra_priority_cost"] += (f" Against its own standard tier, terra61-low ⚡ reads {usd(pp(fast))} to {usd(pp(std))} per pass, not the {F['fm_mult']} the multiplier implies: "
                                 f"{len(std) - len(quiet)} standard-tier calls logged a tool item and carry about half that row's spend. Without them standard is {usd(pp(quiet))} and ⚡ is {pp(fast) / pp(quiet):.1f}× it. "
                                 "The same calls make terra61-low look dearer than terra61-high.")


def view(ds):
    """Cached report-shaped projections of the canonical config/set rows."""
    return {**ds["report"], "rescue": ds["rescue"], "facts": ds["facts"], "explorer": ds["explorer"]}


# Where a fact comes from, by key prefix: the jsonl files (or the design table) its number is computed from. Coarse on purpose:
# every fact is built by analysis.dataset from the rows below, and the prefix names the run files those rows come from.
FACT_SOURCES = (
    ("cut_harness_note", "results/appendix/harness_bias.jsonl"),
    ("cut_ergo_rerun", "reruns/2026-12-03/ergo-corrected.json"),
    ("cut_price_basis", "results/prices.json and AWS model-card pricing recorded in tools/price_speed.py"),
    ("cut_rule", "analysis/summarize.py not_measured and analysis/dataset.py _row"),
    ("int_build", BENCH_BUILD_HISTORY["source"]),
    ("hb_repeat_cap_", "c6528128a7a66fdc0ecd4031a9228ce8b53f5a98"),
    ("d_", None), ("t1v2_", "results/2026-10-28-t1-hidden-v2-regrade.jsonl (bench/regrade_t1.py)"), ("audit_", "one reader's classification in an earlier audit session; its notes (stage2b/FORENSICS.md) are not in this repo and results/annotations.json is empty"),
    ("grok_cli_", "results/*grok*.jsonl, CLI-reported cost"), ("ag_", "results/2026-10-22b-agentic.jsonl + results/2026-10-25-isolated-agentic.jsonl (rows agentic/*, set repo tasks)"),
    ("grok_", "results/2026-10-26-grok-function.jsonl + results/2026-10-28-grok-spectrum-function.jsonl + results/2026-10-27-grok-agentic.jsonl"),
    ("inkling_colab", "results/2026-11-25-inkling-colab-l4-function.jsonl (Colab L4) + results/2026-11-22-inkling-function.jsonl (CPU primary)"),
    ("inkling_answer", "reruns/2026-12-03/inkling-colab-l4-64k-function.jsonl (63,488-cap Colab rerun) + results/2026-11-22-inkling-function.jsonl"),
    ("inkling_big_cap", "reruns/2026-12-03/inkling-colab-l4-64k-function.jsonl"),
    ("inkling_speedup", "results/2026-11-25-inkling-colab-l4-function.jsonl + results/2026-11-22-inkling-function.jsonl"),
    ("inkling_", "results/2026-11-22-inkling-function.jsonl (primary) + results/2026-11-22-inkling-retry-function.jsonl (retry ladder)"),
    ("agy_", "results/2026-11-25-agy-function.jsonl + results/2026-11-26-neon-function.jsonl + results/2026-11-26-gemini-r3-function.jsonl + results/2026-11-26-agy-hard-function.jsonl + results/2026-12-02-neon-hard-function.jsonl + results/2026-11-25-agy-quota.json, results/2026-11-26-agy-quota.json, results/2026-11-26-agy-quota-r3.json and results/2026-12-02-agy-quota-astra-neon.json (/usage readings); references: results/2026-10-22b-function.jsonl"),
    ("deadline_", "results/2026-12-14-astra63-deadline-function.jsonl + repeat 1 in results/2026-10-22b-function.jsonl, results/2026-12-12-astra63-function.jsonl and results/2026-12-12-astra63-std-function.jsonl"),
    ("astra_neon_", "results/2026-12-02-astra-function.jsonl (Astra low, high) + results/2026-10-22b-function.jsonl (astra-medium-fast) + Neon rows as agy_ + results/2026-12-02-agy-quota-astra-neon.json; PLAN.md deviation 34"),
    ("ergo_", "results/2026-12-02-ergo-function.jsonl + results/2026-12-02-ergo-hard-function.jsonl + reruns/2026-12-03/ergo-caprerun-function.jsonl; comparisons: main ladder and L7 rows, terra61-low L7 from results/2026-11-02-terra-followup-function.jsonl"),
    ("gpt62_", "results/2026-12-02-codex62-function.jsonl + results/2026-12-02-codex62-hard-function.jsonl + results/2026-12-02-codex62-quota.json; references: results/2026-10-22b-function.jsonl"),
    ("hetzner_gateway_", "results/2026-11-01-hetzner-notes.json (operator observation; first-attempt rows not cached)"),
    ("hetzner_", "results/2026-11-01-hetzner-function.jsonl + results/2026-11-01-hetzner-notes.json; main-grid comparisons: results/2026-10-22b-function.jsonl"),
    ("devin_", "results/2026-10-28-devin-function.jsonl + results/2026-11-25-devin-flash-function.jsonl"),
    ("spend_", "every call row under results/ and reruns/ (analysis.dataset.spend_ledger); the review-pass figure from PLAN.md deviation 38"),
    ("review_track", "reruns/2026-12-03/review-ergo.jsonl + reruns/2026-12-03/review-inkling.jsonl"), ("p06_ref_note", "bench/problems/p06_calc.py (ref) and the two review files"),
    ("winner_pool", "rows of sets main ladder, L7 set and repo tasks (analysis.dataset.pick_pool)"), ("winner_not_eligible", "rows of sets main ladder, partial ladder, L7 set and repo tasks"),
    ("versions_later", "cli and cli_version of every graded row"), ("prices_read", "results/prices.json"), ("fm_", "rows main/*-fast and their default-tier twins (results/2026-10-22b-function.jsonl)"),
    ("ff_", "rows main/*-fast and their default-tier twins (results/2026-10-22b-function.jsonl)"),
    ("l7_", "rows set L7 set (results/2026-10-22b-function.jsonl, phase hard)"), ("x_", "rows main/* exploratory configs (results/2026-10-22b-function.jsonl)"),
)
FACT_DEFAULT_SOURCE = "rows set main ladder (results/2026-10-22b-function.jsonl and later function files)"
FACT_UNITS = ((r"^\$[\d.,]+[kM]?$", "usd"), (r"^[\d.,]+%$", "percent"), (r"^\d+/\d+$", "k/n"), (r"^[\d.,]+×$", "ratio"),
              (r"^[\d.,]+ ?s$", "seconds"), (r"^[\d.,]+k?$", "count"))


def fact_object(key, display, constants):
    unit = "list" if isinstance(display, list) else next((u for pat, u in FACT_UNITS if re.match(pat, display)), "text")
    if key == "hb_repeat_cap_lines":
        return {"value": 2, "unit": "count", "display": display, "source": "c6528128a7a66fdc0ecd4031a9228ce8b53f5a98"}
    value = display
    if unit in ("usd", "percent", "ratio", "seconds", "count"):
        num = re.sub(r"[^\d.]", "", display.replace(",", ""))
        mult = 1000 if display.endswith("k") else 1_000_000 if display.endswith("M") else 1
        try: value = float(num) * mult if "." in num else int(num) * mult
        except ValueError: pass
    src = next((s for pre, s in FACT_SOURCES if key.startswith(pre)), FACT_DEFAULT_SOURCE)
    if key.startswith("d_") and key[2:] in constants: src = constants[key[2:]]["source"]
    return {"value": value, "unit": unit, "display": display, "source": src}


def read():
    """The dataset as the renderers use it: facts reduced to their display strings (the file keeps value, unit and source)."""
    ds = json.load(open(PATH))
    ds["facts"] = {k: v["display"] for k, v in ds["facts"].items()}
    return ds


def text(ds):
    """results/dataset.json: facts are written as {value, unit, display, source} objects."""
    out = dict(ds, facts={k: fact_object(k, v, ds.get("design", {}).get("constants", {})) for k, v in ds["facts"].items()})
    return json.dumps(out, indent=1, ensure_ascii=False) + "\n"


def main():
    summary, tables, manifest = summarize.build()
    ds = build(summary); open(PATH, "w").write(text(ds))
    open(os.path.join(RES, "report", "tables.md"), "w").write(tables)
    json.dump(manifest, open(os.path.join(RES, "manifest.json"), "w"), indent=1)
    open(os.path.join(RES, "report", "luna_rescue.md"), "w").write(luna_rescue.table(luna_rescue.arms()) + "\n")
    print(f"dataset: {len(ds['rows'])} rows, {len(keys(ds))} configs -> results/dataset.json")


if __name__ == "__main__":
    main()
