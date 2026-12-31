from analysis import harness_bias


def test_paired_cells_keeps_earliest_duplicate_row():
    rows = []
    for p in harness_bias.PROBS:
        for rep in harness_bias.REPS:
            for c in harness_bias.CFGS:
                for h in ("claude-one-shot", "codex-tool-loop"):
                    passed = not (h == "codex-tool-loop" and c == "haiku-low")
                    rows.append(dict(harness=h, config=c, problem=p, repeat=rep,
                                     ts="2026-10-24T07:00:00+00:00", passed=passed))
    base = harness_bias.pass_summary(rows)
    dup = dict(rows[0], ts="2026-10-24T08:00:00+00:00", passed=not rows[0]["passed"])
    assert harness_bias.pass_summary(rows + [dup]) == base
    assert harness_bias.pass_summary([dup] + rows)["diff"] == base["diff"]


def test_dedupe_compares_timestamps_by_instant():
    base = dict(harness="claude-one-shot", config="luna-low", problem="p03_ledger", repeat=11)
    early = dict(base, ts="2026-10-24T08:00:00+02:00", passed=True)
    late = dict(base, ts="2026-10-24T07:00:00+00:00", passed=False)
    assert harness_bias.dedupe([early, late]) == [early]
    assert harness_bias.dedupe([late, early]) == [early]
