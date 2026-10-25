import json, sys, websocket, base64
ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % sys.argv[1], timeout=120, suppress_origin=True)
ws.send(json.dumps({'event': 'gpu.record.dump'}))
while True:
    r = json.loads(ws.recv())
    if r.get('event') in ('gpu.record.dump', 'error'): break
print({k: (v[:80] if isinstance(v, str) else v) for k, v in r.items()})
uri = r.get('uri', '')
if ',' in uri:
    open(sys.argv[2], 'wb').write(base64.b64decode(uri.split(',', 1)[1]))
    print('saved', sys.argv[2])
