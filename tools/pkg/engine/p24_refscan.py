"""Who points into a code range? READ-ONLY reference scan of a disc's code images (P2.4 step 3, notes/phase2/P2.4-shield.md).

  python3 -I tools/pkg/engine/p24_refscan.py ISO LO HI [LO HI ...] [--json OUT.json]

Images: PSP_GAME/SYSDIR/EBOOT.BIN (plain ELF), PSP_GAME/USRDIR/DATA/OVL_{MENU,BATTLE,EXTRA}_APP.ELF and every
PSP_GAME/USRDIR/DATA/MODULE/*.PRX (EXTRA.PRX, LIBFONT, LIBSUPPREACC). Every PT_LOAD segment word (file offset -> VA from
the ELF program headers; a PRX has vaddr 0, so its j/jal and lui hits are module-relative and only flagged when the
absolute value lands in a range) is decoded as:
  * j / jal        target = (pc & 0xF0000000) | imm26 << 2
  * branch         beq/bne/blez/bgtz (+ likely), bltz/bgez/... (regimm), bc1x, bvx: target = pc + 4 + simm * 4
  * lui pair       `lui rX,hi` followed (within 16 words, until rX is written again) by addiu / ori / load / store /
                   lwc1 / swc1 / lv / sv with base or source rX: value = hi << 16 + lo (ori: |)
  * data word      any aligned 32-bit word whose value is inside a range (function pointers, tables)
A reference from INSIDE the same range is reported separately ("self") and does not count as a user. A word can be
listed twice (as j/jal and as a data word: they are different values). Exit 0 always
(a report, not a verdict); the json lists every hit.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import isolib  # noqa: E402

LOADS = {0x23, 0x21, 0x25, 0x20, 0x24, 0x22, 0x26, 0x31, 0x32, 0x36, 0x35}        # lw lh lhu lb lbu lwl lwr lwc1 lv.s lv.q ...
STORES = {0x2B, 0x29, 0x28, 0x2A, 0x2E, 0x39, 0x3A, 0x3E, 0x3D}                   # sw sh sb swl swr swc1 sv.s sv.q ...
BRANCH_OPS = {4, 5, 6, 7, 0x14, 0x15, 0x16, 0x17}


def images(f):
    out = []
    want = [(['PSP_GAME', 'SYSDIR'], b'EBOOT.BIN')]
    for n in (b'OVL_MENU_APP.ELF', b'OVL_BATTLE_APP.ELF', b'OVL_EXTRA_APP.ELF'):
        want.append((['PSP_GAME', 'USRDIR', 'DATA'], n))
    for p, sec, size in isolib.walk_extents(f):
        if p.upper().startswith('/PSP_GAME/USRDIR/DATA/MODULE/') and p.upper().endswith('.PRX'):
            want.append((['PSP_GAME', 'USRDIR', 'DATA', 'MODULE'], p.rsplit('/', 1)[1].encode()))
    for path, name in want:
        r = isolib.find_file(f, path, name)
        if r:
            out.append(('/'.join(path) + '/' + name.decode(), isolib.read_at(f, r[0] * isolib.SECTOR, r[1])))
    return out


def segments(b):
    """-> [(file offset, vaddr, filesz)] of the PT_LOAD segments"""
    if b[:4] != b'\x7fELF':
        return []
    phoff, = struct.unpack_from('<I', b, 0x1C)
    phentsize, phnum = struct.unpack_from('<HH', b, 0x2A)
    segs = []
    for i in range(phnum):
        ptype, off, va, _, fsz = struct.unpack_from('<IIIII', b, phoff + i * phentsize)
        if ptype == 1 and fsz:
            segs.append((off, va, fsz))
    return segs


def scan(name, b, ranges):
    def hit_range(v):
        for k, (lo, hi) in enumerate(ranges):
            if lo <= v < hi:
                return k
        return None
    hits = []
    for off, base, fsz in segments(b):
        n = fsz // 4
        words = struct.unpack_from('<%dI' % n, b, off)
        for i, w in enumerate(words):
            pc = base + 4 * i
            op = w >> 26
            found = []
            if op in (2, 3):
                found.append(('jal' if op == 3 else 'j', (pc & 0xF0000000) | (w & 0x3FFFFFF) << 2))
            imm = w & 0xFFFF
            simm = imm - 0x10000 if imm & 0x8000 else imm
            rs, rt = (w >> 21) & 31, (w >> 16) & 31
            if op in BRANCH_OPS or op == 1 or (op in (0x11, 0x12) and rs == 8):
                found.append(('branch', (pc + 4 + 4 * simm) & 0xFFFFFFFF))
            if op == 0xF:                                  # lui rt, imm
                hi16 = imm << 16
                for j in range(i + 1, min(n, i + 17)):
                    x = words[j]
                    xo, xrs, xrt = x >> 26, (x >> 21) & 31, (x >> 16) & 31
                    xi = x & 0xFFFF
                    xs = xi - 0x10000 if xi & 0x8000 else xi
                    if xrs == rt and (xo in (9, 0xD) or xo in LOADS or xo in STORES):
                        found.append(('lui+%02x@%08x' % (xo, base + 4 * j),
                                      (hi16 | xi) if xo == 0xD else (hi16 + xs) & 0xFFFFFFFF))
                    # rt overwritten (I-type rt dest, R-type rd dest, another lui): stop
                    if (xo in (9, 0xD, 0xF, 0xA, 0xB, 0xC, 0xE) or xo in LOADS) and xrt == rt and xo not in STORES:
                        break
                    if xo == 0 and ((x >> 11) & 31) == rt and (x & 0x3F) not in (8, 9, 0x18, 0x19, 0x1A, 0x1B):
                        break
            found.append(('data', w))
            for kind, v in found:
                k = hit_range(v)
                if k is None:
                    continue
                # 2026-10-21 (P2.4 step 4): a data word is ALWAYS reported. The old rule skipped data words whose
                # opcode field is j/jal "as already reported", but every pointer into EBOOT / overlay space
                # (0x08000000-0x0BFFFFFF) has opcode 2 and its j target is a different address, so pointer tables
                # (e.g. the dead function's own jump table 0x089D1FB4) were never listed.
                lo, hi = ranges[k]
                self_ref = name.endswith('EBOOT.BIN') and lo <= pc < hi
                hits.append(dict(image=name, at='0x%08x' % pc, word='0x%08x' % w, kind=kind, value='0x%08x' % v,
                                 range='0x%08x-0x%08x' % (lo, hi), self=self_ref))
    return hits


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    out_json = sys.argv[sys.argv.index('--json') + 1] if '--json' in sys.argv else None
    if out_json in args:
        args.remove(out_json)
    if len(args) < 3 or len(args) % 2 != 1:
        sys.exit(__doc__)
    iso = args[0]
    ranges = [(int(args[i], 16), int(args[i + 1], 16)) for i in range(1, len(args), 2)]
    with open(iso, 'rb') as f:
        imgs = images(f)
    all_hits = []
    for name, b in imgs:
        all_hits += scan(name, b, ranges)
    print('refscan %s: %d images (%s)' % (os.path.basename(iso), len(imgs), ', '.join(n.rsplit('/', 1)[1] for n, _ in imgs)))
    for lo, hi in ranges:
        rng = '0x%08x-0x%08x' % (lo, hi)
        users = [h for h in all_hits if h['range'] == rng and not h['self']]
        selfs = [h for h in all_hits if h['range'] == rng and h['self']]
        print('range %s: %d reference(s) from outside, %d from inside' % (rng, len(users), len(selfs)))
        for h in users:
            print('  USER %-40s %s %s %-14s -> %s' % (h['image'], h['at'], h['word'], h['kind'], h['value']))
        for h in selfs:
            print('  self %-40s %s %s %-14s -> %s' % (h['image'], h['at'], h['word'], h['kind'], h['value']))
    if out_json:
        json.dump(dict(iso=iso, ranges=['0x%08x-0x%08x' % r for r in ranges], hits=all_hits), open(out_json, 'w'),
                  indent=1)


if __name__ == '__main__':
    main()
