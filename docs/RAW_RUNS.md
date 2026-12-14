# Raw run index

Each Run rows entry is one JSONL file. `Rows` = non-empty lines, including malformed JSON and non-object values.
Files stay at their committed paths. Verify a file from the repo root with `sha256sum <path>`.
For a folder, hash each included file. Use paths relative to that folder, without a leading `./`.
The aggregate is SHA-256 over lexically sorted lines of `<sha256>  <relpath>\n`, encoded as UTF-8.
The walker skips root `.gitignore` entries and `__pycache__`; it includes untracked files.
Run this one-line shell command from the repo root (change `d` for another folder):

```bash
d=cache/calls; python3 -c 'from analysis.raw_runs import published_files, ROOT; import sys; d=ROOT/sys.argv[1]; print("\n".join(p.relative_to(d).as_posix() for p in published_files(d)))' "$d" | (cd "$d" && while IFS= read -r f; do [ -z "$f" ] || sha256sum "$f"; done) | LC_ALL=C sort | sha256sum
```

## Run rows

Run is the path relative to `results/`, without `.jsonl`. Date uses the filename first, then the earliest recorded timestamp or date; `-` means no timestamp recorded. Lanes name CLI families.
Blank lines, malformed JSON and non-object values are skipped when deriving dates and lanes.

| Run | Date | Lane(s) | Rows | SHA-256 | Link |
|---|---|---|---:|---|---|
| 2026-10-22-pilot-agentic | 2026-10-22 | claude, codex | 6 | `6a3ac4547055ec56a028acb1658758ff2b159d603226d69f4ae6d87a8545a345` | [results/2026-10-22-pilot-agentic.jsonl](../results/2026-10-22-pilot-agentic.jsonl) |
| 2026-10-22-pilot | 2026-10-22 | claude, codex | 205 | `ac4cc8e36810a16188a0a45fe4b48eca10a8f9ea0974070266f16e4047971f69` | [results/2026-10-22-pilot.jsonl](../results/2026-10-22-pilot.jsonl) |
| 2026-10-22b-agentic | 2026-10-22 | claude, codex | 84 | `28ab7a1e9e70733db8e0ffe984cc1867c0303894cac07e55c56b0370086692ce` | [results/2026-10-22b-agentic.jsonl](../results/2026-10-22b-agentic.jsonl) |
| 2026-10-22b-function | 2026-10-22 | claude, codex | 1261 | `b547b04a39fbdfcd02b102ce40647a21c20dd8006ea4fb5fb06f5b83fe981772` | [results/2026-10-22b-function.jsonl](../results/2026-10-22b-function.jsonl) |
| 2026-10-22b-trim | 2026-10-22 | claude, codex | 69 | `b0fc58681b9f9ccaf74cea7f87f3aa062f493e5918afab1e46cb48eb03573afb` | [results/2026-10-22b-trim.jsonl](../results/2026-10-22b-trim.jsonl) |
| 2026-10-25-isolated-agentic | 2026-10-25 | codex | 48 | `fef78227c24bfb1b15b0ebda7b00d8337927ac2f77ff017dbba98f3f58fd3b5b` | [results/2026-10-25-isolated-agentic.jsonl](../results/2026-10-25-isolated-agentic.jsonl) |
| 2026-10-26-grok-function | 2026-10-26 | grok | 87 | `d8dffdbdc71eed6ee79592ef158a59eb67c73f877e289901aa513601b47783b9` | [results/2026-10-26-grok-function.jsonl](../results/2026-10-26-grok-function.jsonl) |
| 2026-10-27-grok-agentic | 2026-10-27 | grok | 16 | `7aae8f0d5064925573e70b76e0794c91fbffbd56b138006ebb23cc09a7456ed8` | [results/2026-10-27-grok-agentic.jsonl](../results/2026-10-27-grok-agentic.jsonl) |
| 2026-10-28-devin-function | 2026-10-28 | devin | 12 | `86470b9ea1726bf7b0c750172a4688536b99d67ba9367a392be8efa489fc90ca` | [results/2026-10-28-devin-function.jsonl](../results/2026-10-28-devin-function.jsonl) |
| 2026-10-28-grok-spectrum-function | 2026-10-28 | grok | 114 | `57aa2c9f2db6f95d280ea6930182ee87bae1f5bfb519c7d1d259b0b2dde9e965` | [results/2026-10-28-grok-spectrum-function.jsonl](../results/2026-10-28-grok-spectrum-function.jsonl) |
| 2026-10-28-t1-hidden-v2-regrade | 2026-10-28 | claude, codex, grok | 37 | `4b07e11bddb5972ff2ec89f0d27cd777c7032ac238640553c99e0e17ec208631` | [results/2026-10-28-t1-hidden-v2-regrade.jsonl](../results/2026-10-28-t1-hidden-v2-regrade.jsonl) |
| 2026-10-28-terra-function | 2026-10-28 | codex | 144 | `99900e6c2ee5f7aceced99fa18e052c23a86f280c9116528ba78d947a52f010a` | [results/2026-10-28-terra-function.jsonl](../results/2026-10-28-terra-function.jsonl) |
| 2026-11-01-hetzner-function | 2026-11-01 | hetzner | 24 | `231925ef239ae51a98856c11cc2200e57d3bf1fcf346853775aa09f614de9a1a` | [results/2026-11-01-hetzner-function.jsonl](../results/2026-11-01-hetzner-function.jsonl) |
| 2026-11-02-terra-followup-function | 2026-11-02 | codex | 90 | `7b8e45d8635afbb7ad4ee2cb5c016d055992bee5511d2169c0a7d763e5c6cf79` | [results/2026-11-02-terra-followup-function.jsonl](../results/2026-11-02-terra-followup-function.jsonl) |
| 2026-11-02-terra-followup-repo | 2026-11-02 | codex | 40 | `ca0ea05e9453693e7cddf01f4a520324711edfb221a4b3f4c1f7331989742133` | [results/2026-11-02-terra-followup-repo.jsonl](../results/2026-11-02-terra-followup-repo.jsonl) |
| 2026-11-02-terra-l7-fast-function | 2026-11-02 | codex | 15 | `97f5737568104dab3252736749a4167c5f4803bb28cef0b5792a48c4729eb041` | [results/2026-11-02-terra-l7-fast-function.jsonl](../results/2026-11-02-terra-l7-fast-function.jsonl) |
| 2026-11-02-terra-noise-function | 2026-11-02 | codex | 240 | `2df1ee779e47f4c92ffb544f32eee22d3217d7c6d718290168b7ef93dea87494` | [results/2026-11-02-terra-noise-function.jsonl](../results/2026-11-02-terra-noise-function.jsonl) |
| 2026-11-02-terra-priority-function | 2026-11-02 | codex | 120 | `26b34e699143a46c1896037c2c1c1c2f5ecada15bbafa4c978add063969161cf` | [results/2026-11-02-terra-priority-function.jsonl](../results/2026-11-02-terra-priority-function.jsonl) |
| 2026-11-02-terra-priority-repo | 2026-11-02 | codex | 60 | `d2b14b09f7a9185a3d5e4924339dc3932f06c7b29a3b442e918b5f1ab91cdae0` | [results/2026-11-02-terra-priority-repo.jsonl](../results/2026-11-02-terra-priority-repo.jsonl) |
| 2026-11-22-inkling-function | 2026-11-22 | llama.cpp | 15 | `9c085f1ada25efd5c36c1df590336dcbdeaed02d88e72789fe8ca2cad2f114dc` | [results/2026-11-22-inkling-function.jsonl](../results/2026-11-22-inkling-function.jsonl) |
| 2026-11-22-inkling-retry-function | 2026-11-22 | llama.cpp | 11 | `24f8586e38e09087e5124cbfba28c438aa0c22f63b7e063d450b0c340238e3c1` | [results/2026-11-22-inkling-retry-function.jsonl](../results/2026-11-22-inkling-retry-function.jsonl) |
| 2026-11-25-agy-function | 2026-11-25 | agy | 355 | `1a18602c7a982f64b064c7e2f046efc1eef4892f93f7e5856f73773d990933cc` | [results/2026-11-25-agy-function.jsonl](../results/2026-11-25-agy-function.jsonl) |
| 2026-11-25-devin-flash-function | 2026-11-25 | devin | 60 | `13e006857da94f5cfaeb33bf23733deaa839f5dbd2016c91715978b821abfbc1` | [results/2026-11-25-devin-flash-function.jsonl](../results/2026-11-25-devin-flash-function.jsonl) |
| 2026-11-25-inkling-colab-l4-function | 2026-11-25 | llama.cpp | 15 | `a9a86fbfc0ff38f5e8141b4ba31ad05e26fb819eb988ed281763a1e6b5d5354c` | [results/2026-11-25-inkling-colab-l4-function.jsonl](../results/2026-11-25-inkling-colab-l4-function.jsonl) |
| 2026-11-26-agy-hard-function | 2026-11-26 | agy | 19 | `f2ab15a62e8c95e77030c0881f23994b0a66142627e3079528d2628a2d379144` | [results/2026-11-26-agy-hard-function.jsonl](../results/2026-11-26-agy-hard-function.jsonl) |
| 2026-11-26-gemini-r3-function | 2026-11-26 | agy | 113 | `40a38aaba3323f671f179cebf567047f63a66f10f6ea49846a3d1e3ff78b37c8` | [results/2026-11-26-gemini-r3-function.jsonl](../results/2026-11-26-gemini-r3-function.jsonl) |
| 2026-11-26-neon-function | 2026-11-26 | agy | 72 | `4fcfe42a6c32aded6e2489efde3098a73cd0edfd343267631e397d6f5be35d99` | [results/2026-11-26-neon-function.jsonl](../results/2026-11-26-neon-function.jsonl) |
| 2026-12-02-astra-function | 2026-12-02 | codex | 150 | `e0c8a79144a1f55d2d8ceac6820f5aff76958686220cd2b01b317439e6cbe320` | [results/2026-12-02-astra-function.jsonl](../results/2026-12-02-astra-function.jsonl) |
| 2026-12-02-bedrock-open-function | 2026-12-02 | bedrock | 60 | `f55f4ebe5f735de056893b27ee960769304f1fd93b4608a663387d7d6862a685` | [results/2026-12-02-bedrock-open-function.jsonl](../results/2026-12-02-bedrock-open-function.jsonl) |
| 2026-12-02-bedrock-open-hard-function | 2026-12-02 | bedrock | 15 | `9665a43971f7cbe3a3a43b835f20268a7104c2c88857e197692573b0f7ab804f` | [results/2026-12-02-bedrock-open-hard-function.jsonl](../results/2026-12-02-bedrock-open-hard-function.jsonl) |
| 2026-12-02-codex62-function | 2026-12-02 | codex | 299 | `5b9b024197dfd962c411690881fed2a26f1776f0827d8b469ec0dc7ee39c893f` | [results/2026-12-02-codex62-function.jsonl](../results/2026-12-02-codex62-function.jsonl) |
| 2026-12-02-codex62-hard-function | 2026-12-02 | codex | 89 | `1a05fee6703c3f04fd25924903319fcd9cf48e52be0eaea9dfc3abb425d69cf1` | [results/2026-12-02-codex62-hard-function.jsonl](../results/2026-12-02-codex62-hard-function.jsonl) |
| 2026-12-02-ergo-function | 2026-12-02 | bedrock | 61 | `ccef99365c16d476b10a02e108531305d82252ad28c384e9d0c0bbb0d368bdb5` | [results/2026-12-02-ergo-function.jsonl](../results/2026-12-02-ergo-function.jsonl) |
| 2026-12-02-ergo-hard-function | 2026-12-02 | bedrock | 15 | `3d6307e2195f6491cbb6e154c600b57b990e97e7e269d2d245efbf7e12d01e0a` | [results/2026-12-02-ergo-hard-function.jsonl](../results/2026-12-02-ergo-hard-function.jsonl) |
| 2026-12-02-neon-hard-function | 2026-12-02 | agy | 41 | `7a165a930d5a7157ae37361ff79845a45e014ae5f5d90330e359b4d17c0fb887` | [results/2026-12-02-neon-hard-function.jsonl](../results/2026-12-02-neon-hard-function.jsonl) |
| 2026-12-02-opus-function | 2026-12-02 | claude | 45 | `b0f6c28c7e493bad8ab894cf90ca74cdfc7f6fdb22c769286a70126c40b7a8a7` | [results/2026-12-02-opus-function.jsonl](../results/2026-12-02-opus-function.jsonl) |
| 2026-12-03-subq-function | 2026-12-03 | subq | 15 | `e3fa2d098471c1155dbdbf07e995842cc453af64c069d7b9a3e396a232871813` | [results/2026-12-03-subq-function.jsonl](../results/2026-12-03-subq-function.jsonl) |
| 2026-12-03-subq-probes | 2026-12-03 | bedrock, claude, subq | 10 | `cb0b40cb27ee77d2968508f37878b17c89011db6f7611d53537495718f1d6453` | [results/2026-12-03-subq-probes.jsonl](../results/2026-12-03-subq-probes.jsonl) |
| 2026-12-12-astra63-function | 2026-12-12 | codex | 150 | `6ee48253ae1b8264394a0b0df0f7877140b143088572d2f7873fbc48a9607818` | [results/2026-12-12-astra63-function.jsonl](../results/2026-12-12-astra63-function.jsonl) |
| 2026-12-12-astra63-std-function | 2026-12-12 | codex | 30 | `1a849d085595f549ae77156b5fea1a27ffc57915eb26638c3cc6b6abd3040229` | [results/2026-12-12-astra63-std-function.jsonl](../results/2026-12-12-astra63-std-function.jsonl) |
| 2026-12-14-astra63-deadline-function | 2026-12-14 | codex | 90 | `f488f9302c5dba19bf8ef4f5eb0299d2a2f5f340450d099fa90063d65aa3f57f` | [results/2026-12-14-astra63-deadline-function.jsonl](../results/2026-12-14-astra63-deadline-function.jsonl) |
| appendix/codex_harness | 2026-10-24 | claude, codex | 138 | `5bf8288a66bf2efa931316c1834e82ec5fb0ffa8019cf49f816bdf75d9b1752e` | [results/appendix/codex_harness.jsonl](../results/appendix/codex_harness.jsonl) |
| appendix/harness_bias | 2026-10-24 | claude, codex | 240 | `a61ae36c295a5eb28358163f0f6936591345969aceac52afd3d34bbb6651fcf3` | [results/appendix/harness_bias.jsonl](../results/appendix/harness_bias.jsonl) |
| appendix/isolation/function | 2026-10-25 | codex | 935 | `57b6721db0d5ef952e314a80f140ae94643e3e7b7dac3371d6603c3f7c134213` | [results/appendix/isolation/function.jsonl](../results/appendix/isolation/function.jsonl) |
| appendix/isolation/hard | 2026-10-25 | codex | 15 | `b0943d64023be6e4f0c6cd62560d416a37655a8cb915e752e13bf27034814b82` | [results/appendix/isolation/hard.jsonl](../results/appendix/isolation/hard.jsonl) |
| appendix/isolation/harness_bias | 2026-10-25 | codex | 60 | `9c24bfd9515243565134726d4026e459f2d2983f462eb568cbe2c8b6942dd536` | [results/appendix/isolation/harness_bias.jsonl](../results/appendix/isolation/harness_bias.jsonl) |
| appendix/isolation/main | 2026-10-25 | codex | 60 | `fc280388ea314fa8569eaf84c3c0555ab6e4dcb60019de7ab18a7bed941ff34a` | [results/appendix/isolation/main.jsonl](../results/appendix/isolation/main.jsonl) |
| appendix/isolation/rescue | - | claude, codex | 258 | `59879f5adedd7a46b9304956a744b9f1fd78e39e4cfa227312eb88adc3d8dad9` | [results/appendix/isolation/rescue.jsonl](../results/appendix/isolation/rescue.jsonl) |
| appendix/luna_rescue | - | claude, codex | 525 | `474d863c880d840fc99acb5446b5219268fcddd884de20ec08f02cb6b217c2e5` | [results/appendix/luna_rescue.jsonl](../results/appendix/luna_rescue.jsonl) |
| quality | - | claude, codex | 1140 | `67a5f24651a2366f5f37ead0250d9eb59131ab37c76c85e533b5e76eec8ea747` | [results/quality.jsonl](../results/quality.jsonl) |

## Repo-task pass counts

One headline rule, task complete: hidden and visible tests (the delivered `tests/` directory) both pass. The hidden-suite count (our hidden suite alone) is the secondary column.
Older rows lack `task_complete`; it is derived as `visible_pass and hidden_pass`.

| Run | Config | Task complete | Passed our hidden tests |
|---|---|---:|---:|
| 2026-10-22b-agentic | astra-medium | 12/12 | 12/12 |
| 2026-10-22b-agentic | haiku-high | 12/12 | 12/12 |
| 2026-10-22b-agentic | haiku-low | 12/12 | 12/12 |
| 2026-10-22b-agentic | luna-low | 11/12 | 12/12 |
| 2026-10-22b-agentic | sol61-high | 12/12 | 12/12 |
| 2026-10-22b-agentic | sol61-medium | 12/12 | 12/12 |
| 2026-10-22b-agentic | sonnet-medium | 12/12 | 12/12 |
| 2026-10-25-isolated-agentic | astra-medium | 12/12 | 12/12 |
| 2026-10-25-isolated-agentic | luna-low | 7/12 | 12/12 |
| 2026-10-25-isolated-agentic | sol61-high | 12/12 | 12/12 |
| 2026-10-25-isolated-agentic | sol61-medium | 12/12 | 12/12 |
| 2026-10-27-grok-agentic | grok47-high | 8/8 | 8/8 |
| 2026-10-27-grok-agentic | grok47-low | 8/8 | 8/8 |

## Supporting files

`manifest.json` and `dataset.json` are regenerated by
[analysis.summarize](../analysis/summarize.py) and [analysis.dataset](../analysis/dataset.py).
Their hashes hold only for the commit you read. Regenerate this index after rebuilding them.

| File | SHA-256 |
|---|---|
| [results/manifest.json](../results/manifest.json) | `1ee535a19d2b03fb8bab8d8536bcd5fa476b26aa778e1f0396c907bcf85990c9` |
| [results/prices.json](../results/prices.json) | `d961eaaa439a6b2b7376667498cc06f8ba16ee6004c73b8987e863522da52100` |
| [results/agentic_tests.json](../results/agentic_tests.json) | `bbf0dda405ca67a8da3139325b59fdd780073888359b54382adb739bddada3b5` |
| [results/quality.jsonl](../results/quality.jsonl) | `67a5f24651a2366f5f37ead0250d9eb59131ab37c76c85e533b5e76eec8ea747` |
| [results/quality_meta.json](../results/quality_meta.json) | `c67ed4da24b626581c7c785eba9c82495c02a8d06253c17effa0845778027a55` |
| [results/2026-11-01-hetzner-notes.json](../results/2026-11-01-hetzner-notes.json) | `b7c34a487ac7ecf33626931251198c9731dc9ab8c5ea92680e755b7d45acb75c` |

## Raw call caches

| Folder | Holds | Files | Aggregate SHA-256 |
|---|---|---:|---|
| [cache/calls/](../cache/calls/) | Function completions, usage and call metadata | 4045 | `6feccb96e2e589a07453937060f7105693a161adee396974fdafd4c039a7e596` |
| [cache/agentic/](../cache/agentic/) | Repo-task verdicts, usage and test summaries | 200 | `e4ad31fced45248e77300c44f5f08ac4abf52dac9b4edd787534cfab052502db` |
| [cache/grades/](../cache/grades/) | Function verdicts and timing fractions | 3666 | `b04444a3dd2f57a4f1e1c8b8b929c3ebd4bf704796d8e50b6faf0f1772bfdc78` |
| [cache/gated_repair/](../cache/gated_repair/) | Builds, visible-test gates and repair completions | 227 | `1d93ce9b6ddcef8778891e78cbc95ea05d64f7f352c4272a53ef4a1de24afa9f` |
| [cache/plan_first/](../cache/plan_first/) | Planner and builder completions | 105 | `b1a47b100de26699a3b2eafc7bc10f1659f5541d386fdcb363a369b91564f05a` |
| [cache/trim/](../cache/trim/) | Harness-trim probe completions and usage | 69 | `9e333cf6e3ac1c367167fd8e3ba6d83cf751e1833e488854d6332b270a8a07aa` |
| [results/solutions/](../results/solutions/) | Graded Python answers and per-problem indexes | 1209 | `dc7b47bf117e0870f21c12c336c043b8cf3bf1a1112f520215cdadd648e66066` |

## Not published, and why

- `cache/raw/` and `cache/codex_harness/raw/`: full CLI transcripts carry host context, instruction files and local paths. Never committed.
- `cache/agentic_raw/`: dropped from history on 2026-10-26 for the same reason. Do not restore.
- `cache/quality/`, `cache/expected/`, `cache/tmp/`, `cache/*.log` and `artifacts/`: scratch and logs, rebuilt by the runners.
- `results/review-sol61/review.bundle`: removed from the tree on 2026-10-28 because it contains a local home path and needs a parent commit outside public history, so it cannot be imported. Older commits still hold it. Read [the published review](../results/research/review-sol61/REVIEW.md) instead.

## Pending

Codex Terra (`gpt-6.1-terra`, `gpt-5.6-terra`) and Grok full-spectrum runs (branch `bench-runs`)
and Devin `swe-1-6-slow` runs (branch `devin-runs`) are not on main yet.
They will appear in the tables once landed and this file is regenerated.
Pilot and trim Terra rows and the staged Grok rows above are separate from these pending runs.

## Leak scan

The publication scan covered home paths, email addresses, API keys and tokens
(`sk-`, `sk-ant-`, `xai-`, `gh*_`, `AKIA`, JWTs and bearer tokens), private keys,
IP addresses, the host name, instruction-file text and internal project words.
Hits kept on purpose: the synthetic sandbox HOME for user `codex` set by
[bench/codex_harness.py](https://github.com/chimera-defi/dispatchbench/blob/b9fc17b/bench/codex_harness.py); `github.com/xai-org` (public vendor source link);
Anthropic's noreply commit-trailer address in `.claude/workflows`; and
`chimera-defi` / `chimera_defi` (repo owner). This doc describes the path and address without repeating them.
