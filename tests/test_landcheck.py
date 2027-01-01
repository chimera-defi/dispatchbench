"""Coverage for pre-landing merge-drop detection."""
import subprocess

import pytest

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


def test_merge_drops_covers_non_python_tools_files(monkeypatch):
    responses = {
        ("log", "--merges", "--format=%H %h", "main..HEAD"): "mergehash m123\n",
        ("rev-list", "--parents", "-n1", "mergehash"): "mergehash p1 p2",
        ("merge-base", "p1", "p2"): "basehash",
        ("diff", "--name-only", "basehash", "p1"): "tools/run_codex62.sh\n",
        ("diff", "--name-only", "basehash", "p2"): "",
        ("show", "mergehash:tools/run_codex62.sh"): "kept\n",
        ("diff", "-U0", "basehash", "p1", "--", "tools/run_codex62.sh"): (
            "diff --git a/tools/run_codex62.sh b/tools/run_codex62.sh\n"
            "--- a/tools/run_codex62.sh\n"
            "+++ b/tools/run_codex62.sh\n"
            "@@ -0,0 +1,2 @@\n"
            "+kept\n"
            "+lost launcher line\n"
        ),
    }

    monkeypatch.setattr(landcheck, "git", lambda *args: responses[args])
    assert landcheck.merge_drops("main") == ["merge m123 dropped tools/run_codex62.sh: lost launcher line"]


def test_merge_drops_reads_past_a_binary_tools_file(monkeypatch, tmp_path):
    def run(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    tools = tmp_path / "tools"; tools.mkdir()
    run("init", "-q", "-b", "main")
    (tools / "run.sh").write_text("first line\n"); run("add", "."); run("commit", "-qm", "base")
    run("checkout", "-qb", "side")
    (tools / "icon.png").write_bytes(b"\x89PNG\x00\xff\xfe\n")
    (tools / "latin.txt").write_bytes(b"caf\xe9 kept\n")
    (tools / "run.sh").write_text("first line\nlost launcher line\n"); run("add", "."); run("commit", "-qm", "side")
    run("checkout", "-q", "main"); run("commit", "-qm", "main", "--allow-empty")
    run("merge", "-q", "--no-ff", "--no-commit", "side")
    (tools / "run.sh").write_text("first line\n"); run("add", "."); run("commit", "-qm", "merge")
    monkeypatch.chdir(tmp_path)
    drops = landcheck.merge_drops("main~1")
    assert len(drops) == 1 and drops[0].endswith("dropped tools/run.sh: lost launcher line")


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


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", message)


def _remove_object(repo, oid):
    (repo / ".git" / "objects" / oid[:2] / oid[2:]).unlink()


def _repo_with_page(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "results" / "report").mkdir(parents=True)
    (repo / "results" / "report" / "page.html").write_text("old line that vanishes\nkeep line\n")
    (repo / "results" / "report" / "facts_used.json").write_text('["fact_a", "fact_b"]\n')
    _commit(repo, "base")
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "results" / "report" / "page.html").write_text("keep line\n")
    _commit(repo, "branch")
    monkeypatch.chdir(repo)
    return repo, base


def test_page_removals_fails_when_git_show_fails(tmp_path, monkeypatch):
    repo, base = _repo_with_page(tmp_path, monkeypatch)
    _remove_object(repo, _git(repo, "rev-parse", f"{base}:results/report/page.html").strip())
    with pytest.raises(SystemExit, match="git show .* failed"):
        landcheck.page_removals(base)


def test_page_removals_allows_page_absent_at_base(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text("base\n")
    _commit(repo, "base")
    base = _git(repo, "rev-parse", "HEAD").strip()
    (repo / "results" / "report").mkdir(parents=True)
    (repo / "results" / "report" / "page.html").write_text("new page\n")
    _commit(repo, "branch")
    monkeypatch.chdir(repo)
    assert landcheck.page_removals(base) == []


def test_page_findings_fails_when_git_show_fails(tmp_path, monkeypatch):
    from analysis import report
    repo, base = _repo_with_page(tmp_path, monkeypatch)
    built = (repo / "results" / "report" / "page.html").read_text()
    monkeypatch.setattr(report, "render", lambda used_facts=None: (None, None, built))
    monkeypatch.setattr(report, "render_ergo", lambda used_facts=None: "")
    allow = tmp_path / "allow.json"
    allow.write_text("{}")
    monkeypatch.setattr(landcheck, "ALLOW", str(allow))
    _remove_object(repo, _git(repo, "rev-parse", f"{base}:results/report/facts_used.json").strip())
    with pytest.raises(SystemExit, match="git show .* failed"):
        landcheck.page_findings(base)


def test_merge_drops_fails_when_git_diff_fails(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "analysis").mkdir()
    (repo / "analysis" / "foo.py").write_text("line0\n")
    _commit(repo, "base")
    _git(repo, "checkout", "-qb", "side")
    (repo / "analysis" / "foo.py").write_text("line0\nlost line\n")
    _commit(repo, "side")
    _git(repo, "checkout", "-q", "main")
    (repo / "other.txt").write_text("main line\n")
    _commit(repo, "main")
    base = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "-c", "user.email=t@example.com", "-c", "user.name=t", "merge", "-q", "--no-ff", "-s", "ours", "side", "-m", "merge")
    merge = _git(repo, "rev-parse", "HEAD").strip()
    monkeypatch.chdir(repo)
    assert landcheck.merge_drops(base) == ["merge " + merge[:7] + " dropped analysis/foo.py: lost line"]
    side = _git(repo, "rev-list", "--parents", "-n1", merge).split()[2]
    _remove_object(repo, _git(repo, "rev-parse", f"{side}^{{tree}}").strip())
    with pytest.raises(SystemExit, match="git diff .* failed"):
        landcheck.merge_drops(base)


def test_malformed_allow_and_facts_entries_fail_cleanly(tmp_path, monkeypatch):
    from analysis import report
    allow = tmp_path / "allow.json"
    monkeypatch.setattr(landcheck, "ALLOW", str(allow))
    allow.write_text('{"groups": {"g": {"reason": "r", "removals": [["nested"]]}}}')
    with pytest.raises(SystemExit, match="group removals must be a list"):
        landcheck.removal_findings(["page text: x"])
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "results" / "report").mkdir(parents=True)
    (repo / "results" / "report" / "page.html").write_text("x\n")
    (repo / "results" / "report" / "facts_used.json").write_text('[["nested"]]\n')
    _commit(repo, "base")
    base = _git(repo, "rev-parse", "HEAD").strip()
    monkeypatch.chdir(repo)
    allow.write_text("{}")
    monkeypatch.setattr(report, "render", lambda used_facts=None: (None, None, "x\n"))
    monkeypatch.setattr(report, "render_ergo", lambda used_facts=None: "")
    with pytest.raises(SystemExit, match="must be a JSON list"):
        landcheck.page_findings(base)


def test_deeply_nested_allow_and_facts_fail_cleanly(tmp_path, monkeypatch):
    from analysis import report
    deep = "[" * 100000 + "1" + "]" * 100000
    allow = tmp_path / "allow.json"
    allow.write_text(deep)
    monkeypatch.setattr(landcheck, "ALLOW", str(allow))
    with pytest.raises(SystemExit, match="cannot read .*allow.json"):
        landcheck.removal_findings(["page text: x"])
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "results" / "report").mkdir(parents=True)
    (repo / "results" / "report" / "page.html").write_text("x\n")
    (repo / "results" / "report" / "facts_used.json").write_text(deep + "\n")
    _commit(repo, "base")
    base = _git(repo, "rev-parse", "HEAD").strip()
    monkeypatch.chdir(repo)
    allow.write_text("{}")
    monkeypatch.setattr(report, "render", lambda used_facts=None: (None, None, "x\n"))
    monkeypatch.setattr(report, "render_ergo", lambda used_facts=None: "")
    with pytest.raises(SystemExit, match="cannot read .*facts_used.json"):
        landcheck.page_findings(base)
