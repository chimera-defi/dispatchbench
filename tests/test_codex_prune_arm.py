"""The recovered codex-prune arm D runner must not follow a symlinked results file."""
import json, os, shutil, subprocess, sys
from pathlib import Path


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
