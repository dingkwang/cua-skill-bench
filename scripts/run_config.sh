#!/usr/bin/env bash
# run_config.sh CFG REP  -> runs every task in tasks.txt for one configuration and repeat.
set -uo pipefail
CFG="$1"; REP="$2"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OS_OMNI="${OS_OMNI:?}"
PY="${BENCH_PYTHON:-python3}"
MODEL="${MODEL:-opencode/deepseek-v4.1-flash-free}"
QMP="${VM_DIR:-/mnt/vm}/qmp.sock"
TASK_TIMEOUT="${TASK_TIMEOUT:-1500}"
OUT="$ROOT/out/${CFG}_r${REP}"
export OS_OMNI_LINUX_RUNTIME_TOKEN=linuxbench-runtime-token BENCH_ROOT="$ROOT" BENCH_PYTHON="$PY"
mkdir -p "$OUT"
log() { echo "[$CFG r$REP $(date +%H:%M:%S)] $*"; }
probe() { (cd "$OS_OMNI" && "$PY" scripts/linux_task_probe.py --task "$1" --qmp-socket "$QMP" \
  --snapshot baseline --runtime-port 15001 --output-dir "$2" "${@:3}"); }

while read -r TASK; do
  [ -z "$TASK" ] && continue
  T=$(basename "$TASK" .yaml); D="$OUT/$T"; mkdir -p "$D"
  H="$D/home"; rm -rf "$H"; mkdir -p "$H/.config/opencode"
  cp "$ROOT/opencode_home/opencode.jsonc" "$H/.config/opencode/"
  export BENCH_SHOT_DIR="$D/shots"

  log "$T init"
  probe "$OS_OMNI/$TASK" "$D/init" --restore --init > "$D/init.log" 2>&1
  INIT_RC=$?
  "$PY" -c 'import sys,yaml;print(" ".join(yaml.safe_load(open(sys.argv[1]))["instruction"].split()))' \
    "$OS_OMNI/$TASK" > "$D/instruction.txt"

  log "$T run (init rc=$INIT_RC)"
  START=$(date +%s)
  ( cd "$ROOT/configs/$CFG" && HOME="$H" XDG_CONFIG_HOME="$H/.config" XDG_DATA_HOME="$H/.local/share" \
      XDG_STATE_HOME="$H/.local/state" XDG_CACHE_HOME="$H/.cache" \
      timeout "$TASK_TIMEOUT" opencode run --standalone --model "$MODEL" "$(cat "$D/instruction.txt")" ) \
      > "$D/run.log" 2>&1
  RUN_RC=$?; WALL=$(( $(date +%s) - START ))

  log "$T eval (run rc=$RUN_RC, ${WALL}s)"
  probe "$OS_OMNI/$TASK" "$D/eval" --evaluate > "$D/eval.log" 2>&1

  "$PY" "$ROOT/scripts/metrics.py" --db "$H/.local/share/opencode/opencode.db" --eval-log "$D/eval.log" \
    --cfg "$CFG" --rep "$REP" --task "$T" --model "$MODEL" --init-rc "$INIT_RC" --run-rc "$RUN_RC" --wall "$WALL" \
    > "$D/result.json"
  cat "$D/result.json"
  rm -rf "$H/.cache" "$D/shots"
done < "$ROOT/tasks.txt"
