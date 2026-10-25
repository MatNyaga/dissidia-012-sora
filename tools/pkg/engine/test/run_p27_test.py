"""P2.7 host test (notes/phase2/P2.7-capacity.md): the generic installer-word writer (p27_words.py + rowgen) and the
grid relocation code (p27_grid.py GRID_CAP + getter) - no emulator, no ISO written.

  python3 -I tools/pkg/engine/test/run_p27_test.py [P25.iso] [--no-planted]
  (default reference = dumps/ULUS10566-P25-saves.iso, opened READ ONLY: the Sora-only words must equal it)

Part A (writer, Sora-only roster): every item p27_words would write equals the reference disc's bytes, except the new
GRD1 block; the block = header "GRD1" | 33 | 34 | 1 | 0, rows 0..32 = the reference disc's menu table (Sora in row 31),
row 33 = 0; all bounds / caps / title words = the reference disc.
Part B (writer, sora + test34): exact expected values (unlock row appended + new -1 end, Opponent Info / scenario
names (64, 64), the 5 name-key slots -> KEY_POOL "tst034", GRD1 row 33 = (246, 246, 149, 34, 34) and 34 rows, grid
bounds 0x22, friend-card cap 23, title call 36 callers (day 26 -> 35), OXT PIC_IDX[34] 246, SRC1 cap 23 / mark 1),
known limits only for records_icons / select_panel_list / ex_mode_page, and the same items for any registry order.
Part C (GRID_CAP in mips_emu): every entry count 0..40 x both layout paths: count clamped to the capacity byte (34),
s7 = 2 * count, the dropped list entries = -1, all other memory / s-registers / sp untouched, the continuation = the
builder's own path (count < 27 -> 0x08A85244, else 0x08A85238); for counts <= 34 identical to the vanilla words.
Getter -> the GRD1 rows.
Planted bugs (generator rules, specs and the GRID_CAP words) must each be caught. Exit 0 = PASS.
"""
import copy
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
for _p in (os.path.join(ROOT, 'tools/dlc'), os.path.join(ROOT, 'tools/pkg'), os.path.join(ROOT, 'tools/scripts'),
           os.path.join(ROOT, 'tools/pkg/engine'), os.path.join(ROOT, 'tools/pkg/engine/patches'), HERE):
    sys.path.insert(0, _p)                      # patches/ before tools/scripts (its p23_names.py is an old wrapper)
import mips_emu as E          # noqa: E402
import p27_grid as G          # noqa: E402
import p27_words as W         # noqa: E402
import rowgen as RG           # noqa: E402
from mips_asm import asm      # noqa: E402

REF_DEFAULT = os.path.join(ROOT, 'dumps/ULUS10566-P25-saves.iso')
FAILS = []


def check(name, ok, detail=''):
    print('  %-62s %s%s' % (name, 'PASS' if ok else 'FAIL', '' if ok or not detail else '  (%s)' % detail))
    if not ok:
        FAILS.append(name)
    return ok


# ------------------------------------------------------------------ part A / B: the writer
def item_map(P):
    return {(k, im, va): want for k, lab, im, va, want, alts in P.items}


def part_a(ref, quiet=False):
    """Sora-only roster: every item = the reference disc, except the GRD1 block (pre-P2.7 discs have none)"""
    P = W.Plan(['sora'], [], False)
    img = W.load(ref)
    bad, blk = [], None
    for k, lab, im, va, want, alts in P.items:
        d = img[im]
        cur = d.data[d.off(va):d.off(va) + len(want)]
        if k == 'block':
            blk = want
            continue
        if cur != want:
            bad.append('%s %s 0x%08x' % (lab, im, va))
    ok = True
    ok &= check('A1 Sora-only: every word = the P2.5 disc (%d items)' % (len(P.items) - 1), not bad, ', '.join(bad[:4]))
    ok &= check('A2 Sora-only: no refusal, no known limit', not P.errors and not P.limits, str(P.errors + P.limits))
    M = img['M']
    old = M.data[M.off(0x08A864D0):M.off(0x08A864D0) + 33 * 12]
    good = blk is not None and blk[:8] == b'GRD1' + bytes([33, 34, 1, 0]) and blk[8:8 + 33 * 12] == old and \
        blk[8 + 33 * 12:] == bytes(12) and struct.unpack_from('<i', blk, 8 + 31 * 12 + 8)[0] == 33
    ok &= check('A3 GRD1 block = header 33/34 + the disc\'s 33 menu rows (Sora row 31) + empty row 33', good)
    return ok


def words(P, im, va, n=1):
    for k, lab, i, v, want, alts in P.items:
        if i == im and v <= va and va + 4 * n <= v + len(want):
            return list(struct.unpack_from('<%dI' % n, want, va - v))
    return None


def bytes_at(P, im, va, n):
    for k, lab, i, v, want, alts in P.items:
        if i == im and v <= va and va + n <= v + len(want):
            return want[va - v:va - v + n]
    return None


def part_b():
    P = W.Plan(['sora', 'test34'], [], False)
    ok = True
    ok &= check('B1 sora+test34: no error', not P.errors, '; '.join(P.errors[:2]))
    lim = sorted({x.split(' ')[0] for x in P.limits})
    ok &= check('B2 known limits = records_icons, select_panel_list, ex_mode_page only', lim == sorted(W.KNOWN_LIMITS), lim)
    exp = [
        ('B3 unlock row 32 = (34, 3200, 1, 1, 3634), new -1 end', 'E', 0x089D7E60,
         struct.pack('<5i', 34, 3200, 1, 1, 3634) + struct.pack('<i', -1)),
        ('B4 Opponent Info row 34 = (64, 64)', 'B', 0x08AFB7F8, struct.pack('<ii', 64, 64)),
        ('B5 scenario names [34] = (64, 64)', 'E', 0x089CF3D8, struct.pack('<HH', 64, 64)),
        ('B6 KEY_POOL slot 0 = "tst034"', 'E', 0x089A8D7C, b'tst034\0\0'),
        ('B7 name keys E/B/menu A/B/C [34] -> KEY_POOL', 'E', 0x089D6D30, struct.pack('<I', 0x089A8D7C)),
        ('B7b battle key [34] -> KEY_POOL', 'B', 0x08AFBCF0, struct.pack('<I', 0x089A8D7C)),
        ('B7c menu key A [34] -> KEY_POOL', 'M', 0x089EA448, struct.pack('<I', 0x089A8D7C)),
        ('B7d menu key B [34] -> KEY_POOL', 'M', 0x089EC5F0, struct.pack('<I', 0x089A8D7C)),
        ('B7e menu key C [34] -> KEY_POOL', 'M', 0x08B58040, struct.pack('<I', 0x089A8D7C)),
        ('B8 GRD1 header 34 rows', 'E', G.P27_LO, b'GRD1' + bytes([34, 34, 1, 0])),
        ('B9 GRD1 row 33 = (246, 246, 149, 34, 34)', 'E', G.ROWS_VA + 33 * 12, struct.pack('<HHHHi', 246, 246, 149, 34, 34)),
        ('B10 grid bounds builder / rows = 0x22', 'M', 0x08A85100, struct.pack('<I', 0x2A840022)),
        ('B10b row bound 0x08A7F30C = 0x22', 'M', 0x08A7F30C, struct.pack('<I', 0x29630022)),
        ('B10c row bound 0x08A8019C = 0x22', 'M', 0x08A8019C, struct.pack('<I', 0x2A040022)),
        ('B11 friend-card caps = 23', 'E', 0x088F523C, struct.pack('<I', 0x2A440017)),
        ('B12 title call bound sltiu 36', 'M', 0x089DEC04, struct.pack('<I', 0x2CA60024)),
        ('B12b title day 26 -> caller 35', 'M', 0x089E07D8 + 4 * 25, struct.pack('<I', 35)),
        ('B13 OXT PIC_IDX[34] = 246', 'E', 0x089A8B9C + 2 * 34, struct.pack('<h', 246)),
        ('B14 SRC1 REC_CAP 23', 'E', 0x089C2344, bytes([23])),
        ('B14b SRC1 REC_MARK[34] = 1', 'E', 0x089C2348 + 34, bytes([1])),
        ('B15 ablt cap 832 (826 rows fit)', 'E', 0x088B1CF0, struct.pack('<I', 0x34050340)),
        ('B16 uicn buffer 0xD24 (417 rows)', 'E', 0x088CC1F0, struct.pack('<I', 0x34040D24)),
        ('B17 Jukebox list unchanged (test34 has no Jukebox entry)', 'M', 0x08A36F20, struct.pack('<I', 0x2A240023)),
    ]
    for name, im, va, want in exp:
        got = bytes_at(P, im, va, len(want))
        ok &= check(name, got == want, '%s != %s' % (got.hex() if got else None, want.hex()))
    P2 = W.Plan(['test34', 'sora'], [], False)
    ok &= check('B18 same items for any registry order', item_map(P) == item_map(P2))
    return ok


# ------------------------------------------------------------------ part C: GRID_CAP + getter in mips_emu
STATE = 0x09B00000
OBJ = 0x09A00000
SP = 0x09F00000


def run_cap(code, n, cap=34):
    m = E.Mem()
    for i, w in enumerate(code):
        m.w32(G.CODE_VA + 4 * i, w)
    hdr = b'GRD1' + bytes([33, cap, 1, 0])
    m.write(G.P27_LO, hdr)
    m.w32(OBJ + 0x28, STATE)
    pattern = [((k * 7 + 3) & 0x7FFF) for k in range(48)]      # list + some bytes after it
    for k, v in enumerate(pattern):
        m.write(STATE + 0x628 + 2 * k, struct.pack('<H', v))
    tails = []

    def hook(target, cpu, kind):
        tails.append((target, kind))
        return cpu['v0']
    cpu = E.CPU(m, [(G.CODE_VA, G.CODE_VA + 4 * len(code))], hook)
    regs = {r: 0x11110000 + i for i, r in enumerate(('s0', 's1', 's2', 's4', 's5', 'fp', 't0', 't1', 'v0', 'v1'))}
    for r, v in regs.items():
        cpu[r] = v
    cpu['s3'], cpu['s6'], cpu['s7'], cpu['sp'] = OBJ, n, 2 * n, SP
    cpu.call(G.CODE_VA, 2000)
    lst = [struct.unpack('<H', m.read(STATE + 0x628 + 2 * k, 2))[0] for k in range(48)]
    keep = all(cpu[r] == v for r, v in regs.items()) and cpu['s3'] == OBJ and cpu['sp'] == SP
    return dict(s6=cpu['s6'], s7=cpu['s7'], tails=tails, lst=lst, pattern=pattern, keep=keep)


def cap_ok(r, n, cap=34):
    c = min(n, cap)
    want_t = 0x08A85244 if c < 27 else 0x08A85238
    lst = list(r['pattern'])
    for k in range(c, n):
        lst[k] = 0xFFFF
    return (r['s6'] == c and r['s7'] == 2 * c and r['tails'] == [(want_t, 'tail')] and r['lst'] == lst and r['keep'])


def part_c(code):
    ok = True
    bad = [n for n in range(0, 41) if not cap_ok(run_cap(code, n), n)]
    ok &= check('C1 GRID_CAP counts 0..40: clamp 34, s7, -1 fill, path, registers', not bad, 'counts %s' % bad[:6])
    van = [n for n in range(0, 35) if not (lambda r: r['s6'] == n and r['s7'] == 2 * n and r['lst'] == r['pattern'])(
        run_cap(code, n))]
    ok &= check('C2 counts <= 34: = the vanilla words (no change, own layout path)', not van, str(van[:6]))
    bad = [n for n in (20, 30, 33, 35, 36) if not cap_ok(run_cap(code, n, 33), n, 33)]
    ok &= check('C3 the cap is the block\'s capacity byte (33 -> clamp 33)', not bad, str(bad))
    gw = G.getter_words()
    m = E.Mem()
    for i, w in enumerate(gw):
        m.w32(G.GETTER_VA + 4 * i, w)
    cpu = E.CPU(m, [(G.GETTER_VA, G.GETTER_VA + 12)], lambda *x: 0)
    ok &= check('C4 getter FUN_08a85ecc -> the GRD1 rows 0x%08X' % G.ROWS_VA, cpu.call(G.GETTER_VA, 50) == G.ROWS_VA)
    return ok


# ------------------------------------------------------------------ planted bugs
def planted(ref):
    out = []
    saved = (RG.imm_values, RG._moved_rows, RG._key_target, RG.grid_rows_count, G.grid_cap, RG.load_spec,
             RG._title_call)

    def restore():
        (RG.imm_values, RG._moved_rows, RG._key_target, RG.grid_rows_count, G.grid_cap, RG.load_spec,
         RG._title_call) = saved

    def plant(name, setup, part):
        global FAILS
        keep = list(FAILS)
        setup()
        so = sys.stdout
        try:
            sys.stdout = open(os.devnull, 'w')
            try:
                part()
            except Exception as ex:
                FAILS.append('exception %s' % type(ex).__name__)
        finally:
            sys.stdout.close()
            sys.stdout = so
            restore()
        caught = len(FAILS) > len(keep)
        how = [f for f in FAILS[len(keep):]]
        FAILS[:] = keep
        print('  plant %-58s %s' % (name, ('caught by %s' % how[0][:34]) if caught else 'MISSED'))
        out.append(caught)

    def imm_patch(fn):
        def setup():
            orig = saved[0]
            RG.imm_values = lambda spec, pkgs, clean: fn(orig(spec, pkgs, clean))
        return setup

    def rows_off_by_one():
        RG.grid_rows_count = lambda pkgs, s, c: min(c, s + sum(1 for p in pkgs if p['install'].get('qb_row') == 'append')) - 1

    def no_mirror():
        orig = saved[1]

        def mr(g, tid, spec, part):
            q = dict(part, mirror=False)
            return orig(g, tid, spec, q)
        RG._moved_rows = mr

    def no_pool():
        orig = saved[2]

        def kt(g, part, specs, p, va):
            g.key_pool.clear()
            return orig(g, part, specs, p, va)
        RG._key_target = kt

    def spec_patch(tid, fn):
        def setup():
            orig = saved[5]

            def ls(path=RG.OWNER_TABLES):
                s = copy.deepcopy(orig(path))
                for t, sp in s:
                    if t == tid:
                        fn(sp)
                return s
            RG.load_spec = ls
        return setup

    def cap_words(src_fn):
        def setup():
            G.grid_cap = src_fn
        return setup
    orig_cap = saved[4]
    pc = lambda: part_c(asm(G.lines(G.grid_cap()), G.CODE_VA))  # noqa: E731
    plant('grid builder bound = rows - 1 always', imm_patch(lambda v: dict(v, grid_build=v['grid_nrows'] - 1)
                                                           if 'grid_build' in v else v), part_b)
    plant('grid rows off by one', rows_off_by_one, part_b)
    plant('old menu table not mirrored (Sora row 31)', no_mirror, lambda: part_a(ref))
    plant('KEY_POOL rule 4 dropped', no_pool, part_b)
    plant('uicn floor dropped', imm_patch(lambda v: dict(v, uicn_alloc=4 + 8 * 417) if 'uicn_alloc' in v else v),
          lambda: part_a(ref))
    plant('ablt cap without the 1.0 floor', imm_patch(lambda v: dict(v, ablt_cap=809) if 'ablt_cap' in v else v),
          lambda: part_a(ref))
    plant('Jukebox N counts every package', spec_patch('jukebox_list_code', lambda sp: sp['params'].update(vanilla_n=34)),
          lambda: part_a(ref))
    plant('title-call days ignored', spec_patch('title_call', lambda sp: sp['params'].update(day_table='0x089E0854')),
          part_b)
    plant('GRD1 capacity 35', spec_patch('qb_grid_rows', lambda sp: sp['parts'][0].update(cap_rows=35)), lambda: part_a(ref))
    plant('GRID_CAP clamps to 35 (constant, not the capacity byte)',
          cap_words(lambda: orig_cap().replace('lbu a0,', 'addiu a0,zero,0x23  # was lbu a0,')), pc)
    plant('GRID_CAP no -1 fill', cap_words(lambda: orig_cap().replace('sh a2,0x628(a1)', 'nop')), pc)
    plant('GRID_CAP s7 not recomputed', cap_words(lambda: orig_cap().replace('addu s7,s6,s6', 'nop')), pc)
    plant('GRID_CAP wrong layout path (< 17)', cap_words(lambda: orig_cap().replace('slti a0,s6,0x1b', 'slti a0,s6,0x11')), pc)
    return out


def main():
    a = sys.argv[1:]
    ref = next((x for x in a if not x.startswith('--')), REF_DEFAULT)
    print('P2.7 host test (reference %s, read only)' % os.path.basename(ref))
    print('part A: writer, Sora-only roster vs the reference disc')
    part_a(ref)
    print('part B: writer, sora + test34')
    part_b()
    print('part C: GRID_CAP + getter (mips_emu)')
    part_c(G.code_words())
    fails = list(FAILS)
    if '--no-planted' not in a:
        print('planted bugs:')
        res = planted(ref)
        print('  %d / %d planted bugs caught' % (sum(res), len(res)))
        if not all(res):
            fails.append('planted')
    print('P2.7 HOST TEST: %s' % ('PASS' if not fails else 'FAIL (%s)' % ', '.join(fails)))
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
