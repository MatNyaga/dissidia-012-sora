import base64,json,struct,sys,time,websocket
ws=websocket.create_connection('ws://127.0.0.1:41336/debugger',timeout=30,suppress_origin=True)
EV=[]
def call(ev,**a):
    ws.send(json.dumps(dict(event=ev,**a)))
    while True:
        r=json.loads(ws.recv())
        if r.get('event')=='cpu.stepping' and ev!='cpu.stepping': EV.append(r); continue
        if r.get('event') in (ev,'error'): return r
def rd(a,n): return base64.b64decode(call('memory.read',address=a,size=n).get('base64',''))
def wr(a,b): call('memory.write',address=a,base64=base64.b64encode(b).decode())
def regs():
    g=call('cpu.getAllRegs'); return dict(zip(g['categories'][0]['registerNames'],g['categories'][0]['uintValues']))
def waitstep(t):
    end=time.time()+t
    while time.time()<end:
        if EV: return EV.pop(0)
        ws.settimeout(0.5)
        try:
            r=json.loads(ws.recv())
            if r.get('event')=='cpu.stepping': ws.settimeout(30); return r
        except websocket.WebSocketTimeoutException: pass
        ws.settimeout(30)
    return None
print('patch words', hex(struct.unpack('<I',rd(0x0888B61C,4))[0]), hex(struct.unpack('<I',rd(0x089CA530,4))[0]))
force=sys.argv[1]=='sora'
BPS=[0x0888B544,0x0888B648,0x0888B660,0x0888B6AC]
for b in BPS: call('cpu.breakpoint.add',address=b,enabled=True)
a0=None
try:
    t0=time.time()
    while time.time()-t0<float(sys.argv[2]):
        r=waitstep(1)
        if not r: continue
        g=regs(); pc=g['pc']
        if pc==0x0888B544:
            a0=g['a0']; mode=struct.unpack('<I',rd(a0+0x4C,4))[0]; ob=rd(0x09AFC900,1)[0]
            print('pick a0 %08x mode %d  byte@09AFC900=%d'%(a0,mode,ob),flush=True)
            if force: wr(0x09AFC900,b'\x21'); print('  forced owner 33',flush=True)
        elif pc==0x0888B660: print('  0x0888B660 v0=%d'%struct.unpack('<i',struct.pack('<I',g['v0']))[0],flush=True)
        else: print('  hit %08x'%pc,flush=True)
        call('cpu.resume')
        if a0 and pc==0x0888B544:
            pass
        if a0 and pc not in (0x0888B544,):
            pass
    if a0: print('+0x804 =',struct.unpack('<i',rd(a0+0x804,4))[0])
finally:
    for b in BPS: call('cpu.breakpoint.remove',address=b)
    call('cpu.resume')
