"""P2.4 step 2 runtime: Crown Pendant (item 681, HELM / stub 6) A/B on any disc: the EX gauge drain rate in EX Mode with
and without the item, the same assisted steps on every disc (notes/phase2/P2.4-reflect.md).

  python3 -I tools/qa/runtime/p24/helm_seq.py PORT LABEL [ROUNDS=3]
  env CROWN=remove  ASSISTED RAM write: every 681 in the player's live loadout (rec = *(F+0x30C); rec + (s8)rec[0x773] *
                    0xC6 + 0xAA, 4 u16 slots = the EE_HAS layout) -> 0 for the measurement, put back at the end
Per round: CPU re-placed 30 units away (every 0.25 s), player HP refilled, EX gauge -> 10000 (+ R+Square when not in EX
Mode), 0.8 s wait, then (gauge = *(F+0x52C)+0x18, logic frame counter F+0x324) sampled every 0.25 s for 4 s; drain =
least-squares slope in gauge units per logic frame. Prints every round and the mean. Refuses port 41335.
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
    rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    ws = p24rt.connect(port)
    rd = lambda a, n: p24rt.read(ws, a, n)  # noqa: E731

    def u32(a):
        return struct.unpack('<I', rd(a, 4))[0]

    def write(a, b):
        p24rt.call(ws, 'memory.write', address=a, base64=base64.b64encode(b).decode())

    def btn(**b):
        p24rt.call(ws, 'input.buttons.send', buttons=b)
    fs = p24rt.side0(ws)
    fo = next((f for f in p24rt.fighters(ws) if f != fs), None)
    sp = u32(fs + 0x52C)
    rec = u32(fs + 0x30C)
    sel = struct.unpack('<b', rd(rec + 0x773, 1))[0]
    lo = rec + sel * 0xC6 + 0xAA
    slots = list(struct.unpack('<4H', rd(lo, 8)))
    owner = rd(u32(fs + 0x2F8) + 6, 1)[0]
    print('%s: player 0x%08X owner %d, loadout %s' % (label, fs, owner, ' '.join(map(str, slots))))
    remove = os.environ.get('CROWN') == 'remove'
    if remove:
        write(lo, struct.pack('<4H', *[0 if s == 681 else s for s in slots]))
        print('ASSISTED RAM write: 681 removed from the live loadout -> %s' % ' '.join(
            map(str, struct.unpack('<4H', rd(lo, 8)))))
    px, py, pz = struct.unpack('<3f', rd(fs + 0x80, 12))
    oy = struct.unpack('<f', rd(fo + 0x84, 4))[0]
    rates = []
    try:
        for r in range(rounds):
            write(fo + 0x80, struct.pack('<3f', px, oy, pz + 30.0))
            write(sp + 8, struct.pack('<I', 0))
            write(sp + 0x18, struct.pack('<f', 10000.0))
            if not rd(fs + 0x5B2, 1)[0] & 4:
                btn(rtrigger=True, square=True)
                time.sleep(0.4)
                btn(rtrigger=False, square=False)
                time.sleep(1.5)
                write(sp + 0x18, struct.pack('<f', 10000.0))
            time.sleep(0.8)
            pts = []
            t0 = time.time()
            k = 0
            while time.time() - t0 < 4.0:
                g = struct.unpack('<f', rd(sp + 0x18, 4))[0]
                fr = struct.unpack('<i', rd(fs + 0x324, 4))[0]
                pts.append((fr, g))
                if k % 2:
                    write(fo + 0x80, struct.pack('<3f', px, oy, pz + 30.0))
                k += 1
                time.sleep(0.25)
            n = len(pts)
            mx = sum(p[0] for p in pts) / n
            my = sum(p[1] for p in pts) / n
            sxx = sum((p[0] - mx) ** 2 for p in pts)
            slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx if sxx else 0.0
            ex = rd(fs + 0x5B2, 1)[0] >> 2 & 1
            rates.append(-slope)
            print('round %d: EX %d, %d samples over %d logic frames, gauge %.1f -> %.1f, drain %.3f per frame' % (
                r + 1, ex, n, pts[-1][0] - pts[0][0], pts[0][1], pts[-1][1], -slope))
    finally:
        if remove:
            write(lo, struct.pack('<4H', *slots))
            print('loadout restored: %s' % ' '.join(map(str, struct.unpack('<4H', rd(lo, 8)))))
    print('RESULT %s: drain per logic frame %s mean %.3f (Crown %s)' % (
        label, ' '.join('%.3f' % x for x in rates), sum(rates) / len(rates), 'removed' if remove else 'as loaded'))


if __name__ == '__main__':
    main()
