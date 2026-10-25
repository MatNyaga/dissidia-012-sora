"""Force a win: foe HP -> 1, player next to foe, press square until win pose (1200); screenshots for subtitles."""
import base64, json, struct, sys, time, subprocess, os
import websocket
port, opp, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
os.makedirs(out, exist_ok=True)
for _i in range(10):
    try:
        ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=10, suppress_origin=True); break
    except Exception as e:
        print('retry', e); time.sleep(3)
def wait(ev):
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'): return r
def read(a, n):
    ws.send(json.dumps({'event': 'memory.read', 'address': a, 'size': n})); return base64.b64decode(wait('memory.read').get('base64', ''))
def write(a, b):
    ws.send(json.dumps({'event': 'memory.write', 'address': a, 'base64': base64.b64encode(b).decode()})); wait('memory.write')
mot = lambda f: struct.unpack('<H', read(f + 0x180, 2))[0]
st = lambda f: struct.unpack('<I', read(f + 0x52C, 4))[0]
ws.send(json.dumps({'event': 'cpu.stepping'})); wait('cpu.stepping')
VT = struct.pack('<I', 0x08B3A9A8); cands = []
for base in range(0x08800000, 0x0A000000, 0x100000):
    blk = read(base, 0x100000); i = blk.find(VT)
    while i >= 0:
        if i % 4 == 0:
            fa = base + i - 0x544; obj = struct.unpack('<I', read(fa + 0x2F8, 4))[0]
            if 0x08800000 <= obj < 0x0A000000: cands.append((fa, read(obj + 6, 1)[0], mot(fa)))
        i = blk.find(VT, i + 1)
ws.send(json.dumps({'event': 'cpu.resume'})); wait('cpu.resume')
print('candidates', [(hex(x), o, m) for x, o, m in cands])
live = [c for c in cands if c[2] not in (1200, 1210, 0xFFFF)]
p = next(c[0] for c in live if c[1] == 33); f = next(c[0] for c in live if c[1] == opp and c[0] != p)
s = st(f); dmg, mx = struct.unpack('<ii', read(s + 8, 8)); print('foe hp', mx - dmg, 'of', mx)
write(s + 8, struct.pack('<i', mx - 1)); write(st(p) + 0x14, struct.pack('<HH', 500, 500))
ox, oy, oz = struct.unpack('<3f', read(f + 0x80, 12)); sx, sy, sz = struct.unpack('<3f', read(p + 0x80, 12))
dx, dz = ox - sx, oz - sz; n = max((dx * dx + dz * dz) ** .5, 1e-3)
write(p + 0x80, struct.pack('<3f', ox - dx / n * 0.8, oy, oz - dz / n * 0.8)); write(p + 0x90, struct.pack('<3f', dx / n, 0, dz / n))
win = subprocess.run(['xwininfo', '-root', '-tree'], capture_output=True, text=True, env=dict(os.environ, DISPLAY=':0')).stdout
win = next(ln.split()[0] for ln in win.splitlines() if 'duodecim' in ln.lower())
t0 = time.time(); k = 0
while time.time() - t0 < 25:
    m = mot(p)
    if m != 1200 and time.time() - t0 < 12:
        ws.send(json.dumps({'event': 'input.buttons.press', 'button': 'square', 'duration': 12})); time.sleep(0.5)
    if m == 1200 or time.time() - t0 > 12:
        subprocess.Popen(['import', '-window', win, '-resize', '50%', '%s/w%02d_m%d.png' % (out, k, m)], env=dict(os.environ, DISPLAY=':0')); k += 1; time.sleep(0.7)
print('motions end', mot(p), mot(f), 'shots', k)
