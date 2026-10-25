"""Single-step tracer (P2.4 step 1 debugging): wait for TRIGGER with ra == RA (module return address), then
cpu.stepInto up to N times, logging every pc (+ v0/a0/a1 at function entries) to find where execution goes.
  python3 -I tools/qa/runtime/p24/bpstep.py PORT SECS TRIGGER RA N
Removes its breakpoint and resumes at the end.
"""
import json
import sys
import time

import websocket


def main():
    port, secs, trig, ra_want, n = sys.argv[1], float(sys.argv[2]), int(sys.argv[3], 0), int(sys.argv[4], 0), int(sys.argv[5])
    ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=10, suppress_origin=True)

    def call(ev, t=10, **a):
        ws.send(json.dumps(dict(event=ev, **a)))
        ws.settimeout(t)
        while True:
            r = json.loads(ws.recv())
            if r.get('event') in (ev, 'error'):
                return r

    def regs():
        g = call('cpu.getAllRegs')
        return dict(zip(g['categories'][0]['registerNames'], g['categories'][0]['uintValues']))
    call('cpu.breakpoint.add', address=trig, enabled=True)
    t0 = time.time()
    try:
        while time.time() - t0 < secs:
            ws.settimeout(0.5)
            try:
                r = json.loads(ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            if r.get('event') != 'cpu.stepping':
                continue
            rr = regs()
            if ra_want and rr['ra'] != ra_want:
                ws.send(json.dumps({'event': 'cpu.resume'}))
                continue
            print('TRIGGER pc %08x ra %08x a0 %x a1 %x a2 %x a3 %x t0 %x sp %08x' % (
                rr['pc'], rr['ra'], rr['a0'], rr['a1'], rr['a2'], rr['a3'], rr['t0'], rr['sp']), flush=True)
            call('cpu.breakpoint.remove', address=trig)
            seen = {}
            for k in range(n):
                ws.send(json.dumps({'event': 'cpu.stepInto'}))
                ws.settimeout(10)
                while True:                      # stepInto answers with a cpu.stepping event
                    ev = json.loads(ws.recv())
                    if ev.get('event') in ('cpu.stepping', 'error'):
                        break
                pc = ev.get('pc') or regs()['pc']
                seen[pc] = seen.get(pc, 0) + 1
                if k < 400 or seen[pc] <= 2:
                    print('%5d %08x' % (k, pc), flush=True)
            top = sorted(seen.items(), key=lambda x: -x[1])[:20]
            print('most stepped: ' + ' '.join('%08x:%d' % x for x in top), flush=True)
            fin = regs()
            print('final regs ' + ' '.join('%s=%x' % (k, fin[k]) for k in ('pc', 'ra', 'v0', 'a0', 'a1', 'a2', 's0', 's1', 'sp')))
            break
    finally:
        try:
            call('cpu.breakpoint.remove', address=trig)
        except Exception:  # noqa: BLE001
            pass
        ws.send(json.dumps({'event': 'cpu.resume'}))
        time.sleep(0.5)
        ws.close()


if __name__ == '__main__':
    main()
