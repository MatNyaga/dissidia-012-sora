#!/bin/bash
# P2.4 step 4 test disc (notes/phase2/P2.4-items.md): item ownership and the menu hooks of R4's EXITEMS (ENSURE,
# NEWGAME_GIVE, ELIG_MASK, ROWMASK, MENU_FIX, PICID3 / PICID0, PANEL_LIT) and the dead jump table (STASH, SCALE) are in
# EXTRA.PRX (engine 2.4.0) now, on top of step 3 (TRI S0-S4, EE_HIT S5, HELM S6, EXRUN S7, Reflect C1/C2/C3/C7, C4 =
# fallback only, SHIELD S20, battle cave + EE_B gone): XSTB v2 with the STUBS_V2I list (+ stubs 13-19, 21, 22, 24 ->
# abi_hash 0x2F2EAE84), 10 EBOOT + 3 menu-overlay site words -> j / jal STUB_n, the rest of EXITEMS (0x089A8B94-
# 0x089A8D24, 0x089A8D80-0x089A8DE4) and the dead jump table (0x089D1FB4-0x089D2084) back to the clean words,
# EXTRA.REG with the start-owned item bit, the aux EXPAGE + SCALE records and params.crown_drain retired (item_fx
# EX_DRAIN is the one source), plus the P2.3 step-2 name rewrites, from a COPY of the frozen Phase-2 oracle.
#   tools/pkg/engine/build_p24_items.sh [OUT.iso]          (default dumps/ULUS10566-P24-items.iso)
#   NAMES=0 tools/pkg/engine/build_p24_items.sh OUT.iso    (P2.4 only, without the P2.3 name rewrites)
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (its sha256 is checked first; NOSHA=1
# skips that). Steps: registry.py build sora.json -> EXTRA.REG, copy oracle -> OUT, p24_stubs.py --layout v2i,
# p23_names.py (C1 + C2), install_engine.py --engine v2 --no-idx --reg, then "already" re-checks.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
ORACLE=dumps/ULUS10566-P2-oracle-R4.iso
ORACLE_SHA=9d311d17a7739fee2c6768f0dce3e1703db587b7c0eefd5d5180e983eb92205f
OUT=${1:-dumps/ULUS10566-P24-items.iso}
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
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# 2026-10-21 (P2.3 lookups helper): the step-4 module (engine 2.4.0 69e02f65...), its manifest/layout/sources and its
# EXTRA.REG (6f9a31fd...a0bc, built from sora.json before the P2.3 flag-range list replaced the one-range gate-flag
# bitmap and MIN_ENGINE went to 2.5.0) are frozen in extra/items/ (install_engine.py --engine v2-items) and
# p24_stubs.py --layout v2i stays the step-4 layout, so this recipe still gives P24-items 807e09fc...1a0f.
REG=tools/pkg/engine/extra/items/EXTRA.REG
[ "$(sha256sum "$REG" | cut -d' ' -f1)" = 6f9a31fd88234c39435ef584d82c3985943db2e66933d2cba66ce7da53d7a0bc ] || { echo "items EXTRA.REG changed"; exit 1; }
cp "$REG" "$tmp/EXTRA.REG"
sha256sum "$tmp/EXTRA.REG" | cut -d' ' -f1 | sed 's/^/EXTRA.REG /'
python3 -I tools/pkg/engine/p24_stubs.py --selftest | tail -1
cp "$ORACLE" "$OUT"
chmod u+w "$OUT"
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2i | tail -1
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" | tail -1
fi
python3 -I tools/pkg/engine/install_engine.py "$OUT" --engine v2-items --no-idx --reg "$tmp/EXTRA.REG" --no-sha | tail -2
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2i --dry | tail -1        # must say "already"
if [ "$NAMES" = 1 ]; then
  python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" --dry | tail -1           # must say "already"
fi
sha256sum "$OUT"
