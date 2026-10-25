"""Breakpoint trace (P2.4 step 1 debugging): wait for the first hit of TRIGGER whose register REG == VALUE, then
break on every address in ADDRS and log pc / ra / a0-a3 / v0 per hit (resuming each time) until QUIET seconds pass
without a hit or SECS end; then print cpu.status. All breakpoints are removed at the end (also on SIGTERM).
  python3 -I tools/qa/runtime/p24/bptrace.py PORT SECS TRIGGER REG VALUE ADDR [ADDR ...]   (env QUIET, default 8)
"""
import json
import os
import signal
import sys
import time

import websocket


def main():
    signal.signal(signal.SIGTERM, lambda *a: sys.exit('stopped'))
    port, secs, trig, reg, val = sys.argv[1], float(sys.argv[2]), int(sys.argv[3], 0), sys.argv[4], int(sys.argv[5], 0)
    addrs = [int(a, 0) for a in sys.argv[6:]]
    quiet = float(os.environ.get('QUIET', 8))
    ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=10, suppress_origin=True)
    pending = []

    def send(ev, **a):
        ws.send(json.dumps(dict(event=ev, **a)))

    def wait(ev, t=10):
        ws.settimeout(t)
        while True:
            r = json.loads(ws.recv())
            if r.get('event') == 'cpu.stepping' and ev != 'cpu.stepping':
                pending.append(r)
                continue
            if r.get('event') in (ev, 'error'):
                return r
    send('cpu.breakpoint.add', address=trig, enabled=True)
    wait('cpu.breakpoint.add')
    t0 = time.time()
    armed = False
    last = time.time()
    active = [trig]
    try:
        while time.time() - t0 < secs:
            try:
                r = pending.pop(0) if pending else wait('cpu.stepping', 0.5)
            except websocket.WebSocketTimeoutException:
                if armed and time.time() - last > quiet:
                    print('%.2f no hit for %.0f s' % (time.time() - t0, quiet), flush=True)
                    break
                continue
            send('cpu.getAllRegs')
            g = wait('cpu.getAllRegs')
            rr = dict(zip(g['categories'][0]['registerNames'], g['categories'][0]['uintValues']))
            pc = rr.get('pc', r.get('pc', 0))
            if not armed:
                if rr.get(reg) == val:
                    armed = True
                    print('%.2f TRIGGER pc %08x %s=%x ra %08x' % (time.time() - t0, pc, reg, val, rr['ra']), flush=True)
                    send('cpu.breakpoint.remove', address=trig)
                    wait('cpu.breakpoint.remove')
                    active = list(addrs)
                    for a in addrs:
                        send('cpu.breakpoint.add', address=a, enabled=True)
                        wait('cpu.breakpoint.add')
                    last = time.time()
            else:
                last = time.time()
                print('%.2f pc %08x ra %08x a0 %x a1 %x a2 %x a3 %x v0 %x sp %08x' % (
                    time.time() - t0, pc, rr['ra'], rr['a0'], rr['a1'], rr['a2'], rr['a3'], rr['v0'], rr['sp']),
                    flush=True)
                if os.environ.get('ALLREGS') == 'gpr':
                    print('    ' + ' '.join('%s=%x' % (k, rr[k]) for k in ('s0', 's1', 's2', 's3', 's4', 't0', 't8', 't9', 'v1', 'at')), flush=True)
                elif os.environ.get('ALLREGS'):
                    print('    ' + ' '.join('%s=%x' % (k, v) for k, v in rr.items()), flush=True)
                    for cat in g['categories'][1:3]:
                        vals = cat.get('uintValues') or []
                        print('    %s: %s' % (cat.get('name'), ' '.join('%s=%x' % (n, v) for n, v in
                                                                        zip(cat['registerNames'], vals))[:900]), flush=True)
            send('cpu.resume')
    finally:
        ws.settimeout(10)
        for a in active:
            try:
                send('cpu.breakpoint.remove', address=a)
            except Exception:  # noqa: BLE001
                pass
        try:
            send('cpu.resume')
            send('cpu.status')
            print('status', wait('cpu.status', 15), flush=True)
        except Exception as e:  # noqa: BLE001
            print('status: no answer (%s)' % e, flush=True)
        ws.close()


if __name__ == '__main__':
    main()
