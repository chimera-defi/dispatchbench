# fizzbuzz

Pilot problem (graded by the pilot's checker, removed in `2e798f2`, not by `bench.grade`). Signature: `def fizzBuzz(n: int) -> list[str]:`

Recoverable code: 27 trim-probe completions (`cache/trim/` keeps their text). The problem has 61 rows in `results/2026-10-22-pilot.jsonl` (61 passed); those rows store no code and the pilot's `runs/*.py` were not kept, so they cannot be shown. Outcome below is the row's own `passed` from the pilot checker.

| config | phase | rep | outcome | grade detail | LOC | lines | cc_max | lint | time exp (model vs ref) | mem ratio | file |
|---|---|---|---|---|---|---|---|---|---|---|---|
| haiku | trim-pair | 1 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r1.py](haiku/trim-pair-r1.py) |
| haiku | trim-pair | 2 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r2.py](haiku/trim-pair-r2.py) |
| haiku | trim-pair | 3 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r3.py](haiku/trim-pair-r3.py) |
| luna-base | trim-floor | 1 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-floor-r1.py](luna-base/trim-floor-r1.py) |
| luna-base | trim-pair | 2 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r2.py](luna-base/trim-pair-r2.py) |
| luna-base | trim-pair | 3 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r3.py](luna-base/trim-pair-r3.py) |
| luna-mininst | trim-floor | 1 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-floor-r1.py](luna-mininst/trim-floor-r1.py) |
| luna-noctx | trim-floor | 1 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-floor-r1.py](luna-noctx/trim-floor-r1.py) |
| luna-nodoc | trim-floor | 1 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-floor-r1.py](luna-nodoc/trim-floor-r1.py) |
| luna-nofeat | trim-floor | 1 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-floor-r1.py](luna-nofeat/trim-floor-r1.py) |
| luna-nofeat | trim-pair | 2 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r2.py](luna-nofeat/trim-pair-r2.py) |
| luna-nofeat | trim-pair | 3 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r3.py](luna-nofeat/trim-pair-r3.py) |
| luna-noshell | trim-floor | 1 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-floor-r1.py](luna-noshell/trim-floor-r1.py) |
| luna-noshell | trim-pair | 2 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r2.py](luna-noshell/trim-pair-r2.py) |
| luna-noshell | trim-pair | 3 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r3.py](luna-noshell/trim-pair-r3.py) |
| terra-base | trim-floor | 1 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-floor-r1.py](terra-base/trim-floor-r1.py) |
| terra-base | trim-pair | 2 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-pair-r2.py](terra-base/trim-pair-r2.py) |
| terra-base | trim-pair | 3 | pass | pilot checker (row passed) | 12 | 12 | - | - | - vs - | - | [trim-pair-r3.py](terra-base/trim-pair-r3.py) |
| terra-mininst | trim-floor | 1 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-floor-r1.py](terra-mininst/trim-floor-r1.py) |
| terra-noctx | trim-floor | 1 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-floor-r1.py](terra-noctx/trim-floor-r1.py) |
| terra-nodoc | trim-floor | 1 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-floor-r1.py](terra-nodoc/trim-floor-r1.py) |
| terra-nofeat | trim-floor | 1 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-floor-r1.py](terra-nofeat/trim-floor-r1.py) |
| terra-nofeat | trim-pair | 2 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-pair-r2.py](terra-nofeat/trim-pair-r2.py) |
| terra-nofeat | trim-pair | 3 | pass | pilot checker (row passed) | 6 | 6 | - | - | - vs - | - | [trim-pair-r3.py](terra-nofeat/trim-pair-r3.py) |
| terra-noshell | trim-floor | 1 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-floor-r1.py](terra-noshell/trim-floor-r1.py) |
| terra-noshell | trim-pair | 2 | pass | pilot checker (row passed) | 6 | 6 | - | - | - vs - | - | [trim-pair-r2.py](terra-noshell/trim-pair-r2.py) |
| terra-noshell | trim-pair | 3 | pass | pilot checker (row passed) | 8 | 8 | - | - | - vs - | - | [trim-pair-r3.py](terra-noshell/trim-pair-r3.py) |
