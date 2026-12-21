"""Loader for the raw-run index: the only place besides analysis.summarize that reads results/*.jsonl for the file list.
analysis.dataset folds file_index() into dataset.json's generated_from; analysis.raw_runs renders it. Standard library only."""
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parents[1]
SUPPORTING = (
    "results/manifest.json", "results/prices.json", "results/agentic_tests.json",
    "results/quality.jsonl", "results/quality_meta.json",
    "results/2026-11-01-hetzner-notes.json",
)


def read_bytes(path):
    """Read a regular, unlinked file without following a symlink."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
            raise OSError("refusing to read a linked or non-regular file")
        with os.fdopen(fd, "rb") as source:
            fd = None
            return source.read()
    finally:
        if fd is not None:
            try: os.close(fd)
            except OSError: pass


def sha256(path):
    return hashlib.sha256(read_bytes(path)).hexdigest()


def run_date(path, rows):
    match = re.search(r"\d{4}-\d{2}-\d{2}", path.name)
    if match:
        return match[0]
    dates = []
    for row in rows:
        for key, value in row.items():
            if key == "ts" or "date" in key.lower():
                match = re.match(r"\d{4}-\d{2}-\d{2}", str(value))
                if match:
                    try:
                        dates.append(date.fromisoformat(match[0]).isoformat())
                    except ValueError:
                        pass
    return min(dates, default="-")


def lanes(rows):
    families = set()
    for row in rows:
        cli = row.get("cli")
        if isinstance(cli, str) and cli:
            families.add(cli.split("-")[0])
            continue
        # Pipelines and older appendix rows have no cli field.
        text = " ".join(str(row.get(key, "")) for key in ("config", "builder", "builder_kind"))
        for pattern, family in ((r"haiku|sonnet|claude", "claude"),
                                (r"luna|sol|astra|terra|codex|gpt-", "codex"),
                                (r"grok", "grok"), (r"devin|swe-", "devin")):
            if re.search(pattern, text):
                families.add(family)
    return ", ".join(sorted(families)) or "-"


REPO_TASK_FILES = ("2026-10-22b-agentic", "2026-10-25-isolated-agentic", "2026-10-27-grok-agentic")


def repo_task_counts(root):
    """Per config and file: runs that are task complete (the headline: hidden and visible tests pass), and runs that passed our hidden suite alone."""
    out = []
    for name in REPO_TASK_FILES:
        path = root / "results" / f"{name}.jsonl"
        if not path.exists() or path.is_symlink():
            continue
        try:
            text = path.read_bytes().decode("utf-8", "replace")
        except OSError as exc:
            raise SystemExit(f"rawindex: cannot read {path}: {exc}")
        rows = []
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and isinstance(row.get("config"), str) and row["config"]:
                rows.append(row)
        for config in sorted({r["config"] for r in rows}):
            rr = [r for r in rows if r["config"] == config]
            hidden = sum(bool(r.get("hidden_pass")) for r in rr)
            done = sum(bool(r.get("task_complete", r.get("visible_pass") and r.get("hidden_pass"))) for r in rr)
            out.append(f"| {name} | {config} | {done}/{len(rr)} | {hidden}/{len(rr)} |")
    return out


def file_index(root=ROOT):
    """One entry per results/**/*.jsonl: run id, path, rows (non-empty lines), date, lanes, sha256."""
    out = []
    for path in sorted((root / "results").rglob("*.jsonl")):
        if path.is_symlink():
            continue
        try:
            text = path.read_bytes().decode("utf-8", "replace")
        except OSError as exc:
            raise SystemExit(f"rawindex: cannot read {path}: {exc}")
        lines = [line for line in text.splitlines() if line.strip()]
        rows = []
        for line in lines:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        run = path.relative_to(root / "results").with_suffix("").as_posix()
        try:
            digest = sha256(path)
        except OSError as exc:
            raise SystemExit(f"rawindex: cannot read {path}: {exc}")
        out.append({"run": run, "path": path.relative_to(root).as_posix(), "rows": len(lines), "date": run_date(path, rows), "lanes": lanes(rows), "sha256": digest})
    return out

