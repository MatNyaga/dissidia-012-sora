"""P2.4 step 3 runtime (notes/phase2/P2.4-shield.md): Save the King (item 680, SHIELD / stub 20) A/B on any disc: the
POWER of every hit Sora's EX Reflect sends back, with and without the item, the same assisted steps on every disc.
Player 1 (side 0) = the guarder (Sora), the other fighter = the CPU attacker (Lightning, TYPE Vicious).

  python3 -I tools/qa/runtime/p24/shield_seq.py PORT LABEL SECONDS
  env SK=remove    ASSISTED RAM write: every 680 in the player's live loadout (rec = *(F+0x30C); rec + (s8)rec[0x773] *
                   0xC6 + 0xAA, 4 u16 slots = the EE_HAS layout) -> 0 for the run, put back at the end
      LOG=FILE     raw log (one line per event)
      NEAR / FAR / SWING / OCAP as reflect_seq.py (defaults 2.5 / 0 / 0 / 600)
How the power is read (no code breakpoint: those are unreliable on compiled game code, P2.4-tri §6): a memory WRITE
breakpoint on the hit-list tail word 0x089D2804. FUN_08807860 (the hit builder; SHIELD runs at its end, 0x088079AC)
appends every new hit there with `sw s0,4(s1)` (0x088079C0 / 0x088079D8) right AFTER SHIELD. On each pause with pc in
FUN_08807860: s0 = the hit -> one 0x30-B read: +0x18 source, +0x20 owner, +0x24 row id, +0x2a power (s16). A REFLECTED
hit = source the player and row id = an attacker row the attacker built in the last 2.5 s (C2 sends the attacker's
move back as a fresh hit of the player). (The owner word +0x20 read at the pause showed the player even for those
hits: the pause lands later than the store, so the owner field is not used for the classification; first run
logs/rt-shield-B-sk1.*.)
Then resume. 2 debugger calls per pause; the poll itself keeps reflect_seq's 3 reads. Pauses elsewhere: resumed at once.
Assisted steps = reflect_seq.py's (EX kept via gauge 10000 + R+Square, player HP refilled, attacker HP refilled +
Bravery capped at OCAP, teleport NEAR, R on every attack). Summary: reflected hits (power histogram, per row id),
own hits of the player / attacker (power histogram), Bravery the attacker lost in the 0.6 s after a reflected hit.
Refuses port 41335.
"""
import base64
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402

GUARD = (470, 471)
TAIL = 0x089D2804
BUILDER = (0x08807860, 0x08807A00)


def main():
    port, label, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])
    near = float(os.environ.get('NEAR', 2.5))
    ocap = int(os.environ.get('OCAP', 600))
    far = float(os.environ.get('FAR', 0))
    swing = float(os.environ.get('SWING', 0))
    ws = p24rt.connect(port)
    pend = []                   # cpu.stepping events that arrived while we waited for another answer

    def call(ev, **a):
        ws.send(json.dumps(dict(event=ev, **a)))
        while True:
            r = json.loads(ws.recv())
            if r.get('event') == 'cpu.stepping' and ev != 'cpu.stepping':
                pend.append(r)
                continue
            if r.get('event') in (ev, 'error'):
                return r

    def rd(a, n):
        return base64.b64decode(call('memory.read', address=a, size=n).get('base64', ''))

    def u16(a):
        return struct.unpack('<H', rd(a, 2))[0]

    def u32(a):
        return struct.unpack('<I', rd(a, 4))[0]

    def write(a, b):
        call('memory.write', address=a, base64=base64.b64encode(b).decode())

    def btn(**b):
        call('input.buttons.send', buttons=b)
    fs = p24rt.side0(ws)
    fo = next((f for f in p24rt.fighters(ws) if f != fs), None)
    owner = rd(u32(fs + 0x2F8) + 6, 1)[0]
    oowner = rd(u32(fo + 0x2F8) + 6, 1)[0]
    rec_ = u32(fs + 0x30C)
    sel = struct.unpack('<b', rd(rec_ + 0x773, 1))[0]
    lo = rec_ + sel * 0xC6 + 0xAA
    slots = list(struct.unpack('<4H', rd(lo, 8)))
    print('%s: player 0x%08X owner %d loadout %s, attacker 0x%08X owner %d, %.0f s' % (
        label, fs, owner, ' '.join(map(str, slots)), fo, oowner, secs))
    remove = os.environ.get('SK') == 'remove'
    if remove:
        write(lo, struct.pack('<4H', *[0 if s == 680 else s for s in slots]))
        print('ASSISTED RAM write: 680 removed from the live loadout -> %s' % ' '.join(
            map(str, struct.unpack('<4H', rd(lo, 8)))))
    for k in range(600):
        m = u16(fs + 0x180)
        if m == 1 or (k > 30 and m not in (0xFFFF, 1100, 1110, 1200, 1210)):
            break
        time.sleep(0.1)
    else:
        sys.exit('not in battle')
    sp, so = u32(fs + 0x52C), u32(fo + 0x52C)
    span = (min(sp, so), max(sp, so) + 0x20) if abs(so - sp) < 0x4000 else None

    def stats():
        bp, bo = rd(fs + 0x80, 0x540), rd(fo + 0x80, 0x540)
        if span:
            b = rd(span[0], span[1] - span[0])
            sb, ob = b[sp - span[0]:sp - span[0] + 0x1C], b[so - span[0]:so - span[0] + 0x1C]
        else:
            sb, ob = rd(sp, 0x1C), rd(so, 0x1C)
        out = []
        for st in (sb, ob):
            dmg, mx = struct.unpack_from('<II', st, 8)
            out.append((mx - dmg, mx, struct.unpack_from('<h', st, 0x14)[0]))
        return bp, bo, out
    call('memory.breakpoint.add', address=TAIL, size=4, read=False, write=True, change=False, enabled=True, log=False)
    t0 = time.time()
    log, last, rec, hits = [], {}, [], []
    t_ex = t_hp = t_tp = t_r = 0.0
    r_down = None
    other_pauses = 0

    def handle_pauses():
        nonlocal other_pauses
        while pend:
            ev = pend.pop(0)
            pc = ev.get('pc', 0)
            if BUILDER[0] <= pc < BUILDER[1]:
                h = call('cpu.getReg', name='s0')['uintValue']
                b = rd(h, 0x30)
                src, own = struct.unpack_from('<II', b, 0x18)
                rid = struct.unpack_from('<H', b, 0x24)[0]
                pw = struct.unpack_from('<h', b, 0x2A)[0]
                who = 'P' if src == fs else 'O' if src == fo else '?'
                ow = 'P' if own == fs else 'O' if own == fo else '0x%x' % own
                tt = time.time() - t0
                # reflected = a hit with the player as source whose row id is an ATTACKER row seen in the last 1.5 s
                # (C2 sends the attacker's own move back; the owner word read at the pause is not reliable, see doc)
                echo = who == 'P' and any(h[2] == 'O' and h[3] == rid and tt - h[0] < 2.5 for h in hits)
                kind = 'refl' if echo else 'own'
                hits.append((tt, kind, who, rid, pw, src, own))
                log.append('%.2f hit %s src %s owner %s id 0x%x power %d pc %08x' % (tt, kind, who, ow, rid, pw, pc))
            else:
                other_pauses += 1
            ws.send(json.dumps({'event': 'cpu.resume'}))
    end = t0 + secs
    try:
        while time.time() < end:
            handle_pauses()
            now = time.time()
            t = now - t0
            bp, bo, ((php, pmx, pbrv), (ohp, omx, obrv)) = stats()
            handle_pauses()
            pm, om = struct.unpack_from('<H', bp, 0x100)[0], struct.unpack_from('<H', bo, 0x100)[0]
            ex = bp[0x5B2 - 0x80] >> 2 & 1
            rec.append((t, pm, om, pbrv, obrv, php, ohp, ex))
            for k, v in (('P', pm), ('O', om), ('Pbrv', pbrv), ('Obrv', obrv), ('Php', php), ('Ohp', ohp), ('EX', ex)):
                if last.get(k) != v:
                    log.append('%.2f %s %d' % (t, k, v))
                    last[k] = v
            if now - t_ex > 0.5:
                t_ex = now
                write(sp + 0x18, struct.pack('<f', 10000.0))
                if not ex and pm not in GUARD and om < 10000 and pm < 10000:
                    btn(rtrigger=True, square=True)
                    time.sleep(0.4)
                    btn(rtrigger=False, square=False)
                    log.append('%.2f assist EX on (R+Square)' % t)
            if now - t_hp > 0.5:
                t_hp = now
                write(sp + 8, struct.pack('<I', 0))
                if ohp < omx:
                    log.append('%.2f assist attacker HP %d/%d -> full' % (t, ohp, omx))
                    write(so + 8, struct.pack('<I', 0))
            if ocap and obrv > ocap and om < 10000:
                write(so + 0x14, struct.pack('<h', ocap))
                log.append('%.2f assist attacker Bravery %d -> cap %d' % (t, obrv, ocap))
            if now - t_tp > 1.0 and om < 10000 and pm < 10000 and pm not in GUARD:
                px, py, pz = struct.unpack_from('<3f', bp, 0)
                ox, oy, oz = struct.unpack_from('<3f', bo, 0)
                dx, dz = ox - px, oz - pz
                n = max((dx * dx + dz * dz) ** 0.5, 1e-3)
                want = far if swing and far and int(t / swing) % 2 else near
                if abs(n - want) > 1.5:
                    t_tp = now
                    write(fs + 0x80, struct.pack('<3f', ox - dx / n * want, oy, oz - dz / n * want))
                    write(fs + 0x90, struct.pack('<3f', dx / n, 0, dz / n))
                    log.append('%.2f assist teleport %.1f -> %.1f' % (t, n, want))
            if r_down is not None and now - r_down >= 0.2:
                btn(rtrigger=False)
                r_down = None
            if r_down is None and om >= 10000 and now - t_r > 0.45 and (pm not in GUARD or now - t_r > 0.9):
                btn(rtrigger=True)
                r_down = t_r = now
                log.append('%.2f R' % t)
            handle_pauses()
            time.sleep(0.05)
    finally:
        call('memory.breakpoint.remove', address=TAIL, size=4)
        handle_pauses()
        st = call('cpu.status')
        if st.get('stepping'):
            ws.send(json.dumps({'event': 'cpu.resume'}))
        btn(rtrigger=False, square=False, circle=False)
        if remove:
            write(lo, struct.pack('<4H', *slots))
            print('loadout restored: %s' % ' '.join(map(str, struct.unpack('<4H', rd(lo, 8)))))
    if os.environ.get('LOG'):
        open(os.environ['LOG'], 'w').write('\n'.join(log) + '\n')
    refl = [h for h in hits if h[1] == 'refl']

    def hist(xs):
        d = {}
        for x in xs:
            d[x] = d.get(x, 0) + 1
        return dict(sorted(d.items()))
    byid = {}
    for h in refl:
        byid.setdefault('0x%x' % h[3], []).append(h[4])
    drops = []
    for h in refl:                              # attacker Bravery lost within 0.6 s after the reflected hit was built
        before = [r for r in rec if r[0] <= h[0]]
        after = [r for r in rec if h[0] < r[0] <= h[0] + 0.6]
        if before and after:
            lost = before[-1][4] - min(r[4] for r in after)
            drops.append((round(h[0], 2), h[3], h[4], lost))
    print('log: ' + ' | '.join(log))
    print('hits built: %d (reflected %d, player own %d, attacker own %d, other %d); other pauses %d' % (
        len(hits), len(refl), sum(1 for h in hits if h[1] == 'own' and h[2] == 'P'),
        sum(1 for h in hits if h[1] == 'own' and h[2] == 'O'), sum(1 for h in hits if h[2] == '?'), other_pauses))
    print('reflected: source %s, owner word at the pause %s' % (
        sorted(set('player' if h[5] == fs else '0x%08x' % h[5] for h in refl)),
        sorted(set('attacker' if h[6] == fo else 'player' if h[6] == fs else '0x%08x' % h[6] for h in refl))))
    print('reflected power histogram: %s' % hist(h[4] for h in refl))
    print('reflected power by row id: %s' % {k: hist(v) for k, v in sorted(byid.items())})
    print('player own-hit power histogram: %s' % hist(h[4] for h in hits if h[1] == 'own' and h[2] == 'P'))
    print('attacker own-hit power histogram: %s' % hist(h[4] for h in hits if h[1] == 'own' and h[2] == 'O'))
    print('attacker Bravery lost <= 0.6 s after a reflected hit (t, id, power, lost): %s' % drops)
    print('RESULT %s: Save the King %s, reflected hits %d, power %s' % (
        label, 'removed' if remove else 'as loaded (%s)' % ('equipped' if 680 in slots else 'not equipped'),
        len(refl), hist(h[4] for h in refl)))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print('RESULT FROZE/ERROR: %s %s' % (type(e).__name__, e))
        sys.exit(3)
