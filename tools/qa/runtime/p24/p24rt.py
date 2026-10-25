"""P2.4 step 0 runtime helper (PPSSPP remote debugger, disposable profile on port 41336 only).
notes/phase2/P2.4-exrun-pilot.md §4.

  python3 -I tools/qa/runtime/p24/p24rt.py side0 [PORT]            side-0 (player 1) fighter: address, owner, motion, EX
  python3 -I tools/qa/runtime/p24/p24rt.py fighters [PORT]         every fighter (vtable scan): address, owner, motion
  python3 -I tools/qa/runtime/p24/p24rt.py exfill [PORT]           RAM WRITE: side-0 fighter's EX gauge -> 10000 (assisted)
  python3 -I tools/qa/runtime/p24/p24rt.py exon [PORT]             hold R + Square 14 frames (enter EX Mode)
  python3 -I tools/qa/runtime/p24/p24rt.py regrow [PORT]           read the live REG_ROW words + REG block + dense rows and
                                                                   emulate REG_ROW for owners 0..70 (expect &slot for
                                                                   33..32+REG_COUNT, else 0)
  python3 -I tools/qa/runtime/p24/p24rt.py words [PORT]            live XSTB header / REG block / FN_PTR / stub / fallback
  python3 -I tools/qa/runtime/p24/p24rt.py press [PORT] BTN...     button presses (DUR env = frames, default 8)
  python3 -I tools/qa/runtime/p24/p24rt.py separate [PORT] [DIST]  RAM WRITE (assisted): move every other fighter to DIST
                                                                   (default 35) units from player 1, same bearing; so a
                                                                   CPU cannot interrupt a 3-4 s speed measurement
  sh tools/qa/runtime/p24/shot.sh NAME                             game-window screenshot -> dumps/screens/p24/NAME.png
  python3 -I tools/qa/runtime/p24/p24rt.py hpfull [PORT]           RAM WRITE (assisted): player 1 damage S+8 -> 0 (HP = S+0xC
                                                                   - S+8, S = *(F+0x52C)), so CPU hits cannot end the test
  python3 -I tools/qa/runtime/p24/p24rt.py place [PORT] PX PZ UX UZ DIST   RAM WRITE (assisted): player 1 to (PX, y, PZ)
                                                                   facing (UX, UZ), every other fighter DIST units ahead
                                                                   along (UX, UZ): the lock-on camera then looks along U
                                                                   and stick-up runs a clean straight line
Refuses port 41335 (Mat's own profile). Only `exfill`, `separate`, `hpfull` and `place` write game memory.
"""
import base64
import json
import os
import struct
import sys
import time

import websocket

VT = 0x08B3A9A8                 # fighter vtable (ppplay.py), fighter = hit - 0x544
SIDE_TABLE = 0x089D6A10         # *(u32)(*(u32)0x089D6A10 + 0x38) = side-0 fighter (P2.10 testkit §2.5)
XSTB, REG_ROW = 0x089A8B24, 0x089A8B60


def connect(port):
    if str(port) == '41335':
        sys.exit('refusing port 41335 (Mat\'s own PPSSPP profile)')
    for k in range(20):             # the debugger refuses a connection right after the previous one closed
        try:                        # (or accepts and never answers the handshake: retry with a short timeout)
            ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=8, suppress_origin=True)
            ws.settimeout(60)
            return ws
        except (ConnectionRefusedError, websocket.WebSocketTimeoutException):
            if k == 19:
                raise
            time.sleep(0.7)


def call(ws, ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'):
            return r


def read(ws, a, n):
    return base64.b64decode(call(ws, 'memory.read', address=a, size=n).get('base64', ''))


def u32(ws, a):
    return struct.unpack('<I', read(ws, a, 4))[0]


def fighter_info(ws, f):
    obj = u32(ws, f + 0x2F8)
    owner = read(ws, obj + 6, 1)[0] if 0x08800000 <= obj < 0x0A000000 else None
    b = read(ws, f, 0x5C0)
    return dict(addr=f, owner=owner, motion=struct.unpack_from('<H', b, 0x180)[0], ex=int(b[0x5B2] & 4 != 0),
                bc=struct.unpack_from('<f', b, 0xBC)[0])


def side0(ws):
    t = u32(ws, SIDE_TABLE)
    if not 0x08800000 <= t < 0x0A000000:
        return None
    f = u32(ws, t + 0x38)
    return f if 0x08800000 <= f < 0x0A000000 else None


def fighters(ws):
    out, pat = [], struct.pack('<I', VT)
    for base in range(0x08800000, 0x0A000000, 0x100000):
        blk = read(ws, base, 0x100000)
        i = blk.find(pat)
        while i >= 0:
            if i % 4 == 0:
                f = base + i - 0x544
                if fighter_info(ws, f)['owner'] is not None:
                    out.append(f)
            i = blk.find(pat, i + 1)
    return out


def emulate_reg_row(words, mem, a0):
    """the 12 REG_ROW words, interpreted for the instructions they contain (pilot layout) -> v0"""
    reg = {'a0': a0, 'zero': 0}
    pc = 0
    nxt = None
    steps = 0
    while steps < 40:
        steps += 1
        w = words[pc]
        op, rs, rt, rd, imm = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w & 0xFFFF
        simm = imm - 0x10000 if imm & 0x8000 else imm
        names = 'zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra'.split()
        g = lambda r: reg.get(names[r], 0) & 0xFFFFFFFF  # noqa: E731
        branch = None
        if op == 9:
            reg[names[rt]] = (g(rs) + simm) & 0xFFFFFFFF
        elif op == 15:
            reg[names[rt]] = imm << 16
        elif op == 35:
            reg[names[rt]] = mem((g(rs) + simm) & 0xFFFFFFFF)
        elif op == 4:
            if g(rs) == g(rt):
                branch = pc + 1 + simm
        elif op == 0 and w & 63 == 43:
            reg[names[rd]] = int(g(rs) < g(rt))
        elif op == 0 and w & 63 == 33:
            reg[names[rd]] = (g(rs) + g(rt)) & 0xFFFFFFFF
        elif op == 0 and w & 63 == 37:
            reg[names[rd]] = g(rs) | g(rt)
        elif op == 0 and w & 63 == 0:
            reg[names[rd]] = (g(rt) << (w >> 6 & 31)) & 0xFFFFFFFF
        elif op == 0 and w & 63 == 8 and rs == 31:
            return_after = True
            branch = 'ret'
        else:
            raise ValueError('unexpected word 0x%08x in REG_ROW' % w)
        if nxt is not None:             # we just ran a delay slot
            if nxt == 'ret':
                return reg.get('v0', 0) & 0xFFFFFFFF
            pc, nxt = nxt, None
            continue
        if branch is not None:
            nxt = branch
        pc += 1
    raise ValueError('REG_ROW did not return')


def main():
    cmd = sys.argv[1]
    if cmd == 'shot':
        sys.exit('use shot.sh')
    args = sys.argv[2:]
    port = args.pop(0) if args and args[0].isdigit() else os.environ.get('PPORT', '41336')   # PPORT: own instance
    ws = connect(port)
    if cmd == 'side0':
        f = side0(ws)
        print('side-0 fighter', fighter_info(ws, f) if f else None)
    elif cmd == 'fighters':
        for f in fighters(ws):
            print(fighter_info(ws, f))
    elif cmd == 'exfill':
        f = side0(ws)
        if not f:
            sys.exit('no side-0 fighter (in battle?)')
        g = u32(ws, f + 0x52C) + 0x18
        call(ws, 'memory.write', address=g, base64=base64.b64encode(struct.pack('<f', 10000.0)).decode())
        print('ASSISTED RAM write: side-0 fighter 0x%08X owner %s EX gauge -> %.1f' % (
            f, fighter_info(ws, f)['owner'], struct.unpack('<f', read(ws, g, 4))[0]))
    elif cmd == 'exon':
        call(ws, 'input.buttons.send', buttons={'rtrigger': True, 'square': True})
        time.sleep(14 / 60)
        call(ws, 'input.buttons.send', buttons={'rtrigger': False, 'square': False})
        time.sleep(0.5)
        f = side0(ws)
        print('R+Square sent; side-0', fighter_info(ws, f) if f else None)
    elif cmd == 'words':
        w = struct.unpack('<28I', read(ws, XSTB, 112))
        print('XSTB %s ver %d count %d fnptr 0x%08X stub 0x%08X fallback 0x%08X-0x%08X REG_PTR 0x%08X REG_COUNT %d '
              'FN_PTR[0] 0x%08X' % (struct.pack('<I', w[0]), w[1] & 0xFFFF, w[1] >> 16, w[2], w[3], w[4], w[5], w[6],
                                     w[7], w[8]))
        print('stub/fallback/REG_ROW words: ' + ' '.join('%08x' % x for x in w[9:]))
    elif cmd == 'regrow':
        words = list(struct.unpack('<12I', read(ws, REG_ROW, 48)))
        regp, regc = struct.unpack('<2I', read(ws, XSTB + 0x18, 8))
        cache = {}

        def mem(a):
            if a not in cache:
                cache[a] = u32(ws, a)
            return cache[a]
        bad = 0
        for owner in range(0, 71):
            v0 = emulate_reg_row(words, mem, owner)
            want = regp + 64 * (owner - 33) if 0 <= owner - 33 < regc else 0
            ok = v0 == want
            bad += not ok
            if owner in (0, 13, 32, 33, 34, 63, 64, 70) or not ok:
                slot = ' owner byte %d feat 0x%X' % struct.unpack('<BxH', read(ws, v0, 4)) if v0 else ''
                print('REG_ROW(%d) = 0x%08X %s%s' % (owner, v0, 'ok' if ok else 'WRONG (want 0x%08X)' % want, slot))
        print('REG_PTR 0x%08X REG_COUNT %d; REG_ROW words %s; 71 owners: %s' % (
            regp, regc, ' '.join('%08x' % x for x in words), 'PASS' if not bad else '%d WRONG' % bad))
    elif cmd == 'place':
        import math
        px, pz, ux, uz, dist = map(float, args[:5])
        n = math.hypot(ux, uz)
        ux, uz = ux / n, uz / n
        p = side0(ws)
        y = struct.unpack('<3f', read(ws, p + 0x80, 12))[1]
        call(ws, 'memory.write', address=p + 0x80, base64=base64.b64encode(struct.pack('<3f', px, y, pz)).decode())
        call(ws, 'memory.write', address=p + 0x90, base64=base64.b64encode(struct.pack('<3f', ux, 0, uz)).decode())
        for f in fighters(ws):
            if f != p:
                fy = struct.unpack('<3f', read(ws, f + 0x80, 12))[1]
                call(ws, 'memory.write', address=f + 0x80,
                     base64=base64.b64encode(struct.pack('<3f', px + dist * ux, fy, pz + dist * uz)).decode())
        print('ASSISTED RAM write: player 1 at (%.1f, %.1f) facing (%.2f, %.2f), others %.0f units ahead' % (
            px, pz, ux, uz, dist))
    elif cmd == 'hpfull':
        p = side0(ws)
        st = u32(ws, p + 0x52C)
        mx, dmg = u32(ws, st + 0xC), u32(ws, st + 8)
        call(ws, 'memory.write', address=st + 8, base64=base64.b64encode(struct.pack('<I', 0)).decode())
        print('ASSISTED RAM write: player 1 HP %d/%d -> %d/%d' % (mx - dmg, mx, mx - u32(ws, st + 8), mx))
    elif cmd == 'separate':
        import math
        dist = float(args[0]) if args else 35.0
        p = side0(ws)
        px, py, pz = struct.unpack('<3f', read(ws, p + 0x80, 12))
        for f in fighters(ws):
            if f == p:
                continue
            x, y, z = struct.unpack('<3f', read(ws, f + 0x80, 12))
            dx, dz = x - px, z - pz
            n = math.hypot(dx, dz) or 1.0
            nx, nz = px + dx / n * dist, pz + dz / n * dist
            call(ws, 'memory.write', address=f + 0x80, base64=base64.b64encode(struct.pack('<3f', nx, y, nz)).decode())
            print('ASSISTED RAM write: fighter 0x%08X (owner %s) moved %.1f -> %.1f units from player 1' % (
                f, fighter_info(ws, f)['owner'], n, dist))
    elif cmd == 'press':
        dur = int(os.environ.get('DUR', 8))
        for b in args:
            bs = b.split('+')
            call(ws, 'input.buttons.send', buttons={x: True for x in bs})
            time.sleep(dur / 60)
            call(ws, 'input.buttons.send', buttons={x: False for x in bs})
            time.sleep(float(os.environ.get('GAP', 0.5)))
        print('pressed', ' '.join(args))
    ws.close()


if __name__ == '__main__':
    main()
