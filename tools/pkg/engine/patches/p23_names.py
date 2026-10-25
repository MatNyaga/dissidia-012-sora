"""P2.3 step 2 (C1 + C2) [moved 2026-10-20 from tools/pkg/p23_names.py, which stays as a wrapper]: the two owner -> name functions made generic IN PLACE (notes/phase2/P2.3-names.md).

  python3 -I tools/pkg/engine/patches/p23_names.py DISC [--dry] [--rollback]   write the generic words (or the R4 ones)
  python3 -I tools/pkg/engine/patches/p23_names.py DISC --sim                     read-only: run the words of every state on DISC's data

Replaces the transitional owner-33 code of tools/scripts/spot33_ownername.py (its two code sites; its data row
0x089CF3D4 and the "Sora" text entries stay, they are rows now: rowgen D1 scenario_names, spot33 texts).
  C1  EBOOT FUN_088D6254(owner) -> name index (leaf, 11 words). Generic: owners 0..32 read the vanilla table
      0x089CC020, owners 33..34 read scenario_names[owner].name (EBOOT 0x089CF350 + 4*owner, the rowgen D1 row the
      installer writes), anything else -> table[0] = -1 (vanilla). 10 words + 1 nop (the 11th word held R4's dead
      `ori v0,zero,0x3f`). Clobbers a0, a1, v0 (as vanilla).
  C2  menu FUN_08A1D7F8(ctx, owner) (17 words, non-leaf). Vanilla read u16 0x08A23ACC[owner-1] (32 owners); R4 added
      `xori t0,a1,33 -> 63`. Generic: name = C1(s16 owner); -1 -> 0 (vanilla owner 0 reads 0x08A23ACA = 0), then the
      same call FUN_08A1D460(ctx, 3, 0, name, 0, 0). Same 16-byte frame (ra at 0, ctx saved at 4). Same 17 words.
Owner bounds in the new words (for the owner_scan allow-list): C1 0x088D6254 `sltiu a1,a0,35` (the game's own bound
is 35 too), C1 0x088D6270 `sltiu a0,a0,33` (generic "owner >= 33 reads the row" bound). C2 has none.
The game's words (vanilla) and the oracle's (R4) are not stored here (F9, 2026-10-25): only address, count and a
sha256; tools/pkg/engine/patches/gamewords.py reads them from the clean dump / the P2.3 oracle disc and checks them.
The generic words are our own code, assembled from their source lines.

Guards (spot33 style): refuses the clean dump, the oracle and the other frozen / release discs (path, inode, hard
link), anything under packages/, a read-only file and an ISO another process has open (/proc/*/fd, e.g. PPSSPP).
Both images must sit where the game loads them (ISO9660 lookup; EBOOT plain ELF with segment 0x1018 @ 0x08804040,
menu overlay 0x54 @ 0x089DD4C0). Every word is checked before the first write: each site must be wholly the R4
words (= write) or wholly the generic words (= "already"); the anchors around both sites, the vanilla name table
0x089CC020[0..32], scenario_names rows 1..31 and the callee entry FUN_08A1D460 must be the clean bytes. Writing
the generic C1 needs scenario_names[33].name != 0 when the disc carries R4's owner-33 code (else Sora's name would
go). --dry checks and prints, writes nothing. --rollback writes the R4 words back. Every write is read back.
"""
import glob
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))     # tools/pkg/engine/patches -> project (moved 2026-10-20)
sys.dont_write_bytecode = True
SECTOR = 2048
DUMPS = os.path.join(ROOT, 'dumps')
PROTECTED = ['ULUS10566.iso', 'ULUS10566-P2-oracle-R4.iso', 'ULUS10566-R3.iso', 'ULUS10566-R4-test.iso',
             'ULUS10566-p18-installB.iso', 'ULUS10566-P23-rowgen.iso', 'ULUS10566-P23-names.iso',
             'ULUS10566-P24-exrun.iso']
PROTECTED_GLOBS = ['ULUS10566-test35*.iso', '*release*', 'release*/*.iso', 'release*/**/*.iso']

EBOOT_PATH = ('PSP_GAME', 'SYSDIR', 'EBOOT.BIN')
MENU_PATH = ('PSP_GAME', 'USRDIR', 'DATA', 'OVL_MENU_APP.ELF')
EBOOT_SEG = (0x1018, 0x08804040)
MENU_SEG = (0x54, 0x089DD4C0)


# ------------------------------------------------------------------ game words (F9: read + checked, cached)
_CACHE = {}


def _gw():
    for p in (HERE, os.path.join(ROOT, 'tools/scripts')):
        if p not in sys.path:
            sys.path.append(p)            # appended: the caller's import order stays
    import gamewords
    return gamewords


def sites():
    """[(label, image, va, game words, R4 words, generic words, generic source)]"""
    if 'sites' not in _CACHE:
        GW = _gw()
        from mips_asm import asm
        _CACHE['sites'] = [(lab, im, va, GW.clean(im, va, n, vs), GW.r4(im, va, n, rs), asm(lines, va), lines)
                           for lab, im, va, n, vs, rs, lines in SITE_SPECS]
    return _CACHE['sites']


def anchors():
    """(image, va, clean words) around the sites + the callee entry (None = callee_clean())"""
    if 'anchors' not in _CACHE:
        GW = _gw()
        _CACHE['anchors'] = ([(im, va, GW.clean(im, va, n, h)) for im, va, n, h in ANCHOR_SPECS] +
                             [('M', 0x08A1D460, None)])
    return _CACHE['anchors']


def callee_clean():
    return _gw().clean(*CALLEE_SPEC)


def name_table():
    va, n, h = NAME_TABLE_SPEC
    return (va, _gw().clean('E', va, n, h))


def scen_table():
    va, n, h = SCEN_TABLE_SPEC
    v = _gw().clean_u16('E', va + 4, 2 * n, h)
    return (va, [(v[2 * i], v[2 * i + 1]) for i in range(n)])


_LAZY = {'SITES': sites, 'ANCHORS': anchors, 'CALLEE_CLEAN': callee_clean, 'NAME_TABLE': name_table,
         'SCEN_TABLE': scen_table}


def __getattr__(name):                    # the old module-level names (other tools / tests), computed on first use
    if name in _LAZY:
        return _LAZY[name]()
    raise AttributeError(name)


# site: label, image, va, number of words, sha256 of the game's (vanilla) words, sha256 of the R4 words
# (spot33_ownername), generic source (our code; the generic words are assembled from it)
SITE_SPECS = [
    ('C1 name_index_eboot', 'E', 0x088D6254, 11,
     'e4a9ed5f02f3a1385d44fdfc89a168a9b9f26e1ddcd9ab23bf195e1b8d2fbf31',    # sha256 of the game's words
     '05b38449a776e2fb98bf02679eb17b114d07bf0a93af5082b33f46a8332361b5',    # sha256 of the R4 words
     ['sltiu a1,a0,35', 'movz a0,zero,a1',          # owner < 0 or >= 35 -> owner 0 (as the game does)
      'sll a1,a0,2', 'lui v0,0x89d', 'addu a1,a1,v0',
      'lw v0,-0x3fe0(a1)',                            # vanilla table 0x089CC020[owner]
      'lhu a1,-0xcb0(a1)',                            # scenario_names 0x089CF350[owner].name (rowgen D1 row)
      'sltiu a0,a0,33', 'jr ra',
      'movz v0,a1,a0',                                # owner 33..34 -> the row
      'nop']),
    ('C2 network_name_hook', 'M', 0x08A1D7F8, 17,
     '26585b2a317edbdc779c3d1c2ce6b62519f6c2dfdab6876ee6c57a5c89de1a33',    # sha256 of the game's words
     '8d3986951c33a3da2b06c7c1daf4b216b7e84dfdac7bf05147c53fa4597a8626',    # sha256 of the R4 words
     ['addiu sp,sp,-16', 'sll a1,a1,16', 'sw ra,0(sp)', 'sw a0,4(sp)',
      'jal 0x088d6254', 'sra a0,a1,16',               # name = C1((s16) owner), sign-extended as the game does
      'lw a0,4(sp)',
      'addiu a3,v0,1', 'movn a3,v0,a3',               # -1 (owner 0 / out of range) -> 0 = vanilla owner-0 value
      'ori a1,zero,3', 'or a2,zero,zero', 'or t0,zero,zero',
      'jal 0x08a1d460', 'or t1,zero,zero',
      'lw ra,0(sp)', 'jr ra', 'addiu sp,sp,16']),
]
ALLOW_BOUNDS = [('EBOOT', 0x088D6254, 0x2C850023, 'sltiu a1,a0,35', 'C1 range bound (vanilla slti a1,a0,35)'),
                ('EBOOT', 0x088D6270, 0x2C840021, 'sltiu a0,a0,33', 'C1 generic "owner >= 33 reads scenario_names"')]
# clean words around the sites (both functions' neighbours) + the callee entry: proves the sites are where we think
# (image, va, number of words, sha256 of the clean words; read from the clean dump and checked)
ANCHOR_SPECS = [('E', 0x088D624C, 2, 'b0c650faf722734c11d00d6a63668e3ab7bfa5ad47d51d3712c4cee091b0764a'),
                ('E', 0x088D6280, 2, '5fbb1b2c36e8172b2a9c4b182f9878d11407fbbd930c102d9df4433dea1b9d5c'),
                ('M', 0x08A1D7F0, 2, 'b0c650faf722734c11d00d6a63668e3ab7bfa5ad47d51d3712c4cee091b0764a'),
                ('M', 0x08A1D83C, 2, '941e9cd5492a2866812259ec97549ec37ece01b250fbf84e5638bb8a1834bfb5')]
# FUN_08A1D460 entry (clean = R4); the clean name table, owners 0..32; scenario_names rows 1..31 (u16 pairs)
CALLEE_SPEC = ('M', 0x08A1D460, 3, 'c32622a698535f1f90c152a7f738abd55f7b7fd9fe0ec9c0e666b164ce1fab52')
NAME_TABLE_SPEC = (0x089CC020, 33, '506b784d99d3e4cb71492ca28724a9946e80b7979ab1d2039616309e118b96a6')
SCEN_TABLE_SPEC = (0x089CF350, 31, '9960d915686bc0f653774ea6ca89d5d70ecde3246894fa193d1c125c36b438e5')
MENU_NET_TABLE = 0x08A23ACA                                                    # vanilla C2: u16 [owner] from here


# ------------------------------------------------------------------ disc access
def iso_find(f, path):
    f.seek(16 * SECTOR)
    pvd = f.read(SECTOR)
    assert pvd[1:6] == b'CD001', 'not an ISO9660 image'
    lba, size = struct.unpack_from('<I', pvd, 156 + 2)[0], struct.unpack_from('<I', pvd, 156 + 10)[0]
    for i, name in enumerate(path):
        f.seek(lba * SECTOR)
        d = f.read(size)
        k, hit = 0, None
        while k < len(d):
            n = d[k]
            if n == 0:
                k = (k // SECTOR + 1) * SECTOR
                continue
            nl = d[k + 32]
            if d[k + 33:k + 33 + nl].split(b';')[0].decode('ascii', 'replace').upper() == name.upper():
                hit = struct.unpack_from('<I', d, k + 2)[0], struct.unpack_from('<I', d, k + 10)[0]
                break
            k += n
        if not hit:
            raise SystemExit('not found on the disc: %s' % '/'.join(path[:i + 1]))
        lba, size = hit
    return lba, size


class Image:
    def __init__(self, f, path, seg, name):
        self.lba, self.size = iso_find(f, path)
        f.seek(self.lba * SECTOR)
        self.data = f.read(self.size)
        self.name = name
        if self.data[:4] != b'\x7fELF':
            raise SystemExit('%s is not a plain ELF (encrypted EBOOT = a clean disc?) - stop' % name)
        phoff, = struct.unpack_from('<I', self.data, 0x1C)
        p_off, p_va = struct.unpack_from('<II', self.data, phoff + 4)
        if (p_off, p_va) != seg:
            raise SystemExit('%s segment 0x%x @ 0x%08x, expected 0x%x @ 0x%08x - stop' % ((name, p_off, p_va) + seg))
        self.foff, self.base = seg

    def off(self, va):
        o = self.foff + va - self.base
        assert 0 <= o < self.size, hex(va)
        return o

    def iso_off(self, va):
        return self.lba * SECTOR + self.off(va)

    def u(self, fmt, va):
        return struct.unpack_from(fmt, self.data, self.off(va))

    def words(self, va, n):
        return list(self.u('<%dI' % n, va))


def load(iso):
    with open(iso, 'rb') as f:
        return {'E': Image(f, EBOOT_PATH, EBOOT_SEG, 'EBOOT'), 'M': Image(f, MENU_PATH, MENU_SEG, 'OVL_MENU_APP')}


def guard_disc(path):
    real = os.path.realpath(path)
    if not os.path.isfile(real):
        sys.exit('refusing %s: not a file' % path)
    st = os.stat(real)
    prot = [os.path.join(DUMPS, n) for n in PROTECTED]
    for g in PROTECTED_GLOBS:
        prot += glob.glob(os.path.join(DUMPS, g), recursive=True)
    for p in prot:
        if os.path.isfile(p):
            ps = os.stat(p)
            if os.path.realpath(p) == real or (ps.st_ino, ps.st_dev) == (st.st_ino, st.st_dev):
                sys.exit('refusing %s: it is (a link to) protected disc %s' % (path, os.path.relpath(p, ROOT)))
    if os.path.basename(real) == 'ULUS10566.iso':
        sys.exit('refusing %s: never write the clean dump' % path)
    if real.startswith(os.path.realpath(os.path.join(ROOT, 'packages')) + os.sep):
        sys.exit('refusing %s: files under packages/ are never written' % path)
    if st.st_nlink != 1:
        sys.exit('refusing %s: %d hard links (cp the oracle, do not ln it)' % (path, st.st_nlink))
    if not os.access(real, os.W_OK):
        sys.exit('refusing %s: read-only (chmod u+w a COPY first)' % path)
    for fd in glob.glob('/proc/[0-9]*/fd/*'):
        try:
            if os.path.realpath(fd) == real and int(fd.split('/')[2]) != os.getpid():
                pid = fd.split('/')[2]
                sys.exit('refusing %s: open in process %s (%s)' % (path, pid,
                                                                   open('/proc/%s/comm' % pid).read().strip()))
        except (OSError, ValueError):
            continue
    return real


# ------------------------------------------------------------------ checks + plan
def state_of(img, site):
    _, im, va, van, r4, new, _ = site
    cur = img[im].words(va, len(new))
    for name, ws in (('generic', new), ('R4', r4), ('vanilla', van)):
        if cur == ws:
            return name, cur
    return 'unknown', cur


def check_context(img, clean_callee):
    errs = []
    for im, va, want in anchors():
        if want is None:
            want = clean_callee
        got = img[im].words(va, len(want))
        if got != want:
            errs.append('anchor %s 0x%08X = %s, expected clean %s' % (im, va, ' '.join('%08x' % x for x in got),
                                                                       ' '.join('%08x' % x for x in want)))
    va, want = name_table()
    got = img['E'].words(va, len(want))
    if got != want:
        errs.append('name table 0x%08X[0..32] is not the clean table' % va)
    va, want = scen_table()
    got = [img['E'].u('<HH', va + 4 * o) for o in range(1, 32)]
    if got != want:
        errs.append('scenario_names 0x%08X rows 1..31 are not the clean rows' % va)
    return errs


def plan(iso, rollback):
    img = load(iso)
    errs = check_context(img, callee_clean())
    out = []
    for site in sites():
        label, im, va, van, r4, new, _ = site
        st, cur = state_of(img, site)
        want = r4 if rollback else new
        if st not in ('R4', 'generic'):
            errs.append('%s at %s 0x%08X is %s (neither the R4 words nor the generic words): %s' % (
                label, im, va, st, ' '.join('%08x' % x for x in cur)))
        out.append((label, im, va, cur, want, st))
    if not rollback:
        name33 = img['E'].u('<H', 0x089CF350 + 4 * 33)[0]
        if out[0][5] == 'R4' and name33 == 0:
            errs.append('scenario_names[33].name = 0 but the disc has R4 owner-33 name code: write the rowgen D1 '
                        'row first (else Sora loses her name)')
    return img, out, errs


# ------------------------------------------------------------------ simulation (read-only)
REGS = ('zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra').split()
STOP = 0x0BAD0000


class Bad(Exception):
    pass


def run(img, code, owner, entry, ctx=None, max_steps=64):
    """Interpret code = {va: word} (C1 / C2 words) over the disc's EBOOT + menu data. C1: a0 = owner;
    C2: a0 = ctx, a1 = owner. Registers start with junk (0x5A5A0000 + n) so an unset register shows. -> (result, reads)"""
    r = [0x5A5A0000 + i for i in range(32)]
    r[0], r[29], r[31] = 0, 0x09FFF000, STOP
    if ctx is None:
        r[4] = owner & 0xFFFFFFFF
    else:
        r[4], r[5] = ctx, owner & 0xFFFFFFFF
    stack, reads, calls = {}, [], []

    def mem(va, n, signed=False):
        for im in ('E', 'M'):
            i = img[im]
            if 0 <= i.foff + va - i.base and i.foff + va - i.base + n <= i.size and \
                    (im == 'M' or va < 0x089DD4C0):
                reads.append((im, va))
                return i.u({1: '<B', 2: '<H', 4: '<I'}[n], va)[0]
        if va in stack:
            return stack[va]
        raise Bad('bad read 0x%08X' % va)

    pc, npc, steps = entry, None, 0
    while True:
        steps += 1
        if steps > max_steps:
            raise Bad('no return')
        if pc == STOP:
            return {'v0': r[2], 'sp_ok': r[29] == 0x09FFF000, 'calls': calls}, reads
        if pc == 0x08A1D460:                          # the network text call: record its arguments, return
            calls.append(tuple(r[i] for i in (4, 5, 6, 7, 8, 9)))
            r[2] = 0xC0DE
            pc, npc = r[31], None
            continue
        if pc not in code:
            raise Bad('pc 0x%08X outside the sites' % pc)
        w = code[pc]
        op, rs, rt, rd, sa = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31, (w >> 6) & 31
        imm = w & 0xFFFF
        simm = imm - 0x10000 if imm & 0x8000 else imm
        s = lambda x: x - (1 << 32) if x & 0x80000000 else x  # noqa: E731
        nxt = npc if npc is not None else pc + 4
        new_npc = None
        if w == 0:
            pass
        elif op == 0:
            f = w & 63
            if f == 0:
                r[rd] = (r[rt] << sa) & 0xFFFFFFFF
            elif f == 3:
                r[rd] = (s(r[rt]) >> sa) & 0xFFFFFFFF
            elif f == 8:
                new_npc = r[rs]
            elif f == 0x21:
                r[rd] = (r[rs] + r[rt]) & 0xFFFFFFFF
            elif f == 0x25:
                r[rd] = r[rs] | r[rt]
            elif f == 0x0A:
                r[rd] = r[rs] if r[rt] == 0 else r[rd]
            elif f == 0x0B:
                r[rd] = r[rs] if r[rt] != 0 else r[rd]
            else:
                raise Bad('op %08x' % w)
        elif op == 1 and rt == 0:
            if s(r[rs]) < 0:
                new_npc = pc + 4 + 4 * simm
        elif op in (4, 5):
            if (r[rs] == r[rt]) == (op == 4):
                new_npc = pc + 4 + 4 * simm
        elif op == 3:
            r[31] = pc + 8
            new_npc = ((w & 0x3FFFFFF) << 2) | (pc & 0xF0000000)
        elif op == 9:
            r[rt] = (r[rs] + simm) & 0xFFFFFFFF
        elif op == 0x0A:
            r[rt] = int(s(r[rs]) < simm)
        elif op == 0x0B:
            r[rt] = int(r[rs] < (simm & 0xFFFFFFFF))
        elif op == 0x0D:
            r[rt] = r[rs] | imm
        elif op == 0x0E:
            r[rt] = r[rs] ^ imm
        elif op == 0x0F:
            r[rt] = imm << 16
        elif op in (0x23, 0x25):
            va = (r[rs] + simm) & 0xFFFFFFFF
            r[rt] = mem(va, 4 if op == 0x23 else 2)
        elif op == 0x2B:
            stack[(r[rs] + simm) & 0xFFFFFFFF] = r[rt]
        else:
            raise Bad('op %08x' % w)
        r[0] = 0
        pc, npc = nxt, new_npc


def sim(iso):
    img = load(iso)
    SITES, NAME_TABLE, SCEN_TABLE = sites(), name_table(), scen_table()
    print('simulation on the data of %s (EBOOT + menu overlay as on the disc)' % iso)
    bad = 0
    for label, im, va, van, r4, new, _ in SITES:
        print('\n%s 0x%08X: disc state = %s' % (label, va, state_of(img, (label, im, va, van, r4, new, None))[0]))
    c1 = {k: dict((SITES[0][2] + 4 * i, w) for i, w in enumerate(SITES[0][j])) for k, j in
          (('vanilla', 3), ('R4', 4), ('generic', 5))}
    c2 = {k: dict((SITES[1][2] + 4 * i, w) for i, w in enumerate(SITES[1][j])) for k, j in
          (('vanilla', 3), ('R4', 4), ('generic', 5))}
    print('\nC1 FUN_088D6254 v0 (name index; -1 = none) and C2 FUN_08A1D7F8 -> FUN_08A1D460 arg a3 (name)')
    print('owner | C1 vanilla  R4  generic | C2 vanilla  R4  generic | note')
    gen_reads = set()
    for o in range(-2, 41):
        res = {}
        for k in ('vanilla', 'R4', 'generic'):
            try:
                v, rd = run(img, c1[k], o, SITES[0][2])
                if k == 'generic':
                    gen_reads.update(rd)
                res['c1' + k] = struct.unpack('<i', struct.pack('<I', v['v0']))[0]
            except Bad as e:
                res['c1' + k] = 'BAD(%s)' % e
            code = dict(c2[k])
            code.update(c1['generic'] if k == 'generic' else c1['R4'])
            try:
                v, rd = run(img, code, o, SITES[1][2], ctx=0x12345678)
                if k == 'generic':
                    gen_reads.update(rd)
                ok = v['sp_ok'] and v['v0'] == 0xC0DE and len(v['calls']) == 1
                a0, a1, a2, a3, t0, t1 = v['calls'][0]
                ok = ok and (a0, a1, a2, t0, t1) == (0x12345678, 3, 0, 0, 0)
                res['c2' + k] = a3 if ok else 'BADCALL'
            except Bad as e:
                res['c2' + k] = 'BAD(%s)' % e
        note = []
        g1, g2 = res['c1generic'], res['c2generic']
        if 0 <= o <= 32:
            exp1 = NAME_TABLE[1][o] - (1 << 32) if NAME_TABLE[1][o] & 0x80000000 else NAME_TABLE[1][o]
            exp2 = img['M'].u('<H', MENU_NET_TABLE + 2 * o)[0]
        elif o in (33, 34):
            exp1 = img['E'].u('<H', 0x089CF350 + 4 * o)[0]
            exp2 = exp1
        else:
            exp1, exp2 = -1, 0
        if g1 != exp1:
            note.append('C1 MISMATCH (expected %s)' % exp1)
            bad += 1
        if g2 != exp2:
            note.append('C2 MISMATCH (expected %s)' % exp2)
            bad += 1
        if 0 <= o <= 33 and g1 != res['c1R4']:
            note.append('C1 differs from R4')
        if 0 <= o <= 33 and g2 != res['c2R4'] and not (o == 0):
            note.append('C2 differs from R4')
        print('%5d | %10s %5s %7s | %10s %5s %7s | %s' % (o, res['c1vanilla'], res['c1R4'], g1, res['c2vanilla'],
                                                          res['c2R4'], g2, '; '.join(note)))
    lo_t, lo_s = NAME_TABLE[0], SCEN_TABLE[0]
    outside = [(im, va) for im, va in gen_reads if not (im == 'E' and (lo_t <= va < lo_t + 4 * 35 or
                                                                      lo_s <= va < lo_s + 4 * 35))]
    print('\ngeneric words read %d distinct addresses, all inside 0x089CC020[0..34] u32 / 0x089CF350[0..34] u16: %s'
          % (len(gen_reads), 'yes' if not outside else 'NO: %s' % outside))
    bad += len(outside)
    print('\nRESULT', 'PASS' if not bad else 'FAIL (%d)' % bad)
    return 1 if bad else 0


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    flags = {a for a in sys.argv[1:] if a.startswith('--')}
    if len(args) != 1 or flags - {'--dry', '--rollback', '--sim'}:
        sys.exit(__doc__)
    iso = args[0]
    if '--sim' in flags:
        sys.exit(sim(iso))
    dry, rollback = '--dry' in flags, '--rollback' in flags
    real = guard_disc(iso) if not dry else os.path.realpath(iso)
    if dry and os.path.basename(real) == 'ULUS10566.iso':
        sys.exit('refusing the clean dump (even --dry: it has an encrypted EBOOT)')
    img, out, errs = plan(real, rollback)
    for label, im, va, cur, want, st in out:
        n = sum(1 for a, b in zip(cur, want) if a != b)
        print('%-22s %s 0x%08X: %-7s -> %s  (%d of %d words differ)%s' % (
            label, img[im].name, va, st, 'R4' if rollback else 'generic', n, len(want),
            '  already' if n == 0 else ''))
    if errs:
        for e in errs:
            print('STOP:', e)
        sys.exit('refused before any write (%d problem(s))' % len(errs))
    if not rollback:
        for image, va, w, text, why in ALLOW_BOUNDS:
            print('  owner bound for the owner_scan allow-list: %s 0x%08X %08x %s  (%s)' % (image, va, w, text, why))
    todo = [(img[im].iso_off(va), struct.pack('<%dI' % len(want), *want), label)
            for label, im, va, cur, want, st in out if cur != want]
    if not todo:
        print('already: both sites hold the %s words' % ('R4' if rollback else 'generic'))
        return
    if dry:
        print('dry run, nothing written (%d site(s) would change)' % len(todo))
        return
    with open(real, 'r+b') as f:
        for at, data, label in todo:
            f.seek(at)
            f.write(data)
        f.flush()
        os.fsync(f.fileno())
    with open(real, 'rb') as f:
        for at, data, label in todo:
            f.seek(at)
            assert f.read(len(data)) == data, 'read-back failed at %s' % label
    print('done: %s' % ', '.join(t[2] for t in todo))


if __name__ == '__main__':
    main()
