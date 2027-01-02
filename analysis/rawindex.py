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


def _refuse_symlinked_parents(path):
    path = os.fspath(path)
    p = path if os.path.isabs(path) else os.path.join(os.getcwd(), path)
    drive, tail = os.path.splitdrive(p)
    acc = drive + os.sep
    parts = [part for part in tail.split(os.sep) if part and part != "."]
    for part in parts[:-1]:
        if part == "..":
            acc = os.path.dirname(acc)
            continue
        acc = os.path.join(acc, part)
        if os.path.islink(acc):
            raise OSError(f"refusing to read through symlinked directory {acc}")
    cur = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.islink(cur):
            raise OSError(f"refusing to read through symlinked directory {cur}")
        parent = os.path.dirname(cur)
        if parent == cur:
            return
        cur = parent


def read_bytes(path):
    """Read a regular, unlinked file without following a symlink."""
    _refuse_symlinked_parents(path)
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


def cell(value):
    """Make a value safe for one Markdown table cell."""
    return str(value).replace("|", "&#124;").replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def run_date(path, rows):
    match = re.search(r"\d{4}-\d{2}-\d{2}", path.name)
    if match:
        try:
            return date.fromisoformat(match[0]).isoformat()
        except ValueError:
            pass
    dates = []
    for row in rows:
        for key, value in row.items():
            key = key.lower()
            if key == "ts" or key == "date" or key.startswith("date_") or key.endswith("_date"):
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


def _through_symlink(path, base):
    try: rel = path.relative_to(base)
    except ValueError: return False
    cur = base
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def _regular_file(path, base=None):
    try: st = os.lstat(path)
    except OSError: return False
    return stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not (base is not None and _through_symlink(path, base))


def repo_task_counts(root):
    """Per config and file: runs that are task complete (the headline: hidden and visible tests pass), and runs that passed our hidden suite alone."""
    out = []
    results = root / "results"
    if results.is_symlink():
        return out
    for name in REPO_TASK_FILES:
        path = results / f"{name}.jsonl"
        if not _regular_file(path, results):
            continue
        try:
            raw = read_bytes(path)
        except OSError as exc:
            raise SystemExit(f"rawindex: cannot read {path}: {exc}")
        _, parsed = _parse_jsonl(raw)
        rows = [row for row in parsed if isinstance(row.get("config"), str) and row["config"]]
        for config in sorted({r["config"] for r in rows}):
            rr = [r for r in rows if r["config"] == config]
            hidden = sum(bool(r.get("hidden_pass")) for r in rr)
            done = sum(bool(r["task_complete"] if r.get("task_complete") is not None else (r.get("visible_pass") and r.get("hidden_pass"))) for r in rr)
            out.append(f"| {cell(name)} | {cell(config)} | {done}/{len(rr)} | {hidden}/{len(rr)} |")
    return out


def _parse_jsonl(raw):
    """(non-empty line count, object rows) from JSONL bytes, keeping Unicode separators inside rows."""
    text = raw.decode("utf-8", "replace")
    lines = [line for line in re.split(r"\r\n|\r|\n", text) if line.strip()]
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return len(lines), rows


def file_index(root=ROOT):
    """One entry per results/**/*.jsonl: run id, path, rows (non-empty lines), date, lanes, sha256."""
    results = root / "results"
    out = []
    if results.is_symlink():
        return out
    for path in sorted(results.rglob("*.jsonl"), key=lambda p: p.relative_to(results).as_posix()):
        if not _regular_file(path, results):
            continue
        try:
            raw = read_bytes(path)
        except OSError as exc:
            raise SystemExit(f"rawindex: cannot read {path}: {exc}")
        count, rows = _parse_jsonl(raw)
        run = path.relative_to(results).with_suffix("").as_posix()
        digest = hashlib.sha256(raw).hexdigest()
        out.append({"run": run, "path": path.relative_to(root).as_posix(), "rows": count, "date": run_date(path, rows), "lanes": lanes(rows), "sha256": digest})
    return out

