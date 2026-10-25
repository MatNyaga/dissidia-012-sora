import base64, json, struct, websocket
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=20, suppress_origin=True)
def call(ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'): return r
def rd(a, n): return base64.b64decode(call('memory.read', address=a, size=n)['base64'])
obj = struct.unpack('<I', rd(0x089D73FC, 4))[0]
base = struct.unpack('<I', rd(obj, 4))[0]
hdr = rd(base, 8); n = struct.unpack_from('<I', hdr, 4)[0]
print('obj %08x base %08x hdr %s count %d' % (obj, base, hdr[:4], n))
d = rd(base + 8, n * 0x1C)
for i in range(n):
    r = d[i*0x1C:(i+1)*0x1C]
    print(i, r.hex(' ', 2), 'owner', r[2])
