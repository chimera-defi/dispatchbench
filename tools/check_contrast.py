"""Check the site's six accessibility pairs against shipped report theme tokens."""
import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from bench.fsutil import read_regular
PAIRS = (
    ('card-meta text', '--color-card-meta', '--panel', 4.5),
    ('kicker / tag text', '--color-kicker', '--panel', 4.5),
    ('pressed button text', '--color-pressed-text', '--bg', 4.5),
    ('primary button text', '--color-primary-text', '--panel', 4.5),
    ('input border on surface', '--color-input-border', '--panel', 3),
    ('input border on bg', '--color-input-border', '--bg', 3),
)
# Hetzner labels and marks, and Grok and Devin graphics that also colour text, need normal-text contrast.
HETZNER = tuple((f'Hetzner on {ground}', '--hetzner', ground, 4.5) for ground in ('--bg', '--panel'))
FAMILIES = tuple((f'{family} on {ground}', family, ground, 4.5) for family in ('--grok', '--devin', '--inkling', '--gemini') for ground in ('--bg', '--panel'))


def declarations(body):
    return dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+)', body))


def theme_values(css, mode, *, automatic=False):
    # Only top-level :root blocks form the base; media/explicit overrides follow.
    values = {}
    top = re.sub(r'@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}', '', css)
    for body in re.findall(r'(?:^|\n)\s*:root\s*\{([^}]*)\}', top):
        values.update(declarations(body))
    selector = (r'@media\s*\(\s*prefers-color-scheme\s*:\s*' + re.escape(mode)
                + r'\s*\)\s*\{\s*:root\s*:not\(\s*\[data-theme\s*=\s*["\']?[^\]"\']+["\']?\s*\]\s*\)\s*\{'
                if automatic else r':root\s*\[\s*data-theme\s*=\s*["\']?'
                + re.escape(mode) + r'["\']?\s*\]\s*\{')
    for body in re.findall(selector + r'([^}]*)\}', css):
        values.update(declarations(body))
    return values


def rgb(value, values, background, _path=frozenset()):
    value = value.strip()
    if value.startswith('--'):
        if value in _path:
            raise ValueError(f'circular token: {value}')
        return rgb(values[value], values, background, _path | {value})
    alias = re.fullmatch(r'var\(\s*(--[\w-]+)\s*\)', value)
    if alias:
        return rgb(alias[1], values, background, _path)
    mix = re.fullmatch(r'color-mix\(\s*in\s+srgb\s*,\s*var\(\s*(--[\w-]+)\s*\)\s*([\d.]+)%\s*,\s*transparent\s*\)', value)
    if mix:
        weight = float(mix[2]) / 100
        return tuple(int(a * weight + b * (1 - weight) + .5)
                     for a, b in zip(rgb(mix[1], values, background, _path), background, strict=True))
    if re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
    raise ValueError(f'unsupported contrast token: {value}')


def luminance(channels):
    def linear(channel):
        channel /= 255
        return channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4
    return sum(linear(c) * w for c, w in zip(channels, (.2126, .7152, .0722), strict=True))


def contrast(a, b):
    low, high = sorted((luminance(a), luminance(b)))
    return (high + .05) / (low + .05)


def check(css, pairs=PAIRS):
    for mode in ('dark', 'light'):
        for automatic in (False, True):
            values = theme_values(css, mode, automatic=automatic)
            for name, foreground, ground, minimum in pairs:
                back = rgb(ground, values, None)
                ratio = contrast(rgb(foreground, values, back), back)
                yield f'{mode}/{"system" if automatic else "explicit"} {name}', ratio, minimum


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args([] if argv is None else argv)
    try:
        css = read_regular(ROOT / 'docs/page/tokens.css')
        results = list(check(css)) + list(check(css, HETZNER)) + list(check(css, FAMILIES))
    except (OSError, UnicodeDecodeError, RecursionError, ValueError, KeyError, TypeError) as exc:
        print(f'check_contrast: cannot check tokens: {exc}', file=sys.stderr)
        return 2
    for name, ratio, minimum in results:
        print(f'{"ok" if ratio >= minimum else "FAIL"} {ratio:.2f}:1 (min {minimum}) {name}')
    return any(ratio < minimum for _, ratio, minimum in results)


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
