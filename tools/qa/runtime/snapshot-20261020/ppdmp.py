"""Summarise a PPSSPP GE frame dump (.ppdmp v6): commands by type, GE register words, prims, textures."""
import struct, subprocess, sys, collections
def unz(b):
    return subprocess.run(['zstd', '-d', '-c'], input=b, capture_output=True, check=True).stdout
d = open(sys.argv[1], 'rb').read()
assert d[:8] == b'PPSSPPGE'
ver, = struct.unpack_from('<I', d, 8)
o = 24
ncmd, pbsz = struct.unpack_from('<II', d, o); o += 8
csz, = struct.unpack_from('<I', d, o); o += 4
cmds = unz(d[o:o + csz]); o += csz
psz, = struct.unpack_from('<I', d, o); o += 4
pb = unz(d[o:o + psz])
assert len(pb) == pbsz, (len(pb), pbsz)
rec = len(cmds) // ncmd
TN = {0:'INIT',1:'REGISTERS',2:'VERTICES',3:'INDICES',4:'CLUT',5:'TRANSFERSRC',6:'MEMSET',7:'MEMCPYDEST',8:'MEMCPYDATA',9:'DISPLAY',10:'CLUTADDR',11:'EDRAMTRANS'}
byt = collections.Counter(); cnt = collections.Counter()
prims = 0; verts = 0; regs = 0; texlist = []
st = dict(tfmt=0, tmode=0, tw=0, th=0, ten=0, tb0=0, tbw=0)
draws = collections.Counter()
opc = collections.Counter()
for i in range(ncmd):
    t, sz, ptr = struct.unpack_from('<BII', cmds, i * rec)
    name = TN.get(t, 'TEXTURE%d' % (t - 0x10) if 0x10 <= t < 0x18 else 'FRAMEBUF%d' % (t - 0x18) if 0x18 <= t < 0x20 else 't%d' % t)
    cnt[name] += 1; byt[name] += sz
    if t == 1:
        for k in range(0, sz, 4):
            w, = struct.unpack_from('<I', pb, ptr + k)
            op = w >> 24; regs += 1; opc[op] += 1
            v = w & 0xFFFFFF
            if op == 0xC3: st['tfmt'] = v & 0xF
            elif op == 0xC2: st['tmode'] = v
            elif op == 0xB8: st['tw'] = 1 << (v & 0xF); st['th'] = 1 << ((v >> 8) & 0xF)
            elif op == 0x1E: st['ten'] = v & 1
            elif op == 0xA0: st['tb0'] = (st['tb0'] & 0xFF000000) | v
            elif op == 0xA8: st['tbw'] = v & 0xFFFF; st['tb0'] = (st['tb0'] & 0xFFFFFF) | ((v >> 16 & 0xFF) << 24)
            if op == 0x04:  # PRIM
                prims += 1; verts += w & 0xFFFF
                if st['ten']:
                    draws[(st['tfmt'], st['tmode'] & 1, st['tw'], st['th'], st['tb0'])] += 1
    if 0x10 <= t < 0x18:
        texlist.append(sz)
print('version', ver, 'commands', ncmd, 'pushbuf', pbsz, 'rec', rec)
for k in sorted(cnt): print('  %-12s n=%5d bytes=%8d' % (k, cnt[k], byt[k]))
print('GE words', regs, 'PRIM', prims, 'verts', verts, 'BEZIER/SPLINE', opc[5] + opc[6], 'TEXFLUSH', opc[0xCB], 'TEXSYNC', opc[0xCC])
print('textures', len(texlist), 'tex bytes', sum(texlist), 'sizes', sorted(collections.Counter(texlist).items(), key=lambda x: -x[0]*x[1])[:12])

FMT = {0:'565',1:'5551',2:'4444',3:'8888',4:'CLUT4',5:'CLUT8',6:'CLUT16',7:'CLUT32',8:'DXT1',9:'DXT3',10:'DXT5'}
bpp = {0:16,1:16,2:16,3:32,4:4,5:8,6:16,7:32,8:4,9:8,10:8}
agg = collections.Counter(); uniq = collections.Counter(); ubytes = collections.Counter()
for (f, sw, w, h, a), n in draws.items():
    key = (FMT.get(f, f), 'swz' if sw else 'LINEAR')
    agg[key] += n; uniq[key] += 1; ubytes[key] += w * h * bpp.get(f, 16) // 8
print('textured draws by format/swizzle: draws, unique textures, unique bytes')
for k in sorted(agg): print('  ', k, agg[k], uniq[k], ubytes[k])
print('unique textures', len(draws), 'unique tex bytes', sum(w*h*bpp.get(f,16)//8 for (f,sw,w,h,a) in draws))
if len(sys.argv) > 2:
    for (f, sw, w, h, a), n in sorted(draws.items(), key=lambda x: x[0][4]):
        print('   tex %08x %s %s %dx%d draws %d' % (a, FMT.get(f, f), 'swz' if sw else 'LIN', w, h, n))
