import json, websocket
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=20, suppress_origin=True)
def call(ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'): return r
r = call('cpu.getAllRegs')
for cat in r.get('categories', []):
    if cat['name'] == 'GPR':
        print(' '.join('%s=%08x' % (n, v) for n, v in zip(cat['registerNames'], cat['uintValues'])))
print(call('cpu.status'))
