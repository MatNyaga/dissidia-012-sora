"""P2.4 step 2 runtime (notes/phase2/P2.4-reflect.md): Sora's EX Reflect guard A/B on any disc, the same assisted steps
on every disc. Player 1 (side 0) = the guarder (Sora), the other fighter = the CPU attacker.

  python3 -I tools/qa/runtime/p24/reflect_seq.py PORT LABEL SECONDS
  env NOEX=1        stay out of EX Mode (normal guard control)
      STATUS=0x...  EXTRA.PRX status block (find_status.py): stub_calls 6/8/9/10/12 read at the start and the end
      NEAR=2.5      distance the player is put in front of the attacker (assisted teleport, only while the attacker is
                    not attacking and further than NEAR + 1.5)
      LOG=FILE      also write the raw poll log (one line per change)
      FAR=9 SWING=6 every SWING s the teleport distance alternates NEAR / FAR (projectile range); default off
      OCAP=600      the attacker's Bravery is capped at OCAP while it is not attacking (assisted write; a reflected HP
                    attack costs the attacker HP = his Bravery, so a Lv1 CPU with more Bravery than HP would be KO'd
                    and the battle would end); 0 = off. The attacker's HP is refilled every 0.5 s (after the poll that
                    saw the drop).
      OBRV=1500     every 4 s, when the attacker is not attacking and its Bravery is under OBRV, set it to OBRV
                    (assisted write; the CPU picks HP attacks more often with Bravery); 0 = off
Assisted steps (memory writes, identical on every disc): EX gauge -> 10000 + R+Square whenever the player is not in EX
Mode (unless NOEX), EX gauge -> 10000 every 0.5 s while in EX (so EX Mode never runs out), the player's HP refilled
every 0.5 s (damage S+8 -> 0), the attacker's HP refilled every 0.5 s and its Bravery capped (OCAP), the teleport
above. Input: R (guard) for 12 frames whenever the attacker is in an attack motion (>= 10000) and the player is not
already guarding (470/471), again every 0.45 s while that attack lasts. Nothing else.
Logs every motion change of both fighters, and every change of Bravery (status +0x14, s16) / HP (+0xC - +8) of both;
then a summary: guard windows, attacks met by a guard, the attacker's reaction (recoil 9xx / hurt 5xx-7xx), Bravery
moved (player +x while attacker -x in the same poll, no player attack), attacker HP drops while the player guards,
player HP damage while guarding. Refuses port 41335. No breakpoints (they stop the CPU).
"""
import base64
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402

GUARD = (470, 471)
CNT = (6, 8, 9, 10, 12)


def main():
    port, label, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])
    noex = os.environ.get('NOEX') == '1'
    near = float(os.environ.get('NEAR', 2.5))
    status = int(os.environ['STATUS'], 0) if os.environ.get('STATUS') else None
    obrv_set = int(os.environ.get('OBRV', 0))
    ocap = int(os.environ.get('OCAP', 600))
    far = float(os.environ.get('FAR', 0))
    swing = float(os.environ.get('SWING', 0))
    ws = p24rt.connect(port)
    rd = lambda a, n: p24rt.read(ws, a, n)  # noqa: E731

    def u16(a):
        return struct.unpack('<H', rd(a, 2))[0]

    def u32(a):
        return struct.unpack('<I', rd(a, 4))[0]

    def write(a, b):
        p24rt.call(ws, 'memory.write', address=a, base64=base64.b64encode(b).decode())

    def btn(**b):
        p24rt.call(ws, 'input.buttons.send', buttons=b)
    fs = p24rt.side0(ws)
    fo = next((f for f in p24rt.fighters(ws) if f != fs), None)
    owner = rd(u32(fs + 0x2F8) + 6, 1)[0]
    oowner = rd(u32(fo + 0x2F8) + 6, 1)[0]
    print('%s: player 0x%08X owner %d, attacker 0x%08X owner %d, %s, %.0f s' % (
        label, fs, owner, fo, oowner, 'NO EX (normal guard)' if noex else 'EX Mode kept', secs))
    for k in range(600):
        m = u16(fs + 0x180)
        if m == 1 or (k > 30 and m not in (0xFFFF, 1100, 1110, 1200, 1210)):
            break
        time.sleep(0.1)
    else:
        sys.exit('not in battle')

    def calls():
        if status is None:
            return None
        c = struct.unpack('<32I', rd(status + 0xC0, 0x80))
        return {n: c[n] for n in CNT}
    c0 = calls()
    sp, so = u32(fs + 0x52C), u32(fo + 0x52C)

    span = (min(sp, so), max(sp, so) + 0x20) if abs(so - sp) < 0x4000 else None

    def stats():
        """one poll = 3 debugger reads (more starve the emulator: 8 reads/poll ran the game at 0.6 logic frames/s)"""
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
    t0 = time.time()
    log, last = [], {}
    rec = []                # (t, pm, om, pbrv, obrv, php, ohp, ex)
    t_ex = t_hp = t_tp = t_r = t_poke = t_brv = 0.0
    r_down = None
    end = t0 + secs
    while time.time() < end:
        now = time.time()
        t = now - t0
        bp, bo, ((php, pmx, pbrv), (ohp, omx, obrv)) = stats()
        pm, om = struct.unpack_from('<H', bp, 0x100)[0], struct.unpack_from('<H', bo, 0x100)[0]
        ex = bp[0x5B2 - 0x80] >> 2 & 1
        rec.append((t, pm, om, pbrv, obrv, php, ohp, ex))
        for k, v in (('P', pm), ('O', om), ('Pbrv', pbrv), ('Obrv', obrv), ('Php', php), ('Ohp', ohp), ('EX', ex)):
            if last.get(k) != v:
                log.append('%.2f %s %d' % (t, k, v))
                last[k] = v
        # assisted: EX Mode kept / entered
        if not noex and now - t_ex > 0.5:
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
            if ohp < omx:                      # (the drop is already in rec: this poll read it first)
                log.append('%.2f assist attacker HP %d/%d -> full' % (t, ohp, omx))
                write(so + 8, struct.pack('<I', 0))
        if ocap and obrv > ocap and om < 10000:   # a reflected HP attack costs the attacker HP = his Bravery:
            write(so + 0x14, struct.pack('<h', ocap))   # keep it under his max HP so a reflect cannot KO him
            log.append('%.2f assist attacker Bravery %d -> cap %d' % (t, obrv, ocap))
        # assisted: keep the attacker near / far (only while nobody attacks)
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
        if obrv_set and now - t_brv > 4.0 and om < 10000 and obrv < obrv_set:
            t_brv = now
            write(so + 0x14, struct.pack('<h', obrv_set))
            log.append('%.2f assist attacker Bravery -> %d' % (t, obrv_set))
        # guard input
        if r_down is not None and now - r_down >= 0.2:
            btn(rtrigger=False)
            r_down = None
        if r_down is None and om >= 10000 and now - t_r > 0.45 and (pm not in GUARD or now - t_r > 0.9):
            btn(rtrigger=True)
            r_down = t_r = now
            log.append('%.2f R' % t)
        time.sleep(0.05)
    btn(rtrigger=False, square=False, circle=False)
    c1 = calls()
    if os.environ.get('LOG'):
        open(os.environ['LOG'], 'w').write('\n'.join(log) + '\n')
    # ---- summary
    guards, cur = [], None
    for r in rec:
        g = r[1] in GUARD
        if g and cur is None:
            cur = [r[0], r[0], r[7]]
        elif g:
            cur[1] = r[0]
        elif cur is not None:
            guards.append(cur)
            cur = None
    if cur:
        guards.append(cur)

    def in_guard(t, pad=0.35):
        return any(a - 0.05 <= t <= b + pad for a, b, _ in guards)
    met, react = 0, {}
    atk, prev = [], None
    for r in rec:                   # attack motions of the attacker (start, end, id)
        if r[2] >= 10000 and (prev is None or r[2] != prev[2]):
            atk.append([r[0], r[0], r[2]])
        elif r[2] >= 10000:
            atk[-1][1] = r[0]
        prev = r
    for a in atk:
        if any(not (b < a[0] - 0.05 or s > a[1] + 0.3) for s, b, _ in guards):
            met += 1
            nxt = next((r[2] for r in rec if r[0] > a[1] and r[2] != a[2]), None)
            k = 'recoil 9xx' if nxt and 900 <= nxt < 1000 else 'hurt 5xx-7xx' if nxt and 500 <= nxt < 800 else \
                'other %s' % nxt
            react[k] = react.get(k, 0) + 1
    moved, hp_drop, p_dmg, gain = [], [], [], []
    for a, b in zip(rec, rec[1:]):
        dp, do = b[3] - a[3], b[4] - a[4]
        if dp > 0 and do < 0 and b[1] < 10000 and in_guard(b[0]):
            moved.append((round(b[0], 2), dp, do))
        if b[6] < a[6] and in_guard(b[0]):
            hp_drop.append((round(b[0], 2), a[6] - b[6], a[4], b[4]))
        if b[5] < a[5] and b[1] in GUARD:
            p_dmg.append((round(b[0], 2), a[5] - b[5]))
    print('log: ' + ' | '.join(log))
    print('guards %d (EX %d), attacker attack motions %d, met by a guard %d -> %s' % (
        len(guards), sum(1 for g in guards if g[2]), len(atk), met, react))
    print('Bravery moved while guarding (t, player +, attacker -): %s' % moved)
    print('attacker HP drops while the player guards (t, HP lost, attacker Bravery before/after): %s' % hp_drop)
    print('player HP damage while guarding: %s' % (p_dmg or 'none'))
    if c0 is not None:
        print('stub_calls delta: %s' % ', '.join('%d %+d' % (n, (c1[n] - c0[n]) & 0xFFFFFFFF) for n in CNT))
    print('RESULT %s: guards %d met %d reactions %s, Bravery moves %d, attacker HP drops %d, player guard damage %d' % (
        label, len(guards), met, react, len(moved), len(hp_drop), len(p_dmg)))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print('RESULT FROZE/ERROR: %s %s' % (type(e).__name__, e))
        sys.exit(3)
