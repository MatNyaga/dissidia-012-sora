#!/bin/sh
# usage: navio.sh PID WIN TAG  -> per-step host read bytes (rchar) of the PPSSPP process during a fixed menu path
P=$1; W=$2; T=$3; cd "$(dirname "$0")/../../../.."
r() { awk '/rchar/{print $2}' /proc/$P/io; }
step() { name=$1; shift; a=$(r); for b in "$@"; do bt=${b%%:*}; w=${b#*:}; python3 -I tools/scripts/ppctl.py 41336 press $bt >/dev/null; sleep $w; done; z=$(r); echo "$T $name $((z-a))"; DISPLAY=:0 import -window $W -resize 30% ${TMPDIR:-/tmp}/shots/$T-$name.png; }
step title cross:18
step loadmenu cross:5
step loadslot cross:8
step mainmenu circle:12
step battlemenu down:1 cross:6
step qbselect cross:10
step qbcursor right:2 right:2 right:2 right:2 right:2
step qbback circle:7
step mainback circle:5
step custselect triangle:9
step custchar cross:4 cross:12
step custback circle:6 circle:8
