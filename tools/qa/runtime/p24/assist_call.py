"""P2.10 B7: call the side-0 fighter's assist in battle (B7 re-run, 2026-10-22).

  python3 -I tools/qa/runtime/p24/assist_call.py PORT circle|square TAG [air] [nofill]

The assist is called with L + Circle (Bravery, uses one stock) / L + Square (HP, uses both stocks).
R + Circle is the SUMMON (Phase 1 RR-14 and the first P2.10 dry run pressed it and never saw an assist).
Steps: wait (<= 30 s) until the player stands (motion 1-3) and the assist gauge is not draining (right after the
player is hit the gauge is LOCKED: yellow bar, drains to 0, and an L press then gives the player's own attack);
ASSISTED RAM write: gauge float *(F+0x52C)+0x1C = 10000.0 (skip with `nofill`); `air` = jump (Cross) first;
hold L, press the button 8 frames; then ~6 s of samples: gauge, assist object *(F+0x1108) hidden flag
(+0x388 & 0x10000) and motion, the other fighters' (Bravery, HP). Screenshots TAG-1..3 via shot.sh (SHOTDIR / WIN env).
Pass: gauge drops (10000 -> 5000 for circle, -> 0 for square), assist hidden 1 -> 0, motion leaves 1/101.
Refuses port 41335 (Mat's own profile). Writes game memory only for the gauge fill.
"""
import base64
import os
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402

SHOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'shot.sh')


def f32(ws, a):
    return struct.unpack('<f', p24rt.read(ws, a, 4))[0]


def main():
    if len(sys.argv) < 4 or sys.argv[2] not in ('circle', 'square'):
        sys.exit(__doc__)
    port, btn, tag = sys.argv[1], sys.argv[2], sys.argv[3]
    air, fill = 'air' in sys.argv[4:], 'nofill' not in sys.argv[4:]
    ws = p24rt.connect(port)
    f = p24rt.side0(ws)
    if f is None:
        sys.exit('no side-0 fighter (not in battle?)')
    others = [g for g in p24rt.fighters(ws) if g != f]
    s = p24rt.u32(ws, f + 0x52C)
    asst = p24rt.u32(ws, f + 0x1108)
    ok_a = 0x08800000 <= asst < 0x0A000000
    aown = None
    if ok_a:
        aobj = p24rt.u32(ws, asst + 0x2F8)
        aown = p24rt.read(ws, aobj + 6, 1)[0] if 0x08800000 <= aobj < 0x0A000000 else None
    print('player 0x%08X owner %s; others %s; assist object 0x%08X owner %s' % (
        f, p24rt.fighter_info(ws, f)['owner'], [(hex(g), p24rt.fighter_info(ws, g)['owner']) for g in others],
        asst, aown))

    def state():
        hid = mot = None
        if ok_a:
            hid = int(p24rt.u32(ws, asst + 0x388) & 0x10000 != 0)
            mot = struct.unpack('<H', p24rt.read(ws, asst + 0x180, 2))[0]
        opp = []
        for g2 in others:
            b = p24rt.read(ws, p24rt.u32(ws, g2 + 0x52C), 0x18)
            opp.append((struct.unpack_from('<h', b, 0x14)[0],
                        struct.unpack_from('<i', b, 0xC)[0] - struct.unpack_from('<i', b, 8)[0]))
        return 'gauge %.0f assist hidden %s motion %s | others (brv, hp) %s | player motion %s' % (
            f32(ws, s + 0x1C), hid, mot, opp, p24rt.fighter_info(ws, f)['motion'])
    print('before:', state())
    t_w = time.time()
    while time.time() - t_w < 30:
        g1 = f32(ws, s + 0x1C)
        time.sleep(0.4)
        if p24rt.fighter_info(ws, f)['motion'] in (1, 2, 3) and f32(ws, s + 0x1C) >= g1:
            break
    print('waited %.1f s (player standing, gauge not draining)' % (time.time() - t_w))
    if fill:
        p24rt.call(ws, 'memory.write', address=s + 0x1C, base64=base64.b64encode(struct.pack('<f', 10000.0)).decode())
        time.sleep(0.05)
        print('ASSISTED gauge write 10000 ->', state())
    if air:
        p24rt.call(ws, 'input.buttons.send', buttons={'cross': True})
        time.sleep(8 / 60)
        p24rt.call(ws, 'input.buttons.send', buttons={'cross': False})
        time.sleep(0.35)
    p24rt.call(ws, 'input.buttons.send', buttons={'ltrigger': True})
    time.sleep(0.05)
    p24rt.call(ws, 'input.buttons.send', buttons={'ltrigger': True, btn: True})
    time.sleep(8 / 60)
    p24rt.call(ws, 'input.buttons.send', buttons={'ltrigger': False, btn: False})
    t0 = time.time()
    shots = {0.4: '1', 1.2: '2', 2.2: '3'}
    while time.time() - t0 < 6:
        el = time.time() - t0
        for k in sorted(shots):
            if el >= k:
                subprocess.run(['sh', SHOT, '%s-%s' % (tag, shots.pop(k))], check=False)
                break
        print('%.2f s: %s' % (time.time() - t0, state()))
        time.sleep(0.25)
    ws.close()


if __name__ == '__main__':
    main()
