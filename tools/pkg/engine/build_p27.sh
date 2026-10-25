#!/bin/bash
# P2.7 test disc (notes/phase2/P2.7-capacity.md): the P2.5 disc recipe (build_p25.sh = build_p23.sh flags + the generic
# save records; P2.4 complete + P2.3 lookups + engine 2.5.0, all frozen module inputs) + P2.7 shared capacity:
#   tools/pkg/engine/patches/p27_words.py  ONE generic writer for the installer-computed words (rowgen tables +
#                                          immediates incl. the moved QB / select-grid rows = EBOOT GRD1 block, the
#                                          title-call tables, KEY_POOL; OXT + SRC1 roster columns)
#   tools/pkg/engine/patches/p27_grid.py   the relocation code: menu getter -> GRD1 rows, 34-entry cap GRID_CAP
# from a COPY of the frozen Phase-2 oracle.
#   tools/pkg/engine/build_p27.sh [OUT.iso] [REGISTRY ...]   (default dumps/ULUS10566-P27-capacity.iso, registry sora)
#   e.g. a scratch 34th-cell disc: tools/pkg/engine/build_p27.sh dumps/scratch-p27/t34.iso sora test34
#   (the code-image data follows the registry names; EXTRA.REG stays the frozen Sora file; container rows such as
#   grwp and the test fighter's files are NOT added: such a disc is for menu checks only, never pick owner 34)
# Refuses an existing OUT (never overwrites an ISO). The oracle is only read (sha256 checked by build_p23.sh).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
cd "$ROOT"
OUT=${1:-dumps/ULUS10566-P27-capacity.iso}
shift || true
REGS=("$@")
[ ${#REGS[@]} -gt 0 ] || REGS=(sora)
RARGS=()
for r in "${REGS[@]}"; do RARGS+=(--registry "$r"); done
[ -e "$OUT" ] && { echo "$OUT exists: refusing to overwrite an ISO (pick a new name)"; exit 1; }
python3 -I tools/pkg/engine/patches/p27_grid.py --selfcheck | tail -1
python3 -I tools/pkg/rowgen.py selftest | tail -1
python3 -I tools/pkg/engine/gen_limits.py
tools/pkg/engine/build_p25.sh "$OUT" "${REGS[@]}" | grep -v '^[0-9a-f]\{64\} '
python3 -I tools/pkg/engine/patches/p27_words.py "$OUT" "${RARGS[@]}" | tail -1
python3 -I tools/pkg/engine/patches/p27_grid.py "$OUT" | tail -1
python3 -I tools/pkg/engine/p24_stubs.py "$OUT" --layout v2i --dry | tail -1                 # must say "already"
python3 -I tools/pkg/engine/patches/p23_names.py "$OUT" --dry | tail -1                    # must say "already"
python3 -I tools/pkg/engine/patches/p23_lookups.py "$OUT" --upto flags "${RARGS[@]}" --dry | tail -1   # "already"
python3 -I tools/pkg/engine/patches/p25_saves.py "$OUT" "${RARGS[@]}" --dry | tail -1        # must say "already"
python3 -I tools/pkg/engine/patches/p27_words.py "$OUT" "${RARGS[@]}" --dry | tail -1        # must say "already"
python3 -I tools/pkg/engine/patches/p27_grid.py "$OUT" --dry | tail -1                       # must say "already"
sha256sum "$OUT"
