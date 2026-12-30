"""Chart geometry guards: labels inside the viewBox, no collisions, values drawn as drawn."""
import copy
import math
import xml.etree.ElementTree as ET

from analysis import charts, dataset
from analysis.labels import DISP

NS = {"s": "http://www.w3.org/2000/svg"}


def view(root):
    v = [float(x) for x in root.get("viewBox").split()]
    return v[0], v[1], v[0] + v[2], v[1] + v[3]


def label_box(t, per=6.4, above=12, below=3):
    """The module's own label box model: width per char, baseline y."""
    x, y = float(t.get("x")), float(t.get("y"))
    txt = t.text or ""
    w = per * len(txt)
    left = x - w if t.get("text-anchor") == "end" else x
    return left, y - above, left + w, y + below


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def rotated_corners(t, per=0.55):
    """Corners of a rotated text box around its anchor point."""
    x, y = float(t.get("x")), float(t.get("y"))
    size = float(t.get("font-size") or 12)
    txt = t.text or ""
    w = per * size * len(txt)
    anchor = t.get("text-anchor") or "start"
    lx = x - w if anchor == "end" else x - w / 2 if anchor == "middle" else x
    import re
    m = re.search(r"rotate\((-?[\d.]+)", t.get("transform") or "")
    ang = math.radians(float(m.group(1))) if m else 0.0
    pts = []
    for dx, dy in ((0, -size), (w, -size), (w, size * 0.3), (0, size * 0.3)):
        px, py = lx + dx, y + dy
        if ang:
            px, py = x + (px - x) * math.cos(ang) - (py - y) * math.sin(ang), y + (px - x) * math.sin(ang) + (py - y) * math.cos(ang)
        pts.append((px, py))
    return pts


def test_pareto_labels_stay_inside_the_viewbox_and_never_collide():
    s = dataset.view(dataset.read())
    root = ET.fromstring(charts.pareto_chart(s))
    V = view(root)
    boxes = []
    for t in root.findall("s:text", NS):
        if t.get("font-size") != "11":
            continue
        b = label_box(t)
        assert V[0] - 0.5 <= b[0] and b[2] <= V[2] + 0.5, (t.text, b, V)
        assert V[1] - 0.5 <= b[1] and b[3] <= V[3] + 0.5, (t.text, b, V)
        boxes.append((b, t.text))
    bad = [(t1, t2) for i, (box1, t1) in enumerate(boxes) for box2, t2 in boxes[i + 1:] if overlaps(box1, box2)]
    assert not bad, bad[:5]


def test_cost_time_footnotes_stay_inside_the_viewbox():
    s = dataset.view(dataset.read())
    root = ET.fromstring(charts.cost_time_chart(s))
    V = view(root)
    for t in root.findall("s:text", NS):
        if t.get("font-size") != "10" or (t.get("text-anchor") or "start") != "start":
            continue
        x = float(t.get("x"))
        right = x + 5.6 * len(t.text or "")
        assert right <= V[2] + 0.5, (t.text[:40], right, V)


def test_zero_value_bar_has_zero_width_on_the_same_scale():
    root = ET.fromstring(charts.bars("scale", [("zero", 0, "red", False), ("half", 5, "blue", False), ("ten", 10, "green", False)], str, ""))
    rects = root.findall(".//s:rect", NS)
    bars = [r for r in rects if r.get("x") is not None and float(r.get("height") or 0) > 0]
    left = float(bars[0].get("x"))
    full = 360 - left - 8
    widths = [float(r.get("width")) for r in bars]
    assert widths[0] == 0, widths
    assert math.isclose(widths[1], full / 2, abs_tol=0.05), widths
    assert math.isclose(widths[2], full, abs_tol=0.05), widths


def test_explorer_names_with_quotes_stay_wellformed():
    import copy
    s = dataset.view(dataset.read())
    exp = copy.deepcopy(s["explorer"])
    st = next(st for st in exp["sets"] if st["id"] == exp["default_set"])
    row = next(r for r in exp["rows"] if r["key"] in st["rows"] and r["cost_kind"] != "unmetered" and r["usd_per_pass"] is not None)
    old = row["key"]
    row["key"] = 'quoted-"-key'
    row["display"] = 'Name "quoted" <&>'
    st["rows"] = [row["key"] if k == old else k for k in st["rows"]]
    membership = st["views"]["list"]["front"]["membership"]
    membership[row["key"]] = membership.pop(old)
    membership[row["key"]]["on_frontier"] = True
    root = ET.fromstring(charts.explorer_svg(exp))
    point = next(g for g in root.findall(".//s:g", NS) if g.get("data-key") == row["key"])
    assert row["display"] in point.get("aria-label")
    assert any(t.get("data-key") == row["key"] for t in root.findall(".//s:text", NS))


def test_pareto_labels_clear_grok_marks():
    s = dataset.view(dataset.read())
    root = ET.fromstring(charts.pareto_chart(s))
    marks = []
    for p in root.findall(".//s:polygon", NS):
        pts = [tuple(map(float, q.split(","))) for q in p.get("points").split()]
        marks.append((sum(a for a, _ in pts) / len(pts), sum(b for _, b in pts) / len(pts)))
    assert marks
    for t in root.findall("s:text", NS):
        if t.get("font-size") != "11" or (t.text or "").startswith("grok"):
            continue
        b = label_box(t)
        for cx, cy in marks:
            assert not (b[0] < cx + 8 and b[2] > cx - 8 and b[1] < cy + 8 and b[3] > cy - 8), (t.text, round(cx, 1), round(cy, 1))


def test_pareto_ci_bars_are_not_truncated_at_the_axis_baseline():
    s = dataset.view(dataset.read())
    root = ET.fromstring(charts.pareto_chart(s))
    lines = [l for l in root.findall(".//s:line", NS) if l.get("stroke-width") == "2" and l.get("opacity") == "0.35"]
    pinned = [l for l in lines if abs(float(l.get("y1")) - 400.0) < 0.05]
    below = [c for c, v in {**{c: v for c, v in s["configs"].items() if v["usd_per_pass"]},
                           **charts.plotted(s.get("exploratory"))}.items() if v["ci95_plot"][0] < 0.6]
    if not below:
        return  # nothing sits below the old baseline: nothing to truncate
    assert not pinned, pinned[:3]


def test_heatmap_column_headers_stay_inside_the_viewbox():
    s = dataset.view(dataset.read())
    root = ET.fromstring(charts.heatmap(s))
    V = view(root)
    bad = []
    for t in root.findall("s:text", NS):
        if not (t.get("transform") or "").startswith("rotate"):
            continue
        pts = rotated_corners(t)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if min(xs) < V[0] - 0.5 or max(xs) > V[2] + 0.5 or min(ys) < V[1] - 0.5 or max(ys) > V[3] + 0.5:
            bad.append((t.text, round(min(xs), 1), round(max(xs), 1), round(min(ys), 1), round(max(ys), 1)))
    assert not bad, bad[:5]


def test_rung_problem_labels_stay_inside_the_viewbox():
    ds = dataset.read()
    s = dataset.view(ds)
    root = ET.fromstring(charts.rung_chart(s, ds))
    V = view(root)
    bad = []
    for t in root.findall("s:text", NS):
        if not (t.get("transform") or "").startswith("rotate"):
            continue
        pts = rotated_corners(t)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if min(xs) < V[0] - 0.5 or max(xs) > V[2] + 0.5 or min(ys) < V[1] - 0.5 or max(ys) > V[3] + 0.5:
            bad.append((t.text, round(min(xs), 1), round(max(xs), 1), round(min(ys), 1), round(max(ys), 1)))
    assert not bad, bad[:5]


def _sat(p, q):
    for P, Q in ((p, q), (q, p)):
        for i in range(4):
            ux, uy = Q[(i + 1) % 4][0] - Q[i][0], Q[(i + 1) % 4][1] - Q[i][1]
            n = math.hypot(ux, uy)
            if n < 1e-9:
                continue
            ux, uy = ux / n, uy / n
            pp = [px * ux + py * uy for px, py in P]
            qq = [qx * ux + qy * uy for qx, qy in Q]
            if max(pp) < min(qq) - 1e-6 or max(qq) < min(pp) - 1e-6:
                return False
    return True


def test_heatmap_caption_does_not_collide_rotated_headers():
    s = dataset.view(dataset.read())
    root = ET.fromstring(charts.heatmap(s))
    texts = root.findall("s:text", NS)
    boxes = [(rotated_corners(t), t.text or "") for t in texts]
    bad = [(t1, t2) for i, (c1, t1) in enumerate(boxes) for c2, t2 in boxes[i + 1:] if _sat(c1, c2)]
    assert not bad, bad[:5]


def test_pareto_marks_match_data_and_labels_fit_without_collisions():
    s = dataset.view(dataset.read())
    allc = {**{c: v for c, v in s["configs"].items() if v["usd_per_pass"]}, **charts.plotted(s.get("exploratory"))}
    grok = charts.plotted(s.get("grok"))
    root = ET.fromstring(charts.pareto_chart(s))
    view = [float(v) for v in root.get("viewBox").split()]
    xs = [v["usd_per_pass"] for v in allc.values()]
    x0, x1 = min(xs) / 1.6, max(xs) * 1.6
    X = charts.log_scale(x0, x1, 96, 760, 30)
    Y = lambda p: 400 - (p - 0.5) / 0.5 * 350
    circles = root.findall("s:circle", NS)
    assert len(circles) == len(allc)
    for (c, v), mark in zip(allc.items(), circles, strict=True):
        assert math.isclose(float(mark.get("cx")), X(v["usd_per_pass"]), abs_tol=0.051), c
        assert math.isclose(float(mark.get("cy")), Y(v["pass_at_1"]), abs_tol=0.051), c

    names = {DISP(c) for c in (*allc, *grok)}
    labels = [t for t in root.findall("s:text", NS)
              if any((t.text or "").startswith(name + " (") for name in names)]
    assert len(labels) == len(allc) + len(grok)
    boxes = []
    for label in labels:
        x, y = float(label.get("x")), float(label.get("y"))
        width = 6.4 * len(label.text or "")
        left = x - width if label.get("text-anchor") == "end" else x
        box = (left, y - 12, left + width, y + 3, label.text)
        assert view[0] <= box[0] and box[2] <= view[0] + view[2], box
        assert view[1] <= box[1] and box[3] <= view[1] + view[3], box
        boxes.append(box)
    collisions = [(a[4], b[4]) for i, a in enumerate(boxes) for b in boxes[i + 1:]
                  if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]]
    assert not collisions


def test_chart_footnotes_fit_inside_viewbox():
    s = dataset.view(dataset.read())
    for body in (charts.pareto_chart(s), charts.cost_time_chart(s)):
        root = ET.fromstring(body)
        view = [float(v) for v in root.get("viewBox").split()]
        for label in root.findall("s:text", NS):
            if label.get("font-size") != "10":
                continue
            x = float(label.get("x"))
            width = 6 * len(label.text or "")
            assert view[0] <= x and x + width <= view[0] + view[2], label.text


def test_zero_bar_has_zero_width_and_other_bars_use_the_same_scale():
    root = ET.fromstring(charts.bars("scale", [("zero", 0, "red", False), ("half", 5, "blue", False), ("ten", 10, "green", False)], str, ""))
    rects = root.findall("s:rect", NS)[1:]
    left = float(rects[0].get("x"))
    full_width = 360 - left - 8
    assert [float(rect.get("width")) for rect in rects] == [0, full_width / 2, full_width]


def test_explorer_names_and_keys_are_escaped_in_svg_attributes():
    exp = copy.deepcopy(dataset.view(dataset.read())["explorer"])
    st = next(st for st in exp["sets"] if st["id"] == exp["default_set"])
    row = next(r for r in exp["rows"] if r["key"] in st["rows"] and r["cost_kind"] != "unmetered" and r["usd_per_pass"] is not None)
    old_key = row["key"]
    row["key"] = 'quoted-"-&-key'
    row["display"] = 'Name "quoted" <&>'
    row["fast_twin"] = None
    st["rows"] = [row["key"] if key == old_key else key for key in st["rows"]]
    membership = st["views"]["list"]["front"]["membership"]
    membership[row["key"]] = membership.pop(old_key)
    membership[row["key"]]["on_frontier"] = True

    root = ET.fromstring(charts.explorer_svg(exp))
    point = next(g for g in root.findall(".//s:g", NS) if g.get("data-key") == row["key"])
    assert row["display"] in point.get("aria-label")
    assert point.find("s:title", NS).text.startswith(row["display"] + ":")
    assert any(t.get("data-key") == row["key"] for t in root.findall(".//s:text", NS))

def test_explorer_colours_escape_untrusted_family_names_and_cover_opus():
    assert charts.FAMILY("opus-medium") == "var(--claude)"
    row = {"family": 'x" onload="alert(1)', "mode": "normal", "model_short": "m"}
    assert charts.explorer_colour(row) == "var(--data-other)"
    assert charts.explorer_colour({"family": "SubQ", "mode": "normal", "model_short": "m"}) == "var(--data-other)"
    assert charts.explorer_colour({"family": "Open weights", "mode": "normal", "model_short": "m"}) == "var(--data-other)"
