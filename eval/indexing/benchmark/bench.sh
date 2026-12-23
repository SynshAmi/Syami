#!/bin/bash
# bench.sh <scratch folder named syami-bench> <workloads folder> <python of the .venv> "<workload>:<variant>:<rep>[:<max minutes>]" ...
# One run after another, each on a fresh data folder. Unpack each version first:
#   mkdir -p <scratch>/<variant> && git archive <commit> src | tar -x -C <scratch>/<variant>
# Give absolute paths with forward slashes and a drive letter (C:/...).
B="$1"; W="$2"; PY="$3"; shift 3
HERE="$(cd "$(dirname "$0")" && pwd -W)"
for spec in "$@"; do IFS=: read -r w v r m <<< "$spec"
  run="$B/runs/$w-$v-$r"
  [ -e "$run" ] && { echo "$run already exists"; exit 1; }
  mkdir -p "$run"
  export PYTHONPATH="$B/$v/src" SYAMI_HOME="$run/home"
  echo "$(date +%T) $w $v $r"
  "$PY" "$HERE/run.py" index "$W/$w" --out "$run" --max-minutes "${m:-60}" > "$run/index.out" 2> "$run/index.err"
  tail -1 "$run/index.out" | cut -c1-330
  [ -z "$m" ] && [ -f "$HERE/queries/$w.json" ] && "$PY" "$HERE/run.py" search --out "$run" --queries "$HERE/queries/$w.json" > "$run/search.out" 2> "$run/search.err"
done
echo "$(date +%T) done"
