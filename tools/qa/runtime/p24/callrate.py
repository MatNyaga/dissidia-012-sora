"""stub_calls[n] per game frame and per second (P2.4 pilot). Reads the status block (find_status address) and the
frame counter +0x324 of every fighter, twice, SECONDS apart. Optionally holds the left stick (STICK=x,y).
  python3 -I tools/qa/runtime/p24/callrate.py STATUS_ADDR [SECONDS=10] [PORT=41336] [STUB=0]
Read only (plus stick input when STICK is set)."""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402


def main():
    st = int(sys.argv[1], 0)
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    port = sys.argv[3] if len(sys.argv) > 3 else '41336'
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    ws = p24rt.connect(port)
    fs = p24rt.fighters(ws)
    stick = os.environ.get('STICK')

    def snap():
        c = p24rt.u32(ws, st + 0xC0 + 4 * n)
        fr = [p24rt.u32(ws, f + 0x324) for f in fs]
        return c, fr, time.time()
    if stick:
        x, y = map(float, stick.split(','))
        p24rt.call(ws, 'input.analog.send', stick='left', x=x, y=y)
        time.sleep(0.5)
    try:
        c0, f0, t0 = snap()
        time.sleep(secs)
        c1, f1, t1 = snap()
    finally:
        if stick:
            p24rt.call(ws, 'input.analog.send', stick='left', x=0, y=0)
    motions = [p24rt.fighter_info(ws, f)['motion'] for f in fs]
    ws.close()
    dfr = [(b - a) & 0xFFFFFFFF for a, b in zip(f0, f1)]
    dc = (c1 - c0) & 0xFFFFFFFF
    print('stub %d: +%d calls in %.1f s (%.1f/s); fighters %d, frames per fighter %s (%.1f fps); calls per fighter-frame '
          '%.3f; motions %s' % (n, dc, t1 - t0, dc / (t1 - t0), len(fs), dfr, (max(dfr) if dfr else 0) / (t1 - t0),
                                dc / max(1, sum(dfr)), motions))


if __name__ == '__main__':
    main()
