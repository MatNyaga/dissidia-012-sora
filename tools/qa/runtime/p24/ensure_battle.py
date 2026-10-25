"""Wait until a battle is running (player 1 in a battle motion), pressing Cross every GAP s (default 12) while the game
still sits on a menu (VS / Opponent Info screens, when a slow machine swallowed a press of setup_enter.sh / enter.sh).
P2.4 step 3 (notes/phase2/P2.4-shield.md).  python3 -I tools/qa/runtime/p24/ensure_battle.py PORT [TIMEOUT=90]
Exit 0 = in battle, 1 = timeout. One debugger connection, <= 3 reads per poll. Refuses port 41335.
"""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402


def main():
    port = sys.argv[1]
    limit = float(sys.argv[2]) if len(sys.argv) > 2 else 90
    gap = float(os.environ.get('GAP', 12))
    ws = p24rt.connect(port)
    t0 = last = time.time()
    while time.time() - t0 < limit:
        f = p24rt.side0(ws)
        if f:
            m = struct.unpack('<H', p24rt.read(ws, f + 0x180, 2))[0]
            if m == 1:
                print('in battle after %.1f s (motion 1)' % (time.time() - t0))
                return 0
        if time.time() - last > gap:
            last = time.time()
            p24rt.call(ws, 'input.buttons.send', buttons={'cross': True})
            time.sleep(0.15)
            p24rt.call(ws, 'input.buttons.send', buttons={'cross': False})
            print('%.1f s: not in battle yet, Cross' % (time.time() - t0))
        time.sleep(0.5)
    print('timeout: no battle after %.0f s' % limit)
    return 1


if __name__ == '__main__':
    sys.exit(main())
