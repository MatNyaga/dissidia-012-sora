"""blind battle driver: python3 -I drive.py FIGHTER_HEX STEP... ; steps: btn+btn:frames | fill:frames | wait:frames"""
import base64, json, struct, sys, time, websocket
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=30, suppress_origin=True)
def call(ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'): return r
def rd(a, n): return base64.b64decode(call('memory.read', address=a, size=n)['base64'])
def wr(a, b): call('memory.write', address=a, base64=base64.b64encode(b).decode())
F = int(sys.argv[1], 16)
for step in sys.argv[2:]:
    names, fr = step.rsplit(':', 1); sec = int(fr) / 60
    if names == 'fill':
        st = struct.unpack('<I', rd(F + 0x52C, 4))[0]; wr(st + 0x18, struct.pack('<f', 10000.0))
    elif names != 'wait':
        b = names.split('+'); call('input.buttons.send', buttons={x: True for x in b}); time.sleep(sec)
        call('input.buttons.send', buttons={x: False for x in b}); continue
    time.sleep(sec)
st = struct.unpack('<I', rd(F + 0x52C, 4))[0]
print('motion', struct.unpack('<H', rd(F + 0x180, 2))[0], 'ex flag', rd(F + 0x5b2, 1)[0] & 4, 'gauge', struct.unpack('<f', rd(st + 0x18, 4))[0])
