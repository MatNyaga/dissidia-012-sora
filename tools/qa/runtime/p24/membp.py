"""Memory write-breakpoint logger (P2.4 step 1 debugging): break on writes to [ADDR, ADDR+SIZE), log pc / ra / the
written area's words, resume; stop after SECS or QUIET seconds without a hit. Removes the breakpoint at the end.
  python3 -I tools/qa/runtime/p24/membp.py PORT SECS ADDR SIZE      (env QUIET, default 10; SKIP=n first hits not printed)
"""
import base64
import json
import os
import struct
import sys
import time

import websocket


def main():
    port, secs, addr, size = sys.argv[1], float(sys.argv[2]), int(sys.argv[3], 0), int(sys.argv[4], 0)
    quiet = float(os.environ.get('QUIET', 10))
    ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=10, suppress_origin=True)

    def call(ev, t=10, **a):
        ws.send(json.dumps(dict(event=ev, **a)))
        ws.settimeout(t)
        while True:
            r = json.loads(ws.recv())
            if r.get('event') in (ev, 'error'):
                return r
    print(call('memory.breakpoint.add', address=addr, size=size, read=False, write=True, change=False, enabled=True,
               log=False), flush=True)
    t0 = last = time.time()
    n = 0
    try:
        while time.time() - t0 < secs:
            ws.settimeout(0.5)
            try:
                r = json.loads(ws.recv())
            except websocket.WebSocketTimeoutException:
                if n and time.time() - last > quiet:
                    print('%.2f no hit for %.0f s' % (time.time() - t0, quiet), flush=True)
                    break
                continue
            if r.get('event') != 'cpu.stepping':
                continue
            n += 1
            last = time.time()
            g = call('cpu.getAllRegs')
            rr = dict(zip(g['categories'][0]['registerNames'], g['categories'][0]['uintValues']))
            if n > int(os.environ.get('SKIP', 0)):
                w = base64.b64decode(call('memory.read', address=addr, size=size).get('base64', ''))
                ws_ = struct.unpack('<%dI' % (len(w) // 4), w)
                print('%.2f #%d pc %08x ra %08x sp %08x  %s' % (time.time() - t0, n, rr['pc'], rr['ra'], rr['sp'],
                      ' '.join('%d:%x' % (i, v) for i, v in enumerate(ws_) if v)), flush=True)
            ws.send(json.dumps({'event': 'cpu.resume'}))
    finally:
        ws.settimeout(10)
        try:
            ws.send(json.dumps({'event': 'memory.breakpoint.remove', 'address': addr, 'size': size}))
            ws.send(json.dumps({'event': 'cpu.resume'}))
        except Exception:  # noqa: BLE001
            pass
        ws.close()


if __name__ == '__main__':
    main()
