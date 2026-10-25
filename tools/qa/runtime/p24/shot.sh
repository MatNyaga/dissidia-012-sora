#!/bin/sh
# Game-window-only screenshot -> dumps/screens/p24/NAME.png (P2.4 pilot runtime; SHOTDIR=dir overrides). Usage: shot.sh NAME
set -eu
export DISPLAY=${DISPLAY:-:0}
# WIN=0x... picks one window when several PPSSPP instances run (another helper's game window looks the same)
id=${WIN:-$(xwininfo -root -tree | grep -i "ULUS10566 : DISSIDIA\|duodecim" | head -1 | awk '{print $1}')}
n=$(xwininfo -root -tree | grep -ci "ULUS10566 : DISSIDIA\|duodecim" || true)
[ -n "${WIN:-}" ] || [ "$n" -le 1 ] || { echo "$n game windows: set WIN=0x... (xwininfo -root -tree)"; exit 1; }
[ -n "$id" ] || { echo "game window not found"; exit 1; }
out=${SHOTDIR:-$(cd "$(dirname "$0")/../../../.." && pwd)/dumps/screens/p24}/$1.png      # SHOTDIR: other step's folder
import -window "$id" "$out" && convert "$out" -resize 480x "${out%.png}_s.png" && echo "${out%.png}_s.png"
