import sys, struct, json
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', '..', 'scripts'))
import websocket, ppdbg
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=60, suppress_origin=True)
base, = struct.unpack('<I', ppdbg.read(ws, 0x089D712C, 4))
rec = base + 0x38F98
r = ppdbg.read(ws, rec, 0x778)
cnt, = struct.unpack('<I', ppdbg.read(ws, base + 0x39F34, 4))
lst = [struct.unpack_from('<HHH', r, 0x3EE + 6 * i) for i in range(150)]
ids = [e[0] for e in lst if e[0]]
print('base %08x rec %08x owner %d level %d marker %02x cards %d learned %d' % (base, rec, r[0], r[1], r[0x777], cnt, len(ids)))
print('ids', ' '.join('%04x' % i for i in ids))
print('cloud-ids', [hex(i) for i in ids if 0x0D00 <= i < 0x0E00])
