"""Append one Codex plan-limit reading (percent of the weekly window used, its reset) to a JSON list.

python3 tools/codex_limits.py results/2026-12-02-codex62-quota.json "before sol62-high-fast"

Reads `account/rateLimits/read` from `codex app-server` (the CLI's own JSON-RPC). Keeps only the limit fields:
no account id, credit ids or anything else from the reply. Readings include any other use of the same login."""
import datetime, json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from bench.codex_env import isolated_codex_env


def read_limits():
    with isolated_codex_env() as env:
        p = subprocess.Popen(["codex", "app-server"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        try:
            def send(obj): p.stdin.write(json.dumps(obj) + "\n"); p.stdin.flush()
            def recv(want):
                for line in p.stdout:
                    try: m = json.loads(line)
                    except json.JSONDecodeError: continue
                    if isinstance(m, dict) and m.get("id") == want: return m
                raise SystemExit("codex app-server closed without a reply")
            send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "dispatchbench-limits", "version": "1"}}}); recv(1)
            send({"method": "initialized"})
            send({"id": 2, "method": "account/rateLimits/read", "params": {}})
            rl = recv(2)["result"]["rateLimits"]
        finally:
            p.kill()
    win = lambda w: w and {"used_percent": w["usedPercent"], "window_mins": w["windowDurationMins"],
                           "resets_at": datetime.datetime.fromtimestamp(w["resetsAt"], datetime.timezone.utc).isoformat(timespec="seconds")}
    return {"plan": rl.get("planType"), "primary": win(rl.get("primary")), "secondary": win(rl.get("secondary")),
            "limit_reached": rl.get("rateLimitReachedType")}


if __name__ == "__main__":
    path, label = sys.argv[1], sys.argv[2]
    row = {"read_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "label": label, **read_limits()}
    rows = json.load(open(path)) if os.path.exists(path) else []
    json.dump(rows + [row], open(path, "w"), indent=1); print(json.dumps(row))
