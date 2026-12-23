# Review: deps-dispatchbench-1223 (lane/rv-deps-dispatchbench-1223-swarm)

Range 9ccc9b17ab..HEAD = one commit, c085d73a "sandbox result of deps-dispatchbench-1223", touching only uv.lock (3+/3-): pygments 2.21.0 -> 2.21.1 sdist+wheel url/hash/size/upload-time.

## Checks run
- Diff read: only the pygments entry in uv.lock changes; nothing else in the tree differs base..HEAD.
- Artifacts verified against PyPI (pygments 2.21.1 JSON): wheel sha256 25abec17..., size 1256096, url .../1e/69/7571ad.../pygments-2.21.1-py3-none-any.whl and sdist sha256 53c6f74d..., size 5025033 match the lock exactly; upload-times match; yanked=false; vulnerabilities empty.
- Pin preserved: pyproject dev pytest==9.0.3 and requirements.txt pytest==9.0.3 unchanged; lock keeps pytest 9.0.3, whose requires_dist is pygments>=2.7.2 (unbounded) so 2.21.1 is allowed.
- `uv lock --check`: lock consistent with pyproject (no changes needed).
- `uv lock --upgrade` rerun from base 9ccc9b17ab in a scratch worktree reproduces the committed uv.lock byte-for-byte (diff empty, "Updated pygments v2.21.0 -> v2.21.1" only) -> genuine refresh, no hand edits, no other package outdated even today, nothing missed.
- Tests: `uv run pytest -q tests` on HEAD (pygments 2.21.1, pytest 9.0.3): 559 passed. Base worktree detached at 9ccc9b17ab (pygments 2.21.0, pytest 9.0.3): 559 passed -> tests pass as on the base commit. Brief's `uv run pytest -n 2` is not runnable here: pytest-xdist is absent from the lock (`unrecognized arguments: -n`), so the serial equivalent per AGENTS.md was run.
- `uv run make audit`: contrast checks ok; "audit: OK, every committed number matches the data".
- main: local main == origin/main == 9ccc9b17ab == merge-base, uv.lock pygments 2.21.0; no pygments pin in pyproject.toml/requirements.txt or anywhere in repo code (grep empty); scanned every local and remote ref's uv.lock: no branch carries pygments 2.21.1 except lane/deps-dispatchbench-1223-swarm and lane/rv-deps-dispatchbench-1223-swarm (both tip at c085d73a) -> main does not already have this change another way.
- Merge safety: `git rev-list --count 9ccc9b17ab..main` = 0, main has nothing beyond the merge-base, so merging the lane only adds c085d73a; no main work would be removed or reverted, no conflicts expected.
- Upstream 2.21.1 changelog: ReDoS/infinite-loop hardening patch plus lexer fixes (ansiyellow color fix, Docker/YAML/Markdown MIME fixes); no breaking API for pytest's usage; suite green on both sides.
- Leaks/secrets: diff carries only public package hashes/URLs; nothing sensitive.

## Defects found
None: no wrong logic, no data loss (only the pygments entry replaced, all other packages byte-identical), no leaks.

VERDICT: land - lock-only pygments 2.21.0->2.21.1 refresh with hashes matching PyPI, byte-identical to `uv lock --upgrade` from base, pytest==9.0.3 pin kept, full suite 559/559 and make audit OK exactly as on the base commit.

Commands ran: git diff 9ccc9b17ab..HEAD; git show --stat c085d73a; git log main..HEAD; git rev-list --count 9ccc9b17ab..main; for-each-ref uv.lock scan over all refs; uv lock --check; uv run pytest -q tests (HEAD, 559 passed) and same at base worktree 9ccc9b17ab (559 passed); uv run make audit; uv lock --upgrade scratch rerun diffed against HEAD lock; PyPI JSON fetches for pygments 2.21.1 and pytest 9.0.3 hash verification.
