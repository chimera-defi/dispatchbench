"""Edge bugs in the verbal-deadline helpers: incomplete baselines and sub-minute deadlines."""
import json

import pytest

from bench import deadline, problems, run


def test_prefix_rounds_up_and_never_says_zero_minutes():
    assert deadline.prefix(60).startswith("Quick, I need this in 1 minute.")
    assert deadline.prefix(30).startswith("Quick, I need this in 1 minute.")
    assert deadline.prefix(90).startswith("Quick, I need this in 2 minutes.")


def test_targets_skips_blank_incomplete_and_non_numeric_rows(tmp_path):
    path = tmp_path / "source.jsonl"
    rows = [None,
            dict(config="sonnet-medium", problem="only_sonnet", phase="main", repeat=1, wall_s=30, is_error=False),
            dict(config="sonnet-medium", problem="complete", phase="main", repeat=1, wall_s=30, is_error=False),
            dict(config="haiku-low", problem="complete", phase="main", repeat=1, wall_s=45, is_error=False),
            dict(config="haiku-low", problem="bad_wall", phase="main", repeat=1, wall_s=None, is_error=False),
            dict(config="sonnet-medium", problem="bad_wall", phase="main", repeat=1, wall_s=30, is_error=False)]
    path.write_text("\n".join("" if r is None else json.dumps(r) for r in rows) + "\n")
    assert deadline.targets(path) == {"complete": dict(sonnet_s=30, haiku_s=45, limit_s=60)}


def test_targets_skips_non_finite_wall_times(tmp_path):
    path = tmp_path / "source.jsonl"
    rows = []
    for pid, wall in (("infinite", float("inf")), ("nan", float("nan")), ("finite", 30)):
        for config in ("sonnet-medium", "haiku-low"):
            rows.append(dict(config=config, problem=pid, phase="main", repeat=1, wall_s=wall, is_error=False))
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert deadline.targets(path) == {"finite": dict(sonnet_s=30, haiku_s=30, limit_s=60)}


def test_timed_call_without_baseline_fails_clearly(monkeypatch):
    monkeypatch.setattr(deadline, "targets", lambda *a, **k: {})
    with pytest.raises(SystemExit, match="no deadline baseline"):
        run.one(deadline.FAST, problems.IDS[0], 1, "deadline", 2)

def test_targets_skips_non_finite_and_zero_baselines(tmp_path):
    path = tmp_path / "source.jsonl"
    rows = [dict(config="sonnet-medium", problem="nonfinite", phase="main", repeat=1, wall_s=float("inf"), is_error=False),
            dict(config="haiku-low", problem="nonfinite", phase="main", repeat=1, wall_s=float("nan"), is_error=False),
            dict(config="sonnet-medium", problem="zero", phase="main", repeat=1, wall_s=0, is_error=False),
            dict(config="haiku-low", problem="zero", phase="main", repeat=1, wall_s=0.0, is_error=False),
            dict(config="sonnet-medium", problem="good", phase="main", repeat=1, wall_s=float("inf"), is_error=False),
            dict(config="sonnet-medium", problem="good", phase="main", repeat=1, wall_s=30, is_error=False),
            dict(config="haiku-low", problem="good", phase="main", repeat=1, wall_s=45, is_error=False)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert deadline.targets(path) == {"good": dict(sonnet_s=30, haiku_s=45, limit_s=60)}


def test_targets_refuses_non_utf8_baseline(tmp_path):
    path = tmp_path / "baseline.jsonl"
    path.write_bytes(b"\xff\xfe\n")
    with pytest.raises(SystemExit, match="cannot read deadline baseline"):
        deadline.targets(path)


def test_targets_refuses_symlinked_or_linked_baseline(tmp_path):
    victim = tmp_path / "victim.jsonl"
    victim.write_text(json.dumps(dict(config="sonnet-medium", problem="p", phase="main", repeat=1, wall_s=30, is_error=False))
                       + "\n" + json.dumps(dict(config="haiku-low", problem="p", phase="main", repeat=1, wall_s=45, is_error=False)) + "\n")
    link = tmp_path / "baseline.jsonl"
    link.symlink_to(victim)
    with pytest.raises(SystemExit, match="cannot read deadline baseline"):
        deadline.targets(link)
    hard = tmp_path / "hard.jsonl"
    hard.hardlink_to(victim)
    with pytest.raises(SystemExit, match="cannot read deadline baseline"):
        deadline.targets(hard)
