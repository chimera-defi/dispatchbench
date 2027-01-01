#!/bin/bash
# PLAN.md deviation 35: GPT-6.2 Sol/Astra at high, xhigh, ultra (priority tier). One config at a time; Sol runs 4 calls in flight,
# Astra 2 (it returned 429 Too Many Requests at 4); one process per slice of problems; a Codex limit reading before and after
# each config; no config starts at 90% weekly used. Cached cells are skipped; --retry-limits re-calls cells that stopped on a limit.
# Usage: tools/run_codex62.sh [config ...]   (default: the six, high rung first)
cd "$(dirname "$0")/.." || exit 1
Q=results/2026-12-02-codex62-quota.json
CFGS=("$@"); [ ${#CFGS[@]} -eq 0 ] && CFGS=(sol62-high-fast astra62-high-fast sol62-xhigh-fast astra62-xhigh-fast sol62-ultra-fast astra62-ultra-fast)
for cfg in "${CFGS[@]}"; do
  case $cfg in
    sol62-high-fast|sol62-xhigh-fast|sol62-ultra-fast|astra62-high-fast|astra62-xhigh-fast|astra62-ultra-fast) ;;
    *) echo "run_codex62: unknown config '$cfg'" >&2; exit 2;;
  esac
done
used() { python3 tools/codex_limits.py "$Q" "$1" | python3 -c "import json,sys; print(json.load(sys.stdin)['primary']['used_percent'])"; }
split() {  # split problem set $1 (MAIN or HARD) into $n comma-joined slices
  local set=$1 n=$2
  case $set in MAIN|HARD);; *) echo "split: unknown problem set '$set'" >&2; return 2;; esac
  case $n in ''|*[!0-9]*) echo "split: slice count must be a positive integer, got '$n'" >&2; return 2;; esac
  [ "$n" -ge 1 ] || { echo "split: slice count must be >= 1, got '$n'" >&2; return 2; }
  python3 -c "from bench.problems import MAIN, HARD; ps = $set; n = min($n, len(ps)); print(*[','.join(ps[i::n]) for i in range(n)])";
}
slices() {  # one process per slice, all in flight together; lanes records how many
  local phase=$1 cfg=$2; shift 2; local pids=() rc=0
  for s in "$@"; do python3 -m bench.run --phase "$phase" --configs "$cfg" --problems "$s" --repeats 1-5 --lanes $# --retry-limits & pids+=($!); done
  for p in "${pids[@]}"; do wait "$p" || rc=1; done
  return $rc
}
for cfg in "${CFGS[@]}"; do
  case $cfg in astra*) k=2;; *) k=4;; esac
  u=$(used "before $cfg"); echo "== $cfg: weekly used ${u}% ($k in flight) =="
  stop=$(python3 -c 'import sys
try: print(1 if float(sys.argv[1]) >= 90 else 0)
except ValueError: sys.exit(2)' "$u") || { echo "STOP: cannot read weekly window (${u})"; exit 3; }
  [ "$stop" = 1 ] && { echo "STOP: weekly window at ${u}% (>= 90)"; exit 3; }
  main_out=$(split MAIN "$k") || { echo "STOP: cannot split MAIN" >&2; exit 4; }
  read -ra main_parts <<< "$main_out"
  slices exploratory "$cfg" "${main_parts[@]}" || { echo "STOP: exploratory slices failed for $cfg" >&2; exit 4; }
  hard_out=$(split HARD "$k") || { echo "STOP: cannot split HARD" >&2; exit 4; }
  read -ra hard_parts <<< "$hard_out"
  slices hard "$cfg" "${hard_parts[@]}" || { echo "STOP: hard slices failed for $cfg" >&2; exit 4; }
  u=$(used "after $cfg"); echo "== $cfg done: weekly used ${u}% =="
done
