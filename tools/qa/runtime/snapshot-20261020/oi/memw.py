import base64, json, sys, struct, websocket
port, addr, hexdata = sys.argv[1], int(sys.argv[2], 0), bytes.fromhex(sys.argv[3])
ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=30, suppress_origin=True)
ws.send(json.dumps({'event': 'memory.write', 'address': addr, 'base64': base64.b64encode(hexdata).decode()}))
while True:
    r = json.loads(ws.recv())
    if r.get('event') in ('memory.write', 'error'):
        print(r); break
