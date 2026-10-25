#!/bin/sh
# From the post-battle menu (Return to Battle Setup / Rematch): Rematch -> VS -> Opponent Info -> battle intro.
# Same stage / CPU strength as the setup screen (check them on the screenshot of the first battle).
set -eu
R="python3 -I $(dirname "$0")/p24rt.py"
$R press down; sleep 1; $R press cross; sleep 7; $R press cross; sleep 3; $R press cross; sleep 13
