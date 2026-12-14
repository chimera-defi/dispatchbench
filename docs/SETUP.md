# Benchmark setup

Rebuild the report from committed rows. Run models only when you want new measurements.
The [raw run index](RAW_RUNS.md) links the data in place and records hashes.
The [plan](../PLAN.md) records the original design and dated deviations.
The [full report](REPORT.md) gives findings and limitations.

## Models and lanes

The [manifest](../results/manifest.json) records model IDs, effort, CLI versions and harness flags.
The [config registry](../analysis/configs.py) separates the main ladder, exploratory runs, pilot and appendix arms.
These are recorded settings, not claims about current vendor offerings.

Every CLI or provider and model that has rows, built from the row files by `make report`:

<!-- generated:lanes begin (python3 -m analysis.docs_index; do not edit) -->
| CLI or provider | `cli` | Model ID | Efforts | Tracks | Configs | Rows |
|---|---|---|---|---|---|---:|
| Claude Code | `claude` | `claude-haiku-5-5` | low, medium, high | function, repo tasks, trim probe, pilot, appendix, probes | `haiku`, `haiku-high`, `haiku-low`, `haiku-medium` | 438 |
| Claude Code | `claude` | `claude-opus-5-5` | medium | function | `opus-medium` | 45 |
| Claude Code | `claude` | `claude-sonnet-5-5` | low, medium | function, repo tasks, pilot | `sonnet-low`, `sonnet-medium` | 127 |
| Claude Code, agent mode (pilot) | `claude-agent` | `claude-haiku-5-5` | low | pilot | `haiku-low-agent` | 10 |
| Claude Code, agent mode (pilot) | `claude-agent` | `claude-sonnet-5-5` | medium | pilot | `sonnet-medium-agent` | 9 |
| Codex CLI | `codex` | `gpt-5.6-luna` | low, high | function, appendix | `luna56-high`, `luna56-low` | 300 |
| Codex CLI | `codex` | `gpt-5.6-sol` | high | function, appendix | `sol56-high` | 150 |
| Codex CLI | `codex` | `gpt-5.6-terra` | low, high | function, trim probe, pilot | `terra/base`, `terra/mininst`, `terra/noctx`, `terra/nodoc`, `terra/nofeat`, `terra/noshell`, `terra56-high`, `terra56-low`, `terra56-low-prio` | 63 |
| Codex CLI | `codex` | `gpt-6-astra` | low, medium, high | function, repo tasks, pilot, appendix | `astra-high-fast`, `astra-low`, `astra-low-fast`, `astra-medium`, `astra-medium-fast` | 483 |
| Codex CLI | `codex` | `gpt-6-luna` | low, medium, high | function, repo tasks, trim probe, pilot, appendix | `luna-high`, `luna-high-prio`, `luna-low`, `luna-low-bare`, `luna-low-defa`, `luna-medium`, `luna/base`, `luna/mininst`, `luna/noctx`, `luna/nodoc`, `luna/nofeat`, `luna/noshell` | 788 |
| Codex CLI | `codex` | `gpt-6-sol` | low | pilot | `sol6-low-prio` | 9 |
| Codex CLI | `codex` | `gpt-6.1-sol` | low, medium, high, xhigh | function, repo tasks, pilot, appendix | `codex-low`, `codex-medium`, `sol61-high`, `sol61-high-fast`, `sol61-low-defa`, `sol61-low-prio`, `sol61-medium`, `sol61-xhigh` | 743 |
| Codex CLI | `codex` | `gpt-6.1-terra` | low, high | function, repo tasks | `terra61-high`, `terra61-high-fast`, `terra61-low`, `terra61-low-fast` | 645 |
| Codex CLI | `codex` | `gpt-6.2-astra` | high, xhigh, ultra | function | `astra62-high-fast`, `astra62-ultra-fast`, `astra62-xhigh-fast` | 163 |
| Codex CLI | `codex` | `gpt-6.2-sol` | high, xhigh, ultra | function | `sol62-high-fast`, `sol62-ultra-fast`, `sol62-xhigh-fast` | 225 |
| Codex CLI | `codex` | `gpt-6.3-astra` | low, medium, high, xhigh, ultra | function | `astra63-high`, `astra63-high-fast`, `astra63-high-timed`, `astra63-high-timed-fast`, `astra63-low-timed`, `astra63-medium`, `astra63-medium-fast`, `astra63-medium-timed`, `astra63-ultra-timed`, `astra63-xhigh-timed` | 270 |
| Codex CLI, lean harness (pilot) | `codex-lean` | `gpt-6.1-sol` | low | pilot | `codex-low-lean` | 9 |
| Codex CLI, bare harness (pilot) | `codex-bare` | `gpt-6.1-sol` | low | pilot | `codex-bare` | 9 |
| Grok CLI | `grok` | `grok-4.7` | low, medium, high | function, repo tasks | `grok47-high`, `grok47-low`, `grok47-medium` | 157 |
| Grok CLI | `grok` | `grok-4.7-build-fast` | low | function | `grok47fast-low` | 60 |
| Antigravity CLI | `agy` | `claude-opus-4-6-thinking` | default | function | `agy-opus46-default` | 6 |
| Antigravity CLI | `agy` | `claude-opus-5-5-medium` | medium | function | `agy-opus55-medium` | 12 |
| Antigravity CLI | `agy` | `claude-sonnet-4-6` | default | function | `agy-sonnet46-default` | 9 |
| Antigravity CLI | `agy` | `claude-sonnet-5-5` | default | function | `agy-sonnet55-default` | 12 |
| Antigravity CLI | `agy` | `gemini-3.8-flash-low` | low | function | `gemini38flash-low` | 60 |
| Antigravity CLI | `agy` | `gemini-4-argon-medium` | medium | function | `argon-medium` | 75 |
| Antigravity CLI | `agy` | `gemini-4-carbon-medium` | medium | function | `carbon-medium` | 12 |
| Antigravity CLI | `agy` | `gemini-4-hydrogen-high` | high | function | `hydrogen-high` | 60 |
| Antigravity CLI | `agy` | `gemini-4-hydrogen-low` | low | function | `hydrogen-low` | 60 |
| Antigravity CLI | `agy` | `gemini-4-hydrogen-medium` | medium | function | `hydrogen-medium` | 60 |
| Antigravity CLI | `agy` | `gemini-4-neon` | medium, high | function | `neon-high`, `neon-medium` | 126 |
| Antigravity CLI | `agy` | `gemini-4-neon-low` | low | function | `neon-low` | 75 |
| Antigravity CLI | `agy` | `gemini-pro-orchestrator-neon` | medium | function | `orch-neon-medium` | 12 |
| Antigravity CLI | `agy` | `gpt-oss-120b-medium` | medium | function | `agy-gptoss120b-medium` | 21 |
| Devin CLI | `devin` | `swe-1-6-slow` | default | function | `devin16slow-default` | 12 |
| Devin CLI | `devin` | `swe-2-flash-medium` | default | function | `devinflash-medium` | 60 |
| Amazon Bedrock API | `bedrock` | `deepseek.v3.2` | default | function | `deepseek-v32-default` | 15 |
| Amazon Bedrock API | `bedrock` | `mistral.mistral-large-3-675b-instruct` | default | function | `mistral-large3-default` | 15 |
| Amazon Bedrock API | `bedrock` | `moonshotai.kimi-k2.5` | default | function | `kimi-k25-default` | 15 |
| Amazon Bedrock API | `bedrock` | `openai.gpt-oss-120b-1:0` | default | function | `gptoss120b-default` | 15 |
| Amazon Bedrock API | `bedrock` | `qwen.qwen3-coder-480b-a35b-v1:0` | default | function | `qwen3coder-default` | 15 |
| Amazon Bedrock API | `bedrock` | `us.amazon.ergo-1.0` | default | function, probes, rerun | `ergo10-default` | 87 |
| SubQ API | `subq` | `subq-savant-1.4` | default | function, probes | `subq-savant14-default` | 20 |
| Hetzner inference gateway | `hetzner` | `Qwen/Qwen3.6-35B-A3B-FP8` | default | function | `hetzner-qwen36` | 12 |
| Hetzner inference gateway | `hetzner` | `Qwen/Qwen3.8-27B` | default | function | `hetzner-qwen38` | 12 |
| llama.cpp, local CPU | `llama.cpp` | `Inkling-2-Mini-IQ4_NL.gguf` | default, low, medium | function | `inkling2mini-default`, `inkling2mini-default24k`, `inkling2mini-low16k`, `inkling2mini-medium16k` | 26 |
| llama.cpp CUDA, Colab L4 | `llama.cpp-cuda` | `Inkling-2-Mini-IQ4_NL.gguf` | default | function, rerun | `inkling2mini-colab-l4`, `inkling2mini-colab-l4-64k` | 30 |

47 CLI-and-model pairs across 13 `cli` values, 5637 rows. Another 1990 rows record no `cli` or model (quality measurements, rescue arms, the pilot repo task, regrades, reviews) and are not in this table. Rows that an appendix file repeats from another are counted once. Efforts are the recorded `effort` field; `default` means the lane sent no effort setting.
<!-- generated:lanes end -->

The six pre-registered base configs are `haiku-low`, `haiku-medium`, `sonnet-medium`,
`luna-low`, `luna-medium` and `sol61-medium`.
Higher efforts, stripped harnesses, fast mode, repair pipelines and later models are separate exploratory comparisons.
The table above lists what ran; the [config registry](../analysis/configs.py) and the page's "Everything we tried" say how each config is grouped and ranked.
Each later lane has a dated entry in the [plan](../PLAN.md): deviations 19 to 42, and 47 to 51 for runs recorded after the fact.
Effort labels do not imply equal reasoning-token budgets across CLIs.
The `-fast` Codex configs use priority service at the same model and effort.
Grok's `grok-4.7-build-fast` is a distinct model ID.
Pilot `codex-*` names map to `gpt-6.1-sol`; see the registry for display aliases.

<!-- generated:cli begin (python3 -m analysis.docs_index; do not edit) -->
| `cli` | Versions or endpoint recorded in the rows | Models | Rows |
|---|---|---:|---:|
| `claude` | 2.1.293, 2.1.308, 2.1.325 | 3 | 610 |
| `claude-agent` | 2.1.308 | 2 | 19 |
| `codex` | 0.163.0, 0.164.0, 0.167.0, 0.177.1 | 11 | 3839 |
| `codex-lean` | 0.163.0 | 1 | 9 |
| `codex-bare` | 0.163.0 | 1 | 9 |
| `grok` | 1.0.70 | 2 | 217 |
| `agy` | 1.5.16, 1.5.17, 1.5.18, 1.5.21 | 14 | 600 |
| `devin` | 3000.11.228, 3000.14.30821 | 2 | 72 |
| `bedrock` | openai/v1/chat/completions | 6 | 162 |
| `subq` | openai/v1/chat/completions | 1 | 20 |
| `hetzner` | chat/completions-v1 | 2 | 24 |
| `llama.cpp` | b12600 | 1 | 26 |
| `llama.cpp-cuda` | b12600 | 1 | 30 |
<!-- generated:cli end -->

| CLI or provider | Track behavior |
|---|---|
| Claude Code (`claude`) | Function tools disabled; repo tools pinned to Bash, Read, Edit, Write, Glob, Grep |
| Codex CLI (`codex`) | Function read-only sandbox with a no-tools prompt; repo tasks use workspace-write |
| Grok CLI (`grok`) | Function tool allow/deny flags; repo tools enabled, web and subagents disabled |
| Antigravity CLI (`agy`) | Function track only, headless in an empty directory; reports tokens, no dollars; a repo-task runner exists but has no rows |
| Devin CLI (`devin`) | Function track only, run in an empty directory; tools not disabled and not logged; no token counts |
| Bedrock, SubQ and Hetzner | One chat completion per call with no tool definitions; function track only |
| llama.cpp (Inkling) | Local model, function track only; its own runner under `results/inkling/` |

Lanes did not all run under the same limits; the report's "Where conditions differed" table gives them per lane.

The [Codex-designed harness](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/codex_harness.py) is a separate appendix intervention.
It lets both families implement `solution.py`, run checks and revise within one session.
Its source records validation against Codex 0.163.0 and Claude 2.1.293.
Per-row `cli_version` fields remain the record of each actual call.

## Task sets

The [function problems](../bench/problems/) contain statements, signatures, references,
independent brute-force implementations, test generators and planted wrong answers.
Rungs express the author's prior about difficulty.

| Rung | Problem | What it tests |
|---|---|---|
| L1 | [p01 overlap_minutes](../bench/problems/p01_overlap_minutes.py) | Sweep line with half-open intervals |
| L1 | [p02 squash](../bench/problems/p02_squash.py) | Run-length encoding and escaping |
| L2 | [p03 ledger](../bench/problems/p03_ledger.py) | Freeze, undo and transfer rules |
| L2 | [p04 taller_within](../bench/problems/p04_taller_within.py) | Scalable bounded-window search |
| L3 | [p05 pass_route](../bench/problems/p05_pass_route.py) | Shortest paths with station-bought passes |
| L3 | [p06 calc](../bench/problems/p06_calc.py) | Parsing, precedence and integer arithmetic semantics |
| L4 | [p07 weighted_distance_sums](../bench/problems/p07_weighted_distance_sums.py) | Tree rerooting and deep trees |
| L4 | [p08 recur](../bench/problems/p08_recur.py) | Calendar recurrences, skip rules and weekday anchors |
| L5 | [p09 k_machine_schedule](../bench/problems/p09_k_machine_schedule.py) | Weighted interval scheduling on several machines |
| L5 | [p10 avoid_count](../bench/problems/p10_avoid_count.py) | Pattern avoidance at very large lengths |
| L6 | [p11 best_average](../bench/problems/p11_best_average.py) | Exact fractions and near ties |
| L6 | [p12 sheet](../bench/problems/p12_sheet.py) | Lazy spreadsheet evaluation, error order, cycles and deep chains |
| L7 | [p13 xor_ring](../bench/problems/p13_xor_ring.py) | Ring automata at very large step counts |
| L7 | [p14 bounce_board](../bench/problems/p14_bounce_board.py) | Exact expected turns, chained jumps and nontermination |
| L7 | [p15 paint_erase](../bench/problems/p15_paint_erase.py) | Large range paint/erase and adversarial update cost |

L1–L5 were the original ladder. Calibration passed every problem and triggered the planned L6 extension.
The main ladder is p01–p12, normally five attempts per config.
Warmup and calibration rows stay in the data but are excluded from main estimates.
The hard set is p13–p15 at L7. It was added after the report, uses selected configs,
and is reported separately. See deviations 5 and 16 in the plan.

The [pilot](../bench/pilot/README.md) used FizzBuzz, Course Schedule II, Candy,
Reconstruct Itinerary, Minimum Window Substring and Wildcard Matching.
They test basic branching, graph order, allocation, traversal, sliding windows and pattern matching.
All 205 function attempts passed. These familiar problems did not reveal failure points.
The pilot repo task added invoice discounts with builder/reviewer pipelines.
Its small sample and historical harness differ from the main run.

| Repo task | What it tests |
|---|---|
| [t1_discount](../bench/agentic/tasks/t1_discount/TASK.md) | Discount rounding and validation across money, store and CLI modules |
| [t2_cache_bugs](../bench/agentic/tasks/t2_cache_bugs/TASK.md) | TTL boundaries, LRU updates, expiration and statistics |
| [t3_config_refs](../bench/agentic/tasks/t3_config_refs/TASK.md) | Nested references, escaping, cycles and error attribution |
| [t4_retry_queue](../bench/agentic/tasks/t4_retry_queue/TASK.md) | Retry backoff, queue order, exception handling and counters |

Repo tasks normally use three attempts per config, visible tests and hidden tests.
The staged Grok function run covers p01–p06 with a stop rule, not the full ladder.
Its L1 uses five repeats; L2–L3 were shortened to two with existing extra repeats retained.
Grok repo tasks use two repeats. See deviations 21–22.

## Grading

[bench/grade.py](../bench/grade.py) compares function outputs against the reference on fixed,
seeded random and large cases. [bench/sandbox_exec.py](../bench/sandbox_exec.py) loads the
candidate in a separate isolated Python process and records outputs, errors and timings.
CPU and memory limits apply. Large-case limits scale with reference time.
Generation finishes before serial grading, so model-call concurrency does not compete with timed cases.
Only a complete pass counts. Wrong answers, timeouts, crashes, missing code and harness errors remain explicit outcomes.

`make selftest` checks reference/brute-force agreement and rejects planted wrong answers.
It makes no model calls. It is separate from the faster analysis tests.

[bench/agentic/run.py](../bench/agentic/run.py) gives the agent a throwaway task repo.
Hidden tests enter the grading process only after the agent exits.
See the [hidden tests](../bench/agentic/tasks/t1_discount/hidden/) and each task's sibling `hidden/` directory.
The runner checks visible and hidden outcomes, added tests and test tampering.
New runs retain candidate patches. Older verdict-only repo runs cannot be re-graded from their caches.
Hidden pytest imports candidate code; it is outside the function grader's resource sandbox.

The report uses pass@1 and hierarchical bootstrap intervals over problems, then repeats.
Perfect results use a lower bound based on the number of problems or tasks.
See the plan and report for the statistical definitions.

## Prices and accounting

[results/prices.json](../results/prices.json) stores USD per million tokens, source URLs and verification dates.
Each entry carries its own source and read date: the first were read on 2026-10-22, the latest on 2026-12-03.
Codex entries come from OpenAI's developer pricing page and per-model pages; the Bedrock and SubQ entries name their own pages.
The Bedrock and SubQ runners price each call from the same figures in [bench/run.py](../bench/run.py) (`BEDROCK_PRICE`, `SUBQ_PRICE`).
Plan prices and quota readings for the subscription lanes are in [tools/price_speed.py](../tools/price_speed.py) and [docs/PRICE_SPEED.md](PRICE_SPEED.md).
These are historical benchmark inputs.

| Provider | Cost in this benchmark |
|---|---|
| Claude | CLI-reported `total_cost_usd` |
| Codex | Uncached input, cached input and output tokens at the recorded list prices; an estimate |
| Codex fast mode | 2× the applicable model rates at the same effort |
| Grok | CLI-reported `total_cost_usd` |
| Bedrock, SubQ | Input and output tokens at the recorded list prices; stored per row |
| Antigravity CLI, Devin, Hetzner | No dollars recorded: subscription quota or a free tier |
| Inkling (local, Colab) | Estimated from box-hours or compute units; not a list price |

Codex subscription calls consume quota. List-price estimates are not invoices.
Claude spend is tracked separately from Codex estimates.
The pilot's old 1.5× priority estimate is repriced at 2× by analysis.

## Host and cache behavior

The standard runners use fresh working directories and ignore user/project settings.
Historical Codex runs still loaded user instruction text despite those flags.
This affected token floors and repo-task behavior; deviations 1–3, 9 and 12 document it.
[bench/isolated.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/isolated.py) reruns selected cells with a fresh Codex home,
using [bench/codex_env.py](../bench/codex_env.py) for the isolated environment.
Historical rows remain separate. See the report for the retained function comparison and clean-home repo reruns.

[bench/codex_harness.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/codex_harness.py) adds a separate Bubblewrap filesystem allowlist,
a synthetic HOME and read-only authentication mounts. It hides host instructions and prior answers.
It needs Linux, Bubblewrap/user namespaces and the chosen CLIs.
Its code-execution intervention differs from the original function track.
Shell network access is not technically blocked; the prompt prohibits external lookups.

Successful calls are cached by keys covering configuration, model, effort, CLI version,
harness flags, prompt, problem and repeat. Repo-task keys also cover task trees.
Rerunning the same successful keys reuses the cache with no new model charge.
New keys and retries after infrastructure errors can make paid calls.
The plan records inputs pinned by source hash instead of included in keys, and the trim probe's remaining omissions.

The main commands use `--lanes 4`: at most four calls in flight, sequential within each lane.
CLI wall time includes startup and network latency.
Some exploratory runs used one lane at another time of day.

### Retired callers: Grok, Devin, Hetzner

The function-track callers for these three lanes are no longer in `bench/run.py`, and the Grok repo-task caller is no longer in `bench/agentic/run.py`.
Commit `216aba0` ("Stage 2: drop the retired Grok, Devin and Hetzner callers") removed them; the runner refuses those lanes and points at its parent.
Read them with full history (a shallow clone does not have the commit):

```bash
git fetch --unshallow        # only if the clone is shallow
git show 216aba0^:bench/run.py           # call_grok, call_devin, call_hetzner
git show 216aba0^:bench/agentic/run.py   # run_grok
```

What that source shows, checked against it on 2026-12-05:

| Lane | Call | Limit | Tools |
|---|---|---|---|
| Grok function | `grok -p PROMPT -m MODEL --reasoning-effort EFFORT` plus `GROK_FLAGS` (still in `bench/run.py`) | 1,200 s | Denied by flag; `--max-turns 1` |
| Grok repo tasks | the same call with `--cwd WORKDIR` and the repo-task flags | 1,500 s | Enabled; web and subagents off |
| Devin | `devin --model MODEL --permission-mode auto -p PROMPT`, run in an empty directory | 1,200 s | Not disabled, not logged; no token counts |
| Hetzner | one streamed chat completion: `model`, one user message, `stream`, `stream_options`; no `max_tokens`, no tool definitions | 1,800 s for the whole stream | None offered |

`tests/test_data.py` compares the limits and the Hetzner request keys with that commit when the history is present.
The report's per-lane conditions table (docs/REPORT.md, "Where conditions differed") uses the same values.

## Rerun commands

Use Python 3.12.3 and the pinned dependencies in [requirements.txt](../requirements.txt).
Offline reporting needs no model CLI or model credentials.
Run these from the repository root:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
make report
python3 -m analysis.raw_runs --check
python3 -m pytest -q tests
python3 -m analysis.audit
python3 -m analysis.landcheck --base main
```

`make report` rebuilds derived results, charts, the README, report, page and raw run index.
It does not regenerate historical grades. `python3 -m analysis.raw_runs` updates just the index.
The [Makefile](../Makefile) is the command reference.

| Command | Effect | New model cost? |
|---|---|---|
| `make report` / `make audit` | Rebuild / verify offline analysis, including the generated tables in this file and in results/README.md | No |
| `make selftest` | Validate reference checkers and planted bugs; about 12 minutes | No |
| `make grade` | Grade/export cached completions and repo verdicts; refuses to change an existing row. For new configs, `python3 -m bench.grade_all --configs NAME --output results/NEW.jsonl` | No |
| `make run` | Main function configs, five repeats, four lanes | Yes, for uncached calls |
| `make hard` | Selected L7 configs, five repeats, four lanes | Yes, for uncached calls |
| `make agentic` | Repo tasks, three repeats, four lanes | Yes, for uncached calls |

For example, `make run RUN_CONFIGS=haiku-low,luna-low` narrows the configs.
`HARD_CONFIGS` and `AGENT_CONFIGS` override the other tracks.
Model runs require the corresponding authenticated CLI; executable overrides are `CLAUDE_BIN`, `CODEX_BIN`, `GROK_BIN`, `DEVIN_BIN`, `AGY_BIN`.
The Bedrock and SubQ lanes stop at `BEDROCK_BUDGET_USD` and `SUBQ_BUDGET_USD`.
Budget and quota stop behavior is documented in the plan and runner.

## Known limits

- Small samples give wide intervals. Rung order is a prior, and the breaking point is unstable.
- All 84 original repo runs passed hidden tests; 83 passed visible tests. In [the results](../results/2026-10-22b-agentic.jsonl), `luna-low` on `t2_cache_bugs`, repeat 2, has `visible_pass: false`. They separate cost and latency, not capability.
- Timings come from one shared host and include CLI/network overhead. They are not API time-to-first-token.
- The original function track asks for one answer without tools. Codex cannot disable its tools fully; read-only mode and the prompt constrain it.
- Sandbox policies differ between CLIs. The separate Codex-designed appendix allows checks and revisions.
- Subscription quota, list-price proxies and provider prompt caching make cost comparisons conditional.
- L7, added models, full-ladder high effort and repair arms are exploratory. They do not revise pre-registered hypotheses.
- Pilot and original appendix B1–E rows lack full call provenance for re-grading. Arms F and G retain caches.
- Quality metrics describe text and selected generated inputs. Growth slopes and memory measures have the limits recorded in deviation 17.
- Hosted models and CLI behavior change. Later runs can differ even with the same task files.
