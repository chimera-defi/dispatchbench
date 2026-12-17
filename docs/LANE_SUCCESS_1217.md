# Lane success table (12-17)

Source: `/home/agents/.sessions/launcher-ledger/swarm/STATUS.tsv`, 6123 rows at 06:27Z (5531 rows for the six lanes). Task kind = prefix before first `-` (`audit`, `gaps`, `hunt`, `rv`, `rebase`; else `other`). `runs` = `start` rows; `ok` = `ok`; `fail` = `fail*` states; `stopped/requeued` = `stopped` rows; success % = ok / runs; median s = median duration of ok runs; commit % = ok runs with `commits=N` (N>=1) / ok. Quota, outage, WIP and other states are not in the ok/fail/stopped columns.

## By lane

| lane | runs | ok | fail | stopped/requeued | success % | median s | commit % |
|---|---:|---:|---:|---:|---:|---:|---:|
| deepseek | 1685 | 1295 | 187 | 232 | 76.9 | 507 | 80.4 |
| devin | 338 | 94 | 104 | 81 | 27.8 | 277 | 59.6 |
| savant | 145 | 75 | 27 | 36 | 51.7 | 691 | 57.3 |
| savantgo | 94 | 50 | 20 | 30 | 53.2 | 748 | 60.0 |
| subq | 103 | 54 | 36 | 21 | 52.4 | 168 | 0.0 |
| grok | 59 | 0 | 0 | 0 | 0.0 | - | - |

## By job kind

| kind | runs | ok | fail | stopped/requeued | success % | median s | commit % |
|---|---:|---:|---:|---:|---:|---:|---:|
| audit | 132 | 57 | 39 | 36 | 43.2 | 469 | 96.5 |
| gaps | 169 | 66 | 67 | 67 | 39.1 | 420 | 98.5 |
| hunt | 199 | 70 | 74 | 71 | 35.2 | 796 | 94.3 |
| rv | 1051 | 769 | 113 | 126 | 73.2 | 383 | 57.7 |
| rebase | 25 | 20 | 0 | 5 | 80.0 | 119 | 75.0 |
| other | 848 | 586 | 81 | 95 | 69.1 | 650 | 89.6 |

- Prefer per kind: deepseek for audit (65.9%, 82 runs), gaps (58.2%, 79), hunt (48.8%, 125), rv (85.5%, 676), rebase (78.3%, 23) and other (76.9%, 700); it leads every kind among lanes with >=10 runs, with savant the best free rv fallback (61.4%, 70 runs).
- Free lanes: yes, all three exceed 50% success: savant 51.7%, savantgo 53.2%, subq 52.4% (ok/runs); commit share is 57.3%, 60.0% and 0.0% respectively.
- savantgo: from `~/.config/crss/routing.json`, the Go-gateway free SubQ Savant 1.4 lane (`model: opencode-go/subq-savant-1.4-free`, `gateway: gofree`, `privacy: public`, cap 2, 3600 s, "Go gateway free model; own pause key").

Branch: `lane-success-1217`
