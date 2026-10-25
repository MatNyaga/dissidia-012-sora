"""Per-frame CPU ticks via PPSSPP debugger: break at sceDisplayWaitVblankStart(CB) stub, runUntil ra.
usage: frames.py PORT N [label]"""
import json, sys, websocket, statistics
port, N = sys.argv[1], int(sys.argv[2])
STUBS = [0x89c5ad0, 0x89c5ac8]
ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=60, suppress_origin=True)
def send(event, **a): ws.send(json.dumps(dict(event=event, **a)))
def wait(*events):
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in events + ('error',): return r
def call(event, **a):
    send(event, **a); return wait(event)
for s in STUBS:
    call('cpu.breakpoint.add', address=s, enabled=True)
hits, rets, ras, stubs = [], [], [], []
try:
    for i in range(N + 1):
        r = wait('cpu.stepping')
        hits.append(r['ticks']); stubs.append(r['pc'])
        ra = call('cpu.getReg', name='ra')['uintValue']
        ras.append(ra)
        for s in STUBS: call('cpu.breakpoint.update', address=s, enabled=False)
        send('cpu.runUntil', address=ra)
        r = wait('cpu.stepping')
        rets.append(r['ticks'])
        for s in STUBS: call('cpu.breakpoint.update', address=s, enabled=True)
        send('cpu.resume')
finally:
    for s in STUBS: call('cpu.breakpoint.remove', address=s)
    send('cpu.resume')
busy = [hits[i+1] - rets[i] for i in range(N)]
fb = [busy[i] + busy[i+1] for i in range(0, N - 1, 2)]
period = [hits[i+1] - hits[i] for i in range(N)]
wait_t = [rets[i] - hits[i] for i in range(N)]
print('label', sys.argv[3] if len(sys.argv) > 3 else '', 'frames', N, 'ras', sorted(set(hex(x) for x in ras)), 'stubs', sorted(set(hex(x) for x in stubs)))
print('busy  median %d mean %d min %d max %d' % (statistics.median(busy), statistics.mean(busy), min(busy), max(busy)))
print('FRAME busy (2 waits) median %d mean %d min %d max %d n %d' % (statistics.median(fb), statistics.mean(fb), min(fb), max(fb), len(fb)))
print('period median %d mean %d' % (statistics.median(period), statistics.mean(period)))
print('wait  median %d' % statistics.median(wait_t))
print("busy list", busy[:20]); print("waits", wait_t[:12]); print("ras", [hex(x) for x in ras[:12]]); print("hits", hits[:8]); print("rets", rets[:8])
