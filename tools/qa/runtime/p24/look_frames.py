"""P2.4 step 2 runtime: FRAME-EXACT screenshots of Sora's EX Reflect barrier (the same frames after the guard press on
every disc), for the side-by-side look comparison with the oracle (notes/phase2/P2.4-reflect.md).

  python3 -I tools/qa/runtime/p24/look_frames.py PORT LABEL OUTDIR [GUARDS=2]
  env X, Y, Z   the player's spot (default X/Z = the start spot, Y = 0 = Order's Sanctuary floor); the CPU is put at
                (X, Y, Z + DIST), DIST env default 30, and both face each other; WIN=0x... game window
How: the run steps from vblank to vblank with breakpoints on the sceDisplayWaitVblankStart stubs (frames.py method):
 - 120 vblanks of settling: at every stop both fighters are put back on their spots (assisted writes), EX gauge -> 10000,
   EX Mode entered with R+Square once if needed (then 180 more vblanks);
 - vblank 0: R pressed; R released at vblank 8; display window captured (import -window, while the CPU is held there, so the
   window shows that halted frame; gpu.buffer.screenshot answers "Could not download output" while stepping) at vblanks
   FRAMES (env, default
   2,4,6,8,10,12,14,16,20,24,30,40) -> OUTDIR/LABEL_g<k>_f<NN>.png, the player's motion logged per capture;
 - breakpoints removed, buttons released, CPU resumed.
Refuses port 41335. Breakpoints stop the CPU by design here; they are always removed in a finally block.
"""
import base64
import json
import os
import struct
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402
import time  # noqa: E402

STUBS = [0x089C5AD0, 0x089C5AC8]        # sceDisplayWaitVblankStart(CB) import stubs (frames.py)


def main():
    port, label, out = sys.argv[1], sys.argv[2], sys.argv[3]
    guards = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    frames = [int(x) for x in os.environ.get('FRAMES', '2,4,6,8,10,12,14,16,20,24,30,40').split(',')]
    os.makedirs(out, exist_ok=True)
    ws = p24rt.connect(port)

    def send(ev, **a):
        ws.send(json.dumps(dict(event=ev, **a)))

    def wait(*evs):
        while True:
            r = json.loads(ws.recv())
            if r.get('event') in evs + ('error',):
                return r

    def call(ev, **a):
        send(ev, **a)
        return wait(ev)

    def rd(a, n):
        return base64.b64decode(call('memory.read', address=a, size=n).get('base64', ''))

    def write(a, b):
        call('memory.write', address=a, base64=base64.b64encode(b).decode())
    env = dict(os.environ, DISPLAY=os.environ.get('DISPLAY', ':0'))
    win = os.environ.get('WIN')
    if not win:
        tree = subprocess.run(['xwininfo', '-root', '-tree'], capture_output=True, text=True, env=env).stdout
        ids = [ln.split()[0] for ln in tree.splitlines() if 'duodecim' in ln.lower() or 'ULUS10566 : DISSIDIA' in ln]
        if len(ids) != 1:
            sys.exit('%d game windows: set WIN=0x...' % len(ids))
        win = ids[0]
    fs = p24rt.side0(ws)
    fo = next((f for f in p24rt.fighters(ws) if f != fs), None)
    px, _, pz = struct.unpack('<3f', rd(fs + 0x80, 12))
    X, Z = float(os.environ.get('X', px)), float(os.environ.get('Z', pz))
    Y = float(os.environ.get('Y', 0.0))
    DIST = float(os.environ.get('DIST', 30.0))
    sp = struct.unpack('<I', rd(fs + 0x52C, 4))[0]
    print('%s: player 0x%08X, CPU 0x%08X, spot (%.2f, %.2f, %.2f), frames %s' % (label, fs, fo, X, Y, Z, frames))

    def place():
        write(fs + 0x80, struct.pack('<3f', X, Y, Z))
        write(fs + 0x90, struct.pack('<3f', 0.0, 0.0, 1.0))
        write(fo + 0x80, struct.pack('<3f', X, Y, Z + DIST))
        write(fo + 0x90, struct.pack('<3f', 0.0, 0.0, -1.0))

    def step():                         # resume to the next vblank stop (recover a missed stop event via cpu.status)
        send('cpu.resume')
        ws.settimeout(10)
        try:
            return wait('cpu.stepping')
        except Exception:  # noqa: BLE001
            ws.settimeout(60)
            st = call('cpu.status')
            if not st.get('stepping'):
                send('cpu.resume')
            return wait('cpu.stepping')
        finally:
            ws.settimeout(60)
    for s in STUBS:
        call('cpu.breakpoint.add', address=s, enabled=True)
    try:
        wait('cpu.stepping')
        for g in range(1, guards + 1):
            call('input.buttons.send', buttons={'rtrigger': False, 'square': False})
            for k in range(120):
                place()
                write(sp + 8, struct.pack('<I', 0))
                step()
            if not rd(fs + 0x5B2, 1)[0] & 4:
                write(sp + 0x18, struct.pack('<f', 10000.0))
                call('input.buttons.send', buttons={'rtrigger': True, 'square': True})
                for k in range(24):
                    step()
                call('input.buttons.send', buttons={'rtrigger': False, 'square': False})
                for k in range(180):
                    place()
                    step()
            write(sp + 0x18, struct.pack('<f', 10000.0))
            for k in range(30):
                place()
                step()
            log = []
            call('input.buttons.send', buttons={'rtrigger': True})
            for f in range(max(frames) + 1):
                write(fo + 0x80, struct.pack('<3f', X, Y, Z + DIST))
                if f == 8:
                    call('input.buttons.send', buttons={'rtrigger': False})
                if f in frames:          # CPU held at this vblank: the window shows the halted frame
                    time.sleep(0.25)
                    ok = subprocess.run(['import', '-window', win, os.path.join(out, '%s_g%d_f%02d.png' % (label, g, f))],
                                        env=env).returncode == 0
                    log.append((f, struct.unpack('<H', rd(fs + 0x180, 2))[0], 'ok' if ok else 'import failed'))
                step()
            print('guard %d: (vblank, motion, shot) %s; EX %d' % (g, log, rd(fs + 0x5B2, 1)[0] >> 2 & 1))
    finally:
        for s in STUBS:
            call('cpu.breakpoint.remove', address=s)
        call('input.buttons.send', buttons={'rtrigger': False, 'square': False, 'circle': False})
        send('cpu.resume')
    print('RESULT %s: %d guards, frame-exact display captures in %s' % (label, guards, out))


if __name__ == '__main__':
    main()
