import sys, struct
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..', '..', '..', '..', 'scripts'))
from voice_text import KEY
from spot33_museum import decode
iso = sys.argv[1]; pats = sys.argv[2:]
S = 0x800
f = open(iso, 'rb')
base = 26000*S
f.seek(base+8); count, = struct.unpack('<I', f.read(4))
f.seek(base+16); rows = f.read(count*12)
for i in range(count):
    h, sec, sf = struct.unpack_from('<III', rows, i*12)
    off = 186624*S + sec*S; sz = sf & 0x0FFFFFFF
    f.seek(off); head = f.read(16)
    if head[:8] != b'mess pak': continue
    f.seek(off); d = f.read(sz)
    ng, = struct.unpack_from('<H', d, 10)
    for g in range(ng):
        go, gs = struct.unpack_from('<II', d, 0x10+8*g)
        try: raws = decode(d[go:go+gs])
        except Exception as e: continue
        for e, r in enumerate(raws):
            if r is None: continue
            s = r.decode('utf-16-le', 'replace')
            for p in pats:
                if p in s:
                    print('row %d hash %08x group %d entry %d n=%d: %r' % (i, h, g, e, len(raws), s[:80]))
