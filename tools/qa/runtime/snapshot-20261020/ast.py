import base64,json,struct,sys,time,subprocess,websocket
ws=websocket.create_connection('ws://127.0.0.1:41336/debugger',timeout=30,suppress_origin=True)
def call(ev,**a):
    ws.send(json.dumps(dict(event=ev,**a)))
    while True:
        r=json.loads(ws.recv())
        if r.get('event') in (ev,'error'): return r
def rd(a,n): return base64.b64decode(call('memory.read',address=a,size=n).get('base64',''))
def wr(a,b): call('memory.write',address=a,base64=base64.b64encode(b).decode())
P,O=158645712,158700768
st=struct.unpack('<I',rd(P+0x52C,4))[0]; ost=struct.unpack('<I',rd(O+0x52C,4))[0]
W=subprocess.run(['sh','-c',"xwininfo -root -tree | grep -i duodecim | head -1 | awk '{print $1}'"],capture_output=True,text=True).stdout.strip()
def shot(n): subprocess.run(['import','-window',W,'-resize','50%','dumps/screens/rr12/%s.png'%n])
def press(b,fr):
    call('input.buttons.send',buttons={x:True for x in b}); time.sleep(fr/60); call('input.buttons.send',buttons={x:False for x in b})
def info(t): 
    g=struct.unpack('<f',rd(st+0x1c,4))[0]; ob=struct.unpack('<f',rd(ost+0x10,4))[0]; oh=struct.unpack('<i',rd(ost+0x8,4))[0]
    print('%s assist=%.0f  opp brave=%.0f hp=%d'%(t,g,ob,oh),flush=True)
tag=sys.argv[1]; air=sys.argv[2]=='air'; btn=sys.argv[3]
# teleport player 4 m in front of opponent
ox,oy,oz=struct.unpack('<3f',rd(O+0x80,12)); sx,sy,sz=struct.unpack('<3f',rd(P+0x80,12)); dx,dz=ox-sx,oz-sz; n=max((dx*dx+dz*dz)**.5,1e-3)
wr(P+0x80,struct.pack('<3f',ox-dx/n*4,oy,oz-dz/n*4)); wr(P+0x90,struct.pack('<3f',dx/n,0,dz/n))
wr(st+0x1c,struct.pack('<f',10000.0)); time.sleep(0.3); info(tag+' before')
if air: press(['cross'],8); time.sleep(0.3)
call('input.buttons.send',buttons={'rtrigger':True}); time.sleep(0.08); call('input.buttons.send',buttons={btn:True}); time.sleep(0.25); call('input.buttons.send',buttons={btn:False,'rtrigger':False})
for i in range(4):
    time.sleep(0.5); shot('%s_%d'%(tag,i))
time.sleep(2); info(tag+' after')
