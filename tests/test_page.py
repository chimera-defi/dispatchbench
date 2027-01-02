"""Page guards for operator-reported regressions, run against results/report/page.html."""
import re
import xml.etree.ElementTree as ET
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from analysis import configs, dataset, labels, page

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'results/report/page.html').read_text()
SECTIONS = ['winner', 'pareto', 'results', 'fail', 'pipes', 'equiv', 'astra63', 'gpt62', 'gemini', 'grok', 'extras', 'fair', 'interesting', 'conclusion',
            'method', 'problems', 'tokens', 'limits', 'notes', 'credits']
TOPBAR = ('<div class="ds-topbar"><div><a href="https://chimericlabs.xyz/research.html">← Research</a>\n'
          '<a href="https://github.com/chimera-defi/dispatchbench">Source on GitHub</a>\n'
          '<a href="https://github.com/chimera-defi" class="gh" rel="noreferrer">Organization</a></div></div>')


def test_first_choice_fonts_are_requested():
    urls = [unescape(u) for t in re.findall(r'<link\b[^>]*>', HTML) if 'rel="stylesheet"' in t
            for u in re.findall(r'href="([^"]+)"', t) if urlsplit(unescape(u)).hostname == 'fonts.googleapis.com']
    requested = {f.split(':')[0] for u in urls for f in parse_qs(urlsplit(u).query).get('family', [])}
    for token in ('body', 'heading', 'mono'):
        family = re.findall(r'--font-' + token + r'\s*:\s*([^,;]+)', HTML)[-1].strip('" ')
        if family not in {'system-ui', 'ui-monospace', 'monospace', 'sans-serif', 'serif'}:
            assert family in requested, (token, family, requested)
    assert {'Archivo', 'Hanken Grotesk', 'IBM Plex Mono'} <= requested


def test_page_assets_refuse_symlinks(tmp_path, monkeypatch):
    (tmp_path / "analysis").mkdir()
    page_dir = tmp_path / "docs" / "page"
    page_dir.mkdir(parents=True)
    victim = tmp_path / "victim.css"
    victim.write_text("SECRET")
    for name in ("tokens.css", "topbar.css", "style.css", "disclose.css"):
        (page_dir / name).write_text(name)
    (page_dir / "tokens.css").unlink()
    (page_dir / "tokens.css").symlink_to(victim)
    monkeypatch.setattr(page, "__file__", str(tmp_path / "analysis" / "page.py"))
    with pytest.raises(OSError):
        page.styles()


def test_page_is_self_contained():
    for m in re.finditer(r'<link\b[^>]*>', HTML):
        tag = m[0]
        if 'stylesheet' in tag:
            assert re.search(r'href="(https?:)?//', tag), tag
    assert not re.search(r'\b(?:src|href)="\.{1,2}/', HTML)
    css = '\n'.join(s.strip() for s in re.findall(r'<style>(.*?)</style>', HTML, re.S))
    expected = '\n'.join((ROOT / 'docs/page' / n).read_text().strip() for n in ('tokens.css', 'topbar.css', 'style.css', 'disclose.css'))
    assert css == expected
    for name in ('--color-surface', '--accent'):
        assert re.search(re.escape(name) + r'\s*:', css), name


def test_title_and_topbar():
    heads = re.findall(r'<h1[^>]*>(.*?)</h1>', HTML, re.S)
    assert heads == ['DispatchBench: which model should a coding task go to?']
    assert HTML.index('<h1') < HTML.index('<svg')
    for report in (HTML, (ROOT / 'results/report/ergo.html').read_text()):
        assert report.count(TOPBAR) == 1
        assert report.index('<header class="ds-header">') < report.index(TOPBAR) < report.index('<main id="article">')
        assert '<a class="skip" href="#article">Skip to content</a>' in report
        nav = re.search(r'<nav class="nav" aria-label="Primary">(.*?)</nav>', report, re.S)[1]
        assert re.findall(r'>([^<]+)</a>', nav) == ['ChimericLabs', 'Portfolio', 'Research', 'Services', 'GitHub', 'Contact']
        assert 'href="https://chimericlabs.xyz/" class="nav-brand"' in nav
        assert 'href="https://chimericlabs.xyz/research.html" aria-current="page"' in nav
        assert 'href="https://chimericlabs.xyz/#services" class="contact"' in nav


class Charts(HTMLParser):
    VOID = {'input', 'meta', 'link', 'br', 'hr', 'img', 'wbr'}

    def __init__(self):
        super().__init__(); self.stack = []; self.charts = 0; self.xfig = False; self.explorer = False; self.explorer_pareto = False
        self.price_speed = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag not in self.VOID: self.stack.append((tag, a))
        ids = {s[1].get('id') for s in self.stack}
        closed = any(t == 'details' for t, _ in self.stack)
        if tag == 'svg' and 'hero-wide' in a.get('class', '') and a.get('role') == 'img' and 'pareto' in ids and not closed:
            self.charts += 1
        if a.get('id') == 'ex-chart' and 'pareto' in ids and not closed: self.explorer = True
        if tag == 'figure' and a.get('id') == 'xfig' and 'extras' in ids: self.xfig = True
        if a.get('id') == 'ergo-plot' and 'results' in ids and not closed: self.price_speed = True

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]; break


def test_charts_visible_with_details_closed_and_xfig_present():
    p = Charts(); p.feed(HTML)
    assert p.explorer and p.xfig
    for frag in ('<button type="button" id="pair-speed-preset" aria-pressed="true" aria-controls="pair-speed">Speed vs $ per pass</button>',
                 '<div id="pair-speed" class="chart">', '<div id="pair-custom" hidden>', '<p id="speed-vs-per-pass" class="ctl pair-presets"',
                 '<details open><summary>Explore tokens, reasoning, and latency</summary>'):
        assert frag in HTML, frag


def test_speed_chart_ticks_are_sparse():
    charts = [ET.fromstring(s) for s in re.findall(r'<svg\b.*?</svg>', HTML, re.S)
              if 'against median seconds per call' in s.split('>', 1)[0]]
    assert len(charts) == 4
    for chart in charts:
        ticks = [t for t in chart.findall('{http://www.w3.org/2000/svg}text')
                 if 'x-tick' in t.get('class', '').split() and re.fullmatch(r'\d+ s', t.text or '')]
        assert 2 <= len(ticks) <= 8
        xs = [float(t.get('x')) for t in ticks]
        assert all(b - a >= 40 for a, b in zip(xs, xs[1:], strict=False)), xs


def boxes(labels):
    out = []
    for x, y, anchor, txt in labels:
        w = len(unescape(txt)) * 5.5
        left = float(x) - w if anchor == 'end' else float(x) - w / 2 if anchor == 'middle' else float(x)
        out.append((txt, left, float(y) - 11, left + w, float(y) + 3))
    return out


def overlaps(bs):
    return [(a[0], b[0]) for i, a in enumerate(bs) for b in bs[i + 1:]
            if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]]


def test_scatter_labels_do_not_overlap():
    assert overlaps(boxes([('10', '20', 'start', 'aaaa (100%)')] * 2))  # the detector works
    bad, seen = [], 0
    for svg in re.findall(r'<svg.*?</svg>', HTML, re.S):
        labs = re.findall(r'<text x="([\d.-]+)" y="([\d.-]+)" text-anchor="(\w+)" class="lbl[^"]*" data-cat="(\w+)" data-set="(\w+)">([^<]*)</text>', svg)
        if labs:
            seen += 1
            bad += overlaps(boxes([(x, y, a, c + ':' + t) for x, y, a, c, _, t in labs]))
    assert seen >= 4 and bad == []


def test_sections_ids_and_permalinks():
    ids = re.findall(r'\sid="([^"]+)"', HTML)
    assert len(ids) == len(set(ids))
    assert re.findall(r'<section\b[^>]*?\bid="([^"]+)"', HTML) == SECTIONS
    toc = re.search(r'<nav class="toc"[^>]*>(.*?)</nav>', HTML, re.S)[1]
    assert re.findall(r'href="#([^"]+)"', toc) == SECTIONS  # the contents strip lists every section, in page order
    for s in SECTIONS:
        m = re.search(r'<section\b[^>]*?\bid="' + s + r'"[^>]*>.*?<h[1-6][^>]*>(.*?)</h[1-6]>', HTML, re.S)
        assert f'<a class="hlink" href="#{s}" aria-label="Link to this section: ' in m[1], s
    assert re.findall(r'<li class="prow" id="(p\d\d)"|<li id="(pilot-[^"]+)"', HTML)  # problem rows exist
    for i in range(1, 16):
        assert f'href="#p{i:02}" aria-label="Link to this section' in HTML, i


def test_sortable_headers_and_script_inlined():
    script = (ROOT / 'docs/page/sort.js').read_text().strip().replace(
        '__RESCUE_SET_LABEL__', __import__('json').dumps(configs.set_label('rescue set')))
    assert script in [b.strip() for b in re.findall(r'<script>(.*?)</script>', HTML, re.S)]


def test_explorer_chart_first_then_legend_then_controls():
    elements = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs): elements.append((tag, dict(attrs)))
    P().feed(HTML)
    chart = next(i for i, (_, a) in enumerate(elements) if a.get('id') == 'ex-chart')
    svg = next(i for i, (t, _) in enumerate(elements) if i > chart and t == 'svg')
    legend = next(i for i, (_, a) in enumerate(elements) if a.get('id') == 'ex-legend')
    assert svg < legend
    assert re.search(r'</svg></div>\s*<div id="ex-legend"', HTML)
    for i, (_, a) in enumerate(elements):
        if a.get('id') in {'ex-set', 'ex-floor', 'ex-colour', 'ex-config-list', 'ex-reset'} or set(a.get('class', '').split()) & {'ex-controls', 'ex-filters', 'ex-configs'}:
            assert legend < i, a


def test_grok_section_bytes_pinned():
    import hashlib
    body = re.search(r'<section id="grok">.*?</section>', HTML, re.S)[0]
    original, restored = body.split('<details class="small"><summary>Grok comparisons and methods</summary>', 1)
    assert hashlib.sha256((original + '</section>').encode()).hexdigest() == 'cc8bbef3d03d5faf2b4940674863dea160267a0eb779557d261468809ff66b45'  # 2026-12-22: the cut Grok row now labels its cost as finished calls only; 2026-12-05: section renamed Other models; it opens with who it is for, the answer and three bullets, then the table and collapsed run notes
    assert 'id="closest-lanes-by-pass-rate"' in restored and 'id="devin"' in restored


def test_every_config_family_appears_on_the_page():
    rows = dataset.read()['rows']
    families = {r['family'] for r in rows}
    assert {'Claude', 'Codex', 'Grok', 'Devin', 'Hetzner', 'Inkling'} <= families
    for family in sorted(families):
        assert family in HTML, family
    for name in {r['display'] for r in rows}:
        assert unescape(name) in unescape(HTML) or name in HTML, name


def hero_svgs():
    fig = page.hero(dataset.view(dataset.read()))  # the static drawing is no longer on the page; it still feeds the share card
    return re.findall(r'<svg\b.*?</svg>', fig, re.S)


def test_pick_sentences_sit_inside_the_picks_block():
    block = re.search(r'<div class="wpicks">.*?</div>\s*</div>|<div class="wpicks">.*', HTML, re.S)[0]
    facts = dataset.read()['facts']
    for pick in dataset.WINNER_PICKS.values():
        assert unescape(facts['winner_' + pick]) in unescape(re.sub(r'<[^>]+>', '', block)), pick
    assert block.count('class="wpick ') == len(dataset.WINNER_PICKS)


def test_hero_labels_are_readable_and_every_config_is_titled():
    plotted = page.main_ladder_rows(dataset.view(dataset.read()))
    svgs = hero_svgs()
    assert len(svgs) == 2
    full = [c for c, v in plotted if v['passes'] == v['n']]
    for svg in svgs:
        sizes = [float(x) for x in re.findall(r'<text\b[^>]*font-size=\'([\d.]+)\'', svg)]
        assert sizes and min(sizes) >= 12
        assert svg.count('<title>') == len(plotted)
        assert 'rotate(' not in svg
        texts = [unescape(re.sub(r'<[^>]+>', '', x)) for x in re.findall(r'<text\b[^>]*>(.*?)</text>', svg, re.S)]
        for c, _ in plotted:  # every plotted config is named on the drawing itself, at both widths (a <title> alone does not count)
            assert any(x == labels.DISP(c) or x.startswith(labels.DISP(c) + ' ✓') for x in texts), c
        flag = [re.search(r"x1='([\d.]+)'[^>]*x2='([\d.]+)'", line) for line in re.findall(r'<line\b[^>]*>', svg) if "stroke-width='1.25'" in line]
        marks = [float(m[1]) for m in flag]; tops = [float(m[2]) for m in flag]
        assert len(marks) == len(full)  # one straight line per 100% mark
        ends = {float(x) for x in re.findall(r"<text x='([\d.]+)'[^>]*text-anchor='end'", svg)}
        assert all(any(abs(px - 5 - e) < 0.11 for e in ends) for px in tops)  # each line has its label ending beside it
        rings = [float(x) for x in re.findall(r"<circle cx='([\d.]+)'[^>]*r='11'", svg)]
        assert len(rings) == len(dataset.WINNER_PICKS) and all(any(abs(r - x) < 0.11 for x in marks) for r in rings)  # and stands on its mark
        boxes = []
        for x, y, anchor, weight, body in re.findall(r"<text x='([\d.]+)' y='([\d.]+)'[^>]*text-anchor='(\w+)'[^>]*font-weight='(\w+)'[^>]*>(.*?)</text>", svg, re.S):
            w = (7 if weight == '700' else 6.5) * len(unescape(re.sub(r'<[^>]+>', '', body))); x, y = float(x), float(y)
            left = x - w if anchor == 'end' else x - w / 2 if anchor == 'middle' else x
            boxes.append((left, y - 10, left + w, y + 2))
        clash = [(p, q) for i, p in enumerate(boxes) for q in boxes[i + 1:] if p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]]
        assert not clash, clash  # no two pieces of chart text overlap


def test_results_row_escapes_dataset_text():
    """Verdicts, cost labels and missing markers are data text, not markup."""
    out = page.row("cfg", "var(--codex)", 1, 1, None, None, None, "<b>verdict</b>",
                   rate=1.0, key="key", cost_label="<cost>", missing_label="<missing>")
    for raw in ("<b>verdict</b>", "<cost>", "<missing>"):
        assert raw not in out
    for escaped in ("&lt;b&gt;verdict&lt;/b&gt;", "&lt;cost&gt;", "&lt;missing&gt;"):
        assert escaped in out


def test_pick_rows_match_the_winner_picks():
    ladder = re.search(r'<tbody><tr class="grp"><th colspan="6">Main ladder: 12 problems.*?</tbody>', HTML, re.S)[0]
    assert ladder.count('class="pickrow"') == len(dataset.WINNER_PICKS)


def test_narrow_hero_shows_haiku_high_budget_pick():
    assert 'haiku-high ✓ budget' in unescape(re.sub(r'<[^>]+>', '', hero_svgs()[1]))


def test_hero_flagpole_tops_are_spread():
    for svg in hero_svgs():
        tops = sorted(float(re.search(r"x2='([\d.]+)'", line)[1])
                      for line in re.findall(r'<line\b[^>]*>', svg) if "stroke-width='1.25'" in line)
        assert all(b - a >= 5 for a, b in zip(tops, tops[1:], strict=False)), tops


def test_hero_svg_file_is_not_emitted():
    from analysis import charts
    assert 'hero.svg' not in charts.build()
    assert not (ROOT / 'results/report/charts/hero.svg').exists()


def test_results_short_tables_split_old_rows_once():
    section = re.search(r'<section\b[^>]*\bid="results"[^>]*>.*?</section>', HTML, re.S)[0]
    tables = [t for t in re.findall(r'<table class="sortable">(.*?)</table>', section, re.S)
              if re.search(r'<th[^>]*>passed</th>', t)]
    assert len(tables) == 2
    first, more = tables
    def config_rows(table):
        rows, group = [], None
        for m in re.finditer(r'<tr\b([^>]*)>(.*?)</tr>', table, re.S):
            attrs, body = m.group(1), m.group(2)
            if 'grp' in attrs.split() or 'class="grp"' in attrs:
                group = unescape(re.sub(r'<[^>]+>', '', re.search(r'<th[^>]*>(.*?)</th>', body, re.S)[1]))
            elif '<td>' in body:
                rows.append((group, unescape(re.sub(r'<[^>]+>', '', re.search(r'<td>(.*?)</td>', body, re.S)[1]))))
        return rows
    assert not re.search(r'hetzner', first, re.I)
    assert not re.search(r'<tr class="grp"><th[^>]*>Retest set:', first)
    a, b = config_rows(first), config_rows(more)
    combined = a + b
    assert a and b and len(combined) == len(set(combined))


def test_top_cost_chart_keeps_frontier_line_and_controls():
    """Regression guard (f2087a5 moved the explorer out of #pareto and left a static chart with no frontier or controls)."""
    sec = re.search(r'<section id="pareto".*?</section>', HTML, re.S)[0]
    for needle in ('id="ex-chart"', 'id="ex-set"', 'id="ex-floor"', 'id="ex-all"', 'id="ex-none"', 'id="ex-reset"', 'id="ex-config-list"',
                   'id="ex-show"', 'id="ex-show-all"', 'id="ex-show-none"', 'id="ex-show-reset"', 'data-view="front"', 'data-view="side"'):
        assert needle in sec, needle
    assert 'data-family="Inkling"' in sec or '>Inkling<' in sec
    assert 'class="ex-front"' in HTML  # the dashed staircase the explorer draws; pareto_runtime.cjs checks it renders
    assert sec.index('id="ex-chart"') < sec.index('id="ex-config-list"')


def test_ergo_page_builds_and_contains_table():
    from analysis import report
    ergo = (ROOT / 'results/report/ergo.html').read_text()
    assert ergo == report.render_ergo()
    assert '<h1>Amazon Ergo-1.0 on a coding benchmark</h1>' in ergo
    assert '<table class="sortable">' in ergo and 'Amazon Ergo-1.0' in ergo and 'our pick' not in ergo and 'closest to Ergo' not in ergo
    assert '<a href="./">DispatchBench: which model should a coding task go to?</a>' in ergo
    assert '<a href="ergo.html">Ergo-1.0 on a coding benchmark</a>' in HTML
    assert '"explorer"' not in ergo and '"any_pair"' not in ergo


def test_ergo_cap_counts_and_prices_use_the_same_repeats():
    from tools import ergo_recompute as er, price_speed as ps
    old = [r for f in er.OLD for r in er.load(f) if r["phase"] != "warmup"]
    reruns = {(r["problem"], r["repeat"]): r for r in er.load(er.NEW)}
    ergo = (ROOT / 'results/report/ergo.html').read_text()
    assert max(r["ts"][:10] for r in old + list(reruns.values())) + " UTC" in ergo
    assert "USD unless marked CA$" in ergo
    for reps, section in [(ps.REPS, '<section class="verdict">'),
                          ({r["repeat"] for r in old}, 'id="how-ergo-was-run"')]:
        before = [r for r in old if r["repeat"] in reps]
        after = [reruns.get((r["problem"], r["repeat"]), r) for r in before]
        initial, final = er.stats(before), er.stats(after)
        body = unescape(re.sub(r'<[^>]+>', '', ergo.split(section, 1)[1].split('</section>', 1)[0]))
        assert f"{initial['cut_off']} of {len(before)} calls" in body
        assert f"${initial['usd_per_task_us_price']:.4f} to ${final['usd_per_task_us_price']:.4f}" in body
        for hard in (False, True):
            finished = [r for r in after if (r['rung'] == 7) == hard and r['finish_reason'] != 'length']
            assert f"{sum(r['passed'] for r in finished)}/{len(finished)}" in body


def test_ergo_chart_has_every_table_row_and_an_axis_switch():
    import json, re, html
    ergo = (ROOT / 'results/report/ergo.html').read_text()
    pts = json.loads(re.search(r'<script type="application/json" id="ergo-chart">(.*?)</script>', ergo, re.S).group(1))
    body = ergo.split('<tbody>', 1)[1].split('</tbody>', 1)[0]
    names = [html.unescape(re.sub(r'<[^>]+>', '', r)) for r in re.findall(r'<tr><td>(.*?)</td>', body)]
    assert len(names) == 19 and [n for n in names if n in {p['name'] for p in pts}] == [p['name'] for p in pts]  # priced rows only; Devin and Inkling have no list price
    assert all({'short', 'pass', 'med', 'usd', 'role', 'elig', 'eff'} <= set(p) for p in pts)
    assert sorted(p['role'] for p in pts if p['role']) == ['ergo']
    assert sorted(p['short'] for p in pts if not p['elig']) == sorted(['Ergo-1.0', 'Qwen3 Coder', 'Mistral L3', 'DeepSeek V3.2', 'gpt-oss-120b', 'Kimi K2.5', 'SubQ Savant']) and not any(p['eff'] for p in pts if not p['elig'])  # cap-limited and one-pass rows stay off the frontier
    assert 'id="ergo-x"' in ergo and 'id="ergo-y"' in ergo and 'ergo-plot' in ergo
    assert not re.search(r'<link[^>]+href="(?!https?:)', ergo) and not re.search(r'<script[^>]+src=', ergo)  # self-contained: no relative CSS or JS


def test_front_page_price_speed_rows_match_the_comparison_cohort():
    comparison = re.search(r'<h3 id="price-speed">.*?</section>', HTML, re.S)
    assert comparison is not None, "Results needs a visible price and speed comparison"
    table = re.search(r'<table class="sortable">(.*?)</table>', comparison[0], re.S)[1]
    rows = [re.findall(r'<td>(.*?)</td>', row) for row in re.findall(r'<tr>(.*?)</tr>', table)]
    cells = [[unescape(re.sub(r'<[^>]+>', '', cell)) for cell in row] for row in rows if row]
    source = (ROOT / 'docs/PRICE_SPEED.md').read_text().split('## Results\n')[1].split('## Dollars')[0]
    names = re.findall(r'^\| ([^|]+?) \| \d', source, re.M)
    assert len(names) == 19 and [row[0] for row in cells] == names
    by_name = {row[0]: row[1:] for row in cells}
    ergo = by_name['Amazon Ergo-1.0']
    assert ergo[:7] == ['36 + 9', '100.0% (35/35); 1 cut at cap (p11), not measured', '88.9% (8/9)', '28.2', '96.2', '268.2', '6,868 (6,203)']
    assert ergo[7].startswith('$0.0506 (cap-limited)') and 'US CRIS' in ergo[7]
    assert ergo[9].startswith('131,072')
    assert 'CA$0.0073 per call (assumed;' in by_name['Gemini 4 Neon (medium)'][8]
    assert by_name['Devin SWE-2 Flash (medium, free tier)'][2] == 'not run'
    assert by_name['Devin SWE-2 Flash (medium, free tier)'][5:7] == ['—', '—']
    assert by_name['Inkling 2 Mini, local CPU (cap-limited, not comparable)'][2] == 'none finished; 3 cut at cap (p13–p15), not measured'
    assert 'href="ergo.html#fit-and-failure-mode"' in comparison[0]


def test_front_page_price_speed_chart_reuses_the_ergo_chart():
    ergo = (ROOT / 'results/report/ergo.html').read_text()
    parsed = Charts(); parsed.feed(HTML)
    assert parsed.price_speed
    pattern = r'<script type="application/json" id="ergo-chart">.*?</script>'
    assert re.findall(pattern, HTML, re.S) == [re.search(pattern, ergo, re.S)[0]]
    for markup in ('id="ergo-x"', 'id="ergo-y"', 'id="ergo-plot"'):
        assert HTML.count(markup) == 1
    assert '#ergo-plot .front{fill:none;stroke:var(--frontier)' in HTML
    script = (ROOT / 'docs/page/ergo_chart.js').read_text().strip()
    assert script in HTML and script in ergo


def test_no_zero_dollar_labels_for_subscription_models():
    """A subscription is not free: neither the Ergo page nor docs/PRICE_SPEED.md may print $0 for those lanes."""
    ergo = (ROOT / 'results/report/ergo.html').read_text()
    ps = (ROOT / 'docs/PRICE_SPEED.md').read_text()
    for text in (ergo, ps):
        for bad in ('$0 effective', 'none (subscription)', 'free, subscription', 'our pick', 'closest to Ergo', 'Not a dispatch pick'):
            assert bad not in text, bad
    from tools import price_speed
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): price_speed.main()
    assert buf.getvalue() == ps


def test_price_speed_rejects_non_object_result_row(tmp_path, monkeypatch):
    import pytest
    from tools import price_speed as ps
    root = tmp_path / "root"
    (root / "results").mkdir(parents=True)
    (root / "results" / "bad.jsonl").write_text("[1, 2]\n")
    monkeypatch.setattr(ps, "ROOT", str(root))
    with pytest.raises(SystemExit, match="expected an object"):
        ps.rows()


def test_price_speed_reports_undecodable_and_deeply_nested_rows_cleanly(tmp_path, monkeypatch):
    import pytest
    from tools import price_speed as ps
    root = tmp_path / "root"
    (root / "results").mkdir(parents=True)
    bad = root / "results" / "bad.jsonl"
    bad.write_bytes(b"\xff\xfe\n")
    monkeypatch.setattr(ps, "ROOT", str(root))
    with pytest.raises(SystemExit, match="cannot read results/bad.jsonl"):
        ps.rows()
    bad.write_text("[" * 100000 + "1" + "]" * 100000 + "\n")
    with pytest.raises(SystemExit, match="bad.jsonl:1: invalid JSON"):
        ps.rows()
    (root / "results" / "bad.jsonl").unlink()
    (root / "results" / "2026-12-02-codex62-quota.json").write_bytes(b"\xff\xfe\n")
    with pytest.raises(SystemExit, match="cannot read results/2026-12-02-codex62-quota.json"):
        ps.codex_quota("sol62-high-fast")


def test_price_speed_rerun_row_missing_keys_reported_cleanly(tmp_path, monkeypatch):
    import pytest
    from tools import price_speed as ps
    root = tmp_path / "root"
    (root / "reruns" / "2026-12-03").mkdir(parents=True)
    (root / "reruns" / "2026-12-03" / "ergo-caprerun-function.jsonl").write_text('{"repeat": 1, "config": "ergo10-default"}\n')
    monkeypatch.setattr(ps, "ROOT", str(root))
    with pytest.raises(SystemExit, match="rerun row missing problem, passed, wall_s"):
        ps.rows()


def test_price_speed_non_ladder_problem_id_reported_cleanly():
    import pytest
    from tools import price_speed as ps
    row = {"problem": "candy", "repeat": 1, "config": "opus-medium", "passed": True, "wall_s": 1.0}
    with pytest.raises(SystemExit, match="not a ladder id"):
        ps.tables({"opus-medium": {("candy", 1): row}})


def test_price_speed_subq_cost_uses_the_cached_input_rate():
    from tools import price_speed as ps
    row = {"config": "subq-savant14-default", "model": "subq-savant-1.4", "cost_kind": "list price x tokens",
           "in_tok": 1000, "cached_tok": 900, "out_tok": 500}
    want = (100 * 0.10 + 900 * 0.01 + 500 * 0.50) / 1e6
    assert abs(ps.cost(row) - want) < 1e-12
    ergo = dict(row, model="us.amazon.ergo-1.0", config="ergo10-default")
    assert abs(ps.cost(ergo) - (1000 * 1.10 + 500 * 3.30) / 1e6) < 1e-12


def test_price_speed_agy_gemini_counts_cached_input_at_full_rate():
    from tools import price_speed as ps
    row = {"config": "neon-medium", "model": "gemini-4-neon", "cli": "agy",
           "in_tok": 2353, "cached_tok": 15786, "out_tok": 1528}
    want = ((2353 + 15786) * 3.0 + 1528 * 15.0) / 1e6
    assert abs(ps.cost(row) - want) < 1e-12


def test_price_speed_stats_toks_and_edge_cases():
    from tools import price_speed as ps

    base = {"config": "synthetic", "model": "synthetic", "passed": True, "lanes": 1}
    # Median tok/s (out_tok / wall_s), med_out, and med_reas over the same valid-out_tok population;
    # rows missing out_tok or with wall_s == 0 do not crash or leak into tps/med_reas.
    rows = [
        {**base, "problem": "p01", "wall_s": 10.0, "out_tok": 1000, "reasoning_tok": 600},   # 100 tok/s
        {**base, "problem": "p02", "wall_s": 5.0, "out_tok": 1000, "reasoning_tok": 200},    # 200 tok/s
        {**base, "problem": "p03", "wall_s": 20.0, "out_tok": 6000, "reasoning_tok": 4000},  # 300 tok/s
        {**base, "problem": "p04", "wall_s": 0.0, "out_tok": 500, "reasoning_tok": 100},     # wall_s == 0 skipped in tps
        {**base, "problem": "p05", "wall_s": 8.0, "out_tok": None, "reasoning_tok": 9999},   # missing out_tok skipped in med_out/med_reas/tps
    ]
    s = ps.stats(rows)
    assert s["tps"] == 200.0
    assert s["med_out"] == 1000.0
    assert s["med_reas"] == 400.0
    assert ps.fmt_toks(s) == "1,000 (400)"

    # Missing out_tok across all rows -> None / em-dash
    no_tok = [{**base, "problem": "p01", "wall_s": 10.0, "out_tok": None, "reasoning_tok": None}]
    s_none = ps.stats(no_tok)
    assert s_none["tps"] is None and s_none["med_out"] is None and s_none["med_reas"] is None
    assert ps.fmt_toks(s_none) == "—"

    # Valid out_tok with reasoning_tok=None -> med_reas is None, formatted as "N (—)"
    no_reas = [{**base, "problem": "p01", "wall_s": 4.0, "out_tok": 800, "reasoning_tok": None}]
    s_noreas = ps.stats(no_reas)
    assert s_noreas["tps"] == 200.0 and s_noreas["med_out"] == 800 and s_noreas["med_reas"] is None
    assert ps.fmt_toks(s_noreas) == "800 (—)"


def test_ergo_loader_skips_blank_lines_without_weakening_shared_loader(tmp_path):
    import pytest
    from analysis import summarize
    from tools import ergo_recompute as er

    path = tmp_path / "ergo.jsonl"
    path.write_text('{"n":1}\n\n \t \n{"n":2}\n')
    assert er.load(path) == [{"n": 1}, {"n": 2}]
    with pytest.raises(SystemExit, match=r"ergo\.jsonl:2: invalid JSON row"):
        summarize.load(path)

    path.write_text('{"n":1}\n\ninvalid\n')
    with pytest.raises(SystemExit, match=r"ergo\.jsonl:3: invalid JSON row"):
        er.load(path)


def test_ergo_recompute_p90_uses_the_interpolated_rule():
    from analysis.stats import p90 as interpolated
    from tools import ergo_recompute as er
    rows = [r for f in er.OLD for r in er.load(f) if r["phase"] != "warmup" and r["rung"] <= 6 and r["repeat"] in (1, 2, 3)]
    walls = [r["wall_s"] for r in rows]
    assert er.p90(walls) == interpolated(walls)


def test_ergo_recompute_rejects_missing_or_malformed_inputs(tmp_path, monkeypatch):
    import pytest
    from tools import ergo_recompute as er
    missing = tmp_path / "missing.jsonl"
    monkeypatch.setattr(er, "NEW", str(missing))
    with pytest.raises(SystemExit, match="missing rerun file"):
        er.main([])
    malformed = tmp_path / "bad.jsonl"
    malformed.write_text('{"problem": "p01", "repeat": 1}\n')
    monkeypatch.setattr(er, "NEW", str(malformed))
    with pytest.raises(SystemExit, match="row missing"):
        er.main([])


def test_ergo_recompute_rejects_rerun_cells_that_are_not_the_cut_cells(tmp_path, monkeypatch):
    import json
    from tools import ergo_recompute as er
    rows = er.load(er.NEW)
    bad = tmp_path / "rerun.jsonl"
    bad.write_text("".join(json.dumps(r) + "\n" for r in rows if (r["problem"], r["repeat"]) != ("p15_paint_erase", 4)))
    monkeypatch.setattr(er, "NEW", str(bad))
    with pytest.raises(SystemExit, match="rerun cells do not match"):
        er.main([])


def test_ergo_recompute_cut_rows_are_not_counted_as_wrong_or_crash():
    from tools import ergo_recompute as er
    base = {"wall_s": 10.0, "out_tok": 100, "cost_usd": 0.01, "in_tok": 10}
    rows = [dict(base, rung=1, passed=True, finish_reason="length"),
            dict(base, rung=2, passed=True, finish_reason="stop"),
            dict(base, rung=7, passed=False, finish_reason="stop")]
    s = er.stats(rows)
    assert s["cut_off"] == 1 and s["wrong_or_crash"] == 1


def test_more_rows_summary_counts_match_rendered_groups():
    block = re.search(r'<details class="more-rows"><summary>More rows: ([^<]+)</summary>(.*?)</details>', HTML, re.S)
    summary, table = block[1], block[2]
    counts, group = {}, None
    for m in re.finditer(r'<tr\b([^>]*)>(.*?)</tr>', table, re.S):
        attrs, body = m.group(1), m.group(2)
        if 'class="grp"' in attrs:
            group = unescape(re.sub(r'<[^>]+>', '', re.search(r'<th[^>]*>(.*?)</th>', body, re.S)[1]))
            counts[group] = 0
        elif '<td>' in body:
            counts[group] += 1
    prefixes = {"Hetzner free tier": "Main ladder: Hetzner", "Inkling local CPU and Colab GPU": "Inkling 2 Mini",
                "Grok partial ladder": "Grok · partial ladder", "retest set": "Retest set:", "Devin": "Devin,"}
    listed = re.findall(r'(?:^|, )([^,()]+?) \((\d+)\)', summary)
    assert {label for label, _ in listed} == set(prefixes)
    for label, count in listed:
        groups = [n for heading, n in counts.items() if heading.startswith(prefixes[label])]
        assert len(groups) == 1, (label, counts)
        assert int(count) == groups[0], (label, count, groups[0])


def test_grok_cut_lane_cost_is_labelled_finished_calls_only():
    def cells(html):
        out = []
        for body in re.findall(r'<tr\b[^>]*>(.*?)</tr>', html, re.S):
            row = [unescape(re.sub(r'<[^>]+>', '', c)) for c in re.findall(r'<td[^>]*>(.*?)</td>', body, re.S)]
            if row and row[0] == 'grok47-high':
                out.append(row)
        return out
    s, ds = dataset.view(dataset.read()), dataset.read()
    for html in (page.short_table(s, dataset.need), page.grok_summary(s, ds)):
        rows = cells(html)
        assert len(rows) == 1
        assert '$0.13 (finished calls only)' in rows[0], rows[0]


def test_result_notes_escape_problem_names():
    out = page.result_notes({"problems": {"<b>p01_x": {"rung": 1}, "<i>p12_y": {"rung": 6}}})
    assert '<b>p01' not in out and '<i>p12' not in out
    assert '&lt;b&gt;–&lt;i&gt;' in out


def test_method_escapes_problem_ids_and_links(monkeypatch):
    import types
    from bench import problems
    fake = types.SimpleNamespace(SIGNATURE="sig", STATEMENT="stmt")
    monkeypatch.setattr(page, "TESTS", {"<b>x_y": "desc"})
    monkeypatch.setattr(page, "LC", {"<b>x_y": "Easy"})
    monkeypatch.setattr(page, "ANALOGUE", {"<b>x_y": ("<i>name", 'bad"slug')})
    monkeypatch.setattr(problems, "load", lambda p: fake)
    out = page.method({"problems": {"<b>x_y": {"rung": 1}}, "hard": {}, "design": {"xor_time_bound": "10^5"}})
    assert 'id="<b>' not in out and 'id="&lt;b&gt;x"' in out and 'id="&lt;b&gt;x-try"' in out
    assert 'problems/<b>x_y.py' not in out and 'problems/&lt;b&gt;x_y.py' in out
    assert 'bad"slug' not in out and 'bad&quot;slug' in out


def test_any_pair_escapes_generation_text():
    s = dataset.view(dataset.read())
    s["exploratory"]["sol56-high"]["model"] = "gpt-<x>-sol"
    out = page.any_pair(s)
    assert 'Alternate Codex colour = <x> generation.' not in out
    assert 'Alternate Codex colour = &lt;x&gt; generation.' in out


def test_helpers_escape_attribute_values():
    assert '"><bad>' not in page.dot('"><bad>')
    assert '&quot;&gt;&lt;bad&gt;' in page.dot('"><bad>')
    attrs = page.point_attrs({"c": "cfg", "tip": "tip", "set": 'x" onmouseover="y'})
    assert 'onmouseover="y"' not in attrs and 'data-set="x&quot; onmouseover=&quot;y"' in attrs


def test_ergo_css_breakout_is_refused_before_inlining(monkeypatch):
    from analysis import report as rep
    real = rep.read_regular

    def fake(path, binary=False):
        if str(path).endswith("ergo.css"):
            return "</style><script>window.pwned=1</script>"
        return real(path, binary=binary)

    monkeypatch.setattr(rep, "read_regular", fake)
    with pytest.raises(SystemExit, match="closes the style element"):
        rep.render_ergo()
