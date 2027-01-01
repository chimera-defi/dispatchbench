"""Astra vs Neon (exploratory, PLAN.md deviation 34): gpt-6-astra (Codex, priority tier) against Gemini 4 Neon (agy)
at the same effort label, on L1-L6 (p01-p12) and L7 (p13-p15). Reads results/ only; no model calls.
Prints markdown. Run: python3 -m analysis.astra_neon"""
import argparse, glob, json, os, statistics, sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
from analysis.summarize import cost, pct, ROOT
from analysis.terra_priority import wilson, newcombe
from bench.fsutil import jsonl_lines, read_regular

RES = os.path.join(ROOT, "results")
QUOTA = os.path.join(RES, "2026-12-02-agy-quota-astra-neon.json")
PAIRS = [("low", "astra-low-fast", "neon-low"), ("medium", "astra-medium-fast", "neon-medium"), ("high", "astra-high-fast", "neon-high")]
HARD = ("p13", "p14", "p15")


def all_rows():
    seen, out = set(), []
    configs = {c for _, a, n in PAIRS for c in (a, n)}
    for f in sorted(glob.glob(os.path.join(RES, "*function*.jsonl"))):
        try:
            text = read_regular(f)
        except OSError as exc:
            raise SystemExit(f"astra_neon: cannot read {f}: {exc}")
        for no, line in enumerate(jsonl_lines(text), 1):
            if not line.strip(): continue
            try: r = json.loads(line)
            except ValueError as exc:
                raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: invalid JSON row: {exc}")
            if not isinstance(r, dict):
                raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: invalid JSON row: expected a JSON object")
            if not isinstance(r.get("config"), str):
                raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: row has no config")
            if r["config"] in configs and r.get("phase") != "warmup":
                if not isinstance(r.get("key"), str) or not r["key"]:
                    raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: row has no key")
                if not isinstance(r.get("problem"), str) or not r["problem"]:
                    raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: row has no problem")
                if not isinstance(r.get("repeat"), int) or isinstance(r.get("repeat"), bool):
                    raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: row has invalid repeat")
                if not isinstance(r.get("passed"), bool):
                    raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: row has invalid passed")
                if isinstance(r.get("wall_s"), bool) or not isinstance(r.get("wall_s"), (int, float)):
                    raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: row has invalid wall_s")
                if isinstance(r.get("out_tok"), bool) or not isinstance(r.get("out_tok"), (int, float)):
                    raise SystemExit(f"astra_neon: {os.path.basename(f)}:{no}: row has invalid out_tok")
                if r["key"] not in seen:
                    seen.add(r["key"]); out.append(r)
    return out


def cell(rows, cfg, hard, reps=None):
    return [r for r in rows if r["config"] == cfg and r["problem"].startswith(HARD) == hard and (reps is None or r["repeat"] in reps)]


def kn(rr):
    k, n = sum(r["passed"] for r in rr), len(rr)
    if not n: return "–"
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({pct(lo)}–{pct(hi)})"


def diff(a, b):
    ka, na, kb, nb = sum(r["passed"] for r in a), len(a), sum(r["passed"] for r in b), len(b)
    if not na or not nb: return "–", None
    lo, hi = newcombe(ka, na, kb, nb)
    call = "Astra better" if lo > 0 else "Neon better" if hi < 0 else "no difference detected"
    return f"{100 * (ka / na - kb / nb):+.0f} pts ({100 * lo:+.0f} to {100 * hi:+.0f})", call


STALL_S = 300  # post hoc: 32 Astra calls on 2026-12-02 00:42-03:02Z took 430-615 s with a normal one-turn answer (a host or service stall)


def med_s(rr):
    if not rr: return "–"
    ok = [r["wall_s"] for r in rr if r["wall_s"] <= STALL_S]
    out = f"{statistics.median(r['wall_s'] for r in rr):.1f}"
    if len(ok) == len(rr): return out
    if not ok: return f"{out} (all {len(rr)} stalled)"
    return f"{out} ({statistics.median(ok):.1f} without {len(rr) - len(ok)} stalled)"


def out_tok(rr):  # both CLIs' output_tokens already include reasoning (agy: out_tok >= thinking_tokens on all 600 agy rows; the rest is ~3 chars a token of answer)
    return f"{statistics.median(r.get('out_tok') or 0 for r in rr):,.0f}" if rr else "–"


def proxy(rr):
    c = [cost(r) for r in rr]
    if not rr or any(x is None for x in c): return "–"
    k = sum(r["passed"] for r in rr)
    return f"${sum(c) / len(c):.3f} / ${sum(c) / k:.3f}" if k else f"${sum(c) / len(c):.3f} / –"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args([] if argv is None else argv)
    rows = all_rows()
    print("| effort | rungs | Astra k/n (95% CI) | Neon k/n (95% CI) | Astra − Neon (95% Newcombe) | reading | Astra median s | Neon median s | Astra proxy $ per call / per pass | Astra / Neon median output tokens (incl. reasoning) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    verdicts = []
    for eff, a, n in PAIRS:
        for hard, label in ((False, "L1–L6"), (True, "L7")):
            ar, nr = cell(rows, a, hard), cell(rows, n, hard)
            if not hard and eff == "high":  # Neon high has repeats 1-3 on L1-L6; pair on the same repeats (deviation 34c)
                ar, nr, label = cell(rows, a, hard, {1, 2, 3}), cell(rows, n, hard, {1, 2, 3}), "L1–L6 (r1–3)"
            d, call = diff(ar, nr); verdicts.append((eff, label, call))
            print(f"| {eff} | {label} | {kn(ar)} | {kn(nr)} | {d} | {call or '–'} | {med_s(ar)} | {med_s(nr)} | {proxy(ar)} | {out_tok(ar)} / {out_tok(nr)} |")
    print()
    print("Astra: gpt-6-astra on the Codex priority tier; $ is a proxy (list price × tokens × 2 for priority), not money spent: Codex bills the subscription. "
          "Neon: gemini-4-neon via agy on the Google AI Pro subscription; no dollar price, so its cost shows as output tokens and quota points below. "
          "Effort labels are vendor settings, not equal budgets. Stalled = a call over 300 s (post hoc, not pre-registered): 32 Astra low/high calls on L1–L6 repeats 1–3 between 00:42 and 03:02Z took 430–615 s yet returned a normal one-turn answer; no Neon call and no later Astra call did. Medium Astra rows are from 2026-10-24 (Codex 0.163.0); low and high from 2026-12-02 (Codex 0.167.0).")
    try:
        q = json.loads(read_regular(QUOTA))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        raise SystemExit(f"astra_neon: cannot read quota file {QUOTA}: {exc}")
    else:
        if not isinstance(q, dict) or not isinstance(q.get("readings"), dict):
            raise SystemExit(f"astra_neon: bad quota file {QUOTA}: expected a readings object")
        print("\nNeon quota (Gemini pool, percent remaining, read with agy /usage):\n")
        print("| time (UTC) | weekly | five-hour | note |\n|---|---|---|---|")
        for t, v in q["readings"].items():
            w, h5 = (v.get("weekly"), v.get("five_hour")) if isinstance(v, dict) else (None, None)
            if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in (w, h5)):
                raise SystemExit(f"astra_neon: bad quota file {QUOTA}: reading {t!r} needs weekly and five_hour numbers")
            print(f"| {t} | {w}% | {h5}% | {v.get('note', '')} |")
    print("\nReadings: " + "; ".join(f"{e} {line}: {c}" for e, line, c in verdicts if c) + ".")


if __name__ == "__main__":
    main(sys.argv[1:])
