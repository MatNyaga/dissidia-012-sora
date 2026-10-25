#!/bin/sh
# Runtime launcher for engine/package test discs: PPSSPP on a DISPOSABLE profile.
# Mat's ppsspp.ini/controls.ini and their ULUS10566GameData* saves are only READ (copied into the trial), so Sora
# and the rest of their unlocks are available; nothing of theirs is ever written.
# Run INSIDE the Flatpak (host first checks `pgrep -x PPSSPPSDL` = nothing running):
#   flatpak run --command=sh org.ppsspp.PPSSPP ./tools/pkg/engine/launch_isolated.sh ISO
#   (strict, hardware-like bad-memory checks: add --env=STRICT=1 after "flatpak run"; use it for every release smoke test)
# PORT=n (default 41336): debugger port of this instance (two helpers at once need two ports; 41335 = the default PPSSPP instance).
# The flatpak /tmp is wiped when the last PPSSPP instance exits -> everything is copied here, right before the start.
set -eu
iso=${1:?ISO}
M=${PPSSPP_SOURCE_PSP:?Set PPSSPP_SOURCE_PSP to your source PSP profile directory}
trial=${TRIAL:-$(mktemp -d /tmp/claude-eng.XXXXXX)}
mkdir -p "$trial/config/ppsspp/PSP/SYSTEM" "$trial/config/ppsspp/PSP/SAVEDATA" "$trial/cache"
for name in ppsspp.ini controls.ini; do cp "$M/SYSTEM/$name" "$trial/config/ppsspp/PSP/SYSTEM/$name"; done
# SAVES = folder holding ULUS10566GameData* (default: Mat's real saves, read-only). Sora-bought copy (disposable,
# PP poked): ./dumps/runtime-saves/sora-bought
# SAVES=none (P2.4 step 4): no save at all = a FRESH profile (new-game tests; the game creates its own save here)
if [ "${SAVES:-}" != none ]; then
  cp -r "${SAVES:-$M/SAVEDATA}/"ULUS10566GameData* "$trial/config/ppsspp/PSP/SAVEDATA/"
fi
sed -i "s/RemoteISOPort = 41335/RemoteISOPort = ${PORT:-41336}/;s@CurrentDirectory = .*@CurrentDirectory = $trial@" \
  "$trial/config/ppsspp/PSP/SYSTEM/ppsspp.ini"
# STRICT=1: real-hardware-like run (2026-10-19): bad memory reads stop the game instead of reading 0, interpreter
# CPU core. Found the grwp NULL read that crashed the PS Vita (notes/dlc-phase1.md "Vita test"). Slow but exact.
if [ "${STRICT:-0}" = 1 ]; then
  sed -i "s/IgnoreBadMemAccess = True/IgnoreBadMemAccess = False/;s/CPUCore = [0-9]*/CPUCore = 0/" \
    "$trial/config/ppsspp/PSP/SYSTEM/ppsspp.ini"
fi
# CPUCORE=n (0 interpreter, 1 JIT, 2 IR interpreter): CPU core of this run only (P2.4 step 1: JIT vs IR A/B)
if [ -n "${CPUCORE:-}" ]; then
  sed -i "s/CPUCore = [0-9]*/CPUCore = $CPUCORE/" "$trial/config/ppsspp/PSP/SYSTEM/ppsspp.ini"
fi
# MUTE=1 (2026-10-22, Mat: the menu beeps): every PPSSPP volume of this run's profile -> 0 (game, UI, previews,
# achievements); checks that need the music use the file-name logger (tools/scripts/ppnames.py) instead of the ear
if [ "${MUTE:-0}" = 1 ]; then
  sed -i "s/^GameVolume = .*/GameVolume = 0/;s/^UIVolume = .*/UIVolume = 0/;s/^GamePreviewVolume = .*/GamePreviewVolume = 0/;s/^AchievementVolume = .*/AchievementVolume = 0/" \
    "$trial/config/ppsspp/PSP/SYSTEM/ppsspp.ini"
fi
# INISED='s/A = x/A = y/;...' : extra sed expressions on this run's ppsspp.ini only (P2.4 freeze helper: one PPSSPP
# setting at a time, e.g. 's/FunctionReplacements = True/FunctionReplacements = False/')
if [ -n "${INISED:-}" ]; then
  sed -i "$INISED" "$trial/config/ppsspp/PSP/SYSTEM/ppsspp.ini"
fi
printf 'ISOLATED_ROOT=%s\n' "$trial"
ls "$trial/config/ppsspp/PSP/SAVEDATA/"
exec env XDG_CONFIG_HOME="$trial/config" XDG_CACHE_HOME="$trial/cache" /app/bin/PPSSPPSDL --windowed \
  --loglevel="${LOGLEVEL:-4}" --log="$trial/ppsspp.log" "$iso"
