import copy
import math
import xml.etree.ElementTree as ET

from analysis import charts, dataset
from analysis.labels import DISP

NS = {"s": "http://www.w3.org/2000/svg"}


def test_pareto_marks_match_data_and_labels_fit_without_collisions():
    s = dataset.view(dataset.read())
    allc = {**{c: v for c, v in s["configs"].items() if v["usd_per_pass"]}, **charts.plotted(s.get("exploratory"))}
    grok = charts.plotted(s.get("grok"))
    root = ET.fromstring(charts.pareto_chart(s))
    view = [float(v) for v in root.get("viewBox").split()]
    xs = [v["usd_per_pass"] for v in allc.values()]
    x0, x1 = min(xs) / 1.6, max(xs) * 1.6
    X = charts.log_scale(x0, x1, 96, 760, 30)
    Y = lambda p: 400 - (p - 0.6) / 0.4 * 350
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
