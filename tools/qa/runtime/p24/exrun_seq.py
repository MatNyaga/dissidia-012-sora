"""EX-run speed sequence for one disc (P2.4 pilot runtime), all in ONE debugger connection (quick reconnects get
refused by PPSSPP's debugger server). In battle, player 1 = OWNER (13 = Cloud control, 33 = Sora):
  1. normal1: player 1 HP refilled, placed on an open straight line of Order's Sanctuary, stick up for SECONDS
  2. EX: EX gauge full + R+Square (re-entered when needed, gauge refilled before every try), same run
  3. wait until player 1 leaves EX Mode (HP refilled, CPU parked), normal2: same run
During every run the CPU is parked 25 units ahead of player 1 every 0.25 s (it can never reach him: CPU hits drain EX
Mode and spoil the run). All of these are debugger RAM writes ("assisted"), identical on every disc.
A run counts only when every motion-2 sample has the wanted EX state and no motion >= 500 (hit/attack) shows up.
Speed = MEDIAN per-frame ground speed over motion-2 samples (exspeed_median.py); also the +0xBC run scalar median.
Samples go to dumps/exspeed_runs.csv like tools/scripts/ppexspeed.py (labels LABEL-<run>-tN).
  python3 -I tools/qa/runtime/p24/exrun_seq.py LABEL [OWNER=33] [PORT=41336] [SECONDS=3]
  env PLACE=PX,PZ,UX,UZ,DIST (default 18,38,0.64,-0.77,25 = Order's Sanctuary open line)"""
import base64
import csv
import math
import os
import statistics
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.path.insert(0, HERE)
import p24rt  # noqa: E402

CSV = os.path.join(ROOT, 'dumps/exspeed_runs.csv')
PLACE = [float(x) for x in os.environ.get('PLACE', '18,38,0.64,-0.77,25').split(',')]


def wr(ws, a, b):
    p24rt.call(ws, 'memory.write', address=a, base64=base64.b64encode(b).decode())


def sample(ws, f):
    b = p24rt.read(ws, f, 0x5c0)
    x, y, z = struct.unpack_from('<3f', b, 0x80)
    return dict(frame=struct.unpack_from('<I', b, 0x324)[0], x=x, y=y, z=z,
                motion=struct.unpack_from('<H', b, 0x180)[0], bc=struct.unpack_from('<f', b, 0xbc)[0],
                f3d4=struct.unpack_from('<f', b, 0x3d4)[0], ex=int(b[0x5b2] & 4 != 0),
                spec=struct.unpack_from('<I', b, 0x39c)[0], t=time.time())


class Seq:
    def __init__(self, port, owner):
        self.ws = p24rt.connect(port)
        self.p = p24rt.side0(self.ws)
        info = p24rt.fighter_info(self.ws, self.p) if self.p else None
        if not info or info['owner'] != owner:
            sys.exit('player 1 is not owner %d (%s)' % (owner, info))
        self.cpus = [f for f in p24rt.fighters(self.ws) if f != self.p]

    def st(self):
        return p24rt.u32(self.ws, self.p + 0x52C)

    def hpfull(self):
        wr(self.ws, self.st() + 8, struct.pack('<I', 0))

    def exfill(self):
        wr(self.ws, self.st() + 0x18, struct.pack('<f', 10000.0))

    def ex(self):
        return p24rt.read(self.ws, self.p + 0x5B2, 1)[0] & 4 != 0

    def exon(self):
        p24rt.call(self.ws, 'input.buttons.send', buttons={'rtrigger': True, 'square': True})
        time.sleep(14 / 60)
        p24rt.call(self.ws, 'input.buttons.send', buttons={'rtrigger': False, 'square': False})

    def park(self):
        px, pz, ux, uz, dist = PLACE
        n = math.hypot(ux, uz)
        ux, uz = ux / n, uz / n
        x, y, z = struct.unpack('<3f', p24rt.read(self.ws, self.p + 0x80, 12))
        for c in self.cpus:
            cy = struct.unpack('<3f', p24rt.read(self.ws, c + 0x80, 12))[1]
            wr(self.ws, c + 0x80, struct.pack('<3f', x + dist * ux, cy, z + dist * uz))

    def place(self):
        px, pz, ux, uz, dist = PLACE
        n = math.hypot(ux, uz)
        y = struct.unpack('<3f', p24rt.read(self.ws, self.p + 0x80, 12))[1]
        wr(self.ws, self.p + 0x80, struct.pack('<3f', px, y, pz))
        wr(self.ws, self.p + 0x90, struct.pack('<3f', ux / n, 0, uz / n))
        self.park()

    def run(self, label, secs):
        rows = []
        p24rt.call(self.ws, 'input.analog.send', stick='left', x=0, y=1)
        t0 = last = time.time()
        try:
            while time.time() - t0 < secs:
                rows.append(sample(self.ws, self.p))
                if time.time() - last > 0.25:
                    self.park()
                    last = time.time()
                time.sleep(0.01)
        finally:
            p24rt.call(self.ws, 'input.analog.send', stick='left', x=0, y=0)
        new = not os.path.exists(CSV)
        with open(CSV, 'a', newline='') as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(['label', 'frame', 'x', 'y', 'z', 'motion', 'bc', 'f3d4', 'ex', 'spec'])
            for r in rows:
                w.writerow([label, r['frame'], r['x'], r['y'], r['z'], r['motion'], r['bc'], r['f3d4'], r['ex'],
                            '%08x' % r['spec']])
        return rows


def measure(rows, t0):
    run = [r for r in rows if r['t'] - t0 >= 0.5 and r['motion'] == 2]
    v = []
    for a, b in zip(run, run[1:]):
        df = (b['frame'] - a['frame']) & 0xFFFFFFFF
        if df:
            v.append(math.hypot(b['x'] - a['x'], b['z'] - a['z']) / df)
    if len(v) < 6:
        return None
    return dict(med=statistics.median(v), steps=len(v), bc=statistics.median(r['bc'] for r in run),
                ex=sorted({r['ex'] for r in run}), motions=sorted({r['motion'] for r in rows}))


def speed(s, label, secs, want_ex, tries=8):
    for k in range(tries):
        s.hpfull()
        if want_ex:
            s.exfill()
            if not s.ex():
                s.exon()
                time.sleep(3)
                s.exfill()
        s.place()
        time.sleep(1.0)
        s.hpfull()
        lab = '%s-t%d' % (label, k + 1)
        rows = s.run(lab, secs)
        m = measure(rows, rows[0]['t'] if rows else 0)
        if m:
            print('  %s: median %.5f units/frame (%d steps), bc median %.5f, ex %s, motions %s' % (
                lab, m['med'], m['steps'], m['bc'], m['ex'], m['motions']), flush=True)
            if m['ex'] == [int(want_ex)] and all(x < 500 for x in m['motions']):
                m['label'] = lab
                return m
            print('    rejected (EX state / hit motion)', flush=True)
        else:
            print('  %s: not enough motion-2 steps; motions %s' % (lab, sorted({r['motion'] for r in rows})),
                  flush=True)
        time.sleep(1)
    return None


def main():
    label = sys.argv[1]
    owner = int(sys.argv[2]) if len(sys.argv) > 2 else 33
    port = sys.argv[3] if len(sys.argv) > 3 else '41336'
    secs = float(sys.argv[4]) if len(sys.argv) > 4 else 3.0
    s = Seq(port, owner)
    n1 = speed(s, label + '-normal1', secs, False)
    ex = speed(s, label + '-ex', secs, True)
    t0 = time.time()
    while time.time() - t0 < 120 and s.ex():
        s.hpfull()
        s.park()
        time.sleep(1)
    print('  EX ended after %.0f s' % (time.time() - t0), flush=True)
    n2 = speed(s, label + '-normal2', secs, False)
    if n1 and ex and n2:
        print('RESULT %s owner %d: MEDIAN speed normal1 %.5f / EX %.5f / normal2 %.5f units/frame -> EX/normal1 %.3f, '
              'normal2/normal1 %.3f; +0xBC %.5f / %.5f / %.5f -> EX/normal1 %.4f (runs %s %s %s)' % (
                  label, owner, n1['med'], ex['med'], n2['med'], ex['med'] / n1['med'], n2['med'] / n1['med'],
                  n1['bc'], ex['bc'], n2['bc'], ex['bc'] / n1['bc'], n1['label'], ex['label'], n2['label']))
    else:
        print('RESULT %s owner %d: incomplete (%s %s %s)' % (label, owner, bool(n1), bool(ex), bool(n2)))
    s.ws.close()


if __name__ == '__main__':
    main()
