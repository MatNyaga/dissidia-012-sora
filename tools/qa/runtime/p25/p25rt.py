"""P2.5 runtime helper (PPSSPP remote debugger, disposable profile only; notes/phase2/P2.5-saves.md §5).
Save records + friend cards in RAM (save base = *(u32)0x089D712C; blob = base + 0xF08, 0x3ECC8 B).

  python3 -I tools/qa/runtime/p25/p25rt.py state PORT [--dump FILE]   count, 25 cards (id word, time, locked, ghost
                              bytes +0x10C/+0x10D/+0x883), records in slots 23/24 (owner, level, marker, sha), Cloud's
                              vanilla record sha, blob sha; --dump writes the plain save blob (0x3ECC8 B) to FILE
  python3 -I tools/qa/runtime/p25/p25rt.py arm PORT KIND [SECS]      break at GET_RECORD 0x088CB164; at the FIRST call
                              with a1 = 33 (before any package record is used) apply KIND, remove the breakpoint, resume:
                                none        nothing (logs the first call: ra + the count)
                                old25       RAM WRITE (assisted "old layout" save): card 24 := card 0 with a new id
                                            (+0x0C..0x1B inverted), unlocked, time 1; count := 25 (what a vanilla /
                                            pre-344c 25-card save looks like; spot33_savefix case 1b)
                                old25legacy RAM WRITE: count := 25, the slot-24 record keeps owner 33 + level but marker
                                            +0x777 := 0 (the test20..test343 damaged state, spot33_savefix case 1a)
                                t34_24      RAM WRITE: nothing written; reports the count (24-card save on a cap-23 disc)
                                fresh       RAM WRITE (assisted "fresh record"): the slot-24 record bytes := 0 (what a NEW
                                            save holds there), count := 24 if it was 25 (seq only)
  python3 -I tools/qa/runtime/p25/p25rt.py calls PORT SECS ADDR [N]  break at ADDR, per hit: a0 a1 ra, run until ra,
                              v0; N hits max (default 40) or SECS; removes the breakpoint
  python3 -I tools/qa/runtime/p25/p25rt.py flag PORT N [0|1]         RAM WRITE (assisted): save flag N (flag array
                              *(u32)0x089D726C) set / clear
  python3 -I tools/qa/runtime/p25/p25rt.py seq PORT STEP [STEP ...] one debugger connection for a whole walk:
                              BTN[+BTN][:WAIT]  press (DUR env frames, default 8), then WAIT s (default 0.5)
                              sleep=S | shot=NAME (game window, SHOTDIR env, default dumps/screens/p25-saves)
                              state=NAME        state -> $LOGDIR/NAME.json + plain blob $SAVEDIR/NAME.blob
                              arm=KIND          as `arm`, serviced while the walk goes on (log in the state files)
                              count=ADDR:SECS   breakpoint hits at ADDR for SECS (a1 histogram), then removed
                              calls=ADDR:N:SECS as `calls`
                              flag=N            RAM WRITE (assisted): set save flag N
                              bp=ADDR / unbp=ADDR  log every call of ADDR during the walk (a0 a1 ra, v0 after
                                                return), printed at unbp / the end; the breakpoint is removed
Refuses port 41335 (Mat's own profile). <= 3 debugger reads per poll + 50 ms pauses (slow machine).
"""
import base64
import hashlib
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../p24'))
import p24rt  # noqa: E402

SAVE_PTR, FLAG_PTR = 0x089D712C, 0x089D726C
BLOB_OFF, BLOB_SIZE = 0xF08, 0x3ECC8
LIST, COUNT, CARD, REC_OFF = 0x1FECC, 0x39F34, 0x10A8, 0x10C
GET_RECORD = 0x088CB164
VREC = 0xF58                      # vanilla records: 31 x 0x778, list order 1..22, 24..32
CLOUD_IDX = 12                    # owner 13 = index 12


def call(ws, ev, **a):
    return p24rt.call(ws, ev, **a)


def read(ws, a, n):
    out = b''
    while n > 0:
        k = min(n, 0x10000)
        out += base64.b64decode(call(ws, 'memory.read', address=a, size=k).get('base64', ''))
        a += k
        n -= k
        time.sleep(0.05)
    return out


def write(ws, a, b):
    r = call(ws, 'memory.write', address=a, base64=base64.b64encode(b).decode())
    if r.get('event') == 'error':
        raise SystemExit('memory.write failed: %s' % r)


def u32(ws, a):
    return struct.unpack('<I', read(ws, a, 4))[0]


def sha(b):
    return hashlib.sha256(b).hexdigest()[:16]


def state(ws, dump=None):
    base = u32(ws, SAVE_PTR)
    blob = read(ws, base + BLOB_OFF, BLOB_SIZE)
    rel = lambda o: o - BLOB_OFF   # noqa: E731  (save-base offset -> blob offset)
    cnt = struct.unpack_from('<i', blob, rel(COUNT))[0]
    cards = []
    for i in range(25):
        c = rel(LIST) + i * CARD
        cards.append(dict(i=i, id=blob[c + 0x0C:c + 0x1C].hex()[:16], time=struct.unpack_from('<I', blob, c + 0x1C)[0],
                          locked=blob[c + 0x27] & 1, g10c=blob[c + REC_OFF], g10d=blob[c + REC_OFF + 1],
                          g883=blob[c + REC_OFF + 0x777], sha=sha(blob[c:c + CARD])))
    recs = {}
    for slot in (23, 24):
        r = rel(LIST) + slot * CARD + REC_OFF
        recs[slot] = dict(owner=blob[r], level=blob[r + 1], marker=blob[r + 0x777], sha=sha(blob[r:r + 0x778]))
    cl = rel(VREC) + CLOUD_IDX * 0x778
    out = dict(base='0x%08x' % base, count=cnt, rec=recs, cloud=dict(owner=blob[cl], level=blob[cl + 1],
               sha=sha(blob[cl:cl + 0x778])), vanilla_records_sha=sha(blob[rel(VREC):rel(VREC) + 31 * 0x778]),
               cards_sha=sha(blob[rel(LIST):rel(LIST) + 25 * CARD]), blob_sha=sha(blob), cards=cards)
    if dump:
        open(dump, 'wb').write(blob)
        out['dump'] = dump
    return out


def regs(ws):
    g = call(ws, 'cpu.getAllRegs')
    return dict(zip(g['categories'][0]['registerNames'], g['categories'][0]['uintValues']))


def wait_stepping(ws, secs):
    t0 = time.time()
    while time.time() - t0 < secs:
        ws.settimeout(1.0)
        try:
            r = json.loads(ws.recv())
        except Exception:
            continue
        if r.get('event') == 'cpu.stepping':
            return r
    return None


def arm(ws, kind, secs):
    call(ws, 'cpu.breakpoint.add', address=GET_RECORD, enabled=True, log=False)
    n, hit = 0, None
    t0 = time.time()
    try:
        while time.time() - t0 < secs:
            r = wait_stepping(ws, secs - (time.time() - t0))
            if r is None:
                break
            n += 1
            rr = regs(ws)
            if rr.get('pc') != GET_RECORD or (rr['a1'] & 0xFF) != 33:
                call(ws, 'cpu.resume')
                continue
            base = u32(ws, SAVE_PTR)
            cnt = u32(ws, base + COUNT)
            hit = dict(calls_before=n - 1, ra='0x%08x' % rr['ra'], a0='0x%08x' % rr['a0'], count_before=cnt)
            if kind == 'old25':
                c0 = bytearray(read(ws, base + LIST, CARD))
                c0[0x0C:0x1C] = bytes(x ^ 0xFF for x in c0[0x0C:0x1C])
                c0[0x1C:0x20] = struct.pack('<I', 1)
                c0[0x27] &= 0xFE
                write(ws, base + LIST + 24 * CARD, bytes(c0))
                write(ws, base + COUNT, struct.pack('<I', 25))
            elif kind == 'old25legacy':
                r24 = base + LIST + 24 * CARD + REC_OFF
                b = read(ws, r24, 2)
                if b[0] != 33 or not 1 <= b[1] <= 100:
                    raise SystemExit('slot 24 holds no Sora record (%s): cannot make the legacy state' % b.hex())
                write(ws, r24 + 0x777, b'\0')
                write(ws, base + COUNT, struct.pack('<I', 25))
            elif kind not in ('none', 't34_24'):
                raise SystemExit('unknown KIND %s' % kind)
            hit['poked'] = kind
            hit['count_after_poke'] = u32(ws, base + COUNT)
            break
    finally:
        call(ws, 'cpu.breakpoint.remove', address=GET_RECORD)
        call(ws, 'cpu.resume')
    return hit or dict(error='no GET_RECORD(33) call in %d s (%d other calls)' % (secs, n))


def calls(ws, secs, addr, nmax):
    call(ws, 'cpu.breakpoint.add', address=addr, enabled=True, log=False)
    out = []
    t0 = time.time()
    try:
        while time.time() - t0 < secs and len(out) < nmax:
            r = wait_stepping(ws, secs - (time.time() - t0))
            if r is None:
                break
            rr = regs(ws)
            if rr.get('pc') != addr:
                call(ws, 'cpu.resume')
                continue
            e = dict(a0='0x%x' % rr['a0'], a1='0x%x' % rr['a1'], ra='0x%08x' % rr['ra'])
            call(ws, 'cpu.breakpoint.update', address=addr, enabled=False)
            ws.send(json.dumps(dict(event='cpu.runUntil', address=rr['ra'])))
            if wait_stepping(ws, 10) is None:
                e['v0'] = 'timeout'
            else:
                e['v0'] = '0x%x' % call(ws, 'cpu.getReg', name='v0')['uintValue']
            out.append(e)
            call(ws, 'cpu.breakpoint.update', address=addr, enabled=True)
            call(ws, 'cpu.resume')
    finally:
        call(ws, 'cpu.breakpoint.remove', address=addr)
        call(ws, 'cpu.resume')
    return out


ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../..'))
SHOTDIR = os.environ.get('SHOTDIR', os.path.join(ROOT, 'dumps/screens/p25-saves'))
LOGDIR = os.environ.get('LOGDIR', os.path.join(SHOTDIR, 'logs'))
SAVEDIR = os.environ.get('SAVEDIR', os.path.join(SHOTDIR, 'saves'))


class Seq:
    """button walk + breakpoint service in ONE connection"""
    def __init__(self, ws, tag):
        self.ws, self.tag, self.armed, self.hit, self.counting = ws, tag, None, None, None
        self.log = []
        self.logbps = {}

    def pump(self, secs):
        t0 = time.time()
        while True:
            left = secs - (time.time() - t0)
            if left <= 0:
                return
            self.ws.settimeout(min(left, 0.5))
            try:
                r = json.loads(self.ws.recv())
            except Exception:
                continue
            if r.get('event') != 'cpu.stepping':
                continue
            rr = regs(self.ws)
            pc = rr.get('pc')
            if self.armed and pc == GET_RECORD:
                self.armed[1] += 1
                if (rr['a1'] & 0xFF) == 33:
                    self.service(rr)
            elif pc in self.logbps:
                e = dict(a0='0x%x' % rr['a0'], a1='0x%x' % rr['a1'], ra='0x%08x' % rr['ra'])
                call(self.ws, 'cpu.breakpoint.update', address=pc, enabled=False)
                self.ws.send(json.dumps(dict(event='cpu.runUntil', address=rr['ra'])))
                e['v0'] = '0x%x' % call(self.ws, 'cpu.getReg', name='v0')['uintValue'] \
                    if wait_stepping(self.ws, 10) is not None else 'timeout'
                self.logbps[pc].append(e)
                call(self.ws, 'cpu.breakpoint.update', address=pc, enabled=True)
            elif self.counting and pc == self.counting[0]:
                h = self.counting[1]
                k = '%d' % (rr['a1'] if rr['a1'] < 0x80000000 else rr['a1'] - (1 << 32))
                h[k] = h.get(k, 0) + 1
            call(self.ws, 'cpu.resume')

    def service(self, rr):
        kind, n = self.armed
        ws = self.ws
        base = u32(ws, SAVE_PTR)
        cnt = u32(ws, base + COUNT)
        self.hit = dict(kind=kind, calls_before=n - 1, ra='0x%08x' % rr['ra'], a0='0x%08x' % rr['a0'], count_before=cnt,
                        t=time.strftime('%H:%M:%S'))
        if kind == 'old25':
            c0 = bytearray(read(ws, base + LIST, CARD))
            c0[0x0C:0x1C] = bytes(x ^ 0xFF for x in c0[0x0C:0x1C])
            c0[0x1C:0x20] = struct.pack('<I', 1)
            c0[0x27] &= 0xFE
            write(ws, base + LIST + 24 * CARD, bytes(c0))
            write(ws, base + COUNT, struct.pack('<I', 25))
            self.hit['card24'] = sha(bytes(c0))
        elif kind == 'old25legacy':
            r24 = base + LIST + 24 * CARD + REC_OFF
            b = read(ws, r24, 2)
            self.hit['slot24_before'] = b.hex()
            if b[0] == 33 and 1 <= b[1] <= 100:
                write(ws, r24 + 0x777, b'\0')
                write(ws, base + COUNT, struct.pack('<I', 25))
            else:
                self.hit['error'] = 'slot 24 holds no Sora record'
        elif kind == 'fresh':
            r24 = base + LIST + 24 * CARD + REC_OFF
            write(ws, r24, bytes(0x778))
            if cnt > 24:
                write(ws, base + COUNT, struct.pack('<I', 24))
        self.hit['count_after_poke'] = u32(ws, base + COUNT)
        call(ws, 'cpu.breakpoint.remove', address=GET_RECORD)
        self.armed = None
        print('ARM HIT', json.dumps(self.hit), flush=True)

    def step(self, st):
        ws = self.ws
        if st.startswith('sleep='):
            self.pump(float(st[6:]))
        elif st.startswith('shot='):
            import subprocess
            env = dict(os.environ, SHOTDIR=SHOTDIR)
            subprocess.run(['sh', os.path.join(ROOT, 'tools/qa/runtime/p24/shot.sh'), st[5:]], check=False, env=env)
        elif st.startswith('state='):
            nm = st[6:]
            d = state(ws, os.path.join(SAVEDIR, nm + '.blob'))
            d['arm'] = self.hit
            json.dump(d, open(os.path.join(LOGDIR, nm + '.json'), 'w'), indent=1)
            print('STATE %s count %d rec24 %s rec23 %s cloud %s cards %s blob %s' % (
                nm, d['count'], d['rec'][24], d['rec'][23], d['cloud']['sha'], d['cards_sha'], d['blob_sha']), flush=True)
        elif st.startswith('flag='):
            n = int(st[5:])
            fa = u32(ws, FLAG_PTR)
            w = u32(ws, fa + 4 * (n >> 5)) | (1 << (n & 31))
            write(ws, fa + 4 * (n >> 5), struct.pack('<I', w))
            print('FLAG %d set (assisted RAM write; word 0x%08x = 0x%08x)' % (n, fa + 4 * (n >> 5), u32(ws, fa + 4 * (n >> 5))),
                  flush=True)
        elif st.startswith('arm='):
            call(ws, 'cpu.breakpoint.add', address=GET_RECORD, enabled=True, log=False)
            self.armed = [st[4:], 0]
        elif st.startswith('bp='):
            ad = int(st[3:], 16)
            call(ws, 'cpu.breakpoint.add', address=ad, enabled=True, log=False)
            self.logbps[ad] = []
        elif st.startswith('unbp='):
            ad = int(st[5:], 16)
            call(ws, 'cpu.breakpoint.remove', address=ad)
            print('BP 0x%08x %d hits %s' % (ad, len(self.logbps[ad]), json.dumps(self.logbps.pop(ad))), flush=True)
        elif st.startswith('count='):
            ad, secs = st[6:].split(':')
            ad = int(ad, 16)
            call(ws, 'cpu.breakpoint.add', address=ad, enabled=True, log=False)
            self.counting = (ad, {})
            self.pump(float(secs))
            call(ws, 'cpu.breakpoint.remove', address=ad)
            print('COUNT 0x%08x %s' % (ad, json.dumps(self.counting[1], sort_keys=True)), flush=True)
            self.counting = None
            call(ws, 'cpu.resume')
        elif st.startswith('calls='):
            ad, nmax, secs = st[6:].split(':')
            out = calls(ws, float(secs), int(ad, 16), int(nmax))
            print('CALLS 0x%s %s' % (ad, json.dumps(out)), flush=True)
        else:
            b, _, w = st.partition(':')
            bs = b.split('+')
            dur = int(os.environ.get('DUR', 8)) / 60
            call(ws, 'input.buttons.send', buttons={x: True for x in bs})
            self.pump(dur)
            call(ws, 'input.buttons.send', buttons={x: False for x in bs})
            self.pump(float(w) if w else 0.5)

    def close(self):
        for ad in list(self.logbps):
            call(self.ws, 'cpu.breakpoint.remove', address=ad)
            print('BP 0x%08x %d hits %s' % (ad, len(self.logbps[ad]), json.dumps(self.logbps.pop(ad))), flush=True)
        if self.armed:
            call(self.ws, 'cpu.breakpoint.remove', address=GET_RECORD)
            print('ARM never hit (%d GET_RECORD calls)' % self.armed[1], flush=True)
        call(self.ws, 'cpu.resume')


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        sys.exit(__doc__)
    cmd, port = a[0], a[1]
    ws = p24rt.connect(port)
    try:
        if cmd == 'state':
            d = a[a.index('--dump') + 1] if '--dump' in a else None
            print(json.dumps(state(ws, d), indent=None if '--short' in a else 1))
        elif cmd == 'arm':
            print(json.dumps(arm(ws, a[2], float(a[3]) if len(a) > 3 else 120)))
        elif cmd == 'calls':
            out = calls(ws, float(a[2]), int(a[3], 16), int(a[4]) if len(a) > 4 else 40)
            print(json.dumps(out))
        elif cmd == 'seq':
            sq = Seq(ws, '')
            try:
                for st in a[2:]:
                    sq.step(st)
            finally:
                sq.close()
            print('seq done: %d steps' % (len(a) - 2))
        elif cmd == 'flag':
            n, v = int(a[2]), int(a[3]) if len(a) > 3 else 1
            fa = u32(ws, FLAG_PTR)
            w = u32(ws, fa + 4 * (n >> 5))
            w = w | (1 << (n & 31)) if v else w & ~(1 << (n & 31))
            write(ws, fa + 4 * (n >> 5), struct.pack('<I', w))
            print('flag %d -> %d (word 0x%08x = 0x%08x)' % (n, v, fa + 4 * (n >> 5), u32(ws, fa + 4 * (n >> 5))))
        else:
            sys.exit(__doc__)
    finally:
        ws.close()


if __name__ == '__main__':
    main()
