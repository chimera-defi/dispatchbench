"""make audit: fail if any committed number disagrees with the data. No model calls, standard library only.

1. results/report/tables.md and results/manifest.json equal what analysis.summarize computes now
   from the graded rows.
2. Every chart in results/report/charts equals what analysis.charts draws from that summary.
3. results/report/luna_rescue.md equals the table analysis.luna_rescue computes from the appendix rows; results/report/agy_slice.md and
   results/report/terra_priority.md equal what analysis.agy_slice and analysis.terra_priority render.
4. README.md, docs/REPORT.md, results/report/page.html and results/report/facts_used.json equal what analysis.report renders from the
   template; docs/RAW_RUNS.md equals analysis.raw_runs; the generated blocks of results/README.md (file index, row counts) and
   docs/SETUP.md (lanes and CLI versions) equal analysis.docs_index, and every results entry has a note there; results/dataset.json
   equals what analysis.dataset builds from the jsonl files (results/report/og.png needs a browser and is not compared).
5. The templates (README, report, page and docs/page/*.html text) hold no digit of their own outside {{facts}}, code spans and link targets,
   except the categories listed with a reason in docs/audit_allow.json (versions, years, deviation and finding ids, the name pass@1).
"""
import argparse, html, json, os, re, sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
from bench.fsutil import read_regular
from analysis import agy_slice, charts, configs, dataset, docs_index, luna_rescue, page as pagew, raw_runs, report, summarize, terra_priority
from analysis.summarize import ROOT, RES

ALLOW = os.path.join(ROOT, "docs", "audit_allow.json")
NUM = re.compile(r"(?<![\w.\-/^])(\d+(?:[.,]\d+)*)(?!\d|\.\d|[\-‑]\w)")


def same(label, want, path, fails):
    if os.path.exists(path):
        try:
            have = read_regular(path)
        except (OSError, UnicodeDecodeError) as exc:
            fails.append(f"{label}: cannot read {os.path.relpath(path, ROOT)}: {exc}")
            return 1
    else:
        have = None
    if have != want:
        fails.append(f"{label}: {os.path.relpath(path, ROOT)} differs from what the data give (run make report)")
    return 1


PAGE_HTML = [os.path.join(ROOT, "docs", "page", f) for f in ("shell.html", "explorer.html", "any_pair.html")]


def visible(text):
    """The words of an HTML template: scripts, styles, tags and attributes dropped."""
    # A dropped block keeps its own line breaks, so a literal found later still reports its real line.
    text = re.sub(r"<(script|style)\b.*?</\1>", lambda m: " " + "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"<[^>]*>", " ", text)


def scan(line):
    """The part of a template line that is the author's own prose, with tokens, code spans and link targets removed."""
    t = re.sub(r"\{\{chart:[^|}]*\|", " ", line)  # keep chart captions in the scan
    t = re.sub(r"\{\{[^{}]*\}\}", " ", t)
    t = re.sub(r"`[^`]*`", " ", t)
    t = re.sub(r"\]\([^)]*\)", "]", t)
    t = re.sub(r"<[^>]*>", " ", t)
    return re.sub(r"^(\s*)\d+\. ", r"\1", t)  # ordered-list markers


def allowed(t, m, allow):
    """Index of the allow entry whose pattern covers the literal at match m, or None."""
    for i, a in enumerate(allow):
        if any(h.start() <= m.start() and m.end() <= h.end() for h in re.finditer(a["regex"], t)): return i


def template_literals(paths=None):
    """(template, line number, literal, scanned line, match) for every number the templates write themselves."""
    out = []
    for path in paths or (report.README_TEMPLATE, report.TEMPLATE, report.PAGE_TEMPLATE, report.ERGO_TEMPLATE, *PAGE_HTML):
        try:
            text = read_regular(path)
        except (OSError, UnicodeDecodeError) as exc:
            raise SystemExit(f"audit: cannot read {os.path.relpath(path, ROOT)}: {exc}")
        if path.endswith(".html"): text = visible(text)
        for no, line in enumerate(text.split("\n"), 1):
            t = scan(line)
            out += [(os.path.relpath(path, ROOT), no, m.group(1), t, m) for m in NUM.finditer(t)]
    return out


def stray_literals(literals, allow):
    """(failures, allow entries used): a template digit is a failure unless it sits inside an allowed pattern."""
    used = set(); stray = []
    for path, no, lit, t, m in literals:
        hit = allowed(t, m, allow)
        if hit is not None: used.add(hit)
        else: stray.append(f"{path}:{no}: literal {lit!r} is not a {{{{fact}}}} and matches no category in docs/audit_allow.json")
    return stray, used


DATA_BLOCK = re.compile(r'<script type="application/json" id="data">(.*?)</script>', re.S)


def block_strings(o):
    if isinstance(o, str): yield o
    elif isinstance(o, dict):
        for v in o.values(): yield from block_strings(v)
    elif isinstance(o, list):
        for v in o: yield from block_strings(v)
    elif isinstance(o, (int, float)) and not isinstance(o, bool): yield repr(o)


def page_numbers_missing(page, allow):
    """Numbers in the page's visible text (scripts, styles, SVG, tags and attributes dropped) that are not in its embedded data block
    and not in an allowed category (versions, years, deviation and finding ids, pass@1)."""
    m = DATA_BLOCK.search(page)
    if not m: return ["page has no embedded data block"]
    try:
        data = json.loads(m.group(1))
    except RecursionError:
        return ["page: embedded data block is nested too deeply to parse"]
    except ValueError as exc:
        return [f"page: embedded data block is not valid JSON: {exc}"]
    try:
        have = {x.group(1) for s in block_strings(data) for x in NUM.finditer(s)}
    except RecursionError:
        return ["page: embedded data block is nested too deeply to compare"]
    text = DATA_BLOCK.sub(" ", page)
    text = re.sub(r"<(script|style|svg|title)\b.*?</\1>", " ", text, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]*>", " ", text))
    out = set()
    for line in text.split("\n"):
        t = re.sub(r"^(\s*)\d+\. ", r"\1", line)
        for x in NUM.finditer(t):
            if x.group(1) not in have and allowed(t, x, allow) is None: out.add(x.group(1))
    return [f"page: number {n} is visible but not in the embedded data block" for n in sorted(out)]


def _json_too_deep(value, limit=500):
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > limit: return True
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args([] if argv is None else argv)
    fails = []; checked = 0
    s, tab, man = summarize.build()
    ds = dataset.build(s)
    checked += same("tables", tab, os.path.join(RES, "report", "tables.md"), fails)
    have_manifest = os.path.join(RES, "manifest.json")
    if os.path.exists(have_manifest):
        checked += 1
        try:
            current = json.loads(read_regular(have_manifest))
            if _json_too_deep(current) or _json_too_deep(man):
                raise RecursionError
            differs = json.dumps(current, indent=1) != json.dumps(man, indent=1)
        except RecursionError:
            fails.append("manifest: results/manifest.json is nested too deeply to compare")
        except (OSError, ValueError) as exc:
            fails.append(f"manifest: cannot read results/manifest.json: {exc}")
        else:
            if differs:
                fails.append("manifest: results/manifest.json differs from what the data give (run make report)")
    else:
        checked += same("manifest", json.dumps(man, indent=1), have_manifest, fails)
    for name, body in charts.build(ds).items():
        if body: checked += same("chart", body, os.path.join(charts.OUT, name), fails)
    checked += same("luna rescue", luna_rescue.table(luna_rescue.arms()) + "\n", os.path.join(RES, "report", "luna_rescue.md"), fails)
    checked += same("agy slice", agy_slice.render(), os.path.join(RES, "report", "agy_slice.md"), fails)
    checked += same("terra priority", terra_priority.render(), os.path.join(RES, "report", "terra_priority.md"), fails)
    used = set()
    readme, full, page = report.render(used_facts=used)
    ergo_used = set()
    ergo = report.render_ergo(used_facts=ergo_used)
    checked += same("facts used", json.dumps(sorted(used | ergo_used), indent=0) + "\n", dataset.FACTS_USED, fails)
    checked += same("readme", readme, report.README, fails)
    checked += same("report", full, report.REPORT, fails)
    checked += same("page", page, report.PAGE, fails)
    checked += same("ergo page", ergo, report.ERGO_PAGE, fails)

    try:
        raw = read_regular(str(raw_runs.OUTPUT)) if raw_runs.OUTPUT.exists() else ""
    except (OSError, UnicodeDecodeError) as exc:
        fails.append(f"raw runs: cannot read {os.path.relpath(raw_runs.OUTPUT, ROOT)}: {exc}")
        raw = None
    if raw is not None and raw != raw_runs.render(): fails.append("raw runs: docs/RAW_RUNS.md differs from what the data give (run make report)")
    checked += 1
    for path in docs_index.BLOCKS:  # the results/ index and the SETUP lanes tables are rebuilt from the row files
        checked += same("docs index", docs_index.render(path), path, fails)
    fails += docs_index.problems()  # every results entry has a note, every cli a label
    checked += same("dataset", dataset.text(ds), dataset.PATH, fails)  # the cached table equals what the rows give
    fails += configs.check_registry(dataset.keys(ds))  # every config with rows is registered, and every entry has rows
    fails += configs.unregistered_runs(RES)  # and no results file outside SOURCES can hide a config
    # Tooltip wrappers preserve the original catalog cell text and values.
    catalog_page = re.sub(r'<(abbr|tspan) class="notation-use"[^>]*>(.*?)</\1>', r'\2', page)
    for e in pagew.catalog_rows(ds):  # The short page retains current evidence; raw_runs audits the archive.
        mark = (f"{e['task_complete']}/{e['n']} complete ({e['hidden_pass']}/{e['n']} hidden)"
                if e["rule"] == dataset.RULE_COMPLETE else dataset.finished_text(e, f"{e['passes']}/{e['n']}"))
        cell = f">{html.escape(e['display'])}</td><td>{mark}</td>"
        if cell not in catalog_page: fails.append(f"page: {e['id']} is missing from the page's evidence catalog, or its pass count differs from the dataset")
    if "https://github.com/chimera-defi/dispatchbench/blob/main/docs/RAW_RUNS.md" not in page:
        fails.append("page: archived evidence needs its raw-results link")
    checked += 1

    try:
        allow = json.loads(read_regular(ALLOW))
        if not isinstance(allow, list) or any(not isinstance(a, dict) or not isinstance(a.get("name"), str) or not isinstance(a.get("regex"), str) for a in allow):
            raise ValueError("expected a list of {name, regex} objects")
        for a in allow:
            re.compile(a["regex"])
    except RecursionError:
        fails.append("docs/audit_allow.json: nested too deeply to read")
        allow = None
    except (OSError, ValueError, re.error) as exc:
        fails.append(f"docs/audit_allow.json: cannot read: {exc}")
        allow = None
    if allow is None:
        literals, stray, used = [], [], set()
    else:
        literals = template_literals()
        stray, used = stray_literals(literals, allow)
        fails += stray
        fails += [f"docs/audit_allow.json: category {a['name']!r} no longer matches the templates" for i, a in enumerate(allow) if i not in used]
        fails += page_numbers_missing(page, allow)
        fails += [f"ergo {m}" if not m.startswith("page:") else "ergo" + m[4:] for m in page_numbers_missing(ergo, allow)]
    print(f"audit: {checked} generated files compared, {len(literals)} template literals checked, {len(literals) - len(stray)} in {len(allow or [])} allowed categories")
    if fails:
        print("\n".join("FAIL " + f for f in fails)); sys.exit(1)
    print("audit: OK, every committed number matches the data")


if __name__ == "__main__":
    main(sys.argv[1:])
