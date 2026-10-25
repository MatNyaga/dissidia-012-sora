"""Log battle BGM pick: break 0x0888B544, print mode *(a0+0x4C); 1 s later print *(s32)(a0+0x804). Removes bp on exit."""
import base64, json, signal, struct, sys, time, threading
import websocket
signal.signal(signal.SIGTERM, lambda *a: sys.exit('stopped'))
port, secs = sys.argv[1], float(sys.argv[2])
A = 0x0888B544
ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=90, suppress_origin=True)
def wait(ev):
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'):
            return r
def rd(addr, n):
    ws.send(json.dumps({'event': 'memory.read', 'address': addr, 'size': n}))
    return base64.b64decode(wait('memory.read').get('base64', ''))
ws.send(json.dumps({'event': 'cpu.breakpoint.add', 'address': A, 'enabled': True}))
t0 = time.time(); pend = []
ws.settimeout(0.2)
try:
    while time.time() - t0 < secs:
        now = time.time()
        for p in list(pend):
            if now >= p[0]:
                ws.settimeout(5)
                v = struct.unpack('<i', rd(p[1] + 0x804, 4))[0]
                print('%7.1f   +0x804 = %d' % (now - t0, v), flush=True)
                pend.remove(p); ws.settimeout(0.2)
        try:
            r = json.loads(ws.recv())
        except websocket.WebSocketTimeoutException:
            continue
        if r.get('event') != 'cpu.stepping':
            continue
        ws.settimeout(5)
        ws.send(json.dumps({'event': 'cpu.getAllRegs'}))
        g = wait('cpu.getAllRegs')
        reg = dict(zip(g['categories'][0]['registerNames'], g['categories'][0]['uintValues']))
        a0 = reg['a0']
        mode = struct.unpack('<I', rd(a0 + 0x4C, 4))[0]
        print('%7.1f HIT a0 %08x mode %d ra %08x' % (time.time() - t0, a0, mode, reg['ra']), flush=True)
        ws.send(json.dumps({'event': 'cpu.resume'}))
        pend.append((time.time() + 1.5, a0))
        ws.settimeout(0.2)
finally:
    ws.settimeout(5)
    ws.send(json.dumps({'event': 'cpu.breakpoint.remove', 'address': A}))
    ws.send(json.dumps({'event': 'cpu.resume'}))
    time.sleep(0.5); ws.close()
