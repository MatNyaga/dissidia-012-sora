"""Count sceIo calls/bytes during a scripted navigation. usage: ionav.py PORT OUT.json BUTTON[:wait] ..."""
import json, sys, time, websocket, collections, threading
port, out = sys.argv[1], sys.argv[2]
seq = sys.argv[3:]
STUBS = {0x89c5800:'scePower_469989ad'}
_X = {0x89c5e30:'sceIoRead',0x89c5e38:'sceIoLseekAsync',0x89c5e50:'sceIoOpenAsync',0x89c5e58:'sceIoReadAsync',0x89c5ea8:'sceIoOpen',0x89c5eb8:'sceIoLseek',
         0x9b8c99c:'mod2.sceIoRead',0x9b8c9ec:'mod2.sceIoOpen',0x9b8c9fc:'mod2.sceIoLseek'}
ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=30, suppress_origin=True)
def send(e, **a): ws.send(json.dumps(dict(event=e, **a)))
def wait(*ev):
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in ev + ('error',): return r
def call(e, **a): send(e, **a); return wait(e)
def reg(n): return call('cpu.getReg', name=n)['uintValue']
def mem_str(a):
    import base64
    r = call('memory.read', address=a, size=96)
    b = base64.b64decode(r['base64']); return b.split(b'\0')[0].decode('latin-1')
for s in STUBS: call('cpu.breakpoint.add', address=s, enabled=True)
log = []; ws.settimeout(1.0)
def pump(secs):
    t0 = time.time()
    while time.time() - t0 < secs:
        try: r = wait('cpu.stepping')
        except websocket.WebSocketTimeoutException: continue
        pc = r['pc']; n = STUBS.get(pc)
        if n is None: send('cpu.resume'); continue
        e = dict(fn=n, ticks=r['ticks'])
        if n == 'scePower_469989ad': e.update(a0=reg('a0'), a1=reg('a1'), a2=reg('a2'), ra=hex(reg('ra'))); print('CLOCK', e, flush=True)
        elif 'Read' in n: e['fd'] = reg('a0'); e['size'] = reg('a2')
        elif 'Lseek' in n: e['fd'] = reg('a0'); e['off'] = reg('a2') | (reg('a3') << 32); e['whence'] = reg('t0')
        elif 'Open' in n: e['path'] = mem_str(reg('a0'))
        log.append(e); send('cpu.resume')
try:
    for step in seq:
        b, _, w = step.partition(':'); w = float(w or 3)
        if b != 'wait':
            send('input.buttons.press', button=b, duration=6)
        pump(w)
finally:
    ws.settimeout(30)
    for s in STUBS: call('cpu.breakpoint.remove', address=s)
    send('cpu.resume')
json.dump(log, open(out, 'w'))
c = collections.Counter(e['fn'] for e in log); by = collections.Counter()
for e in log:
    if 'size' in e: by[e['fn']] += e['size']
print('calls', dict(c)); print('bytes requested', dict(by), 'total', sum(by.values()))
print('opens', [e['path'] for e in log if 'path' in e][:30])
