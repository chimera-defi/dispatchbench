"""Draw the report charts as plain SVG from results/dataset.json. Standard library only; no model calls."""
import argparse
import math
import os
import re
import stat
import sys
import textwrap
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from bench.fsutil import read_regular
from analysis import configs, dataset
from bench.fsutil import read_regular
from analysis.labels import DISP, TESTS, plabel
OUT = os.path.join(ROOT, "results", "report", "charts")
FONT = "font-family='var(--font-body, Inter, system-ui, sans-serif)'"
INK, MUTED, GRID, PLATE = "var(--fg)", "var(--muted)", "var(--line)", "var(--panel)"
HOST_AGENTS_MD = dataset.HOST_AGENTS_MD
BADC, WARNC = "var(--bad)", "var(--warn)"


def ergo_chart(facts):
    """The same interactive price/speed scatter on the front and Ergo pages."""
    data = facts["ergo_chart_json"].replace("</", "<\\/")
    note = escape(facts["ergo_chart_note"])
    script = read_regular(os.path.join(ROOT, "docs", "page", "ergo_chart.js")).strip()
    return f'''<script type="application/json" id="ergo-chart">{data}</script>
<div class="chart"><h3>Pick two axes</h3>
<p class="sub">{note}</p>
<div class="ergo-ctl"><label>Across <select id="ergo-x"></select></label><label>Up <select id="ergo-y"></select></label></div>
<div id="ergo-plot" role="img" aria-label="Scatter chart of the priced models, with selectable axes and a dashed efficient line"></div>
<div class="ergo-key" id="ergo-key"></div></div>
<script>
{script}
</script>'''


def FAMILY(c):
    """One family token shared by charts, grids, chips and table swatches."""
    if "+" in c or c.startswith("pipeline "): return "var(--pipeline)"
    if c.startswith("ergo"): return "var(--data-other)"  # Amazon: its own vendor, so the neutral data colour rather than another family's
    for prefix, token in (("hetzner", "hetzner"), ("inkling", "inkling"), ("grok", "grok"), ("devin", "devin"), ("hydrogen", "gemini"), ("neon", "gemini"), ("carbon", "gemini"), ("argon", "gemini"), ("orch-neon", "gemini"), ("gemini", "gemini"), ("agy-", "gemini"),
                          ("haiku", "claude"), ("sonnet", "sonnet"), ("opus", "claude"),
                          (("sol56", "luna56", "terra56", "terra/"), "codex56")):
        if c.startswith(prefix): return f"var(--{token})"
    return "var(--codex)"


# Per-label vertical offsets so neighbouring points' labels do not collide.
LABEL_DY = {"luna-low": 18, "luna-low-bare": 18, "sol61-medium": 18, "sol56-high": 18}  # the 100% row holds three configs
LABEL_LEFT = {"haiku-low", "sonnet-medium"}  # left of the point, clear of luna-high and the 100% row
def hexagon(x, y, r):
    """Flat-top hexagon points: Grok's own mark, distinct from every other series' shape."""
    return " ".join(f"{x + r * math.cos(math.radians(a)):.1f},{y + r * math.sin(math.radians(a)):.1f}" for a in range(0, 360, 60))


def grok_mark(x, y, r=10):
    return f"<polygon points='{hexagon(x, y, r)}' fill='var(--grok)' stroke='var(--panel)' stroke-width='1.5'/>"


def token_style():
    """Exact canonical bundle for standalone charts and the share-card source."""
    return "<style>" + read_regular(os.path.join(ROOT, "docs", "page", "tokens.css")).strip() + "</style>"


def svg(w, h, body, x=0, y=0):
    origin = f" x='{x}' y='{y}'" if x or y else ""
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='{x} {y} {w} {h}' width='{w}' height='{h}' {FONT} font-size='12'>"
            f"<rect{origin} width='{w}' height='{h}' fill='{PLATE}'/>{''.join(body)}</svg>\n")


def text(x, y, s, size=12, anchor="start", fill=INK, weight="normal", rotate=None):
    t = f" transform='rotate({rotate} {x} {y})'" if rotate else ""
    return f"<text x='{x:.1f}' y='{y:.1f}' font-size='{size}' text-anchor='{anchor}' style='fill:{fill};' font-weight='{weight}'{t}>{escape(str(s))}</text>"


def attr(s):
    return escape(str(s), {'"': "&quot;"})


def log_ticks(lo, hi):
    out = []
    for e in range(math.floor(math.log10(lo)), math.ceil(math.log10(hi)) + 1):
        for m in (1, 2, 5):
            v = m * 10 ** e
            if lo <= v <= hi: out.append(v)
    return out


def log_scale(x0, x1, L, W, R):
    """Log-scale X mapping for the value range x0..x1 onto the plot width."""
    return lambda v: L + (math.log(v) - math.log(x0)) / (math.log(x1) - math.log(x0)) * (W - L - R)


def hgrid(y, x2, label, L):
    """One horizontal gridline from L to x2 with its tick label."""
    return [f"<line x1='{L}' x2='{x2}' y1='{y:.1f}' y2='{y:.1f}' stroke='{GRID}'/>", text(L - 8, y + 4, label, 11, "end", MUTED)]


def log_x_axis(X, x0, x1, T, bottom, mid, label):
    """Vertical gridlines at the log ticks, their dollar labels, and the axis title centred at mid."""
    b = []
    for v in log_ticks(x0, x1):
        b += [f"<line x1='{X(v):.1f}' x2='{X(v):.1f}' y1='{T}' y2='{bottom}' stroke='{GRID}'/>", text(X(v), bottom + 18, dataset.usd(v, tick=True), 11, "middle", MUTED)]
    return b + [text(mid, bottom + 38, label, 12, "middle", MUTED)]


def leader(x, y, lx, ly, col):
    """Thin line from a mark to its moved label."""
    return f"<line x1='{x:.1f}' x2='{lx:.1f}' y1='{y + (6 if ly > y else -6):.1f}' y2='{ly + (-3 if ly > y else 3):.1f}' stroke='{col}' stroke-width='1' opacity='0.6'/>"


def dodge(x, y, taken):
    """Shift x right in steps of 18 until no taken mark is within 14."""
    step = 0
    while any(math.dist((x + step, y), p) < 14 for p in taken):
        step += 18
    return x + step


def visible(d):
    """The configs of one section that charts do not hide."""
    return {c: v for c, v in (d or {}).items() if c not in configs.CHART_HIDDEN}


def plotted(d):
    """The visible configs that have a cost per pass."""
    return {c: v for c, v in visible(d).items() if v.get("usd_per_pass")}


def free_spot(candidates, x, y, tw, boxes, taken, bottom, xmin=96, right=754, top=30, pad=8, beside=0):
    """First (dx, dy, anchor) offset whose label box stays inside the plot, clear of other label boxes and of every mark but the one
    at (x, y). `beside` also keeps a label out of the slot level with another mark and within that many px of it, where it would
    read as that mark's own label. Returns (label x, label y, anchor, box), or None."""
    for dx, dy, anchor in candidates:
        lx, ly = x + dx, y + dy
        left = lx - tw if anchor == "end" else lx
        rect = (left, ly - 12, left + tw, ly + 3)
        if rect[0] < xmin or rect[2] > right or rect[1] < top or rect[3] > bottom: continue
        if any(not (rect[2] < q[0] or rect[0] > q[2] or rect[3] < q[1] or rect[1] > q[3]) for q in boxes): continue
        if any(math.hypot(cx - x, cy - y) > 1 and rect[0] < cx + pad and rect[2] > cx - pad and rect[1] < cy + pad and rect[3] > cy - pad for cx, cy in taken): continue
        if beside and any(math.hypot(cx - x, cy - y) > 1 and abs(ly - 4.5 - cy) < 7 and rect[0] < cx + beside and rect[2] > cx - beside for cx, cy in taken): continue
        return lx, ly, anchor, rect


def nearest_free_spot(x, y, tw, boxes, taken, bottom):
    """The closest in-bounds label slot on a 3 px grid, clear of other labels and every mark but its own."""
    grid = [(lx, ly) for ly in range(42, math.floor(bottom - 3) + 1, 3)
            for lx in range(96, math.floor(754 - tw) + 1, 3)]
    grid.sort(key=lambda p: math.hypot(p[0] - x, p[1] - y))
    candidates = [(lx - x, ly - y, "start") for lx, ly in grid]
    for pad in (8, 4):
        spot = free_spot(candidates, x, y, tw, boxes, taken, bottom, pad=pad)
        if spot is not None: return spot
    return free_spot(candidates, x, y, tw, [], [], bottom)  # in bounds at least: no free clear slot exists


def pareto_chart(s):
    cfg = {c: v for c, v in s["configs"].items() if v["usd_per_pass"]}
    extra = plotted(s.get("exploratory"))  # exploratory, not on the pre-registered frontier
    allc = {**cfg, **extra}
    # Grok is drawn on the same scale, never used to set it, and never joins the frontier.
    # grok47-medium ran p01-p06 only, so it stays off the plot.
    grok = plotted(s.get("grok"))
    W, H, L, R, T, B = 760, 480, 96, 30, 50, 80
    xs = [v["usd_per_pass"] for v in allc.values()]
    x0, x1 = min(xs) / 1.6, max(xs) * 1.6; y0 = 0.5
    X = log_scale(x0, x1, L, W, R)
    Y = lambda p: H - B - (p - y0) / (1 - y0) * (H - T - B)
    b = [text(L, 24, "Pass rate vs cost per passing solution (main ladder p01-p12, x log)", 14, weight="600")]
    for p in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        b += hgrid(Y(p), W - R, f"{100 * p:.0f}%", L)
    b += log_x_axis(X, x0, x1, T, H - B, (L + W - R) / 2, "$ per passing call")
    b.append(text(26, (T + H - B) / 2, "pass rate (12 problems × 5 attempts)", 12, "middle", MUTED, rotate=-90))
    front = s["pareto"]
    if len(front) > 1:
        pts = " ".join(f"{X(cfg[c]['usd_per_pass']):.1f},{Y(cfg[c]['pass_at_1']):.1f}" for c in front)
        b.append(f"<polyline points='{pts}' fill='none' stroke='{INK}' stroke-width='1.5' stroke-dasharray='5 4'/>")
    taken, label_boxes, pending = [], [], []
    for c, v in allc.items():
        x, y = X(v["usd_per_pass"]), Y(v["pass_at_1"]); on = c in front; hollow = "-fast" in c
        taken.append((x, y))
        lo, hi = v["ci95_plot"]
        col = FAMILY(c)
        b.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{Y(max(lo, y0)):.1f}' y2='{Y(hi):.1f}' stroke='{col}' stroke-width='2' opacity='0.35'/>")
        if hollow:
            b.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='5.5' fill='{PLATE}' stroke='{col}' stroke-width='2'/>")
        else:
            b.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{7 if on else 5.5}' fill='{col}' stroke='{INK if on else PLATE}' stroke-width='1.5'/>")
        right = x > W - R - 170 or c in LABEL_LEFT
        rate = f"{v['passes']}/{v['n']} finished; $ of finished calls only" if v.get("not_measured") else f"{100 * v['pass_at_1']:.0f}%"
        label = f"{DISP(c)} ({rate}){' *' if v['cost_kind'] == 'proxy' else ''}{', exploratory' if c in extra else ''}"
        pending.append((c, x, y, right, label, hollow, col, on))
    grok_pts = []
    for c, v in grok.items():
        y = Y(v["pass_at_1"])
        x = dodge(X(v["usd_per_pass"]), y, taken)  # only this mark moves; the series it collided with stays put
        taken.append((x, y))
        grok_pts.append((c, x, y, v))
    # Labels go down after every mark is known. Each takes its preferred spot, else the nearest free one (a leader joins a
    # moved label to its mark); no label box may touch another label box or a mark.
    for c, x, y, right, label, hollow, col, _on in sorted(pending, key=lambda r: (not r[7], r[2], r[1])):
        tw = 6.4 * len(label)
        pref = LABEL_DY.get(c, -8)
        candidates = [(-10 if side else 10, dy, "end" if side else "start")
                      for dy in [pref] + [d for k in range(1, 26) for d in (pref - 14 * k, pref + 14 * k)] for side in (right, not right)]
        spot = free_spot(candidates, x, y, tw, label_boxes, taken, H - B + 4)
        if spot is None:
            spot = nearest_free_spot(x, y, tw, label_boxes, taken, H - B + 4)
        if spot is None: continue
        lx, ly, anchor, rect = spot
        label_boxes.append(rect)
        if abs(ly - y) >= 20 or abs(lx - x) > 10: b.append(leader(x, y, lx, ly, col))
        b.append(text(lx, ly, label, 11, anchor, MUTED if hollow else INK))
    for c, x, y, v in grok_pts:
        lo, hi = v["ci95_plot"]
        col = FAMILY(c)
        b.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{Y(max(lo, y0)):.1f}' y2='{Y(hi):.1f}' stroke='{col}' stroke-width='2' opacity='0.35'/>")
        b.append(grok_mark(x, y))
        rate = f"{v['passes']}/{v['n']} finished; $ of finished calls only" if v.get("not_measured") else f"{100 * v['pass_at_1']:.0f}%"
        label = f"{DISP(c)} ({rate})"
        tw = 6.4 * len(label)
        spot = free_spot(((10, -8, "start"), (-10, -8, "end"), (10, 14, "start"), (-10, 14, "end"),
                          (10, -22, "start"), (-10, 28, "end"), (-10, 32, "end"), (10, 28, "start"),
                          (-10, 42, "end"), (-10, 56, "end"), (-10, 68, "end")), x, y, tw, label_boxes, taken, H - B)
        if spot is None:
            spot = nearest_free_spot(x, y, tw, label_boxes, taken, H - B)
        if spot is None: continue
        lx, ly, anchor, rect = spot
        label_boxes.append(rect)
        if abs(ly - y) >= 20 or abs(lx - x) > 10: b.append(leader(x, y, lx, ly, col))  # the 100% row is already full, so a moved Grok label keeps a leader
        b.append(text(lx, ly, label, 11, anchor, INK))
    b.append(text(L, H - 10, "Dashed: best trade-offs. Bars: 95% CI. Solid: normal speed; hollow: fast mode. * Codex cost is proxy.", 10, fill=MUTED))
    note = (s.get("facts") or {}).get("grok_chart_note", "")
    if note:
        lines = textwrap.wrap(note, (W - L) // 6)
        b.extend(text(L, H + 8 + i * 12, line, 10, fill=MUTED) for i, line in enumerate(lines))
        return svg(W, H + 10 + 12 * len(lines), b)
    return svg(W, H, b)


MIN_PASS = dataset.MIN_PASS
PURPLE = "var(--frontier)"


def cost_time_chart(s):
    """$ per pass against median latency, function track L1-L6. The frontier is drawn over configs at or above MIN_PASS
    pass@1: among those, the ones no other config beats on both cost and time."""
    from analysis.dataset import speed_dominates
    allc = {**{c: v for c, v in s["configs"].items() if v["usd_per_pass"]}, **plotted(s.get("exploratory"))}
    pts = {c: (v["usd_per_pass"], v["latency_s"]["median"]) for c, v in allc.items()}
    ok = {c: p for c, p in pts.items() if allc[c]["pass_at_1"] >= MIN_PASS and not allc[c].get("not_measured")}
    front = [a for a, (x, y) in ok.items() if not any(speed_dominates({"x": y2, "y": x2}, {"x": y, "y": x}) for b, (x2, y2) in ok.items() if b != a)]
    front.sort(key=lambda c: pts[c][0])
    W, H, L, R, T, B = 760, 440, 96, 30, 50, 80
    xs = [p[0] for p in pts.values()]; x0, x1 = min(xs) / 1.6, max(xs) * 1.6
    y1 = math.ceil(max(p[1] for p in pts.values()) / 5) * 5 + 5
    X = log_scale(x0, x1, L, W, R)
    Y = lambda t: H - B - t / y1 * (H - T - B)
    title = "Cost per passing solution vs median latency (main ladder p01-p12, x log)"
    b = [text(L, 24, title, 14, weight="600")]
    for t in range(0, int(y1) + 1, 5):
        b += hgrid(Y(t), W - R, f"{t} s", L)
    # Grok is slower than this axis. Extra gridlines sit above it; the scale and the existing lines stay.
    grok = plotted(s.get("grok"))
    tops = []
    gmax = max((v["latency_s"]["median"] for v in grok.values()), default=0)
    if gmax > y1:
        for t in range(int(y1) + 5, math.ceil(gmax / 5) * 5 + 1, 5):
            b += hgrid(Y(t), W - R, f"{t} s", L)
            tops.append(Y(t) - 11)
    b += log_x_axis(X, x0, x1, T, H - B, (L + W - R) / 2, "$ per passing call")
    b.append(text(26, (T + H - B) / 2, "median seconds per call", 12, "middle", MUTED, rotate=-90))
    if len(front) > 1:
        b.append(f"<polyline points='{' '.join(f'{X(pts[c][0]):.1f},{Y(pts[c][1]):.1f}' for c in front)}' fill='none' stroke='{PURPLE}' stroke-width='2.5' stroke-dasharray='6 4'/>")
    lanes, taken = [], []

    def put_label(px, py, col, lab, fill):
        """Label above the mark in the first lane free of earlier labels; a stub joins a raised label to its mark. Returns the label's y."""
        w = 6.3 * len(lab)
        xl = px - 10 - w if px + 10 + w > W - R else px + 10
        lane = next(k for k in range(30) if all(abs(ly - (py - 12 - 16 * k)) >= 15 or e < xl - 6 or s0 > xl + w + 6 for s0, e, ly in lanes))
        ly = py - 12 - 16 * lane
        lanes.append((xl, xl + w, ly))
        if lane: b.append(f"<line x1='{px:.1f}' x2='{px:.1f}' y1='{py - 7:.1f}' y2='{ly + 3:.1f}' stroke='{col}' stroke-width='1' opacity='0.6'/>")
        b.append(text(xl, ly, lab, 11, fill=fill))
        return ly

    for c, (x, t) in sorted(pts.items(), key=lambda item: item[1][0]):
        hollow = "-fast" in c; px, py = X(x), Y(t)
        taken.append((px, py))
        col = FAMILY(c)
        b.append(f"<circle cx='{px:.1f}' cy='{py:.1f}' r='6' fill='{PLATE if hollow else col}' stroke='{PURPLE if c in front else col if hollow else PLATE}' stroke-width='{3 if c in front else 2 if hollow else 1.5}'/>")
        cut_label = f"{allc[c]['passes']}/{allc[c]['n']} finished; $ of finished calls only" if allc[c].get("not_measured") else f"{100 * allc[c]['pass_at_1']:.0f}%"  # a cut lane's x position leaves out its cut calls
        put_label(px, py, col, f"{DISP(c)} ({cut_label}){' *' if allc[c]['cost_kind'] == 'proxy' else ''}", MUTED if hollow else INK)
    for c, v in grok.items():  # after the other labels, so their lanes stay where they were
        py = Y(v["latency_s"]["median"])
        px = dodge(X(v["usd_per_pass"]), py, taken)
        taken.append((px, py))
        b.append(grok_mark(px, py))
        tops.append(py - 10)
        rate = f"{v['passes']}/{v['n']} finished; $ of finished calls only" if v.get("not_measured") else f"{100 * v['pass_at_1']:.0f}%"
        tops.append(put_label(px, py, FAMILY(c), f"{DISP(c)} ({rate})", INK) - 11)
    footer = textwrap.wrap(f"Purple ring: best trade-offs, pass rate ≥ {100 * MIN_PASS:.0f}%, then cost and time. Solid: normal speed; hollow: fast mode. * Codex cost is proxy.", (W - L) // 6)
    b.extend(text(L, H - 10 - 12 * (len(footer) - 1) + i * 12, line, 10, fill=MUTED) for i, line in enumerate(footer))
    note = (s.get("facts") or {}).get("grok_chart_note", "")
    pad = 0
    if note:
        lines = textwrap.wrap(note, (W - L) // 6)
        b.extend(text(L, H + 8 + i * 12, line, 10, fill=MUTED) for i, line in enumerate(lines))
        pad = 10 + 12 * len(lines)
    high = [y for y in tops if y < 24]
    if high:
        title_y = min(high) - 16
        b[0] = text(L, title_y, title, 14, weight="600")
        view_y = math.floor(title_y - 18)
        if gmax > y1:
            for v in log_ticks(x0, x1):  # extend the grid into the new strip without moving the lines already drawn
                b.append(f"<line x1='{X(v):.1f}' x2='{X(v):.1f}' y1='{Y(math.ceil(gmax / 5) * 5):.1f}' y2='{T}' stroke='{GRID}'/>")
        return svg(W, (H + pad) - view_y, b, y=view_y)
    return svg(W, H + pad, b)


def rung_chart(s, ds=None):
    """Heat table, one row per config (family shape + colour + name, grouped by family), one column per rung L1-L6;
    each cell is passes out of the attempts on that rung. Perfect cells stay plain, so the misses stand out."""
    from analysis.page import ORDER, config_marker  # lazy: page imports this module
    ds = ds or dataset.read(); ex = s.get("exploratory") or {}
    keep = list(s["configs"]) + [c for c in ("sol61-high", "sol61-high-fast", "astra-medium", "astra-medium-fast", "terra61-low", "terra61-low-fast", "terra61-high", "terra61-high-fast") if c in ex]  # fast mode beside its default tier
    by = {r["config"]: r["by_rung"] for r in ds["rows"] if r["source"] == "main" and r["set"] == "main ladder"}
    cfg = {c: {g: tuple(v) for g, v in by[c].items()} for c in keep}
    for r in ds["rows"]:  # free-tier exploratory lanes: one repeat, shown for pass rates, never for $
        if r["source"] == "main" and r["set"] in ("partial ladder", "calibration") and r["config"] in configs.FREE_TIER_CONFIGS and r["config"] not in configs.INKLING_STAGES:
            main_rungs = {f"L{q['rung']}" for q in s["problems"].values()}  # Inkling also ran p13–p15 (L7): those stay in its own section
            cfg[r["config"]] = {g: tuple(v) for g, v in r["by_rung"].items() if g in main_rungs}
    rungs = sorted({g for r in cfg.values() for g in r}, key=lambda g: int(g[1:]))
    names = sorted(cfg, key=lambda c: ORDER.index(c) if c in ORDER else len(ORDER))  # Devin last: it is not in ORDER
    L, T, cw, rh = 190, 270, 90, 30
    W = L + len(rungs) * cw + 52
    H = T + rh * len(names) + 40
    probs = {g: [plabel(q) for q in sorted(s["problems"]) if f"L{s['problems'][q]['rung']}" == g] for g in rungs}
    caption = ds["facts"]["rung_caption"]
    b = [text(12, 24, "Pass rate by difficulty rung (main ladder p01-p12)", 15, weight="600"),
         text(12, 46, caption, 10, fill=MUTED)]
    for i, g in enumerate(rungs):
        x = L + i * cw + cw / 2
        b.append(text(x, T - 8, g, 14, "middle", INK, "600"))
        b += [text(x + (j - .5) * 40, T - 32, label, 11, fill=MUTED, rotate=-65)
              for j, label in enumerate(probs[g])]
    for r, c in enumerate(names):
        y = T + r * rh; col = FAMILY(c)
        b.append(f"<line x1='8' x2='{L + len(rungs) * cw}' y1='{y}' y2='{y}' stroke='{GRID}'/>")
        b.append(config_marker(c, 22, y + rh / 2, col, k=0.8))
        b.append(text(40, y + rh / 2 + 5, DISP(c), 14, fill=col, weight="600"))
        for i, g in enumerate(rungs):
            v = cfg[c].get(g); x = L + i * cw
            if not v: b.append(text(x + cw / 2, y + rh / 2 + 5, "-", 13, "middle", MUTED)); continue
            k, n = v
            tint = "" if k == n else f"<rect x='{x + 2}' y='{y + 2}' width='{cw - 4}' height='{rh - 4}' rx='3' style='fill:{BADC if k / n <= 0.4 else WARNC}' fill-opacity='0.3'/>"
            b.append(f"<g><title>{escape(DISP(c))} on {g}: {k} of {n} passed</title>{tint}"
                     + text(x + cw / 2, y + rh / 2 + 5, f"{k}/{n}", 13, "middle", INK, "normal" if k == n else "700") + "</g>")
    yb = T + rh * len(names)
    b.append(f"<line x1='8' x2='{L + len(rungs) * cw}' y1='{yb}' y2='{yb}' stroke='{GRID}'/>")
    b.append(text(12, yb + 24, "Rung L1 is easiest.", 11, fill=MUTED))
    out = svg(W, H, b).replace(f"width='{W}' height='{H}'", f"class='rung' width='{W}' height='{H}'", 1)
    return re.sub(r"font-size='([\d.]+)'( text-anchor='\w+' style=')", r"\2font-size:\1px;", out)  # inline size: the page's phone CSS does not rescale this chart


AGY_N = {}


def heatmap(s):
    """Main-run configs first, then exploratory ones after a gap; family-coloured headers and dashes for unrun problems."""
    ex = visible(s.get("exploratory"))
    AGY_N.clear()
    for c, v in {**s.get("exploratory", {}), **s.get("hetzner", {})}.items():
        for p, n in (v.get("tries_by_problem") or {}).items(): AGY_N[c, p] = n
    dv = {c: v for c, v in {**s.get("exploratory", {}), **s.get("hetzner", {})}.items() if c in configs.FREE_TIER_CONFIGS}  # 1 repeat: cells are 0 or 1 of 1
    cols = [(c, {p: v[c] for p, v in s["problems"].items()}, False) for c in s["configs"]] + [(c, v["by_problem"], True) for c, v in ex.items()] \
        + [(c, v["by_problem"], True) for c, v in dv.items()]
    ink = s.get("inkling") or {}  # p13–p15 are not in this p01–p12 grid
    if ink:
        cols += [(c, {p: int(ok) for p, ok in tasks.items()}, True) for c, tasks in ((configs.INKLING_PRIMARY, {p: x["passed"] for p, x in ink["primary"]["tasks"].items()}), (configs.INKLING_LADDER, ink["ladder"]["tasks"]))]
        if ink.get("colab"): cols.append((configs.COLAB_CONFIG, {p: int(x["passed"]) for p, x in ink["colab"]["tasks"].items()}, True))
    # A cut Inkling call is not measured (NM), like every other cut cell: never drawn as a red 0.
    ink_cut = {configs.INKLING_PRIMARY: [p for p, x in ink["primary"]["tasks"].items() if x["cut"]], configs.INKLING_LADDER: [p for p, x in ink["ladder"]["cut_tasks"].items() if x],
               configs.COLAB_CONFIG: [p for p, x in (ink.get("colab") or {"tasks": {}})["tasks"].items() if x["cut"]]} if ink else {}
    for c, ps in ink_cut.items():
        for p in ps: AGY_N[c, p] = 0
    dv = {**dv, **{c: {"by_group": {p: {"not_measured": 1} for p in ink_cut.get(c, ())}} for c in (configs.INKLING_PRIMARY, configs.INKLING_LADDER, configs.COLAB_CONFIG)}}
    probs = sorted(s["problems"], key=lambda q: (s["problems"][q]["rung"], q)); cw, ch, L, T, gap = 50, 24, 250, 130, 14
    X = lambda j: L + j * cw + (gap if cols[j][2] else 0)
    W, H = X(len(cols) - 1) + cw + 100, T + ch * len(probs) + 40
    cap = "Main ladder, p01–p12, rungs L1–L6 (2 per rung). Left: main run. Right, family colours: exploratory configs; ⚡ = fast mode. Last columns: Devin, Hetzner and Inkling, exploratory, 1 try per problem (0 or 1), except the agy columns (passes/attempts, partial) and devinflash-medium (5)."
    b = [text(12, 24, "Passes out of 5 per problem and config", 14, weight="600")]
    b += [text(330, 24 + 16 * i, line, 11, fill=MUTED) for i, line in enumerate(textwrap.wrap(cap, 150))]
    for j, (c, _, _x) in enumerate(cols):  # rotated headers so every config fits
        b.append(text(X(j) + cw / 2 + 4, T - 8, DISP(c), 11, "start", FAMILY(c), rotate=-55))
    for i, p in enumerate(probs):
        y = T + i * ch
        b.append(f"<g><title>{escape(TESTS.get(p, ''))}</title>" + text(L - 10, y + ch / 2 + 4, plabel(p, s["problems"][p]["rung"]), 11, "end", INK) + "</g>")
        for j, (c, bp, _) in enumerate(cols):
            k = bp.get(p)
            if cut := (ex.get(c) or dv.get(c) or {}).get("by_group", {}).get(p, {}).get("not_measured"):
                n = AGY_N[c, p]
                b.append(f"<g><title>{k} of {n} finished passed; {cut} not measured</title>"
                         + text(X(j) + cw / 2, y + ch / 2 + 4, f"{k}/{n}*" if n else "NM", 11, "middle", MUTED) + "</g>")
                continue
            if k is None:
                b.append(text(X(j) + cw / 2, y + ch / 2 + 4, "–", 11, "middle", MUTED)); continue
            if c in configs.AGY_CONFIGS:  # partial ladder: the cell says passes/attempts, shade by the share passed
                n = AGY_N.get((c, p), 1)
                b.append(f"<rect x='{X(j) + 1}' y='{y + 1}' width='{cw - 2}' height='{ch - 2}' fill='{'var(--bad)' if k == 0 else 'var(--good)'}' opacity='{0.35 if k == 0 else 0.1 + 0.45 * k / n:.2f}'/>")
                b.append(text(X(j) + cw / 2, y + ch / 2 + 4, f"{k}/{n}", 11, "middle", INK)); continue
            top = 1 if c in dv and c not in configs.DEVIN_FLASH else 5  # Devin's single try is a full-strength cell; swe-2-flash-medium has 5
            fill, op = ("var(--bad)", 0.35) if k == 0 else ("var(--good)", 0.1 + 0.09 * k * 5 / top)
            b.append(f"<rect x='{X(j) + 1}' y='{y + 1}' width='{cw - 2}' height='{ch - 2}' fill='{fill}' opacity='{op:.2f}'/>")
            b.append(text(X(j) + cw / 2, y + ch / 2 + 4, k, 11, "middle", INK))
    return svg(W, H + 12, b, y=-12)


def floor_chart(s):
    fast = {c: v for c, v in s["exploratory"].items() if c.endswith("-fast")}
    rows = [(c, configs.set_label("main ladder", capital=True), v["input_floor"][0], v["input_floor"][1]) for c, v in {**s["configs"], **fast}.items()]
    rows += [(c, "Repo tasks: tools on", v["input_floor"][0], v["input_floor"][1]) for c, v in (s.get("agentic") or {}).items()]
    W, L, R, T, bh = 760, 200, 90, 50, 20
    mx = max(r[2] for r in rows) * 1.05; X = lambda v: L + v / mx * (W - L - R)
    b = [text(12, 24, "Minimum input tokens over all calls (the harness floor), cached share shaded", 14, weight="600")]
    y = T; last = None
    for c, track, tot, cached in rows:
        if track != last:
            b.append(text(12, y + 12, track, 11, fill=MUTED, weight="600")); y += 18; last = track
        b += [f"<rect x='{L}' y='{y}' width='{X(tot) - L:.1f}' height='{bh}' fill='{FAMILY(c)}' opacity='0.35'/>",
              f"<rect x='{L}' y='{y}' width='{X(cached) - L:.1f}' height='{bh}' fill='{FAMILY(c)}'/>",
              text(L - 8, y + 14, DISP(c), 11, "end"), text(X(tot) + 6, y + 14, f"{tot:,}", 11, fill=MUTED)]
        y += bh + 8
    b.append(text(12, y + 22, f"Solid: cached. Pale: uncached. Codex includes ~{HOST_AGENTS_MD} host AGENTS.md tokens.", 11, fill=MUTED))
    return svg(W, y + 40, b)


def agentic_chart(s):
    from analysis.page import config_marker
    ag = s.get("agentic") or {}
    if not ag: return None
    W, H, L, R, T, B = 760, 500, 80, 40, 200, 80
    xs = [v["usd_per_run"] for v in ag.values()]
    x0, x1 = min(xs) / 1.5, max(xs) * 1.5
    X = log_scale(x0, x1, L, W, R); Y = lambda p: H - B - p * (H - T - B)
    b = [text(L, 24, "Repo tasks (4 tasks x 3 runs, with tools): task complete vs $ per run", 14, weight="600")]
    for p in (0, 0.25, 0.5, 0.75, 1.0):
        b += hgrid(Y(p), W - R, f"{100 * p:.0f}%", L)
    b += log_x_axis(X, x0, x1, T, H - B, (L + W - R) / 2, "$ per run")
    b.append(text(20, (T + H - B) / 2, "share of runs passing", 12, "middle", MUTED, rotate=-90))
    # Direct labels above the dots, with vertical stubs clear of the shared 100% line.
    for i, (c, v) in enumerate(sorted(ag.items(), key=lambda kv: kv[1]["usd_per_run"])):
        x, y = X(v["usd_per_run"]), Y(v["task_complete"] / v["n"]); lo, hi = v["ci95_plot"]  # headline rule: task complete
        b.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{Y(lo):.1f}' y2='{Y(hi):.1f}' stroke='{FAMILY(c)}' stroke-width='2' opacity='0.5'/>")
        yh = Y(v["hidden_pass_rate"])  # second mark: the hidden suite alone; a ring, so it reads as a different rule
        if yh != y: b.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{y:.1f}' y2='{yh:.1f}' stroke='{FAMILY(c)}' stroke-width='1' stroke-dasharray='3 3'/>")
        b.append(f"<circle class='complete-mark' cx='{x:.1f}' cy='{yh:.1f}' r='9' fill='none' stroke='{FAMILY(c)}' stroke-width='1.5'/>")
        b.append(config_marker(c, x, y, FAMILY(c)))
        lab = f"{DISP(c)} {v['task_complete']}/{v['n']} complete ({v['hidden_pass']}/{v['n']} hidden){' *' if v['cost_kind'] == 'proxy' else ''}"
        ly = T - 24 - i * 22
        anchor = "end" if x + len(lab) * 6.6 > W - 10 else "start"
        b.append(f"<line class='leader' x1='{x:.1f}' x2='{x:.1f}' y1='{y - 8:.1f}' y2='{ly + 5:.1f}' stroke='{FAMILY(c)}' stroke-width='1' opacity='0.6'/>")
        b.append(text(x, ly, s=lab, size=11, anchor=anchor))
    b.append(text(L, H - 26, "Filled mark: task complete (hidden and the run's own visible suite both green). Ring: hidden suite only.", 11, fill=MUTED))
    b.append(text(L, H - 10, "Bars: 95% interval for task complete; a perfect score shows its lower bound. * Estimated from tokens.", 11, fill=MUTED))
    return svg(W, H, b)


def bars(title, rows, fmt, note, W=360, R=8, low_start=None, values=None, cached=None, responsive=False):
    """Compact horizontal desktop rows; phones stack values below their bars."""
    if responsive:
        phone = bars(title, rows, fmt, note, low_start=low_start, values=values, cached=cached)
        phone = phone.replace("<svg ", "<svg class='bar-phone' ", 1)
        mx = max(r[1] for r in rows) or 1
        value_text = values if values is not None else [fmt(r[1]) for r in rows]
        value_width = max(len(str(v)) for v in value_text)
        wide = [f'<div class="bar-wide" style="--bar-value-width:{value_width}ch"><b class="bar-title">{escape(title)}</b>']
        for i, (label, v, col, hollow) in enumerate(rows):
            if i == low_start:
                wide.append('<b class="bar-divider">Low context</b>')
            value = value_text[i]
            style = f"--bar-color:{col};--bar-width:{100 * v / mx:.3f}%"
            cls = "bar-fill" + (" bar-hollow" if hollow else "") + (" bar-uncached" if cached is not None else "")
            fill = f'<span class="{cls}" style="{style}">'
            if cached is not None:
                fill += f'<span class="bar-cached" style="width:{100 * cached[i]:.3f}%"></span>'
            wide.append(f'<div class="bar-row"><span class="bar-name">{escape(label)}</span>'
                        f'<span class="bar-track">{fill}</span></span>'
                        f'<span class="bar-value">{escape(str(value))}</span></div>')
        if note: wide.append(f'<p class="bar-note">{escape(note)}</p>')
        return phone + "".join(wide) + '</div>'
    label_lines = [textwrap.wrap(r[0], 20, break_long_words=True, break_on_hyphens=False) for r in rows]
    L = min(140, max(90, max(len(line) for lines in label_lines for line in lines) * 7.4 + 12))
    title_lines = textwrap.wrap(title, 45)
    note_lines = textwrap.wrap(note, 55)
    T, step, bh = 22 + 18 * len(title_lines), 62, 22
    H = T + len(rows) * step + 18 * len(note_lines) + 12 + (24 if low_start is not None else 0)
    mx = max(r[1] for r in rows) or 1
    b = [text(8, 20 + i * 18, line, 13, weight="600") for i, line in enumerate(title_lines)]
    for i, (_lab, v, col, hollow) in enumerate(rows):
        if i == low_start:
            b.append(text(8, T + i * step + 12, "Low context", 11, fill=MUTED, weight="600"))
        y = T + i * step + (24 if low_start is not None and i >= low_start else 0)
        for j, line in enumerate(label_lines[i]):
            b.append(text(8, y + 15 + j * 14, line, 11, fill=INK))
        width = 0 if v == 0 else max(1, v / mx * (W - L - R))
        opacity = " fill-opacity='.35'" if cached is not None else ""
        b.append(f"<rect x='{L}' y='{y}' width='{width:.1f}' height='{bh}' fill='{PLATE if hollow else col}' stroke='{col}' stroke-width='{2 if hollow else 0}'{opacity}/>")
        if cached is not None:
            b.append(f"<rect x='{L}' y='{y}' width='{width * cached[i]:.1f}' height='{bh}' fill='{col}'/>")
        b.append(text(L, y + 42, values[i] if values else fmt(v), 11, fill=INK))
    start = H - 12 - (len(note_lines) - 1) * 16
    b.extend(text(8, start + i * 16, line, 10, fill=MUTED) for i, line in enumerate(note_lines))
    return svg(W, H, b)


def all_configs(s):
    return [(c, v, "-fast" in c) for c, v in {**s["configs"], **visible(s.get("exploratory"))}.items()]


def ladder(ds, s, set_="main ladder"):
    """[(config, dataset row, hollow)] for one set: the 12-problem x 5-repeat configs. Hollow = fast mode."""
    order = [c for c, _, _ in all_configs(s)]  # page order, until the registry owns it
    rows = [(r["config"], r, "-fast" in r["config"]) for r in ds["rows"] if r["source"] == "main" and r["set"] == set_ and r["config"] not in configs.FREE_TIER_CONFIGS and r["config"] in order]
    return sorted(rows, key=lambda x: (configs.low_context(x[0]), order.index(x[0])))


def cost_tokens_chart(s, ds=None):
    """Total $ for the 60 function-track calls, and $ per 1,000 tokens processed (input plus output), per config. Reads the dataset."""
    rows = ladder(ds or dataset.read(), s)
    low_start = next((i for i, (c, _, _) in enumerate(rows) if configs.low_context(c)), None)
    tot = [(r["display"] + (" *" if r["cost_kind"] == "proxy" else ""), r["spend"], FAMILY(c), x) for c, r, x in rows]
    per = [(r["display"] + (" *" if r["cost_kind"] == "proxy" else ""), r["usd_per_1k_tokens"], FAMILY(c), x) for c, r, x in rows]
    a = bars(f'Total $: {configs.set_label("main ladder")}', tot, dataset.usd,
             "Solid: normal speed. Hollow: fast mode. * Codex cost is estimated. Claude cost is measured.", low_start=low_start)
    b = bars("$ per 1,000 tokens processed (input + output, mean per call)", per, dataset.usd,
                "Cached input costs less per token. * Codex cost is estimated.", low_start=low_start)
    return a, b


TOKEN_IN = ["luna-low", "luna-low-bare", "haiku-low", "sonnet-medium"]


def token_in_chart(s, ds=None):
    allc = {c: r for c, r, _ in ladder(ds or dataset.read(), s)}
    lab = {"luna-low": "luna-low, Codex's normal prompt", "luna-low-bare": "luna-low, trimmed prompt", "haiku-low": "haiku-low", "sonnet-medium": "sonnet-medium"}
    order = sorted([c for c in TOKEN_IN if c in allc], key=configs.low_context)
    rows = [(lab[c], allc[c]["tokens_in_mean"], FAMILY(c), "-fast" in c) for c in order]
    low_start = next((i for i, c in enumerate(order) if configs.low_context(c)), None)
    return bars(f'Mean input per call: {configs.set_label("main ladder")}', rows, lambda v: f"{v:,.0f}",
                f"Includes cached input. Tools were off. Codex includes ~{HOST_AGENTS_MD} host AGENTS.md tokens.", low_start=low_start)


def check_design(s):
    """Chart titles and notes state the design (12 problems x 5 attempts = 60 calls per config, 10 per rung, 5 per cell). Fail if the data differ."""
    def covered(v, g):
        return v["by_rung"][g]["n"] + sum(x.get("not_measured", 0) for p, x in v.get("by_group", {}).items()
                                         if g == f"L{s['problems'][p]['rung']}")
    bad = [c for c, v, _ in all_configs(s) if dataset.calls_made(v) != 60 or any(covered(v, g) != 10 for g in v["by_rung"])]
    if bad or len(s["problems"]) != 12:
        raise SystemExit(f"chart text assumes 12 problems, 60 calls per config and 10 per rung; check {bad or 'the problem count'}")


def harness_chart(s):
    """Slope chart: the same two configs on Claude's one-shot bench and on Codex's bench (vendor agent CLIs)."""
    f = s.get("facts") or {}
    if "hb_claude_luna_low" not in f: return None
    W, H, L, R, T, B = 350, 280, 44, 112, 50, 50
    cols = [(L + 42, "Claude's bench"), (W - R - 20, "Codex's bench")]
    cells = {c: [tuple(map(int, f[f"hb_{h}_{c.replace('-', '_')}"].split("/"))) for h in ("claude", "codex")] for c in ("haiku-low", "luna-low")}
    Y = lambda p: H - B - (p - 0.5) / 0.5 * (H - T - B)
    b = [text(8, 24, f"Same models, two benches: passes out of {cells['luna-low'][0][1]}", 14, weight="600")]
    for p in (0.5, 0.75, 1.0):
        b += hgrid(Y(p), W - R + 10, f"{100 * p:.0f}%", L)
    for x, lab in cols:
        b.append(text(x, H - B + 22, lab, 12, "middle", MUTED))
    for c, pts in cells.items():
        xy = [(x, Y(k / n)) for (x, _), (k, n) in zip(cols, pts, strict=True)]
        b.append(f"<line x1='{xy[0][0]:.1f}' y1='{xy[0][1]:.1f}' x2='{xy[1][0]:.1f}' y2='{xy[1][1]:.1f}' stroke='{FAMILY(c)}' stroke-width='3'/>")
        for (x, y), (k, _n), side in zip(xy, pts, ("end", "start"), strict=True):
            b += [f"<circle cx='{x:.1f}' cy='{y:.1f}' r='6' fill='{FAMILY(c)}'/>", text(x + (-12 if side == "end" else 12), y + 4, str(k), 12, side, weight="600")]
        gain = pts[1][0] - pts[0][0]
        b.append(text(xy[1][0] + 32, xy[1][1] + 4, f"{DISP(c)} (+{gain})", 12, fill=FAMILY(c), weight="600"))
    return svg(W, H, b)


def build(ds=None, names=None):
    """{file name: SVG text or None}, using only the dataset."""
    ds = ds or dataset.read(); s = dataset.view(ds)
    check_design(s)
    renderers = {"pareto.svg": lambda: pareto_chart(s),
                 "cost_time.svg": lambda: cost_time_chart(s), "pass_by_rung.svg": lambda: rung_chart(s, ds),
                 "heatmap.svg": lambda: heatmap(s), "token_floor.svg": lambda: floor_chart(s),
                 "agentic.svg": lambda: agentic_chart(s), "token_in.svg": lambda: token_in_chart(s, ds),
                 "harness_bias.svg": lambda: harness_chart(s), "cost_total.svg": lambda: cost_tokens_chart(s, ds)[0],
                 "cost_per_1k.svg": lambda: cost_tokens_chart(s, ds)[1]}
    charts = {name: draw() for name, draw in renderers.items() if names is None or name in names}
    # Chart files carry the page token bundle so they paint the same off the report.
    return {name: body.replace(">", ">" + token_style(), 1) if body else body for name, body in charts.items()}


def _write_mode(path):
    """Keep an existing regular file's own rwx permissions, privilege bits dropped, when rewriting it; a fresh file gets 0o644."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0o644
    return (stat.S_IMODE(st.st_mode) & 0o777) if stat.S_ISREG(st.st_mode) else 0o644


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args([] if argv is None else argv)
    from bench.run import write_file_atomic
    charts = build()
    for name, body in charts.items():
        if body: write_file_atomic(os.path.join(OUT, name), body, mode=_write_mode(os.path.join(OUT, name)))
    print("charts ->", os.path.relpath(OUT, ROOT), ", ".join(n for n, b in charts.items() if b))


def explorer_cost_label(r):
    return {"measured": "measured", "proxy": "token-estimate", "unmetered": "unmetered", "free-tier": "free tier", "local": "local, no price", "box-hours": "estimated from box-hours", "colab-units": "estimated from compute units"}[r["cost_kind"]]


def explorer_colour(r):
    token = explorer_family_label(r).lower().replace("codex 5.6", "codex-old")
    if r["family"] in ("Amazon", "SubQ", "Open weights") or not re.fullmatch(r"[a-z0-9-]+", token):
        token = "other"
    return "var(--data-" + token + ")"


def explorer_family_label(r):
    return ("pipeline" if r["mode"] == "pipeline" else "Sonnet" if r["model_short"] == "sonnet" else
            "Codex 5.6" if r["family"] == "Codex" and r["generation"] == "5.6" else r["family"])


def explorer_marker(r, x, y, radius=6):
    """Vendor shape, effort size, mode fill. All paint comes from tokens."""
    col = explorer_colour(r)
    attrs = f'fill="{attr(PLATE if r["mode"] in ("fast", "bare") else col)}" stroke="{attr(col)}" stroke-width="2"'
    if r["mode"] == "bare": attrs += ' stroke-dasharray="3 2"'
    if r["mode"] == "pipeline": return f'<rect x="{x-radius:.2f}" y="{y-radius:.2f}" width="{2*radius}" height="{2*radius}" {attrs}/>'
    if r["family"] == "Codex": return f'<path d="M{x:.2f} {y-radius:.2f}l{radius} {radius}l{-radius} {radius}l{-radius} {-radius}Z" {attrs}/>'
    if r["family"] == "Grok": return f'<path d="M{x:.2f} {y-radius:.2f}l{radius} {2*radius}h{-2*radius}Z" {attrs}/>'
    return f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius}" {attrs}/>'


def explorer_annotations(rows, frontier, positions, bounds, width):
    """Number each frontier member, then name only collision-free Winner picks.

    Small badges occupy the first free spot near their own point. Names never
    route into a column: an obstructed pick is left to the chips and inspector.
    """
    left, top, right, bottom = bounds
    obstacles = [(x-14,y-14,x+14,y+14) for x,y in positions.values()]
    def clear(box):
        lx,ty,rx,by = box
        return not any(lx < rr and ll < rx and ty < bb and tt < by for ll,tt,rr,bb in obstacles)
    out = []
    coincident = {}
    for i,r in enumerate(frontier, 1):
        x,y = positions[r['config']]
        # Give coincident frontier members separate, deterministic badge positions.
        turn = coincident.get((x,y), 0)
        coincident[x,y] = turn + 1
        number = str(i)
        half = max(11, len(number)*7.2/2)
        candidates = [(x+math.cos((a+turn)*math.pi/4)*radius,y+math.sin((a+turn)*math.pi/4)*radius)
                      for radius in range(28, 337, 14) for a in (-1,0,-2,1,-3,2,3,4)]
        def free(q, half=half):
            return (left+half <= q[0] <= right-half and top+11 <= q[1] <= bottom-11
                    and clear((q[0]-half,q[1]-11,q[0]+half,q[1]+11)))
        spot = next((q for q in candidates if free(q)), None)
        if spot is None:
            gaps = ((left+half+xx,top+11+yy)
                    for yy in range(0, math.floor(bottom-top-22)+1, 2)
                    for xx in range(0, math.floor(right-left-2*half)+1, 2))
            spot = min((q for q in gaps if free(q)), key=lambda q: math.hypot(q[0]-x,q[1]-y), default=None)
        if spot is None:
            raise ValueError('No in-bounds frontier badge placement')
        bx,by = spot
        obstacles.append((bx-half,by-11,bx+half,by+11))
        out.append(f'<circle class="ex-number-ring" cx="{bx:.2f}" cy="{by:.2f}" r="10"/>'
                   f'<text x="{bx:.2f}" y="{by+4:.2f}" text-anchor="middle" class="ex-number" data-key="{attr(r["key"])}" data-width="{len(number)*7.2}">{number}</text>')
    if width > 480:
        for r in rows:
            if not r['winner_pick']: continue
            x,y = positions[r['config']]; label = r['display']; w = len(label)*7.2
            for dx,dy,anchor in ((18,4,'start'),(-18,4,'end'),(0,-20,'middle'),(0,30,'middle')):
                lx,ly = x+dx,y+dy
                lx0 = lx-(w if anchor == 'end' else w/2 if anchor == 'middle' else 0)
                box = (lx0,ly-13,lx0+w,ly+4)
                if lx0 < left or lx0+w > right or ly-13 < top or ly+4 > bottom or not clear(box): continue
                out.append(f'<text x="{lx:.2f}" y="{ly:.2f}" text-anchor="{anchor}" class="ex-label" data-key="{attr(r["key"])}" data-width="{w}">{escape(label)}</text>')
                obstacles.append(box)
                break
    return ''.join(out)


def explorer_svg(exp, width=760):
    """The default view, pre-rendered for no-JS readers and the OG source."""
    st = next(s for s in exp["sets"] if s["id"] == exp["default_set"])
    rows = [r for r in exp["rows"] if r["key"] in st["rows"] and r["cost_kind"] != "unmetered" and r["usd_per_pass"] is not None]
    ext = st["views"]["list"]["extents"]; membership = st["views"]["list"]["front"]["membership"]
    W,H,L,R,T,B = width,480,90,30,46,410
    lo,hi = ext["cost"]; p0,p1 = ext["pass_rate"]
    X = lambda v: L + math.log(v/lo)/math.log(hi/lo)*(W-L-R)
    Y = lambda v: B - (v-p0)/(p1-p0)*(B-T)
    b = ['<title>Cost, pass rate and speed: default cost versus pass view</title>',
         '<desc>Ringed configs are strict Pareto trade-offs. All measurements and intervals come from the embedded dataset.</desc>']
    for v in log_ticks(lo,hi):
        b += [f'<path class="ex-grid" d="M{X(v):.2f} {T}V{B}"/>',text(X(v),B+26,dataset.usd(v,tick=True),12,"middle",MUTED)]
    for i in range(math.ceil(p0*10),11):
        v=i/10
        b += [f'<path class="ex-grid" d="M{L} {Y(v):.2f}H{W-R}"/>',text(L-10,Y(v)+4,f'{100*v:.0f}%',12,"end",MUTED)]
    frontier = sorted([r for r in rows if membership[r['key']]['on_frontier']],key=lambda r:(r['usd_per_pass'],r['key']))
    if frontier:
        d='M'+f'{X(frontier[0]["usd_per_pass"]):.2f} {B}'
        for r in frontier: d+=f'H{X(r["usd_per_pass"]):.2f}V{Y(r["pass_rate"]):.2f}'
        d+=f'H{W-R}'
        b += [f'<path class="ex-shade" d="{d}V{B}Z"/>',f'<path class="ex-front" d="{d}"/>']
    positions={r['config']:(X(r['usd_per_pass']),Y(r['pass_rate'])) for r in rows}
    for r in rows:
        x,y=positions[r['config']]; col=explorer_colour(r)
        if r['fast_twin'] in positions:
            tx,ty=positions[r['fast_twin']]
            b.append(f'<path class="ex-trail" stroke="{attr(col)}" stroke-dasharray="3 3" d="M{tx:.2f} {ty:.2f}L{x:.2f} {y:.2f}"/>')
        ci=r['ci95_plot']
        b.append(f'<path class="ex-ci" stroke="{attr(col)}" d="M{x:.2f} {Y(ci[0]):.2f}V{Y(ci[1]):.2f}"/>')
        passed = dataset.finished_text(r, f'{r["passes"]}/{r["n"]}')
        title=f'{r["display"]}: {passed}, {dataset.usd(r["usd_per_pass"])} per pass ({explorer_cost_label(r)}), {r["median_s"]:g} s; {r["coverage_note"]}'
        b.append(f'<g class="ex-point" data-key="{attr(r["key"])}" data-x="{x:.2f}" data-y="{y:.2f}" tabindex="0" role="button" aria-label="{attr(title)}"><title>{escape(title)}</title>')
        if membership[r['key']]['on_frontier']: b.append(f'<circle class="ex-ring" cx="{x:.2f}" cy="{y:.2f}" r="11"/>')
        b += [explorer_marker(r,x,y),'</g>']
    b.append(f'<defs><clipPath id="ex-static-annotations"><rect x="{L}" y="{T}" width="{W-L-R}" height="{B-T}"/></clipPath></defs>'
             '<g clip-path="url(#ex-static-annotations)">'+explorer_annotations(rows, frontier, positions, (L,T,W-R,B), width)+'</g>')
    b += [text((L+W-R)/2,H-18,'$ per pass (log) · left is cheaper',12,'middle',MUTED),text(22,(T+B)/2,'Pass rate · up is better',12,'middle',MUTED,rotate=-90)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" class="ex-svg" style="min-width:0">'+''.join(b)+'</svg>')


if __name__ == "__main__":
    main(sys.argv[1:])
