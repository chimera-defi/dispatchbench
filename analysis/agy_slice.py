"""Gemini 4 Hydrogen / Gemini 3.8 Flash (agy) against haiku-low and terra61-low on the same tasks. Reads results/ and cache/calls only.
`make report` writes results/report/agy_slice.md from render(); `make audit` fails when the file differs from it. No model calls.

The first agy runs stopped on a 429 quota error with uneven repeats, so the older configs are compared on slices every listed config completed (first try, repeat 1). The Hydrogen and Flash rows have since been filled in; the Neon rows are in the main report table, not here."""
import argparse
import glob
import json
import math
import os
import sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from analysis.configs import AGY_CONFIGS
from analysis.summarize import load as load_rows
from bench.fsutil import read_regular
AGY = ["hydrogen-low", "hydrogen-medium", "hydrogen-high", "gemini38flash-low", "agy-sonnet46-default", "agy-opus46-default", "agy-gptoss120b-medium"]
REF = ["haiku-low", "terra61-low"]


def load():
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, "results", "*-function.jsonl"))):
        rows += load_rows(f)
    return [r for r in rows if r["config"] in AGY + REF and not r["is_error"]]


def span(probs):
    return ", ".join(p[:3] for p in probs)


def table(rows, probs, title, cfgs):
    out = [f"### {title}", "", f"Tasks: {span(probs)} ({len(probs)}), repeat 1; the reference rows use repeat 1 of their 5.", "",
           "| config | pass | median s | mean in tok | mean out tok |", "|---|---|---|---|---|"]
    for c in cfgs + REF:
        rs = [r for r in rows if r["config"] == c and r["repeat"] == 1 and r["problem"] in probs]
        if not rs or len(rs) != len(probs): continue
        ws = sorted(r["wall_s"] for r in rs); med = ws[len(ws) // 2] if len(ws) % 2 else (ws[len(ws) // 2 - 1] + ws[len(ws) // 2]) / 2
        tok = lambda k, rs=rs: f"{sum(r[k] or 0 for r in rs) / len(rs):,.0f}"
        out.append(f"| {c} | {sum(r['passed'] for r in rs)}/{len(rs)} | {med:.1f} | {tok('in_tok')} | {tok('out_tok')} |")
    return out + ["Token counts are each CLI's own report (agy counts its harness prompt in input tokens), so they are not a like-for-like prompt size.", ""]


from analysis.rawindex import cell


def _check_row(d, rel):
    if not isinstance(d, dict):
        raise SystemExit(f"agy_slice: bad cache row {rel}: expected a JSON object")
    if not isinstance(d.get("config"), str):
        raise SystemExit(f"agy_slice: bad cache row {rel}: config must be a string")
    if not isinstance(d.get("is_error"), bool):
        raise SystemExit(f"agy_slice: bad cache row {rel}: is_error must be a boolean")
    nxt = d.get("previous_attempt")
    if nxt is not None and not isinstance(nxt, dict):
        raise SystemExit(f"agy_slice: bad cache row {rel}: previous_attempt must be an object")
    if d["is_error"]:
        for k in ("ts", "config", "problem", "error"):
            if not isinstance(d.get(k), str):
                raise SystemExit(f"agy_slice: bad cache row {rel}: {k} must be a string")
        if not isinstance(d.get("repeat"), int) or isinstance(d.get("repeat"), bool):
            raise SystemExit(f"agy_slice: bad cache row {rel}: repeat must be an integer")
    else:
        for k in ("in_tok", "out_tok", "reasoning_tok", "wall_s"):
            v = d.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
                raise SystemExit(f"agy_slice: bad cache row {rel}: {k} must be a finite number")
    return nxt


def stops_and_usage():
    """Each cell that stopped (exact error text, kept in cache/calls) and the tokens each config used before the quota ran out: agy reports tokens, not a quota fraction."""
    calls = []
    for f in sorted(glob.glob(os.path.join(ROOT, "cache", "calls", "*.json"))):
        rel = os.path.relpath(f, ROOT)
        try:
            d = json.loads(read_regular(f))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"agy_slice: cannot read cache row {rel}: {exc}")
        if not isinstance(d, dict):
            raise SystemExit(f"agy_slice: bad cache row {rel}: expected a JSON object")
        if d.get("cli") != "agy":
            continue
        seen = set()
        cur = d
        while cur is not None:
            if id(cur) in seen:
                raise SystemExit(f"agy_slice: bad cache row {rel}: previous_attempt cycle")
            seen.add(id(cur))
            cur = _check_row(cur, rel)
        calls.append(d)
    out = ["### Stopped cells (exact error text)", "", "| config | cell | time (UTC) | error |", "|---|---|---|---|"]
    def chain(d):  # a cell's current row and every earlier attempt kept under previous_attempt
        while d:
            yield d; d = d.get("previous_attempt")
    for d in sorted((x for c0 in calls for x in chain(c0) if x.get("is_error")), key=lambda d: (d["ts"], d["config"], d["problem"], d["repeat"])):
        short = d["error"]
        if "GY_ERROR" in short:
            try:
                payload = json.loads(short.split("GY_ERROR: ", 1)[-1].strip().split("\n")[0])
            except ValueError as exc:
                raise SystemExit(f"agy_slice: bad cache row {d['config']}/{d['problem']}: GY_ERROR payload is not JSON: {exc}")
            if not isinstance(payload, dict):
                raise SystemExit(f"agy_slice: bad cache row {d['config']}/{d['problem']}: GY_ERROR payload must be an object")
            short = payload.get("short_error", short)
            if not isinstance(short, str):
                raise SystemExit(f"agy_slice: bad cache row {d['config']}/{d['problem']}: short_error must be a string")
        out.append(f"| {cell(d['config'])} | {cell(d['problem'][:3])} r{d['repeat']} | {cell(d['ts'][:10])} {cell(d['ts'][11:19])} | {cell(' '.join(short.split()))} |")
    out += ["", "### Quota used before the stop (tokens agy reported)", "", "| config | completed calls | stopped cells | input tok | output tok | thinking tok | wall min |", "|---|---|---|---|---|---|---|"]
    for c in [c for c in AGY_CONFIGS if any(d["config"] == c for d in calls)]:  # every agy config with a cached call, rounds 1 to 3 and the Neon L7 run
        ok = [d for d in calls if d["config"] == c and not d["is_error"]]
        out.append(f"| {c} | {len(ok)} | {sum(1 for d in calls if d['config'] == c and d['is_error'])} | {sum(d['in_tok'] for d in ok):,} | "
                   f"{sum(d['out_tok'] for d in ok):,} | {sum(d['reasoning_tok'] for d in ok):,} | {sum(d['wall_s'] for d in ok) / 60:.1f} |")
    return out + [""]


def render():
    rows = load()
    done = {c: {r["problem"] for r in rows if r["config"] == c and r["repeat"] == 1} for c in AGY}
    n = {c: sum(1 for r in rows if r["config"] == c and r["cli"] == "agy") for c in AGY}
    out = ["# Gemini 4 Hydrogen and other agy models (generated by analysis/agy_slice.py)", "",
           "Completed agy calls: " + ", ".join(f"{c} {n[c]}" for c in AGY) + ". Some runs stopped on the account quota (see the stopped-cells table), so repeats are uneven; these are first-try slices on tasks every listed config completed, not the 5-repeat main-ladder number.", "",
           "The slices cover the round-1 configs only. Later agy configs (Neon, Argon, Carbon and the rest) are in the main report; their stops and token use are in the last two tables here.", ""]
    for cfgs, title in ((AGY, "Slice A: all seven agy configs"), (["hydrogen-low", "hydrogen-medium", "gemini38flash-low", "agy-sonnet46-default", "agy-gptoss120b-medium"], "Slice B: five configs"),
                        (["hydrogen-low", "gemini38flash-low"], "Slice C: hydrogen-low and flash")):
        probs = sorted(set.intersection(*(done[c] for c in cfgs)))
        out += table(rows, probs, title, cfgs)
    out += stops_and_usage()
    return "\n".join(out) + "\n"


def main(argv=None, output=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", help="write the report to this file instead of stdout")
    if isinstance(argv, (str, os.PathLike)):
        if output is None:
            output = os.fspath(argv)
        argv = None
    args = parser.parse_args([] if argv is None else argv)
    output = args.output if output is None else output
    text = render()
    if output:
        from bench.run import write_file_atomic
        write_file_atomic(output, text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main(sys.argv[1:])
