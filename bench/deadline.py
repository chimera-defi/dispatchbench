"""One paced pass of the Astra verbal deadline comparison (PLAN deviation 54)."""
import argparse
import json
import math
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from functools import lru_cache
from pathlib import Path

from bench import problems

BASE = Path(__file__).resolve().parents[1] / "results" / "2026-10-22b-function.jsonl"
ARMS = {f"astra63-{effort}-timed": effort for effort in ("low", "medium", "high", "xhigh", "ultra")}
FAST = "astra63-high-timed-fast"
ARMS[FAST] = "high"


def _finite_seconds(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except OverflowError:
        return False


@lru_cache
def targets(path=BASE):
    path = Path(path)
    best = {}
    try:
        src = path.open()
    except (OSError, TypeError) as exc:
        raise SystemExit(f"cannot read deadline baseline {path}: {exc}")
    with src:
        for line in src:
            if not line.strip(): continue
            try: r = json.loads(line)
            except ValueError: continue
            if not isinstance(r, dict): continue
            pid = r.get("problem")
            if not isinstance(pid, str) or not pid: continue
            config = r.get("config") or ""
            if not isinstance(config, str): continue
            family = config.split("-")[0]
            wall = r.get("wall_s")
            if (family not in ("sonnet", "haiku") or r.get("repeat") != 1 or isinstance(r.get("repeat"), bool) or r.get("is_error")
                    or r.get("phase") not in ("main", "exploratory", "hard")
                    or not isinstance(wall, (int, float)) or isinstance(wall, bool)
                    or not _finite_seconds(wall) or wall <= 0):
                continue
            pair = best.setdefault(pid, {})
            pair[family] = min(pair.get(family, math.inf), wall)
    return {pid: dict(sonnet_s=p["sonnet"], haiku_s=p["haiku"],
                      limit_s=60 * math.ceil(min(p.values()) / 60))
            for pid, p in best.items() if "sonnet" in p and "haiku" in p}


def prefix(seconds):
    n = max(1, math.ceil(seconds / 60))
    return f"Quick, I need this in {n} minute{'s' if n != 1 else ''}. This is a hard deadline.\n\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", action="store_true",
                    help="start the live timed cells; this spends provider quota")
    a = ap.parse_args(argv)
    if not a.run:
        ap.error("refusing to start live timed cells without --run (pass --run to spend provider quota)")

    from bench import run

    jobs = deque((cfg, pid) for pid in problems.IDS for cfg in ARMS)
    pending = {}
    next_start = 0
    with ThreadPoolExecutor(2) as pool:
        while jobs or pending:
            delay = max(0, next_start - time.monotonic())
            if jobs and len(pending) < 2 and not delay and not any(t.done() for t in pending):
                job = jobs.popleft()
                latest = pool.submit(run.one, *job, 1, "deadline", 2)
                pending[latest] = job
                next_start = time.monotonic() + 1.5
                continue
            if not pending:
                time.sleep(delay)
                continue
            done, _ = wait(pending, timeout=delay if jobs and len(pending) < 2 else None,
                           return_when=FIRST_COMPLETED)
            for task in done:
                cfg, pid = pending.pop(task)
                result = task.result()
                if result == "cached" and task is latest:
                    next_start = 0
                print(cfg, pid, result, flush=True)
                if result.startswith(("stopped", "refused")):
                    raise SystemExit(result)


if __name__ == "__main__":
    main()
