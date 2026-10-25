#!/bin/bash
# P2.3 steps 4-7 test discs, ONE cumulative recipe (notes/phase2/P2.3-home.md): the P24-items disc (P2.4 complete:
# XSTB v2 STUBS_V2I, OXT block freed, P2.3 step-2 names) + the P2.3 lookup conversions of tools/pkg/engine/patches/
# p23_lookups.py up to STEP, from a COPY of the frozen Phase-2 oracle.
#   tools/pkg/engine/build_p23.sh STEP [OUT.iso]        STEP = pictures | museum | oqface | flags
#   (default OUT dumps/ULUS10566-P23-<STEP>.iso)
# Engine: steps pictures..oqface need no module change -> the frozen P2.4 step-4 module (engine 2.4.0, extra/items/,
# install_engine.py --engine v2-items) with its frozen EXTRA.REG; step flags needs EXTRA.PRX >= 2.5.0 (publishes the
# EXTRA.REG gate-flag ranges for the Jukebox gates) -> the frozen 2.5.0 module (extra/flags/, --engine v2-flags) and
# its frozen EXTRA.REG (built from tools/dlc/registry/sora.json: flag-range list, MIN_ENGINE 2.5.0).
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (sha256 checked first; NOSHA=1 skips).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
STEP=${1:?STEP = pictures | museum | oqface | flags}
case "$STEP" in pictures|museum|oqface|flags) ;; *) echo "unknown STEP $STEP"; exit 1;; esac
ORACLE=dumps/ULUS10566-P2-oracle-R4.iso
ORACLE_SHA=9d311d17a7739fee2c6768f0dce3e1703db587b7c0eefd5d5180e983eb92205f
OUT=${2:-dumps/ULUS10566-P23-$STEP.iso}
case "$(realpath -m "$OUT")" in
  "$(realpath "$ORACLE")"|"$(realpath dumps/ULUS10566.iso)") echo "refusing to write $OUT"; exit 1;;
esac
[ -e "$OUT" ] && { echo "$OUT exists: refusing to overwrite an ISO (pick a new name)"; exit 1; }
if [ "${NOSHA:-0}" != 1 ]; then
  got=$(sha256sum "$ORACLE" | cut -d' ' -f1)
  [ "$got" = "$ORACLE_SHA" ] || { echo "oracle sha256 $got != $ORACLE_SHA"; exit 1; }
  echo "oracle OK $ORACLE_SHA"
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if [ "$STEP" = flags ]; then
  # 2026-10-21 (P2.5 save-records helper): the flags module (engine 2.5.0 4e546662...) and its EXTRA.REG (74eeaa85...,
  # built from sora.json with the flag-range list) are FROZEN in extra/flags/ (install_engine.py --engine v2-flags), so
  # this step keeps giving P23-flags 39d82a75...8fb3 when the shared module / registry sources change later.
  ENGINE=v2-flags
  REG=tools/pkg/engine/extra/flags/EXTRA.REG
  [ "$(sha256sum "$REG" | cut -d' ' -f1)" = 74eeaa855d705420b50aec068cf1a40976aff5fd0ae2cf1140bbc84cafce06d8 ] || { echo "flags EXTRA.REG changed"; exit 1; }
  cp "$REG" "$tmp/EXTRA.REG"
else
  ENGINE=v2-items
  REG=tools/pkg/engine/extra/items/EXTRA.REG
  [ "$(sha256sum "$REG" | cut -d' ' -f1)" = 6f9a31fd88234c39435ef584d82c3985943db2e66933d2cba66ce7da53d7a0bc ] || { echo "items EXTRA.REG changed"; exit 1; }
  cp "$REG" "$tmp/EXTRA.REG"
fi
sha256sum "$tmp/EXTRA.REG" | cut -d' ' -f1 | sed 's/^/EXTRA.REG /'
python3 -I tools/pkg/engine/p24_stubs.py --selftest | tail -1
python3 -I tools/pkg/engine/patches/p23_lookups.py --selfcheck | tail -1
cp "$ORACLE" "$OUT"
chmod u+w "$OUT"
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2i | tail -1
python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" | tail -1
python3 -I tools/pkg/engine/patches/p23_lookups.py "$OUT" --upto "$STEP" | tail -1
python3 -I tools/pkg/engine/install_engine.py "$OUT" --engine "$ENGINE" --no-idx --reg "$tmp/EXTRA.REG" --no-sha | tail -2
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2i --dry | tail -1          # must say "already"
python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" --dry | tail -1             # must say "already"
python3 -I tools/pkg/engine/patches/p23_lookups.py "$OUT" --upto "$STEP" --dry | tail -1   # must say "already"
sha256sum "$OUT"
