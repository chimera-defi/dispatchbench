import json
import runpy
import tempfile
from pathlib import Path

import pytest

from bench import grade, grade_all, run as bench_run


def test_arm_e_claude_subprocess_does_not_inherit_host_secrets_or_leak_tempdir(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    calls = tmp_path / "calls"
    calls.mkdir()
    pids = "p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
    missing = (pids[-1], 5)
    (calls / "entry.json").write_text(json.dumps(dict(
        config="luna-low", problem=missing[0], repeat=missing[1], text="```python\ndef f():\n    return 1\n```",
        in_tok=10, cached_tok=0, out_tok=5, reasoning_tok=0, wall_s=1.0)))
    out = work / "arm_results.jsonl"
    out.write_text("".join(json.dumps(dict(problem=p, repeat=r, haiku_cost_usd=0.0)) + "\n"
                           for r in range(1, 6) for p in pids if (p, r) != missing) + "\n")
    seen = tmp_path / "seen.json"
    fake = tmp_path / "fake_claude.py"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os\n"
        f"open({str(seen)!r}, 'w').write(json.dumps(sorted(os.environ)))\n"
        "print(json.dumps({'result': '```python\\ndef f():\\n    return 1\\n```', 'usage': {}, 'total_cost_usd': 0.0}))\n")
    fake.chmod(0o755)
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setenv("FAKE_SECRET_TOKEN", "s3cr3t")
    monkeypatch.setattr(bench_run, "CALLS", str(calls))
    monkeypatch.setattr(bench_run, "CLAUDE", str(fake))
    monkeypatch.setattr(grade, "grade_text", lambda pid, code: {"outcome": "pass"})
    monkeypatch.setattr(grade_all, "extract", lambda text: "def f():\n    return 1\n")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp))
    monkeypatch.chdir(work)
    runpy.run_path(str(root / "tools/codex_prune/E-haikurepair/arm_e.py"))
    assert "FAKE_SECRET_TOKEN" not in json.loads(seen.read_text())
    assert list(tmp.iterdir()) == []
    lines = out.read_text().splitlines()
    assert len(lines) == 36 and len([line for line in lines if line]) == 35
    assert lines[34] == ""  # the blank line in the history stays


def test_arm_e_refuses_symlinked_results_output(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    victim = tmp_path / "victim.jsonl"
    victim.write_text('{"problem": "p03_ledger", "repeat": 1}\n')
    (work / "arm_results.jsonl").symlink_to(victim)
    monkeypatch.chdir(work)
    with pytest.raises(SystemExit, match="cannot read arm_results.jsonl"):
        runpy.run_path(str(root / "tools/codex_prune/E-haikurepair/arm_e.py"))
    assert victim.read_text() == '{"problem": "p03_ledger", "repeat": 1}\n'


def test_arm_e_rejects_invalid_history_rows(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    calls = tmp_path / "calls"
    calls.mkdir()
    monkeypatch.setattr(bench_run, "CALLS", str(calls))
    monkeypatch.chdir(work)
    for content, message in [
        ("[1, 2]\n", "invalid row in arm_results.jsonl:1"),
        ('{"problem":"p03_ledger","repeat":1,"haiku_cost_usd":NaN}\n', "bad haiku_cost_usd"),
        ('{"problem":"p03_ledger","repeat":1,"haiku_cost_usd":"1"}\n', "bad haiku_cost_usd"),
    ]:
        (work / "arm_results.jsonl").write_text(content)
        with pytest.raises(SystemExit, match=message):
            runpy.run_path(str(root / "tools/codex_prune/E-haikurepair/arm_e.py"))


def test_arm_c_refuses_symlinked_results_output(tmp_path):
    import os
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    pids = "p03_ledger,p04_taller_within,p08_recur,p09_k_machine_schedule,p10_avoid_count,p11_best_average,p12_sheet".split(",")
    missing = (pids[-1], 5)
    victim = tmp_path / "victim.jsonl"
    victim.write_text("".join(json.dumps(dict(problem=p, repeat=r)) + "\n"
                              for r in range(1, 6) for p in pids if (p, r) != missing))
    (work / "arm_results.jsonl").symlink_to(victim)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    fake = tmp_path / "fake_codex.py"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import json\n"
        "print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': ''}}))\n"
        "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 1, 'output_tokens': 1}}))\n")
    fake.chmod(0o755)
    env = dict(os.environ, PYTHONPATH=str(root), ARM_C_SCRATCH=str(scratch), CODEX_BIN=str(fake))
    result = subprocess.run([sys.executable, str(root / "tools/codex_prune/C-selftest/arm_c.py")],
                            cwd=work, env=env, capture_output=True, text=True)
    assert result.returncode != 0 and "cannot read arm_results.jsonl" in result.stderr
    assert victim.read_text().count("\n") == 34
    assert list(scratch.iterdir()) == []


def test_arm_c_refuses_dangling_symlinked_results_output(tmp_path):
    import os
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    (work / "arm_results.jsonl").symlink_to(tmp_path / "missing.jsonl")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    fake = tmp_path / "fake_codex.py"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import json\n"
        "print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': ''}}))\n"
        "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 1, 'output_tokens': 1}}))\n")
    fake.chmod(0o755)
    env = dict(os.environ, PYTHONPATH=str(root), ARM_C_SCRATCH=str(scratch), CODEX_BIN=str(fake))
    result = subprocess.run([sys.executable, str(root / "tools/codex_prune/C-selftest/arm_c.py")],
                            cwd=work, env=env, capture_output=True, text=True)
    assert result.returncode != 0 and "cannot read arm_results.jsonl" in result.stderr
    assert list(scratch.iterdir()) == []


def test_arm_c_appends_all_rows_and_resumes(tmp_path):
    import os
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    fake = tmp_path / "fake_codex.py"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import json\n"
        "print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': ''}}))\n"
        "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 1, 'output_tokens': 1}}))\n")
    fake.chmod(0o755)
    env = dict(os.environ, PYTHONPATH=str(root), ARM_C_SCRATCH=str(scratch), CODEX_BIN=str(fake))
    cmd = [sys.executable, str(root / "tools/codex_prune/C-selftest/arm_c.py")]
    result = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    out = work / "arm_results.jsonl"
    lines = out.read_text().splitlines()
    assert len(lines) == 35
    kept = lines[:-1]
    # a row holding a raw U+2028 inside a string is one JSONL line, not two
    kept[0] = json.dumps(dict(json.loads(kept[0]), error="a\u2028b"), ensure_ascii=False)
    out.write_text("\n".join(kept) + "\n", encoding="utf-8")
    result = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    resumed = out.read_text(encoding="utf-8").rstrip("\n").split("\n")
    assert len(resumed) == 35 and resumed[:34] == kept
    assert list(scratch.iterdir()) == []


def test_arm_e_does_not_fabricate_rows_when_claude_fails(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    calls = tmp_path / "calls"
    calls.mkdir()
    (calls / "entry.json").write_text(json.dumps(dict(
        config="luna-low", problem="p03_ledger", repeat=1, text="```python\ndef f():\n    return 1\n```",
        in_tok=10, cached_tok=0, out_tok=5, reasoning_tok=0, wall_s=1.0)))
    fake = tmp_path / "fake_claude.py"
    fake.write_text("#!/usr/bin/env python3\nimport sys\nsys.stderr.write('boom\\n')\nsys.exit(3)\n")
    fake.chmod(0o755)
    monkeypatch.setattr(bench_run, "CALLS", str(calls))
    monkeypatch.setattr(bench_run, "CLAUDE", str(fake))
    monkeypatch.chdir(work)
    with pytest.raises(SystemExit, match="claude exited 3 for p03_ledger repeat 1"):
        runpy.run_path(str(root / "tools/codex_prune/E-haikurepair/arm_e.py"))
    assert not (work / "arm_results.jsonl").exists()


def test_arm_e_refuses_a_negative_total_cost(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    calls = tmp_path / "calls"
    calls.mkdir()
    (calls / "entry.json").write_text(json.dumps(dict(
        config="luna-low", problem="p03_ledger", repeat=1, text="```python\ndef f():\n    return 1\n```",
        in_tok=10, cached_tok=0, out_tok=5, reasoning_tok=0, wall_s=1.0)))
    fake = tmp_path / "fake_claude.py"
    fake.write_text("#!/usr/bin/env python3\nimport json\n"
                    "print(json.dumps({'result': '```python\\ndef f():\\n    return 1\\n```', 'usage': {}, 'total_cost_usd': -1.0}))\n")
    fake.chmod(0o755)
    monkeypatch.setattr(bench_run, "CALLS", str(calls))
    monkeypatch.setattr(bench_run, "CLAUDE", str(fake))
    monkeypatch.chdir(work)
    with pytest.raises(SystemExit, match="bad total_cost_usd"):
        runpy.run_path(str(root / "tools/codex_prune/E-haikurepair/arm_e.py"))
    assert not (work / "arm_results.jsonl").exists()
