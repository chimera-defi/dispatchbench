from analysis import summarize


def test_not_measured_is_one_rule_for_every_lane():
    """PLAN.md deviation 44: Inkling's capped calls follow the same rule as Ergo, Grok and Hetzner."""
    expected = {
        ('ergo10-default', problem, repeat, 'output cap')
        for problem, repeats in [('p06', (2, 3)), ('p11', (2, 4)),
                                 ('p12', (1, 2, 3, 4)), ('p15', (3, 4))]
        for repeat in repeats
    } | {('hetzner-qwen38', p, 1, 'wall limit') for p in ('p11', 'p12')}
    expected.add(('grok47-high', 'p12', 5, 'wall limit'))
    inkling = {'inkling2mini-default': ('p06', 'p09', 'p10', 'p11', 'p12', 'p13', 'p14', 'p15'),
               'inkling2mini-medium16k': ('p11', 'p12'), 'inkling2mini-low16k': ('p11',),
               'inkling2mini-colab-l4': ('p10', 'p11', 'p12', 'p13', 'p14', 'p15')}
    expected |= {(config, p, 1, 'output cap') for config, problems in inkling.items() for p in problems}
    rows = (summarize.function_rows() + summarize.inkling_rows()
            + summarize.inkling_ladder_rows() + summarize.colab_rows())
    marked = [(r['config'], r['problem'][:3], r['repeat'], reason)
              for r in rows if (reason := summarize.not_measured(r))]
    assert len(marked) == 30
    assert not any(summarize.not_measured(r) for r in summarize.inkling_ladder_rows())
    big = summarize.inkling_64k_rows()
    assert [(r['problem'][:3]) for r in big if summarize.not_measured(r)] == ['p15']
    assert sum(bool(r['passed']) for r in big if not summarize.not_measured(r)) == 13
    assert set(marked) == expected


def test_cut_lane_interval_counts_only_finished_problems():
    """A lane with cut calls gets the all-passed bound of the problems it finished, never the full ladder's."""
    from analysis import configs, dataset
    blocks = dataset._inkling_blocks()
    finished = {c: summarize.ci_clusters(blocks[c], 12) for c in (configs.INKLING_PRIMARY, configs.COLAB_CONFIG)}
    assert finished == {configs.INKLING_PRIMARY: 7, configs.COLAB_CONFIG: 9}
    text = lambda c: summarize.ci_text(blocks[c]['passes'], blocks[c]['n'], blocks[c]['ci95'], finished[c])
    assert text(configs.INKLING_PRIMARY) == '≥65% (all passed)' and text(configs.COLAB_CONFIG) == '≥72% (all passed)'
    assert summarize.ci_clusters({'by_problem': {}}, 12) == 12  # no cut call: the old rule
    from pathlib import Path
    report = (Path(__file__).resolve().parents[1] / 'docs/REPORT.md').read_text()
    for line in report.splitlines():
        if line.startswith(('| inkling2mini-default †', '| Inkling 2 Mini, Colab L4 †')) and 'finished calls' in line:
            assert '≥78%' not in line

def test_not_measured_tolerates_non_string_error_fields():
    assert summarize.not_measured({"is_error": True, "error": 500}) is None
    assert summarize.not_measured({"is_error": True, "error": ["wall cap"]}) is None
    assert summarize.not_measured({"is_error": True, "error": "wall cap"}) == "wall limit"
