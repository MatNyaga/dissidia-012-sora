"""add an owner-33 row to the grwp RAM table (live test of the fix)"""
import base64, json, struct, websocket
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=20, suppress_origin=True)
def call(ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'): return r
def rd(a, n): return base64.b64decode(call('memory.read', address=a, size=n)['base64'])
def wr(a, b): call('memory.write', address=a, base64=base64.b64encode(b).decode())
obj = struct.unpack('<I', rd(0x089D73FC, 4))[0]
base = struct.unpack('<I', rd(obj, 4))[0] if obj else 0
print('obj %08x base %08x' % (obj, base))
n = struct.unpack('<I', rd(base + 4, 4))[0]
rows = rd(base + 8, n * 0x1C)
owners = [struct.unpack_from('<H', rows, i * 0x1C + 2)[0] for i in range(n)]
print('count', n, 'has33', 33 in owners)
if 33 not in owners:
    cloud = rows[owners.index(13) * 0x1C:(owners.index(13) + 1) * 0x1C]
    new = struct.pack('<HH', n, 33) + cloud[4:]
    wr(base + 8 + n * 0x1C, new); wr(base + 4, struct.pack('<I', n + 1))
    print('added', new.hex(' ', 2))
