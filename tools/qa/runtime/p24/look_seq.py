"""P2.4 step 2 runtime: screenshots of Sora's EX Reflect barrier at fixed times after the guard press, the same assisted
steps on every disc, for a side-by-side look comparison (notes/phase2/P2.4-reflect.md).

  python3 -I tools/qa/runtime/p24/look_seq.py PORT LABEL OUTDIR [GUARDS=3]
  env WIN=0x...   game window id (required when several PPSSPP windows exist)
Steps per guard (assisted memory writes, identical on every disc): the player is put at a fixed spot (X, Z env, default
the spot found at the start) facing +Z, the CPU 14 units ahead (re-placed every 0.25 s so it cannot reach the player),
the player's HP refilled, EX gauge -> 10000 and R+Square (EX Mode) when not in EX, 2.5 s wait, then R for 12 frames and
game-window screenshots (`import -window`) every 0.07 s for 1.0 s after the press: OUTDIR/LABEL_g<k>_<ms>.png (ms =
time after the press, as sent). Also logs the player's motion at each shot. Refuses port 41335.
"""
import base64
import os
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402


def main():
    port, label, out = sys.argv[1], sys.argv[2], sys.argv[3]
    guards = int(sys.argv[4]) if len(sys.argv) > 4 else 3
    os.makedirs(out, exist_ok=True)
    win = os.environ.get('WIN')
    if not win:
        tree = subprocess.run(['xwininfo', '-root', '-tree'], capture_output=True, text=True,
                              env=dict(os.environ, DISPLAY=os.environ.get('DISPLAY', ':0'))).stdout
        ids = [ln.split()[0] for ln in tree.splitlines() if 'duodecim' in ln.lower() or 'ULUS10566 : DISSIDIA' in ln]
        if len(ids) != 1:
            sys.exit('%d game windows: set WIN=0x...' % len(ids))
        win = ids[0]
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
    px, py, pz = struct.unpack('<3f', rd(fs + 0x80, 12))
    X = float(os.environ.get('X', px))
    Z = float(os.environ.get('Z', pz))
    py = float(os.environ.get('Y', py))          # Y=0 = Order's Sanctuary floor (else a jumping start gives air guards)
    print('%s: player 0x%08X, CPU 0x%08X, spot (%.2f, %.2f) y %.2f, window %s' % (label, fs, fo, X, Z, py, win))

    oy = struct.unpack('<f', rd(fo + 0x84, 4))[0]
    sp = u32(fs + 0x52C)

    def place():                # 3 requests (more per cycle starve the emulator, see reflect_seq.py)
        write(fs + 0x80, struct.pack('<3f', X, py, Z))
        write(fs + 0x90, struct.pack('<3f', 0.0, 0.0, 1.0))
        write(fo + 0x80, struct.pack('<3f', X, oy, Z + 14.0))

    def wait(sec):
        end = time.time() + sec
        while time.time() < end:
            place()
            time.sleep(0.25)
        write(sp + 8, struct.pack('<I', 0))
    env = dict(os.environ, DISPLAY=os.environ.get('DISPLAY', ':0'))
    for g in range(1, guards + 1):
        wait(0.6)
        if not rd(fs + 0x5B2, 1)[0] & 4:
            write(sp + 0x18, struct.pack('<f', 10000.0))
            btn(rtrigger=True, square=True)
            time.sleep(0.4)
            btn(rtrigger=False, square=False)
        wait(2.5)
        write(sp + 0x18, struct.pack('<f', 10000.0))
        place()
        t0 = time.time()
        btn(rtrigger=True)
        procs, motions = [], []
        k = 0
        while time.time() - t0 < 1.0:
            ms = int((time.time() - t0) * 1000)
            procs.append(subprocess.Popen(['import', '-window', win, os.path.join(out, '%s_g%d_%04d.png' % (label, g, ms))],
                                          env=env))
            if k == 3:
                btn(rtrigger=False)
            motions.append((ms, struct.unpack('<H', rd(fs + 0x180, 2))[0]))
            k += 1
            time.sleep(0.07)
        for p in procs:
            p.wait()
        print('guard %d: shots %d, motions %s, EX %d' % (g, len(procs), motions, rd(fs + 0x5B2, 1)[0] >> 2 & 1))
    btn(rtrigger=False, square=False)
    print('RESULT %s: %d guards captured into %s' % (label, guards, out))


if __name__ == '__main__':
    main()
