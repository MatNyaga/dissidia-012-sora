#!/bin/bash
# p.sh shot NAME | p.sh press BTN... (port 41336 = RC3 smoke instance only)
cd "$(dirname "$0")/../../../.."
P=41336
export DISPLAY=:0
if [ "$1" = shot ]; then w=$(xwininfo -root -tree | grep "ULUS10566 : DISSIDIA" | head -1 | awk '{print $1}'); import -window "$w" -resize 50% dumps/screens/rc3/$2.png && echo dumps/screens/rc3/$2.png; exit; fi
shift
for b in "$@"; do for i in 1 2 3; do timeout 60 python3 -I tools/scripts/ppctl.py $P press $b >/dev/null 2>&1 && break; sleep 2; done; sleep ${GAP:-0.8}; done
echo pressed "$@"
