"""P2.4 freeze-fix runtime (notes/phase2/P2.4-tri.md §8): count the voice calls the MODULE makes (bar-full voice).
Breaks on the module's 16-byte-aligning thunk gt_0x0884EA08 (module code: breakpoints there are reliable, unlike on
game functions), logs a1 (voice id) and the thunk's sp alignment per hit, resumes at once and releases all buttons.
  python3 -I tools/qa/runtime/p24/voicebp.py PORT SECS [THUNK_OFF WRAP0_OFF]
THUNK_OFF / WRAP0_OFF = module offsets of gt_0x0884EA08 / wrap_tri_dispatch (default 0x284 / 0x388 = engine 2.1.1);
the thunk's address = live FN_PTR[0] (0x089C1CA0, = &wrap_tri_dispatch) - WRAP0_OFF + THUNK_OFF.
"""
import json
import sys
import time

import websocket


def main():
    port, secs = sys.argv[1], float(sys.argv[2])
    toff = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x284
    woff = int(sys.argv[4], 0) if len(sys.argv) > 4 else 0x388
    if port == '41335':
        sys.exit('refusing Mat\'s port')
    ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=10, suppress_origin=True)

    def call(ev, **a):
        ws.send(json.dumps(dict(event=ev, **a)))
        while True:
            r = json.loads(ws.recv())
            if r.get('event') in (ev, 'error'):
                return r
    import base64
    import struct
    fn0 = struct.unpack('<I', base64.b64decode(call('memory.read', address=0x089C1CA0, size=4)['base64']))[0]
    thunk = fn0 - woff + toff
    print('FN_PTR[0] 0x%08X -> thunk gt_0x0884EA08 at 0x%08X' % (fn0, thunk))
    call('cpu.breakpoint.add', address=thunk, enabled=True)
    t0, hits = time.time(), []
    try:
        while time.time() - t0 < secs:
            st = call('cpu.status')
            if st.get('stepping') and st.get('pc') == thunk:
                regs = {n: call('cpu.getReg', name=n)['uintValue'] for n in ('a0', 'a1', 'a2', 'sp', 'ra')}
                hits.append(regs)
                print('%.2f voice a0 %08x a1 %08x (%d) a2 %d sp %08x (sp %% 16 = %d) ra %08x' % (
                    time.time() - t0, regs['a0'], regs['a1'], regs['a1'], regs['a2'], regs['sp'], regs['sp'] % 16,
                    regs['ra']), flush=True)
                call('cpu.resume')
                call('input.buttons.send', buttons={b: False for b in ('circle', 'square', 'rtrigger', 'cross')})
            time.sleep(0.02)
    finally:
        call('cpu.breakpoint.remove', address=thunk)
        st = call('cpu.status')
        if st.get('stepping'):
            call('cpu.resume')
    print('module voice calls: %d (%s)' % (len(hits), ', '.join('%d' % h['a1'] for h in hits)))


if __name__ == '__main__':
    main()
