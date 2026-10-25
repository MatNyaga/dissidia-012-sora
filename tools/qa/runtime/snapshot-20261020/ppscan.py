"""ppscan.py PORT find VALUE [prev.json] -> candidates u32 == VALUE (intersect with prev); write ADDR VALUE"""
import json, struct, sys, base64
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', '..', 'scripts'))
import websocket, ppdbg
ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % sys.argv[1], timeout=90, suppress_origin=True)
if sys.argv[2] == 'find':
    v = int(sys.argv[3]); prev = set(json.load(open(sys.argv[4]))) if len(sys.argv) > 4 else None
    out = []
    if prev is not None:
        for a in sorted(prev):
            if struct.unpack('<I', ppdbg.read(ws, a, 4))[0] == v: out.append(a)
    else:
        for base in range(0x08800000, 0x0A000000, 0x40000):
            b = ppdbg.read(ws, base, 0x40000)
            for i in range(0, len(b), 4):
                if struct.unpack_from('<I', b, i)[0] == v: out.append(base + i)
    json.dump(out, open('%s/ppscan.json' % __import__('os').environ.get('TMPDIR', '/tmp'), 'w'))
    print(len(out), [hex(a) for a in out[:20]])
elif sys.argv[2] == 'write':
    a, v = int(sys.argv[3], 0), int(sys.argv[4], 0)
    print(ppdbg.call(ws, 'memory.write', address=a, base64=base64.b64encode(struct.pack('<I', v)).decode()))
