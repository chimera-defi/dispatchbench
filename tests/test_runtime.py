"""Runtime checks: the shipped page JavaScript, run under node (deep links need Playwright and Chrome, never skipped)."""
import glob
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from analysis import dataset, page

ROOT = Path(__file__).resolve().parents[1]


def node(*args, input=None, **kw):
    r = subprocess.run(['node', *args], input=input, text=True, capture_output=True, cwd=ROOT, **kw)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def test_sortable_headers_keyboard():
    node('tests/sort_runtime.cjs')


def test_explorer_all_sets_views_prices_and_widths():
    ds = dataset.read()
    out = node('tests/pareto_runtime.cjs', input=json.dumps({'explorer': page.explorer_data(dataset.view(ds)), 'expected': ds['explorer']}))
    assert 'scenarios' in out


def test_any_pair_explorer_script_and_projection():
    s = dataset.view(dataset.read())
    data, html = page.any_pair_data(s), page.any_pair(s)
    assert '100 any-pair' in node('tests/any_pair_runtime.cjs', input=json.dumps({'data': data, 'html': html}))
    for row in data['points']:
        tokens = page.every(s)[row['c']]['tokens_mean']
        assert (row['inp'], row['rsn']) == (tokens['in_tok'], tokens['reasoning_tok'])


def test_page_review_routes_findings_to_matching_verifier():
    script = r'''
const fs = require('fs');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const src = fs.readFileSync('.claude/workflows/page-review.js', 'utf8').replace(/^export const meta/m, 'const meta');
const calls = [];
const finding = (section, what) => ({section, severity: 'wrong', what, why: 'why', where: 'src:1', fix: 'fix'});
const agent = async (prompt, opts) => {
  calls.push({prompt, label: opts.label});
  if (opts.label === 'review:1') return {findings: [finding('Part A', 'A-wrong')], screenshots: []};
  if (opts.label === 'review:2') return {findings: [finding('Part B', 'B-wrong')], screenshots: []};
  if (opts.label === 'review:consolidate') return {findings: [finding('consolidation', 'C-merge')], screenshots: []};
  if (opts.label === 'triage') return 'brief';
  if (opts.label === 'fix:codex') return 'fixed';
  return {findings: [], screenshots: ['verify.png']};
};
const args = {repo: '/tmp/repo', scratch: '/tmp/scratch', sections: ['Part A', 'Part B']};
const parallel = async (fns) => Promise.all(fns.map(f => f()));
const run = new AsyncFunction('args', 'agent', 'phase', 'log', 'parallel', src);
(async () => {
  await run(args, agent, () => {}, () => {}, parallel);
  const out = {};
  for (const c of calls.filter(c => c.label.startsWith('verify:'))) {
    const m = c.prompt.match(/Findings raised for it before the fix:\n(.*?)\n\nFix report/s);
    out[c.label] = JSON.parse(m[1]).map(f => f.what);
  }
  console.log(JSON.stringify(out));
})();
'''
    routed = json.loads(node('-e', script))
    assert routed == {'verify:1': ['A-wrong'], 'verify:2': ['B-wrong'], 'verify:3': ['C-merge']}


def test_page_review_runs_operator_changes_without_reviewer_findings():
    script = r'''
const fs = require('fs');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const src = fs.readFileSync('.claude/workflows/page-review.js', 'utf8').replace(/^export const meta/m, 'const meta');
const calls = [];
const agent = async (prompt, opts) => {
  calls.push(opts.label);
  if (opts.label.startsWith('review:')) return {findings: [], screenshots: []};
  if (opts.label === 'triage') return 'brief';
  if (opts.label === 'fix:codex') return 'fixed';
  return {findings: [], screenshots: []};
};
const args = {repo: '/tmp/repo', scratch: '/tmp/scratch', sections: ['Part A'], extra: 'Fix a typo'};
const parallel = async (fns) => Promise.all(fns.map(f => f()));
const run = new AsyncFunction('args', 'agent', 'phase', 'log', 'parallel', src);
(async () => {
  const result = await run(args, agent, () => {}, () => {}, parallel);
  console.log(JSON.stringify({result, calls}));
})();
'''
    out = json.loads(node('-e', script))
    assert out['result'] == {'plan': 'brief', 'fix': 'fixed', 'remaining': [], 'screenshots': []}
    assert 'triage' in out['calls'] and 'fix:codex' in out['calls']

def test_page_review_rejects_explicit_empty_scratch_and_sections():
    script = r'''
const fs = require('fs');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const src = fs.readFileSync('.claude/workflows/page-review.js', 'utf8').replace(/^export const meta/m, 'const meta');
const agent = async () => ({findings: [], screenshots: []});
const parallel = async (fns) => Promise.all(fns.map(f => f()));
const run = new AsyncFunction('args', 'agent', 'phase', 'log', 'parallel', src);
(async () => {
  const directions = {};
  for (const [name, args] of Object.entries({
    scratch: {repo: '/tmp/repo', scratch: '', extra: 'x'},
    sections: {repo: '/tmp/repo', sections: '', extra: 'x'},
    scratchNull: {repo: '/tmp/repo', scratch: null, extra: 'x'},
  })) {
    try {
      await run(args, agent, () => {}, () => {}, parallel);
    } catch (e) {
      directions[name] = e.message;
    }
  }
  console.log(JSON.stringify(directions));
})();
'''
    out = json.loads(node('-e', script))
    assert out['scratch'] == 'args.scratch must be a non-empty path'
    assert out['sections'] == 'args.sections must be a non-empty list of strings'
    assert 'scratchNull' not in out

def test_page_review_quotes_paths_in_codex_command(tmp_path):
    repo = tmp_path / 'repo with space'
    scratch = tmp_path / "scratch with 'quote'"
    repo.mkdir()
    scratch.mkdir()
    (scratch / 'fix-brief.md').write_text('brief\n')
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    codex = bin_dir / 'codex'
    codex.write_text('#!/bin/sh\ncat >/dev/null\necho done\n')
    codex.chmod(0o755)
    captured = tmp_path / 'captured.json'
    script = r'''
const fs = require('fs');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const src = fs.readFileSync('.claude/workflows/page-review.js', 'utf8').replace(/^export const meta/m, 'const meta');
let fixPrompt = '';
const finding = {section: 'Part A', severity: 'wrong', what: 'w', why: 'y', where: 'f:1', fix: 'f'};
const agent = async (prompt, opts) => {
  if (opts.label === 'review:1') return {findings: [finding], screenshots: []};
  if (opts.label === 'review:consolidate') return {findings: [], screenshots: []};
  if (opts.label === 'triage') return 'brief';
  if (opts.label === 'fix:codex') { fixPrompt = prompt; return 'fixed'; }
  return {findings: [], screenshots: []};
};
const args = JSON.parse(process.env.ARGS_JSON);
const parallel = async (fns) => Promise.all(fns.map(f => f()));
const run = new AsyncFunction('args', 'agent', 'phase', 'log', 'parallel', src);
(async () => {
  await run(args, agent, () => {}, () => {}, parallel);
  fs.writeFileSync(process.env.OUT_JSON, JSON.stringify({fixPrompt}));
})();
'''
    env = {**os.environ, 'ARGS_JSON': json.dumps({'repo': str(repo), 'scratch': str(scratch), 'sections': ['Part A']}),
           'OUT_JSON': str(captured)}
    node('-e', script, env=env)
    prompt = json.loads(captured.read_text())['fixPrompt']
    cmd = re.search(r'Turn 1: `([^`]+)`', prompt).group(1)
    run_env = {**os.environ, 'PATH': f'{bin_dir}:{os.environ["PATH"]}'}
    done = subprocess.run(['bash', '-c', cmd], env=run_env, text=True, capture_output=True)
    assert done.returncode == 0, done.stderr
    assert (scratch / 'codex-t1.jsonl').read_text() == 'done\n'

def test_page_converge_requires_two_clean_rounds():
    script = r'''
const fs = require('fs');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const src = fs.readFileSync('.claude/workflows/page-converge.js', 'utf8').replace(/^export const meta/m, 'const meta');
const finding = {key: 'adhd:x', severity: 'wrong', what: 'w', where: 'f:1', fix: 'f'};
async function runWith(reportingRound) {
  const agent = async (prompt, opts) => {
    if (opts.label.endsWith(':fix')) return 'fixed';
    if (opts.label === `r${reportingRound}:adhd`) return {findings: [finding]};
    return {findings: []};
  };
  const args = {repo: '/tmp/repo', scratch: '/tmp/scratch', ledger: '/tmp/ledger.md', maxRounds: 3};
  const parallel = async (fns) => Promise.all(fns.map(f => f()));
  const run = new AsyncFunction('args', 'agent', 'phase', 'log', 'parallel', src);
  return run(args, agent, () => {}, () => {}, parallel);
}
(async () => {
  const capped = await runWith(2);
  const clean = await runWith(1);
  console.log(JSON.stringify({capped: capped.converged, clean: clean.converged}));
})();
'''
    assert json.loads(node('-e', script)) == {'capped': False, 'clean': True}


def test_page_converge_validates_args_and_quotes_paths():
    script = r'''
const fs = require('fs');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const src = fs.readFileSync('.claude/workflows/page-converge.js', 'utf8').replace(/^export const meta/m, 'const meta');
const finding = {key: 'adhd:x', severity: 'wrong', what: 'w', where: 'f:1', fix: 'f'};
const prompts = {};
const agent = async (prompt, opts) => {
  prompts[opts.label] = prompt;
  if (opts.label.endsWith(':fix')) return 'fixed';
  if (opts.label === 'r1:adhd') return {findings: [finding]};
  return {findings: []};
};
const parallel = async (fns) => Promise.all(fns.map(f => f()));
const run = new AsyncFunction('args', 'agent', 'phase', 'log', 'parallel', src);
(async () => {
  const base = {repo: '/tmp/repo; touch /tmp/pwned', scratch: '/tmp/scratch', ledger: '/tmp/ledger.md', maxRounds: 1};
  const bad = {missingLedger: {repo: '/tmp/repo', scratch: '/tmp/scratch', maxRounds: 1}, badRounds: {...base, maxRounds: 0}};
  const errors = {};
  for (const [name, args] of Object.entries(bad)) {
    try { await run(args, agent, () => {}, () => {}, parallel); } catch (e) { errors[name] = e.message; }
  }
  await run(base, agent, () => {}, () => {}, parallel);
  const cmd = prompts['r1:fix'].match(/Run `([^`]+)`/)[1];
  console.log(JSON.stringify({errors, cmd}));
})();
'''
    out = json.loads(node('-e', script))
    assert out['errors']['missingLedger'] == 'pass args.ledger'
    assert out['errors']['badRounds'] == 'args.maxRounds must be a positive integer'
    assert "cd '/tmp/repo; touch /tmp/pwned' &&" in out['cmd']
    assert "< '/tmp/scratch/brief-r1.md'" in out['cmd']


def test_deep_links_in_chrome():
    found = [os.environ.get('NODE_PATH', ''), str(ROOT / 'node_modules')]
    caches = {os.path.expanduser('~/.npm'), os.environ.get('npm_config_cache', '')}
    npx = [p for c in sorted(caches) if c for p in glob.glob(os.path.join(c, '_npx', '*', 'node_modules'))]
    found += sorted(npx, key=os.path.getmtime, reverse=True)
    path = os.pathsep.join(d for d in found if d and (d == found[0] or os.path.isdir(os.path.join(d, 'playwright'))))
    out = node('tests/deeplink_runtime.cjs', timeout=300, env={**os.environ, 'NODE_PATH': path})
    assert 'deep links:' in out


@pytest.fixture(scope='module')
def cost_surfaces():
    harness = (ROOT / 'tests/pareto_runtime.cjs').read_text()
    marker = 'const h=context.harness,exp=payload.explorer'
    assert marker in harness, 'explorer runtime harness entry point changed'
    script = harness.split(marker, 1)[0] + r'''
const {st,render}=context.harness, exp=payload.explorer, samples=[];
for(const kind of ['measured','proxy','unmetered']){
 const row=exp.rows.find(r=>r.cost_kind===kind);
 assert(row, `missing ${kind} sample`);
 const set=exp.sets.find(s=>s.rows.includes(row.key));
 st.set=set.id; st.off=new Set(set.rows.filter(k=>k!==row.key)); st.sel=row.key;
 for(const quota of [false,true]){
  st.quota=quota;
  for(const view of Object.keys(exp.views)){
   if(kind==='unmetered'&&view!=='side')continue;
   st.view=view;render();
   const chart=element('ex-chart').innerHTML;
   const titles=Array.from(chart.matchAll(/<(?:g|path) class="[^"]*ex-point[^>]*>\s*<title>(.*?)<\/title>/gs),m=>m[1]);
   samples.push({kind,tooltip:titles,detail:element('ex-detail').innerHTML,chips:element('ex-chips').innerHTML});
  }
 }
}
console.log(JSON.stringify(samples));
'''
    samples = json.loads(node('-e', script, input=json.dumps({'explorer': page.explorer_data(dataset.view(dataset.read()))})))
    assert {s['kind'] for s in samples} == {'measured', 'proxy', 'unmetered'}
    assert all(s['tooltip'] for s in samples)
    return samples


@pytest.mark.parametrize('surface', ['tooltip', 'detail', 'chips'])
def test_every_explorer_cost_surface_labels_cost_kind(cost_surfaces, surface):
    labels = {'measured': r'\bmeasured\b', 'proxy': r'token[ -]estimate|estimated from tokens', 'unmetered': r'\bunmetered\b'}
    for sample in cost_surfaces:
        texts = sample[surface]
        for text in [texts] if isinstance(texts, str) else texts:
            assert re.search(labels[sample['kind']], text, re.I), (surface, sample['kind'], text)
