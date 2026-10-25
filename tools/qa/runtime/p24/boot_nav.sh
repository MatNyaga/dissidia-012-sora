#!/bin/sh
# Fresh boot -> Quick Battle 1-on-1 in ONE debugger connection per phase (navseq.py; P2.4 step 2: PPSSPP's debugger
# server wedged after many short connections). Same presses as boot_to_battle.sh + nav_setup.sh: the 100 % save (slot 2),
# player Sora, CPU = $CPU (sora | lightning | cloud), STAGE Order's Sanctuary 12/35 + STRENGTH Minimal 1/9 set
# explicitly, CPU LEVEL 1, TYPE = $TYPE (random | vicious). PLAYER / CPU = testfighter (P2.10 dry run, 2026-10-22):
# the owner-34 cell = 8th bottom cell (one more right than Sora; visible only with flag 3200 = p25rt.py flag, assisted). Screenshots $SHOTDIR/${TAG}-{load,menu,setup,battle}.png:
# CHECK the setup one. Usage: PPORT=41337 SHOTDIR=... TAG=x [CPU=lightning] [TYPE=vicious] boot_nav.sh
set -eu
H=$(cd "$(dirname "$0")" && pwd)
N="python3 -I $H/navseq.py $PPORT"
T=${TAG:-b}
$N cross:6 start:9 start:4 down:1.5 shot=$T-load cross:2 cross:7 shot=$T-menu
case "${PLAYER:-sora}" in
  sora) $N down:0.5 cross:3 cross:5 down down down right right right right right:1 cross:2 cross:4;;
  testfighter) $N down:0.5 cross:3 cross:5 down down down right right right right right right:1 cross:2 cross:4;;
esac
case "${CPU:-sora}" in
  sora) $N down down down right right right right right:1 cross:2 cross:4;;
  testfighter) $N down down down right right right right right right:1 cross:2 cross:4;;
  cloud) $N down down down right right right right right up up left:1 cross:2 cross:4;;
  lightning) $N sleep=1 cross:2 cross:4;;
esac
$N down:1.0 right:0.5 right:0.5 right:0.5 right:0.5 right:0.5 right:0.5 right:0.5 right:0.5 right:0.5 \
   right:0.5 right:0.5 down:0.5 left:0.5 left:0.5 left:0.5 left:0.5 down:0.5 right:0.5
if [ "${TYPE:-random}" = vicious ]; then $N down:0.4 left:0.4 up:0.4; fi
$N up:0.4 up:0.4 up:0.4 sleep=1 shot=$T-setup
