"""P2.7 #16 (notes/phase2/P2.7-capacity.md; P0.5 recipe notes/dlc-phase0.md §P0.5): the QB / select-grid row table
moves out of the menu overlay, so a package can take row 33 (the 34th cell of every grid page). Engine code only:
the rows themselves are installer data (p27_words.py writes the "GRD1" block from the registry: header + 34 rows;
the three row bounds are rowgen installer immediates, owner_tables qb_grid_bounds).

  EBOOT block (TRI-range tail below the P2.5 SRC1 block; p24_stubs.py P27_BLOCK keeps it):
    0x089C2140  u32 "GRD1", u8 rows (33 + appended), u8 capacity 34 (= cells per page), u8 1, u8 0     (p27_words)
    0x089C2148  rows[34] x 12 B  (u16 pic, u16 name pic, u16 logo, u16 char number, i32 owner)            (p27_words)
    0x089C22E0  GRID_CAP (22 words, this tool)                0x089C2338..0x089C2340 = 2 clean words
  menu sites (R4 = clean words there):
    getter FUN_08a85ecc 0x08A85ECC / 0x08A85ED4   lui v0,0x08a8 / addiu v0,v0,0x64d0  ->  the GRD1 rows
    builder FUN_08a84fd4 0x08A8522C / 0x08A85230  slti a0,s6,27 / bne a0,zero,..  ->  j GRID_CAP / nop
  GRID_CAP = the "34-entry cap" of P0.5: two vanilla modes (mode 0 team select, mode 5 party setting) add an extra
  -3 cell after the fighters; with 33 fighter rows that is a 35th entry = cell 40, past the 40-cell state array.
  The cap clamps the entry count to the block's capacity byte, puts -1 back into the dropped list entries, sets
  s7 = 2 * count (the T[n] index) and continues the builder's layout split (slti a0,s6,27 / bne) exactly as before.
  With <= 34 entries (every Sora-only case) it changes nothing.

  python3 -I tools/pkg/engine/patches/p27_grid.py DISC [--dry] [--rollback]
  python3 -I tools/pkg/engine/patches/p27_grid.py --sites | --selfcheck
Guards as p23_lookups.py; the GRD1 header + rows must already be on the disc (p27_words.py first) for a forward write;
every site word is checked (R4 / clean or ours) before the first write; read-back after fsync.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
for _p in (os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc'), os.path.join(ROOT, 'tools/pkg'),
           os.path.join(HERE, '..'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from mips_asm import asm  # noqa: E402
import p23_names as N     # noqa: E402
import p23_lookups as L   # noqa: E402

P27_LO, P27_HI = 0x089C2140, 0x089C2340            # GRD1 block (p24_stubs.py P27_BLOCK); SRC1 starts at P27_HI
P27_MAGIC = 0x31445247                             # "GRD1"
ROWS_VA = P27_LO + 8
CAP_BYTE = P27_LO + 5
NROWS_CAP, STRIDE = 34, 12
CODE_VA = ROWS_VA + NROWS_CAP * STRIDE             # 0x089C22E0
GETTER_VA = 0x08A85ECC                             # vanilla getter: returns the table address 0x08A864D0
HOOK_VA = 0x08A8522C                               # vanilla: "entry count < 27" -> the 0x08a85244 path
BACK_SMALL, BACK_BIG = 0x08A85244, 0x08A85238      # the builder's two layout paths
R4_GETTER = [0x3C0208A8, 0x03E00008, 0x244264D0]
R4_HOOK = [0x2AC4001B, 0x14800004]
# builder words the cap relies on (R4 = clean): s3 = grid object, s6 = entry count, s7 = 2 * count, list at
# state+0x628 (state = *(s3+0x28)); the layout tail 0x08A85234..0x08A85278 unchanged
CTX = [(0x08A85224, [0xA4850628, 0x02D6B821]),                        # vanilla context: the store of the list at +0x628 and s7 = 2 * count
       (0x08A85234, [0x00000000, 0x26D6FFE6, 0x1000000E, 0x3410001A,  # vanilla context: count - 26, branch, s0 = 26
                     0x2AC40011, 0x14800004]),                        # vanilla context: "count < 17" test (the 0x08A85244 path)
       (0x08A85ED8, [0x3C0208A8, 0x03E00008, 0x2442665C]),            # mode-table getter (unchanged)
       (0x08A85010, [0x3C04089E, 0x0040A825])]                        # builder: s5 = getter result


def hi(a):
    return ((a + 0x8000) >> 16) & 0xFFFF


def lo(a):
    v = a & 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def getter_words():
    return [0x3C020000 | hi(ROWS_VA), 0x03E00008, 0x24420000 | (lo(ROWS_VA) & 0xFFFF)]


def hook_words():
    return asm(['j 0x%08x' % CODE_VA, 'nop'], HOOK_VA)


def grid_cap():
    """entered by j from 0x08A8522C (a0, a1, a2, at are dead there: the next builder words overwrite them)"""
    return """
    lui a0,0x%(hc)x
    lbu a0,%(lc)d(a0)
    slt at,a0,s6
    beq at,zero,KEEP
    _nop
    lw a1,0x28(s3)
    addu a2,a0,a0
    addu a1,a1,a2
    addiu a2,zero,-1
DROP:
    sh a2,0x628(a1)
    addiu s6,s6,-1
    slt at,a0,s6
    bne at,zero,DROP
    _addiu a1,a1,0x2
KEEP:
    addu s7,s6,s6
    slti a0,s6,0x1b
    beq a0,zero,BIG
    _nop
    j 0x%(small)08x
    _nop
BIG:
    j 0x%(big)08x
    _nop
""" % dict(hc=hi(CAP_BYTE), lc=lo(CAP_BYTE), small=BACK_SMALL, big=BACK_BIG)


def lines(src):
    return [x for x in src.strip().split('\n') if x.strip()]


def code_words():
    return asm(lines(grid_cap()), CODE_VA)


def clean_e(va, n):
    return list(L.cu('E', '<%dI' % n, va))


def clean_m(va, n):
    return list(L.cu('M', '<%dI' % n, va))


def sites():
    """[(label, image, va, old (R4) words, new words)]"""
    cw = code_words()
    return [('getter FUN_08a85ecc -> GRD1 rows', 'M', GETTER_VA, R4_GETTER, getter_words()),
            ('builder 0x08a8522c -> j GRID_CAP (34-entry cap)', 'M', HOOK_VA, R4_HOOK, hook_words()),
            ('GRID_CAP helper (EBOOT GRD1 block)', 'E', CODE_VA, clean_e(CODE_VA, len(cw)), cw)]


def guard_disc(path):
    import p27_words as W
    return W.guard_disc(path)


def plan(iso, rollback):
    img = N.load(iso)
    errs, out = [], []
    E, M = img['E'], img['M']
    for va, words in CTX:
        if M.words(va, len(words)) != words:
            errs.append('menu 0x%08X: builder / getter context is not the R4 words' % va)
    if clean_m(GETTER_VA, 3) != R4_GETTER or clean_m(HOOK_VA, 2) != R4_HOOK:
        errs.append('internal: R4 site words != clean words')
    hdr = E.words(P27_LO, 2)
    if not rollback:
        if hdr[0] != P27_MAGIC:
            errs.append('no GRD1 header at 0x%08X: write the rows first (p27_words.py)' % P27_LO)
        elif (hdr[1] >> 8) & 0xFF != NROWS_CAP or not 33 <= hdr[1] & 0xFF <= NROWS_CAP:
            errs.append('GRD1 header 0x%08x: rows / capacity are not 33..34 / 34' % hdr[1])
        rows = E.data[E.off(ROWS_VA):E.off(ROWS_VA) + 33 * STRIDE]
        if struct.unpack_from('<i', rows, 32 * STRIDE + 8)[0] != 0:
            errs.append('GRD1 row 32 is not the random row (owner 0)')
    pad = E.words(CODE_VA + 4 * len(code_words()), (P27_HI - CODE_VA) // 4 - len(code_words()))
    if pad != clean_e(CODE_VA + 4 * len(code_words()), len(pad)):
        errs.append('GRD1 block tail after GRID_CAP is not clean')
    for lab, im, va, old, new in sites():
        cur = img[im].words(va, len(old))
        st = 'new' if cur == new else 'old' if cur == old else None
        if st is None:
            errs.append('%s %s 0x%08X: neither R4 nor P2.7 words: %s' % (lab, im, va, ' '.join('%08x' % x for x in cur)))
        out.append((lab, im, va, cur, old if rollback else new, st))
    return img, out, errs


def write(iso, img, out, dry, rollback):
    todo = [x for x in out if x[3] != x[4]]
    if dry or not todo:
        return todo
    # forward: helper first, then the hook, the getter last (it makes the new rows live)
    # rollback: the getter first (old table live again), then the hook, the helper last
    order = {CODE_VA: 0, HOOK_VA: 1, GETTER_VA: 2}
    with open(iso, 'r+b') as f:
        for lab, im, va, cur, want, st in sorted(todo, key=lambda x: order[x[2]] * (-1 if rollback else 1)):
            f.seek(img[im].iso_off(va))
            f.write(struct.pack('<%dI' % len(want), *want))
        f.flush()
        os.fsync(f.fileno())
    img2 = N.load(iso)
    for lab, im, va, cur, want, st in todo:
        if img2[im].words(va, len(want)) != list(want):
            raise SystemExit('read-back failed at %s 0x%08X' % (im, va))
    return todo


def site_ranges():
    """code_sites.json ranges for id p27_grid: the menu words that differ from the oracle + the whole GRD1 block"""
    out = []
    for lab, im, va, old, new in sites()[:2]:
        for i, (a, b) in enumerate(zip(old, new)):
            if a != b:
                out.append(['OVL_MENU_APP', '0x%08x' % (va + 4 * i), '0x%08x' % (va + 4 * i + 4), 'p27_grid',
                            'p27_grid.py', 'P2.7: ' + lab])
    out.append(['EBOOT', '0x%08x' % P27_LO, '0x%08x' % P27_HI, 'p27_grid', 'p27_grid.py / p27_words.py',
                'P2.7 GRD1 block (TRI-range tail below SRC1; also inside stub_table\'s TRI range): header + QB / '
                'select-grid rows (installer data, rowgen qb_grid_rows moved_rows) + GRID_CAP '
                '(notes/phase2/P2.7-capacity.md)'])
    return out


def selfcheck():
    errs = []
    cw = code_words()
    if len(cw) != 22 or CODE_VA + 4 * len(cw) > P27_HI:
        errs.append('GRID_CAP is %d words (planned 22), ends 0x%08X' % (len(cw), CODE_VA + 4 * len(cw)))
    if P27_LO % 16 or P27_LO < 0x089C2028 or P27_HI != 0x089C2340:
        errs.append('GRD1 block 0x%08X-0x%08X outside the free TRI tail' % (P27_LO, P27_HI))
    import p24_stubs as P
    if getattr(P, 'P27_BLOCK', None) != (P27_LO, P27_HI, P27_MAGIC):
        errs.append('p24_stubs.py P27_BLOCK != (0x%08X, 0x%08X, GRD1)' % (P27_LO, P27_HI))
    import p25_saves as S25
    if S25.P25_LO != P27_HI:
        errs.append('GRD1 must end where SRC1 starts')
    spec = [t for t in json.load(open(os.path.join(ROOT, 'tools/dlc/owner_tables.json'), encoding='utf-8'))['tables']
            if t['id'] == 'qb_grid_rows'][0]['rowgen']['parts'][0]
    if (int(spec['header_va'], 16), spec['cap_rows'], spec['stride'], spec['magic']) != (P27_LO, NROWS_CAP, STRIDE, 'GRD1'):
        errs.append('owner_tables qb_grid_rows moved_rows spec != this block layout')
    for w in cw + getter_words() + hook_words():         # no owner-like immediate in the new words
        op, imm = w >> 26, w & 0xFFFF
        if op in (9, 10, 11, 12, 13, 14) and imm in (0x21, 0x22, 0xFFDF, 0xFFDE):
            errs.append('owner-like immediate in the new code: %08x' % w)
    return errs


def main():
    a = sys.argv[1:]
    if '--selfcheck' in a:
        errs = selfcheck()
        for e in errs:
            print('ERROR', e)
        print('GRD1 block 0x%08X-0x%08X: header, rows 0x%08X (%d x %d B), GRID_CAP 0x%08X (%d words); TRI tail free '
              '0x089C2028-0x%08X (%d words)' % (P27_LO, P27_HI, ROWS_VA, NROWS_CAP, STRIDE, CODE_VA, len(code_words()),
                                                P27_LO, (P27_LO - 0x089C2028) // 4))
        print('selfcheck: %s' % ('PASS' if not errs else 'FAIL'))
        sys.exit(1 if errs else 0)
    if '--sites' in a:
        print(json.dumps(site_ranges(), indent=1))
        return
    args = [x for x in a if not x.startswith('--')]
    if len(args) != 1:
        raise SystemExit(__doc__)
    dry, rollback = '--dry' in a, '--rollback' in a
    iso = guard_disc(args[0]) if not dry else os.path.realpath(args[0])
    img, out, errs = plan(iso, rollback)
    for e in errs:
        print('ERROR', e)
    if errs:
        raise SystemExit('refused before any write (%d errors)' % len(errs))
    todo = write(iso, img, out, dry, rollback)
    for lab, im, va, cur, want, st in out:
        print('  %-52s %s 0x%08X %s' % (lab[:52], im, va, 'already' if cur == want else
                                        ('would write' if dry else 'written') + ' (was %s)' % st))
    print('%s: %s (%d of %d sites %s)' % (os.path.basename(iso), 'dry run' if dry else 'done', len(todo), len(out),
                                         'to change' if dry else 'changed') if todo else
          '%s: already (%s, nothing to do)' % (os.path.basename(iso), 'rollback' if rollback else 'grid code'))


if __name__ == '__main__':
    main()
