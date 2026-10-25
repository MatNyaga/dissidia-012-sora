"""P2.14 runtime helper (notes/phase2/P2.14-picture-pool.md): how many menu picture objects are free RIGHT NOW.
READ ONLY (PPSSPP remote debugger of YOUR disposable profile; port 41335 = Mat's own profile, refused).

  python3 -I tools/qa/runtime/p214/poolfree.py PORT [LABEL]       one line: ring size, free, in use, scene pool
  python3 -I tools/qa/runtime/p214/poolfree.py PORT LABEL --json  the same as JSON (for logs)

The menu manager (*(u32)0x089D7830 = 0x08B87E7C) keeps its picture objects in a ring of {object, next} nodes: free
head +0x1095C, tail +0x10960. Free = the run of non-empty nodes from the head; ring = nodes until the walk returns
to the head (270 on vanilla / engine <= 2.6.0, 270 + POOL_EXTRA with engine 2.7.0). Loaded pictures = the texture
list count +0xEBD0. Three menu scenes use their OWN object pool while they are open (Artifacts / network 730,
Museum collection + theater 480, multiplayer lobby 430: the manager's alloc hook +0x10968 is set) - then the line
says "scene pool" and the ring numbers are the global ring's (unchanged while that scene is open).
Also prints the engine 2.7.0 words POOL_HEAD 0x089A8B4C / POOL_LAST 0x089A8B50.
"""
import json
import os
import struct
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'p24'))
import p24rt as R  # noqa: E402

P_MGR, HEAD, TAIL, HOOK_A, TCOUNT = 0x089D7830, 0x1095C, 0x10960, 0x10968, 0xEBD0
POOL_HEAD, POOL_LAST = 0x089A8B4C, 0x089A8B50


class Pages:
    def __init__(self, ws):
        self.ws, self.c = ws, {}

    def u32(self, a):
        p = a & ~0xFFF
        if p not in self.c:
            self.c[p] = R.read(self.ws, p, 0x1000)
        return struct.unpack_from('<I', self.c[p], a - p)[0]


def measure(ws):
    m = Pages(ws)
    mgr = m.u32(P_MGR)
    h, t = m.u32(mgr + HEAD), m.u32(mgr + TAIL)
    n, ring, free, run = h, 0, 0, True
    while True:
        o = m.u32(n)
        if run and o:
            free += 1
        elif not o:
            run = False
        ring += 1
        n = m.u32(n + 4)
        if n == h or not 0x08800000 <= n < 0x0A000000 or ring > 4096:
            break
    return dict(mgr='%08x' % mgr, ring=ring, closed=n == h, free=free, used=ring - free, loaded=m.u32(mgr + TCOUNT),
                head='%08x' % h, tail='%08x' % t, scene_pool=m.u32(mgr + HOOK_A) != 0,
                pool_head='%08x' % m.u32(POOL_HEAD), pool_last='%08x' % m.u32(POOL_LAST))


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'):
        print(__doc__)
        return 0 if a else 2
    ws = R.connect(a[0])
    try:
        r = measure(ws)
    finally:
        ws.close()
    r['label'] = a[1] if len(a) > 1 and not a[1].startswith('--') else ''
    if '--json' in a:
        print(json.dumps(r, sort_keys=True))
    else:
        print('%s ring %d%s free %d used %d (texture list %d)%s POOL_HEAD %s POOL_LAST %s' % (
            (r['label'] + ':') if r['label'] else '', r['ring'], '' if r['closed'] else ' (NOT CLOSED)', r['free'],
            r['used'], r['loaded'], ' [scene pool active]' if r['scene_pool'] else '', r['pool_head'], r['pool_last']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
