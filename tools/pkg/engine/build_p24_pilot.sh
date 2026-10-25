#!/bin/bash
# !!! WARNING (2026-10-22, P2.10 kit): HISTORY ONLY - NEVER BUILD NEW WORK ON THIS RECIPE. !!!
# The frozen pilot module extra/pilot/extra_v2_pilot.prx (ceb2f4bb...) BREAKS THE 16-BYTE STACK RULE: beh_exrun calls
# the game's EX predicate FUN_08B34378 from C without the aligning thunk (psp-gcc keeps sp only 8-byte aligned; game
# code stores VFPU vectors on its stack with sv.q, which needs 16). That class of bug froze PPSSPP's JIT on P24-tri and
# is unsafe on real hardware (notes/phase2/P2.4-tri.md §8, notes/dlc.md §F 15). tools/qa/acceptance/stack_rule.py FAILS
# this module (notes/phase2/P2.10-kit-built.md §3). The disc P24-exrun (f5c2577c...) passed its runtime tests but is
# history, not shipped: keep this recipe only to reproduce that disc; new engine work starts from a current frozen
# recipe (extra/flags/ or later). Comment only: the recipe and every byte it reads are unchanged.
# P2.4 step 0 pilot disc (EXRUN through the XSTB stub table + engine v2 + EXTRA.REG), from a COPY of the frozen
# Phase-2 oracle. notes/phase2/P2.4-exrun-pilot.md.
#   tools/pkg/engine/build_p24_pilot.sh [OUT.iso]          (default dumps/ULUS10566-P24-exrun.iso)
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (its sha256 is checked first; NOSHA=1
# skips that). Steps: copy oracle -> OUT, p24_stubs.py --layout pilot (EBOOT EXRUN range -> pilot layout, overlay hook
# -> stub 0), install_engine.py --engine v2-pilot --no-idx --reg extra/pilot/EXTRA.REG (module + loader words).
# 2026-10-20 (P2.4 step 1): the pilot module, its manifest and the pilot's EXTRA.REG (e1437381...d081) are frozen in
# extra/pilot/ so this recipe still gives f5c2577c...a16e after the step-1 changes (module v2.1, registry aux records).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
ORACLE=dumps/ULUS10566-P2-oracle-R4.iso
ORACLE_SHA=9d311d17a7739fee2c6768f0dce3e1703db587b7c0eefd5d5180e983eb92205f
OUT=${1:-dumps/ULUS10566-P24-exrun.iso}
case "$(realpath -m "$OUT")" in
  "$(realpath "$ORACLE")"|"$(realpath dumps/ULUS10566.iso)") echo "refusing to write $OUT"; exit 1;;
esac
[ -e "$OUT" ] && { echo "$OUT exists: refusing to overwrite an ISO (pick a new name)"; exit 1; }
if [ "${NOSHA:-0}" != 1 ]; then
  got=$(sha256sum "$ORACLE" | cut -d' ' -f1)
  [ "$got" = "$ORACLE_SHA" ] || { echo "oracle sha256 $got != $ORACLE_SHA"; exit 1; }
  echo "oracle OK $ORACLE_SHA"
fi
REG=tools/pkg/engine/extra/pilot/EXTRA.REG
[ "$(sha256sum "$REG" | cut -d' ' -f1)" = e14373816c1d4969a161cda1e57698d9c04a5e712e1a9d42c87de6729fa5d081 ] || { echo "pilot EXTRA.REG changed"; exit 1; }
cp "$ORACLE" "$OUT"
chmod u+w "$OUT"
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout pilot
python3 -I tools/pkg/engine/install_engine.py "$OUT" --engine v2-pilot --no-idx --reg "$REG" --no-sha
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout pilot --dry | tail -1          # must say "already"
sha256sum "$OUT"
