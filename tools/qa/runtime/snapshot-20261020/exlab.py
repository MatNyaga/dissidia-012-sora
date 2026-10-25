"""EX lifecycle lab (one debugger connection). python3 -I exlab.py CMD [args]
 find                     -> locate Sora (33) + opponent, cache to exlab.json
 state                    -> one line of Sora state
 fill                     -> EX gauge = 10000
 tele                     -> put Sora 1.5 m in front of the opponent
 seq STEP...              -> buttons:frames / wait:frames / stick=x,y:frames, while logging state changes + EE_GIVE hits
 env BP=0 disables the EE_GIVE breakpoint (0x089a8e84)."""
import base64, json, os, struct, sys, time
import websocket
VT = 0x08B3A9A8; EE_GIVE = 0x089a8e84
C = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'exlab.json')
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=30, suppress_origin=True)
def call(ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') == 'cpu.stepping' and ev != 'cpu.stepping':
            STEP.append(r); continue
        if r.get('event') in (ev, 'error'):
            return r
STEP = []
def rd(a, n): return base64.b64decode(call('memory.read', address=a, size=n).get('base64', ''))
def wr(a, b): call('memory.write', address=a, base64=base64.b64encode(b).decode())
def u(a, f='<I'): return struct.unpack(f, rd(a, struct.calcsize(f)))[0]
def find():
    out = {}
    pat = struct.pack('<I', VT)
    for base in range(0x08800000, 0x0A000000, 0x40000):
        blk = rd(base, 0x40000)
        i = blk.find(pat)
        while i >= 0:
            if i % 4 == 0:
                f = base + i - 0x544
                obj = u(f + 0x2F8)
                if 0x08800000 <= obj < 0x0A000000:
                    out.setdefault(str(rd(obj + 6, 1)[0]), f)
            i = blk.find(pat, i + 1)
    json.dump(out, open(C, 'w')); return out
def fs():
    d = json.load(open(C)); s = d['33']; o = [v for k, v in d.items() if k != '33'][0]; return s, o
def st(f):
    g = u(f + 0x52C)
    return dict(m=u(f + 0x180, '<H'), ex=(rd(f + 0x5b2, 1)[0] & 4) >> 2, ex5a4=u(f + 0x5a4), gauge=round(u(g + 0x18, '<f'), 1),
                bc=round(u(f + 0xbc, '<f'), 3), g195=rd(f + 0x195, 1)[0] & 0x40, hp=u(f+0x4c4) if False else None)
def line(t, f, tag):
    s = st(f); print('%7.2f %s m%-5d ex%d 5a4=%x gauge=%-8s bc=%-6s 195&40=%x' % (t, tag, s['m'], s['ex'], s['ex5a4'], s['gauge'], s['bc'], s['g195']), flush=True)
cmd = sys.argv[1]
if cmd == 'find':
    print(find()); sys.exit()
S, O = fs()
if cmd == 'state':
    line(0, S, 'S'); line(0, O, 'O')
elif cmd == 'fill':
    wr(u(S + 0x52C) + 0x18, struct.pack('<f', 10000.0)); line(0, S, 'S')
elif cmd == 'tele':
    ox, oy, oz = struct.unpack('<3f', rd(O + 0x80, 12)); sx, sy, sz = struct.unpack('<3f', rd(S + 0x80, 12))
    dx, dz = ox - sx, oz - sz; n = max((dx*dx + dz*dz) ** 0.5, 1e-3)
    wr(S + 0x80, struct.pack('<3f', ox - dx/n*1.5, oy, oz - dz/n*1.5)); wr(S + 0x90, struct.pack('<3f', dx/n, 0, dz/n))
elif cmd == 'seq':
    bp = os.environ.get('BP', '1') == '1'
    if bp: call('cpu.breakpoint.add', address=EE_GIVE, enabled=True)
    t0 = time.time(); last = [None]
    def poll(sec):
        end = time.time() + sec
        while True:
            ws.settimeout(0.01)
            try:
                r = STEP.pop(0) if STEP else json.loads(ws.recv())
                if r.get('event') == 'cpu.stepping':
                    ws.settimeout(30)
                    g = call('cpu.getAllRegs'); reg = dict(zip(g['categories'][0]['registerNames'], g['categories'][0]['uintValues']))
                    print('%7.2f EE_GIVE a0 %x a1 %d ra %08x' % (time.time()-t0, reg['a0'], reg['a1'], reg['ra']), flush=True)
                    ws.send(json.dumps({'event': 'cpu.resume'}))
            except websocket.WebSocketTimeoutException:
                pass
            ws.settimeout(30)
            s = st(S); k = (s['m'], s['ex'], s['ex5a4'], s['gauge'] // (1000 if os.environ.get('FINE')!='1' else 1) if s['gauge']>600 else s['gauge']//(100 if os.environ.get('FINE')!='1' else 1), s['bc'], s['g195'])
            if k != last[0]: line(time.time()-t0, S, 'S'); last[0] = k
            if time.time() >= end: break
            time.sleep(0.03)
    try:
        for step in sys.argv[2:]:
            names, fr = step.rsplit(':', 1); sec = int(fr) / 60
            print('%7.2f > %s' % (time.time()-t0, step), flush=True)
            if names == 'wait': poll(sec)
            elif names.startswith('stick='):
                x, y = map(float, names[6:].split(',')); call('input.analog.send', stick='left', x=x, y=y); poll(sec); call('input.analog.send', stick='left', x=0, y=0)
            elif names.startswith('g='): wr(u(S + 0x52C) + 0x18, struct.pack('<f', float(names[2:]))); poll(sec)
            elif names == 'rev':
                end = time.time() + sec
                while time.time() < end:
                    m = u(S + 0x180, '<H')
                    if 500 <= m < 600 or 750 <= m < 800:
                        print('%7.2f hit motion %d -> R+square' % (time.time()-t0, m), flush=True)
                        call('input.buttons.send', buttons={'rtrigger': True, 'square': True}); poll(0.25); call('input.buttons.send', buttons={'rtrigger': False, 'square': False})
                        break
                    time.sleep(0.01)
                poll(0.1)
            elif names == 'tele':
                ox, oy, oz = struct.unpack('<3f', rd(O + 0x80, 12)); sx, sy, sz = struct.unpack('<3f', rd(S + 0x80, 12)); dx, dz = ox - sx, oz - sz; n = max((dx*dx + dz*dz) ** 0.5, 1e-3)
                wr(S + 0x80, struct.pack('<3f', ox - dx/n*1.5, oy, oz - dz/n*1.5)); wr(S + 0x90, struct.pack('<3f', dx/n, 0, dz/n)); poll(sec)
            elif names == 'fill': wr(u(S + 0x52C) + 0x18, struct.pack('<f', 10000.0)); poll(sec)
            else:
                b = names.split('+'); call('input.buttons.send', buttons={x: True for x in b}); poll(sec); call('input.buttons.send', buttons={x: False for x in b})
    finally:
        ws.settimeout(30)
        if bp: call('cpu.breakpoint.remove', address=EE_GIVE); ws.send(json.dumps({'event': 'cpu.resume'}))
        time.sleep(0.3)
ws.close()
