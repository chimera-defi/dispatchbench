"""Edge cases in analysis/page.py found in review: a render must not crash on a valid but unusual dataset."""
import copy
import re

from analysis import dataset, page


def view():
    return dataset.view(dataset.read())


def test_jittered_chart_points_keep_their_plotted_data_f():
    chart, _ = page.speed_cost(view(), free=False)
    for c, fx, fy, body in re.findall(
            r'<g class="pt" data-c="([^"]+)"[^>]*data-f="([\d.]+) ([\d.]+)"[^>]*>(.*?)</g>', chart, re.S):
        for cx, cy in re.findall(r'<circle[^>]*cx="([\d.]+)"[^>]*cy="([\d.]+)"', body):
            assert (float(cx), float(cy)) == (float(fx), float(fy)), c


def test_grid_renders_when_the_l7_set_is_empty():
    s = view()
    s["hard"] = {}
    out = page.grid(s)
    assert 'class="grid"' in out and "L7 set" not in out


def test_speed_cost_renders_a_very_slow_config():
    s = view()
    slow = dict(s["configs"]["haiku-low"])
    slow["latency_s"] = dict(slow["latency_s"], median=500.0)
    s["configs"] = {**s["configs"], "haiku-low": slow}
    svg, frontier = page.speed_cost(s, free=False)
    assert svg.startswith("<div") and frontier


def test_short_table_inkling_block_with_no_finished_calls():
    s = view()
    s["inkling"] = {k: dict(v) if isinstance(v, dict) else v for k, v in s["inkling"].items()}
    s["inkling"]["colab"] = dict(s["inkling"]["colab"], finished=0, finished_passes=0)
    out = page.short_table(s, dataset.need)
    assert "0/0" in out


def test_speed_cost_renders_when_no_base_point_has_a_positive_cost():
    s = copy.deepcopy(view())
    for group in (s["configs"], s["exploratory"]):
        for v in group.values():
            v["usd_per_pass"] = 0.0
            v["claude_usd_per_pass"] = 0.0
    svg, frontier = page.speed_cost(s, free=False)
    assert svg.startswith("<div")


def test_speed_cost_axis_includes_a_fast_partial_point():
    s = copy.deepcopy(view())
    for group in (s["configs"], s["exploratory"]):
        for v in group.values():
            v["latency_s"] = dict(v["latency_s"], median=100.0)
    s["grok"]["grok47-low"]["latency_s"] = dict(s["grok"]["grok47-low"]["latency_s"], median=1.0)
    svg, _ = page.speed_cost(s, free=False)
    m = re.search(r'<g class="pt" data-c="grok47-low"[^>]*data-f="([\d.-]+) ([\d.-]+)"', svg)
    assert m and 84 <= float(m.group(1)) <= 544
