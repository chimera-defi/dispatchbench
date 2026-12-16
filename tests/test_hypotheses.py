"""Coverage for hypothesis verdicts in analysis.summarize."""
from analysis import summarize


def entry(breaking, passes, n, cost):
    return {"breaking_point": breaking, "pass_L1_L2": [passes, n], "usd_per_pass_L1_L2": cost}


def test_h2_rejects_a_higher_effort_that_gains_a_breaking_point():
    cfg = {
        "haiku-low": entry(None, 20, 20, 0.1),
        "haiku-medium": entry("L3", 20, 20, 0.2),
    }
    h = summarize.hypotheses({"configs": cfg})["H2"]
    assert h["holds"] is False


def test_h2_accepts_removal_of_a_breaking_point_and_skips_both_none():
    cfg = {
        "haiku-low": entry(None, 20, 20, 0.1),
        "haiku-medium": entry(None, 20, 20, 0.2),
        "luna-low": entry("L4", 20, 20, 0.1),
        "luna-medium": entry(None, 20, 20, 0.2),
    }
    h = summarize.hypotheses({"configs": cfg})["H2"]
    assert h["holds"] is True


def test_h3_ignores_unpriced_perfect_configs_and_zero_denominator():
    cfg = {
        "haiku-low": entry(None, 20, 20, None),
        "haiku-medium": entry(None, 20, 20, 0.3),
        "sol61-medium": entry(None, 0, 0, 0.01),
    }
    h = summarize.hypotheses({"configs": cfg})["H3"]
    assert h["data"] == {"haiku-low": None, "haiku-medium": 0.3}
    assert h["holds"] is False


def test_h5_is_omitted_when_a_family_is_absent():
    cfg = {"haiku-low": entry(None, 20, 20, 0.1), "haiku-medium": entry(None, 20, 20, 0.2)}
    s = {"configs": cfg, "agentic": {"x": {"cli": "claude", "input_floor": [10, 0]}}}
    assert "H5" not in summarize.hypotheses(s)
