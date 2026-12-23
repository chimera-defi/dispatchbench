# DispatchBench

Which model should a coding task go to?

[Live report](https://chimericlabs.xyz/dispatchbench/) · [Interactive report](results/report/page.html) · [Full report](docs/REPORT.md) · [Answers](results/solutions/README.md)

## What it measures

78 model-and-effort configs ran the function problems, all fresh Python problems.
53 of them have a dollar price; the other 25 ran on a free tier, a subscription quota or a local machine.
The main run pre-registered 6 of them on 12 problems; the other 72 were added later and are exploratory.
The set contains 15 problems and 4 small repository tasks.
Function tasks ask for one answer and tell the model not to use tools; how that was enforced differs by lane.
Repository tasks use agent CLIs, with code execution and retries.

## The answer

| Route to | When | Main ladder passed | List $ per pass | Median seconds |
|---|---|---|---|---|
| sol61-high ⚡ | Default with Codex quota | 60/60 | ~$0.036 | 17.4 |
| haiku-high | Cheapest config without misses | 60/60 | $0.0028 | 14.7 |
| sonnet-medium | Fastest with no miss on any set | 60/60 | $0.012 | 10.1 |

The picks come from the 10 configs that ran all three sets: main ladder, L7 and repo tasks (the original run or a later one). Five of them never missed: sonnet-medium, haiku-high, sol61-high, astra-medium and sol61-high ⚡. Default is the fastest Codex config of those, Budget the cheapest config, Speed the fastest config.
Quicker on the main ladder, but not picks: terra61-low ⚡ (6.0 s, 1 L7 miss); astra63-medium ⚡ (9.2 s, no repo-task run); astra-medium ⚡ (9.9 s, no repo-task run).
haiku-high's price includes a cold prompt cache on every call; warm, about $0.0021 per pass. The budget pick leads haiku-medium by 1 call in 60 and haiku-low by 3: within noise.

Main ladder: 12 problems, each attempted 5 times per config.

Recorded spend, every call counted once: Claude $5.99, Codex $174.03, Grok $28.16, Bedrock $5.08, SubQ $0.18. Claude and Grok are CLI-reported; Codex, Bedrock and SubQ are tokens at list price, and Codex ran on a subscription. agy, Devin and Hetzner ran on plan quota or a free tier and record no dollars; Inkling ran on local and Colab hardware. The [full report](docs/REPORT.md) splits it by run.

## How to read it

Function pass rate measures answers passing every hidden test. Repo-task counts use one rule, task complete: complete = hidden and the run's own visible suite both green; hidden = our hidden suite only.
Read each problem set separately.
Claude dollars use CLI-reported costs.
Codex dollars estimate tokens at list prices; subscriptions use quota.
⚡ marks fast mode at the same model and effort.
Problem labels show number, name, and rung.

The [interactive report](results/report/page.html) contains every config, uncertainty intervals, findings, and method.

Output-cap and harness wall-limit stops are not measured, not losses, in every lane. Pass rates and cost per pass use finished calls for these lanes, and each rate shows how many calls were cut and on which problems. The cut calls are mostly the hardest cells: 27 of 30 are on rungs L5–L7 (p09–p15); the other 3 are on p06 (L3). So a finished-call rate is not like-for-like with a lane that finished every problem, and a finished-call price leaves out the dearest calls. Latency and total spend still include every graded call. See [Calls not measured](docs/REPORT.md#calls-not-measured) for the affected counts and the original figures.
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

Cite as: DispatchBench (2026), github.com/chimera-defi/dispatchbench.
Machine-readable metadata: [CITATION.cff](CITATION.cff).
