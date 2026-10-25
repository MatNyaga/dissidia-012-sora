#!/bin/bash
# P2.4 step 2 test disc (notes/phase2/P2.4-reflect.md): the battle-overlay Reflect cave (IS_SORA_EX, C1, C2, C3, C4, C7,
# HELM) is in EXTRA.PRX (engine 2.2.0) now, on top of step 1 (TRI S0-S4, EE_HIT S5, EXRUN S7): XSTB v2 with the
# STUBS_V2R list (stubs 6 and 8-12; C4 = EBOOT fallback only; step 1's temporary stubs 29-31 gone -> abi_hash
# 0x3B25613D), the cave removed from OVL_BATTLE_APP.ELF (back to the clean 1,596,312 B), plus the P2.3 step-2 name
# rewrites, from a COPY of the frozen Phase-2 oracle.
#   tools/pkg/engine/build_p24_reflect.sh [OUT.iso]          (default dumps/ULUS10566-P24-reflect.iso)
#   NAMES=0 tools/pkg/engine/build_p24_reflect.sh OUT.iso    (P2.4 only, without the P2.3 name rewrites)
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (its sha256 is checked first; NOSHA=1
# skips that). Steps: frozen extra/reflect/EXTRA.REG (sha-checked), copy oracle -> OUT, p24_stubs.py --layout v2r (EBOOT
# EXRUN range -> XSTB v2 header + REG block + REG_ROW, TRI range -> abi_hash + FN_PTR/STUB arrays + fallbacks, 3 EBOOT +
# 10 battle-overlay site words -> j/jal/&STUB_n, battle cave cut out of the overlay file + its ELF/ISO sizes back to the
# clean values), p23_names.py (C1 + C2), install_engine.py --engine v2-reflect --no-idx --reg, then "already" re-checks.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
ORACLE=dumps/ULUS10566-P2-oracle-R4.iso
ORACLE_SHA=9d311d17a7739fee2c6768f0dce3e1703db587b7c0eefd5d5180e983eb92205f
OUT=${1:-dumps/ULUS10566-P24-reflect.iso}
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
# 2026-10-21 (P2.4 step 3): the step-2 module (engine 2.2.0 666aa688...), its manifest/layout/sources and its EXTRA.REG
# (f27fd878...f72c, built from sora.json before params.shield_pct was retired) are frozen in extra/reflect/
# (install_engine.py --engine v2-reflect) and p24_stubs.py --layout v2r stays the step-2 layout, so this recipe still
# gives P24-reflect 48977859...49c5 after the step-3 changes.
REG=tools/pkg/engine/extra/reflect/EXTRA.REG
[ "$(sha256sum "$REG" | cut -d' ' -f1)" = f27fd878cfa9d15dc9e37730aa92b4659a74bc12d3482b8f002048f2eeaaf72c ] || { echo "reflect EXTRA.REG changed"; exit 1; }
python3 -I tools/pkg/engine/p24_stubs.py --selftest | tail -1
cp "$ORACLE" "$OUT"
chmod u+w "$OUT"
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2r | tail -1
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" | tail -1
fi
python3 -I tools/pkg/engine/install_engine.py "$OUT" --engine v2-reflect --no-idx --reg "$REG" --no-sha | tail -2
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2r --dry | tail -1        # must say "already"
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" --dry | tail -1           # must say "already"
fi
sha256sum "$OUT"
