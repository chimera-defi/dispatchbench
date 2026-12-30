# Review: 7e60ae1b..HEAD = b8558f0c (branch lane/rv-supply-dispatchbench-analysis-dataset-py-20261230-swarm)

Asked thing (commit message): validate JSONL rows cleanly instead of crashing or passing non-objects. Done in analysis/dataset.py `_jsonl_file` (67-79): try/except ValueError -> SystemExit "dataset: <rel>:<no>: invalid JSON row: <exc>"; non-dict -> SystemExit "... expected a JSON object"; blank lines still skipped.

Bug shown on base another way (commit adds no tests): base `_jsonl_file('[1,2]\n')` returns [[1,2]] and the caller-style `r.get('key')` dies AttributeError 'list' object has no attribute 'get'; base `{broken` dies JSONDecodeError traceback. New: exit 1, message only, no traceback (printf '{broken' -> "dataset: ../opencode/bad.jsonl:1: invalid JSON row: ...", exit=1).

Old-vs-new grid, 18 generated cases (uv run --frozen python /tmp/opencode/grid.py on HEAD and on base via git checkout 7e60ae1b -- analysis/dataset.py, restored). Answers changed: invalid_json, trailing_comma, pretty_multiline, bad_line_numbering(line 4 with blanks -> ":4"), null_byte_in_line: traceback crash -> clean SystemExit, nonzero either way; non_object_array/string/number/null/true/nan_scalar/deep_nesting(list): silently passed (bug) -> rejected (the fix). Unchanged: valid objects, blank/whitespace lines, CRLF, unicode separators inside strings (a\u2028b\u2029c\x85d kept), NaN inside object, duplicate keys last-wins. Line numbering counts blank lines, matching summarize.load's identical pattern.

Real data: scanned 54 committed results+reruns *.jsonl -> 0 invalid, 0 non-object rows; build not tripped.

Tests run whole, files of the touched tool analysis/dataset.py: test_charts.py test_data.py test_jsonl_unicode_separators.py test_not_measured.py test_output_symlinks.py test_page.py test_page_edges.py test_runtime.py. PASS: test_jsonl_readers_keep_unicode_line_separators (SEP rows survive _jsonl_file) - covers separators only, not rejection; test_data.py build/read round-trip - covers whole dataset build, not malformed-row messages. All pass except tests/test_runtime.py::test_deep_links_in_chrome FAILED: chromium executable missing /usr/bin/google-chrome - environmental, pre-existing, unrelated to dataset.py; that case could not run on this host.

Residual, not blocking: RecursionError from a 100000-deep row still propagates as a traceback (except ValueError misses it) - same gap in summarize/configs/price_speed loaders; pathological, no real row. Commit adds no tests for the new messages (siblings test summarize.load's identical pattern). Diff adds no address, host, user or key file name; messages carry relpath only.

Commands: uv run --frozen python -m pytest <each file above> -q -p no:cacheprovider; uv run --frozen python /tmp/opencode/grid.py (HEAD and base); uv run --frozen python /tmp/opencode/scan.py; printf '{broken' exit-code probe; git checkout 7e60ae1b -- analysis/dataset.py then git checkout HEAD -- analysis/dataset.py (restored, worktree clean).

VERDICT: land - the diff implements exactly the asked validation, kills both base bugs on the grid, and every runnable test file of the touched tool passes; only an environmental chrome test could not run here.
