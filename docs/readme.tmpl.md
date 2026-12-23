# DispatchBench

Which model should a coding task go to?

[Live report](https://chimericlabs.xyz/dispatchbench/) · [Interactive report](results/report/page.html) · [Full report](docs/REPORT.md) · [Answers](results/solutions/README.md)

## What it measures

{{n_configs_function}} model-and-effort configs ran the function problems, all fresh Python problems.
{{n_configs_priced}} of them have a dollar price; the other {{n_configs_unpriced}} ran on a free tier, a subscription quota or a local machine.
The main run pre-registered {{n_configs}} of them on {{n_problems}} problems; the other {{n_configs_added}} were added later and are exploratory.
The set contains {{n_all_problems}} problems and {{n_tasks}} small repository tasks.
Function tasks ask for one answer and tell the model not to use tools; how that was enforced differs by lane.
Repository tasks use agent CLIs, with code execution and retries.

## The answer

| Route to | When | Main ladder passed | List $ per pass | Median seconds |
|---|---|---|---|---|
| sol61-high ⚡ | Default with Codex quota | {{ff_s61_k}} | ~{{ff_s61_upp}} | {{ff_s61_med}} |
| haiku-high | Cheapest config without misses | {{hh_k}} | {{hh_upp}} | {{hh_med}} |
| sonnet-medium | Fastest with no miss on any set | {{sonnet_medium_k}} | {{sonnet_medium_upp}} | {{sonnet_medium_med}} |

{{winner_pool}}
{{speed_faster_note}}
{{haiku_cache_short}} {{picks_noise_short}}

Main ladder: {{n_problems}} problems, each attempted {{repeats}} times per config.

Recorded spend, every call counted once: {{spend_short}} The [full report](docs/REPORT.md) splits it by run.

## How to read it

Function pass rate measures answers passing every hidden test. Repo-task counts use one rule, task complete: {{repo_legend}}.
Read each problem set separately.
Claude dollars use CLI-reported costs.
Codex dollars estimate tokens at list prices; subscriptions use quota.
⚡ marks fast mode at the same model and effort.
Problem labels show number, name, and rung.

The [interactive report](results/report/page.html) contains every config, uncertainty intervals, findings, and method.

{{cut_rule}} See [Calls not measured](docs/REPORT.md#calls-not-measured) for the affected counts and the original figures.
Lanes did not all run under the same conditions: see [Where conditions differed](docs/REPORT.md#where-conditions-differed).
The [full report](docs/REPORT.md) explains pipelines, additional experiments, and grading.
[PLAN.md](PLAN.md) records the original plan and deviations.
Later lanes: the [price and speed comparison](docs/PRICE_SPEED.md) covers Opus 5.5, Ergo, the five open-weights models on Bedrock and SubQ ([Ergo page](results/report/ergo.html)); the [SubQ probes](docs/SUBQ_PROBES.md) say what SubQ is good for.

## Setup and raw runs

[Setup](docs/SETUP.md) describes the models, tasks, grading and rerun commands.
[Raw run index](docs/RAW_RUNS.md) lists run rows and file hashes.
Browse [results/](results/), [cache/](cache/) and the [Answers](results/solutions/README.md).

## Reproduce

These commands rebuild committed data, without model calls or model credentials.
Use Python and Node.js (CI uses `Python 3.12` and `Node.js 20`). The full test
suite also needs Google Chrome at `/usr/bin/google-chrome` and the Node.js
`playwright` package for the [deep-link test](tests/deeplink_runtime.cjs).

```bash
git clone https://github.com/chimera-defi/dispatchbench.git
cd dispatchbench
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
npm install --no-save --package-lock=false playwright
python3 tools/price_speed.py > docs/PRICE_SPEED.md
make report
python3 tools/price_speed.py > docs/PRICE_SPEED.md
make audit
python3 -m pytest -q tests
python3 -m analysis.landcheck --base HEAD
```

## Data layout

| Path | Contents |
|---|---|
| `bench/problems/` | Problem statements, references, and planted bugs |
| `bench/agentic/` | Repository tasks, tests, and runner |
| `cache/` | Cached calls, completions, and verdicts |
| `results/*.jsonl` | Graded rows; [results/README.md](results/README.md) lists every file with its row count |
| `reruns/` | Dated reruns kept apart from the first rows |
| `results/*isolated*` | Selected clean-home repository reruns |
| `results/agentic_tests.json` | Retained transcript metrics |
| `results/prices.json` | Pricing inputs |
| `results/dataset.json` | Computed facts and tables |
| `results/manifest.json` | Input provenance |
| `analysis/` | Offline analysis, charts, rendering, and audits |
| `tools/` | One-off runners and checks for the later lanes |
| `docs/*.tmpl.md` | Editable report templates |
| `results/report/` | Generated charts and interactive page |

## Publishing

The live page is chimericlabs.xyz/dispatchbench/.
The site downloads `results/report/page.html` from `main` at each deploy.
It also redeploys daily, so a push to `main` goes live within a day.
To publish at once, run the site's deploy workflow:

```bash
gh workflow run pages.yml -R chimera-defi/chimericlabs-llc
```

## License

MIT; see [LICENSE](LICENSE).

## Cite

{{cite}}
Machine-readable metadata: [CITATION.cff](CITATION.cff).
