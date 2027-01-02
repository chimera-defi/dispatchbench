"""Append one Codex plan-limit reading (percent of the weekly window used, its reset) to a JSON list.

python3 tools/codex_limits.py results/2026-12-02-codex62-quota.json "before sol62-high-fast"

Reads `account/rateLimits/read` from `codex app-server` (the CLI's own JSON-RPC). Keeps only the limit fields:
no account id, credit ids or anything else from the reply. Readings include any other use of the same login."""
import argparse, datetime, fcntl, json, math, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from bench.codex_env import isolated_codex_env
from bench.run import _refuse_symlinked_dirs, read_regular, write_file_atomic
from bench.run import scrub_secrets



def _fail_on_error(reply, what):
    err = reply.get("error") if isinstance(reply, dict) else None
    if err is None:
        return
    msg = err.get("message") if isinstance(err, dict) else err
    code = err.get("code") if isinstance(err, dict) else None
    if code is not None and not isinstance(code, str):
        code = json.dumps(code, default=str)
    if not isinstance(msg, str):
        msg = json.dumps(msg, default=str) if msg is not None else ""
    msg = scrub_secrets(msg)
    code = scrub_secrets(code) if isinstance(code, str) else ""
    def strip_ids(t):
        t = re.sub(r"(?i)(?<![A-Za-z0-9])(?:acct|account|org|credit|cred|user|team|workspace)[ _-]?id[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9_-]+[\"']?", "[REDACTED]", t)
        return re.sub(r"(?i)(?<![A-Za-z0-9])(?:acct|account|org|credit|cred|user|team|workspace)(?:[ \t]*[\"']?)?([ _:=-]?)[ \t]*[\"']?([A-Za-z0-9_-]+)[\"']?(?![A-Za-z0-9])",
                      lambda m: "[REDACTED]" if "_" in (m.group(1) + m.group(2)) or re.search(r"[0-9]", m.group(2)) or m.group(1) in ("=", ":") or (m.group(1) == "-" and len(m.group(2)) <= 3) else m.group(0), t)
    raise SystemExit(f"codex_limits: codex {what} error {strip_ids(code)}: {strip_ids(msg)}")


def read_limits():
    try:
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
                send({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "dispatchbench-limits", "version": "1"}}}); _fail_on_error(recv(1), "initialize")
                send({"method": "initialized"})
                send({"id": 2, "method": "account/rateLimits/read", "params": {}})
                reply = recv(2)
                _fail_on_error(reply, "app-server")
                result = reply.get("result") if isinstance(reply, dict) else None
                if not isinstance(result, dict):
                    raise SystemExit("codex_limits: codex app-server returned no result for account/rateLimits/read")
                rl = result.get("rateLimits") if isinstance(result, dict) else None
                if not isinstance(rl, dict):
                    rl = {}
            finally:
                p.kill()
    except OSError as exc:
        raise SystemExit(f"codex_limits: cannot run codex app-server: {exc}")
    def win(w):
        if not isinstance(w, dict): return None
        def num(v):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return None
            try:
                return v if math.isfinite(float(v)) else None
            except OverflowError:
                return None
        used, mins, reset = num(w.get("usedPercent")), num(w.get("windowDurationMins")), num(w.get("resetsAt"))
        if used is None or mins is None or reset is None:
            return None
        try:
            resets_at = datetime.datetime.fromtimestamp(reset, datetime.timezone.utc).isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            return None
        return {"used_percent": used, "window_mins": mins, "resets_at": resets_at}
    text = lambda v: scrub_secrets(v) if isinstance(v, str) else None
    return {"plan": text(rl.get("planType")), "primary": win(rl.get("primary")), "secondary": win(rl.get("secondary")),
            "limit_reached": text(rl.get("rateLimitReachedType"))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path"); ap.add_argument("label")
    a = ap.parse_args(argv)
    if not a.path.strip():
        ap.error("path must not be empty")
    if not a.label.strip():
        ap.error("label must not be empty")
    directory = os.path.dirname(a.path) or "."
    try:
        _refuse_symlinked_dirs(directory)
        os.makedirs(directory, exist_ok=True)
        dir_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        raise SystemExit(f"codex_limits: cannot write {a.path}: {exc}")
    try:
        fcntl.flock(dir_fd, fcntl.LOCK_EX)
        rows = []
        if os.path.lexists(a.path):
            try:
                rows = json.loads(read_regular(a.path))
            except (OSError, ValueError) as exc:
                raise SystemExit(f"codex_limits: cannot read {a.path}: {exc}")
            if not isinstance(rows, list):
                raise SystemExit(f"codex_limits: {a.path} is not a JSON list")
        row = {"read_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "label": a.label, **read_limits()}
        try:
            write_file_atomic(a.path, json.dumps(rows + [row], indent=1))
        except OSError as exc:
            raise SystemExit(f"codex_limits: cannot write {a.path}: {exc}")
    finally:
        os.close(dir_fd)
    print(json.dumps(row))


if __name__ == "__main__":
    main()
