#!/bin/sh
# One reflect A/B battle (P2.4 step 2): from the post-battle menu -> Battle Setup (screenshot = proof of Order's
# Sanctuary / Minimal / Lv1 / Vicious) -> battle -> reflect_seq.py SECS with the standard settings -> forfeit.
# Usage: PPORT=41337 SHOTDIR=dumps/screens/p24-reflect LOGDIR=... [STATUS=0x..] [NOEX=1] reflect_ab.sh LABEL [SECS]
set -eu
H=$(cd "$(dirname "$0")" && pwd)
lab=$1; secs=${2:-120}
TAG=$lab sh $H/setup_enter.sh > "$LOGDIR/$lab-enter.txt" 2>&1
NEAR=${NEAR:-2.5} FAR=${FAR:-10} SWING=${SWING:-8} OCAP=${OCAP:-600} LOG="$LOGDIR/rt-refl-$lab.raw" \
  python3 -I $H/reflect_seq.py "$PPORT" "$lab" "$secs" > "$LOGDIR/rt-refl-$lab.txt" 2>&1 || true
grep -v '^log:' "$LOGDIR/rt-refl-$lab.txt"
sh $H/forfeit.sh
