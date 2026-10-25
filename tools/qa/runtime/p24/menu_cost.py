"""Per-frame CPU cost of menu ACTIONS (P2.4 step 4, notes/phase2/P2.4-items.md §6): one debugger connection, the
vblank-wait method of tools/qa/runtime/snapshot-20261020/frames.py (break at the sceDisplayWaitVblankStart(CB) stubs,
runUntil ra; busy = ticks from one return to the next wait), but a button is pressed (held DUR frames) at the start of
each step, so the frames that build a list / redraw a screen are measured, not an idle screen.

  python3 -I tools/qa/runtime/p24/menu_cost.py PORT [--status ADDR] STEP [STEP ...]
  STEP = BUTTON[:FRAMES]   press BUTTON (cross / down / square / rtrigger ... or 'none'), measure FRAMES vblank waits
                           (default 40; 2 waits = 1 game frame at 30 fps)
Prints per step: max / median / sum busy ticks of the window and, with --status (engine v2 status block address,
from find_status.py), the stub_calls deltas of stubs 13-24 over that step. Refuses port 41335. Reads only.
"""
import base64
import json
import statistics
import struct
import sys

import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402  (connect with retries: the debugger server sometimes wedges on a handshake)

STUBS = [0x089C5AD0, 0x089C5AC8]
NAMES = {13: 'ENSURE', 14: 'NEWGAME', 15: 'ELIG', 16: 'ROWMASK', 17: 'MENU_FIX', 18: 'PICID3', 19: 'PICID0',
         21: 'STASH', 22: 'SCALE', 24: 'PANEL_LIT'}


def main():
    a = sys.argv[1:]
    port = a.pop(0)
    if port == '41335':
        sys.exit('refusing port 41335 (Mat\'s own profile)')
    st = None
    if a and a[0] == '--status':
        st = int(a[1], 16)
        a = a[2:]
    ws = p24rt.connect(port)

    def send(ev, **k):
        ws.send(json.dumps(dict(event=ev, **k)))

    def wait(*evs):
        while True:
            r = json.loads(ws.recv())
            if r.get('event') in evs + ('error',):
                return r

    def call(ev, **k):
        send(ev, **k)
        return wait(ev)

    def calls():
        if st is None:
            return None
        b = base64.b64decode(call('memory.read', address=st + 0xC0, size=0x80)['base64'])
        return struct.unpack('<32I', b)

    def bps(on):
        for s in STUBS:
            call('cpu.breakpoint.update', address=s, enabled=on)

    for s in STUBS:
        call('cpu.breakpoint.add', address=s, enabled=False)
    try:
        for step in a:
            btn, _, n = step.partition(':')
            n = int(n or 40)
            c0 = calls()
            hits, rets = [], []
            bps(True)
            if btn != 'none':
                call('input.buttons.send', buttons={btn: True})
            for i in range(n + 1):
                r = wait('cpu.stepping')
                hits.append(r['ticks'])
                if i == 8 and btn != 'none':
                    call('input.buttons.send', buttons={btn: False})
                ra = call('cpu.getReg', name='ra')['uintValue']
                bps(False)
                send('cpu.runUntil', address=ra)
                rets.append(wait('cpu.stepping')['ticks'])
                bps(i < n)
                send('cpu.resume')
            bps(False)
            busy = [hits[i + 1] - rets[i] for i in range(n)]
            c1 = calls()
            d = '' if c0 is None else '  calls ' + (', '.join('%s +%d' % (NAMES[k], c1[k] - c0[k]) for k in NAMES
                                                              if c1[k] != c0[k]) or 'none')
            print('%-14s frames %d  busy max %d  median %d  sum %d%s' % (
                step, n, max(busy), statistics.median(busy), sum(busy), d))
    finally:
        for s in STUBS:
            call('cpu.breakpoint.remove', address=s)
        send('cpu.resume')
        ws.close()


if __name__ == '__main__':
    main()
