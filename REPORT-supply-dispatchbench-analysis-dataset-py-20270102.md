# REPORT: security pass on analysis/dataset.py (input validation)

## Finding
`analysis/dataset.py:_file_text` caught `OSError` from `read_regular` but not `UnicodeDecodeError`.
Because `read_regular` decodes UTF-8, any non-UTF-8 data file read through `dataset._jsonl_file` /
`dataset._file_json` / dataset fact loaders crashed with a raw `UnicodeDecodeError` traceback instead of
the clean `SystemExit` used for other malformed input. This is the same failure mode fixed in
`bench/grade_all.py` in the previous pass.

Reproduction (before fix): `dataset._jsonl_file` on a temp file containing `b"\xff\xfe\n"` raised
`UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 0`.

## Fix
`_file_text` now catches `(OSError, UnicodeDecodeError)` and raises
`SystemExit(f"dataset: cannot read {relpath}: {exc}")`, matching the module's other readers and
`analysis/summarize.py` / `analysis/configs.py`.

Commit: `990ed90e` (fix + one test). Branch: `lane/supply-dispatchbench-analysis-dataset-py-20270102-swarm`.

## Verification
Command run:
`uv run --frozen python -m pytest -q tests/test_data.py tests/test_jsonl_unicode_separators.py tests/test_output_symlinks.py`
Result: `72 passed`.

New test: `tests/test_data.py::test_dataset_readers_report_undecodable_files_cleanly` pins clean
`SystemExit` for `_jsonl_file` and `_file_json` on a non-UTF-8 file.

Not run: full suite (host policy). Not covered: malformed-but-UTF-8 JSON in `_file_json`
(JSONDecodeError/RecursionError still propagate), real results-file corruption, and other modules.
