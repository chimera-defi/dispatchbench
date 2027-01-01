"""Fable's check-tokens.mjs rule for report CSS, HTML, SVG and JavaScript.

Only docs/page/design-system/tokens/*.css and the marked runtime token block
may contain colours. No Node dependency. Run from any directory, or pass paths
for a focused check. Generated report HTML is checked when present.
"""
import argparse
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
TOKENS = ROOT / 'docs/page/tokens.css'
VENDORED_TOKENS = ROOT / 'docs/page/design-system/tokens'
BEGIN = '/* FABLE TOKENS BEGIN'
END = '/* FABLE TOKENS END */'
NAMED = 'red|green|blue|black|white|gray|grey|orange|yellow|purple|pink|brown|cyan|magenta|teal|navy|maroon|crimson|tomato|coral|gold|silver|lime|olive|indigo|violet|salmon|khaki|ivory|beige'
HEX = r'#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![\w-])'
LITERALS = [
    re.compile(r'(?<![\w\[.])' + HEX),
    re.compile(r'\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(\s*(?!var\(|from\b)[\d.+-]', re.I),
    re.compile(r'\bcolor\(\s*(?!var\(|from\b)[\w-]+\s+[\d.+-]', re.I),
    re.compile(r'(?:color|background(?:-color)?|border(?:-[a-z]+)*|fill|stroke|outline(?:-color)?|box-shadow)\s*:[^;{}]*\b(?:' + NAMED + r')\b', re.I),
]
STYLE_ASSIGNMENT = re.compile(r'''\.style\.(?:color|background\w*|fill|stroke|borderColor)\s*=\s*["'`]([^"'`]+)''')
TOKEN_BLOCK = re.compile(r'/\* FABLE TOKENS BEGIN.*?/\* FABLE TOKENS END \*/', re.S)
COMMENTS = re.compile(r'/\*.*?\*/', re.S)


def mask_comments(text):
    return COMMENTS.sub(lambda m: '\n' * m[0].count('\n'), text)


def css_errors(text):
    text = mask_comments(text)
    # A named token such as var(--blue) is a reference, not a named colour.
    text = re.sub(r'var\(\s*--[\w-]+\s*\)', 'var(--token)', text)
    return [(text.count('\n', 0, m.start()) + 1, m[0])
            for pattern in LITERALS for m in pattern.finditer(text)]


class PageColours(HTMLParser):
    def __init__(self):
        super().__init__()
        self.mode = None
        self.errors = []

    def handle_starttag(self, tag, attrs):
        self.mode = tag if tag in ('style', 'script') else self.mode
        for key, value in attrs:
            if value is None:
                continue
            if key == 'style':
                self.errors.extend((self.getpos()[0] + n - 1, literal) for n, literal in css_errors(value))
            elif key in ('fill', 'stroke', 'color', 'bgcolor', 'stop-color', 'flood-color', 'lighting-color'):
                self.errors.extend((self.getpos()[0], literal) for _, literal in css_errors(key + ':' + value))
            elif tag == 'meta' and key == 'content' and dict(attrs).get('name') == 'theme-color':
                self.errors.extend((self.getpos()[0], literal) for _, literal in css_errors('color:' + value))

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag):
        if tag == self.mode:
            self.mode = None

    def handle_data(self, text):
        errors = css_errors(text) if self.mode == 'style' else js_errors(text) if self.mode == 'script' else []
        self.errors.extend((self.getpos()[0] + n - 1, literal) for n, literal in errors)


def js_errors(text):
    # Mirror the upstream hex/function and style-assignment checks, while keeping
    # selector strings such as querySelector('#feed') out of CSS value scanning.
    text = re.sub(r'(?m)(?<!\S)//[^\n]*', '', mask_comments(text))
    patterns = [re.compile(r'''(?<![\w"'=.\[])''' + HEX),
                re.compile(r'''(?<=["'])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6})(?=["'])'''),
                *LITERALS[1:]]
    errors = [(text.count('\n', 0, m.start()) + 1, m[0]) for pattern in patterns for m in pattern.finditer(text)]
    for match in STYLE_ASSIGNMENT.finditer(text):
        errors.extend((text.count('\n', 0, match.start()) + n, literal)
                      for n, literal in css_errors('color:' + match[1]))
    return errors


def read_regular(path):
    """Read a regular, unlinked file without following a symlink or blocking on a FIFO."""
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:
            raise OSError('refusing a linked or non-regular file')
        with os.fdopen(fd, 'r') as source:
            fd = None
            return source.read()
    finally:
        if fd is not None:
            os.close(fd)


def has_symlink(path):
    p = os.fspath(path)
    p = p if os.path.isabs(p) else os.path.join(os.getcwd(), p)
    drive, tail = os.path.splitdrive(p)
    acc = drive + os.sep
    for part in tail.split(os.sep):
        if not part or part == '.':
            continue
        if part == '..':
            acc = os.path.dirname(acc)
            continue
        acc = os.path.join(acc, part)
        if os.path.islink(acc):
            return True
    return False


def check_file(path):
    path = Path(path)
    if has_symlink(path):
        return [f'{path}: refusing symlink']
    resolved = path.resolve()
    if resolved != Path(os.path.abspath(path)):
        return [f'{path}: refusing symlink']
    if resolved.parent == VENDORED_TOKENS.resolve() and resolved.suffix == '.css':
        return []
    try:
        text = read_regular(path)
    except (OSError, UnicodeDecodeError) as exc:
        return [f'{path}: cannot read: {exc}']
    block_errors = []
    if resolved == TOKENS.resolve():
        if text.count(BEGIN) != 1 or text.count(END) != 1 or not TOKEN_BLOCK.search(text):
            block_errors.append((1, 'expected exactly one complete FABLE token block'))
        # Preserve line positions for any declarations after the token block.
        text = TOKEN_BLOCK.sub(lambda m: '\n' * m[0].count('\n'), text)
    if resolved.suffix in ('.html', '.svg'):
        # The integrator may inline the runtime block. Accept only an exact copy
        # of the trusted bundle, never an arbitrary marker in an HTML template.
        blocks = TOKEN_BLOCK.findall(text)
        if blocks:
            try:
                trusted = TOKEN_BLOCK.search(read_regular(TOKENS))
            except (OSError, UnicodeDecodeError) as exc:
                block_errors.append((1, f'cannot read runtime tokens: {exc}'))
                trusted = None
            if len(blocks) == 1 and trusted and blocks[0] == trusted[0]:
                text = TOKEN_BLOCK.sub(lambda m: '\n' * m[0].count('\n'), text)
            else:
                block_errors.append((1, 'HTML token block differs from the runtime bundle'))
        parser = PageColours()
        parser.feed(text)
        errors = parser.errors
    elif resolved.suffix in ('.js', '.mjs'):
        errors = js_errors(text)
    else:
        errors = css_errors(text)
    return [f'{path}:{line}: {literal.strip()}' for line, literal in sorted(set(block_errors + errors))]


def files(paths):
    for path in paths:
        if path.is_symlink():
            yield path
            continue
        if path.is_dir():
            yield from files(sorted(p for p in path.iterdir() if not p.name.startswith('.') and p.name != 'node_modules'))
        elif path.suffix in ('.css', '.html', '.svg', '.js', '.mjs'):
            yield path


def check(paths=None):
    if paths is None:
        paths = [ROOT / 'docs/page']
        report = ROOT / 'results/report'
        for extra in (report / 'page.html', report / 'ergo.html', report / 'charts'):
            if extra.exists():
                paths.append(extra)
    return [error for path in files(paths) for error in check_file(path)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='*', type=Path)
    args = parser.parse_args()
    for path in args.paths:
        if not path.exists() and not path.is_symlink():
            print(f'check_colours: path not found: {path}', file=sys.stderr)
            return 2
    errors = check(args.paths or None)
    print('\n'.join(errors) if errors else 'ok: no colour literals outside token files')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
