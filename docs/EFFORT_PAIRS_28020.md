# DeepSeek Flash effort pairs — issue #28020

## Outcome

Offline planning and validation are complete. **No model trial ran.** No paid API call, external publish, source-checkout mutation, or quota bypass occurred. No quality, speed, cost, or quota comparison is claimed.

Redo implementation on `lane/db-effort-pairs-1222-again-swarm`. The earlier attempt `f77f111e99d8f4a61d11571a7e5646c99c9eaae6` on `lane/db-effort-pairs-1222-swarm` was dropped; rejection reason: **`superseded-by:pr-132; successor pr-132 missing`**. This report and artifacts were redone and revalidated on the new branch.

Search before this redo found no older #28020, DeepSeek Flash effort-pair, or swarm-tuner implementation besides that dropped attempt. The existing DispatchBench agentic grader, cache conventions (`bench.run.cache_state`), content-addressed cache root `cache/effort_pairs`, and paired bootstrap are reused.

## Archived inputs and paired design

`bench/effort_pair_fixtures.json` archives ten synthetic, sanitized, ordinary repo briefs covering bug fixes, security redaction, deterministic caching, CSV serialization, pagination, text normalization, interval merging, front-matter parsing, HTTP query encoding, and configuration validation. They contain no customer data, private repository content, credentials, or host-specific instructions. Each includes starter code, a reference, and its tests. Every reference passes the existing `bench.agentic.run.hidden_pytest` grading path.

Each provider manifest contains 20 jobs: the same ten fixtures once in the low arm and once in the default arm. Randomized complete blocks use provider-specific recorded seeds, with exactly five low-first and five default-first pairs. Generation timeout is 900 s and grading timeout is 300 s for every job. Checkout and test hashes are paired and included in content-addressed `cache/effort_pairs` keys. A successful cache hit must be reused through `bench.run.cache_state`; infrastructure failures get at most one retry and prior attempts remain in the receipt.

The low arm adds only OpenCode `--variant low`. The default arm omits the variant. The display-only `--thinking` option is forbidden. Every receipt must report effective model, revision, speed, and thinking, plus request, session, checkout, and grade IDs. Missing or mismatched effective thinking is rejected as an ignored or unproven flag, not silently accepted. Analysis also rejects altered tests/timeouts, non-isolated or mutated source checkouts, missing cleanup, duplicate jobs, excess retries, and invalid usage or cost fields.

| provider lane | fixed requested model | revision | speed | local discovery |
|---|---|---|---|---|
| OpenCode Go Fast | `opencode-go/deepseek-v4p1-flash` | `1214` | `go-fast` | Blocked: `opencode models opencode-go` returned `Provider not found: opencode-go` |
| Fireworks Nexus Ultra Fast | `fireworks/accounts/fireworks/routers/deepseek-v4p1-flash-1214-ultrafast` | `1214` | `ultrafast` | Router ID listed by OpenCode 1.19.6; effective thinking support remains unverified |

The requested OpenCode model and matching revision are plan targets, not discovered effective settings. No effective settings or provider request/session IDs exist because no trial ran.

## Trial measurements

| provider | failures / retries | solved / tested | paired changes and 95% uncertainty | time | output tokens/s | total cost | quota |
|---|---|---|---|---|---|---|---|
| OpenCode Go Fast | not run | not measured | not measured | not measured | not measured | not measured | not measured |
| Fireworks Nexus Ultra Fast | not run | not measured | not measured | not measured | not measured | not measured | not measured |

No paid API calls were made. This is not a measured zero-cost trial: dollar cost and existing-plan quota remain unmeasured because there are no receipts. When receipts exist, `analysis.effort_pairs` reports both solved/tested counts, failure and retry totals, both/low-only/default-only/neither paired changes, 10,000-resample paired intervals for solved-rate and median-wall differences, total/median/p90 wall time, aggregate output tokens/s, complete-case dollar totals, and quota readings. Missing dollar values stay null rather than becoming zero.

Ten briefs per arm are a small pilot. Even a zero observed difference would not establish equal quality.

## Dispatcher blocker and next action

`command -v swarm-tuner` returned no executable. Therefore no plan-only trial command is emitted: swarm-tuner syntax, plan-capacity support, and effective-setting receipt support cannot be verified. OpenCode Go has the additional provider-configuration blocker above. Fireworks model discovery alone does not prove that low/default variants are honored.

Next action: provide swarm-tuner and its supported plan-only command schema, configure OpenCode Go, and require a dry-run/preflight that proves fixed model/revision/speed and effective `low` versus omitted-default thinking on existing plan capacity. Only then dispatch the committed manifests; do not substitute a paid API or bypass quota. Export receipts as JSONL and analyze offline with:

```bash
uv run --frozen python -m analysis.effort_pairs \
  --manifest docs/effort_pairs_28020/opencode-go-fast.manifest.json \
  --manifest docs/effort_pairs_28020/fireworks-nexus-ultra-fast.manifest.json \
  --rows opencode-go-fast=OPENCODE_RECEIPTS.jsonl \
  --rows fireworks-nexus-ultra-fast=FIREWORKS_RECEIPTS.jsonl
```

Those placeholders are an analysis invocation, not a trial command, and no receipt files currently exist.

## Offline evidence

Artifact SHA-256:

- fixture archive: `1252ba11f7e0bb7ca6e1968485f014bf6d35c44419fa0a0cb6e5f9300baaa315`
- OpenCode manifest: `8f610983fb22d897b875840b19d971bbbfa7e0e2ae17c36d0fd5db6417b4c7bc`
- Fireworks manifest: `12d0462646cc07ca72da5b849fcc44ee8e840f55123ca00e94f2edb82969aa99`

Validation performed:

```text
uv run --frozen pytest -q tests/test_effort_pairs.py tests/test_docs.py::test_plan_ledger_has_every_number_once_and_the_retroactive_entries
20 passed in 9.56s

uv run --frozen python -m bench.effort_pairs --check
ok: both committed manifests reproduce exactly

uv run --frozen python -m analysis.effort_pairs
both providers: not_run; no invented measurements

node docs/page/design-system/scripts/check-contrast.mjs
uv run --frozen python tools/check_contrast.py
uv run --frozen python -m analysis.audit
audit: 25 generated files compared, 22 template literals checked, 22 in 6 allowed categories
audit: OK, every committed number matches the data
```

`make audit` could not start because `make` is not installed; its contrast and Python audit commands were run directly instead. An initial direct `uv run --frozen pytest` collection failed because the new uv project did not put the repository root on pytest's import path. `pythonpath = ["."]` fixed that configuration, and the focused tests were rerun successfully. These were development failures, not trial failures or retries.
