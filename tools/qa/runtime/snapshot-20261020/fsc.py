import base64,json,struct,sys,time,websocket
VT=0x08B3A9A8
ws=websocket.create_connection('ws://127.0.0.1:41336/debugger',timeout=90,suppress_origin=True)
def call(ev,**a):
    ws.send(json.dumps(dict(event=ev,**a)))
    while True:
        r=json.loads(ws.recv())
        if r.get('event') in (ev,'error'): return r
def rd(a,n): return base64.b64decode(call('memory.read',address=a,size=n).get('base64',''))
pat=struct.pack('<I',VT)
for base in range(0x08800000,0x0A000000,0x100000):
    t=time.time(); blk=rd(base,0x100000)
    i=blk.find(pat)
    while i>=0:
        if i%4==0:
            f=base+i-0x544; obj=struct.unpack('<I',rd(f+0x2F8,4))[0]
            if 0x08800000<=obj<0x0A000000: print('fighter %08x owner %d'%(f,rd(obj+6,1)[0]))
        i=blk.find(pat,i+1)
    if time.time()-t>2: print('slow',hex(base),time.time()-t)
