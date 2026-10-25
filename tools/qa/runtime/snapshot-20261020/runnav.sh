#!/bin/sh
# usage: runnav.sh ISO TAG
SP=${TMPDIR:-/tmp}
pgrep -x PPSSPPSDL && { echo "PPSSPP already running"; exit 1; }
(DISPLAY=:0 flatpak run --command=sh org.ppsspp.PPSSPP "$(cd "$(dirname "$0")/../../../.." && pwd)"/tools/pkg/engine/launch_isolated.sh "$1" > $SP/run-$2.log 2>&1 &)
sleep 5
for i in $(seq 1 60); do sleep 3; timeout 5 python3 -I -c "
import websocket; websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=4, suppress_origin=True)" 2>/dev/null && break; done
sleep 5
P=$(pgrep -x PPSSPPSDL); W=$(DISPLAY=:0 xwininfo -root -tree | grep -i duodecim | head -1 | awk '{print $1}')
echo "PID $P WIN $W"
"$(dirname "$0")/navio.sh" $P $W $2
