import json,base64,struct,websocket
ws=websocket.create_connection('ws://127.0.0.1:41336/debugger',timeout=30,suppress_origin=True)
def rd(a,n):
    ws.send(json.dumps({'event':'memory.read','address':a,'size':n}))
    while True:
        r=json.loads(ws.recv())
        if r.get('event') in('memory.read','error'): return base64.b64decode(r.get('base64',''))
p=struct.unpack('<I',rd(0x089D726C,4))[0]
w=struct.unpack('<I',rd(p+0x9C,4))[0]; a0=struct.unpack('<I',rd(p+0xA0,4))[0]
print('w9C %08x new-bits(TR,WT,SS,KHset,Avatar)=%s  wA0 %08x'%(w,[(w>>b)&1 for b in (15,16,17,18,19)],a0))
