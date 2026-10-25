"""python3 -I btn.py STEP... ; STEP = btn+btn:frames | wait:frames"""
import json, sys, time, websocket
ws = websocket.create_connection('ws://127.0.0.1:41336/debugger', timeout=30, suppress_origin=True)
def call(ev, **a):
    ws.send(json.dumps(dict(event=ev, **a)))
    while True:
        r = json.loads(ws.recv())
        if r.get('event') in (ev, 'error'): return r
for step in sys.argv[1:]:
    names, fr = step.rsplit(':', 1); sec = int(fr) / 60
    if names == 'wait': time.sleep(sec); continue
    b = names.split('+'); call('input.buttons.send', buttons={x: True for x in b}); time.sleep(sec)
    call('input.buttons.send', buttons={x: False for x in b}); time.sleep(0.15)
