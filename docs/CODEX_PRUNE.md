# codex-prune arm runners (run 2026-10-22, recovered 2026-12-15)

The runners for rescue arms B to E were recovered from an archive of the `codex-prune` session folder
(`codex-prune-20261022-results.tgz`, SHA-256
`87bc347ede87be8439fc16ac410f20efc9ea56f8bcbaca3c9f2b2ad1660e6529`, kept outside the repo) and are in
[`tools/codex_prune/`](../tools/codex_prune/).

The arms' graded rows were already committed in
[`results/appendix/luna_rescue.jsonl`](../results/appendix/luna_rescue.jsonl) and reported in Appendix A
of [REPORT.md](REPORT.md) (`analysis/luna_rescue.py`, `PLAN.md` deviation 18). No row was added or changed.

| Arm | Config in `luna_rescue.jsonl` | Rows | Passed | $ per pass | Median s | Mean in tok | Mean reasoning tok | Mean out tok | Total $ |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | (baseline recomputation only) | 0 | — | — | — | — | — | — | — |
| B1 | `luna-low-noshell-B1` | 35 | 25/35 | 0.000973 | 8.6 | 6,217 | 6.7 | 787 | 0.024330 |
| B2 | `luna-low-noshell-B2` | 35 | 19/35 | 0.001163 | 8.9 | 6,217 | 0.0 | 777 | 0.022096 |
| C | `luna-low-selftest` | 35 | 29/35 | 0.003644 | 21.9 | 81,011 | 28.8 | 2,632 | 0.105679 |
| D | `luna-medium-bare` | 35 | 21/35 | 0.001199 | 8.4 | 6,196 | 5.8 | 684 | 0.025179 |
| D | `luna-high-bare` | 35 | 31/35 | 0.001050 | 13.2 | 6,196 | 522.3 | 1,188 | 0.032543 |
| E | `luna-low+haiku-low-repair` | 35 | 35/35 | 0.003481 | 27.4 | 20,299 | 3,277.2 | 4,987 | 0.121837 |
| — | `luna-low` baseline | 35 | 21/35 | 0.001287 | 8.5 | 14,740 | 0.0 | — | — |

`$ per pass` and `Total $` use `gpt-6-luna` list prices from `results/prices.json`; arm E adds the
Haiku CLI-reported `total_cost_usd`. The baseline is the main-run `luna-low` rows on the same seven
problems and repeats from `results/2026-10-22b-function.jsonl`. Arm A was that baseline recomputed
and produced no rows. The rescue set is p03, p04, p08, p09, p10, p11 and p12, five repeats per problem
(35 calls per config).

## What each arm ran

These are the original runners, kept as a record; they are not maintained against the current
`bench/`, and running one makes paid model calls (C, D and E start on import). Raw completions were
not in the archive, so the rows still cannot be re-graded. B and D import `bench/trim_probe.py`, which
has since been removed; it is at commit
[b9fc17b](https://github.com/chimera-defi/dispatchbench/tree/b9fc17b/bench).

- **B-think** (`arm_run.py`): `luna-low` with the stripped "noshell"
  harness and 2 calls in flight. B1 appends: "Before writing code, list the edge cases and trace both
  examples by hand; then give the final code." B2 adds `-c model_reasoning_summary=detailed`.
- **C-selftest** (`arm_c.py`): `luna-low` with shell on
  (`workspace-write` flags) and a prompt telling it to write `solution.py`, test its code in Python
  against the examples plus 3 invented edge cases, fix failures and reply with only the final code.
  `arm_c.py` is recovered with its original host scratchpad path replaced by
  `ARM_C_SCRATCH`/`tempfile.gettempdir()`; no other logic changed.
- **D-effort-bare** (`arm_run.py`): `luna-medium` and `luna-high` with
  the stripped "noshell" harness (`trim_probe.flags("noshell")`), 2 calls in flight.
- **E-haikurepair** (`arm_e.py`): the cached `luna-low` answer is reviewed by
  `claude-haiku-5-5` at low effort (`claude -p ... --tools ""`), with the prompt in `arm_e.py`:
  show the statement, signature and candidate code, then "Review this solution for bugs against the
  statement; reply with only the corrected (or unchanged) full code in one python block." The script caps
  Haiku spend at $1.50; the cap was not reached. This is the original arm E prompt, which differs
  from the reconstruction later used in arm G.

## Reconciliation

The archive's per-arm JSONL files were matched to `results/appendix/luna_rescue.jsonl` on
`(config, problem, repeat)`: all 210 rows are there. Shared fields are equal except the `arm` label
(shortened to `B`, `C`, `D`, `E`) and arm E's `wall_s` (rounded to two decimals). The committed file
drops the archive's `error`, `stderr` and `is_error` fields; every `error` is null, and B2's `stderr`
holds only the CLI notice `Reading additional input from stdin...`. The archive's JSONL files, logs and
per-arm summary scripts are not committed.
