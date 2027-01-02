REPORT-merged-sw-dispatchbench-064262

Brief 1 supply-dispatchbench-docs-page-design-system-tok-f86253-20270102
Found: the header contrast table in docs/page/design-system/tokens/fable-maroon.css line 15 claims
"100 15.1/12.6"; the WCAG ratio of --color-accent-100 #fff2f2 against --color-surface #2b2d37 is
12.5453:1, which rounds to 12.5, not 12.6 (every other figure in the table, the tag 9.8, tint 11.8,
~4.3:1, ~1.5:1 and the OKLCH L/hue claims all recompute correctly). Fixed 12.6 -> 12.5.
Commit: 30325dad docs: fable-maroon 100 surface contrast is 12.5:1, not 12.6 (branch lane/merged-sw-dispatchbench-064262-swarm, local only).
Proof commands: node recompute of ratio(accent-100,surface)=12.5453 (toFixed(2)="12.55" -> 12.5);
node docs/page/design-system/scripts/check-contrast.mjs -> 6 ok, exit 0;
node docs/page/design-system/scripts/check-tokens.mjs docs/page/design-system -> ok;
python3 -m pytest -q tests/test_page.py tests/test_colours.py -> 64 passed.
tests/test_colours.py covers docs/page/tokens.css literals and python-tool pairs, not the fable-maroon
header comment; test_page.py guards the rendered page, not this token file. No test asserts the comment
figure; proof is the recomputed ratio itself.
Left: nothing for this module.

Brief 2 supply-dispatchbench-docs-page-shell-html-20270102
Does not reproduce: security pass on docs/page/shell.html found no input-validation or permissions
defect. Placeholders __TITLE__/__OG_*__/__OG_IMAGE_ALT__ are escaped by caller analysis/report.py:166-170
(shell_page) before substitution - probe with title '"><script>alert(1)</script>' and
og_url 'https://e.com/a?b=1"onmouseover=alert(1)' renders fully escaped, no breakout; __CSS__/__BODY__/__JS__
carry only trusted static render output; no local src/href, no event handlers, no javascript:/data: URIs;
audit literal scan of shell.html text finds 0 stray number literals (docs/audit_allow.json categories
unused by it). docs/page/shell.html is byte-identical to upstream chimera-defi/dispatchbench main
(6b1ff529) and upstream has no later fix commit for it. Changed nothing.
Proof commands: python3 -m pytest -q tests/test_page.py -> 45 passed (page guards: TOPBAR exact string,
skip link, header order - they pin shell.html's static markup and do NOT cover escaping of substituted
placeholders); the escape probe above (analysis.report.shell_page direct call) is what shows escaping;
python3 -m analysis.audit cannot start on this host (bubblewrap missing: "bubblewrap (bwrap) is required
to grade untrusted candidate code" from bench/grade.py:141 via analysis.fast_gate), so the audit literal
scan was run by importing analysis.audit.template_literals/stray_literals directly -> 0 literals, no strays.
Left: nothing changed; if a defect exists it did not reproduce here.

Brief 3 supply-dispatchbench-docs-page-design-system-scr-89e4ab-20270102
Found incorrect behaviour in docs/page/design-system/scripts/check-contrast.mjs: token matching ran on the
raw file, so a commented-out --color-* declaration was matched first and retired values were read.
Reproduced: in a scratch copy, commenting --color-text: #e9e9ed above a failing --color-text: #123456 made
the pinned script print all six pairs ok and exit 0 while the real token fails three pairs (1.04:1, 1.02:1,
1.10:1) - a false pass on a page the system relies on. Same hazard for --color-* hexes inside the token
files' /* */ comments (fable-maroon.css comments hold #722f37, #800020, #1d1f27 ...). Fixed by stripping
/* */ comments from both token files before matching, mirroring the upstream fix (chimericlabs-llc 95231d9).
Commit: ed04f4f0 fix(design-system): strip comments before reading tokens in check-contrast (local branch only).
Proof commands: node docs/page/design-system/scripts/check-contrast.mjs -> 6 ok exit 0 (unchanged green run);
repro copy with commented #e9e9ed above failing #123456 now FAILs 3 pairs exit 1 (was ok/exit 0 before the fix);
node docs/page/design-system/scripts/check-tokens.mjs docs/page/design-system -> ok;
python3 -m pytest -q tests/test_page.py tests/test_colours.py -> 64 passed.
tests/test_colours.py exercises tools/check_contrast.py, not this mjs; no committed test runs check-contrast.mjs
(only make contrast / the SKILL command do), so the repro copy above is the proof. make audit / full pytest were
not run: bubblewrap is missing on this host.
Left: the missing-token crash (undefined hex -> TypeError) and the input-border ground colour were left alone -
one defect per brief, as asked.
