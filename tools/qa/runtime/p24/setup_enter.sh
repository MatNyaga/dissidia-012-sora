#!/bin/sh
# From the post-battle menu (cursor on "Return to Battle Setup"): back to Battle Setup, screenshot of the setup screen
# as the proof of STAGE / STRENGTH (CPU) / LEVEL / TYPE for this battle ($SHOTDIR/${TAG}-setup.png, CHECK IT), then
# Enter Battle -> VS -> Opponent Info -> battle. One debugger connection (navseq.py). P2.4 step 2.
# Usage: PPORT=41337 SHOTDIR=... TAG=x setup_enter.sh
set -eu
H=$(cd "$(dirname "$0")" && pwd)
python3 -I $H/navseq.py "$PPORT" cross:7 shot=${TAG:-s}-setup cross:8 cross:5 cross:20 shot=${TAG:-s}-battle
