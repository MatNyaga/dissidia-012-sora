"""P2.4 step 1 runtime: one EX Burst of the player-1 (side 0) fighter, logged the same way on every disc (A/B).
notes/phase2/P2.4-tri.md §4.

  python3 -I tools/qa/runtime/p24/exburst_seq.py PORT MODE [LABEL]
     MODE full = mash O fast (MASH frames per tap, default 3) for up to MASH_SECS (default 12) s
          inc  = no O at all (the 180-unit charge timer ends the charge: incomplete, grade 0)
          incN = exactly N O taps, then stop (incomplete with grade N//5)
  env DISPATCH=0xADDR  break once at the burst dispatcher entry to learn the controller (a0) and log its state block
                       (P24-tri: STUB_0 0x089C1D20; oracle R4: TRI_DISPATCH 0x089C1C9C); unset = no state log
      SHOTS=DIR        game-window screenshots at every motion change of the player (+0.5 s for banners)
      WIN=0x...        window id for SHOTS when several PPSSPP windows exist
Steps (the same assisted RAM writes on every disc): wait for a battle motion, EX gauge -> 10000, R+Square (EX Mode),
teleport 1.5 units in front of the opponent facing it, Square (HP-attack chain start), R+Square x10 (EX Burst
trigger on hit), then MODE. Logs every motion change of both fighters, the TRI state block (state, taps, grade,
fill, timer) once per poll while it changes, and finally the player's position / motion / grounded state.
Refuses port 41335 (Mat's own profile). Writes game memory only for the assisted steps above.
"""
import base64
import json
import os
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402


def main():
    port, mode = sys.argv[1], sys.argv[2]
    label = sys.argv[3] if len(sys.argv) > 3 else mode
    ws = p24rt.connect(port)
    rd = lambda a, n: p24rt.read(ws, a, n)  # noqa: E731

    def u16(a):
        return struct.unpack('<H', rd(a, 2))[0]

    def u32(a):
        return struct.unpack('<I', rd(a, 4))[0]

    def f32(a):
        return struct.unpack('<f', rd(a, 4))[0]

    def write(a, b):
        p24rt.call(ws, 'memory.write', address=a, base64=base64.b64encode(b).decode())
    fs = p24rt.side0(ws)
    fo = next((f for f in p24rt.fighters(ws) if f != fs), None)
    owner = rd(u32(fs + 0x2F8) + 6, 1)[0]
    oowner = rd(u32(fo + 0x2F8) + 6, 1)[0] if fo else -1
    print('%s: player 0x%08X owner %d, opponent 0x%08X owner %d' % (label, fs, owner, fo or 0, oowner))
    shots = os.environ.get('SHOTS')
    win = os.environ.get('WIN')
    if shots:
        os.makedirs(shots, exist_ok=True)
        if not win:
            tree = subprocess.run(['xwininfo', '-root', '-tree'], capture_output=True, text=True).stdout
            ids = [ln.split()[0] for ln in tree.splitlines() if 'duodecim' in ln.lower() or 'ULUS10566 : DISSIDIA' in ln]
            if len(ids) != 1:
                sys.exit('%d game windows: set WIN=0x...' % len(ids))
            win = ids[0]
    log, last, t0 = LOG, {}, time.time()
    ctl = [None]
    states = []

    def shot(name, delay=0.0):
        if shots:
            subprocess.Popen(['sh', '-c', 'sleep %.2f; import -window %s %s/%s.png' % (delay, win, shots, name)])

    hp_t = [0.0]

    def poll(sec):
        end = time.time() + sec
        while time.time() < end:
            if time.time() - hp_t[0] > 0.4:                  # keep both fighters alive (assisted, every disc alike)
                hp_t[0] = time.time()
                for ff in (fs, fo):
                    st_ = u32(ff + 0x52C)
                    if 0x08800000 <= st_ < 0x0A000000:
                        write(st_ + 8, struct.pack('<I', 0))
            for nm, f in (('P', fs), ('O', fo)):
                if not f:
                    continue
                m = u16(f + 0x180)
                if last.get(nm) != m:
                    log.append('%.2f %s%d' % (time.time() - t0, nm, m))
                    last[nm] = m
                    if nm == 'P':
                        shot('%s_%05.2f_P%d' % (label, time.time() - t0, m))
                        if 8000 <= m < 9000:
                            shot('%s_%05.2f_P%d_b' % (label, time.time() - t0, m), 0.5)
            if ctl[0]:
                S = u32(ctl[0] + 0x14)
                if 0x08800000 <= S < 0x0A000000:
                    st = struct.unpack('<5I', rd(S, 0x1C)[:4] + rd(S + 4, 4) + rd(S + 0x10, 4) + rd(S + 0x14, 8))
                    rec = (st[0], st[1], st[2], round(struct.unpack('<f', struct.pack('<I', st[3]))[0], 1),
                           u32(S + 0x60))
                    if not states or states[-1][1] != rec:
                        states.append(('%.2f' % (time.time() - t0), rec))
            time.sleep(0.02)

    def press(btns, fr=12):
        p24rt.call(ws, 'input.buttons.send', buttons={b: True for b in btns})
        poll(fr / 60)
        p24rt.call(ws, 'input.buttons.send', buttons={b: False for b in btns})
    for k in range(600):
        m = u16(fs + 0x180)
        if m == 1 or (k > 30 and m not in (0xFFFF, 1100, 1110, 1200, 1210)):
            break
        time.sleep(0.1)
    else:
        sys.exit('not in battle')
    disp = os.environ.get('DISPATCH')
    y_ground = struct.unpack('<f', rd(fo + 0x84, 4))[0]

    def in_burst():
        return any(8100 <= int(x.split()[1][1:]) < 8700 for x in log if ' P' in x)
    for attempt in range(int(os.environ.get('TRIES', 8))):
        if in_burst():
            break
        if not rd(fs + 0x5B2, 1)[0] & 4:                     # EX Mode: fill the gauge (assisted), R+Square
            write(u32(fs + 0x52C) + 0x18, struct.pack('<f', 10000.0))
            poll(0.3)
            press(['rtrigger', 'square'], 24)
            poll(1.2)
        for ff in (fs, fo):                                  # HP refill of both fighters (assisted): damage S+8 -> 0
            st = u32(ff + 0x52C)
            if 0x08800000 <= st < 0x0A000000:
                write(st + 8, struct.pack('<I', 0))
        ox, oy, oz = struct.unpack('<3f', rd(fo + 0x80, 12))
        sx, sy, sz = struct.unpack('<3f', rd(fs + 0x80, 12))
        dx, dz = ox - sx, oz - sz
        n = max((dx * dx + dz * dz) ** 0.5, 1e-3)
        write(fs + 0x80, struct.pack('<3f', ox - dx / n * 1.5, oy, oz - dz / n * 1.5))
        write(fs + 0x90, struct.pack('<3f', dx / n, 0, dz / n))
        y_ground = oy
        log.append('%.2f attempt %d (EX %d)' % (time.time() - t0, attempt + 1, rd(fs + 0x5B2, 1)[0] >> 2 & 1))
        if disp and not ctl[0]:                              # learn the controller from the first dispatcher call
            p24rt.call(ws, 'cpu.breakpoint.add', address=int(disp, 0), enabled=True)
        poll(0.05)
        press(['square'])
        for k in range(10):
            poll(0.15)
            press(['rtrigger', 'square'], 8)
            if disp and not ctl[0]:
                st = p24rt.call(ws, 'cpu.status')     # (cpu.stepping events are eaten by call(): poll the status)
                if st.get('stepping') and st.get('pc') == int(disp, 0):
                    ctl[0] = p24rt.call(ws, 'cpu.getReg', name='a0')['uintValue']
                    p24rt.call(ws, 'cpu.breakpoint.remove', address=int(disp, 0))
                    p24rt.call(ws, 'cpu.resume')
                    log.append('%.2f controller 0x%08X' % (time.time() - t0, ctl[0]))
            if in_burst() and ctl[0] or in_burst() and not disp:
                break
        if disp and not ctl[0]:
            p24rt.call(ws, 'cpu.breakpoint.remove', address=int(disp, 0))
            p24rt.call(ws, 'cpu.resume')
        poll(0.8)
    if not in_burst():
        print('motions: ' + ' '.join(log))
        sys.exit('RESULT %s: no EX Burst started after the attempts' % label)
    mash = int(os.environ.get('MASH', 3))
    if mode == 'full':
        end = time.time() + float(os.environ.get('MASH_SECS', 12))
        while time.time() < end and last.get('P') not in (8500, 8501, 8600):
            press(['circle'], mash)
            poll(mash / 120)
    elif mode.startswith('inc') and mode != 'inc':
        for k in range(int(mode[3:])):
            press(['circle'], 4)
            poll(0.08)
    poll(float(os.environ.get('TAIL', 14)))       # the rest of the burst + the exit
    p24rt.call(ws, 'input.buttons.send', buttons={b: False for b in ('circle', 'square', 'rtrigger')})
    px, py, pz = struct.unpack('<3f', rd(fs + 0x80, 12))
    print('motions: ' + ' '.join(log))
    for t, rec in states:
        print('  state %s: state %d taps %d grade %d fill %.1f voice_latch %d' % ((t,) + rec))
    print('end: player motion %d, y %.3f (opponent y at the start %.3f), pos (%.2f, %.2f)' % (
        u16(fs + 0x180), py, y_ground, px, pz))
    seen = [int(x.split()[1][1:]) for x in log if ' P' in x]
    print('RESULT %s: 8500 %s, 8501 %s, 8600 %s, back to stance %s' % (
        label, 8500 in seen, 8501 in seen, 8600 in seen, any(s in (1, 2, 3, 4, 5, 6) for s in seen[seen.index(8501):])
        if 8501 in seen else '-'))


LOG = []


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # noqa: BLE001  (debugger timeout = the game stopped answering)
        print('motions: ' + ' '.join(LOG))
        print('RESULT FROZE/ERROR: %s %s' % (type(e).__name__, e))
        sys.exit(3)
