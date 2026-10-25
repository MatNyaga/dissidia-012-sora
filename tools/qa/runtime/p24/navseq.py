"""Button sequences over ONE debugger connection (P2.4 step 2): PPSSPP's debugger server wedged twice after many short
connections (every p24rt.py `press` opens one); this does a whole menu walk with one.

  python3 -I tools/qa/runtime/p24/navseq.py PORT STEP [STEP ...]
  STEP = BUTTONS[:WAIT]   BUTTONS = cross | up+square ...; held DUR frames (env, default 8), then WAIT s (default 0.5)
         shot=NAME        game-window screenshot via shot.sh (SHOTDIR / WIN env as shot.sh)
         sleep=S          wait S s
Refuses port 41335.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402


def main():
    port = sys.argv[1]
    ws = p24rt.connect(port)
    dur = int(os.environ.get('DUR', 8)) / 60
    here = os.path.dirname(os.path.abspath(__file__))
    for st in sys.argv[2:]:
        if st.startswith('shot='):
            subprocess.run(['sh', os.path.join(here, 'shot.sh'), st[5:]], check=False)
            continue
        if st.startswith('sleep='):
            time.sleep(float(st[6:]))
            continue
        b, _, w = st.partition(':')
        bs = b.split('+')
        p24rt.call(ws, 'input.buttons.send', buttons={x: True for x in bs})
        time.sleep(dur)
        p24rt.call(ws, 'input.buttons.send', buttons={x: False for x in bs})
        time.sleep(float(w) if w else 0.5)
    ws.close()
    print('navseq done: %d steps' % (len(sys.argv) - 2))


if __name__ == '__main__':
    main()
