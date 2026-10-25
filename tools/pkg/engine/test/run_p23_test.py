"""P2.3 host test (notes/phase2/P2.3-home.md): run every rewritten lookup block of R4 against its P2.3 replacement in
mips_emu, owner by owner, and compare what the game would see (calls into game code with their arguments, memory
writes outside the stack, live registers at the block exit).

  python3 -I tools/pkg/engine/test/run_p23_test.py [BASE.iso]      (default dumps/ULUS10566-P24-items.iso, read-only)

"R4" = the BASE disc's own words (P24-items: R4 lookups + XSTB / REG_ROW); "new" = the same images with
tools/pkg/engine/patches/p23_lookups.py's plan applied in memory (all steps, roster sora); "clean" = dumps/extracted.
Unmapped memory reads give deterministic pseudo-random bytes (same in every run), so pointers taken from objects
behave the same on both sides. A call into game code is recorded (target, a0-a3, t0, t1), then every caller-saved
register is set to a value derived from the call number (same on both sides) and v0 = the test's return value.
Exit 0 = every case PASS; also plants bugs in the new words and expects them to be caught.
"""
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools/pkg/engine/patches'))
import mips_emu as E          # noqa: E402
import p23_lookups as L       # noqa: E402
import p23_names as N         # noqa: E402

ONE_ARG = {0x08A52034}             # OQ scene base-class init (R4 calls it direct, vanilla via the vtable)
CALLER_SAVED = ['at', 'v0', 'v1', 'a0', 'a1', 'a2', 'a3', 't0', 't1', 't2', 't3', 't4', 't5', 't6', 't7', 't8', 't9']
SAVED = ['s0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 'fp', 'sp']
STACK_LO, STACK_HI = 0x09F00000 - 0x10000, 0x09F00000 + 0x10000


def h32(*k):
    return struct.unpack('<I', hashlib.sha256(repr(k).encode()).digest()[:4])[0]


_HASHPG = {}


def hashpage(k):
    p = _HASHPG.get(k)
    if p is None:
        d = hashlib.sha256(b'pg%d' % k).digest() * 128
        p = _HASHPG[k] = b''.join(struct.pack('<I', 0x0A000000 | (x & 0x00FFFFF0))
                                  for x in struct.unpack('<1024I', d))     # every word looks like an aligned pointer
    return p


class RMem(E.Mem):
    """sparse memory over shared read-only base pages (the images); a page nobody wrote and no image covers reads as
    hash bytes (the same in every run); writes go to private copies and are logged (outside the stack)"""
    def __init__(self, base):
        self.base, self.pages, self.log = base, {}, []

    def _page(self, a):
        k = a >> 12
        p = self.pages.get(k)
        if p is None:
            p = self.pages[k] = bytearray(self.base.get(k) or hashpage(k))
        return p

    def _rpage(self, a):
        k = a >> 12
        p = self.pages.get(k)
        if p is None:
            p = self.base.get(k)
            if p is None:
                p = hashpage(k)
        return p

    def read(self, a, n):
        o = a & 0xFFF
        if o + n <= 4096:
            return bytes(self._rpage(a)[o:o + n])
        return bytes(self._rpage(a + i)[(a + i) & 0xFFF] for i in range(n))

    def write(self, a, b, log=True):
        for i, x in enumerate(b):
            self._page(a + i)[(a + i) & 0xFFF] = x
        if log and not STACK_LO <= a < STACK_HI:
            self.log.append((a, bytes(b)))


def load_images(base_iso):
    with open(base_iso, 'rb') as f:
        e = N.Image(f, N.EBOOT_PATH, N.EBOOT_SEG, 'EBOOT')
        m = N.Image(f, N.MENU_PATH, N.MENU_SEG, 'OVL_MENU_APP')
    return {'E': bytearray(e.data), 'M': bytearray(m.data)}


def apply_plan(imgs, sites_filter=None, mutate=None):
    """new images: the p23_lookups sites + tables written into copies of the base images"""
    out = {k: bytearray(v) for k, v in imgs.items()}
    pkgs = L.roster(['sora'])
    for lab, step, im, va, old, new, src in L.sites():
        w = list(new)
        if mutate and mutate[0] == va:
            w = mutate[1](w)
        seg = N.EBOOT_SEG if im == 'E' else N.MENU_SEG
        struct.pack_into('<%dI' % len(w), out[im], seg[0] + va - seg[1], *w)
    for lab, step, va, data in L.tables(pkgs):
        if mutate and mutate[0] == va:
            data = mutate[1](data)
        struct.pack_into('<%ds' % len(data), out['E'], N.EBOOT_SEG[0] + va - N.EBOOT_SEG[1], data)
    return out


def clean_images():
    return {'E': bytearray(open(L.CLEAN['E'], 'rb').read()), 'M': bytearray(open(L.CLEAN['M'], 'rb').read())}


_BASES = {}


def mem_of(imgs):
    key = id(imgs)
    if key not in _BASES:
        pages = {}
        for im, seg in (('E', N.EBOOT_SEG), ('M', N.MENU_SEG)):
            d = imgs[im]
            phoff, = struct.unpack_from('<I', d, 0x1C)
            phnum, = struct.unpack_from('<H', d, 0x2C)
            for k in range(phnum):
                ty, off, va, _, fs, ms, fl, _ = struct.unpack_from('<8I', d, phoff + 32 * k)
                if ty != 1:
                    continue
                blob = bytes(d[off:off + fs]) + bytes(ms - fs)
                for pa in range(va & ~0xFFF, va + ms, 0x1000):
                    pg = bytearray(pages.get(pa >> 12) or hashpage(pa >> 12))
                    lo_, hi_ = max(pa, va), min(pa + 0x1000, va + ms)
                    pg[lo_ - pa:hi_ - pa] = blob[lo_ - va:hi_ - va]
                    pages[pa >> 12] = bytes(pg)
        _BASES[key] = (imgs, pages)
    return RMem(_BASES[key][1])


FOLLOW = [(0x08804040, 0x089DD3C0), (0x089DD4C0, 0x08B59258)]   # every EBOOT / menu code word is followable


class Run:
    def __init__(self, imgs, ret=None, pokes=(), regs=None, stop=(), max_steps=20000):
        self.m = mem_of(imgs)
        for a, b in pokes:
            self.m.write(a, b, log=False)
        self.calls = []
        self.ret = ret or (lambda tgt, cpu, n: h32('ret', n) & 0xFFFF)
        self.cpu = E.CPU(self.m, FOLLOW, None)
        for i, n in enumerate(E.REGS):
            self.cpu.r[i] = 0x0A000000 | (h32('reg', n) & 0x00FFFFF0)
        self.cpu.r[0] = 0
        self.cpu['sp'] = 0x09F00000
        self.cpu['ra'] = E.SENTINEL
        for k, v in (regs or {}).items():
            self.cpu[k] = v
        self.stop = set(stop)
        self.max = max_steps
        self.exit = None

    def game_call(self, target):
        c = self.cpu
        n = len(self.calls)
        if target in ONE_ARG:            # a one-argument method: the other a-registers are not arguments
            self.calls.append((target, c['a0']))
        else:
            self.calls.append((target, c['a0'], c['a1'], c['a2'], c['a3']))
        v = self.ret(target, c, n)
        for k in CALLER_SAVED:
            c[k] = 0x0A000000 | (h32('clob', n, k) & 0x00FFFFF0)
        c['v0'] = v & 0xFFFFFFFF

    def go(self, pc, lo, hi, game=()):
        """run from pc; code outside [lo, hi) that is listed in `game` (or any jal target outside the block that is
        not a followed helper) is a game call. Ends at a stop pc, a jump out of the block or jr ra to SENTINEL."""
        c = self.cpu
        steps = 0
        own = lambda a: lo <= a < hi or any(a0 <= a < a1 for a0, a1 in HELPERS)  # noqa: E731
        while True:
            steps += 1
            if steps > self.max:
                raise RuntimeError('too many steps at 0x%08x' % pc)
            if pc in self.stop or not own(pc):
                self.exit = pc
                return self
            br = c.exec(pc)
            if br is None:
                pc += 4
                continue
            target, link, via_ra = br
            if link is not None:
                c.r[link] = pc + 8
            if c.exec(pc + 4) is not None:
                raise RuntimeError('branch in a delay slot at 0x%08x' % (pc + 4))
            if target is None:
                pc += 8
                continue
            if target == E.SENTINEL:
                self.exit = 'ret'
                return self
            if link is not None and (target in game or not own(target)):
                self.game_call(target)
                pc += 8
                continue
            in_helper = any(a0 <= pc < a1 for a0, a1 in HELPERS)
            if link is None and not via_ra and in_helper and not own(target) and \
                    target not in (0x0888B5B0, 0x0888B6C4):       # helper tail call into game code: back to ra
                self.game_call(target)
                pc = c['ra']
                continue
            pc = target

    def state(self, regs):
        return dict(calls=self.calls, writes=self.m.log, exit=self.exit,
                    regs={k: self.cpu[k] for k in regs})


HELPERS = [(0x089A8B60, 0x089A8B90), (L.CODE_LO, L.OXT_HI), (0x089C1D20, 0x089C2028)]   # REG_ROW, P2.3, stubs+fb


FAILS = []


def check(name, a, b, note=''):
    if a != b:
        FAILS.append(name)
        print('FAIL %s %s' % (name, note))
        for k in a:
            if a[k] != b[k]:
                print('   %s: R4 %s' % (k, str(a[k])[:300]))
                print('   %s: new %s' % (k, str(b[k])[:300]))
        return False
    return True


# ------------------------------------------------------------------ cases
def case_remaps(old, new, out):
    n = 0
    for va, o, what in L.REMAPS:
        for own in range(-1, L.NOWN):            # owners -1..35 (35 = hard limit; tables have 36 entries + [-1])
            r = [Run(x, regs={o: own & 0xFFFFFFFF}).go(va, va, va + 16) for x in (old, new)]
            n += check('remap 0x%08x owner %d' % (va, own), {'t1': r[0].cpu['t1']}, {'t1': r[1].cpu['t1']})
    for own in range(-1, L.NOWN):
        r = [Run(x, regs={'a1': own & 0xFFFFFFFF}).go(0x08B2AB64, 0x08B2AB64, 0x08B2AB74) for x in (old, new)]
        n += check('party list 0x08B2AB64 owner %d' % own, {'a1': r[0].cpu['a1']}, {'a1': r[1].cpu['a1']})
    out.append(('C3 picture remaps (12 sites x owners -1..35)', n))


def case_party(old, new, cln, out):
    n = 0
    sp = 0x09F00000
    pk = [(sp + 0x784, struct.pack('<I', 0x08B2D168))]
    for own in range(1, 36):
        rs = []
        for x in (old, new) + ((cln,) if own <= 32 else ()):
            r = Run(x, regs={'s0': own}, pokes=pk).go(0x08B2C51C, 0x08B2C51C, 0x08B2C644)
            rs.append(r.state(['s0', 's1', 's2', 's3', 's4', 's7', 'fp', 'sp']))    # s6: scratch until 0x08B2C654
        n += check('party slots owner %d (R4 vs new)' % own, rs[0], rs[1])
        if len(rs) == 3:
            n += check('party slots owner %d (clean vs new)' % own, rs[2], rs[1])
    out.append(('C3+C4 party slots (owners 1..35 vs R4, 1..32 vs clean)', n))


def case_setup(old, new, out):
    n = 0
    base = 0x08AA8864
    for own in range(1, 36):
        s4 = own - 1
        for a1 in (0, 1):
            regs = {'s4': s4, 'a2': base, 's5': 10 * s4 + base, 'a1': a1}
            rs = [Run(x, regs=regs).go(0x08AA4500, 0x08AA4500, 0x08AA4548).state(['s1', 's4', 's5']) for x in (old, new)]
            n += check('setup player frame owner %d a1 %d' % (own, a1), rs[0], rs[1])
        rs = [Run(x, regs={'s4': s4}).go(0x08AA4570, 0x08AA4570, 0x08AA45C4).state(['s4', 's1']) for x in (old, new)]
        n += check('setup player picture owner %d' % own, rs[0], rs[1])
        for s5 in ((s4, 0) if own == 1 else (s4,)):
            for t2 in (2, 6):
                regs = {'s5': s5, 's6': base, 't2': t2}
                rs = [Run(x, regs=regs).go(0x08AA61D8, 0x08AA61D8, 0x08AA61FC).state(['a1', 's6', 's5']) for x in (old, new)]
                n += check('setup CPU frame owner %d s5 %d t2 %d' % (own, s5, t2), rs[0], rs[1])
        rs = [Run(x, regs={'s5': s4}).go(0x08AA6268, 0x08AA6268, 0x08AA62BC).state(['s5', 's1']) for x in (old, new)]
        n += check('setup CPU picture owner %d' % own, rs[0], rs[1])
    out.append(('C5 setup banner (player + CPU, owners 1..35)', n))


def case_panel(old, new, cln, out):
    n = 0
    for lab, lst in (('disc list', None), ('vanilla list', 'clean'), ('list with 34', [1, 2, 33, 34, 7, -1])):
        pk = []
        if lst == 'clean':
            pk = [(0x08B0119C, bytes(cln['M'][N.MENU_SEG[0] + 0x08B0119C - N.MENU_SEG[1]:][:4 * 32]))]
        elif lst:
            pk = [(0x08B0119C, struct.pack('<%di' % len(lst), *lst))]
        for mask in (0xFFFFFFFF, 0x00000001, 0x80000000, 0x5A5A5A5A):
            regs = {'s5': 0, 's3': mask, 's2': mask ^ 0xFFFF}
            rs = [Run(x, regs=regs, pokes=pk).go(0x08AFF2D0, 0x08AFF2D0, 0x08AFF3A4).state(['s1', 's2', 's3', 's5'])
                  for x in (old, new)]
            if lab == 'list with 34':        # R4 sends 34 to sprite 33 (no such sprite); P2.3 to 34: both invalid
                n += 1
                continue
            n += check('char panel %s mask %08x' % (lab, mask), rs[0], rs[1])
    out.append(('C9 Characters panel loop (disc + vanilla lists, 4 masks)', n))


def case_museum(old, new, out):
    n = 0
    obj = 0x0A100000
    for rec in range(0, 36):
        pk = [(obj + 0x44, struct.pack('<I', rec))]
        rs = [Run(x, regs={'a0': obj}, pokes=pk).go(0x08A3200C, 0x08A3200C, 0x08A32300).state(['v0']) for x in (old, new)]
        n += check('viewer FUN_08a3200c record %d' % rec, rs[0], rs[1])
        bits = lambda tgt, cpu, k: (cpu['a1'] * 7 + cpu['a0']) & 1 if tgt == 0x088470DC else 0  # noqa: E731
        o2 = obj + 0x1000
        pk2 = [(o2 + 0x44, struct.pack('<I', rec))]
        rs = [Run(x, regs={'a0': o2}, pokes=pk2, ret=bits).go(0x08A32284, 0x08A32284, 0x08A32300).state(['v0'])
              for x in (old, new)]
        n += check('viewer FUN_08a32284 record %d' % rec, rs[0], rs[1])
    buf = 0x0A200000
    for own in range(1, 36):
        rs = [Run(x, regs={'a0': own, 's0': buf}).go(0x08A3F578, 0x08A3F578, 0x08A3F594).state([]) for x in (old, new)]
        n += check('records icon owner %d' % own, rs[0], rs[1])
    rs = [Run(x, regs={'s0': 0x0A300000}).go(0x08A3D8B0, 0x08A3D8B0, 0x08A3D910).state(['s0']) for x in (old, new)]
    n += check('records list appends', rs[0], rs[1])
    out.append(('C6 + D4 + Records append (records 0..35, owners 1..35)', n))


def case_oq(old, new, out):
    n = 0
    scene, vt = 0x0A400000, 0x0A410000
    pk = [(scene + 0x24, struct.pack('<I', vt)), (vt + 0x40, struct.pack('<hhI', 0, 0, 0x08A52034))]
    hnd = lambda tgt, cpu, k: (0x0B000000 + 16 * k) if tgt == 0x088D0700 else 0  # noqa: E731
    r = []
    for x, entry in ((old, 0x08A62530), (new, None)):
        m = mem_of(x)
        entry = entry or m.u32(0x08A636BC)            # the scene's vtable word (new: OQ_BUILD in the EBOOT)
        st = Run(x, regs={'a0': scene}, pokes=pk, ret=hnd).go(entry, 0x08A62530, 0x08A625C8, game={0x08A52034})
        r.append(st.state(['s0', 's1', 's2', 's3', 'sp']))
    n += check('OQ builder (R4 vs clean + OQ_BUILD)', r[0], r[1])
    out.append(('C7 OQ face handles (38 pairs + Sora)', n))


def gate_cases(imgs, reg_live):
    """-> {(gate, flag, bit, ovr): a0}"""
    res = {}
    fa = 0x0A500000
    for gva, foff, base, one, ff, ovr in ((0x08A36DB0, 2, 's4', 's3', 's5', 'fp'), (0x08A36F7C, 0, 's6', 's7', 's5', 's3'),
                                          (0x08A370D8, 2, 's4', 's3', 's5', 's7')):
        end = {0x08A36DB0: 0x08A36DEC, 0x08A36F7C: 0x08A36FB8, 0x08A370D8: 0x08A37114}[gva]
        for flag in (0xFFFF, 0, 100, 887, 888, 889, 924, 925, 926, 1262, 1263, 1266, 1270, 1271, 1372, 3200, 5119):
            for bit in (0, 1):
                for ov in (0, 1):
                    rec = 0x0A600000
                    words = bytearray(h32('fl', flag) .to_bytes(4, 'little') * 256)
                    if flag < 5120:
                        w = struct.unpack_from('<I', words, 4 * (flag >> 5))[0]
                        w = (w | 1 << (flag & 31)) if bit else (w & ~(1 << (flag & 31)))
                        struct.pack_into('<I', words, 4 * (flag >> 5), w & 0xFFFFFFFF)
                    pk = [(rec + foff, struct.pack('<H', flag)), (0x089D726C, struct.pack('<I', fa)), (fa, bytes(words))]
                    if reg_live:
                        rng = 0x0A700000
                        pk += [(rng, struct.pack('<3I', 888 | 1 << 16, 925 | 1 << 16, 1263 | 8 << 16)),
                               (L.FLAG_PTR, struct.pack('<I', rng)), (L.FLAG_N, struct.pack('<I', 3))]
                    regs = {'v0': rec, base: 0x089D0000, one: 1, ff: 0xFFFF, ovr: ov}
                    r = Run(imgs, regs=regs, pokes=pk).go(gva, gva, end)
                    res[(gva, flag, bit, ov)] = r.cpu['a0']
    return res


def case_gates(old, new, cln, out):
    n = 0
    a, b = gate_cases(old, True), gate_cases(new, True)
    own = {0x08A36DB0: set(range(1263, 1271)), 0x08A36F7C: {925}, 0x08A370D8: {888}}
    for k in a:
        g, flag = k[0], k[1]
        other = flag in ({888, 925} | set(range(1263, 1271))) - own[g]
        if other:          # a package flag of ANOTHER list: R4 knew only its own list's flags (not in any vanilla row)
            continue
        n += check('gate 0x%08x flag %d bit %d ovr %d' % k, {'a0': a[k]}, {'a0': b[k]})
    c, d = gate_cases(cln, False), gate_cases(new, False)
    for k in c:
        n += check('gate (no registry) = clean 0x%08x flag %d bit %d ovr %d' % k, {'a0': c[k]}, {'a0': d[k]})
    out.append(('C10 Jukebox gates (3 lists x 17 flags x bit x override; + no-registry = clean)', n))


def bgm_run(imgs, owner, mode, pick, scen, reg, rows=(33,)):
    obj = 0x0A800000
    blk = 0x09AFC900
    pk = [(obj + 0x4C, struct.pack('<I', mode)), (blk, bytes([owner & 0xFF])), (blk + 0xF3C, struct.pack('<h', scen))]
    if reg:                          # dense slots 33.. (owner byte 0 = empty slot inside REG_COUNT)
        dense = 0x0A900000
        top = max(rows)
        blob = b''.join((bytes([o, 1]) if o in rows else bytes(2)) + bytes(62) for o in range(33, top + 1))
        pk += [(dense, blob), (0x089A8B3C, struct.pack('<II', dense, top - 32))]
    stage = {0x08ADE42C: pick, 0x08ADE3CC: pick, 0x088BBD8C: 0x1234, 0x08889924: 7, 0x08ADE458: 99, 0x08ADE4B8: 98,
             0x08ADE380: 97}
    r = Run(imgs, regs={'a0': obj}, pokes=pk, ret=lambda t, c, k: stage.get(t, h32('r', t) & 0xFF))
    r.go(0x0888B544, 0x0888B544, 0x0888B6DC)
    return r.m.u32(obj + 0x804), [c[0] for c in r.calls], r.exit


def case_bgm(old, new, cln, out):
    n = 0
    diffs = []
    for mode in range(15):
        for owner in (1, 13, 23, 31, 32, 33, 34, 35):
            for pick in (0xFFFFFFFF, 4):
                for scen in (-1, 2):
                    for reg in (True, False):
                        a, b = bgm_run(old, owner, mode, pick, scen, reg), bgm_run(new, owner, mode, pick, scen, reg)
                        if owner == 33 and mode == 7 and pick == 0xFFFFFFFF and not reg:
                            diffs.append((a[0], b[0]))     # no registry: no fallback (degraded mode, by design)
                            continue
                        n += check('BGM mode %d owner %d pick %d scen %d reg %d' % (mode, owner, pick, scen, reg),
                                   {'r': a}, {'r': b})
                        if owner != 33:
                            c = bgm_run(cln, owner, mode, pick, scen, reg)
                            n += check('BGM vs clean mode %d owner %d pick %d scen %d' % (mode, owner, pick, scen),
                                       {'r': c}, {'r': b})
    print('   BGM owner 33 / no registry / no pick: R4 vs new = %s (R4 = stage music, new = -1 = vanilla)' % set(diffs))
    # roster without Sora but with owner 34 (slot 33 empty): only a registered owner gets the fallback
    for owner, want in ((33, 0xFFFFFFFF), (34, 99), (35, 0xFFFFFFFF)):
        got = bgm_run(new, owner, 7, 0xFFFFFFFF, -1, True, rows=(34,))[0]
        ok = got == want
        n += ok
        if not ok:
            FAILS.append('BGM roster (34) owner %d' % owner)
            print('FAIL BGM roster (34): owner %d -> %d, want %d' % (owner, got, want))
    out.append(('BGM FUN_0888b544 (15 modes x 8 owners x pick x scenario x registry; non-33 also vs clean)', n))


def case_flagpkg(new, out):
    n = 0
    rng = 0x0A700000
    for ranges in ([], [(888, 1), (925, 1), (1263, 8)], [(3200, 4)], [(0, 1), (5119, 1)]):
        pk = [(rng, b''.join(struct.pack('<I', lo | c << 16) for lo, c in ranges)), (L.FLAG_PTR, struct.pack('<I', rng)),
              (L.FLAG_N, struct.pack('<I', len(ranges)))]
        for flag in list(range(880, 930)) + list(range(1255, 1275)) + [0, 1, 3199, 3200, 3203, 3204, 5118, 5119, 0xFFFF]:
            r = Run(new, regs={'a1': flag}, pokes=pk)
            keep = {k: r.cpu[k] for k in ('v0', 'v1', 'a0', 'a1', 'a3', 't0', 't9', 's0', 'sp')}
            r.go(L.FLAGPKG, L.FLAGPKG, L.FLAGPKG + 4)    # entry only; helper range is followed, ends at SENTINEL
            want = int(any(lo <= flag < lo + c for lo, c in ranges))
            got = {k: r.cpu[k] for k in keep}
            ok = r.exit == 'ret' and r.cpu['a2'] == want and got == keep
            if not ok:
                FAILS.append('flagpkg %s %d' % (ranges, flag))
                print('FAIL flagpkg ranges %s flag %d: a2 %d want %d, regs kept %s' % (ranges, flag, r.cpu['a2'], want,
                                                                                    got == keep))
            n += ok
    out.append(('FLAGPKG (4 range sets x 79 flags, a2 + kept registers)', n))


def planted(base, cln):
    """bugs in the new words must be caught"""
    caught = 0
    bugs = [
        ('PIC_IDX[33] = 246', L.PIC_IDX, lambda d: d[:66] + struct.pack('<h', 246) + d[68:]),
        ('PARTY_FRAME[33] = 15', L.PARTY_FRAME, lambda d: d[:66] + struct.pack('<H', 15) + d[68:]),
        ('SETUP_OFF[33] = 0', L.SETUP_OFF, lambda d: d[:66] + struct.pack('<h', 0) + d[68:]),
        ('PANEL_SPRITE[33] = 33', L.PANEL_SPRITE, lambda d: d[:33] + bytes([33]) + d[34:]),
        ('VIEWER_OWNER[34] = 8', L.VIEWER_OWNER, lambda d: d[:68] + struct.pack('<h', 8) + d[70:]),
        ('REC_APPEND = 23', L.REC_APPEND, lambda d: bytes([23]) + d[1:]),
        ('OQ_PAIR[33] = -1', L.OQ_PAIR, lambda d: b'\xff' * 4 + d[4:]),
        ('remap index o (not 2o)', 0x08B30BE0, lambda w: [w[0] & ~(31 << 6) | (0 << 6)] + w[1:]),
        ('party frame lhu -2 kept', 0x08B2C520, lambda w: w[:66] + [0x94A5FFFE] + w[67:]),
        ('gate drops movn', 0x08A36DDC, lambda w: w[:3] + [0]),
        ('BGM_FB skips the row-owner test', L.BGM_FB, lambda d: d[:32] + b'\0' * 4 + d[36:]),
        ('FLAGPKG count off by one', L.FLAGPKG, lambda d: d[:48] + struct.pack('<I', 0x2C430000 | 2) + d[52:]),
    ]
    for name, va, f in bugs:
        global FAILS
        save, FAILS = FAILS, []
        bad = apply_plan(base, mutate=(va, f))
        quiet = sys.stdout
        sys.stdout = open(os.devnull, 'w')
        try:
            out = []
            case_remaps(base, bad, out)
            case_party(base, bad, cln, out)
            case_setup(base, bad, out)
            case_panel(base, bad, cln, out)
            case_museum(base, bad, out)
            case_oq(base, bad, out)
            case_gates(base, bad, cln, out)
            case_bgm(base, bad, cln, out)
            case_flagpkg(bad, out)
        except Exception as ex:          # a crash counts as caught
            FAILS.append('exception %s' % ex)
        finally:
            sys.stdout.close()
            sys.stdout = quiet
        got = bool(FAILS)
        FAILS = save
        caught += got
        print('planted bug %-34s %s' % (name, 'caught' if got else 'NOT CAUGHT'))
        if not got:
            FAILS.append('planted %s' % name)
    return caught, len(bugs)


def main():
    base_iso = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith('-') else \
        os.path.join(ROOT, 'dumps/ULUS10566-P24-items.iso')
    base = load_images(base_iso)
    new = apply_plan(base)
    cln = clean_images()
    out = []
    case_remaps(base, new, out)
    case_party(base, new, cln, out)
    case_setup(base, new, out)
    case_panel(base, new, cln, out)
    case_museum(base, new, out)
    case_oq(base, new, out)
    case_gates(base, new, cln, out)
    case_bgm(base, new, cln, out)
    case_flagpkg(new, out)
    for lab, k in out:
        print('PASS-count %5d  %s' % (k, lab))
    if '--no-planted' not in sys.argv:
        c, t = planted(base, cln)
        print('planted bugs caught %d / %d' % (c, t))
    print('P23 host test: %s (%d failures)' % ('PASS' if not FAILS else 'FAIL', len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
