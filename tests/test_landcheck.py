"""Coverage for pre-landing merge-drop detection."""
from analysis import landcheck


def test_merge_drops_keeps_content_lines_starting_with_two_plus(monkeypatch):
    responses = {
        ("log", "--merges", "--format=%H %h", "main..HEAD"): "mergehash m123\n",
        ("rev-list", "--parents", "-n1", "mergehash"): "mergehash p1 p2",
        ("merge-base", "p1", "p2"): "basehash",
        ("diff", "--name-only", "basehash", "p1"): "analysis/foo.py\ndocs/README.md\n",
        ("diff", "--name-only", "basehash", "p2"): "",
        ("show", "mergehash:analysis/foo.py"): "kept\n",
        ("diff", "-U0", "basehash", "p1", "--", "analysis/foo.py"): (
            "diff --git a/analysis/foo.py b/analysis/foo.py\n"
            "index 111..222 100644\n"
            "--- a/analysis/foo.py\n"
            "+++ b/analysis/foo.py\n"
            "@@ -0,0 +1,3 @@\n"
            "+kept\n"
            "+++value\n"
            "+lost line here\n"
        ),
    }

    def fake_git(*args):
        return responses[args]

    monkeypatch.setattr(landcheck, "git", fake_git)
    assert landcheck.merge_drops("main") == [
        "merge m123 dropped analysis/foo.py: ++value",
        "merge m123 dropped analysis/foo.py: lost line here",
    ]


def test_merge_drops_covers_tools_scripts(monkeypatch):
    responses = {
        ("log", "--merges", "--format=%H %h", "main..HEAD"): "mergehash m123\n",
        ("rev-list", "--parents", "-n1", "mergehash"): "mergehash p1 p2",
        ("merge-base", "p1", "p2"): "basehash",
        ("diff", "--name-only", "basehash", "p1"): "tools/probe.py\n",
        ("diff", "--name-only", "basehash", "p2"): "",
        ("show", "mergehash:tools/probe.py"): "kept\n",
        ("diff", "-U0", "basehash", "p1", "--", "tools/probe.py"): (
            "diff --git a/tools/probe.py b/tools/probe.py\n"
            "--- a/tools/probe.py\n"
            "+++ b/tools/probe.py\n"
            "@@ -0,0 +1,2 @@\n"
            "+kept\n"
            "+lost probe line\n"
        ),
    }

    monkeypatch.setattr(landcheck, "git", lambda *args: responses[args])
    assert landcheck.merge_drops("main") == ["merge m123 dropped tools/probe.py: lost probe line"]

def test_merge_drops_checks_every_octopus_parent(monkeypatch):
    responses = {
        ("log", "--merges", "--format=%H %h", "main..HEAD"): "mergehash m123\n",
        ("rev-list", "--parents", "-n1", "mergehash"): "mergehash p1 p2 p3",
        ("merge-base", "--octopus", "p1", "p2", "p3"): "basehash",
        ("diff", "--name-only", "basehash", "p1"): "",
        ("diff", "--name-only", "basehash", "p2"): "",
        ("diff", "--name-only", "basehash", "p3"): "tools/review_track.py\n",
        ("show", "mergehash:tools/review_track.py"): "kept\n",
        ("diff", "-U0", "basehash", "p3", "--", "tools/review_track.py"): "@@ -0,0 +1,1 @@\n+lost tool line\n",
    }
    monkeypatch.setattr(landcheck, "git", lambda *a: responses.get(a, ""))
    assert landcheck.merge_drops("main") == ["merge m123 dropped tools/review_track.py: lost tool line"]
