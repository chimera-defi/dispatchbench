#!/bin/bash
# PLAN.md deviation 35, second amendment: all six configs at once, before the shared weekly window runs out.
# Sol: 3 lanes on p01-p12 + 1 on L7; Astra: 1 on p01-p12 (+1 on L7 for high). Lanes go repeat by repeat, so a cut leaves equal repeats.
cd "$(dirname "$0")/.." || exit 1
Q=results/2026-12-02-codex62-quota.json
if [ -L shots ]; then
  echo "run_codex62_all: refusing symlinked shots directory" >&2
  exit 3
fi
mkdir -p shots
python3 tools/codex_limits.py "$Q" "before all" >/dev/null
split() { python3 -c "from bench.problems import MAIN, HARD; ps = $1; n = min($2, len(ps)); print(*[','.join(ps[i::n]) for i in range(n)])"; }
pids=()
run() { python3 -m bench.run --phase "$1" --configs "$2" --problems "$3" --repeats 1-5 --lanes 12 --retry-limits & pids+=($!); }
read -ra one_main < <(split MAIN 1)
read -ra one_hard < <(split HARD 1)
for c in sol62-xhigh-fast sol62-ultra-fast; do
  read -ra three_main < <(split MAIN 3)
  for s in "${three_main[@]}"; do run exploratory "$c" "$s"; done
  run hard "$c" "${one_hard[@]}"
done
run exploratory astra62-high-fast "${one_main[@]}"; run hard astra62-high-fast "${one_hard[@]}"
for c in astra62-xhigh-fast astra62-ultra-fast; do run exploratory "$c" "${one_main[@]}"; done
tmp=$(mktemp shots/.codex62_all.pids.XXXXXX)
chmod 644 "$tmp"
printf '%s
' "${pids[*]}" > "$tmp"
mv -f -- "$tmp" shots/codex62_all.pids
wait "${pids[@]}"
python3 tools/codex_limits.py "$Q" "after all" >/dev/null
echo "== all done =="
