"""Verbal deadlines use the original first pass and never truncate generation."""
import hashlib
import json
from pathlib import Path

import pytest

from bench import deadline, grade_all, problems, run


def test_deadline_uses_first_attempts_and_rounds_up(tmp_path):
    path = tmp_path / "source.jsonl"
    rows = [dict(config=cfg, problem="p", phase="main", repeat=rep, wall_s=sec, is_error=False)
            for cfg, rep, sec in [("sonnet-medium", 1, 200), ("haiku-low", 1, 142),
                                  ("haiku-high", 1, 60.01), ("sonnet-medium", 2, 10), ("opus-high", 1, 5)]]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert deadline.targets(path)["p"] == dict(sonnet_s=200, haiku_s=60.01, limit_s=120)
    assert deadline.prefix(120).startswith("Quick, I need this in 2 minutes.")


@pytest.mark.parametrize("seconds,within", [(60, True), (60.001, False)])
def test_timed_call_cache_and_grade(monkeypatch, tmp_path, seconds, within):
    pid, cfg = problems.IDS[0], deadline.FAST
    calls = []

    def fake_codex(mid, effort, prompt, cwd, flags):
        calls.append((mid, effort, prompt, flags))
        return dict(text="answer", is_error=False, wall_s=seconds), ""

    monkeypatch.setattr(run, "call_codex", fake_codex)
    monkeypatch.setattr(run, "cli_version", lambda cli: "test")
    monkeypatch.setattr(run, "CALLS", tmp_path / "calls")
    monkeypatch.setattr(run, "RAW", tmp_path / "raw")
    monkeypatch.setattr(grade_all, "GRADES", tmp_path / "grades")
    monkeypatch.setattr(grade_all, "grade_text", lambda *args: {"outcome": "pass"})
    run.one(cfg, pid, 1, "deadline", 2)
    assert run.one(cfg, pid, 1, "deadline", 2) == "cached"
    [(model, effort, prompt, flags)] = calls
    assert (model, effort) == ("gpt-6.3-astra", "high")
    assert "service_tier=priority" in flags
    assert "service_tier=default" in run.codex_flags("astra63-high-timed")
    assert prompt == deadline.prefix(60) + run.prompt_for(pid)
    key = run.key_for(cfg, pid, 1, prompt)
    assert key != run.key_for(cfg, pid, 1, run.prompt_for(pid))
    entry = json.loads((run.CALLS / (key + ".json")).read_text())
    grade_all.main([entry], tmp_path / "rows.jsonl")
    row = json.loads((tmp_path / "rows.jsonl").read_text())
    assert row["passed"] and row["within_limit"] is within and row["limit_s"] == 60


@pytest.mark.parametrize("status", [403, 429])
@pytest.mark.parametrize("runner", [deadline, run])
def test_first_provider_stop_is_retained(status, runner, monkeypatch, tmp_path):
    first = json.dumps(dict(type="error", message=f"HTTP {status}"))
    last = json.dumps(dict(type="turn.failed", message="no answer"))
    error = run.parse_codex(first + "\n" + last)["error"]
    assert error == first and run.error_kind({"error": error}) == "limit"
    calls = []
    def fail(*args):
        calls.append(args)
        return dict(is_error=True, error=error, wall_s=0.1), ""
    monkeypatch.setattr(run, "call_codex", fail)
    monkeypatch.setattr(run, "cli_version", lambda cli: "test")
    monkeypatch.setattr(run, "CALLS", tmp_path / "calls")
    monkeypatch.setattr(run, "RAW", tmp_path / "raw")
    if runner is run:
        monkeypatch.setattr("sys.argv", ["run", "--phase", "deadline", "--configs", deadline.FAST,
                                         "--problems", problems.IDS[0], "--repeats", "1-2"])
        monkeypatch.setattr(run, "claude_spend", lambda: 0)
        run.main()
    else:
        with pytest.raises(SystemExit, match="stopped: quota/rate limit"):
            deadline.main(["--run"])
    assert len(calls) == 1


def test_bare_invocation_prints_usage_and_makes_no_provider_call(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(run, "one", lambda *args: calls.append(args) or "cached")
    with pytest.raises(SystemExit) as exc:
        deadline.main([])
    assert exc.value.code == 2
    assert not calls
    assert "--run" in capsys.readouterr().err


def test_cached_jobs_never_wait_on_empty_pending(monkeypatch):
    wait = deadline.wait
    def checked_wait(pending, **kwargs):
        assert pending
        return wait(pending, **kwargs)
    monkeypatch.setattr(deadline, "wait", checked_wait)
    monkeypatch.setattr(run, "one", lambda *args: "cached")
    monkeypatch.setattr(problems, "IDS", problems.IDS[:1])
    deadline.main(["--run"])


def test_deadline_rows_match_the_sent_prompts_and_cache(monkeypatch):
    from analysis import configs, summarize
    data = Path(summarize.RES) / configs.SOURCES["deadline"][0]
    rows = list(map(json.loads, data.read_text().splitlines()))
    assert set(configs.TIMED) == set(deadline.ARMS)
    assert len(rows) == 90
    assert {(r["problem"], r["config"]) for r in rows} == {(p, c) for p in problems.IDS for c in deadline.ARMS}
    for r in rows:
        pid, cfg = r["problem"], r["config"]
        assert r["phase"] == "deadline" and r["repeat"] == 1
        assert r["model"] == "gpt-6.3-astra" and r["effort"] == deadline.ARMS[cfg]
        assert (summarize.fast_mult(r) > 1) == (cfg == deadline.FAST)
        prompt = deadline.prefix(r["limit_s"]) + run.prompt_for(pid)
        assert hashlib.sha256(prompt.encode()).hexdigest()[:12] == r["prompt_sha"]
        monkeypatch.setitem(run._versions, "codex", r["cli_version"])
        assert run.key_for(cfg, pid, 1, prompt) == r["key"]
        entry = json.loads((Path(run.CALLS) / (r["key"] + ".json")).read_text())
        assert entry["retry_count"] == 0
        for field in ("wall_s", "limit_s", "within_limit", "sonnet_s", "haiku_s", "prompt_sha"):
            assert r[field] == entry[field]


def test_deadline_continues_after_a_non_limit_error(monkeypatch):
    calls = []
    monkeypatch.setattr(problems, "IDS", problems.IDS[:1])
    monkeypatch.setattr(deadline, "ARMS", {"astra63-low-timed": "low"})
    monkeypatch.setattr(run, "one", lambda *a: calls.append(a) or "ERR HTTP 500 overloaded")
    deadline.main(["--run"])
    assert len(calls) == 1

@pytest.mark.parametrize("bad_wall", [float("inf"), float("-inf"), float("nan"), 10**400])
def test_deadline_targets_skips_nonfinite_walls(tmp_path, bad_wall):
    path = tmp_path / "source.jsonl"
    rows = [dict(config="sonnet-medium", problem="p", phase="main", repeat=1, wall_s=bad_wall, is_error=False),
            dict(config="haiku-low", problem="p", phase="main", repeat=1, wall_s=45, is_error=False)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert deadline.targets(path) == {}


def test_deadline_targets_skips_bool_repeat(tmp_path):
    path = tmp_path / "source.jsonl"
    rows = [dict(config="sonnet-medium", problem="p", phase="main", repeat=True, wall_s=30, is_error=False),
            dict(config="haiku-low", problem="p", phase="main", repeat=1, wall_s=45, is_error=False)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert deadline.targets(path) == {}
