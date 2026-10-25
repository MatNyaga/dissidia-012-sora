"""P2.4 freeze-fix runtime (notes/phase2/P2.4-tri.md §8): Kingdom Key EX bonus (EE_HIT, stub 5) A/B on any disc.
  python3 -I tools/qa/runtime/p24/kkey_seq.py PORT LABEL [ROUNDS=6]
  env ITEM=678  ASSISTED RAM write: put this item id into loadout slot SLOT (env, default 3) of the player-1 fighter
                (rec = *(F+0x30C); rec + (s8)rec[0x773] * 0xC6 + 0xAA + 2 * SLOT, the EE_HAS layout); unset = no write
Each round (same assisted steps on every disc): both fighters' HP refilled, player EX gauge -> 0, player teleported 1.5
units in front of the opponent facing it, then O x3 (Bravery combo), 2 s of polling. Logs every change of the player's
EX gauge (F+0x52C -> +0x18) and Bravery (+0x14 of the same block, s16) with the time, and per round the gauge gained.
Refuses port 41335. Writes game memory only for the assisted steps above.
"""
import base64
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402


def main():
    port, label = sys.argv[1], sys.argv[2]
    rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 6
    ws = p24rt.connect(port)
    rd = lambda a, n: p24rt.read(ws, a, n)  # noqa: E731

    def u32(a):
        return struct.unpack('<I', rd(a, 4))[0]

    def write(a, b):
        p24rt.call(ws, 'memory.write', address=a, base64=base64.b64encode(b).decode())
    fs = p24rt.side0(ws)
    fo = next((f for f in p24rt.fighters(ws) if f != fs), None)
    owner = rd(u32(fs + 0x2F8) + 6, 1)[0]
    rec = u32(fs + 0x30C)
    sel = struct.unpack('<b', rd(rec + 0x773, 1))[0]
    lo = rec + sel * 0xC6 + 0xAA
    slots = struct.unpack('<4H', rd(lo, 8))
    print('%s: player 0x%08X owner %d, loadout %s' % (label, fs, owner, ' '.join('%d' % s for s in slots)))
    item = os.environ.get('ITEM')
    if item:
        k = int(os.environ.get('SLOT', 3))
        write(lo + 2 * k, struct.pack('<H', int(item, 0)))
        print('ASSISTED RAM write: loadout slot %d -> %s; now %s' % (
            k, item, ' '.join('%d' % s for s in struct.unpack('<4H', rd(lo, 8)))))
    blk = u32(fs + 0x52C)

    def state():
        g = struct.unpack('<f', rd(blk + 0x18, 4))[0]
        b = struct.unpack('<h', rd(blk + 0x14, 2))[0]
        return round(g, 1), b, rd(fs + 0x5B2, 1)[0] >> 2 & 1

    def refill():
        for ff in (fs, fo):
            st = u32(ff + 0x52C)
            if 0x08800000 <= st < 0x0A000000:
                write(st + 8, struct.pack('<I', 0))
    t0 = time.time()
    total = []
    for r in range(rounds):
        refill()
        write(blk + 0x18, struct.pack('<f', 0.0))
        ox, oy, oz = struct.unpack('<3f', rd(fo + 0x80, 12))
        sx, sy, sz = struct.unpack('<3f', rd(fs + 0x80, 12))
        dx, dz = ox - sx, oz - sz
        n = max((dx * dx + dz * dz) ** 0.5, 1e-3)
        write(fs + 0x80, struct.pack('<3f', ox - dx / n * 1.5, oy, oz - dz / n * 1.5))
        write(fs + 0x90, struct.pack('<3f', dx / n, 0, dz / n))
        last = state()
        g0 = last[0]
        log = ['%.2f start gauge %.1f brv %d ex %d' % ((time.time() - t0,) + last)]
        end = time.time() + 3.2
        presses = [0.05, 0.6, 1.15]
        while time.time() < end:
            el = 3.2 - (end - time.time())
            if presses and el >= presses[0]:
                presses.pop(0)
                p24rt.call(ws, 'input.buttons.send', buttons={'circle': True})
                time.sleep(0.12)
                p24rt.call(ws, 'input.buttons.send', buttons={'circle': False})
            s = state()
            if s != last:
                log.append('%.2f gauge %.1f brv %d ex %d' % ((time.time() - t0,) + s))
                last = s
            time.sleep(0.03)
        total.append(last[0] - g0)
        print('round %d: gained %.1f | %s' % (r + 1, last[0] - g0, ' ; '.join(log)))
        time.sleep(1.0)
    print('RESULT %s: gauge gained per round %s' % (label, ' '.join('%.1f' % x for x in total)))


if __name__ == '__main__':
    main()
