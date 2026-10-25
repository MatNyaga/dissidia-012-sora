#!/bin/sh
# P2.9b (E7 roster id) runtime: start ONE PPSSPP on a disposable profile (tools/pkg/engine/launch_isolated.sh) in the background
# and print its PID (kill by that PID only). Usage: launch.sh ISO [SAVES_DIR|none] [extra flatpak --env=... args]
# PORT env (default 41350). Saves = COPIES (default dumps/runtime-saves/p29-mat-copy; launch_isolated copies them
# again into the trial). Refuses when any PPSSPPSDL already runs (one instance at a time).
set -eu
ROOT=$(cd "$(dirname "$0")/../../../.." && pwd)
iso=${1:?ISO}; saves=${2:-$ROOT/dumps/runtime-saves/p29-mat-copy}; [ $# -ge 2 ] && shift 2 || shift $#
if pgrep -x PPSSPPSDL >/dev/null; then echo "a PPSSPPSDL is already running: $(pgrep -ax PPSSPPSDL)"; exit 1; fi
log=$ROOT/dumps/screens/p29b-roster/logs/launch-$(date +%H%M%S).txt
nohup flatpak run --env=PORT=${PORT:-41350} --env=SAVES=$saves "$@" --command=sh org.ppsspp.PPSSPP \
  "$ROOT"/tools/pkg/engine/launch_isolated.sh "$iso" > "$log" 2>&1 &
for i in $(seq 1 60); do p=$(pgrep -x PPSSPPSDL || true); [ -n "$p" ] && break; sleep 1; done
echo "PID $p log $log"
