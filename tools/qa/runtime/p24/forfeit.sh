#!/bin/sh
# In battle: Start -> Forfeit -> Yes -> post-battle menu (cursor on "Return to Battle Setup"). One debugger connection.
set -eu
python3 -I "$(dirname "$0")/navseq.py" "$PPORT" start:2 down:0.4 down:0.4 cross:1.5 left:0.5 cross:13
