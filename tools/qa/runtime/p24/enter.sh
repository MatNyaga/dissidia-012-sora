#!/bin/sh
# From the Battle Setup screen with the cursor on "Enter Battle": -> VS -> Opponent Info -> battle (one connection).
set -eu
python3 -I "$(dirname "$0")/navseq.py" "$PPORT" cross:8 cross:5 cross:20 shot=${TAG:-e}-battle
