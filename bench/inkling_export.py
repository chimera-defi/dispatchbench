"""Turn local Inkling 2 Mini runner output (pNN.result.json, results/inkling/runner.py) into DispatchBench rows and a report.
Offline, no model calls. Usage: python3 -m bench.inkling_export <primary_run_dir> [<retry_root_dir with sec_medium_16384, sec_low_16384, sec_default_24576>]"""
import datetime, hashlib, json, math, os, stat, sys
from bench import run as R
from analysis import configs


def _read_regular(path, binary=False):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
            raise OSError("refusing to read a linked or non-regular file")
        with os.fdopen(fd, "rb" if binary else "r") as f:
            fd = None
            return f.read()
    finally:
        if fd is not None:
            try: os.close(fd)
            except OSError: pass

RES = os.path.join(R.ROOT, "results")
RUNS = {"primary": ("inkling2mini-default", 12288, "default", "2026-11-22-inkling-function.jsonl"),
        "medium": ("inkling2mini-medium16k", 16384, "medium", None), "low": ("inkling2mini-low16k", 16384, "low", None), "def24": ("inkling2mini-default24k", 24576, "default", None),
        "colab": (configs.COLAB_CONFIG, 12288, "default", "2026-11-25-inkling-colab-l4-function.jsonl")}  # Colab L4 GPU run: same model, own lane, own cli so box-hour pricing never applies
STAGE_DIRS = {"medium": "sec_medium_16384", "low": "sec_low_16384", "def24": "sec_default_24576"}
RETRY_OUT = "2026-11-22-inkling-retry-function.jsonl"


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


def rows_for(kind, d):
    config, cap, effort, out = RUNS[kind]; rows = []
    colab = kind == "colab"  # as run by results/inkling/runner_colab_l4.py: runner.py plus -ngl 99, CUDA 12.8 build
    flags = ["llama-server b12600" + (" CUDA 12.8" if colab else ""), "--jinja", "-c", "32768", "-t", "6", "-tb", "6", "-np", "1"] + (["-ngl", "99"] if colab else []) + ([f"reasoning_effort={effort}"] if effort != "default" else []) + ["--temp", "1.0", "--top-k", "50", "--top-p", "1.0", "--min-p", "0", f"max_tokens={cap}"]
    if not os.path.isdir(d):
        raise SystemExit(f"inkling_export: run directory not found: {d}")
    rawdir = os.path.join(RES, "inkling", "raw-" + kind)
    if not colab: os.makedirs(rawdir, exist_ok=True)  # the Colab raw files already live in inkling/colab-l4
    try:
        names = os.listdir(d)
    except OSError as exc:
        raise SystemExit(f"inkling_export: cannot read run directory {d}: {exc}")
    for pid in sorted(f[:-12] for f in names if f.endswith(".result.json") and f.startswith("p")):
        result_path = f"{d}/{pid}.result.json"
        try:
            r = json.loads(_read_regular(result_path))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"inkling_export: cannot read result row {result_path}: {exc}")
        if not isinstance(r, dict) or isinstance(r.get("wall_s"), bool) or not isinstance(r.get("wall_s"), (int, float)):
            raise SystemExit(f"inkling_export: malformed result row {result_path}: wall_s must be a number")
        if not _finite_number(r["wall_s"]):
            raise SystemExit(f"inkling_export: malformed result row {result_path}: wall_s must be a finite number")
        if pid not in R.problems.IDS:
            raise SystemExit(f"inkling_export: unknown problem {pid!r} in {result_path}")
        v = r.get("verdict") if isinstance(r.get("verdict"), dict) else {}; prompt = R.prompt_for(pid)
        key = hashlib.sha256(json.dumps({"config": config, "flags": flags, "prompt": prompt, "problem": pid, "repeat": 1}, sort_keys=True).encode()).hexdigest()
        rows.append(R.scrub_data({"ts": datetime.datetime.fromtimestamp(os.path.getmtime(result_path), datetime.timezone.utc).isoformat(timespec="seconds"),
            "phase": "exploratory", "config": config, "cli": configs.COLAB_CLI if colab else "llama.cpp", "cli_version": "b12600", "model": "Inkling-2-Mini-IQ4_NL.gguf", "effort": effort,
            "problem": pid, "repeat": 1, "lanes": 1, "wall_s": r["wall_s"], "api_duration_ms": None, "in_tok": r.get("prompt_tok"), "cached_tok": 0, "cache_write_tok": 0,
            "out_tok": r.get("out_tok"), "reasoning_tok": None, "cost_usd": 0.0, "cost_kind": configs.COLAB_COST_KIND if colab else "local CPU model (i7-8700); cost estimated from box-hours, not metered", "tool_items": None,
            "is_error": bool(r.get("error")), "error": r.get("error"), "key": key, "prompt_sha": hashlib.sha256(prompt.encode()).hexdigest()[:12], "codex_home": None,
            "rung": R.problems.load(pid).RUNG, "outcome": v.get("outcome"), "passed": v.get("outcome") == "pass", "grade_detail": v.get("detail"),
            "code_lines": r.get("code_lines"), "finish_reason": r.get("finish_reason"), "max_tokens": cap, "gen_tok_per_s": r.get("gen_tps"),
            "prompt_tok_per_s": r.get("prompt_tps"), "peak_rss_kib": (r.get("rss_end") or {}).get("VmHWM") or r.get("peak_rss_kib"), "loadavg_start": r.get("loadavg_start")}))
        if not colab:
            try:
                data = _read_regular(f"{d}/{pid}.raw.txt", binary=True)
                R.write_file_atomic(f"{rawdir}/{pid}.raw.txt", data, mode=0o644)
            except OSError as exc:
                raise SystemExit(f"inkling_export: cannot copy raw output for {pid}: {exc}")
    if out and rows:
        R.write_file_atomic(os.path.join(RES, out), "".join(json.dumps(x) + "\n" for x in rows), mode=0o644)
    return rows


def cost_line(wall_s, passes):
    """Cost x Pass: wall hours at the Hetzner eth2-3 rate (analysis/configs.py), the same estimate the page uses."""
    usd = wall_s / 3600 * configs.BOX_USD_PER_HOUR
    per = f"${usd / passes:.3f} per pass" if passes else "per-pass cost not defined (0 passes)"
    return f"Estimated cost ${usd:.2f}, {per} ({wall_s / 3600:.2f} h x ${configs.BOX_USD_PER_HOUR:.4f} an hour)."


def hms(s): return f"{int(s//3600)}h{int(s%3600//60):02d}m"


def table(rows):
    t = ["| problem | rung | outcome | wall | out tok | gen tok/s | server peak RSS so far GiB (VmHWM, cumulative, includes mapped weights) | load avg |", "|---|---|---|---|---|---|---|---|"]
    for x in rows:
        outcome = "pass" if x["passed"] else f"{x['outcome']} ({x['finish_reason']})"
        tps = f"{x['gen_tok_per_s']:.1f}" if _finite_number(x.get("gen_tok_per_s")) else "—"
        rss = x.get("peak_rss_kib")
        rss_gib = f"{(rss or 0)/1048576:.1f}" if rss is None or _finite_number(rss) else "—"
        load = x["loadavg_start"][0] if isinstance(x.get("loadavg_start"), list) and x["loadavg_start"] else "—"
        t.append(f"| {x['problem']} | L{x['rung']} | {outcome} | {x['wall_s']/60:.1f} min | {x['out_tok']} | {tps} | {rss_gib} | {load} |")
    return "\n".join(t)


def main(prim, retry_root=None):
    a = rows_for("primary", prim)
    if not a: raise SystemExit(f"inkling_export: no pNN.result.json files in {prim}")
    pa = sum(x["passed"] for x in a); ta = sum(x["wall_s"] for x in a)
    md = ["# Inkling 2 Mini on DispatchBench p01-p15 (2026-11-22)", "",
          "Local CPU model (i7-8700 6C/12T, ~63 GiB RAM, no GPU), llama.cpp b12600, IQ4_NL GGUF. **Not comparable on latency** with the API lanes; no list price.",
          f"**Cost is estimated from box-hours**, not metered: wall time at the rate of Hetzner auction box eth2-3 (EUR {configs.BOX_EUR_PER_MONTH} a month over {configs.BOX_HOURS_PER_MONTH} h = EUR {configs.BOX_EUR_PER_HOUR} an hour; ${configs.BOX_USD_PER_HOUR:.4f} an hour at {configs.EUR_USD} dollars per euro, ECB {configs.EUR_USD_DATE}).",
          "Settings (frozen after p01 tuning, sources in `inkling/SETTINGS_NOTES.md`; tuning in `inkling/TUNING_LOG.md`): `llama-server --jinja -c 32768 -t 6 -tb 6 -np 1`, temp 1.0, top_k 50, top_p 1.0, min_p 0, default thinking effort (high, 0.9). One repeat, tasks run sequentially, frozen grader. Each task is capped at 12288 generated tokens, which the API lanes are not; every `no_code (length)` row below means the model was still thinking at the cap and wrote no final code, so those are token-budget failures, not wrong answers. One server process served all tasks, so the memory column is a running high-water mark. The load column is the 1-minute load average at task start; other host processes pushed it to 12-25 during p15 (2.2 tok/s vs 4-5 elsewhere), so p15's time is inflated.", "",
          f"## Primary result (max_tokens 12288): **{pa}/{len(a)}**", f"Total generation wall time {hms(ta)} ({ta/3600:.2f} h); median {sorted(x['wall_s'] for x in a)[len(a)//2]/60:.1f} min per task. {cost_line(ta, pa)}", "", table(a), ""]
    if retry_root:
        if not os.path.isdir(retry_root):
            raise SystemExit(f"inkling_export: retry directory not found: {retry_root}")
        stages = [(k, rows_for(k, os.path.join(retry_root, STAGE_DIRS[k]))) for k in ("medium", "low", "def24") if os.path.isdir(os.path.join(retry_root, STAGE_DIRS[k]))]
        if not stages:
            raise SystemExit(f"inkling_export: no retry stage directories in {retry_root}")
        allr = [x for _, rr in stages for x in rr]
        R.write_file_atomic(os.path.join(RES, RETRY_OUT), "".join(json.dumps(x) + "\n" for x in allr), mode=0o644)
        best = {x["problem"]: x for x in a}
        for k, rr in stages:  # a later stage only ran because the earlier one was capped, so the last row per task is the end of the ladder
            for x in rr:
                if x["problem"] not in best:
                    raise SystemExit(f"inkling_export: retry row for {x['problem']} is not in the primary run")
                prev = best[x["problem"]]
                if not (prev["outcome"] == "no_code" and prev["finish_reason"] == "length"):
                    raise SystemExit(f"inkling_export: {x['problem']} reached stage {k} without being capped before")
                best[x["problem"]] = x
        pb = sum(x["passed"] for x in best.values()); tr = sum(x["wall_s"] for x in allr)
        md += ["## Secondary: retry ladder on the tasks that were capped at 12288 (labelled; the primary above stays the headline)",
               "The operator asked for a retry of the capped tasks. Stage 1: thinking effort medium (0.7, `chat_template_kwargs.reasoning_effort`) at max_tokens 16384 on every capped task. Stage 2: effort low (0.2) at 16384 on the tasks still capped. Stage 3: default effort at 24576 on the task still capped. A task moves to the next stage only if it ended `no_code` at the cap; a wrong or crashing answer ends the ladder for that task. Same server flags, sampling and grader as the primary. Host load at task start was 5.7-14.8 during these runs (3.0-4.5 tok/s, slower than the primary), so times are inflated by other host processes.", "",
               f"**Ladder result: {pb}/{len(best)}** (primary passes + best ladder outcome per task). This mixes settings per task, so it is a secondary figure, not a single-configuration score. Retry wall time {hms(tr)} ({tr/3600:.2f} h); primary + retries {hms(ta+tr)} ({(ta+tr)/3600:.2f} h). {cost_line(ta + tr, pb)}"]
        for k, rr in stages:
            c, cap, eff, _ = RUNS[k]
            md += ["", f"### Stage `{c}` (effort {eff}, max_tokens {cap}): {sum(x['passed'] for x in rr)}/{len(rr)} pass", "", table(rr)]
        md += [""]
    R.write_file_atomic(os.path.join(RES, "inkling-mini.md"), "\n".join(md) + "\n", mode=0o644); print("\n".join(md[:8]))


def colab_main(d):
    """Colab L4 rows only (writes the one jsonl; the CPU files and inkling-mini.md stay as they are). Usage: python3 -m bench.inkling_export --colab results/inkling/colab-l4"""
    rows = rows_for("colab", d)
    if not rows: raise SystemExit(f"inkling_export: no pNN.result.json files in {d}")
    w = sum(x["wall_s"] for x in rows); k = sum(x["passed"] for x in rows)
    print(f"{len(rows)} rows, {k} pass, wall {w:.0f} s, est ${configs.colab_usd(w):.3f}")


USAGE = ("usage: python3 -m bench.inkling_export <primary_run_dir> [<retry_root_dir>]\n"
         "       python3 -m bench.inkling_export --colab <colab_run_dir>")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(USAGE); sys.exit(0)
    if args[:1] == ["--colab"]:
        if len(args) != 2:
            print(USAGE, file=sys.stderr); sys.exit(2)
        colab_main(args[1])
    else:
        if any(a.startswith("-") for a in args) or len(args) not in (1, 2):
            print(USAGE, file=sys.stderr); sys.exit(2)
        main(*args)
