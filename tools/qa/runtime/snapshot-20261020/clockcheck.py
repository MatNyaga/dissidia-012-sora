"""Emulated CPU clock from vblank-wait spacing: breakpoint on the sceDisplayWaitVblankStartCB stub, cpu.status ticks
at each hit; min diff ~5.55 M = 333 MHz, ~3.70 M = 222 MHz. Also prints the game's clock state words.
Usage: python3 -I clockcheck.py PORT [N]"""
import json
import struct
import base64
import sys

import websocket

STUB = 0x089C5AC8


def call(ws, event, **a):
    ws.send(json.dumps(dict(event=event, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (event, 'error'):
            return r


def main():
    port, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 16
    ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=60, suppress_origin=True)
    r = call(ws, 'memory.read', address=0x089D5E80, size=8)
    print('state words 0x089D5E80/84 =', struct.unpack('<2i', base64.b64decode(r['base64'])))
    call(ws, 'cpu.breakpoint.add', address=STUB, enabled=True)
    ticks = []
    try:
        for _ in range(n + 1):
            while True:
                m = json.loads(ws.recv())
                if m.get('event') == 'cpu.stepping':
                    break
            ticks.append(call(ws, 'cpu.status')['ticks'])
            call(ws, 'cpu.resume')
    finally:
        call(ws, 'cpu.breakpoint.remove', address=STUB)
        st = call(ws, 'cpu.status')
        if st.get('stepping'):
            call(ws, 'cpu.resume')
    d = [b - a for a, b in zip(ticks, ticks[1:])]
    mn = min(d)
    print('vblank-wait diffs (ticks):', d)
    avg = sum(d) / len(d)
    print("min %d, mean %.0f ticks -> ~%.1f MHz (mean x 60)" % (mn, avg, avg * 60 / 1e6))


if __name__ == '__main__':
    main()
