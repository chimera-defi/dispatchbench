"""Colour tokens: no literals outside the token block, family colours distinct, text contrast."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from analysis import report
from tools import check_contrast as contrast

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('check_colours', ROOT / 'tools/check_colours.py')
colours = importlib.util.module_from_spec(spec)
spec.loader.exec_module(colours)


@pytest.mark.parametrize('mode', ['light', 'dark'])
@pytest.mark.parametrize('automatic', [False, True])
def test_family_tokens_are_pairwise_distinct(mode, automatic):
    values = contrast.theme_values((ROOT / 'docs/page/tokens.css').read_text(), mode, automatic=automatic)
    tokens = ('claude', 'sonnet', 'codex', 'codex56', 'grok', 'devin', 'hetzner', 'inkling', 'gemini', 'pipeline')
    resolved = [contrast.rgb('--' + t, values, None) for t in tokens]
    assert len(set(resolved)) == len(tokens), dict(zip(tokens, resolved, strict=True))


@pytest.mark.parametrize('value', ['#abc', '#12345678', 'rgba(1,2,3,.4)', 'hsl(20 30% 40%)', 'oklch(.5 .1 20)', 'maroon'])
def test_literals_rejected(tmp_path, value):
    for name, body in [('page.css', f'.x{{color:{value}}}'), ('t.html', f'<p style="color:{value}">c</p>'),
                       ('c.svg', f'<svg><path fill="{value}"/></svg>')]:
        path = tmp_path / name
        path.write_text(body)
        assert colours.check_file(path), (name, value)


def test_checker_cli_fails_for_injected_template(tmp_path):
    template = tmp_path / 'template.html'
    template.write_text('<style>.injected{color:#123456}</style>')
    run = subprocess.run([sys.executable, str(ROOT / 'tools/check_colours.py'), str(template)], capture_output=True, text=True)
    assert run.returncode == 1 and '#123456' in run.stdout


def test_real_page_has_no_colour_literals_outside_tokens(tmp_path):
    assert not colours.check([ROOT / 'docs/page'])
    path = tmp_path / 'page.html'
    path.write_text(report.render()[2])
    assert not colours.check_file(path)


def test_theme_values_accept_formatted_css():
    css = (' :root {\n --bg: #ffffff;\n --fg: #000000;\n }\n'
           ' @media (prefers-color-scheme: dark) {\n :root:not([data-theme="light"]) {\n --bg: #000000;\n --fg: #ffffff;\n }\n }\n'
           ' :root[data-theme="dark"] {\n --bg: #000000;\n --fg: #ffffff;\n }\n'.lstrip())
    results = list(contrast.check(css, (('text', '--fg', '--bg', 4.5),)))
    assert len(results) == 4
    assert all(ratio >= 4.5 for _, ratio, _ in results)
    for automatic in (False, True):
        assert contrast.theme_values(css, 'dark', automatic=automatic) == {'--bg': '#000000', '--fg': '#ffffff'}


def test_formatted_dark_override_does_not_hide_a_bad_light_theme():
    css = (':root {\n  --bg: #ffffff;\n  --fg: #aaaaaa;\n}\n'
           '@media (prefers-color-scheme: dark) {\n  :root {\n    --fg: #000000;\n  }\n}\n')
    results = list(contrast.check(css, (('text', '--fg', '--bg', 4.5),)))
    assert all(ratio < 4.5 for _, ratio, _ in results)


def test_rgb_accepts_formatted_color_mix_and_var():
    css = (':root {\n  --bg: #ffffff;\n  --fg: #000000;\n  --meta: color-mix(in srgb, var(--fg) 60%, transparent);\n'
           '  --alias: var( --fg );\n}\n')
    results = list(contrast.check(css, (('meta', '--meta', '--bg', 4.5), ('alias', '--alias', '--bg', 4.5))))
    assert len(results) == 8
    assert all(ratio >= 4.5 for _, ratio, _ in results)


def test_accessibility_pairs_meet_contrast():
    css = (ROOT / 'docs/page/tokens.css').read_text()
    results = list(contrast.check(css))
    assert len(results) == 24
    for name, ratio, minimum in results:
        assert ratio >= minimum, (name, ratio, minimum)
    broken = css.replace('--color-input-ink:#000000', '--color-input-ink:var(--color-text)')
    assert any(ratio < minimum for _, ratio, minimum in contrast.check(broken))


def test_symlinked_and_nonregular_inputs_are_refused(tmp_path):
    victim = tmp_path / 'victim.css'
    victim.write_text('.x{color:#123456}')
    link = tmp_path / 'page.css'
    link.symlink_to(victim)
    assert colours.check_file(link)
    run = subprocess.run([sys.executable, str(ROOT / 'tools/check_colours.py'), str(link)], capture_output=True, text=True)
    assert run.returncode == 1 and 'refusing symlink' in run.stdout


def test_symlinked_parent_directory_is_refused(tmp_path):
    real = tmp_path / 'real'
    real.mkdir()
    (real / 'clean.css').write_text('.x{color:var(--token)}')
    link = tmp_path / 'link'
    link.symlink_to(real, target_is_directory=True)
    assert colours.check_file(link / 'clean.css') == [f'{link / "clean.css"}: refusing symlink']
    run = subprocess.run([sys.executable, str(ROOT / 'tools/check_colours.py'), str(link / 'clean.css')], capture_output=True, text=True)
    assert run.returncode == 1 and 'refusing symlink' in run.stdout


def test_symlinked_parent_with_dotdot_is_refused(tmp_path):
    real = tmp_path / 'real'
    real.mkdir()
    (real / 'victim.css').write_text('.x{color:#123456}')
    link = tmp_path / 'link'
    link.symlink_to(real, target_is_directory=True)
    tricky = link / '..' / 'real' / 'victim.css'
    assert colours.check_file(tricky) == [f'{tricky}: refusing symlink']
