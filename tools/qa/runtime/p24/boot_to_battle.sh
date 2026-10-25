#!/bin/sh
# P2.4 step 1 runtime: from a FRESH boot of a disc in the isolated profile (launch_isolated.sh with PORT=...) to a
# Quick Battle 1-on-1: the 100 % save (slot 2), player WHO (sora|cloud, nav_setup.sh), CPU Sora, STAGE Order's
# Sanctuary 12/35 + STRENGTH (CPU) Minimal 1/9 set explicitly, CPU LEVEL 1. Screenshots: $SHOTDIR/${TAG}-*.png
# (the setup screen is the proof of the settings; CHECK IT). Usage: PPORT=41338 SHOTDIR=... TAG=x boot_to_battle.sh sora
set -eu
H=$(cd "$(dirname "$0")" && pwd)
R="python3 -I $H/p24rt.py"
who=${1:-sora}
T=${TAG:-b}
$R press cross; sleep 6                                   # autosave notice
$R press start; sleep 9                                   # logo
$R press start; sleep 4                                   # title -> Load
$R press down; sleep 1.5; sh $H/shot.sh $T-load
$R press cross; sleep 2; $R press cross; sleep 7          # load slot 2 (the 100 % save)
sh $H/shot.sh $T-menu
TAG=$T sh $H/nav_setup.sh "$who" lv1
$R press up up up; sleep 1; $R press cross; sleep 8       # Enter Battle -> VS
$R press cross; sleep 5                                   # -> Opponent Info
$R press cross; sleep 20                                  # -> battle
sh $H/shot.sh $T-battle
$R fighters
