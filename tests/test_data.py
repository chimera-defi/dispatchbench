"""Single source of truth: dataset.json, its manifest, raw run index, and the numbers on the page."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from analysis import audit, configs, dataset, page, raw_runs, report, summarize
from bench.fsutil import jsonl_lines

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / 'analysis'
HTML = (ROOT / 'results/report/page.html').read_text()
# Modules that may open results/*.jsonl, and the renderers that may only read dataset.json.
RENDERERS = {'page.py', 'charts.py', 'report.py', 'grok.py', 'raw_runs.py', 'audit.py', 'og.py', 'labels.py'}
PATHLIKE = re.compile(r'[\w\-/]\.jsonl\b|summary\.json\b')


@pytest.fixture(scope='module')
def ds():
    return json.loads(Path(dataset.PATH).read_text())


def test_renderers_never_name_a_jsonl_or_summary_json():
    import ast
    bad = []
    for name in sorted(RENDERERS):
        for n in ast.walk(ast.parse((ANALYSIS / name).read_text())):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and PATHLIKE.search(n.value):
                bad.append(f'{name}:{n.lineno}')
    assert not bad
    assert not (ROOT / 'results/summary.json').exists()


def test_dataset_read_refuses_symlinked_file(tmp_path, monkeypatch):
    victim = tmp_path / "victim.json"
    victim.write_text(json.dumps({"facts": {}}))
    link = tmp_path / "dataset.json"
    link.symlink_to(victim)
    monkeypatch.setattr(dataset, "PATH", str(link))
    with pytest.raises(SystemExit, match="cannot read"):
        dataset.read()


def test_load_cache_invalidates_when_same_size_rewrite_keeps_mtime(tmp_path):
    p = tmp_path / "rows.jsonl"
    p.write_text('{"v": 0}\n')
    assert summarize.load(str(p)) == [{"v": 0}]
    st = p.stat()
    p.write_text('{"v": 1}\n')
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert summarize.load(str(p)) == [{"v": 1}]


def test_load_keeps_unicode_line_separators_inside_jsonl_rows(tmp_path):
    p = tmp_path / "rows.jsonl"
    row = {"v": "a\u2028b\u2029c\x85d"}
    p.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    assert summarize.load(str(p)) == [row]


def test_dataset_jsonl_reports_malformed_rows(tmp_path):
    p = tmp_path / "rows.jsonl"
    p.write_text(json.dumps({"ok": 1}) + "\n{bad\n")
    with pytest.raises(SystemExit, match="rows.jsonl:2: invalid JSON row"):
        dataset._jsonl_file(str(p))


def test_dataset_jsonl_rejects_non_object_rows(tmp_path):
    p = tmp_path / "rows.jsonl"
    p.write_text('[1, 2]\n')
    with pytest.raises(SystemExit, match="rows.jsonl:1: invalid JSON row: expected a JSON object"):
        dataset._jsonl_file(str(p))


def test_dataset_jsonl_reports_deeply_nested_rows_cleanly(tmp_path):
    p = tmp_path / "rows.jsonl"
    depth = 50000
    p.write_text("[" * depth + "1" + "]" * depth + "\n")
    with pytest.raises(SystemExit, match="rows.jsonl:1: invalid JSON row"):
        dataset._jsonl_file(str(p))


def test_dataset_jsonl_reports_undecodable_file_and_get_raises_keyerror(tmp_path):
    p = tmp_path / "rows.jsonl"
    p.write_bytes(b"\xff\xfe\n")
    with pytest.raises(SystemExit, match=r"dataset: cannot read .*rows\.jsonl"):
        dataset._jsonl_file(str(p))
    with pytest.raises(KeyError):
        dataset.get({"rows": []}, "missing", "main ladder")


def test_memoized_derived_cache_invalidates_when_same_size_rewrite_keeps_mtime(tmp_path, monkeypatch):
    p = tmp_path / "rows.jsonl"
    p.write_text('{"v": 0}\n')
    st = p.stat()
    monkeypatch.setattr(summarize, "RES", str(tmp_path))
    monkeypatch.setattr(summarize, "_DERIVED_CACHE", {})
    first = summarize._memoized("rows", ("rows.jsonl",), lambda: summarize._sourced(str(p)))
    p.write_text('{"v": 1}\n')
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    second = summarize._memoized("rows", ("rows.jsonl",), lambda: summarize._sourced(str(p)))
    assert [r["v"] for r in first] == [0]
    assert [r["v"] for r in second] == [1]


def test_cached_dataset_current_and_keys_unique():
    built = dataset.build()
    assert Path(dataset.PATH).read_text() == dataset.text(built)
    keys = [(r['config'], r['set']) for r in built['rows']]
    assert len(keys) == len(set(keys))
    assert configs.check_registry(dataset.keys(built)) == []
    by = {(r['source'], r['config']): r for r in dataset.catalog_rows(built)}
    assert set(by) == set(configs.REGISTRY)
    for source, name, passes, n in (('main', 'haiku-high', 75, 75), ('agentic', 'haiku-high', 12, 12), ('main', 'sonnet-medium', 85, 85)):
        assert (by[source, name]['passes'], by[source, name]['n']) == (passes, n)


def test_generated_from_lists_every_jsonl_with_hash_and_rows(ds):
    on_disk = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / 'results').rglob('*.jsonl'))
    assert [g['path'] for g in ds['generated_from']] == on_disk
    for g in ds['generated_from']:
        path = ROOT / g['path']
        assert g['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest(), g['path']
        assert g['rows'] == sum(1 for line in jsonl_lines(path.read_text()) if line.strip()), g['path']


def test_manifest_is_independent_of_head_and_matches_published(monkeypatch):
    summary, _, expected = summarize.build()
    rows, agent = summarize.function_rows(), summarize.agentic_rows()
    manifests = []
    for sha in ('a' * 40, 'b' * 40):
        monkeypatch.setattr(subprocess, 'check_output', lambda *a, sha=sha, **kw: sha)
        manifests.append(summarize.manifest(rows, agent, summary))
    assert 'git_sha' not in expected and manifests[0] == manifests[1] == expected
    assert json.loads((ROOT / 'results/manifest.json').read_text()) == expected


def test_raw_run_index_hash_is_current():
    assert raw_runs.OUTPUT.read_text() == raw_runs.render()
    text = (ROOT / 'docs/RAW_RUNS.md').read_text()
    command = text.split('```bash\n', 1)[1].split('\n```', 1)[0]
    out = subprocess.run(['bash', '-o', 'pipefail', '-c', command], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert out.split()[0] == raw_runs.directory_hash('cache/calls')[1]


def test_every_fact_has_value_unit_display_source(ds):
    for k, f in ds['facts'].items():
        assert set(f) == {'value', 'unit', 'display', 'source'} and f['source'], k


def test_page_embeds_data_block_and_every_visible_number_is_in_it():
    block = audit.DATA_BLOCK.search(HTML)
    assert block and {'facts', 'numbers', 'explorer', 'any_pair'} <= set(json.loads(block.group(1)))
    allow = json.loads((ROOT / 'docs/audit_allow.json').read_text())
    assert audit.page_numbers_missing(HTML, allow) == []
    injected = HTML.replace('</main>', '<p>It took 98765 s</p></main>', 1)
    assert injected != HTML
    assert audit.page_numbers_missing(injected, allow)
    assert 'JSON.parse(document.getElementById("data").textContent).explorer' in HTML
    assert '__DATA__' not in HTML


def test_page_javascript_does_no_aggregation_over_rows():
    for js in re.findall(r'<script(?![^>]*application/json)[^>]*>(.*?)</script>', HTML, re.S):
        js = re.sub(r'\.reduce\(function\(s,q\)\{return s\+overlap\([^;]*?\)\}\s*,\s*0\)', '', js)
        assert '.reduce(' not in js and not re.search(r'/\s*[\w.\]\[]+\.length\b|\.length\s*\)?\s*/', js)


def test_audit_reports_malformed_allow_regex_cleanly(tmp_path, monkeypatch, capsys):
    bad = tmp_path / "audit_allow.json"
    bad.write_text(json.dumps([{"name": "broken", "regex": "("}]))
    monkeypatch.setattr(audit, "ALLOW", str(bad))
    with pytest.raises(SystemExit) as exc:
        audit.main()
    assert exc.value.code == 1
    assert "docs/audit_allow.json: cannot read" in capsys.readouterr().out


def test_page_numbers_missing_reports_deeply_nested_data_block_cleanly():
    """A hostile data block must fail the audit, not unwind the stack."""
    deep = "[" * 50000 + "]" * 50000
    page = '<script type="application/json" id="data">' + deep + "</script><p>ok</p>"
    assert audit.page_numbers_missing(page, [])


def test_audit_reports_deeply_nested_manifest_cleanly(tmp_path, monkeypatch, capsys):
    """A manifest too deep to parse or re-serialise must fail the audit, not unwind the stack."""
    (tmp_path / "manifest.json").write_text("[" * 100000 + "]" * 100000)
    monkeypatch.setattr(audit, "RES", str(tmp_path))
    with pytest.raises(SystemExit) as exc:
        audit.main()
    assert exc.value.code == 1
    assert "manifest: results/manifest.json is nested too deeply to compare" in capsys.readouterr().out


def test_html_template_literal_reports_its_real_line(tmp_path):
    """A script or style block dropped from an HTML template must not shift the line numbers below it."""
    page = tmp_path / "page.html"
    page.write_text("<style>\n.a{}</style>\n<script>\n" + "var x=1;\n" * 5 + "</script>\n<p>ok</p>\nThe run cost 17 dollars.\n")
    literals = audit.template_literals([str(page)])
    assert [(no, lit) for _, no, lit, _, _ in literals] == [(11, "17")]


def test_any_pair_html_template_is_scanned(monkeypatch):
    """The any_pair widget template must be scanned for stray literals like the other page templates."""
    def fake(path):
        return "<p>The run cost 17 dollars.</p>" if path.endswith("any_pair.html") else ""
    monkeypatch.setattr(audit, "read_regular", fake)
    assert [lit for _, _, lit, _, _ in audit.template_literals()] == ["17"]


def test_stray_number_in_template_is_caught(tmp_path):
    allow = json.loads((ROOT / 'docs/audit_allow.json').read_text())
    for name in ('report.tmpl.md', 'page.tmpl.md', 'readme.tmpl.md', 'ergo.tmpl.md'):
        copy = tmp_path / name
        copy.write_text((ROOT / 'docs' / name).read_text() + '\nThe run cost 17 dollars.\n')
        stray, _ = audit.stray_literals(audit.template_literals([str(copy)]), allow)
        assert any("literal '17'" in s for s in stray), name


def test_renderers_read_only_dataset_json(monkeypatch):
    import builtins, io
    from analysis import charts
    reads = []

    def guard(original):
        def opened(path, mode='r', *a, **kw):
            if isinstance(path, (str, bytes, Path)) and not any(c in mode for c in 'wax+'):
                resolved = Path(path).resolve()
                if resolved.is_relative_to(ROOT / 'results'):
                    assert resolved == Path(dataset.PATH), f'renderer read {resolved}'
                    reads.append(resolved)
            return original(path, mode, *a, **kw)
        return opened
    monkeypatch.setattr(builtins, 'open', guard(builtins.open))
    monkeypatch.setattr(io, 'open', guard(io.open))
    real_os_open = os.open

    def guard_os_open(path, flags, *a, **kw):
        if isinstance(path, (str, bytes, Path)) and not (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND)):
            resolved = Path(path).resolve()
            if resolved.is_relative_to(ROOT / 'results'):
                assert resolved == Path(dataset.PATH), f'renderer read {resolved}'
                reads.append(resolved)
        return real_os_open(path, flags, *a, **kw)
    monkeypatch.setattr(os, 'open', guard_os_open)
    charts.build(); report.render()
    assert len(reads) == 2


def test_raw_medians_retain_source_precision():
    import statistics
    from collections import defaultdict
    groups = defaultdict(list)
    for source, config, set_, row in dataset._rows():
        groups[source, config, set_].append(row['sec'])
        if set_ in dataset.ALL_RUN_SETS:
            groups[source, config, 'all runs'].append(row['sec'])
    for row in dataset.read()['rows']:
        assert row['median_s_raw'] == statistics.median(groups[row['source'], row['config'], row['set']])


@pytest.mark.parametrize('raw,expected', [(39.44546416198136, '39.4'), (39.4501, '39.5')])
def test_tooltip_rounds_once(raw, expected):
    v = dict(passes=1, n=1, usd_per_pass=.001, cost_kind='measured', latency_s=dict(median=39.45, median_raw=raw))
    assert f'median {expected} s' in page.tip('haiku-low', v)


def test_agy_429_scan_ignores_later_runs():
    """The Gemini quota-stop facts cover rounds 1-3 only; a later agy run's 429 must not change or break them."""
    old = {'cli': 'agy', 'is_error': True, 'error': 'code 429 a', 'ts': '2026-11-26T10:00:00Z'}
    later = {'cli': 'agy', 'is_error': True, 'error': 'code 429 b', 'ts': '2026-12-02T10:00:00Z', 'previous_attempt': dict(old)}
    other = {'cli': 'codex', 'is_error': True, 'error': 'code 429 c', 'ts': '2026-11-25T10:00:00Z'}
    assert dataset.agy_429s([later, other]) == [old]


def test_partial_ladder_coverage_label():
    rows = lambda spec: [{'repeat': r, 'problem': f'p{i:02d}-x'} for r, k in spec for i in range(1, k + 1)]
    assert dataset.coverage(rows([(1, 12), (2, 12)]), 12) == ''
    assert dataset.coverage(rows([(1, 6)]), 12) == ' (p01–p06 only)'
    assert dataset.coverage(rows([(1, 12), (2, 9)]), 12) == ' (1 full repeat, then 9 of 12)'


def test_run_file_outside_sources_cannot_hide_a_config(tmp_path):
    """make audit fails on a graded config that is in no registry entry, and on a run file no source lists."""
    assert configs.unregistered_runs(str(ROOT / 'results')) == []
    row = json.dumps({'config': 'ghost-high', 'problem': 'p01', 'passed': True})
    (tmp_path / '2026-12-05-ghost-function.jsonl').write_text(row + '\n')
    (tmp_path / '2026-12-05-ghost-repo.jsonl').write_text(json.dumps({'config': 'haiku-low'}) + '\n')
    (tmp_path / 'quality.jsonl').write_text(row + '\n')  # not a run file: ignored
    fails = configs.unregistered_runs(str(tmp_path))
    assert any('ghost-high has graded rows' in f for f in fails)
    assert sum('in neither SOURCES nor EXTRA_FILES' in f for f in fails) == 2
    assert not any('quality' in f for f in fails)


def test_unregistered_runs_rejects_rows_without_config_or_pipeline(tmp_path):
    (tmp_path / "2026-12-05-ghost-function.jsonl").write_text(json.dumps({"problem": "p01"}) + "\n")
    with pytest.raises(SystemExit, match="missing config or pipeline"):
        configs.unregistered_runs(str(tmp_path))


def test_unregistered_runs_rejects_undecodable_or_deeply_nested_rows(tmp_path):
    bad = tmp_path / "2026-12-05-ghost-function.jsonl"
    bad.write_bytes(b"\xff\xfe\n")
    with pytest.raises(SystemExit, match="cannot read results/2026-12-05-ghost-function.jsonl"):
        configs.unregistered_runs(str(tmp_path))
    bad.write_text("[" * 100000 + "1" + "]" * 100000 + "\n")
    with pytest.raises(SystemExit, match="2026-12-05-ghost-function.jsonl:1: invalid JSON row"):
        configs.unregistered_runs(str(tmp_path))


def test_run_file_in_subdirectory_cannot_hide_a_config(tmp_path):
    nested = tmp_path / "appendix"
    nested.mkdir()
    (nested / "2026-12-05-ghost-function.jsonl").write_text(json.dumps({"config": "ghost-high", "problem": "p01", "passed": True}) + "\n")
    fails = configs.unregistered_runs(str(tmp_path))
    assert any("results/appendix/2026-12-05-ghost-function.jsonl" in f and "in neither SOURCES nor EXTRA_FILES" in f for f in fails)
    assert any("ghost-high has graded rows" in f for f in fails)


def test_pilot_display_aliases_match_recorded_tier():
    rows = [json.loads(line) for line in jsonl_lines((ROOT / "results/2026-10-22-pilot.jsonl").read_text()) if line.strip()]
    tier = {r["config"]: r.get("service_tier", "") for r in rows}
    assert "priority" in tier["codex-low"] and "priority" not in tier["codex-low-lean"]
    assert configs.display("codex-low-lean") == "sol61-low-lean"
    assert configs.display("codex-low") == "sol61-low-prio (pilot first run)"


def test_agy_model_labels_match_recorded_model_ids():
    rows = [json.loads(line) for line in jsonl_lines((ROOT / "results/2026-11-25-agy-function.jsonl").read_text()) if line.strip()]
    model = next(r["model"] for r in rows if r["config"] == "agy-sonnet46-default")
    assert model == "claude-sonnet-4-6"
    assert configs.AGY_NAMES["agy-sonnet46"] == "Claude Sonnet 4.6"


def test_active_registry_keeps_only_observed_grok_entries():
    assert not [key for key in configs.active_registry(set()) if key[1] in configs.GROK_CONFIGS]
    active = configs.active_registry({("main", "grok47-low")})
    assert ("main", "grok47-low") in active and ("grok-repo", "grok47-low") not in active


def test_every_results_run_file_is_marked_used(ds):
    unused = [g['path'] for g in ds['generated_from'] if configs.RUN_FILE.search(g['path']) and not g['used']]
    assert unused == []


def test_terra_main_ladder_empty_repeats_filter_returns_no_rows():
    from analysis import terra_priority
    from bench import problems
    rs = [{"config": "c", "problem": problems.MAIN[0], "repeat": 1}]
    assert terra_priority.main_ladder(rs, "c", []) == []
    assert terra_priority.main_ladder(rs, "c", None) == rs


def test_terra_repo_cost_uses_published_fast_multiplier(tmp_path, monkeypatch):
    from analysis import terra_priority
    (tmp_path / "prices.json").write_text('{"fast_mode_multiplier": 3, "models": {"m": {"input": 1, "cached_input": 0.5, "output": 2}}}')
    row = {"config": "terra61-low-fast", "model": "m", "in_tok": 1_000_000, "cached_tok": 0, "out_tok": 1_000_000,
           "task": "t1_discount", "repeat": 1, "hidden_pass": True, "visible_pass": True, "wall_s": 10.0}
    monkeypatch.setattr(terra_priority, "RES", str(tmp_path))
    monkeypatch.setattr(terra_priority, "rows", lambda name: [row] if name == terra_priority.FAST_AG else [])
    line = next(line for line in terra_priority.repo_tables() if line.startswith("| terra61-low-fast ⚡"))
    assert "$9.00" in line and "$6.00" not in line


def test_terra_repo_header_uses_published_fast_multiplier(tmp_path, monkeypatch):
    from analysis import terra_priority
    (tmp_path / "prices.json").write_text('{"fast_mode_multiplier": 3, "models": {"m": {"input": 1, "cached_input": 0.5, "output": 2}}}')
    row = {"config": "terra61-low-fast", "model": "m", "in_tok": 1_000_000, "cached_tok": 0, "out_tok": 1_000_000,
           "task": "t1_discount", "repeat": 1, "hidden_pass": True, "visible_pass": True, "wall_s": 10.0}
    monkeypatch.setattr(terra_priority, "RES", str(tmp_path))
    monkeypatch.setattr(terra_priority, "rows", lambda name: [row] if name == terra_priority.FAST_AG else [])
    lines = terra_priority.repo_tables()
    assert any("$ per complete task (list, ⚡ ×3)" in line for line in lines)
    assert not any("×2" in line for line in lines)


def test_terra_l7_rows_join_the_l7_set_without_the_p04_repeats(ds):
    for config, passes in (('terra61-low', 14), ('terra61-high', 15)):
        row = dataset.get(ds, config, 'L7 set')
        assert (row['passes'], row['n'], row['groups']) == (passes, 15, 3)
        assert dataset.get(ds, config, 'main ladder')['n'] == 60
    assert dataset.get(ds, 'sol61-high', 'all runs')['n'] == 110  # the follow-up file's sol61-high p04 rows stay out


def test_later_runs_keep_their_own_sources(ds):
    """Later repo runs and side comparisons are listed and explorable; the canonical repo set and the main ladder do not change."""
    repo = {(r['source'], r['config']): r['n'] for r in ds['rows'] if r['set'] == 'repo tasks'}
    assert sum(1 for s, _ in repo if s == 'agentic') == 7 and all(n == 12 for (s, _), n in repo.items() if s == 'agentic')
    assert {c: n for (s, c), n in repo.items() if s == 'repo-later'} == {c: 20 for c in ('terra61-low', 'terra61-high', 'terra61-low-fast', 'terra61-high-fast', 'sol61-high-fast')}
    assert {c: n for (s, c), n in repo.items() if s == 'grok-repo'} == {'grok47-low': 8, 'grok47-high': 8}
    side = {r['config']: (r['passes'], r['n']) for r in ds['rows'] if r['set'] == configs.SIDE_SET}
    assert side == {'astra-low-fast': (75, 75), 'astra-high-fast': (75, 75), 'opus-medium': (45, 45),
                    **{cfg: (15, 15) for cfg in configs.TIMED}}
    assert not [r for r in ds['rows'] if r['source'] in configs.SIDE_SOURCES and r['set'] != configs.SIDE_SET]


def test_explorer_marks_need_comparable_coverage(ds):
    exp = ds['explorer']; rows = {r['key']: r for r in exp['rows']}
    sets = {s['id']: s for s in exp['sets']}
    for st in exp['sets']:
        for pricing in ('list', 'quota'):
            for view in exp['views']:
                for key, m in st['views'][pricing][view]['membership'].items():
                    assert not (m['eligible'] and key in st['unranked']), (st['id'], key)
    main = sets['main']
    assert all(rows[k]['n'] >= 60 and rows[k]['groups'] == 12 for k, m in main['views']['quota']['front']['membership'].items() if m['on_frontier'])
    assert {'main/terra56-high@partial ladder', 'main/sol61-xhigh@partial ladder'} <= set(main['unranked'])
    assert 'main/grok47-low@partial ladder' not in main['unranked']  # a complete ladder from another lane is still ranked
    assert all(rows[k]['groups'] == 15 for k, m in sets['all runs']['views']['list']['front']['membership'].items() if m['eligible'])
    assert set(sets['everything pooled']['unranked']) == set(sets['everything pooled']['rows'])


def test_results_table_claude_dollars_come_from_the_dataset(ds):
    s = dataset.view(ds)
    for c, v in page.every(s).items():
        if v['cost_kind'] == 'proxy' and c in page.ORDER:
            assert v['claude_usd_per_pass'] == 0.0, c
    table = re.search(r'<section id="results">.*?</section>', HTML, re.S)[0]
    for name in ('terra61-high', 'terra61-low'):
        cells = re.search(r'<tr[^>]*>(?:(?!</tr>).)*?>' + name + r'</(?:(?!</tr>).)*</tr>', table, re.S)[0]
        assert re.sub(r'<[^>]*>', ' ', cells).split().count('$0') == 1, name


def test_unrun_grid_cells_are_dashes_not_zero_tries():
    assert '>0/0<' not in HTML


def test_report_to_html_handles_deep_headings_without_looping():
    from analysis import report
    assert report.to_html("#### Deep heading") == '<h4 id="deep-heading">Deep heading</h4>'
    assert report.to_html("#hashtag prose") == '<p>#hashtag prose</p>'


def test_report_inline_escapes_quotes_in_link_targets():
    from analysis import report
    out = report.inline('[x](https://a/" onmouseover="alert(1))')
    assert ' onmouseover="' not in out
    assert 'href="https://a/&quot; onmouseover=&quot;alert(1"' in out


def test_report_fill_handles_chart_with_nonzero_viewbox_origin():
    svg = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 -12 360 120'><text>1</text></svg>"
    out = report.fill("{{chart:x.svg|cap}}", {}, {}, "page", {"x.svg": svg})
    assert "--natural-width:360px" in out and "cap" in out


def test_generated_side_reports_are_current():
    from analysis import agy_slice, terra_priority
    assert (ROOT / 'results/report/agy_slice.md').read_text() == agy_slice.render()
    assert (ROOT / 'results/report/terra_priority.md').read_text() == terra_priority.render()


def test_agy_slice_table_handles_an_empty_slice():
    from analysis import agy_slice
    out = agy_slice.table([], [], "Empty", ["hydrogen-low"])
    assert out[0] == "### Empty"
    assert not any(line.startswith("| hydrogen-low |") for line in out)


def test_agy_slice_rejects_bad_cache_rows_and_escapes_cells(tmp_path, monkeypatch):
    from analysis import agy_slice
    calls = tmp_path / "cache" / "calls"
    calls.mkdir(parents=True)
    monkeypatch.setattr(agy_slice, "ROOT", str(tmp_path))
    row = {"cli": "agy", "is_error": True, "ts": "2026-01-01T00:00:00Z", "config": "hydrogen-low",
           "problem": "p01_overlap_minutes", "repeat": 1, "error": "GY_ERROR: not json"}
    (calls / "a.json").write_text(json.dumps(row))
    with pytest.raises(SystemExit, match="GY_ERROR payload is not JSON"):
        agy_slice.stops_and_usage()
    row["error"] = "bad | cell\nnext"
    (calls / "a.json").write_text(json.dumps(row))
    out = agy_slice.stops_and_usage()
    assert "| hydrogen-low | p01 r1 | 2026-01-01 00:00:00 | bad &#124; cell next |" in out


def test_agy_slice_rejects_non_finite_cache_numbers(tmp_path, monkeypatch):
    from analysis import agy_slice
    calls = tmp_path / "cache" / "calls"
    calls.mkdir(parents=True)
    monkeypatch.setattr(agy_slice, "ROOT", str(tmp_path))
    row = {"cli": "agy", "config": "hydrogen-low", "is_error": False, "in_tok": 1, "out_tok": 2,
           "reasoning_tok": 0, "wall_s": float("nan")}
    (calls / "a.json").write_text(json.dumps(row))
    with pytest.raises(SystemExit, match="wall_s must be a finite number"):
        agy_slice.stops_and_usage()


def test_agy_slice_rejects_cache_rows_without_boolean_is_error(tmp_path, monkeypatch):
    from analysis import agy_slice
    calls = tmp_path / "cache" / "calls"
    calls.mkdir(parents=True)
    monkeypatch.setattr(agy_slice, "ROOT", str(tmp_path))
    row = {"cli": "agy", "config": "hydrogen-low", "in_tok": 1, "out_tok": 2,
           "reasoning_tok": 0, "wall_s": 1.0}
    (calls / "a.json").write_text(json.dumps(row))
    with pytest.raises(SystemExit, match="is_error must be a boolean"):
        agy_slice.stops_and_usage()


def test_retired_caller_constants_match_the_commit_that_held_them():
    """docs/SETUP.md and the conditions table quote the retired callers from configs.RETIRED_CALLERS; this checks them against git history."""
    gone = configs.RETIRED_CALLERS
    shown = subprocess.run(["git", "show", f"{gone['commit']}^:bench/run.py"], cwd=ROOT, capture_output=True, text=True)
    if shown.returncode:
        pytest.skip("shallow clone: the commit that held the retired callers is not present")

    def body(name):
        return re.search(rf"^def {name}\(.*?(?=^def )", shown.stdout, re.S | re.M).group(0)

    assert f"timeout={gone['grok_timeout_s']}" in body("call_grok")
    devin = body("call_devin")
    assert f"timeout={gone['devin_timeout_s']}" in devin and all(f'"{a}"' in devin for a in gone["devin_argv"])
    hetzner = body("call_hetzner")
    assert f"{gone['hetzner_wall_s']} - " in hetzner
    sent = re.search(r"json\.dumps\(\{(.*?)\}\)\.encode\(\)", hetzner, re.S).group(1)
    assert set(re.findall(r'"(\w+)":', sent)) - {"role", "content", "include_usage"} == set(gone["hetzner_body_keys"])
    assert "call_grok" not in (ROOT / "bench" / "run.py").read_text() and gone["commit"] in (ROOT / "docs" / "SETUP.md").read_text()


def test_winner_picks_are_still_supported_by_the_rows(ds):
    """The picks are a typed dict (dataset.WINNER_PICKS). This fails when the rows stop backing one: a miss on any set,
    a set it never ran, or another pool config that now wins under the pick's own rule."""
    import copy
    assert dataset.pick_failures(ds) == []
    pool = dataset.pick_pool(ds)
    assert set(dataset.WINNER_PICKS) <= set(pool) and all(set(v) == set(dataset.PICK_SETS) for v in pool.values())
    sources = ('main', 'agentic') + tuple(configs.LATER_REPO_SOURCES)
    find = lambda d, c, st: next(r for r in d['rows'] if r['config'] == c and r['set'] == st and r['source'] in sources)
    for c, role in dataset.WINNER_PICKS.items():
        for st in dataset.PICK_SETS:  # one miss anywhere ends the pick
            broken = copy.deepcopy(ds); find(broken, c, st)['passes'] -= 1
            assert any(f.startswith(f'{role} pick {c} missed on {st}') for f in dataset.pick_failures(broken)), (c, st)
        gone = copy.deepcopy(ds); gone['rows'].remove(find(gone, c, 'repo tasks'))  # a pick with no repo-task run is out of the pool
        assert any(f.startswith(f'{role} pick {c} did not run') for f in dataset.pick_failures(gone)), c
    rival = copy.deepcopy(ds); r = find(rival, 'sol61-high', 'main ladder')  # a no-miss pool config that turns faster and cheaper than every pick
    r['median_s'] = r['median_s_raw'] = 1.0; r['usd_per_pass'] = 0.0001
    assert sorted(f.split()[0] for f in dataset.pick_failures(rival)) == ['budget', 'default', 'speed']
    facts = ds['facts']
    text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', HTML))
    for key in ('winner_pool', 'winner_not_eligible', 'speed_faster_note'):  # the page says which pool the picks were chosen from
        assert facts[key]['display'].replace('&', '&amp;') in text or facts[key]['display'] in text, key
    assert 'host default' not in text and 'under audit' not in text and 'Only swe-1-6-slow ran' not in text


def test_not_eligible_list_names_every_full_no_miss_config_without_repo_tasks(ds):
    """Side-comparison configs with every main-ladder and L7 cell at repeats 1-5 and no miss are named; fewer repeats are not."""
    text = ds['facts']['winner_not_eligible']['value'].split('. Each passed')[0]
    assert 'astra-low ⚡' in text and 'astra-high ⚡' in text and 'opus-medium' not in text


def test_avoid_is_one_rule_for_every_full_main_ladder_row():
    """Every 60-try main-ladder row under 90% reads avoid, whichever lane it is in."""
    rows = re.findall(r'<tr[^>]*>(<td>.*?)</tr>', HTML)
    low = [r for r in rows if 'verdict-cell' in r and (m := re.search(r'>(\d+)% \((\d+)/60\)<', r)) and int(m.group(2)) < 54]
    assert len(low) >= 6 and all(re.search(r'verdict-cell"[^>]*>avoid', r) for r in low)


def test_currency_ticks_handle_zero():
    ticks = dataset._currency_ticks([0.0, 1.0])
    assert ticks[0] == (0.0, "$0")
    assert (1.0, "$1") in ticks
    assert (2.0, "$2") in dataset._currency_ticks([0.0, 2.0])
    assert all(v >= 0 for v, _ in ticks)
    assert dataset._currency_ticks([0.0])[0] == (0.0, "$0")


def test_usd_axis_ticks_drop_trailing_zeros_from_one():
    assert dataset.usd(1, tick=False) == "$1.00"
    assert dataset.usd(1, tick=True) == "$1"
    assert dataset.usd(2.5, tick=True) == "$2.5"
    assert dataset.usd(1000, tick=True) == "$1,000"


def test_usd_rounding_up_to_one_dollar_keeps_two_decimals():
    assert dataset.usd(0.999) == "$1.00"
    assert dataset.usd(0.999, tick=True) == "$1"


def test_usd_rounding_to_one_keeps_two_decimals():
    assert dataset.usd(0.999) == "$1.00"
    assert dataset.usd(0.999, tick=True) == "$1"


def test_explorer_panel_staircase_is_its_own_frontier(ds):
    exp = ds["explorer"]
    rows = {r["key"]: r for r in exp["rows"]}
    for st in exp["sets"]:
        for pricing in ("list", "quota"):
            for view in exp["views"]:
                data = st["views"][pricing][view]
                for panel, block in data["panels"].items():
                    group = [rows[k] for k in st["rows"] if rows[k]["panel"] == panel]
                    on = [r for r in group if data["membership"][r["key"]]["on_frontier"]]
                    assert len(block["staircase"]) == len(on) == block["on_frontier"], (st["id"], pricing, view, panel)
                    points = {(r["quota_usd_per_pass"] if pricing == "quota" else r["usd_per_pass"], r["pass_rate"], r["median_s"]) for r in on}
                    assert {tuple(p) for p in block["staircase"]} == points


def test_unregistered_runs_refuses_linked_result_files(tmp_path):
    victim = tmp_path / "victim.jsonl"
    victim.write_text(json.dumps({"config": "ghost-high", "problem": "p01", "passed": True}) + "\n")
    (tmp_path / "2026-12-05-ghost-function.jsonl").symlink_to(victim)
    with pytest.raises(SystemExit, match="cannot read"):
        configs.unregistered_runs(str(tmp_path))
