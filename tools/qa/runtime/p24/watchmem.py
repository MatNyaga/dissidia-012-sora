"""Watch a memory range for changes (P2.4 step 1 debugging): snapshot [ADDR, ADDR+SIZE) once, then poll every
0.1 s and print each 4-byte word that changes (first change per word, then every 50th), skipping IGNORE ranges.
  python3 -I tools/qa/runtime/p24/watchmem.py PORT SECS ADDR SIZE [LO-HI ...]     (LO-HI = hex ranges to ignore)
"""
import base64
import json
import struct
import sys
import time

import websocket


def main():
    port, secs, addr, size = sys.argv[1], float(sys.argv[2]), int(sys.argv[3], 0), int(sys.argv[4], 0)
    ign = [tuple(int(x, 16) for x in r.split('-')) for r in sys.argv[5:]]
    ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=8, suppress_origin=True)

    def rd():
        out = b''
        for o in range(0, size, 0x8000):
            ws.send(json.dumps(dict(event='memory.read', address=addr + o, size=min(0x8000, size - o))))
            while True:
                r = json.loads(ws.recv())
                if r.get('event') in ('memory.read', 'error'):
                    break
            out += base64.b64decode(r.get('base64', ''))
        return out
    base = rd()
    seen = {}
    t0 = time.time()
    try:
        while time.time() - t0 < secs:
            cur = rd()
            for o in range(0, min(len(cur), len(base)) - 3, 4):
                if cur[o:o + 4] != base[o:o + 4]:
                    a = addr + o
                    if any(lo <= a < hi for lo, hi in ign):
                        continue
                    n = seen.get(a, 0) + 1
                    seen[a] = n
                    if n == 1 or n % 50 == 0:
                        print('%.2f 0x%08x %08x -> %08x (#%d)' % (time.time() - t0, a, struct.unpack_from('<I', base, o)[0],
                                                               struct.unpack_from('<I', cur, o)[0], n), flush=True)
            time.sleep(0.1)
    except Exception as e:  # noqa: BLE001
        print('%.2f stopped: %s' % (time.time() - t0, e), flush=True)
    print('changed words: %d' % len(seen), flush=True)


if __name__ == '__main__':
    main()
