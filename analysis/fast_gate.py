"""Replay statement examples from cached answers; never call a model or write results.

The pipeline can equal its builder only if every cached sample check passed.
The separate fast-mode control repeats are checked, but excluded from the main
ladder and rescue metrics, just as in summarize and luna_rescue.
"""
import functools
import json
from pathlib import Path
import os
import shutil
import statistics
import subprocess
import sys
import tempfile

from analysis.luna_rescue import PIDS
from analysis.rawindex import read_bytes
from analysis.summarize import cost
from bench import problems
from bench.fsutil import read_regular
from bench.grade import _norm, _same, run_sandbox
from bench.grade_all import extract
from bench.sandbox_env import sandbox_env

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ("sol61-high", "sol61-high-fast", "astra-medium", "astra-medium-fast")


def _metrics(rows):
    k = sum(r["passed"] for r in rows)
    return {"passes": k, "n": len(rows),
            "usd_per_pass": sum(cost(r) for r in rows) / k if k else None,
            "median_s": statistics.median(r["wall_s"] for r in rows),
            "claude_usd_per_pass": 0.0}


def _verdict(pid, results, status):
    if status != "ok":
        return False, status
    if not isinstance(results, list):
        return False, "sandbox returned a non-list result"
    m = problems.load(pid)
    failures = []
    if len(results) != len(m.EXAMPLES):
        failures.append(f"sandbox returned {len(results)} results, expected {len(m.EXAMPLES)}")
    for i, ((args, expected), result) in enumerate(zip(m.EXAMPLES, results)):
        call = f"{m.FUNC}({', '.join(repr(x) for x in args)})"
        if not isinstance(result, dict):
            failures.append(f"{call} returned malformed result {result!r}")
        elif "err" in result:
            failures.append(f"{call} returned crash: {result['err']}, expected {_norm(expected)}")
        elif not _same(_norm(result.get("out")), _norm(expected)):
            failures.append(f"{call} returned {result.get('out')!r}, expected {expected!r}")
    return not failures, "\n".join(failures)


def visible(pid, code):
    """Run the problem's worked examples in the sandbox and report visible failures."""
    if not code.strip():
        return False, "no code"
    m = problems.load(pid)
    src_path = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, prefix="visible-")
    try:
        src_path.write(code); src_path.close()
        cases = [list(args) for args, _ in m.EXAMPLES]
        results, status = run_sandbox(src_path.name, m.FUNC, cases, wall_s=10)
    finally:
        src_path.close()
        os.remove(src_path.name)
    return _verdict(pid, results, status)


def _visible_batch(pairs):
    """Check all distinct samples with one sanitized interpreter per CPU, forking per candidate."""
    verdicts = {}
    jobs, mapping = [], []
    for pid, code in pairs:
        if not code.strip():
            verdicts[(pid, code)] = (False, "no code")
            continue
        m = problems.load(pid)
        jobs.append({"code": code, "func": m.FUNC, "cases": [list(args) for args, _ in m.EXAMPLES], "wall_s": 10})
        mapping.append((pid, code))
    if not jobs:
        return verdicts
    exec_path = str(ROOT / "bench" / "batch_exec.py")
    workers = min(max(1, os.cpu_count() or 1), 4, len(jobs))
    chunks = [list(range(i, len(jobs), workers)) for i in range(workers)]
    procs = []
    for idxs in chunks:
        if not idxs:
            continue
        d = tempfile.mkdtemp(prefix="visible-batch-")
        jobs_path = os.path.join(d, "jobs.json")
        work = os.path.join(d, "work")
        os.mkdir(work)
        with open(jobs_path, "w") as f:
            json.dump([jobs[i] for i in idxs], f)
        p = subprocess.Popen([sys.executable, "-I", exec_path, jobs_path, work], cwd=d, env=sandbox_env(),
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=True)
        procs.append((idxs, p, d))
    for idxs, p, d in procs:
        try:
            data = None
            stdout, _stderr = p.communicate(timeout=max(60, 15 * len(idxs)))
            if p.returncode == 0:
                data = json.loads(stdout)
        except (subprocess.TimeoutExpired, ValueError):
            try:
                os.killpg(p.pid, 9)
            except OSError:
                p.kill()
            p.communicate()
            data = None
        if not isinstance(data, list) or len(data) != len(idxs):
            for i in idxs:
                pid, code = mapping[i]
                verdicts[(pid, code)] = visible(pid, code)
        else:
            for i, item in zip(idxs, data):
                pid, code = mapping[i]
                verdicts[(pid, code)] = _verdict(pid, item["results"], item["status"])
        shutil.rmtree(d, ignore_errors=True)
    return verdicts


def _cache_path(key):
    if not isinstance(key, str) or not key or key in (".", "..") or any(ch in key for ch in ("/", "\\", "\0")):
        raise SystemExit(f"fast_gate: invalid cache key {key!r}")
    return ROOT / "cache" / "calls" / (key + ".json")


@functools.lru_cache(maxsize=1)
def summary():
    name = "results/2026-10-22b-function.jsonl"
    try:
        raw = read_bytes(ROOT / name)
        rows = [json.loads(line) for line in raw.decode("utf-8").split("\n") if line.strip()]
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise SystemExit(f"fast_gate: cannot read {name}: {exc}")
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise SystemExit(f"fast_gate: {name} row {i} is not a JSON object")
        for field in ("config", "phase", "problem", "key"):
            if not isinstance(r.get(field), str):
                raise SystemExit(f"fast_gate: {name} row {i} {field} must be a string")
        if not isinstance(r.get("repeat"), int) or isinstance(r.get("repeat"), bool):
            raise SystemExit(f"fast_gate: {name} row {i} repeat must be an integer")
        if r["problem"] not in problems.IDS:
            raise SystemExit(f"fast_gate: {name} row {i} unknown problem {r['problem']!r}")
    by_config = {config: [r for r in rows if r["config"] == config] for config in CONFIGS}
    samples = {}
    for rr in by_config.values():
        for r in rr:
            if r["key"] not in samples:
                try:
                    cached = json.loads(read_regular(_cache_path(r["key"])))
                except (OSError, ValueError) as exc:
                    raise SystemExit(f"fast_gate: cannot read cache row {r['key']}: {exc}")
                if not isinstance(cached, dict):
                    raise SystemExit(f"fast_gate: cannot read cache row {r['key']}: expected a JSON object")
                samples[r["key"]] = (r["problem"], extract(cached.get("text")))
    unique = list(dict.fromkeys((pid, code) for pid, code in samples.values()))
    verdicts = _visible_batch(unique)
    checks_by_sample = {key: verdicts[(pid, code)][0] for key, (pid, code) in samples.items()}
    out = {}
    for config in CONFIGS:
        rr = by_config[config]
        checks = {r["key"]: checks_by_sample[r["key"]] for r in rr}
        failures = sum(not checks[r["key"]] for r in rr)
        main = [r for r in rr if r["phase"] in ("exploratory", "fastmode")
                and 1 <= r["repeat"] <= 5 and 1 <= int(r["problem"][1:3]) <= 12]
        groups = {"all": rr, "main": main,
                  "hard": [r for r in rr if r["phase"] == "hard"],
                  "rescue": [r for r in rr if r["problem"] in PIDS and r["phase"] in ("main", "exploratory", "fastmode")
                            and r["repeat"] <= 5]}
        out[config] = {}
        for name, group in groups.items():
            failed = sum(not checks[r["key"]] for r in group)
            out[config][name] = {"n": len(group), "failures": failed,
                                 "pipeline": _metrics(group) if not failures and group else None,
                                 "status": "derived: check never failed" if not failures else
                                 "would need a Haiku call; pipeline was not run"}
    return out
