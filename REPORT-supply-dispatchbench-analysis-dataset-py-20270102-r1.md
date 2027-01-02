# Review: b83a049a fix(dataset): raise KeyError from get and report undecodable files cleanly (branch lane/supply-dispatchbench-analysis-dataset-py-20270102-r1-swarm)

Author model DeepSeek V4.1 Flash (Co-Authored-By trailer); this review is by a different model (PrimeIntellect/INTELLECT-4-free).

## Was the asked thing done?
Yes, within what the commit claims: `analysis/dataset.py` `get()` now raises `KeyError((source, config, set_))` on a miss (docstring promised KeyError; base raised bare `StopIteration` from `next()`), and `_file_text()` reports undecodable files as a clean `SystemExit: dataset: cannot read <rel>: <exc>` instead of a `UnicodeDecodeError` traceback. Both halves are covered by the new test `tests/test_data.py::test_dataset_jsonl_reports_undecodable_file_and_get_raises_keyerror`.

Bug shown on base code (worktree at b83a049a^ = b0c04509, new test file checked out from b83a049a):
- `uv run --frozen python -m pytest tests/test_data.py -q -p no:cacheprovider` there: `FAILED tests/test_data.py::test_dataset_jsonl_reports_undecodable_file_and_get_raises_keyerror` with `UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte` — the unclean traceback the fix removes. The test fails on base, so the bug is shown by the test itself; no drop-for-no-bug case.
- Base `get` another way: `uv run --frozen python -c "...dataset.get({'rows':[]},'missing','main ladder')"` on base prints `StopIteration StopIteration()` (docstring: KeyError). Fixed code prints `KeyError: KeyError(('main', 'missing', 'main ladder'))`.
- Bonus latent bug the fix removes: base `StopIteration` from `get` inside `map(ladder, picks)` (analysis/page.py:1180) would hit PEP 479 and become `RuntimeError`; `KeyError` propagates cleanly. No caller catches `StopIteration` from `get` (repo-wide grep: none) and none catches `KeyError` around it except an unrelated bench cli.py, so the error-type change is safe.

Changed behaviour on the broken case, fixed code (command: `uv run --frozen python` snippet calling `dataset._jsonl_file(tmp undecodable rows.jsonl)` and `dataset.get({'rows':[]},'missing','main ladder')`):
- `SystemExit: dataset: cannot read ../tmp…/rows.jsonl: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte`
- `KeyError: KeyError(('main', 'missing', 'main ladder'))` — clean, names the file / the missing key.

## Tests run whole (no -k, no single-test filter)
- `uv run --frozen python -m pytest tests/test_data.py -q -p no:cacheprovider` (the tool's own test file): 58 passed, 3 failed — `test_cached_dataset_current_and_keys_unique`, `test_audit_reports_malformed_allow_regex_cleanly`, `test_audit_reports_deeply_nested_manifest_cleanly`, all `SystemExit('bubblewrap (bwrap) is required…')`: environment (no bwrap on this host), pre-existing — the identical three fail on base b0c04509 with the same bwrap cause, untouched by the diff. Files I could not run: none because of the commit; these three are env-blocked here.
- `uv run --frozen python -m pytest tests/test_jsonl_unicode_separators.py tests/test_page_edges.py -q -p no:cacheprovider`: 7 passed (covers `dataset._jsonl_file`, the changed code path).
- `uv run --frozen python -m pytest tests/test_runtime.py -q -p no:cacheprovider`: 12 passed, 1 failed `test_deep_links_in_chrome` — `Error: Chrome executable not found`, environment; pre-existing, unrelated to the diff (diff touches only analysis/dataset.py + tests/test_data.py).

## PASS claims and what each test does NOT cover
- Clean undecodable-file report: `test_dataset_jsonl_reports_undecodable_file_and_get_raises_keyerror` (SystemExit match `dataset: cannot read .*rows\.jsonl`). Does NOT cover: other read paths in dataset.py — but lines 2408/2684 already catch `ValueError` (UnicodeDecodeError's base) and summarize/rawindex already decode cleanly; `_file_text` was the only leak (grep of read_regular/open in analysis/dataset.py: lines 58, 2408, 2684).
- `get` raises KeyError: same test's second block. Does NOT cover: the message tuple contents (only `pytest.raises(KeyError)`), duplicate-row precedence (first match, unchanged from base), or `source` default.
- Repo-wide pattern check: other modules catch `(OSError, UnicodeDecodeError)`; this diff catches `UnicodeError` (broader). Harmless — `read_regular(..., encoding="utf-8")` can only raise UnicodeDecodeError on decode; the broader catch adds no behavior change on these paths. Not a defect; noted as style only (skipped per brief).

## Other review points
- Diff adds no address, host, user or key file name to code; no secrets. Only the Co-Authored-By trailer naming the author model.
- `main` (b0c04509) is exactly the commit's parent and does NOT already have this change (`git diff main b83a049a -- analysis/dataset.py` shows the same two hunks as the commit). Merging this branch adds the change; it removes or reverts nothing already on main (main == parent, change purely additive on the branch).
- The diff changes no check/limit/validator grid semantics: `get` is a row lookup; old vs new differ only in the miss exception type (StopIteration → KeyError), and no code path catches either around it.
- `vs()` (analysis/dataset.py:377) still uses bare `next(...)`, same latent pattern — outside this commit's claim ("raise KeyError from get"), left alone per review-only scope.

No real defects found (wrong logic, data loss, leaks: none). Verdict: land.
