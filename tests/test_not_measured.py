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
