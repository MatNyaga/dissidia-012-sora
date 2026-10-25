"""ppw.py PORT SECS MAXHITS ADDR... ; env PRESS='cross,wait2,cross' presses (1 s after start). Logs pc ra a0-a3 t0-t1 s0-s3."""
import json, os, sys, time, websocket
def wait(ws, ev):
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'):
            return r
port, secs, mx = sys.argv[1], float(sys.argv[2]), int(sys.argv[3])
addrs = [int(a, 0) for a in sys.argv[4:]]
ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=2, suppress_origin=True)
for a in addrs:
    ws.send(json.dumps({'event': 'cpu.breakpoint.add', 'address': a, 'enabled': True}))
presses = [p for p in os.environ.get('PRESS', '').split(',') if p]
t_next = time.time() + 1
end = time.time() + secs; n = 0
try:
    while time.time() < end and n < mx:
        if presses and time.time() >= t_next:
            p = presses.pop(0)
            if p.startswith('wait'):
                t_next = time.time() + float(p[4:])
            else:
                ws.send(json.dumps({'event': 'input.buttons.press', 'button': p, 'duration': 8}))
                print('pressed', p, flush=True); t_next = time.time() + 0.6
        try:
            r = json.loads(ws.recv())
        except websocket.WebSocketTimeoutException:
            continue
        if r.get('event') != 'cpu.stepping':
            continue
        ws.send(json.dumps({'event': 'cpu.getAllRegs'}))
        g = wait(ws, 'cpu.getAllRegs')
        reg = dict(zip(g['categories'][0]['registerNames'], g['categories'][0]['uintValues']))
        print('%.2f pc=%08x ra=%08x a0=%08x a1=%08x a2=%08x a3=%08x t0=%08x t1=%08x s0=%08x s1=%08x' % (
            time.time() % 1000, reg.get('pc', 0), reg['ra'], reg['a0'], reg['a1'], reg['a2'], reg['a3'], reg['t0'], reg['t1'], reg['s0'], reg['s1']), flush=True)
        n += 1
        ws.send(json.dumps({'event': 'cpu.resume'}))
finally:
    for a in addrs:
        ws.send(json.dumps({'event': 'cpu.breakpoint.remove', 'address': a}))
    ws.send(json.dumps({'event': 'cpu.resume'}))
    time.sleep(0.5)
