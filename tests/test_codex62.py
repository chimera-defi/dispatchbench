"""The GPT-6.2 comparison table must keep the PLAN deviation 35 ladders it was cut by."""
from analysis import codex62


def test_table_keeps_the_cut_and_complete_ladders():
    tab = {c: (m, h) for c, m, h in codex62.table()}
    assert [c for c, _, _ in codex62.table()] == codex62.NEW + codex62.BASE
    complete = {"sol62-high-fast", "sol62-xhigh-fast", "sol62-ultra-fast", "astra62-high-fast"}
    for c in complete:
        m, h = tab[c]
        assert (m["k"], m["n"], h["k"], h["n"]) == (60, 60, 15, 15), c
    cut = {"astra62-xhigh-fast": (31, 15), "astra62-ultra-fast": (28, 14)}
    for c, (mk, hk) in cut.items():
        m, h = tab[c]
        assert (m["k"], h["k"]) == (mk, hk), c
