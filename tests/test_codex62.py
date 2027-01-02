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


def test_driver_stops_on_fractional_weekly_usage(tmp_path):
    import json, os, shutil, subprocess
    from pathlib import Path

    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "bench").mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "tools" / "run_codex62.sh", repo / "tools" / "run_codex62.sh")
    (repo / "tools" / "codex_limits.py").write_text(
        "import json\nprint(json.dumps({'primary': {'used_percent': 90.5}}))\n")
    (repo / "bench" / "__init__.py").write_text("")
    (repo / "bench" / "problems.py").write_text("MAIN = ['p01', 'p02']\nHARD = ['p13']\n")
    marker = tmp_path / "launched"
    (repo / "bench" / "run.py").write_text(
        "import os, pathlib, sys\n"
        f"pathlib.Path({str(marker)!r}).write_text(' '.join(sys.argv[1:]))\n")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(["bash", str(repo / "tools" / "run_codex62.sh"), "sol62-high-fast"],
                          env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 3 and "STOP:" in proc.stdout
    assert not marker.exists()


def test_all_driver_records_pids_without_a_shots_directory(tmp_path):
    import json, os, shutil, subprocess
    from pathlib import Path

    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "bench").mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "tools" / "run_codex62_all.sh", repo / "tools" / "run_codex62_all.sh")
    (repo / "tools" / "codex_limits.py").write_text("import json\nprint(json.dumps({'primary': {'used_percent': 71}}))\n")
    (repo / "bench" / "__init__.py").write_text("")
    (repo / "bench" / "problems.py").write_text(
        "MAIN = [f'p{i:02d}' for i in range(1, 13)]\nHARD = ['p13', 'p14', 'p15']\n")
    log = tmp_path / "launches"
    (repo / "bench" / "run.py").write_text(
        "import sys\n"
        f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(["bash", str(repo / "tools" / "run_codex62_all.sh")],
                          env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0 and "No such file" not in proc.stderr
    pids = (repo / "shots" / "codex62_all.pids").read_text().split()
    assert len(pids) == 12 and all(p.isdigit() for p in pids)
    launches = log.read_text().splitlines()
    assert len(launches) == 12
    assert sum("--configs sol62-xhigh-fast" in l for l in launches) == 4
    assert sum("--configs sol62-ultra-fast" in l for l in launches) == 4
    assert sum("--configs astra62-high-fast" in l for l in launches) == 2


def test_all_driver_does_not_clobber_symlinked_pids_file(tmp_path):
    import os, shutil, subprocess
    from pathlib import Path

    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "bench").mkdir()
    (repo / "shots").mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "tools" / "run_codex62_all.sh", repo / "tools" / "run_codex62_all.sh")
    (repo / "tools" / "codex_limits.py").write_text("import json\nprint(json.dumps({'primary': {'used_percent': 1}}))\n")
    (repo / "bench" / "__init__.py").write_text("")
    (repo / "bench" / "problems.py").write_text(
        "MAIN = [f'p{i:02d}' for i in range(1, 13)]\nHARD = ['p13', 'p14', 'p15']\n")
    (repo / "bench" / "run.py").write_text("import sys\n")
    victim = tmp_path / "victim.txt"
    victim.write_text("SECRET")
    (repo / "shots" / "codex62_all.pids").symlink_to(victim)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(["bash", str(repo / "tools" / "run_codex62_all.sh")],
                          env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0
    assert victim.read_text() == "SECRET"
    assert not (repo / "shots" / "codex62_all.pids").is_symlink()
    pids = (repo / "shots" / "codex62_all.pids").read_text().split()
    assert len(pids) == 12 and all(p.isdigit() for p in pids)


def test_cells_ignores_error_rows():
    good = {"config": "sol62-high-fast", "problem": "p01_x", "repeat": 1, "passed": True, "is_error": False}
    error = dict(good, passed=False, is_error=True)
    assert codex62.cells([good, error], "sol62-high-fast", {"p01_x"}) == [good]


def test_stats_does_not_count_unpriced_rows_as_zero():
    priced = {"config": "sol62-high-fast", "cli": "codex", "model": "gpt-6.2-sol",
              "in_tok": 1_000_000, "cached_tok": 0, "out_tok": 0, "wall_s": 1.0,
              "passed": True, "is_error": False}
    unpriced = dict(priced, cli="devin")
    s = codex62.stats([priced, unpriced])
    assert s["usd_pass"] is None
    assert s["spend"] is None


def test_split_rejects_untrusted_problem_set(tmp_path):
    import os, shutil, subprocess
    from pathlib import Path

    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "bench").mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "tools" / "run_codex62.sh", repo / "tools" / "run_codex62.sh")
    (repo / "tools" / "codex_limits.py").write_text(
        "import json\nprint(json.dumps({'primary': {'used_percent': 10}}))\n")
    (repo / "bench" / "__init__.py").write_text("")
    (repo / "bench" / "problems.py").write_text("MAIN = ['p01', 'p02']\nHARD = ['p13']\n")
    marker = tmp_path / "launched"
    exec_marker = tmp_path / "executed"
    (repo / "bench" / "run.py").write_text(
        "import pathlib, sys\n"
        f"pathlib.Path({str(marker)!r}).write_text(' '.join(sys.argv[1:]))\n")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

    # Low weekly usage so the driver reaches split(); split MAIN/HARD must run safely end to end.
    proc = subprocess.run(["bash", str(repo / "tools" / "run_codex62.sh"), "sol62-high-fast"],
                          env=env, capture_output=True, text=True, timeout=30, cwd=repo)
    assert proc.returncode == 0, proc.stderr
    assert marker.exists()

    # The split() function interpolates its first argument into python3 -c source, so an
    # untrusted problem-set name must be rejected before any code is executed.
    lines = (repo / "tools" / "run_codex62.sh").read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("split()"))
    depth = end = 0
    for j in range(start, len(lines)):
        depth += lines[j].count("{") - lines[j].count("}")
        if j > start and depth <= 0:
            end = j
            break
    split_sh = tmp_path / "split.sh"
    split_sh.write_text("\n".join(lines[start:end + 1]))
    payload = "MAIN; exit(42)"  # would call SystemExit(42) if interpolated into python3 -c
    proc = subprocess.run(["bash", "-c", f"source {split_sh}; split 'MAIN; exit(42)' 4; echo SPLIT_RC=$?"],
                          env=env, capture_output=True, text=True, cwd=repo)
    assert proc.returncode == 0 and "SPLIT_RC=2" in proc.stdout, (proc.returncode, proc.stdout, proc.stderr)
    assert not exec_marker.exists()


def test_all_driver_split_rejects_untrusted_problem_set(tmp_path):
    import subprocess
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "tools" / "run_codex62_all.sh"
    lines = script.read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("split()"))
    depth = end = 0
    for j in range(start, len(lines)):
        depth += lines[j].count("{") - lines[j].count("}")
        if j > start and depth <= 0:
            end = j
            break
    split_sh = tmp_path / "split.sh"
    split_sh.write_text("\n".join(lines[start:end + 1]))
    (tmp_path / "bench").mkdir()
    (tmp_path / "bench" / "__init__.py").write_text("")
    (tmp_path / "bench" / "problems.py").write_text("MAIN = ['p01', 'p02']\nHARD = ['p13']\n")
    proc = subprocess.run(["bash", "-c", f"source {split_sh}; split 'MAIN; exit(42)' 4; echo SPLIT_RC=$?"],
                          env={"PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=30, cwd=tmp_path)
    assert proc.returncode == 0 and "SPLIT_RC=2" in proc.stdout, (proc.returncode, proc.stdout, proc.stderr)
    proc = subprocess.run(["bash", "-c", f"source {split_sh}; split MAIN 3"],
                          env={"PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=30, cwd=tmp_path)
    assert proc.returncode == 0 and proc.stdout.split() == ["p01", "p02"], (proc.returncode, proc.stdout, proc.stderr)


def test_driver_rejects_unknown_config(tmp_path):
    import os, shutil, subprocess
    from pathlib import Path

    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "bench").mkdir()
    shutil.copy(Path(__file__).resolve().parents[1] / "tools" / "run_codex62.sh", repo / "tools" / "run_codex62.sh")
    (repo / "tools" / "codex_limits.py").write_text(
        "import json\nprint(json.dumps({'primary': {'used_percent': 10}}))\n")
    (repo / "bench" / "__init__.py").write_text("")
    (repo / "bench" / "problems.py").write_text("MAIN = ['p01', 'p02']\nHARD = ['p13']\n")
    marker = tmp_path / "launched"
    (repo / "bench" / "run.py").write_text(
        "import pathlib, sys\n"
        f"pathlib.Path({str(marker)!r}).write_text(' '.join(sys.argv[1:]))\n")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}

    # An unknown config must be rejected before any quota reading or bench.run launch.
    proc = subprocess.run(["bash", str(repo / "tools" / "run_codex62.sh"), "bogus"],
                          env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode != 0, (proc.returncode, proc.stdout, proc.stderr)
    assert "unknown config" in proc.stderr
    assert not marker.exists()


def test_main_does_not_price_unpriced_rows_as_zero(monkeypatch, capsys):
    row = {"config": "sol62-high-fast", "cli": "devin", "model": "x", "in_tok": 100, "cached_tok": 0,
           "out_tok": 10, "wall_s": 1.0, "passed": True, "is_error": False, "lanes": 1}
    monkeypatch.setattr(codex62, "new_rows", lambda: [row])
    monkeypatch.setattr(codex62, "table", lambda: [])
    monkeypatch.setattr(codex62, "quota_reads", lambda: [])
    codex62.main()
    out = capsys.readouterr().out
    assert "List-price proxy for all 1 GPT-6.2 rows at ⚡ 2×: unknown." in out
