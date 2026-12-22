"""Labels shown to readers must stay in step with the problem registry: rung, hover text."""
from bench.problems import IDS, load
from analysis import labels


def test_rung_table_and_hover_text_cover_the_registry():
    for p in IDS:
        assert labels.RUNG.get(p[:3]) == load(p).RUNG, p
        assert p in labels.TESTS, p
