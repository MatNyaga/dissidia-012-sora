#!/bin/bash
# P2.4 step 1 test disc (TRI S0-S4 + EE_HIT S5 + EXRUN S7 + temporary EE_GUARD/EE_PROJ/TRI_HPROW stubs 29-31 through the
# XSTB v2 stub table in the freed TRI range; engine v2.1 + EXTRA.REG; plus the P2.3 step-2 name rewrites), from a COPY
# of the frozen Phase-2 oracle. notes/phase2/P2.4-tri.md.
#   tools/pkg/engine/build_p24_tri.sh [OUT.iso]          (default dumps/ULUS10566-P24-tri.iso)
#   NAMES=0 tools/pkg/engine/build_p24_tri.sh OUT.iso    (P2.4 only, without the P2.3 name rewrites)
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (its sha256 is checked first; NOSHA=1
# skips that). Steps: registry.py build sora.json -> EXTRA.REG, copy oracle -> OUT, p24_stubs.py --layout v2
# (EBOOT EXRUN range -> XSTB v2 header + REG block + REG_ROW, TRI range -> abi_hash + FN_PTR/STUB arrays + fallbacks,
# 10 battle-overlay words -> jal/&STUB_n), p23_names.py (C1 + C2), install_engine.py --engine v2-tri2 --no-idx --reg.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
ORACLE=dumps/ULUS10566-P2-oracle-R4.iso
ORACLE_SHA=9d311d17a7739fee2c6768f0dce3e1703db587b7c0eefd5d5180e983eb92205f
OUT=${1:-dumps/ULUS10566-P24-tri.iso}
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
# 2026-10-21 (P2.4 step 2): the tri2 module (engine 2.1.1 b13b3ae1...), its manifest/layout/sources and its EXTRA.REG
# (f27fd878...f72c) are frozen in extra/tri2/ (install_engine.py --engine v2-tri2) and p24_stubs.py --layout v2 stays
# the step-1 layout, so this recipe still gives P24-tri2 52f63297...ae6b after the step-2 changes. (P24-tri 197ebdf7...
# was built with engine 2.1.0, which is not kept as a module file; only its disc exists.)
REG=tools/pkg/engine/extra/tri2/EXTRA.REG
[ "$(sha256sum "$REG" | cut -d' ' -f1)" = f27fd878cfa9d15dc9e37730aa92b4659a74bc12d3482b8f002048f2eeaaf72c ] || { echo "tri2 EXTRA.REG changed"; exit 1; }
python3 -I tools/pkg/engine/p24_stubs.py --selftest | tail -1
cp "$ORACLE" "$OUT"
chmod u+w "$OUT"
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2 | tail -1
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" | tail -1
fi
python3 -I tools/pkg/engine/install_engine.py "$OUT" --engine v2-tri2 --no-idx --reg "$REG" --no-sha | tail -2
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2 --dry | tail -1          # must say "already"
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" --dry | tail -1             # must say "already"
fi
sha256sum "$OUT"
