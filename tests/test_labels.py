"""Labels shown to readers must stay in step with the problem registry: rung, hover text."""
from bench.problems import IDS, load
from analysis import labels


def test_rung_table_and_hover_text_cover_the_registry():
    for p in IDS:
        assert labels.RUNG.get(p[:3]) == load(p).RUNG, p
        assert p in labels.TESTS, p


def test_labels_escape_markup_from_untrusted_names():
    assert "<img" not in labels.plabel("<img src=x>")
    assert "<script>" not in labels.DISP("<script>")
    assert "<b>" not in labels.plabel_html("<b>p01_x")
