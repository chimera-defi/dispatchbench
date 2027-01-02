"""Price/speed table from graded rows. No model calls.

python3 tools/price_speed.py > docs/PRICE_SPEED.md
Set: repeats 1-3 of the main ladder p01-p12 (n=36 per model) and, where run, the L7 problems p13-p15 (n=9).
Dollars are shown on named bases, never as $0: API list-price equivalent (what the tokens would cost at public list price) and, where the repo
has the data, a subscription basis. Rows with calls cut by an output cap (finish_reason=length) are "cap-limited: not measured" and stay out of the frontier."""
import argparse
import glob
import json
import os
import statistics as st
import sys
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path: sys.path.insert(0, ROOT)
from analysis.stats import p90
from analysis.labels import span
from bench.fsutil import jsonl_lines, read_regular
REPS = {1, 2, 3}
PRICES = json.loads(read_regular(os.path.join(ROOT, "results", "prices.json")))["models"]
# model id in the rows -> (in, out) list $ per 1M and the source line
SRC = "AWS Bedrock list, us-west-2 on-demand standard, read 2026-12-02 (PLAN.md deviation 37)"
PUBLIC = {
    "us.amazon.ergo-1.0": (1.10, 3.30, "AWS Bedrock US CRIS list, https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.md, read 2026-12-03 (the run used the us. profile; Global is $1.00 / $3.00)"),
    "qwen.qwen3-coder-480b-a35b-v1:0": (0.45, 1.80, "Qwen3 Coder 480B: "+SRC),
    "mistral.mistral-large-3-675b-instruct": (0.50, 1.50, "Mistral Large 3: "+SRC),
    "deepseek.v3.2": (0.62, 1.85, "DeepSeek V3.2: "+SRC),
    "openai.gpt-oss-120b-1:0": (0.15, 0.60, "gpt-oss-120b: "+SRC),
    "moonshotai.kimi-k2.5": (0.60, 3.00, "Kimi K2.5: "+SRC),
    "subq-savant-1.4": (0.10, 0.50, "SubQ Savant 1.4: https://docs.subq.ai/using-the-api/models/ and https://subq.ai/pricing, read 2026-12-03 (cached input $0.01; reasoning bills as output)"),
    "gemini-4-neon": (3.0, 15.0, "Gemini API Standard list, https://ai.google.dev/gemini-api/docs/pricing (now aistudio.google.com/docs/pricing), read 2026-12-03; thinking tokens bill as output; cached-input discount not applied; unverified: read via a page summarizer 2026-12-03, no saved copy"),
    "gemini-4-argon-medium": (4.0, 20.0, "Gemini API Standard list, https://ai.google.dev/gemini-api/docs/pricing (now aistudio.google.com/docs/pricing), read 2026-12-03; thinking tokens bill as output; cached-input discount not applied; unverified: read via a page summarizer 2026-12-03, no saved copy"),
}
GOOGLE_PLAN = 26.99  # Google AI Pro CA$26.99 a month (renewal price; CA$30.50 was charged 2026-11-25 with tax; both in results/2026-11-25-agy-quota.json; assumed plan)
# (display, config, price family, chart label, kind, output cap text key, Pareto-eligible if uncapped and priced)
MODELS = [
    ("Claude Opus 5.5 (medium)", "opus-medium", "claude-opus-5-5", "Opus 5.5", "claude"),
    ("Claude Sonnet 5.5 (medium)", "sonnet-medium", "claude-sonnet-5-5", "Sonnet 5.5", "claude"),
    ("Claude Haiku 5.5 (medium)", "haiku-medium", "claude-haiku-5-5", "Haiku 5.5", "claude"),
    ("Amazon Ergo-1.0", "ergo10-default", "us.amazon.ergo-1.0", "Ergo-1.0", "bedrock"),
    ("Qwen3 Coder 480B A35B", "qwen3coder-default", "qwen.qwen3-coder-480b-a35b-v1:0", "Qwen3 Coder", "bopen"),
    ("Mistral Large 3 (675B)", "mistral-large3-default", "mistral.mistral-large-3-675b-instruct", "Mistral L3", "bopen"),
    ("DeepSeek V3.2", "deepseek-v32-default", "deepseek.v3.2", "DeepSeek V3.2", "bopen"),
    ("gpt-oss-120b", "gptoss120b-default", "openai.gpt-oss-120b-1:0", "gpt-oss-120b", "bopen"),
    ("Kimi K2.5", "kimi-k25-default", "moonshotai.kimi-k2.5", "Kimi K2.5", "bopen"),
    ("SubQ Savant 1.4", "subq-savant14-default", "subq-savant-1.4", "SubQ Savant", "bopen"),
    ("Gemini 4 Neon (medium)", "neon-medium", None, "Neon", "gemini"),
    ("Gemini 4 Argon (medium)", "argon-medium", None, "Argon", "gemini"),
    ("Devin SWE-2 Flash (medium, free tier)", "devinflash-medium", None, "Devin Flash", "devin"),
    ("GPT-6.2 Sol (high, Fast)", "sol62-high-fast", "gpt-6.2-sol", "Sol 6.2 Fast", "codex"),
    ("GPT-6.1 Terra (low, Fast)", "terra61-low-fast", "gpt-6.1-terra", "Terra 6.1 low Fast", "codex"),
    ("GPT-6.2 Astra (high, Fast)", "astra62-high-fast", "gpt-6.2-astra", "Astra 6.2 Fast", "codex"),
    ("Inkling 2 Mini, local CPU", "inkling2mini-default", None, "Inkling CPU", "inkling"),
    ("Inkling 2 Mini, Colab L4", "inkling2mini-colab-l4", None, "Inkling Colab", "inkling"),
    ("Inkling 2 Mini, Colab L4 (63,488 cap)", "inkling2mini-colab-l4-64k", None, "Inkling Colab 64k", "inkling"),
]

ONE_PASS_CFG = {m[1] for m in MODELS if m[4] == "bopen"}  # one pass: p01-p15 repeat 1 only (PLAN.md deviation 37c)


def _json_rows(path, *, parse_float=None):
    rel = os.path.relpath(path, ROOT)
    try:
        lines = jsonl_lines(read_regular(path))
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"price_speed: cannot read {rel}: {exc}")
    rows = []
    for no, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line) if parse_float is None else json.loads(line, parse_float=parse_float)
        except (ValueError, RecursionError) as exc:
            raise SystemExit(f"price_speed: {rel}:{no}: invalid JSON: {exc}")
        if not isinstance(row, dict):
            raise SystemExit(f"price_speed: {rel}:{no}: invalid JSON: expected an object")
        rows.append(row)
    return rows


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) != float("inf")


def _rerun_rows(path, cfg, repeats):
    """Rerun rows as cells on one lane: the keys the tables index directly, on this config only."""
    rel = os.path.relpath(path, ROOT)
    rows = []
    for no, r in enumerate(_json_rows(path), 1):
        miss = [k for k in ("problem", "repeat", "config", "passed", "wall_s") if k not in r]
        if miss:
            raise SystemExit(f"price_speed: {rel}:{no}: rerun row missing {', '.join(miss)}")
        if (not isinstance(r["problem"], str) or not isinstance(r["config"], str)
                or not isinstance(r["repeat"], int) or isinstance(r["repeat"], bool)
                or not isinstance(r["passed"], bool) or not _number(r["wall_s"])):
            raise SystemExit(f"price_speed: {rel}:{no}: rerun row has invalid field types")
        if r["problem"] and r["config"] == cfg and r["repeat"] in repeats and not r.get("is_error"):
            rows.append(r)
    return rows


def rows():
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "results", "*.jsonl"))):
        for r in _json_rows(f):
            config, repeat, problem = r.get("config"), r.get("repeat"), r.get("problem")
            if repeat is not None and (not isinstance(repeat, int) or isinstance(repeat, bool)):
                raise SystemExit(f"price_speed: {os.path.relpath(f, ROOT)}: repeat must be an integer")
            if config is not None and not isinstance(config, str):
                raise SystemExit(f"price_speed: {os.path.relpath(f, ROOT)}: config must be a string")
            if problem is not None and not isinstance(problem, str):
                raise SystemExit(f"price_speed: {os.path.relpath(f, ROOT)}: problem must be a string")
            if problem and repeat in ({1} if config in ONE_PASS_CFG else REPS) and not r.get("is_error") and "wall_s" in r and "passed" in r and "config" in r and r.get("phase") != "warmup":
                if not isinstance(r["passed"], bool) or not _number(r["wall_s"]):
                    raise SystemExit(f"price_speed: {os.path.relpath(f, ROOT)}: invalid passed or wall_s")
                out.setdefault(config, {})[(problem, repeat)] = r
    # Ergo's cut-off cells were rerun once at the documented maximum (PLAN.md deviation 38); the rerun row replaces its cell.
    for r in _rerun_rows(os.path.join(ROOT, "reruns", "2026-12-03", "ergo-caprerun-function.jsonl"), "ergo10-default", REPS):
        out["ergo10-default"][(r["problem"], r["repeat"])] = r
    for r in _rerun_rows(os.path.join(ROOT, "reruns", "2026-12-03", "inkling-colab-l4-64k-function.jsonl"), "inkling2mini-colab-l4-64k", {1}):
        out.setdefault(r["config"], {})[(r["problem"], r["repeat"])] = r
    return out


def cost(r, fam=None):
    """API list-price equivalent in dollars, or None where no list price is on record."""
    if str(r.get("cost_kind", "")).startswith("measured") and r.get("cost_usd") is not None:
        return r["cost_usd"]
    if r.get("model") in PUBLIC and r.get("in_tok") is not None:
        pi, po, _ = PUBLIC[r["model"]]
        cached = r.get("cached_tok") or 0
        p = PRICES.get(r["model"], {})
        # Reuse prices.json's cached rate only on the same price basis: Ergo's entry is the unverified $1.00
        # operator price, while the run is priced at the US $1.10 list price, so its cached tokens stay at $1.10.
        pci = p["cached_input"] if p.get("input") == pi and p.get("cached_input") is not None else pi
        # agy reports input_tokens apart from cache_read_tokens; other lanes already include cached tokens in in_tok.
        fresh = r["in_tok"] if r.get("cli") == "agy" else r["in_tok"] - cached
        return (fresh * pi + cached * pci + r["out_tok"] * po) / 1e6
    if fam in PRICES and r.get("in_tok") is not None:
        p = PRICES[fam]; k = 2.0 if "fast" in r["config"] else 1.0
        fresh = r["in_tok"] - (r.get("cached_tok") or 0)
        return k * (fresh * p["input"] + (r.get("cached_tok") or 0) * p["cached_input"] + r["out_tok"] * p["output"]) / 1e6
    return None


def stats(rs, fam=None):
    if not rs: return None
    w = [r["wall_s"] for r in rs]; c = [cost(r, fam) for r in rs]
    t_in = [r["in_tok"] for r in rs if r.get("in_tok")]
    rs_tok = [r for r in rs if r.get("out_tok")]
    t_out = [r["out_tok"] for r in rs_tok]
    t_reas = [r["reasoning_tok"] for r in rs_tok if r.get("reasoning_tok") is not None]
    tps = [r["out_tok"] / r["wall_s"] for r in rs if r.get("out_tok") and r.get("wall_s")]
    cut = sum(r.get("finish_reason") == "length" for r in rs)
    capped = any(r.get("max_tokens") for r in rs)
    finished = len(rs) - cut
    passed = sum(bool(r["passed"]) for r in rs if r.get("finish_reason") != "length")
    return dict(n=len(rs), capped=capped, k=passed, cut=cut, cutp=span(r["problem"] for r in rs if r.get("finish_reason") == "length"), fin=finished, rate=passed / finished if finished else None, med=st.median(w), p90=p90(w),
                tps=st.median(tps) if tps else None, med_out=st.median(t_out) if t_out else None, med_reas=st.median(t_reas) if t_reas else None,
                usd=(sum(c) / len(c)) if all(x is not None for x in c) else None,
                tin=st.mean(t_in) if t_in else None, tout=st.mean(t_out) if t_out else None, maxout=max(t_out) if t_out else None,
                caps=sorted({r["max_tokens"] for r in rs if r.get("max_tokens")}), lanes=sorted({r.get("lanes") for r in rs}), cfg=rs[0]["config"], model=rs[0].get("model"))


def _json(name):
    path = os.path.join(ROOT, "results", name)
    try:
        return json.loads(read_regular(path))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise SystemExit(f"price_speed: cannot read results/{name}: {exc}")


def gemini_ca(cfg):
    """(CA$ per call, arithmetic text) from the recorded weekly quota points; rough, shared account, 1-point resolution."""
    if cfg == "neon-medium":
        r = _json("2026-11-25-agy-quota.json")["readings"]; a, b, calls = r["19:21Z"]["weekly"], r["21:11Z"]["weekly"], 60
        src = "2026-11-25-agy-quota.json: neon-medium 60 calls, weekly 19:21Z to 21:11Z"
    else:
        r = _json("2026-11-26-agy-quota-r3.json")["readings"]; a, b, calls = r["22:17Z"]["weekly"], r["22:28Z"]["weekly"], 48
        src = "2026-11-26-agy-quota-r3.json: argon-medium 48 calls, weekly 22:17Z to 22:28Z"
    week = GOOGLE_PLAN * 12 / 52
    return week * (a - b) / 100 / calls, f"{src}, {a}% to {b}% = {a - b} points; CA${GOOGLE_PLAN} x 12 / 52 = CA${week:.2f} a week; x {a - b}% / {calls} calls"


def codex_quota(cfg):
    """(points, calls) for the Codex weekly window, from the before/after reads; None where none was read."""
    q = _json("2026-12-02-codex62-quota.json")
    for key, calls in (("sol62-high-fast", 75),):
        if cfg == key:
            b = next(x for x in q if x["label"] == "before " + key); a = next(x for x in q if x["label"] == "after " + key)
            return a["primary"]["used_percent"] - b["primary"]["used_percent"], calls
    return None


def subscription(kind, cfg):
    if kind == "claude": return "plan price assumed (see notes); no per-task figure"
    if kind == "devin": return "free tier; tokens not reported"
    if kind in ("bedrock", "bopen"): return "pay per token; no subscription" if cfg.startswith("subq") else "pay per token on AWS; no subscription"
    if kind == "inkling": return "own hardware or Colab units; not metered"
    if kind == "gemini":
        ca, _ = gemini_ca(cfg); return f"CA${ca:.4f} per call (assumed; arithmetic in notes)"
    q = codex_quota(cfg)
    return "plan price assumed (see notes); " + ("weekly quota burned: %d points over %d calls (rough, shared login)" % q if q else ("quota burn not separable: shared window, PLAN.md deviation 35" if cfg != "terra61-low-fast" else "quota burn not read"))


def api_basis(kind, model):
    if kind == "claude": return "CLI total_cost_usd"
    if model in PUBLIC:
        pi, po, _ = PUBLIC[model]
        pci = PRICES.get(model, {}).get("cached_input", pi) if model.startswith("subq") else pi
        cached = f"; cached input ${pci:g} per 1M" if pci != pi else ""
        return f"tokens x ${pi:g} in / ${po:g} out per 1M{cached}" + (" (US CRIS)" if kind == "bedrock" else (" (provider list)" if model.startswith("subq") else " (AWS list)") if kind == "bopen" else " (unverified: page summarizer, 2026-12-03, no saved copy)" if kind == "gemini" else "")
    if kind == "codex": p = PRICES[model]; return f"tokens x ${2 * p['input']:g} in / ${2 * p['output']:g} out per 1M (list x2 Fast)"
    return "none: tokens not reported" if kind == "devin" else "none: no list price"


def bedrock_spend_note():
    # Count raw function calls, not the table cells that replace old attempts with reruns.
    calls = 0
    total = Decimal(0)
    for folder in ("results", "reruns"):
        for path in glob.glob(os.path.join(ROOT, folder, "**", "*-function.jsonl"), recursive=True):
            for row in _json_rows(path, parse_float=Decimal):
                if row.get("cli") == "bedrock":
                    calls += 1
                    total += row["cost_usd"]
    if ROOT not in sys.path: sys.path.insert(0, ROOT)  # run as a script, the repo root is not on the path
    from analysis import dataset  # lazy: dataset imports this module
    led = [(k, u) for _, kind, k, u in dataset.spend_ledger() if kind == "bedrock"]
    every, every_calls = sum(Decimal(str(u or 0)) for _, u in led), sum(k for k, _ in led)
    assert every_calls > calls and every > total, "the main page's Bedrock total counts calls outside the function files"
    return (f"Recorded Bedrock function-call cost (stored list-price estimate): ${total:.2f} across {calls:,} calls, original attempts and reruns included. "
            f"The main page's Bedrock total is ${every:.2f}: it also counts {every_calls - calls} probe call{'s' if every_calls - calls != 1 else ''}.")


def sources():
    import re
    v = lambda m: re.search(r"(https\S+?),\s*(\d{4}-\d\d-\d\d)", PRICES[m]["verified"]).groups()
    return [
        "Claude: the CLI's `total_cost_usd`. It is an API list-price equivalent, because we pay a subscription. Prices: https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-02.",
        "Ergo: " + PUBLIC["us.amazon.ergo-1.0"][2] + ". Tokens are the stored ones; the dollars use the first-run calls plus the 10 cap-rerun calls of PLAN.md deviation 38.",
        bedrock_spend_note(),
        "Gemini Neon and Argon: Standard list $3 / $15 and $4 / $20 per 1M, https://ai.google.dev/gemini-api/docs/pricing. Unverified: read through a page summarizer on 2026-12-03, no saved copy. Thinking tokens bill as output. No cached-input discount is applied, so these are upper bounds.",
        "Codex: `results/prices.json` x2 for Fast, each model's own source and date: " + "; ".join(f"{m} {v(m)[0]} ({v(m)[1]})" for m in ("gpt-6.2-sol", "gpt-6.1-terra", "gpt-6.2-astra")) + ".",
        "Subscription basis is assumed. Google AI Pro is CA$26.99 a month; CA$30.50 was charged on 2026-11-25 with tax (both in `results/2026-11-25-agy-quota.json`). Claude and Codex plan prices are not in the repo. The operator said about $20 or $100 a month on 2026-12-03. Only Devin Free is free.",
    ]


def gemini_note():
    """Lines: one rough-basis sentence, then one per model."""
    return ["Gemini subscription arithmetic is rough: quota reads are +-1 point, and the shared account pushes the figure up."] + [f"{n.split(' (')[0]}: {gemini_ca(c)[1]}." for n, c, _f, _sh, k in MODELS if k == "gemini"]


def cap_text(kind, s):
    if kind == "bedrock": return "131,072, the documented max (first run 32,000; its cut cells were rerun once)"
    if kind == "bopen" and not s["caps"]: return "none sent: SubQ documents no maximum (4M window shared with input)"
    if kind == "bopen": return "%s on every graded call, none cut (later calls would use the documented max minus 2,048, PLAN.md 37b)" % ("{:,}".format(max(s["caps"])) if s.get("caps") else "?")
    if kind == "inkling": return "{:,}".format(max(s["caps"]))
    return "none set" + (f"; largest reply {s['maxout']:,}" if s["maxout"] else "; tokens not reported")


def pareto(pts):
    """Names not dominated on (pass rate up, $ down, median s down) among eligible points."""
    e = [p for p in pts if p["elig"]]
    dom = lambda a, b: a["pass"] >= b["pass"] and a["usd"] <= b["usd"] and a["med"] <= b["med"] and (a["pass"], a["usd"], a["med"]) != (b["pass"], b["usd"], b["med"])
    return {p["name"] for p in e if not any(dom(q, p) for q in e)}


NOTES = """## Not measured, and why

- **Cap-limited (Ergo-1.0, Inkling):** calls that ended with `finish_reason=length` hit the output cap, so they measure the cap, not the model. They are not counted as losses and stay out of the frontier. The cut cells are named beside each rate: they are the hardest problems, so a finished-call rate is not like-for-like with a row that finished every problem. The full report applies the same rule to Inkling (PLAN.md deviation 44). Ergo's first run used a 32,000 cap; its 7 cut cells in this set were rerun once at the documented 131,072 and replace the old cells here (one, p11 repeat 2, was cut again). Inkling’s separate Colab L4 rerun uses a 63,488 cap; one call was cut again.
- **Wall-clock kills:** Qwen3.8 (two rows, 1800 s) and Grok 4.7 high p12 r5 (1200 s) were stopped by the harness, not graded on merit. Neither lane is in this table.
- **Devin SWE-2.1: not measured.** `devin --model swe-2-1-low` returned `Error: Upgrade to Pro to access this model (https://devin.ai/pricing)` on 2026-11-25 and 2026-12-02 (PLAN.md deviation 28). Only SWE-2 Flash runs on the free tier.
- **SubQ Savant 1.4 transport:** 5 non-streaming first attempts were dropped by the gateway at exactly 340.0 s (the cause is not shown; the reruns took 34 to 316 s) (5 `RemoteDisconnected`, 1 HTTP 502 of 15 cells, infrastructure faults, not wrong answers). Those 6 cells reran once over streaming (PLAN.md deviation 40); the other 9 stayed non-streaming. Seconds mix both transports. No output cap was sent (none documented) and every call ended `stop`.
- **Grok 4.x:** not rerun, not in this table. Other recent models (Hydrogen, Carbon, other GPT-6.2 efforts, Luna) are left out to keep it small; see `docs/REPORT.md`.

## Read this before comparing

- **Standard library only was not in the prompt.** Answers run on the grading host's Python, which has no third-party packages. One answer in this table failed only on `import sortedcontainers` (DeepSeek V3.2, p15); it finished, so it stays a graded miss. `docs/REPORT.md` (Where conditions differed) names both such rows and gives the run conditions lane by lane.
- **Output caps.** Ergo, Inkling and the five open-weights models set one; SubQ sends none (none documented); the CLI lanes none. The CLI lanes do not record finish_reason, so "no cap hit" there rests on the largest reply shown, not on a stop reason.
- **Unequal footing.** Time depends on calls in flight (last column). Astra ran 12 at once as the Codex weekly window closed (PLAN.md deviation 35). Ergo time is HTTP time with no CLI start-up. n differs per row (shown).
- **Same model, different harness.** luna-low moved 11 of 60 rows (36/60 to 47/60), haiku-low 3 of 60 (57/60 to 60/60). The file's own rule reads NOT 'yes' (`results/appendix/harness_bias.md`).
- **Dollars are on two bases.** API list-price equivalent is the common basis. Claude is the CLI's own figure; Ergo, Gemini and Codex are stored tokens x list price. Subscription basis is assumed, per row. Codex plan price is not in the repo.
"""


def tables(data=None):
    """(res rows, dollar rows, res dict) as plain cells; the Ergo page and this file render the same ones."""
    data = data or rows(); res = {}
    for _name, cfg, fam, _short, _kind in MODELS:
        d = data.get(cfg, {})
        main_, hard = [], []
        for (p, _), r in d.items():
            try:
                n = int(p[1:3])
            except (TypeError, ValueError):
                raise SystemExit(f"price_speed: {cfg} problem {p!r} is not a ladder id (p01-p15)")
            (main_ if n <= 12 else hard).append(r)
        res[cfg] = (stats(main_, fam), stats(hard, fam))
    return res


def fin(s, *, rates=False):
    if not s: return "not run"
    cut = f"; {s['cut']} cut at cap ({s['cutp']}), not measured" if s["cut"] else ""  # the cut cells are named: they are the hardest ones
    if s["fin"] == 0: return "none finished" + cut
    if rates: return f"{s['rate']:.1%} ({s['k']}/{s['fin']}){cut}"
    if not s["cut"] and not s["capped"]: return f"{s['k']}/{s['n']}"
    return f"{s['fin']} finished, {s['k']} passed" + cut


def fmt_toks(s):
    if s["med_out"] is None: return "—"
    if s["med_reas"] is not None: return f"{s['med_out']:,.0f} ({s['med_reas']:,.0f})"
    return f"{s['med_out']:,.0f} (—)"


def result_rows(res, *, rates=False):
    out = []
    for name, cfg, _fam, _short, kind in MODELS:
        m, h = res[cfg]
        n = f"{m['n']}" + (f" + {h['n']}" if h else "")
        tps = f"{m['tps']:.1f}" if m["tps"] is not None else "—"
        out.append([name + (" (cap-limited, not comparable)" if kind == "inkling" and cfg != "inkling2mini-colab-l4-64k" else ""), n, fin(m, rates=rates), fin(h, rates=rates), f"{m['med']:.1f}", f"{m['p90']:.1f}", tps, fmt_toks(m), cap_text(kind, m), ",".join(map(str, m["lanes"]))])
    return out


def dollar_rows(res):
    out = []
    for name, cfg, _fam, _short, kind in MODELS:
        m = res[cfg][0]
        usd = f"${m['usd']:.4f}" if m["usd"] is not None else "no price"
        if m["cut"]: usd += " (cap-limited)"
        out.append([name, usd, api_basis(kind, m["model"]), subscription(kind, cfg)])
    return out


def review_track(reviewer):
    """The reviewer track that landed (PLAN.md deviation 38): one pass over 12 graded answers, 6 failing and 6 passing, from reruns/2026-12-03/review-<reviewer>.jsonl."""
    rr = _json_rows(os.path.join(ROOT, "reruns", "2026-12-03", f"review-{reviewer}.jsonl"))
    bad = [r for r in rr if r["truth"] == "fails"]; good = [r for r in rr if r["truth"] != "fails"]
    caught = sum(r["result"] == "catch" for r in bad); alarms = sum(r["result"] == "false alarm" for r in good)
    assert len(rr) == len(bad) + len(good) and caught + sum(r["result"] == "missed" for r in bad) == len(bad) and alarms + sum(r["result"] == "correct accept" for r in good) == len(good)
    return (f"one pass over {len(rr)} graded answers (PLAN.md deviation 38): caught {caught} of {len(bad)} failing ones, {alarms} false alarm on the {len(good)} passing ones. "
            f"n={len(rr)}, so a first look, not a rate")


FIT = {  # only where the repo supports it; everything else is "not measured"
    "bedrock": "after the rerun at the 131,072 maximum only one call is still cut (p11), and it is not measured; the first run at 32,000 had cut 7 of 45. Reviewer fit, " + review_track("ergo"),
    "bopen": "one pass (n=12 + 3), so a gap of one or two tries is noise. Not measured: reviewer fit, repeat stability",
    "inkling": "finishes easy tasks; the rest hit the 12,288-token cap. Lane stopped; fit not measured",
    "inkling-cpu": "finishes easy tasks; the rest hit the 12,288-token cap. Retries on this local CPU lane went up to 16,384 and 24,576 (the 16,384 config is inkling2mini-medium16k): 5 passed (p06, p09, p10, p13, p14), p15 finished and failed, p11 and p12 cut again. Lane stopped; fit not measured",
}
FIT_CFG = {"inkling2mini-default": FIT["inkling-cpu"], "inkling2mini-colab-l4-64k": "Good for: 13 of 15 coding tasks passed in one try, including two L7 tasks. How it fails: p06 crashed; p15 hit the cap and was not measured. Delegate: one-pass coding results only; repeat stability not measured. Reviewer, " + review_track("inkling") + "."}
WORDS = {"wrong": "wrong answer", "crash": "crashed", "timeout": "timed out", "no_code": "no code"}


def fit_rows(data):
    out = []
    for name, cfg, _fam, _short, kind in MODELS:
        c = {}; cut = 0
        for r in data[cfg].values():
            if not r["passed"]:
                if r.get("finish_reason") == "length": cut += 1; continue
                w = WORDS.get(r["outcome"], r["outcome"])
                c[w] = c.get(w, 0) + 1
        miss = ", ".join(f"{v} {k}" for k, v in sorted(c.items())) or "no misses on this set"
        out.append([name, miss, f"{cut} cut at cap, not measured" if cut else "none", FIT_CFG.get(cfg) or FIT.get(kind) or "not measured"])
    return out


def md(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def main(argv=None, output=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", help="write the report to this file instead of stdout")
    if isinstance(argv, (str, os.PathLike)):
        if output is None:
            output = os.fspath(argv)
        argv = None
    args = parser.parse_args([] if argv is None else argv)
    output = args.output if output is None else output
    res = tables()
    L = ["# Price and speed: Claude 5.5 against the new lanes (2026-12-03)", "",
         "Function track, repeats 1-3. Main = p01-p12 (n=36 per model; Inkling, SubQ and the five Bedrock open-weights models n=12, one pass), L7 = p13-p15 (n=9; those rows n=3), hidden-test grading. Rows from `results/*.jsonl`, with Ergo's 10 cut cells replaced by their reruns and a separate Inkling 63,488-cap row from `reruns/2026-12-03/`; regenerate with `python3 tools/price_speed.py > docs/PRICE_SPEED.md`.", "",
         "## Results", "", md(["model", "n main + L7", "main", "L7", "median s", "p90 s", "median tok/s", "median out tok (reas.)", "max output cap", "lanes in flight"], result_rows(res)), "",
         "## Dollars per task, by basis", "", md(["model", "API list-price equivalent per task, main ladder only (mean)", "basis", "subscription basis (assumed)"], dollar_rows(res)), "",
         "## Fit and failure mode", "", md(["model", "misses (n as in Results)", "cut at cap", "fit"], fit_rows(rows())), "",
         "Sources and dates:", "", *["- " + x for x in sources()], *["- " + x for x in gemini_note()], "", "Dollar means include capped calls for the capped rows.", "", NOTES]
    text = "\n".join(L) + "\n"
    if output:
        from bench.run import write_file_atomic
        write_file_atomic(output, text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main(sys.argv[1:])
