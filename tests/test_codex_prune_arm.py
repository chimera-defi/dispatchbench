"""Codex-prune arm output-safety tests."""
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import runpy
import sys
import tempfile
import types
from pathlib import Path

import pytest

from bench import run as R


def _load_arm(monkeypatch):
    fake = types.SimpleNamespace(flags=lambda _name: [])
    import bench
    monkeypatch.setattr(bench, "trim_probe", fake, raising=False)
    monkeypatch.setitem(sys.modules, "bench.trim_probe", fake)
    monkeypatch.chdir(R.ROOT)
    path = Path(R.ROOT) / "tools/codex_prune/B-think/arm_run.py"
    spec = importlib.util.spec_from_file_location("arm_run_b_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_job_refuses_linked_output_and_writes_private(tmp_path, monkeypatch):
    mod = _load_arm(monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(R, "prompt_for", lambda pid: "prompt")
    monkeypatch.setattr(mod, "extract", lambda text: "def f():\n    return 1\n")
    monkeypatch.setattr(mod, "grade_text", lambda pid, code: {"outcome": "pass"})
    monkeypatch.setattr(R, "parse_codex", lambda out: {
        "text": "answer", "in_tok": 1, "cached_tok": 0, "out_tok": 1, "reasoning_tok": 0,
        "error": None})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=0, stdout="answer", stderr=""))

    victim = tmp_path / "victim.jsonl"
    victim.write_text("ORIGINAL\n")
    out = tmp_path / "arm_results.jsonl"
    out.symlink_to(victim)
    monkeypatch.setattr(mod, "OUT", str(out))
    with pytest.raises(OSError):
        mod.job("B1", "p03_ledger", 1)
    assert victim.read_text() == "ORIGINAL\n"

    out.unlink()
    mod.job("B1", "p03_ledger", 1)
    assert out.is_file() and not out.is_symlink()
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert len(out.read_text().splitlines()) == 1


def test_arm_run_scrubs_secret_before_truncating_stderr(tmp_path, monkeypatch):
    mod = _load_arm(monkeypatch)
    monkeypatch.chdir(tmp_path)
    token = "sk-test-" + "0123456789abcdef" * 3
    monkeypatch.setenv("OPENAI_API_KEY", token)
    monkeypatch.setattr(R, "prompt_for", lambda pid: "prompt")
    monkeypatch.setattr(mod, "extract", lambda text: "def f():\n    return 1\n")
    monkeypatch.setattr(mod, "grade_text", lambda pid, code: {"outcome": "pass"})
    monkeypatch.setattr(R, "parse_codex", lambda out: {
        "text": "answer", "in_tok": 1, "cached_tok": 0, "out_tok": 1, "reasoning_tok": 0,
        "error": None})
    stderr = "x" * 270 + token + "y" * 280
    assert token not in stderr[-300:]
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=1, stdout="answer", stderr=stderr))
    out = tmp_path / "arm_results.jsonl"
    monkeypatch.setattr(mod, "OUT", str(out))
    mod.job("B1", "p03_ledger", 1)
    row = json.loads(out.read_text().splitlines()[0])
    assert token[-20:] not in row["stderr"]


def test_arm_run_rejects_duplicate_variants(tmp_path, monkeypatch):
    _load_arm(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["arm_run.py", "B1,B1"])
    path = Path(R.ROOT) / "tools/codex_prune/B-think/arm_run.py"
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(path), run_name="__main__")
    assert exc.value.code == 2


def test_arm_d_run_refuses_symlinked_results(tmp_path):
    src = Path(__file__).resolve().parents[1] / "tools" / "codex_prune" / "D-effort-bare" / "arm_run.py"
    shutil.copy(src, tmp_path / "arm_run.py")
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "prices.json").write_text(json.dumps(
        {"models": {"gpt-6-luna": {"input": 1.0, "cached_input": 0.1, "output": 2.0}}}))
    bench = tmp_path / "bench"
    bench.mkdir()
    (bench / "__init__.py").write_text("")
    (bench / "problems.py").write_text("")
    shutil.copy(Path(__file__).resolve().parents[1] / "bench" / "fsutil.py", bench / "fsutil.py")
    (bench / "run.py").write_text(
        "def call_codex(mid, eff, prompt, cwd, flags=()):\n"
        "    return dict(text='```python\\nx = 1\\n```', is_error=False, in_tok=10, cached_tok=0,\n"
        "                out_tok=5, reasoning_tok=0, wall_s=0.1, error=None, tool_items=0), ''\n"
        "def prompt_for(pid): return 'prompt'\n"
        "def write_rows(path, lines):\n"
        "    with open(path, 'a') as f: f.writelines(lines)\n")
    (bench / "grade.py").write_text("def grade_text(pid, code): return {'outcome': 'pass'}\n")
    (bench / "grade_all.py").write_text("def extract(text): return 'x = 1'\n")
    (bench / "trim_probe.py").write_text("def flags(level): return []\n")
    victim = tmp_path / "victim.jsonl"
    victim.write_text(json.dumps({"config": "other", "problem": "other", "repeat": 1}) + "\n")
    before = victim.read_text()
    (tmp_path / "arm_results.jsonl").symlink_to(victim)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run([sys.executable, "arm_run.py"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode != 0 and "symbolic links" in proc.stderr
    assert victim.read_text() == before


def test_arm_d_run_keeps_blank_lines_in_history(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    work = tmp_path / "work"
    (work / "results").mkdir(parents=True)
    (work / "results" / "prices.json").write_text((root / "results" / "prices.json").read_text())
    (work / "arm_results.jsonl").write_text("\n")
    monkeypatch.chdir(work)
    import bench
    from bench import grade, grade_all
    fake = types.SimpleNamespace(flags=lambda _name: [])
    monkeypatch.setattr(bench, "trim_probe", fake, raising=False)
    monkeypatch.setitem(sys.modules, "bench.trim_probe", fake)
    res = dict(text="```python\nx = 1\n```", is_error=False, in_tok=1, cached_tok=0,
               out_tok=1, reasoning_tok=0, wall_s=0.1, error=None, tool_items=0)
    monkeypatch.setattr(R, "call_codex", lambda *a, **k: (res, ""))
    monkeypatch.setattr(grade, "grade_text", lambda pid, code: {"outcome": "pass"})
    monkeypatch.setattr(grade_all, "extract", lambda text: "x = 1")
    real_mkdtemp = tempfile.mkdtemp
    monkeypatch.setattr(tempfile, "mkdtemp", lambda prefix="", dir=None: real_mkdtemp(prefix=prefix, dir=str(tmp_path)))
    path = root / "tools" / "codex_prune" / "D-effort-bare" / "arm_run.py"
    spec = importlib.util.spec_from_file_location("arm_run_d_blank", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = (work / "arm_results.jsonl").read_text()
    assert out.startswith("\n")
    rows = [line for line in out.split("\n") if line.strip()]
    assert len(rows) == 70
    leftovers = sorted(d.name for d in tmp_path.iterdir() if d.name.startswith("mrb-"))
    assert leftovers == []


def test_arm_d_run_results_private_mode(tmp_path):
    src = Path(__file__).resolve().parents[1] / "tools" / "codex_prune" / "D-effort-bare" / "arm_run.py"
    shutil.copy(src, tmp_path / "arm_run.py")
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "prices.json").write_text(json.dumps(
        {"models": {"gpt-6-luna": {"input": 1.0, "cached_input": 0.1, "output": 2.0}}}))
    bench = tmp_path / "bench"
    bench.mkdir()
    (bench / "__init__.py").write_text("")
    (bench / "problems.py").write_text("")
    shutil.copy(Path(__file__).resolve().parents[1] / "bench" / "fsutil.py", bench / "fsutil.py")
    (bench / "run.py").write_text(
        "def _refuse_symlinked_dirs(p): return None\n"
        "def call_codex(mid, eff, prompt, cwd, flags=()):\n"
        "    return dict(text='```python\\nx = 1\\n```', is_error=False, in_tok=10, cached_tok=0,\n"
        "                out_tok=5, reasoning_tok=0, wall_s=0.1, error=None, tool_items=0), ''\n"
        "def prompt_for(pid): return 'prompt'\n"
        "def write_rows(path, lines):\n"
        "    with open(path, 'a') as f: f.writelines(lines)\n")
    (bench / "grade.py").write_text("def grade_text(pid, code): return {'outcome': 'pass'}\n")
    (bench / "grade_all.py").write_text("def extract(text): return 'x = 1'\n")
    (bench / "trim_probe.py").write_text("def flags(level): return []\n")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run([sys.executable, "arm_run.py"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-500:]
    out = tmp_path / "arm_results.jsonl"
    assert out.is_file() and not out.is_symlink()
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
