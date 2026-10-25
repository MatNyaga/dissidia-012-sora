#!/bin/bash
# P2.4 step 3 test disc (notes/phase2/P2.4-shield.md): Save the King's SHIELD (EXITEMS 0x089A8D24, R4's last user of
# EE_B) is in EXTRA.PRX (engine 2.3.0) now, on top of step 2 (TRI S0-S4, EE_HIT S5, HELM S6, EXRUN S7, Reflect C1/C2/
# C3/C7, C4 = fallback only, battle cave gone): XSTB v2 with the STUBS_V2S list (+ stub 20 ITEM_SHIELD -> abi_hash
# 0x3BC585AE), EBOOT 0x089A8D24-0x089A8D80 (SHIELD) and 0x089A8DE4-0x089A8F0C (EE_B + EE state) back to the clean
# words, EXTRA.REG without params.shield_pct (item_fx REFLECT_POWER is the one source), plus the P2.3 step-2 name
# rewrites, from a COPY of the frozen Phase-2 oracle.
#   tools/pkg/engine/build_p24_shield.sh [OUT.iso]          (default dumps/ULUS10566-P24-shield.iso)
#   NAMES=0 tools/pkg/engine/build_p24_shield.sh OUT.iso    (P2.4 only, without the P2.3 name rewrites)
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (its sha256 is checked first; NOSHA=1
# skips that). Steps: frozen extra/shield/EXTRA.REG (sha-checked), copy oracle -> OUT, p24_stubs.py --layout v2s (as
# v2r + the SHIELD site word 0x088079AC -> jal STUB_20 + the two freed ranges -> clean), p23_names.py (C1 + C2),
# install_engine.py --engine v2-shield --no-idx --reg, then "already" re-checks.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
ORACLE=dumps/ULUS10566-P2-oracle-R4.iso
ORACLE_SHA=9d311d17a7739fee2c6768f0dce3e1703db587b7c0eefd5d5180e983eb92205f
OUT=${1:-dumps/ULUS10566-P24-shield.iso}
NAMES=${NAMES:-1}
case "$(realpath -m "$OUT")" in
  "$(realpath "$ORACLE")"|"$(realpath dumps/ULUS10566.iso)") echo "refusing to write $OUT"; exit 1;;
esac
[ -e "$OUT" ] && { echo "$OUT exists: refusing to overwrite an ISO (pick a new name)"; exit 1; }
if [ "${NOSHA:-0}" != 1 ]; then
  got=$(sha256sum "$ORACLE" | cut -d' ' -f1)
  [ "$got" = "$ORACLE_SHA" ] || { echo "oracle sha256 $got != $ORACLE_SHA"; exit 1; }
  echo "oracle OK $ORACLE_SHA"
fi
# 2026-10-21 (P2.4 step 4): the step-3 module (engine 2.3.0 d5cc2cba...), its manifest/layout/sources and its EXTRA.REG
# (05affb0a...97c1, built from sora.json before params.crown_drain was retired and the start-owned item bit / SCALE
# aux record were added) are frozen in extra/shield/ (install_engine.py --engine v2-shield) and p24_stubs.py
# --layout v2s stays the step-3 layout, so this recipe still gives P24-shield 5267025c...9efb after the step-4 changes.
REG=tools/pkg/engine/extra/shield/EXTRA.REG
[ "$(sha256sum "$REG" | cut -d' ' -f1)" = 05affb0a9e760d5f7834ae40f9874384f2c78bfcda878e3787f16e37103597c1 ] || { echo "shield EXTRA.REG changed"; exit 1; }
python3 -I tools/pkg/engine/p24_stubs.py --selftest | tail -1
cp "$ORACLE" "$OUT"
chmod u+w "$OUT"
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2s | tail -1
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" | tail -1
fi
python3 -I tools/pkg/engine/install_engine.py "$OUT" --engine v2-shield --no-idx --reg "$REG" --no-sha | tail -2
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2s --dry | tail -1        # must say "already"
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" --dry | tail -1           # must say "already"
fi
sha256sum "$OUT"
