#!/bin/bash
# PLAN.md deviation 35: GPT-6.2 Sol/Astra at high, xhigh, ultra (priority tier). One config at a time, 4 calls in flight
# (4 processes, each a fixed slice of problems), a Codex limit reading before and after each config, stop at 90% weekly used.
# Usage: tools/run_codex62.sh [config ...]   (default: the six, high rung first)
cd "$(dirname "$0")/.." || exit 1
Q=results/2026-12-02-codex62-quota.json
CFGS=("$@"); [ ${#CFGS[@]} -eq 0 ] && CFGS=(sol62-high-fast astra62-high-fast sol62-xhigh-fast astra62-xhigh-fast sol62-ultra-fast astra62-ultra-fast)
used() { python3 tools/codex_limits.py "$Q" "$1" | python3 -c "import json,sys; print(json.load(sys.stdin)['primary']['used_percent'])"; }
slices() {  # run each slice as its own process (4 in flight), wait for all
  local phase=$1 cfg=$2; shift 2; local pids=()
  for s in "$@"; do python3 -m bench.run --phase "$phase" --configs "$cfg" --problems "$s" --repeats 1-5 --lanes $# & pids+=($!); done
  wait "${pids[@]}"
}
for cfg in "${CFGS[@]}"; do
  u=$(used "before $cfg"); echo "== $cfg: weekly used ${u}% =="
  [ "$u" -ge 90 ] && { echo "STOP: weekly window at ${u}% (>= 90)"; exit 3; }
  slices exploratory "$cfg" $(python3 -c "from bench.problems import MAIN as m; print(*[','.join(m[i:i+3]) for i in range(0, 12, 3)])")
  slices hard "$cfg" $(python3 -c "from bench.problems import HARD; print(*HARD)")
  u=$(used "after $cfg"); echo "== $cfg done: weekly used ${u}% =="
done
