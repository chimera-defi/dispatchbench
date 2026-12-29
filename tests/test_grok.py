import pytest

from analysis import configs, grok


def metric(passes, n, median_s, usd):
    return {"passes": passes, "n": n, "pass_rate": passes / n if n else 0.0,
            "median_s": median_s, "usd_per_pass": usd}


def lane_row(config, problem, passed=True, **extra):
    row = {"config": config, "phase": "main", "problem": problem, "rung": 1, "repeat": 1,
           "passed": passed, "wall_s": 10.0, "cli": "claude", "cost_usd": 0.01, "is_error": False}
    row.update(extra)
    return row


def test_profile_censors_missing_or_unmeasured_rung():
    assert grok.profile({"L1": (10, 10), "L3": (1, 4)}) == (1, None)
    assert grok.profile({"L1": (10, 10), "L2": (0, 0), "L3": (0, 4)}) == (1, None)
    assert grok.profile({"L1": (0, 0)}) == (0, None)
    assert grok.profile({"L1": (10, 10), "L2": (4, 4), "L3": (1, 4)}) == (2, 3)


def test_empty_input_does_not_divide_zero():
    empty = grok.measurements([])
    assert (empty["passes"], empty["n"], empty["pass_rate"], empty["median_s"]) == (0, 0, 0.0, 0.0)
    metrics = {"a": {"passes": 0, "n": 0, "pass_rate": 0.0, "median_s": 0.0, "usd_per_pass": None},
               "haiku-low": metric(1, 1, 5.0, 0.1)}
    assert grok.closest_lanes(metrics, "a", ["haiku-low"]) == ["haiku-low"]
    ranges = grok.perfect_ranges(metrics, ["a"], ["a", "haiku-low"])
    assert ranges == ["Across all Claude 100% lanes, Grok takes 0.0× as long and costs unavailable as much per pass."]


def test_perfect_ranges_ignores_empty_lane():
    metrics = {"grok47-high": metric(10, 10, 50.0, 0.1),
               "luna-low": metric(0, 0, 0.0, None),
               "haiku-low": metric(10, 10, 10.0, 0.01)}
    assert grok.perfect_ranges(metrics, ["grok47-high"], ["luna-low", "haiku-low"]) == [
        "Across all Claude 100% lanes, Grok takes 5.0× as long and costs 10.0× as much per pass."]


def test_prose_excludes_partial_lanes_and_names_100_percent(monkeypatch):
    monkeypatch.setattr(grok, "repository_comparison", lambda: {})
    lane = {"grok47-high": {"by_rung": {"L1": {"passed": 9, "n": 10}}, "by_problem": {"p01": 9}, "usd_total": 1}}
    metrics = {"grok47-high": metric(9, 10, 50.0, 0.1),
               "haiku-low": metric(10, 10, 10.0, 0.001),
               "luna-low": metric(2, 3, 7.0, 0.002),
               "luna-high": metric(5, 5, 1.0, 0.0001)}
    comparison = {"metrics": metrics, "lanes": ["haiku-low", "luna-low"],
                  "profiles": {"grok47-high": (0, 1)}, "matches": {"grok47-high": ["haiku-low", "luna-low"]}}
    summary, _ = grok.prose(comparison, lane)
    assert "Every existing lane at 100% finished in 10.0 to 10.0 s." in summary[0]
    assert "at 90%" not in summary[0]


def test_at_a_glance_no_lanes_and_partial_lane_denominators():
    lane = {"grok47-low": {"by_problem": {"p01": 1}, "usd_total": 1},
            "grok47-medium": {"by_problem": {"p01": 1}, "usd_total": 1}}
    metrics = {"grok47-low": metric(1, 1, 20.0, 0.1),
               "grok47-medium": metric(1, 1, 60.0, 0.3),
               "haiku-low": metric(1, 1, 10.0, 0.01),
               "luna-high": metric(1, 1, 1.0, 0.001)}
    comparison = {"metrics": metrics, "profiles": {"grok47-low": (1, None), "grok47-medium": (1, None)},
                  "matches": {"grok47-low": ["haiku-low"], "grok47-medium": ["haiku-low"]},
                  "lanes": ["haiku-low"]}
    text = grok.at_a_glance(comparison, lane, None)
    assert "Grok takes 2.0–6.0× as long" not in text
    assert "Grok takes 2.0× as long" in text
    assert "Across all Codex 100% lanes" not in text
    zero = {"metrics": {"grok47-low": metric(0, 1, 20.0, 0.1), "haiku-low": metric(1, 1, 10.0, 0.01)},
            "profiles": {"grok47-low": (0, 1)}, "matches": {"grok47-low": []}, "lanes": ["haiku-low"]}
    lane0 = {"grok47-low": {"by_problem": {"p01": 1}, "usd_total": 1}}
    text0 = grok.at_a_glance(zero, lane0, None)
    assert "L1–L0" not in text0 and "cleared through L0" not in text0 and "did not clear L1" in text0
    assert "Against the closest lanes, Grok is slower" not in text0


def test_full_lead_unmeasured_rung_is_neither_miss_nor_clean_pass():
    lane = {"grok47-high": {"by_rung": {"L1": {"passed": 0, "n": 0}},
                            "by_problem": {"p01": 0}, "usd_total": 0}}
    comparison = {"problems": ["p01"], "metrics": {"grok47-high": metric(0, 0, 20.0, None)},
                  "lanes": [], "matches": {}}
    lead, _ = grok.full_lead(comparison, lane, lambda v: "–")
    assert "with no miss" not in lead and "was clean" not in lead
    assert "L1 not measured" in lead


def test_full_lead_ties_and_clean_lane_and_missing_lanes(monkeypatch):
    lane = {"grok47-high": {"by_rung": {"L1": {"passed": 10, "n": 10}},
                            "by_problem": {"p01": 10}, "usd_total": 1}}
    tie = {"problems": ["p01"], "metrics": {"grok47-high": metric(10, 10, 50.0, 0.1),
                                            "haiku-low": metric(10, 10, 10.0, 0.001)},
           "lanes": ["haiku-low"], "matches": {}}
    lead, better = grok.full_lead(tie, lane, lambda v: f"${v:.3f}")
    assert "Every config missed somewhere." not in lead
    assert "with no miss" in lead
    assert "beaten on pass rate, speed and cost at once" not in better
    none = {"problems": ["p01"], "metrics": {"grok47-high": metric(10, 10, 50.0, 0.1)},
            "lanes": [], "matches": {}}
    lead2, better2 = grok.full_lead(none, lane, lambda v: f"${v:.3f}")
    assert "is ." not in lead2 and "No comparable lanes." in better2
    unknown = {"problems": ["p01"],
               "metrics": {"grok47-high": metric(8, 10, 50.0, 0.1),
                           "haiku-low": metric(5, 10, 10.0, 0.001),
                           "luna-low": metric(4, 10, 20.0, None)},
               "lanes": ["haiku-low", "luna-low"], "matches": {}}
    lane_unknown = {"grok47-high": {"by_rung": {"L1": {"passed": 8, "n": 10}},
                                    "by_problem": {"p01": 10}, "usd_total": 1}}
    _, better3 = grok.full_lead(unknown, lane_unknown, lambda v: "–" if v is None else f"${v:.3f}")
    assert "Every one of those lanes is faster and cheaper per pass." not in better3


def test_build_matches_excludes_partial_problem_lane(monkeypatch):
    rows = [
        lane_row("grok47-high", "p01", True, cli="grok", cost_usd=0.02),
        lane_row("grok47-high", "p02", False, cli="grok", cost_usd=0.02),
        lane_row("haiku-low", "p01"), lane_row("haiku-low", "p02"),
        lane_row("luna-high", "p01"),
        lane_row("haiku-low", "p01", repeat=6), lane_row("haiku-low", "p02", repeat=6),
    ]
    monkeypatch.setattr(grok.summarize, "function_rows", lambda: rows)
    ds = {"rows": [
        {"config": "haiku-low", "source": "main", "set": "main ladder", "by_rung": {"L1": [2, 2], "L2": [1, 2]}},
        {"config": "luna-high", "source": "main", "set": "main ladder", "by_rung": {"L1": [2, 2], "L2": [1, 2]}},
    ]}
    summary = {"grok": {"grok47-high": {"by_problem": {"p01": 1, "p02": 0},
                                       "by_rung": {"L1": {"passed": 2, "n": 2}, "L2": {"passed": 1, "n": 2}},
                                       "usd_total": 0.04}}}
    comparison = grok.build(ds, summary)
    assert comparison["partial_lanes"] == ["luna-high"]
    assert comparison["matches"]["grok47-high"] == ["haiku-low"]
    assert comparison["metrics"]["haiku-low"]["n"] == 2


def test_full_note_reports_actual_repeat_span():
    lane = {"grok47-high": {"by_problem": {"p01": 3, "p02": 3}, "by_rung": {"L1": {"passed": 6, "n": 6}}, "usd_total": 1}}
    comparison = {"problems": ["p01", "p02"], "repeat_counts": {"grok47-high": {1: {"p01": 3, "p02": 3}}},
                  "metrics": {"grok47-high": metric(6, 6, 20.0, 0.1)}, "partial_lanes": []}
    rows = [{"config": "grok47-high", "phase": "main", "problem": p, "repeat": r, "passed": True}
            for p in ("p01", "p02") for r in (1, 2, 3)]
    note = grok.full_note(comparison, lane, rows)
    assert "repeats 1–3" in note and "repeats 1–5" not in note


def test_full_note_handles_no_full_run_config():
    lane = {"grok47-medium": {"by_problem": {"p01": 1}, "by_rung": {"L1": {"passed": 1, "n": 1}}, "usd_total": 1}}
    comparison = {"problems": ["p01", "p02"], "repeat_counts": {"grok47-medium": {1: {"p01": 1}}},
                  "metrics": {"grok47-medium": metric(1, 1, 20.0, 0.1)}, "partial_lanes": []}
    rows = [{"config": "grok47-medium", "phase": "main", "problem": "p01", "repeat": 1, "passed": True}]
    note = grok.full_note(comparison, lane, rows)
    assert "full-run config ran" not in note and "no rung" not in note and "0 of the 1 Grok calls" in note


def test_build_rejects_non_string_config(monkeypatch):
    monkeypatch.setattr(grok.summarize, "function_rows", lambda: [lane_row(123, "p01", cli="grok")])
    summary = {"grok_first": {"grok47-high": {"by_problem": {"p01": 1}, "by_rung": {}, "usd_total": 0}}}
    with pytest.raises(SystemExit, match="config must be a non-empty string"):
        grok.build({"rows": []}, summary, "grok_first", first=True)


def test_full_note_ignores_rows_outside_comparison_scope():
    lane = {"grok47-high": {"by_problem": {"p01": 1}, "by_rung": {"L1": {"passed": 1, "n": 1}}, "usd_total": 1}}
    comparison = {"problems": ["p01"], "repeat_counts": {"grok47-high": {1: {"p01": 1}}},
                  "metrics": {"grok47-high": metric(1, 1, 20.0, 0.1)}, "partial_lanes": []}
    rows = [
        {"config": "grok47-high", "phase": "main", "problem": "p01", "repeat": 1, "passed": True},
        {"config": "grok47-high", "phase": "hard", "problem": "p01", "repeat": 1, "passed": False,
         "is_error": True, "cli": "grok", "error": "wall cap"},
        {"config": "grok47-high", "phase": "main", "problem": "p02", "repeat": 1, "passed": True},
    ]
    note = grok.full_note(comparison, lane, rows)
    assert "0 of the 1 Grok calls" in note
    assert "wall limit" not in note
