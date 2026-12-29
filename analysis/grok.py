"""Same-problem Grok comparisons, kept separate from the full-ladder results.

Comparison measurements use main + exploratory rows only. Ladder profiles use
the canonical main-ladder rows, including reused calls, and stop at the first miss.
"""
import math
import statistics
from collections import defaultdict

from analysis import configs, summarize


def profile(by_rung):
    """Return the last consecutively perfect rung and the first rung with a miss.

    A missing rung, or a rung with no finished calls, censors the ladder at the last cleared rung."""
    cleared = 0
    for rung, (passed, n) in sorted(by_rung.items(), key=lambda item: int(item[0][1:])):
        level = int(rung[1:])
        if level != cleared + 1 or not n:
            return cleared, None
        if passed < n:
            return cleared, level
        cleared = level
    return cleared, None


def measurements(rows):
    finished = [r for r in rows if not summarize.not_measured(r)]
    passed = sum(r["passed"] for r in finished)
    cuts = summarize.cut_fields((why for r in rows if (why := summarize.not_measured(r))),
                                sum(r["passed"] for r in rows), list(map(summarize.cost, rows)),
                                [r["problem"] for r in rows if summarize.not_measured(r)])
    return {**cuts, "passes": passed, "n": len(finished), "pass_rate": passed / len(finished) if finished else 0.0,
            "median_s": statistics.median(r["wall_s"] for r in rows) if rows else 0.0,
            "usd_per_pass": summarize.usd(map(summarize.cost, finished), passed, digits=None)}


def build(ds, summary, key="grok", first=False):
    """Persist source scope, measurements, profiles and every compatible equivalent.

    key picks the lane block of the summary. first=True rebuilds the 2026-10-26 run as it was: only its own Grok rows, and only the
    lanes that existed then (Terra came later)."""
    lane = summary.get(key, {})
    if not lane:
        return {}
    problems = sorted({p for v in lane.values() for p in v["by_problem"]})
    grouped = defaultdict(list)
    for r in summarize.function_rows():
        if r.get("phase") not in ("main", "exploratory"):
            continue
        problem = r.get("problem")
        if not isinstance(problem, str):
            raise SystemExit(f"grok: malformed row: problem must be a string, got {problem!r}")
        if problem not in problems:
            continue
        config = r.get("config")
        if not isinstance(config, str) or not config:
            raise SystemExit(f"grok: malformed row: config must be a non-empty string, got {config!r}")
        if config in configs.DEVIN_CONFIGS + configs.DEVIN_FLASH + configs.AGY_CONFIGS + configs.RAW_API_CONFIGS + configs.CODEX62_CONFIGS:  # Devin and Gemini: free-tier lanes with no $; Ergo: raw API, HTTP latency; GPT-6.2: separate section (not an equivalent for Grok)
            continue
        grok_row = config in configs.GROK_CONFIGS
        if first and (config.startswith("terra") or (grok_row and r.get("_file", configs.FIRST_GROK_FILE) != configs.FIRST_GROK_FILE)):
            continue
        if not isinstance(r.get("repeat"), int) or isinstance(r.get("repeat"), bool):
            raise SystemExit(f"grok: malformed row for {config}: repeat must be an integer")
        if not isinstance(r.get("rung"), int) or isinstance(r.get("rung"), bool):
            raise SystemExit(f"grok: malformed row for {config}: rung must be an integer")
        if r["repeat"] > 5:
            continue
        grouped[config].append(r)
    metrics = {c: measurements(rr) for c, rr in grouped.items()}
    ladder = {r["config"]: r for r in ds["rows"] if r["source"] == "main" and r["set"] == "main ladder"}
    profiles = {c: profile(r["by_rung"]) for c, r in ladder.items()}
    covered = lambda o: {r["problem"] for r in grouped[o]} == set(problems)
    lanes = sorted(o for o in ladder if o in metrics and o not in lane and covered(o))
    partial_lanes = sorted(o for o in ladder if o in metrics and o not in lane and not covered(o))
    matches = {}
    for c in lane:
        p = profile({g: (v["passed"], v["n"]) for g, v in lane[c]["by_rung"].items()})
        profiles[c] = p
        # An unmissed partial ladder is censored: later success or failure is unknown.
        matches[c] = [other for other in lanes
                      if (profiles[other] == p if p[1] is not None else profiles[other][0] >= p[0])]
    scoped = {}
    for c in lane:  # a Grok config that covers fewer problems is compared with the others on its own problems
        own = sorted(lane[c]["by_problem"])
        if own != problems:
            scoped[c] = {k: measurements(sub) for k, rr in grouped.items() if (sub := [r for r in rr if r["problem"] in own])}
    return {"problems": problems, "phases": ["main", "exploratory"], "metrics": metrics, "scoped": scoped,
            "lanes": lanes, "partial_lanes": partial_lanes,
            "profiles": profiles, "matches": matches,
            "repeat_counts": {c: {g: {p: len({r["repeat"] for r in rr if r["problem"] == p})
                                      for p in sorted({r["problem"] for r in rr if r["rung"] == g})}
                                  for g in sorted({r["rung"] for r in rr})}
                              for c, rr in grouped.items() if c in lane or c == "haiku-low"},
            "by_problem": {c: {p: [sum(r["passed"] for r in rr if r["problem"] == p and not summarize.not_measured(r)),
                                    sum(r["problem"] == p and not summarize.not_measured(r) for r in rr)] for p in problems}
                           for c, rr in grouped.items() if c in lane}}


def prose(comparison, lane):
    """The operator's wording, with numeric claims derived or verified from rows."""
    m = comparison["metrics"]
    if not lane or "grok47-high" not in m:
        return [], ""
    existing = {c: m[c] for c in comparison.get("lanes", [c for c in m if c not in lane])}
    high = m["grok47-high"]
    prices = [m[c]["usd_per_pass"] for c in lane if m[c]["usd_per_pass"] is not None]
    perfect = [v["median_s"] for v in existing.values() if v["n"] and v["passes"] == v["n"]]
    cheap = [v["usd_per_pass"] for c, v in existing.items() if c.startswith(("haiku", "luna"))
             and v["usd_per_pass"] is not None]
    ceiling = (math.floor(max(cheap) * 1000) + 1) / 1000 if cheap else None
    words = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four"}
    stopped = [c for c in lane if comparison["profiles"][c][1] is not None]
    first = ("In the first run (p01–p06 only), Grok was accurate but slow and mid-priced. "
             f"grok47-high passed {high['passes']} of {high['n']} but took {high['median_s']:.0f} s per call at the median.")
    if perfect:
        first += f" Every existing lane at 100% finished in {min(perfect):.1f} to {max(perfect):.1f} s."
    summary = [first]
    if stopped:
        misses = {lane[c]["by_rung"][f'L{comparison["profiles"][c][1]}']["n"] -
                  lane[c]["by_rung"][f'L{comparison["profiles"][c][1]}']["passed"] for c in stopped}
        rung_cells = {(comparison["profiles"][c][1], lane[c]["by_rung"][f'L{comparison["profiles"][c][1]}']["passed"],
                       lane[c]["by_rung"][f'L{comparison["profiles"][c][1]}']["n"]) for c in stopped}
        if len(misses) == len(rung_cells) == 1:
            rung, k, n = next(iter(rung_cells))
            names = ", ".join(stopped[:-1]) + " and " + stopped[-1] if len(stopped) > 1 else stopped[0]
            count = words.get(len(stopped), str(len(stopped)))
            missed = next(iter(misses))
            summary.append(f"In this first run, {names} each missed {words.get(missed, str(missed))} call at L{rung} ({k}/{n}), "
                           f"so the pre-registered stop rule fired for all {count}; the full run above supersedes it.")
    if prices:
        dear = {configs.family(c) for c, v in existing.items() if v["usd_per_pass"] is not None and v["usd_per_pass"] >= min(prices)}
        parts = [f"In this first run, cost per pass was ${min(prices):.3f} to ${max(prices):.3f}. "]
        if cheap:
            parts.append(f"Claude haiku and the Codex luna lanes are under ${ceiling:.3f}. ")
        parts.append("Only the Codex astra lanes cost as much." if dear == {"Codex"} and
                     all(c.startswith("astra") for c, v in existing.items()
                         if v["usd_per_pass"] is not None and v["usd_per_pass"] >= min(prices))
                     else "The comparison table shows the existing lanes' prices.")
        summary.append("".join(parts))
    pairs = [(c, e) for c, equivalents in comparison["matches"].items() for e in equivalents]
    wins = lambda key, lower: [(c, e) for c, e in pairs if m[c][key] is not None and m[e][key] is not None
                              and (m[c][key] < m[e][key] if lower else m[c][key] > m[e][key])]
    time, rate = wins("median_s", True), wins("pass_rate", False)
    # Keep the function pass-rate conclusion, but include every measured cost/time
    # edge on both tracks, rather than implying the repo speed edge does not exist.
    cost_edges, time_edges = edge_prose(comparison, repository_comparison())
    verdict = (cost_edges or ["No cost edge in these comparisons."]) + time_edges
    if rate:
        verdict += [f"{configs.display(c)} has a higher function pass rate than {configs.display(e)}." for c, e in rate]
    else:
        verdict.append("No Grok config beats a comparable function lane on pass rate.")
    if not time:
        verdict.append("No Grok config beats a comparable function lane on time.")
    verdict.append("Codex dollars are list-price proxies.")
    return summary, "\n".join("- " + v for v in verdict)


def reach_note(comparison, lane):
    """Describe the documented repeat reduction with counts from the retained rows."""
    repeats = comparison["repeat_counts"]
    counts = [n for c in lane for rung in repeats[c].values() for n in rung.values()]
    misses = sorted({p for c in lane for p, (passed, attempts) in comparison["by_problem"].get(c, {}).items()
                     if passed < attempts})
    miss_note = f" The function misses were on {', '.join(misses)}." if misses else ""
    if not counts:
        return "No repeat counts retained." + miss_note
    original, shortened = max(counts), min(counts)
    totals = ", ".join(map(str, sorted({comparison["metrics"][c]["n"] for c in lane})))
    baseline = [n for rung in repeats.get("haiku-low", {}).values() for n in rung.values()]
    earlier = (f"the earlier full-coverage lanes have {sum(baseline)} = {len(baseline)} problems × {baseline[0]} repeats"
               if baseline and len(set(baseline)) == 1 else "the earlier full-coverage lanes are not in this comparison")
    if original == shortened:
        return f"Totals ({totals}) use {original} repeats per problem; {earlier}; read the rung reached, not the total." + miss_note
    changed = min(int(g) for c in lane for g, rung in repeats[c].items() if min(rung.values()) < original)
    return (f"Totals differ ({totals}) because the run was shortened from {original} to {shortened} repeats "
            f"partway through L{changed} and extra repeats already run were kept; {earlier}; "
            "read the rung reached, not the total." + miss_note)


def closest_lanes(metrics, config, candidates):
    """Choose one lane per family by pass-rate distance, then time, then price."""
    current = metrics[config]
    pass_rate = lambda v: v["pass_rate"] if "pass_rate" in v else v["passes"] / v["n"] if v["n"] else 0.0
    def distance(other):
        value = metrics[other]
        price = (abs(current["usd_per_pass"] - value["usd_per_pass"])
                 if current["usd_per_pass"] is not None and value["usd_per_pass"] is not None else math.inf)
        return (abs(pass_rate(current) - pass_rate(value)),
                abs((current.get("median_s") or 0) - (value.get("median_s") or 0)), price, other)
    return [min(lanes, key=distance) for family in ("Claude", "Codex")
            if (lanes := [c for c in candidates if configs.family(c) == family])]


SELECTION_NOTE = ("Each family shows the lane with the closest pass rate. "
                  "Ties use the closest median time, then cost per pass.")


def multiple(values):
    values = list(values)
    if not values:
        return "unavailable"
    low, high = min(values), max(values)
    return f"{low:.1f}×" if round(low, 1) == round(high, 1) else f"{low:.1f}–{high:.1f}×"


def comparison_text(times, prices):
    return f"Grok takes {multiple(times)} as long and costs {multiple(prices) if prices else 'unavailable'} as much per pass."


def ratio(metrics, config, other, key, digits=1):
    a, b = metrics[config][key], metrics[other][key]
    return "–" if a is None or not b else f"{a / b:.{digits}f}×"


def spec(head, rows):
    return {"head": head, "rows": rows}


def perfect_ranges(metrics, current, candidates):
    """The spread over every 100% lane in each comparison family, one sentence per family."""
    ranges = []
    for family in ("Claude", "Codex"):
        perfect = [c for c in candidates if configs.family(c) == family
                   and metrics[c]["n"] and metrics[c]["passes"] == metrics[c]["n"]]
        if not perfect:
            continue
        times = [metrics[c]["median_s"] / metrics[e]["median_s"] for c in current for e in perfect
                 if metrics[e]["median_s"]]
        prices = [metrics[c]["usd_per_pass"] / metrics[e]["usd_per_pass"] for c in current for e in perfect
                  if metrics[c]["usd_per_pass"] is not None and metrics[e]["usd_per_pass"]]
        time = multiple(times) if times else "unavailable"
        cost = multiple(prices) if prices else "unavailable"
        ranges.append(f"Across all {family} 100% lanes, Grok takes {time} as long and costs {cost} as much per pass.")
    return ranges


def edge_prose(comparison, repository):
    """Scan all function matches and repo pairs, independently of compact selection."""
    tracks = [("functions", comparison["metrics"], comparison["matches"])]
    if repository:
        others = sorted(set(repository["metrics"]) - set(repository["grok"]))
        tracks.append(("repo tasks", repository["metrics"], {c: others for c in repository["grok"]}))
    costs, times = [], []
    for track, metrics, matches in tracks:
        for c, candidates in matches.items():
            for other in candidates:
                a, b = metrics[c], metrics[other]
                name = configs.display(other)
                if other in summarize.FAST_CONFIGS:
                    name += f" (fast mode, {summarize.fast_mult({'config': other}):g}× list price)"
                elif other == "astra-medium":
                    name = "plain " + name
                time = a["median_s"] / b["median_s"] if b["median_s"] else None
                if a["usd_per_pass"] is not None and b["usd_per_pass"]:
                    cost = a["usd_per_pass"] / b["usd_per_pass"]
                    if cost < 1:
                        slower = f" while {time:.1f}× slower" if track == "repo tasks" and time is not None and time > 1 else ""
                        costs.append(f"{configs.display(c)} is cheaper per pass than {name} on {track} ({cost:.2f}×){slower}.")
                if time is not None and time < 1:
                    times.append(f"{configs.display(c)} takes {time:.2f}× as long as {configs.display(other)} on {track}.")
    return costs, times


def grouped(lines):
    """Split a flat list into [label, bullet, bullet...] runs, one per bold label."""
    runs = []
    for line in lines:
        if line.startswith("**"): runs.append([line])
        else: runs[-1].append(line)
    return runs


def mark(m):
    """The one repo-task marker: task complete first (the headline rule), our hidden suite alone in brackets."""
    return f"{m['passes']}/{m['n']} complete ({m['hidden']}/{m['n']} hidden)"


def at_a_glance(comparison, lane, repository):
    """Short visible bullets, then every range in a collapsed list. All numbers come from the same measurements as the tables."""
    m, profiles = comparison["metrics"], comparison["profiles"]
    bullets, ranges = [], []  # ranges: a bold label paragraph, then its bullets
    by_reach = defaultdict(list)
    for c in lane:
        by_reach[tuple(profiles[c])].append(c)
    slower, compared = True, False
    for (cleared, miss), group in by_reach.items():
        shown = [configs.display(c) for c in group]
        reach = f"cleared L1–L{cleared}" if cleared > 1 else "cleared L1" if cleared == 1 else "did not clear L1"
        bullets.append(f"{joined(shown)} {reach}. " +
                       ("It was not run further." if miss is None else f"{'Each' if len(group) > 1 else 'It'} first missed at L{miss}."))
        choices = tuple(closest_lanes(m, group[0], comparison["matches"][group[0]]))
        heading = f"cleared through L{cleared}" if cleared else "did not clear L1"
        ranges.append(f"**{joined(shown)} ({heading})**")
        core = [c for c in group if c not in configs.GROK_PARTIAL] or group  # grok47-medium (p01-p06 only) is not a like-for-like member of a range
        left_out = [configs.display(c) for c in group if c not in core]
        scope = f" {joined(left_out)} (p01–p06 only) is left out of this range." if left_out else ""
        for other in choices:
            times = [m[c]["median_s"] / m[other]["median_s"] for c in core if m[other]["median_s"]]
            prices = [m[c]["usd_per_pass"] / m[other]["usd_per_pass"] for c in core
                      if m[c]["usd_per_pass"] is not None and m[other]["usd_per_pass"]]
            compared = compared or bool(times)
            slower &= bool(times) and min(times) > 1 and bool(prices) and min(prices) > 1
            ranges.append(f"- Against {configs.family(other)} {configs.display(other)}, {comparison_text(times, prices)}{scope}")
        ranges += ["- " + sentence + scope for sentence in
                   perfect_ranges(m, core, comparison.get("lanes", [c for c in m if c not in lane]))]
    if slower and compared:
        bullets.append("Against the closest lanes, Grok is slower and costs more per pass. The tables below give the multiples.")
    if repository:
        rm = repository["metrics"]
        bullets.append("Repo tasks: " + " ".join(
            f"{configs.display(c)} {mark(rm[c])} at {rm[c]['median_s']:.1f} s median." for c in repository["grok"]))
        bullets.append("The repo sample is small and ran on a shared host.")
        for c in repository["grok"]:
            ranges += [f"**{configs.display(c)} on repo tasks**"] + ["- " + sentence for sentence in
                       perfect_ranges(rm, [c], sorted(set(rm) - set(repository["grok"])))]
        perfect = [c for c in repository["grok"] if rm[c]["passes"] == rm[c]["n"]]
        bullets.append("Our routing keeps Claude Haiku as the first fallback when Codex is out. " +
                       ("These runs show Grok is usable after that on small repo tasks." if perfect else
                        "These runs show Grok was less reliable on small repo tasks."))
    return ("### Key numbers\n\n" + "\n".join("- " + b for b in bullets) +
            "\n\n<details><summary>Ranges across every lane</summary>\n\n" + "\n\n".join(
                "\n".join(g) for g in grouped(ranges)) + "\n\n</details>")


def tables(comparison, lane, money):
    m, profiles = comparison["metrics"], comparison["profiles"]
    reach = []
    equivalent = []
    closest = []
    rungs = sorted({g for v in lane.values() for g in v["by_rung"]}, key=lambda g: int(g[1:]))
    for c, v in lane.items():
        selected = closest_lanes(m, c, comparison["matches"][c])
        cleared, miss = profiles[c]
        reach.append([c, f"L{cleared}" + (" (not run further)" if miss is None else ""),
                      *[f'{v["by_rung"][g]["passed"]}/{v["by_rung"][g]["n"]}'
                        if g in v["by_rung"] and v["by_rung"][g]["n"] else "–" for g in rungs],
                      f'{m[c]["passes"]}/{m[c]["n"]}', f'{m[c]["median_s"]:.1f}', money(m[c]["usd_per_pass"]),
                      f'{len(v["by_problem"])} problems', money(v["usd_total"])])
        for e in comparison["matches"][c]:
            other = m[e]
            ec, em = profiles[e]
            equivalent.append([c, configs.family(e), configs.display(e), f"L{ec}", f"L{em}" if em else "none",
                               f'{other["passes"]}/{other["n"]}', f'{other["median_s"]:.1f}', money(other["usd_per_pass"]),
                               ratio(m, c, e, "median_s"), ratio(m, c, e, "usd_per_pass")])
            if e in selected:
                closest.append([c, configs.family(e), configs.display(e),
                                ratio(m, c, e, "median_s"), ratio(m, c, e, "usd_per_pass")])
        if not comparison["matches"][c]:
            equivalent.append([c, "–", "no matching profile"] + ["–"] * 7)
    return {"grok_at_glance": at_a_glance(comparison, lane, repository_comparison()),
            "grok_repository": repository_section(money),
            "grok_selection_note": SELECTION_NOTE,
            "grok_reach": spec(["config", "cleared through", *rungs, "passes", "median s", "$ per pass", "coverage", "total $"], reach),
            "grok_equivalent": spec(["Grok config", "family", "closest lane", "Grok time / lane", "Grok cost / lane"], closest),
            "grok_equivalent_all": spec(["Grok config", "family", "comparable lane", "cleared through", "first miss",
                                     "same-problem passes", "median s", "$ per pass", "Grok time / lane", "Grok cost / lane"], equivalent)}


def joined(items):
    items = list(items)
    if not items:
        return "no rung"
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def full_run(comparison, lane):
    """Grok configs that ran every problem of the comparison, best pass rate first."""
    m = comparison["metrics"]
    return sorted((c for c in lane if sorted(lane[c]["by_problem"]) == comparison["problems"]), key=lambda c: (-m[c]["pass_rate"], c))


def stats_text(entry, money):
    return f'{entry["passes"]}/{entry["n"]}, {entry["median_s"]:.1f} s, {money(entry["usd_per_pass"])} per pass'


def full_lead(comparison, lane, money):
    """The latest Grok result in short sentences: where it got to, its closest lanes, and whether it is better at anything.
    Every number is read from the measurements."""
    m, cands = comparison["metrics"], comparison["lanes"]
    full = full_run(comparison, lane)
    if not full:
        return "", ""
    rungs = sorted({g for c in full for g in lane[c]["by_rung"]}, key=lambda g: int(g[1:]))
    if not rungs:
        return "", ""
    missed = {c: [g for g in rungs
                  if (cell := lane[c]["by_rung"].get(g)) and cell["n"] and cell["passed"] < cell["n"]] for c in full}
    clean = [g for g in rungs if all((cell := lane[c]["by_rung"].get(g)) and cell["n"] and cell["passed"] == cell["n"]
                                     for c in full)]
    count = {6: "six"}.get(len(rungs), str(len(rungs)))
    contiguous = [int(g[1:]) for g in rungs] == list(range(int(rungs[0][1:]), int(rungs[-1][1:]) + 1))
    span = f"{rungs[0]}–{rungs[-1]}" if contiguous else joined(rungs)
    every_missed = all(missed[c] for c in full)
    first = [f"Grok got through all {count} rungs, {span}." + (" Every config missed somewhere." if every_missed else "")]
    def result(c):
        if m[c].get("not_measured"):
            return (f"{c} passed {pass_text(m[c])}."
                    + (f" Its finished misses were at {joined(missed[c])}." if missed[c] else " It had no finished miss."))
        if missed[c]:
            return f"{c} passed {m[c]['passes']}/{m[c]['n']} and missed at {joined(missed[c])}."
        unmeasured = [g for g in rungs if not ((cell := lane[c]["by_rung"].get(g)) and cell["n"])]
        return (f"{c} passed {m[c]['passes']}/{m[c]['n']} with no finished miss; {joined(unmeasured)} not measured."
                if unmeasured else f"{c} passed {m[c]['passes']}/{m[c]['n']} with no miss.")
    first += [result(c) for c in full]
    if clean:
        first.append(f"{joined(clean)} {'was' if len(clean) == 1 else 'were'} clean for all {count_word(len(full))}.")
    best = full[0]  # highest observed finished-call rate, for descriptive comparisons only
    near = closest_lanes(m, best, cands)
    second = []
    if near:
        second.append(f"For {best}, the closest lane by pass rate in each family is "
                      + joined([f"{configs.family(o)} {configs.display(o)} ({stats_text(m[o], money)})" for o in near]) + ".")
    else:
        second.append(f"For {best}, there are no comparable lanes.")
    second.append(f"{best} itself: {pass_text(m[best])}, {m[best]['median_s']:.1f} s, {money(m[best]['usd_per_pass'])} per pass.")
    rows = [(c, o) for c in full for o in closest_lanes(m, c, cands)]
    if rows:
        times = [m[c]["median_s"] / m[o]["median_s"] for c, o in rows if m[o]["median_s"]]
        prices = [m[c]["usd_per_pass"] / m[o]["usd_per_pass"] for c, o in rows
                  if m[c]["usd_per_pass"] is not None and m[o]["usd_per_pass"]]
        if times:
            second.append(f"Against the closest lane of each full-run Grok config ({joined(full)}), {comparison_text(times, prices)}")
    full = [c for c in full if not m[c].get("not_measured")]
    cost = lambda e: m[e]["usd_per_pass"]
    rate = lambda e: m[e]["pass_rate"]
    beaten = {c: [o for o in cands if rate(o) > rate(c) and m[o]["median_s"] < m[c]["median_s"]
                  and cost(o) is not None and cost(c) is not None and cost(o) < cost(c)] for c in full}
    third = []
    if not cands:
        third.append("No comparable lanes.")
    elif full and all(beaten.values()):
        third.append("Excluding the wall-limited row, every full-run Grok config is beaten on pass rate, speed and cost at once: "
                     + " ".join(f"{c} by {len(beaten[c])} lanes (for example {configs.display(min(beaten[c], key=lambda o: (-rate(o), cost(o))))}, "
                                f"{stats_text(m[min(beaten[c], key=lambda o: (-rate(o), cost(o)))], money)})." for c in full))
    elif not full:
        third.append("Not on these problems. Some lanes beat a Grok config on only some of pass rate, speed and cost.")
    else:
        edge = sorted({(c, o) for c in full for o in cands if rate(c) >= rate(o) and cost(c) is not None and cost(o) is not None and cost(c) < cost(o)})
        third.append("Only in narrow cases: " + "; ".join(f"{c} passes at least as much as {configs.display(o)} and costs less per pass" for c, o in edge) + "." if edge
                     else "Not on these problems. Some lanes beat a Grok config on only some of pass rate, speed and cost.")
    more = sorted({o for c in full for o in cands if rate(c) > rate(o)})
    if more:
        dearer = all(cost(o) is not None and cost(c) is not None and m[o]["median_s"] < m[c]["median_s"] and cost(o) < cost(c)
                     for c in full for o in cands if rate(c) > rate(o))
        third.append(f"Grok passes more than {joined(map(configs.display, more))}." +
                     (" Every one of those lanes is faster and cheaper per pass." if dearer else ""))
    cheaper = sorted({o for c in full for o in cands if cost(c) is not None and cost(o) is not None and cost(c) < cost(o)})
    if cheaper:
        pricey = all(rate(o) > rate(c) for c in full for o in cands if cost(c) is not None and cost(o) is not None and cost(c) < cost(o))
        third.append(f"Grok costs less per pass than only {joined(map(configs.display, cheaper))}." +
                     (" Each of those passes more than the Grok config that undercuts it." if pricey else ""))
    faster = sorted({o for c in full for o in cands if m[c]["median_s"] < m[o]["median_s"]})
    third.append(f"Grok is faster than {joined(map(configs.display, faster))}." if faster else "Grok is faster than no lane.")
    return "\n\n".join(" ".join(p) for p in (first, second)), " ".join(third)


def count_word(n):
    return {2: "two", 3: "three", 4: "four"}.get(n, str(n))


def pass_text(v):
    return summarize.finished_text(v, f"{v['passes']}/{v['n']}")


def full_tables(comparison, lane, money):
    m, cands = comparison["metrics"], comparison["lanes"]
    full = full_run(comparison, lane)
    rungs = sorted({g for v in lane.values() for g in v["by_rung"]}, key=lambda g: int(g[1:]))
    def rung(c, g, v):
        if g not in v["by_rung"]: return "–"
        k, n = (v["by_rung"][g][key] for key in ("passed", "n"))
        cut = sum(comparison["repeat_counts"][c][int(g[1:])].values()) - n
        why = joined(sorted(m[c].get("not_measured_reasons", {}))) or "wall limit"
        return (f"{k}/{n}" if n else "–") + (f"; {cut} at {why}, not measured" if cut else "")
    reach = [[c, *[rung(c, g, v) for g in rungs],
              pass_text(m[c]), f'{m[c]["median_s"]:.1f}', money(m[c]["usd_per_pass"]), f'{len(v["by_problem"])} problems', money(v["usd_total"])]
             for c, v in sorted(lane.items(), key=lambda item: (item[0] not in full, full.index(item[0]) if item[0] in full else 0))]
    closest, every = [], []
    for c in full:
        for o in closest_lanes(m, c, cands):
            closest.append([c, configs.family(o), configs.display(o), f'{m[o]["passes"]}/{m[o]["n"]}', f'{m[o]["median_s"]:.1f}',
                            money(m[o]["usd_per_pass"]), ratio(m, c, o, "median_s"), ratio(m, c, o, "usd_per_pass")])
    for c in sorted(full + cands, key=lambda c: (-m[c]["pass_rate"], m[c]["median_s"], c)):
        every.append([configs.display(c), "Grok" if c in lane else configs.family(c), pass_text(m[c]),
                      f'{m[c]["median_s"]:.1f}', money(m[c]["usd_per_pass"])])
    return {"grok_full_reach": spec(["config", *rungs, "passes", "median s", "$ per pass", "coverage", "total $"], reach),
            "grok_full_closest": spec(["Grok config", "family", "closest lane", "its passes", "its median s", "its $ per pass", "Grok time / lane", "Grok cost / lane"], closest),
            "grok_full_lanes": spec(["config", "family", "passes", "median s", "$ per pass"], every)}


def full_note(comparison, lane, rows):
    """Scope of the full-spectrum run: repeats, what grok47-medium did, calls killed at the time limit, and where the first run sits."""
    full = full_run(comparison, lane)
    problems = comparison["problems"]
    repeats = sorted({n for c in full for rung in comparison["repeat_counts"][c].values() for n in rung.values()})
    grok = [r for r in rows if r["config"] in lane and r.get("problem") in problems
            and r.get("phase") in ("main", "exploratory") and r["repeat"] <= 5]
    carried = sum(r.get("_file") == configs.FIRST_GROK_FILE for r in grok)
    partial = [c for c in lane if c not in full]
    killed = sorted((r["config"], r["problem"], r["repeat"]) for r in grok if summarize.not_measured(r) == "wall limit")
    capped = sorted((r["config"], r["problem"], r["repeat"]) for r in grok
                    if (why := summarize.not_measured(r)) and why != "wall limit")
    repeat_numbers = sorted({r["repeat"] for r in rows if r["config"] in full
                             and r.get("problem") in problems
                             and r.get("phase") in ("main", "exploratory") and r["repeat"] <= 5})
    repeat_span = (f"{repeat_numbers[0]}–{repeat_numbers[-1]}"
                   if repeat_numbers and repeat_numbers == list(range(repeat_numbers[0], repeat_numbers[-1] + 1))
                   else joined(map(str, repeat_numbers)) if repeat_numbers else "")
    phase_note = f"main + exploratory phases, repeats {repeat_span}" if repeat_span else "main + exploratory phases"
    parts = [(f"Each full-run config ran {len(problems)} problems × {joined(map(str, repeats))} repeats ({phase_note}). " if full else "")
             + f"{carried} of the {len(grok)} Grok calls come from the first run."]
    if partial:
        sub = sorted(lane[partial[0]]["by_problem"])
        if sub:
            parts.append(f"{joined(partial)} ran {sub[0][:3]}–{sub[-1][:3]} only; it was not extended, so it is not in the closest-lane comparison.")
    if killed:
        parts.append(f"{len(killed)} call hit the harness wall limit and was not measured: "
                     + joined([f"{c} on {p[:3]} repeat {r}" for c, p, r in killed])
                     + ". The killed call returned no bill. Medians include all calls.")
    if capped:
        parts.append(f"{len(capped)} call was cut and not measured: "
                     + joined([f"{c} on {p[:3]} repeat {r}" for c, p, r in capped]) + ". Medians include all calls.")
    if comparison.get("partial_lanes"):
        parts.append(f"{joined(comparison['partial_lanes'])} did not run every problem in the main and exploratory phases, so they are left out of the comparison.")
    parts.append("CLI-reported cost; list price not used for Grok. Codex dollars use tokens × list price with the fast-mode multiplier. "
                 "Closest lane = nearest pass rate among the full-ladder lanes, then nearest median time, then cost per pass.")
    return " ".join(parts)


def repository_comparison():
    """The Grok repo-task block lives in the dataset (the loader reads the rows); this is the same dict."""
    from analysis import dataset
    return dataset.repository_comparison()


def repository_section(money):
    from analysis import dataset
    data = repository_comparison()
    if not data:
        return ""
    from analysis.report import md_table
    m, grok = data["metrics"], data["grok"]
    others = sorted(set(m) - set(grok))
    metrics = md_table(["config", "task complete (hidden alone in brackets)", "median wall s", "$ per complete task", "median turns"],
                       [[configs.display(c), f'{mark(m[c])}{dataset.audit_mark(m[c]["red_runs"])}', f'{m[c]["median_s"]:.1f}',
                         money(m[c]["usd_per_pass"]), f'{m[c]["median_turns"]:g}' if m[c]["median_turns"] is not None else "–"]
                        for c in grok + others])
    rules = ("Counts use the repo-task marker defined under Method (Repo tasks): complete first, our hidden suite alone in brackets. "
             + dataset.audit_footnote([x for c in grok + others for x in m[c]["red_runs"]]))
    multiples = md_table(["Grok config", "existing lane", "Grok time / lane", "Grok $ per pass / lane"],
                         [[configs.display(c), configs.display(other), ratio(m, c, other, "median_s", 2),
                           ratio(m, c, other, "usd_per_pass", 2)] for c in grok for other in others])
    closest = md_table(["Grok config", "family", "closest lane", "Grok time / lane", "Grok $ per pass / lane"],
                       [[configs.display(c), configs.family(other), configs.display(other),
                         ratio(m, c, other, "median_s", 2), ratio(m, c, other, "usd_per_pass", 2)]
                        for c in grok for other in closest_lanes(m, c, others)])
    best = max(grok, key=lambda c: (m[c]["passes"] / m[c]["n"], -m[c]["median_s"]))
    claude = [c for c in others if configs.family(c) == "Claude"]
    claude_counts = ", ".join(f'{configs.display(c)} {mark(m[c])}' for c in claude)
    claude_time = "–" if not claude else f'{min(m[c]["median_s"] for c in claude):.1f}–{max(m[c]["median_s"] for c in claude):.1f}'
    usable = m[best]["passes"] == m[best]["n"]
    tradeoff = " Claude is faster and cheaper." if claude and all(
        m[c]["median_s"] < m[best]["median_s"] and m[c]["usd_per_pass"] is not None
        and m[best]["usd_per_pass"] is not None and m[c]["usd_per_pass"] < m[best]["usd_per_pass"]
        for c in claude) else ""
    verdict = (f'Grok is {"a usable fallback" if usable else "a less reliable fallback"} for these small repo tasks when Codex is out.'
               f'{tradeoff} '
               f'{configs.display(best)} {mark(m[best])} at {m[best]["median_s"]:.1f} s median. '
               f'Today’s Claude fallback lanes ({claude_counts}) took {claude_time} s median.')
    sources = ", ".join(f"`{s}`" for s in data["sources"])
    return ("### Repository tasks\n\n" + verdict + "\n\n" + rules + "\n\n" + closest + "\n\n" + SELECTION_NOTE +
            "\n\n<details><summary>All comparable lanes</summary>\n\n" + multiples +
            "\n\n</details>\n\n<details><summary>Run conditions and measurements</summary>\n\n"
            f'{len(data["tasks"])} tasks ({", ".join(data["tasks"])}); Grok: 2 repeats per task and config, '
            "4 parallel lanes, tools on, no web or subagents, 1,500 s timeout; all 16 runs retained with no performance stop rule. "
            "Existing lanes: 3 repeats per task; clean-home Codex replacements are used where available. "
            "Hidden tests run after the agent exits.\n\n"
            + metrics + "\n\n"
            f'Grok repo-task spend: {money(data["total_usd"])} of that track\'s $15 budget. '
            "Grok and Claude costs are CLI-reported; Codex costs are token-price proxies. "
            "Multiples use median wall time and total cost per passing attempt, respectively. "
            "Turns use each CLI’s convention and are not directly comparable across CLIs. "
            "This is a small exploratory sample on a shared host, not a general repo-work guarantee. "
            f"Sources: {sources}.\n\n</details>")
