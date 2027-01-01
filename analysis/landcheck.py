"""Before landing: show what this branch removes, so nothing vanishes by accident.

1. Rendered page: visible text lines and table headers in the base page but not in the new one.
2. Merges in base..HEAD: lines one side added that the merge result dropped.
3. Page integrity: facts the base page rendered that this page no longer renders,
   and placeholders in otherwise numeric table columns.

Exits 1 for unacknowledged findings. Intentional removals and page findings need
individual reasons in docs/landcheck_allow.json; --ack can also acknowledge removals.
"""
import argparse, json, os, re, subprocess, sys
from html.parser import HTMLParser
from pathlib import Path

from bench.sandbox_env import sandbox_env

PAGE = "results/report/page.html"
ERGO_PAGE = "results/report/ergo.html"
USED = "results/report/facts_used.json"
ALLOW = "docs/landcheck_allow.json"
SRC = re.compile(r"^(docs/.*\.tmpl\.md|docs/page/.*|analysis/.*\.py|bench/.*\.py|tests/.*\.py|tools/.*|Makefile)$")


def _git_env():
    return sandbox_env(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0", GIT_PAGER="cat")


class GitError(SystemExit):
    def __init__(self, args, returncode, stderr):
        detail = stderr.strip()
        msg = f"landcheck: git {' '.join(args)} failed (exit {returncode})"
        if detail: msg += f": {detail}"
        super().__init__(msg)
        self.git_args = args
        self.returncode = returncode
        self.stderr = stderr


def git(*a):
    cmd = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
    if a and a[0] == "diff":
        cmd += ["diff", "--no-ext-diff", "--no-textconv", *a[1:]]
    elif a and a[0] == "show":
        cmd += ["show", "--no-ext-diff", "--no-textconv", *a[1:]]
    else:
        cmd += list(a)
    p = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", env=_git_env())  # a binary file is not an error
    if p.returncode != 0:
        raise GitError(a, p.returncode, p.stderr)
    return p.stdout


def _show_path(ref, path, allow_missing=False):
    try:
        return git("show", f"{ref}:{path}")
    except GitError as exc:
        if not allow_missing:
            raise
        try:
            found = git("ls-tree", "-r", "--name-only", ref, "--", path)
        except GitError:
            raise exc
        if not found.strip():
            return None
        raise


class Text(HTMLParser):
    def __init__(self):
        super().__init__(); self.skip = 0; self.lines = set(); self.heads = []; self.cur = []; self.th = None; self.th_parts = []; self.in_th = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"): self.skip += 1
        if tag == "tr": self.th = []
        if tag == "th": self.in_th = False; self.th_parts = []; self.flush(); self.in_th = True
        if tag in ("p", "li", "td", "th", "h1", "h2", "h3", "h4", "summary", "figcaption", "caption", "tr", "br"): self.flush()

    def handle_endtag(self, tag):
        if tag in ("script", "style"): self.skip -= 1
        if tag in ("p", "li", "td", "th", "h1", "h2", "h3", "h4", "summary", "figcaption", "caption"): self.flush()
        if tag == "th":
            self.in_th = False
            if self.th is not None: self.th.append(" ".join(part for part in self.th_parts if part))
        if tag == "tr" and self.th: self.heads.append(" | ".join(self.th)); self.th = None

    def handle_data(self, d):
        if not self.skip: self.cur.append(d)

    def flush(self):
        t = " ".join("".join(self.cur).split()); self.cur = []; self.last = t
        if self.in_th: self.th_parts.append(t)
        if len(t) > 3: self.lines.add(t)


def read(html):
    p = Text(); p.last = ""; p.feed(html); p.flush(); return p


def page_removals(base):
    old, new = read(_show_path(base, PAGE, allow_missing=True) or ""), read(_read_page(PAGE))
    gone = sorted(old.lines - new.lines)
    heads = sorted(set(old.heads) - set(new.heads))
    return [f"page text: {t}" for t in gone] + [f"table header: {h}" for h in heads]


def merge_drops(base):
    out = []
    for line in git("log", "--merges", "--format=%H %h", f"{base}..HEAD").splitlines():
        parts = line.split()
        if len(parts) != 2: continue
        H, h = parts
        parents = git("rev-list", "--parents", "-n1", H).split()[1:]
        if len(parents) < 2: continue
        mb = (git("merge-base", parents[0], parents[1]) if len(parents) == 2
              else git("merge-base", "--octopus", *parents)).strip()
        for p in parents:
            for f in git("diff", "--name-only", mb, p).split():
                if not SRC.match(f): continue
                have = set((_show_path(H, f, allow_missing=True) or "").splitlines())
                in_hunk = False
                for l in git("diff", "-U0", mb, p, "--", f).splitlines():
                    if l.startswith("@@"):
                        in_hunk = True
                    elif in_hunk and l.startswith("+") and len(l.strip()) > 3 and l[1:] not in have:
                        out.append(f"merge {h} dropped {f}: {l[1:].strip()[:100]}")
    return out


class Tables(HTMLParser):
    """Read rendered cells, including inline spans, without counting group headers as data."""
    def __init__(self):
        super().__init__()
        self.tables = []; self.section = "page"; self.table = None; self.row = None; self.cell = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section": self.section = attrs.get("id", "page")
        if tag == "table":
            self.table = dict(section=self.section, rows=[]); self.tables.append(self.table)
        if self.table is None: return
        if tag == "tr": self.row = []
        if tag in ("td", "th") and self.row is not None:
            try:
                span = int(attrs.get("colspan", 1))
            except (TypeError, ValueError):
                span = 1
            self.cell = dict(tag=tag, text=[], span=span)

    def handle_data(self, data):
        if self.cell is not None: self.cell["text"].append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.cell["text"] = " ".join("".join(self.cell["text"]).split())
            self.row.append(self.cell); self.cell = None
        if tag == "tr" and self.row is not None:
            self.table["rows"].append(self.row); self.row = None
        if tag == "table": self.table = None


def placeholder_cells(html):
    parser = Tables(); parser.feed(html)
    out = []
    numeric = re.compile(r"[~≈≥≤<>+$€£\d.,%×:/→–−\-\s()\[\]]+(?:\s*s)?")
    for table in parser.tables:
        rows = table["rows"]
        heads = next(([c["text"] for c in row] for row in rows
                      if row and all(c["tag"] == "th" and c["span"] == 1 for c in row)), [])
        data = [row for row in rows if row and any(c["tag"] == "td" for c in row)
                and all(c["span"] == 1 for c in row)]
        for col in range(max(map(len, data), default=0)):
            values = [row[col]["text"] for row in data if len(row) > col]
            if not any(re.search(r"\d", v) and numeric.fullmatch(v) for v in values): continue
            for row in data:
                if len(row) <= col or row[col]["text"].casefold() not in ("–", "n/a", "all", ""): continue
                head = heads[col] if col < len(heads) else f"column {col + 1}"
                out.append(f"{table['section']} | {' / '.join(heads)} | {row[0]['text']} | {head}: {row[col]['text']!r}")
    return sorted(set(out))


def _load_allow():
    try:
        allow = json.loads(Path(ALLOW).read_text())
    except (OSError, ValueError, RecursionError) as exc:
        raise SystemExit(f"landcheck: cannot read {ALLOW}: {exc}")
    if not isinstance(allow, dict):
        raise SystemExit(f"landcheck: {ALLOW} must be a JSON object")
    for key in ("removals", "dropped_facts", "placeholder_cells"):
        if key in allow and not isinstance(allow[key], dict):
            raise SystemExit(f"landcheck: {ALLOW}: {key} must be an object")
    groups = allow.get("groups", {})
    if not isinstance(groups, dict) or any(not isinstance(g, dict) for g in groups.values()):
        raise SystemExit(f"landcheck: {ALLOW}: groups must be an object of objects")
    for group in groups.values():
        for key in ("removals", "dropped_facts", "placeholder_cells"):
            if key in group and (not isinstance(group[key], list)
                                 or any(not isinstance(item, str) for item in group[key])):
                raise SystemExit(f"landcheck: {ALLOW}: group {key} must be a list of strings")
    return allow


def _read_page(path):
    try:
        return Path(path).read_text()
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"landcheck: cannot read {path}: {exc}")


def page_integrity(base="origin/main"):
    """Dropped facts: rendered on base, no longer rendered here (a fact lost in a rewrite)."""
    from analysis import report
    used = set()
    rendered = report.render(used_facts=used)[2]
    ergo_used = set()
    ergo_rendered = report.render_ergo(used_facts=ergo_used)
    built = _read_page(PAGE)
    ergo_built = _read_page(ERGO_PAGE) if Path(ERGO_PAGE).exists() else ""
    shown = _show_path(base, USED, allow_missing=True)
    # No list on base (first landing with this guard): say so rather than report a silent zero.
    if shown is not None:
        try:
            base_used = json.loads(shown)
        except (ValueError, RecursionError) as exc:
            raise SystemExit(f"landcheck: cannot read {base}:{USED}: {exc}")
        if not isinstance(base_used, list) or any(not isinstance(item, str) for item in base_used):
            raise SystemExit(f"landcheck: {base}:{USED} must be a JSON list of strings")
        dropped = sorted(set(base_used) - (used | ergo_used))
    else:
        dropped = None
    cells = sorted(set(placeholder_cells(built) + placeholder_cells(ergo_built)))
    return dropped, cells, built == rendered and ergo_built == ergo_rendered


def allowed_reasons(allow, kind):
    """Expand exact finding lists sharing one reason; legacy flat entries still work."""
    reasons = dict(allow.get(kind, {}))
    for group in allow.get("groups", {}).values():
        reason = group.get("reason")
        if isinstance(reason, str) and reason.strip():
            for item in group.get(kind, []):
                reasons[item] = reason
    return reasons


def page_findings(base="origin/main"):
    dropped, cells, current = page_integrity(base)
    allow = _load_allow()
    items = [] if current else ["page differs from current render; rebuild before landcheck"]
    if dropped is None:  # first landing with this guard: say so rather than report a silent zero
        print(f"landcheck: dropped-facts check SKIPPED: {base} has no {USED}"); dropped = []
    for kind, found in (("dropped_facts", dropped), ("placeholder_cells", cells)):
        reasons = allowed_reasons(allow, kind)
        items += [f"{kind}: {key}" for key in found if not isinstance(reasons.get(key), str) or not reasons[key].strip()]
    return items


def removal_findings(items):
    reasons = allowed_reasons(_load_allow(), "removals")
    return [item for item in items if not isinstance(reasons.get(item), str) or not reasons[item].strip()]


def main():
    a = argparse.ArgumentParser(); a.add_argument("--base", default="origin/main"); a.add_argument("--ack", action="store_true")
    o = a.parse_args()
    probe = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{o.base}^{{commit}}"], capture_output=True, text=True, env=_git_env())
    if probe.returncode != 0:
        print(f"landcheck: unknown base ref {o.base!r}", file=sys.stderr)
        sys.exit(2)
    if not Path(PAGE).exists():
        print(f"landcheck: missing rendered page {PAGE}; run make report", file=sys.stderr)
        sys.exit(2)
    if not Path(ALLOW).exists():
        print(f"landcheck: missing allow list {ALLOW}", file=sys.stderr)
        sys.exit(2)
    integrity = page_findings(o.base)
    items = page_removals(o.base) + merge_drops(o.base)
    pending = removal_findings(items)
    for i in items: print(i)
    print(f"landcheck: {len(items)} removal(s) vs {o.base}" + ("; acknowledged" if o.ack and items else ""))
    print(f"landcheck: {len(pending)} removal(s) without individual reasons")
    for i in integrity: print(i)
    print(f"landcheck: {len(integrity)} unacknowledged page-integrity finding(s)")
    sys.exit(1 if integrity or (pending and not o.ack) else 0)


if __name__ == "__main__":
    main()
