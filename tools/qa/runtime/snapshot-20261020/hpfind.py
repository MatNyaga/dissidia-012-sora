"""find opponent HP in its status block; optional: set it. python3 -I hpfind.py CUR [NEW]"""
import base64, json, struct, sys, websocket
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=30, suppress_origin=True)
def call(ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'): return r
def rd(a, n): return base64.b64decode(call('memory.read', address=a, size=n).get('base64', ''))
def wr(a, b): call('memory.write', address=a, base64=base64.b64encode(b).decode())
F = json.load(open('exlab.json'))['31']
S = struct.unpack('<I', rd(F + 0x52C, 4))[0]
cur = int(sys.argv[1])
blk = rd(S, 0x200)
for o in range(0, 0x200, 4):
    i, = struct.unpack_from('<i', blk, o); f, = struct.unpack_from('<f', blk, o)
    if i == cur or abs(f - cur) < 0.5: print(hex(o), i, f)
if len(sys.argv) > 2:
    for o in range(0, 0x200, 4):
        i, = struct.unpack_from('<i', blk, o)
        if i == cur: wr(S + o, struct.pack('<i', int(sys.argv[2]))); print('set', hex(o))
