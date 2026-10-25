#!/bin/bash
# Build EXTRA.PRX engine v2 from a module folder (Phase 3 P3.3, notes/phase3/P3.3-tables64.md; copy of the P2.14
# extra/pool/build.sh).
#   bash tools/pkg/engine/extra/pool/build.sh [SUFFIX] [OUTDIR]
# SUFFIX = p31 (default: this folder, engine 2.8.2), p31 (extra/p31/, 2.8.1), p3 (extra/p3/, 2.8.0, frozen), pool (extra/pool/, 2.7.0), roster (extra/roster/, 2.6.0) or flags
# (extra/flags/, 2.5.0): the others are rebuild checks.
# The frozen sources carry renamed files (extra_<S>.c, v2_<S>.c, beh_<S>.c, stub_abi_<S>.h, Makefile.v2.<S>); they are
# copied under their build names into a scratch folder inside the project (the toolchain container mounts the project)
# and built with tools/dlc/pspenv.sh. Nothing in the frozen folders is written. Prints the sha256 of the result.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../../../.." && pwd)
S=${1:-p32}
OUT=${2:-dumps/scratch-p33/build-$S}
F=tools/pkg/engine/extra/$S
case "$OUT" in dumps/scratch-*) ;; *) echo "OUTDIR must be under dumps/scratch-*" >&2; exit 2 ;; esac
cd "$ROOT"
rm -rf "$OUT"
mkdir -p "$OUT"
cp "$F/extra_$S.c" "$OUT/extra.c"
cp "$F/v2_$S.c" "$OUT/v2.c"
cp "$F/beh_$S.c" "$OUT/beh.c"
cp "$F/stub_abi_$S.h" "$OUT/stub_abi.h"
cp "$F/Makefile.v2.$S" "$OUT/Makefile.v2"
cp tools/pkg/engine/extra/exports_v2.exp "$OUT/exports_v2.exp"
tools/dlc/pspenv.sh make -s -C "$OUT" -f Makefile.v2 >/dev/null
sha256sum "$OUT/extra_v2.prx"
