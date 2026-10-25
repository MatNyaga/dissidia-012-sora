#!/bin/sh
# FROM THE MAIN MENU (cursor on Story Mode; boot + Load of slot 2 (the 100 % save) by hand: the boot screens differ per
# profile, e.g. a Data Install notice, so a blind boot sequence drifts) -> Quick Battle 1-on-1 -> player P, CPU Sora ->
# Battle Setup with STAGE Order's Sanctuary (12/35) + STRENGTH (CPU) Minimal (1/9) set explicitly [+ CPU LEVEL 1].
# Usage: [CPU=cloud] nav_setup.sh sora|cloud [lv1] ; ends on the setup screen and saves a screenshot to CHECK before battle:
#        dumps/screens/p24/${TAG:-nav}-setup.png (WIN=0x... when several PPSSPP windows exist).
# Timings fit PPSSPP 1.20.4 (also STRICT=1 / interpreter). Enter battle afterwards with: p24rt.py press cross ...
set -eu
H=$(cd "$(dirname "$0")" && pwd)
R="python3 -I $H/p24rt.py"
who=${1:-sora}
GAP=${GAP:-0.5}; export GAP
$R press down cross; sleep 3; $R press cross; sleep 5                     # Battle Mode -> Quick Battle 1-on-1
if [ "$who" = cloud ]; then $R press down down down right right right right right up up left; else
  $R press down down down right right right right right; fi
sleep 1; $R press cross; sleep 2; $R press cross; sleep 4                 # player confirmed
# CPU=sora (default) | cloud (P2.4 step 2: Cloud attacks, Blade Beam projectile, Braver / Cross-Slash HP attacks)
if [ "${CPU:-sora}" = cloud ]; then $R press down down down right right right right right up up left; else
  $R press down down down right right right right right; fi
sleep 1; $R press cross; sleep 2; $R press cross; sleep 4
GAP=0.35 $R press down right right right right right right right right right right right down left left left left
if [ "${2:-}" = lv1 ]; then $R press down right; fi
sleep 1
sh $H/shot.sh ${TAG:-nav}-setup
