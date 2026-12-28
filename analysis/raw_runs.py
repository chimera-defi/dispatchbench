"""Index published runs in place. Standard library only; no git or model calls."""
import argparse
from fnmatch import fnmatchcase
import hashlib
import os
import stat
import sys
from pathlib import Path

from analysis import rawindex
from analysis.rawindex import SUPPORTING, cell, sha256

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/RAW_RUNS.md"
CACHES = {
    "cache/calls": "Function completions, usage and call metadata",
    "cache/agentic": "Repo-task verdicts, usage and test summaries",
    "cache/grades": "Function verdicts and timing fractions",
    "cache/gated_repair": "Builds, visible-test gates and repair completions",
    "cache/plan_first": "Planner and builder completions",
    "cache/trim": "Harness-trim probe completions and usage",
    "results/solutions": "Graded Python answers and per-problem indexes",
}


_PATTERN_CACHE = {}


def _parse_patterns(patterns):
    key = tuple(patterns)
    hit = _PATTERN_CACHE.get(key)
    if hit is None:
        hit = []
        for pattern in patterns:
            negate = pattern.startswith("!")
            pattern = pattern.removeprefix("!")
            directory_only = pattern.endswith("/")
            name = pattern.rstrip("/")
            anchored = pattern.startswith("/") or "/" in name
            parts = tuple(pattern.strip("/").split("/")) if anchored else None
            hit.append((negate, directory_only, anchored, name, parts))
        _PATTERN_CACHE[key] = hit
    return hit


def _anchored_match_lengths(parts, pparts):
    n = len(parts)
    seen = {(0, 0)}
    todo = [(0, 0)]
    lengths = set()
    while todo:
        i, j = todo.pop()
        if j == len(pparts):
            lengths.add(i)
            continue
        glob = pparts[j]
        if glob == "**":
            start = i + (1 if j == len(pparts) - 1 else 0)
            for k in range(start, n + 1):
                state = (k, j + 1)
                if state not in seen:
                    seen.add(state); todo.append(state)
        elif i < n and fnmatchcase(parts[i], glob):
            state = (i + 1, j + 1)
            if state not in seen:
                seen.add(state); todo.append(state)
    return lengths


def _ignored_parts(parts, is_dir, specs):
    if "__pycache__" in parts:
        return True
    excluded = False
    n = len(parts)
    for negate, directory_only, anchored, name, pparts in specs:
        if anchored and "**" in pparts:
            lengths = _anchored_match_lengths(parts, pparts)
            match = any(length < n or is_dir for length in lengths) if directory_only else bool(lengths)
        elif anchored:
            k = len(pparts)
            if directory_only and k == n and not is_dir:
                match = False
            else:
                match = k <= n and all(fnmatchcase(parts[i], glob) for i, glob in enumerate(pparts))
        else:
            upto = n - 1 if directory_only and not is_dir else n
            match = any(fnmatchcase(parts[i], name) for i in range(upto))
        if match:
            excluded = not negate
    return excluded


def ignored(path, is_dir, patterns):
    """Match the root .gitignore's basename and slash-separated glob entries."""
    return _ignored_parts(path.parts, is_dir, _parse_patterns(patterns))


def _through_symlink(path, root):
    try: rel = path.relative_to(root)
    except ValueError: return False
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def published_files(directory, root=ROOT):
    """Walk actual files, including untracked files; prune ignored directories."""
    directory = Path(directory)
    root = Path(root)
    ignore = root / ".gitignore"
    try:
        ignore_text = ignore.read_text() if ignore.exists() else ""
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"raw_runs: cannot read {ignore}: {exc}")
    patterns = [line.strip() for line in ignore_text.splitlines()
                if line.strip() and not line.lstrip().startswith("#")]
    specs = _parse_patterns(patterns)
    files = []
    if _through_symlink(directory, root):
        return files
    for base, dirs, names in os.walk(directory):
        bpath = Path(base)
        relbase = () if bpath == root else bpath.relative_to(root).parts
        dirs[:] = sorted(name for name in dirs if not _ignored_parts(relbase + (name,), True, specs)
                         and not os.path.islink(os.path.join(base, name)))
        for name in names:
            if not _ignored_parts(relbase + (name,), False, specs):
                path = bpath / name
                try: st = path.lstat()
                except OSError: continue
                if stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                    files.append(path)
    return sorted(files, key=lambda p: p.relative_to(directory).as_posix())


def directory_hash(directory, root=ROOT):
    directory = root / directory
    files = published_files(directory, root)
    prefix = str(directory) + os.sep
    lines = sorted(f"{sha256(path)}  {str(path)[len(prefix):].replace(os.sep, '/')}\n" for path in files)
    return len(files), hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def link(path):
    safe = cell(path)
    return f"[{safe}](../{safe})"


def render(root=ROOT):
    out = ["# Raw run index", "",
           "Each Run rows entry is one JSONL file. `Rows` = non-empty lines, including malformed JSON and non-object values.",
           "Files stay at their committed paths. Verify a file from the repo root with `sha256sum <path>`.",
           "For a folder, hash each included file. Use paths relative to that folder, without a leading `./`.",
           'The aggregate is SHA-256 over lexically sorted lines of `<sha256>  <relpath>\\n`, encoded as UTF-8.',
           "The walker skips root `.gitignore` entries and `__pycache__`; it includes untracked files.",
           "Run this one-line shell command from the repo root (change `d` for another folder):", "",
           "```bash",
           '''d=cache/calls; python3 -c 'from analysis.raw_runs import published_files, ROOT; import sys; d=ROOT/sys.argv[1]; print("\\n".join(p.relative_to(d).as_posix() for p in published_files(d)))' "$d" | (cd "$d" && while IFS= read -r f; do [ -z "$f" ] || sha256sum "$f"; done) | LC_ALL=C sort | sha256sum''',
           "```", "", "## Run rows", "",
           "Run is the path relative to `results/`, without `.jsonl`. Date uses the filename first, then the earliest recorded timestamp or date; `-` means no timestamp recorded. Lanes name CLI families.",
           "Blank lines, malformed JSON and non-object values are skipped when deriving dates and lanes.", "",
           "| Run | Date | Lane(s) | Rows | SHA-256 | Link |",
           "|---|---|---|---:|---|---|"]
    for e in rawindex.file_index(root):
        out.append(f"| {cell(e['run'])} | {cell(e['date'])} | {cell(e['lanes'])} | {e['rows']} | `{e['sha256']}` | {link(e['path'])} |")
    counts = rawindex.repo_task_counts(root)
    if counts:
        out += ["", "## Repo-task pass counts", "",
                "One headline rule, task complete: hidden and visible tests (the delivered `tests/` directory) both pass. The hidden-suite count (our hidden suite alone) is the secondary column.",
                "Older rows lack `task_complete`; it is derived as `visible_pass and hidden_pass`.", "",
                "| Run | Config | Task complete | Passed our hidden tests |", "|---|---|---:|---:|"] + counts
    out += ["", "## Supporting files", "",
            "`manifest.json` and `dataset.json` are regenerated by",
            "[analysis.summarize](../analysis/summarize.py) and [analysis.dataset](../analysis/dataset.py).",
            "Their hashes hold only for the commit you read. Regenerate this index after rebuilding them.", "",
            "| File | SHA-256 |", "|---|---|"]
    for path in SUPPORTING:
        out.append(f"| {link(path)} | `{sha256(root / path)}` |")
    out += ["", "## Raw call caches", "", "| Folder | Holds | Files | Aggregate SHA-256 |", "|---|---|---:|---|"]
    for path, description in CACHES.items():
        count, digest = directory_hash(path, root)
        out.append(f"| {link(path + '/')} | {cell(description)} | {count} | `{digest}` |")
    out += ["", "## Not published, and why", "",
            "- `cache/raw/` and `cache/codex_harness/raw/`: full CLI transcripts carry host context, instruction files and local paths. Never committed.",
            "- `cache/agentic_raw/`: dropped from history on 2026-10-26 for the same reason. Do not restore.",
            "- `cache/quality/`, `cache/expected/`, `cache/tmp/`, `cache/*.log` and `artifacts/`: scratch and logs, rebuilt by the runners.",
            "- `results/review-sol61/review.bundle`: removed from the tree on 2026-10-28 because it contains a local home path and needs a parent commit outside public history, so it cannot be imported. Older commits still hold it. Read [the published review](../results/research/review-sol61/REVIEW.md) instead.",
            "", "## Pending", "",
            "Codex Terra (`gpt-6.1-terra`, `gpt-5.6-terra`) and Grok full-spectrum runs (branch `bench-runs`)",
            "and Devin `swe-1-6-slow` runs (branch `devin-runs`) are not on main yet.",
            "They will appear in the tables once landed and this file is regenerated.",
            "Pilot and trim Terra rows and the staged Grok rows above are separate from these pending runs.",
            "", "## Leak scan", "",
            "The publication scan covered home paths, email addresses, API keys and tokens",
            "(`sk-`, `sk-ant-`, `xai-`, `gh*_`, `AKIA`, JWTs and bearer tokens), private keys,",
            "IP addresses, the host name, instruction-file text and internal project words.",
            "Hits kept on purpose: the synthetic sandbox HOME for user `codex` set by",
            "[bench/codex_harness.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/codex_harness.py); `github.com/xai-org` (public vendor source link);",
            "Anthropic's noreply commit-trailer address in `.claude/workflows`; and",
            "`chimera-defi` / `chimera_defi` (repo owner). This doc describes the path and address without repeating them.", ""]
    return "\n".join(out)


def main(argv=None):
    from bench.run import write_file_atomic
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if docs/RAW_RUNS.md differs")
    args = parser.parse_args(argv)
    fresh = render()
    if args.check:
        try:
            have = rawindex.read_bytes(OUTPUT).decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            print(f"raw_runs: cannot read docs/RAW_RUNS.md: {exc}", file=sys.stderr)
            return 1
        if have != fresh:
            print("raw_runs: docs/RAW_RUNS.md differs; run python3 -m analysis.raw_runs")
            return 1
        print("raw_runs: docs/RAW_RUNS.md is current")
    else:
        try:
            write_file_atomic(OUTPUT, fresh)
        except OSError as exc:
            print(f"raw_runs: cannot write docs/RAW_RUNS.md: {exc}", file=sys.stderr)
            return 2
        print("raw_runs: wrote docs/RAW_RUNS.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
