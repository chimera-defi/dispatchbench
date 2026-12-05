from analysis import summarize


def test_not_measured_is_exactly_the_thirteen_cut_calls():
    expected = {
        ('ergo10-default', problem, repeat, 'output cap')
        for problem, repeats in [('p06', (2, 3)), ('p11', (2, 4)),
                                 ('p12', (1, 2, 3, 4)), ('p15', (3, 4))]
        for repeat in repeats
    } | {('hetzner-qwen38', p, 1, 'wall limit') for p in ('p11', 'p12')}
    expected.add(('grok47-high', 'p12', 5, 'wall limit'))
    rows = (summarize.function_rows() + summarize.inkling_rows()
            + summarize.inkling_ladder_rows() + summarize.colab_rows())
    marked = [(r['config'], r['problem'][:3], r['repeat'], reason)
              for r in rows if (reason := summarize.not_measured(r))]
    assert len(marked) == 13
    assert set(marked) == expected
