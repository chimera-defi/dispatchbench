"""Generated blocks inside two hand-written docs, so their tables cannot go stale. Standard library only; no model calls.

  results/README.md   block `index`: every entry of results/, every row file under results/appendix/ and reruns/, with row counts
  docs/SETUP.md       block `lanes`: every CLI or provider and model that has rows; block `cli`: versions per CLI

`make report` rewrites the blocks (python3 -m analysis.docs_index); `make audit` compares them and fails on a results entry
that has no note in NOTES, or a note whose path is gone. The prose outside the markers stays hand-written.
"""
import argparse, glob, hashlib, json, os, re, stat, sys

from analysis import configs
from analysis.rawindex import cell, read_bytes
from analysis.summarize import ROOT, RES
from bench.fsutil import read_regular

README = os.path.join(RES, "README.md")
SETUP = os.path.join(ROOT, "docs", "SETUP.md")
OLD = "https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/"  # last commit that still had the one-off runners
BEGIN, END = "<!-- generated:{} begin (python3 -m analysis.docs_index; do not edit) -->", "<!-- generated:{} end -->"

RUNNER = "`bench/run.py`"
REPO_RUNNER = "`bench/agentic/run.py`"
# path relative to the repo root -> (what it holds, made by, read by besides its dataset source). No counts here: the columns give them.
NOTES = {
    "results/2026-10-22-pilot-agentic.jsonl": ("Pilot repo task with builder and reviewer pipelines", "pilot runner (not kept)", "report appendix"),
    "results/2026-10-22-pilot.jsonl": ("Pilot function problems", "pilot runner (not kept)", "report appendix"),
    "results/2026-10-22b-agentic.jsonl": ("Repo tasks, first run", REPO_RUNNER, "summarize"),
    "results/2026-10-22b-function.jsonl": ("Function track for the Claude and Codex configs: phases main, exploratory, escalation, fastmode, hard, calibration, warmup", RUNNER, "summarize"),
    "results/2026-10-22b-trim.jsonl": ("Codex harness trim probe", f"[bench/trim_probe.py]({OLD}bench/trim_probe.py)", "summarize"),
    "results/2026-10-25-isolated-agentic.jsonl": ("Clean-home rerun of the Codex repo tasks: the headline repo-task rows (patches in `cache/isolated/agentic_patches/`)", f"[bench/isolated.py]({OLD}bench/isolated.py)", "summarize, dataset"),
    "results/2026-10-26-grok-function.jsonl": ("Grok function track, first staged run", "retired Grok caller (docs/SETUP.md)", "summarize, grok"),
    "results/2026-10-27-grok-agentic.jsonl": ("Grok repo tasks (patches in `cache/agentic_patches/`)", "retired Grok caller", "grok"),
    "results/2026-10-28-devin-function.jsonl": ("Devin swe-1-6-slow on the Free tier, one repeat, no dollars", "retired Devin caller", "summarize"),
    "results/2026-10-28-grok-spectrum-function.jsonl": ("Grok function track, full spectrum", "retired Grok caller", "summarize, grok"),
    "results/2026-10-28-t1-hidden-v2-regrade.jsonl": ("Every stored t1_discount patch regraded against the stricter hidden suite; no model calls", f"[bench/regrade_t1.py]({OLD}bench/regrade_t1.py)", "dataset (facts t1v2_*, table t1_regrade)"),
    "results/2026-10-28-terra-function.jsonl": ("gpt-5.6-terra and gpt-6.1-terra function track at low and high, standard tier (most rows are gpt-6.1-terra)", RUNNER, "summarize"),
    "results/2026-11-01-hetzner-function.jsonl": ("Hetzner gateway streaming calibration, two Qwen configs, one repeat; free experimental tier with no list price", "retired Hetzner caller", "summarize"),
    "results/2026-11-01-hetzner-notes.json": ("Operator-supplied gateway observation and service note; the first non-streaming attempt is not in the cache", "operator run note", "dataset (sourced prose)"),
    "results/2026-11-02-terra-followup-function.jsonl": ("gpt-6.1-terra follow-up at standard tier: L7 repeats and extra p04 repeats (PLAN.md deviation 26)", RUNNER, "terra_priority; summarize takes the terra61 L7 rows into the L7 set, the p04 repeats stay in the appendix"),
    "results/2026-11-02-terra-followup-repo.jsonl": ("gpt-6.1-terra and sol61-high repo tasks, follow-up (PLAN.md deviation 26)", REPO_RUNNER, "terra_priority"),
    "results/2026-11-02-terra-l7-fast-function.jsonl": ("gpt-6.1-terra at priority tier on L7 (PLAN.md deviation 27)", RUNNER, "summarize, terra_priority"),
    "results/2026-11-02-terra-noise-function.jsonl": ("Noise check for the Terra priority comparison (PLAN.md deviation 25); pooled in the Terra noise check only", RUNNER, "terra_priority, dataset (spend)"),
    "results/2026-11-02-terra-priority-function.jsonl": ("gpt-6.1-terra at priority tier, main ladder (PLAN.md deviation 25); these rows are on the page's main ladder", RUNNER, "summarize, terra_priority"),
    "results/2026-11-02-terra-priority-repo.jsonl": ("Repo tasks at priority tier (PLAN.md deviation 25)", REPO_RUNNER, "terra_priority"),
    "results/2026-11-22-inkling-function.jsonl": ("Inkling 2 Mini on a local CPU (llama.cpp), one repeat: the primary Inkling result; latency is not comparable with API lanes", "`results/inkling/runner.py` + `bench/inkling_export.py`", "summarize"),
    "results/2026-11-22-inkling-retry-function.jsonl": ("Inkling 2 Mini retry stages on the tasks cut at the first cap; secondary, not one configuration's score", "`results/inkling/runner.py` + `bench/inkling_export.py`", "summarize"),
    "results/2026-11-25-agy-function.jsonl": ("Antigravity CLI rounds 1 and 2 on the main ladder: Gemini 4 Hydrogen, Neon, Flash, and the Claude and GPT-OSS models agy serves; tokens, no dollars (PLAN.md deviations 29 to 31)", RUNNER + " (`call_agy`) + `bench.grade_all`", "summarize, agy_slice"),
    "results/2026-11-25-agy-quota.json": ("Google AI Pro quota readings and plan price for round 1", "operator readings", "dataset (agy facts), tools/price_speed.py"),
    "results/2026-11-25-devin-flash-function.jsonl": ("Devin swe-2-flash-medium on the Free tier (PLAN.md deviation 28)", "retired Devin caller", "summarize"),
    "results/2026-11-25-inkling-colab-l4-function.jsonl": ("Inkling 2 Mini on a Colab L4 GPU, one repeat; cost estimated from compute units", "`results/inkling/runner_colab_l4.py` + `bench.inkling_export --colab`", "summarize"),
    "results/2026-11-26-agy-hard-function.jsonl": ("Antigravity CLI on L7, round 3 (PLAN.md deviation 32)", RUNNER, "summarize, agy_slice"),
    "results/2026-11-26-agy-quota-r3.json": ("Quota readings for round 3", "operator readings", "dataset (agy facts), tools/price_speed.py"),
    "results/2026-11-26-agy-quota.json": ("Quota readings for round 2", "operator readings", "humans; a record, no code reads it"),
    "results/2026-11-26-gemini-r3-function.jsonl": ("Antigravity CLI round 3 top-ups on the main ladder (PLAN.md deviation 32)", RUNNER, "summarize, agy_slice"),
    "results/2026-11-26-neon-function.jsonl": ("Gemini 4 Neon low and Argon on the main ladder (PLAN.md deviation 31)", RUNNER, "summarize, agy_slice"),
    "results/2026-12-02-agy-quota-astra-neon.json": ("Quota readings for the Astra vs Neon run", "operator readings", "astra_neon, dataset"),
    "results/2026-12-02-astra-function.jsonl": ("gpt-6-astra at low and high, priority tier (PLAN.md deviation 34): side comparison, off the Winner and frontier charts", RUNNER, "astra_neon"),
    "results/2026-12-02-bedrock-open-function.jsonl": ("Five open-weights models on Bedrock, main ladder, one repeat (PLAN.md deviation 37)", RUNNER + " (`call_bedrock`)", "summarize, tools/price_speed.py"),
    "results/2026-12-02-bedrock-open-hard-function.jsonl": ("The same five models on L7", RUNNER + " (`call_bedrock`)", "summarize, tools/price_speed.py"),
    "results/2026-12-02-codex62-function.jsonl": ("GPT-6.2 Sol and Astra at high, xhigh and ultra, priority tier, main ladder (PLAN.md deviation 35)", "`tools/run_codex62.sh`", "summarize, codex62"),
    "results/2026-12-02-codex62-hard-function.jsonl": ("The same six configs on L7", "`tools/run_codex62.sh`", "summarize, codex62"),
    "results/2026-12-12-astra63-function.jsonl": ("GPT-6.3 Astra at medium and high, priority tier, main ladder and L7, 5 repeats (PLAN.md deviation 53)", RUNNER, "summarize"),
    "results/2026-12-14-astra63-deadline-function.jsonl": ("GPT-6.3 Astra with a verbal deadline, one pass per effort plus high on priority (PLAN.md deviation 54)", "`bench/deadline.py` via " + RUNNER, "dataset"),
    "results/2026-12-12-astra63-std-function.jsonl": ("The same two efforts on the standard tier, 1 repeat, for the fast-mode comparison", RUNNER, "summarize"),
    "results/2026-12-02-codex62-quota.json": ("Codex weekly quota readings around the GPT-6.2 run", "`tools/codex_limits.py`", "codex62, dataset, tools/price_speed.py"),
    "results/2026-12-02-ergo-function.jsonl": ("Amazon Ergo-1.0 on Bedrock, main ladder (PLAN.md deviation 33)", RUNNER + " (`call_bedrock`)", "summarize, tools/price_speed.py"),
    "results/2026-12-02-ergo-hard-function.jsonl": ("Ergo-1.0 on L7", RUNNER + " (`call_bedrock`)", "summarize, tools/price_speed.py"),
    "results/2026-12-02-neon-hard-function.jsonl": ("Gemini 4 Neon on L7, round 4", RUNNER, "summarize, agy_slice"),
    "results/2026-12-02-opus-function.jsonl": ("Claude Opus 5.5 at medium (PLAN.md deviation 36): side comparison", RUNNER, "tools/price_speed.py"),
    "results/2026-12-03-subq-function.jsonl": ("SubQ Savant 1.4, all function problems, one pass (PLAN.md deviation 40)", RUNNER + " (`call_subq_stream`)", "summarize, tools/price_speed.py"),
    "results/2026-12-03-subq-probes.jsonl": ("SubQ strengths probes and one Ergo math probe (PLAN.md deviation 41); written up in docs/SUBQ_PROBES.md", "`tools/subq_probes.py`", "dataset (spend only)"),
    "results/agentic_tests.json": ("Transcript metrics kept from the first repo-task runs", "agentic export (removed)", "dataset, rawindex"),
    "results/annotations.json": ("Hand notes attached to dataset rows; empty today", "hand-kept", "dataset"),
    "results/appendix/blind_readability.json": ("Blind readability grades", "blind grading session", "dataset"),
    "results/appendix/codex_harness.jsonl": ("Codex-designed harness runs, both families", f"[bench/codex_harness.py]({OLD}bench/codex_harness.py)", "harness_bias"),
    "results/appendix/harness_bias.jsonl": ("Harness-bias cells; repeats part of `codex_harness.jsonl`, counted once in spend", f"[bench/codex_harness.py]({OLD}bench/codex_harness.py)", "harness_bias"),
    "results/appendix/harness_bias.md": ("Readable result of the harness-bias run", "the harness-bias session", "humans; dataset quotes its source line"),
    "results/appendix/isolation/function.jsonl": ("Clean-home reruns of function cells (holds the rows of `main.jsonl` and `hard.jsonl`)", f"[bench/isolated.py]({OLD}bench/isolated.py)", "dataset (isolation comparison, spend)"),
    "results/appendix/isolation/hard.jsonl": ("Clean-home L7 cells", f"[bench/isolated.py]({OLD}bench/isolated.py)", "dataset"),
    "results/appendix/isolation/harness_bias.jsonl": ("Clean-home harness-bias cells", f"[bench/isolated.py]({OLD}bench/isolated.py)", "dataset"),
    "results/appendix/isolation/main.jsonl": ("Clean-home main-ladder cells", f"[bench/isolated.py]({OLD}bench/isolated.py)", "dataset"),
    "results/appendix/isolation/rescue.jsonl": ("Clean-home rescue cells", f"[bench/isolated.py]({OLD}bench/isolated.py)", "dataset"),
    "results/appendix/luna_rescue.jsonl": ("Rescue pipeline arms on the hard problems luna missed", "appendix arm runners (B to E in tools/codex_prune/; F and G removed, see PLAN.md)", "luna_rescue"),
    "results/dataset.json": ("The one file every renderer reads: rows (config x set, with the pass rule), facts, tables, generated_from (jsonl + sha256). Generated", "analysis.dataset (`make report`)", "charts, report, page, grok, raw_runs, audit"),
    "results/devin": ("Three real-task receipts for the Devin access check (diffs, outputs, times)", "by hand from the run", "humans; not on the page"),
    "results/devin-2-1.md": ("Devin access map and comparison table", "by hand from the run", "humans; not on the page"),
    "results/inkling": ("Inkling runners, settings sources (`SETTINGS_NOTES.md`), tuning log, the p01 attempt-1 record and raw model outputs (`raw-*`, `colab-l4/`)", "the Inkling sessions", "bench/inkling_export.py, tools/inkling_grade.py"),
    "results/inkling-mini.md": ("Readable Inkling results: aggregate, per-task time, tokens per second, memory, load", "`bench/inkling_export.py`", "humans"),
    "results/manifest.json": ("Run provenance: model IDs, CLI versions, harness flags, input hashes. Generated", "analysis.summarize (`make report`)", "audit"),
    "results/prices.json": ("List prices per model with source URL and read date, and the fast-mode multiplier", "hand-kept", "summarize, dataset, tools/price_speed.py"),
    "results/quality.jsonl": ("Code-quality measurements of passing solutions, scored once", f"[bench/quality/]({OLD}bench/quality/run.py) (removed; PLAN.md deviation 17)", "dataset (quality table)"),
    "results/quality_meta.json": ("Tool versions and host for the quality run", "the same quality step", "dataset"),
    "results/report": ("Generated report, do not edit: `page.html`, `ergo.html`, `og.png`, `tables.md`, `facts_used.json`, `luna_rescue.md`, `terra_priority.md`, `agy_slice.md` and `charts/*.svg`", "`make report`", "readers, audit"),
    "results/research": ("Two independent reviews of the bench and page: `review-sol61/REVIEW.md`, `review-astra/REVIEW.md`", "reviewer sessions", "humans"),
    "results/review-astra": ("`probe.json`, output of the second review's probe", f"[bench/review_probe.py]({OLD}bench/review_probe.py)", "research/review-astra/REVIEW.md"),
    "results/review-sol61": ("First review's offline probe (`probe.py`), its outputs and `receipt.json` (historical hashes; it still names the old root path REVIEW.md and a bundle removed on 2026-10-28)", "the reviewer; no model calls", "research/review-sol61/REVIEW.md"),
    "results/solutions": ("Graded answers kept on disk, one folder per problem with an index", f"[analysis/export_solutions.py]({OLD}analysis/export_solutions.py) (removed)", "humans, raw_runs"),
    "reruns/2026-12-03/ergo-caprerun-function.jsonl": ("Ergo's cut cells rerun at the larger output cap (PLAN.md deviation 38)", RUNNER + " (`call_bedrock`)", "dataset, tools/price_speed.py, tools/ergo_recompute.py"),
    "reruns/2026-12-03/ergo-corrected.json": ("Ergo figures recomputed after the cap rerun", "`tools/ergo_recompute.py`", "dataset"),
    "reruns/2026-12-03/inkling-colab-l4-64k-function.jsonl": ("Inkling on the Colab L4 rerun at the larger cap (PLAN.md deviation 38)", "`results/inkling/colab_gen.py` + `tools/inkling_grade.py`", "summarize, dataset, tools/price_speed.py"),
    "reruns/2026-12-03/inkling-logs": ("Server and generation logs of that Inkling rerun", "the rerun session", "humans"),
    "reruns/2026-12-03/inkling-replies": ("Raw replies of that Inkling rerun", "`results/inkling/colab_gen.py`", "tools/inkling_grade.py"),
    "reruns/2026-12-03/review-ergo": ("Ergo's reply to each review item", "`tools/review_track.py`", "humans"),
    "reruns/2026-12-03/review-ergo.jsonl": ("Reviewer track: Ergo read graded answers once and said pass or fail (PLAN.md deviation 38); no cost field", "`tools/review_track.py`", "dataset (facts review_track, p06_ref_note), tools/price_speed.py"),
    "reruns/2026-12-03/review-inkling": ("Inkling's reply to each review item", "`tools/review_track.py`", "humans"),
    "reruns/2026-12-03/review-inkling.jsonl": ("Reviewer track: the same answers read by Inkling", "`tools/review_track.py`", "dataset, tools/price_speed.py"),
    "reruns/2026-12-03/review-key.json": ("Truth for the review set", "`tools/review_track.py`", "tools/review_track.py"),
    "reruns/2026-12-03/review-set.json": ("The graded answers shown to both reviewers", "`tools/review_track.py`", "tools/review_track.py"),
}
CLI_LABEL = {"claude": "Claude Code", "claude-agent": "Claude Code, agent mode (pilot)", "codex": "Codex CLI", "codex-lean": "Codex CLI, lean harness (pilot)",
             "codex-bare": "Codex CLI, bare harness (pilot)", "grok": "Grok CLI", "agy": "Antigravity CLI", "devin": "Devin CLI", "bedrock": "Amazon Bedrock API",
             "subq": "SubQ API", "hetzner": "Hetzner inference gateway", "llama.cpp": "llama.cpp, local CPU", "llama.cpp-cuda": "llama.cpp CUDA, Colab L4"}
SKIP = ("__pycache__", "README.md")


def rel(path): return os.path.relpath(path, ROOT).replace(os.sep, "/")


def _linked(path):
    try: st = os.lstat(path)
    except OSError: return True
    return stat.S_ISLNK(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink > 1)


def entries():
    """Every path the index must name: the entries of results/, the files under results/appendix/, the entries of each reruns/ day."""
    out = []
    if not os.path.islink(RES):
        out = [p for p in glob.glob(os.path.join(RES, "*"), include_hidden=True) if os.path.basename(p) not in SKIP + ("appendix",) and not _linked(p)]
        appendix = os.path.join(RES, "appendix")
        if os.path.isdir(appendix) and not os.path.islink(appendix):
            for b, dirs, fs in os.walk(appendix):
                dirs[:] = [d for d in dirs if os.path.basename(d) not in SKIP and not os.path.islink(os.path.join(b, d))]
                out += [os.path.join(b, f) for f in fs if os.path.basename(f) not in SKIP and not _linked(os.path.join(b, f))]
    reruns = os.path.join(ROOT, "reruns")
    if not os.path.islink(reruns):
        for day in glob.glob(os.path.join(reruns, "*"), include_hidden=True):
            if not os.path.isdir(day) or _linked(day): continue
            out += [p for p in glob.glob(os.path.join(day, "*"), include_hidden=True) if os.path.basename(p) not in SKIP and not _linked(p)]
    return sorted(rel(p) for p in out if "__pycache__" not in p)


_READ_CACHE = {}


def _too_deep(value, limit=500):
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > limit:
            return True
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return False


def read_rows(path):
    """(non-empty lines, the object rows among them) of a jsonl file: the Rows figure matches docs/RAW_RUNS.md."""
    full = os.path.join(ROOT, path)
    try:
        raw = read_bytes(full)
    except OSError as exc:
        raise SystemExit(f"docs_index: cannot read {path}: {exc}")
    stamp = hashlib.sha256(raw).digest()
    hit = _READ_CACHE.get(full)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    text = raw.decode("utf-8", "replace")
    lines = [line for line in re.split(r"\r\n|\r|\n", text) if line.strip()]
    rows = []
    for line in lines:
        try: r = json.loads(line)
        except (ValueError, RecursionError): continue
        if isinstance(r, dict) and not _too_deep(r): rows.append(r)
    res = (len(lines), rows)
    _READ_CACHE[full] = (stamp, res)
    return res


def file_count(path):
    return sum(len([f for f in fs if not f.endswith(".pyc")]) for b, _, fs in os.walk(os.path.join(ROOT, path)) if "__pycache__" not in b)


def source_of(path):
    name = path[len("results/"):] if path.startswith("results/") else None
    return next((s for s, files in configs.SOURCES.items() if name in files), "")


def span(rows):
    days = sorted({str(r["ts"])[:10] for r in rows if r.get("ts")})
    return "" if not days else days[0] if days[0] == days[-1] else f"{days[0]} to {days[-1]}"


def results_index():
    head = ["Rows = non-empty lines, as in [docs/RAW_RUNS.md](../docs/RAW_RUNS.md), which adds the hashes. Configs = distinct `config` values. "
            "Dates = first and last `ts` in the file. Some appendix files repeat rows of another (see their notes), so the total counts stored lines, not calls. Dataset source = the source id in `analysis/configs.py` SOURCES; blank means the file is read directly by the code named in the last column.", ""]
    row_files, others = [], []
    total = 0
    for p in entries():
        what, made, read = NOTES.get(p, ("**no note: add one in analysis/docs_index.py**", "", ""))
        if p.endswith(".jsonl"):
            n, rows = read_rows(p)
            total += n
            cfgs = {c for r in rows if isinstance((c := r.get("config")), str) and c}
            cells = [f"`{cell(p)}`", str(n), str(len(cfgs) or ""), cell(span(rows)), cell(source_of(p)), cell(what), cell(made), cell(read)]
            row_files.append("| " + " | ".join(cells) + " |")
        else:
            size = f"{file_count(p)} files" if os.path.isdir(os.path.join(ROOT, p)) else ""
            cells = [f"`{cell(p)}{'/' if size else ''}`", cell(size), cell(what), cell(made), cell(read)]
            others.append("| " + " | ".join(cells) + " |")
    return "\n".join(head + [f"### Row files ({len(row_files)} files, {total} rows)", "",
                             "| File | Rows | Configs | Dates | Dataset source | What | Made by | Read by |", "|---|---:|---:|---|---|---|---|---|", *row_files, "",
                             f"### Other files and folders ({len(others)})", "", "| Path | Size | What | Made by | Read by |", "|---|---|---|---|---|", *others])


def track_of(path):
    b = os.path.basename(path)
    if path.startswith("reruns/"): return "rerun"
    if "appendix" in path: return "appendix"
    if "pilot" in b: return "pilot"
    if "trim" in b: return "trim probe"
    if "probes" in b: return "probes"
    return "repo tasks" if b.endswith(("-agentic.jsonl", "-repo.jsonl")) else "function"


def version(v):
    return re.sub(r"^codex-cli | \(Claude Code\)$", "", str(v))


def lane_rows():
    """{(cli, model): {...}} over every row that records a cli, and the count of rows that record none."""
    lanes, bare, seen = {}, 0, set()
    for p in sorted(entries(), key=lambda p: (not p.endswith("isolation/function.jsonl"), p)):
        if not p.endswith(".jsonl"): continue
        for r in read_rows(p)[1]:
            if "appendix" in p and r.get("key"):  # the appendix files repeat some rows; count each call once, as dataset.spend_ledger does
                if r["key"] in seen: continue
                seen.add(r["key"])
            cli, model = r.get("cli"), r.get("model")
            if not isinstance(cli, str) or not isinstance(model, str) or not cli or not model: bare += 1; continue
            d = lanes.setdefault((cli, model), {"effort": set(), "config": set(), "version": set(), "track": set(), "n": 0})
            d["n"] += 1; d["track"].add(track_of(p))
            for k in ("effort", "config"):
                if r.get(k): d[k].add(str(r[k]))
            if r.get("cli_version"): d["version"].add(version(r["cli_version"]))
    return lanes, bare


EFFORT_ORDER = ("default", "low", "medium", "high", "xhigh", "ultra")
TRACK_ORDER = ("function", "repo tasks", "trim probe", "pilot", "appendix", "probes", "rerun")
by = lambda order: (lambda x: (order.index(x) if x in order else len(order), x))
code = lambda xs: ", ".join(f"`{cell(x)}`" for x in xs)


def lanes_table():
    lanes, bare = lane_rows()
    out = ["| CLI or provider | `cli` | Model ID | Efforts | Tracks | Configs | Rows |", "|---|---|---|---|---|---|---:|"]
    order = list(CLI_LABEL)
    for (cli, model), d in sorted(lanes.items(), key=lambda kv: (order.index(kv[0][0]) if kv[0][0] in order else len(order), kv[0])):
        efforts = ", ".join(cell(x) for x in sorted(d['effort'], key=by(EFFORT_ORDER)))
        tracks = ", ".join(cell(x) for x in sorted(d['track'], key=by(TRACK_ORDER)))
        label = cell(CLI_LABEL.get(cli, '**unlabelled: add to CLI_LABEL**'))
        out.append(f"| {label} | `{cell(cli)}` | `{cell(model)}` | {efforts} | {tracks} | {code(sorted(d['config']))} | {d['n']} |")
    n = sum(d["n"] for d in lanes.values())
    out += ["", f"{len(lanes)} CLI-and-model pairs across {len({c for c, _ in lanes})} `cli` values, {n} rows. "
                f"Another {bare} rows record no `cli` or model (quality measurements, rescue arms, the pilot repo task, regrades, reviews) and are not in this table. Rows that an appendix file repeats from another are counted once. "
                "Efforts are the recorded `effort` field; `default` means the lane sent no effort setting."]
    return "\n".join(out)


def cli_table():
    lanes, _ = lane_rows()
    agg = {}
    for (cli, _), d in lanes.items():
        a = agg.setdefault(cli, {"version": set(), "n": 0, "models": 0}); a["version"] |= d["version"]; a["n"] += d["n"]; a["models"] += 1
    key = lambda v: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", v)]
    out = ["| `cli` | Versions or endpoint recorded in the rows | Models | Rows |", "|---|---|---:|---:|"]
    out += [f"| `{cell(c)}` | {', '.join(cell(v) for v in sorted(agg[c]['version'], key=key))} | {agg[c]['models']} | {agg[c]['n']} |" for c in sorted(agg, key=by(tuple(CLI_LABEL)))]
    return "\n".join(out)


BLOCKS = {README: {"index": results_index}, SETUP: {"lanes": lanes_table, "cli": cli_table}}


def render(path):
    """The file's text with each generated block rebuilt; the markers must already be there."""
    try:
        text = read_regular(path)
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"docs_index: cannot read {rel(path)}: {exc}")
    for name, fn in BLOCKS[path].items():
        b, e = BEGIN.format(name), END.format(name)
        if b not in text or e not in text: raise SystemExit(f"docs_index: {rel(path)} has no '{name}' markers")
        text = text[:text.index(b) + len(b)] + "\n" + fn() + "\n" + text[text.index(e):]
    return text


def problems():
    have = set(entries())
    lanes, _ = lane_rows()
    return ([f"results index: {p} has no note in analysis/docs_index.py NOTES" for p in sorted(have - set(NOTES))]
            + [f"results index: NOTES names {p}, which is gone" for p in sorted(set(NOTES) - have)]
            + [f"setup lanes: cli {c!r} has rows but no label in analysis/docs_index.py CLI_LABEL" for c in sorted({c for c, _ in lanes} - set(CLI_LABEL))])


def _write_mode(path):
    """Keep an existing regular file's own rwx permissions, privilege bits dropped, when rewriting it; a fresh file gets 0o644."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0o644
    return (stat.S_IMODE(st.st_mode) & 0o777) if stat.S_ISREG(st.st_mode) else 0o644


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="fail if a generated block differs")
    args = ap.parse_args(argv)
    from bench.run import write_file_atomic
    bad = problems()
    for path in BLOCKS:
        want = render(path)
        if args.check:
            try:
                have = read_regular(path)
            except (OSError, UnicodeDecodeError) as exc:
                bad.append(f"{rel(path)} cannot be read: {exc}")
                continue
            if have != want: bad.append(f"{rel(path)} differs from what the rows give (run make report)")
        else:
            try:
                write_file_atomic(path, want, mode=_write_mode(path))
            except OSError as exc:
                raise SystemExit(f"docs_index: cannot write {rel(path)}: {exc}")
    if bad:
        print("\n".join("FAIL " + b for b in bad)); sys.exit(1)
    print("docs_index: " + ", ".join(rel(p) for p in BLOCKS) + (" checked" if args.check else " written"))


if __name__ == "__main__":
    main()
