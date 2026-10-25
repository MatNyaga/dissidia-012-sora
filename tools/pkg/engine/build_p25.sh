#!/bin/bash
# P2.5 test disc (notes/phase2/P2.5-saves.md): the final P2.3 disc recipe (build_p23.sh flags = P2.4 complete + P2.3
# lookups + engine 2.5.0, all frozen inputs) + the generic save records of tools/pkg/engine/patches/p25_saves.py
# (SRC1 block in the TRI-range tail, GET_RECORD -> PKG_REC, dead FUN_088cb2c0 back to clean, OQ has-record ->
# REC_MARK, friend-card caps = REC_CAP), from a COPY of the frozen Phase-2 oracle.
#   tools/pkg/engine/build_p25.sh [OUT.iso] [REGISTRY ...]   (default dumps/ULUS10566-P25-saves.iso, registry sora)
#   e.g. a scratch pack-change disc: tools/pkg/engine/build_p25.sh dumps/scratch-p25-t34.iso sora test34
#   (only the save-record data follows the extra registry names; EXTRA.REG stays the frozen Sora file)
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (sha256 checked by build_p23.sh).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
OUT=${1:-dumps/ULUS10566-P25-saves.iso}
shift || true
REGS=("$@")
[ ${#REGS[@]} -gt 0 ] || REGS=(sora)
RARGS=()
for r in "${REGS[@]}"; do RARGS+=(--registry "$r"); done
[ -e "$OUT" ] && { echo "$OUT exists: refusing to overwrite an ISO (pick a new name)"; exit 1; }
python3 -I tools/pkg/engine/patches/p25_saves.py --selfcheck | tail -1
tools/pkg/engine/build_p23.sh flags "$OUT" | grep -v '^[0-9a-f]\{64\} '
python3 -I tools/pkg/engine/patches/p25_saves.py "$OUT" "${RARGS[@]}" | tail -1
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2i --dry | tail -1                 # must say "already"
python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" --dry | tail -1                    # must say "already"
python3 -I tools/pkg/engine/patches/p23_lookups.py "$OUT" --upto flags --dry | tail -1      # must say "already"
python3 -I tools/pkg/engine/patches/p25_saves.py "$OUT" "${RARGS[@]}" --dry | tail -1        # must say "already"
sha256sum "$OUT"
