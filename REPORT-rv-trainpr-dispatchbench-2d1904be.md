# Independent review of 5531ad7e..2d1904be (trainpr-dispatchbench-16)

Reviewed branch `lane/rv-trainpr-dispatchbench-2d1904be-swarm` at `2d1904be` (plus fix `1e7d8738`), covering `lane/bugs-dispatchbench-5beb36-swarm` (`8545de05`, `a3136b2b`) and `lane/openpr-dispatchbench-1231-swarm` (`d9c83b6a`, `c3e8c7a0`, `74800fb9`). No report files were committed on either lane branch (note only).

Asked thing done: yes. Surrogates are replaced before hashing/grading; call fields are scrubbed before row write; rot13/hex/percent/whitespace-split encodings are redacted without swallowing context.
- Verified test on base: `uv run --frozen python -m pytest -q tests/test_grade_pipeline.py::test_main_replaces_lone_surrogates_before_hashing_and_grading` in `/tmp/basewt` fails (`UnicodeEncodeError` hashing `\ud800`), passes here. New test monkeypatches `grade_text`, so it does not itself cover `grade_text`'s cleaning.
- Verified a3136b2b on base vs here: grade_all.main with `BENCH_KEY` in env and `is_error` error `HTTP 500 echo ABSK-test-secret/key+123` writes the raw secret on base and `HTTP 500 echo [REDACTED]` here. No existing test directly asserts `error`-field scrubbing.
- d9c83b6a's added test `test_scrub_secrets_redacts_space_split_base64_echo_next_to_a_word` PASSES on base 5531ad7e; bug shown another way on base with variable-width wrapped base64 splits (e.g. `gateway QUJTSy10 ZXN0LXNlY3JldC9rZXkrMTIz end` leaks key on base, redacted after diff).
- c3e8c7a0 fixes real base over-redaction: base `scrub_secrets("gateway <space-split hex> end")` returns `[REDACTED]` swallowing context; new preserves `gateway`/`end`.

Defect found and fixed in `1e7d8738`: d9c83b6a enumerates all `O(n^2)` token spans in `_region_spans` and runs full `_chain_hits` per span, hanging on ordinary whitespace-separated text (160 words ~25s vs base ~3.7s; 1600 words >120s). Replaced all-pairs spans with direct whitespace-tolerant wrapped-value matching for b85/b64/urlsafe-b32/hex (including padding/case forms); base+variant grid produced identical output to `2d1904be` except the fixed timing, and 0 leaks/0 context loss on 160+ generated split cases. New tests cover single-layer wrapped encodings, not arbitrarily deep nested wrapped chains.

Tests run here (whole files): `uv run python -m pytest -q tests/test_run_scrub.py tests/test_grade_pipeline.py tests/test_security_env.py` -> 162 passed. Also ran `tests/test_run_scrub.py` and `tests/test_grade_pipeline.py` on base (new tests applied) to confirm failures. Full suite not run (host rule; no merge/push). Diff adds no address, host, user, or key file name.

VERDICT: land. One reason: both lane fixes work and the only real defect (quadratic wrapped-span scrub hang) is fixed in `1e7d8738` with behavior preserved on the grid. Commands run: git diff/log/show; uv run python -m pytest -q tests/test_run_scrub.py tests/test_grade_pipeline.py tests/test_security_env.py; base-worktree pytest/scripts above; grid/fuzz scripts; git commit.
