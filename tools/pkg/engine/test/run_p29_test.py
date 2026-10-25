"""P2.9 / E6 host test (notes/phase2/P2.9-build.md): the visibility gate (tools/pkg/engine/patches/p29_gate.py) on
the real unlock-walker code, in mips_emu - no emulator, no ISO written.

  python3 -I tools/pkg/engine/test/run_p29_test.py [--no-planted]

The EBOOT words = the clean dump's plain EBOOT + every patch of packages/engine (engine base, loader, menu clock) +
the gate edits, exactly as the layout-C installer applies them. FUN_088D5AC8 (list) and FUN_088D5CE8 (mask) run on
a fake game memory: unlock table (vanilla owners 1..22 + 24..32 + package owners 33 / 34), save flag bitmap, a
registry block (REG_PTR / REG_COUNT, 64-byte rows) and hooks for the three game calls.
Cases (each list and mask compared with a Python model of "vanilla + gate"):
  registry missing (REG_COUNT 0) / rows for 33 only / 33 + 34 / a row whose owner byte is wrong / owner 34 locked /
  only owner 5 + the package owners unlocked (the mask bit of owner o is (o - 1) & 31, so 33 shares WoL's bit 0 and
  34 Garland's bit 1: with WoL / Garland locked a wrong package bit shows) / Chaos (23) with and without the
  "include Chaos" argument / DLC append on and off, and with every registry row
  present the gated result equals the ungated (vanilla-code) result. Callee-saved registers and sp unchanged.
Planted bugs (each must be caught): no owner-byte check, a0 = 1 not restored in GATE_B, gate inverted, vanilla
owners hidden, hook B into GATE_A. Exit 0 = PASS.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
for _p in (os.path.join(ROOT, 'tools/pkg'), os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/pkg/engine'),
           os.path.join(ROOT, 'tools/pkg/engine/patches'), HERE):
    sys.path.insert(0, _p)
import mips_emu as E          # noqa: E402
import p29_gate as G          # noqa: E402
import pkgapply               # noqa: E402

FAILS = []
WALK_LO, WALK_HI = 0x088D5AC8, 0x088D5E0C
CAVE_LO, CAVE_HI = G.CAVE_LO, G.CAVE_HI
REGROW_LO, REGROW_HI = 0x089A8B60, 0x089A8B90
REG_PTR, REG_COUNT = 0x089A8B3C, 0x089A8B40
UNLOCK = 0x089D7BE0
P_SYS, P_FLAGS, B_EXTRA = 0x089D8140, 0x089D726C, 0x089D5F20
SYS_STRUCT, FLAGS_AT, REG_AT, LIST_AT, STACK = 0x09000000, 0x09001000, 0x09002000, 0x09003000, 0x09F00000
F_ITEM, F_MASKID, F_DLC = 0x088D60E4, 0x088D5E0C, 0x0885C304


def check(name, ok, detail=''):
    print('  %-66s %s%s' % (name, 'PASS' if ok else 'FAIL', '' if ok or not detail else '  (%s)' % detail))
    if not ok:
        FAILS.append(name)
    return ok


def eboot_words(gate_edits):
    """clean plain EBOOT + engine package patches + gate edits -> (bytes, base)"""
    import equiv
    clean = equiv.Disc(os.path.join(ROOT, 'dumps/ULUS10566.iso'))
    pk = pkgapply.load_package(os.path.join(ROOT, 'packages/engine-2.5.1'))
    path, base = pkgapply.IMAGES['EBOOT']
    plain = [f for f in pk['man']['files'] if f.get('produce') == 'eboot_plain'][0]
    data = pkgapply.produce('eboot_plain', clean, plain['path'])
    # every engine patch except the package's own copy of the gate (engine 2.5.1 ships it as visibility_gate.json):
    # the gate under test is gate_edits ([] = the ungated vanilla walkers)
    eds = [e for k, d in pk['patches'].items() if k != G.SITE_ID for e in d['edits'] if e['image'] == 'EBOOT'
           and not (CAVE_LO <= int(e['va'], 16) < CAVE_HI)]
    eds = [e for e in eds if e['va'] not in {g['va'] for g in gate_edits}] + list(gate_edits)
    return pkgapply.apply_image('EBOOT', base, data, eds, []), base


# ------------------------------------------------------------------ the fake game
VANILLA = [o for o in range(1, 33) if o != 23] + [23]


def table_rows(owners_flags):
    return owners_flags + [(-1, -1, -1, -1, -1)]


def make_mem(img, base, rows, flags_set, reg_owners, bad_byte=None):
    m = E.Mem()
    for lo, hi in ((WALK_LO, WALK_HI), (CAVE_LO, CAVE_HI), (REGROW_LO, REGROW_HI)):
        m.write(lo, img[lo - base:hi - base])
    m.w32(P_SYS, SYS_STRUCT)
    m.w32(SYS_STRUCT + 0x1C, 0)
    m.w32(P_FLAGS, FLAGS_AT)
    m.write(B_EXTRA, b'\x00')
    for fl in flags_set:
        a = FLAGS_AT + (fl >> 5) * 4
        m.w32(a, m.u32(a) | 1 << (fl & 31))
    for i, r in enumerate(table_rows(rows)):
        m.write(UNLOCK + 20 * i, struct.pack('<5i', *r))
    # registry: rows for owners 33.. (REG_ROW: row = REG_PTR + 64 * (owner - 33), valid while owner - 33 < REG_COUNT)
    n = (max(reg_owners) - 32) if reg_owners else 0
    for k in range(n):
        o = 33 + k
        b = bytearray(64)
        b[0] = (bad_byte if (bad_byte is not None and o == max(reg_owners)) else o) if o in reg_owners else 0
        m.write(REG_AT + 64 * k, bytes(b))
    m.w32(REG_PTR, REG_AT if n else 0)
    m.w32(REG_COUNT, n)
    return m


def run(m, fn, args, dlc=0):
    calls = []

    def hook(t, cpu, kind):
        calls.append(t)
        if t == F_ITEM:
            return 0x100 + cpu['a0']
        if t == F_MASKID:
            return 0x200 + cpu['a0']
        if t == F_DLC:
            return dlc
        raise RuntimeError('unexpected call 0x%08x' % t)
    cpu = E.CPU(m, [(WALK_LO, WALK_HI), (CAVE_LO, CAVE_HI), (REGROW_LO, REGROW_HI)], hook)
    cpu['sp'] = STACK
    saved = {}
    for i, r in enumerate(('s0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 'fp')):
        cpu[r] = 0x5A5A0000 + i
        saved[r] = cpu[r]
    for k, v in args.items():
        cpu[k] = v
    v0 = cpu.call(fn)
    regs_ok = all(cpu[r] == saved[r] for r in saved) and cpu['sp'] == STACK
    return v0, regs_ok


def model(rows, flags_set, reg_owners, chaos, dlc, gate=True, bad_byte=None):
    lst = []
    for o, fl, *_ in rows:
        if o == 23 and not chaos:
            continue
        if fl >= 0 and fl not in flags_set:
            continue
        if gate and o >= 33 and (o not in reg_owners or (bad_byte is not None and o == max(reg_owners))):
            continue
        lst.append(o)
    return lst


def mask_model(rows, flags_set, reg_owners, gate=True, bad_byte=None):
    v = 0
    for o, fl, *_ in rows:
        if fl >= 0 and fl not in flags_set:
            continue
        if gate and o >= 33 and (o not in reg_owners or (bad_byte is not None and o == max(reg_owners))):
            continue
        v |= 1 << ((o - 1) & 31)
    return v


def read_list(m, n):
    out = []
    for i in range(n):
        o, a, b = struct.unpack('<iHH', m.read(LIST_AT + 8 * i, 8))
        out.append((o, a, b))
    return out


SCEN = [('registry missing', [], None), ('rows for 33 only', [33], None), ('rows for 33 + 34', [33, 34], None),
        ('row 34 owner byte wrong', [33, 34], 0), ('row 34 owner byte = 33', [33, 34], 33)]


def cases(img, base, label='', quiet=False):
    """-> number of failed sub-checks (for the planted runs: > 0 expected)"""
    bad = 0
    rows = [(o, 900 + o, 1, 1, 3600 + o) for o in VANILLA[:-1]] + [(23, 925, -1, -1, 3623)]
    rows += [(33, -1, 1, 1, 3633), (34, 3200, 1, 1, 3634)]
    for name, reg, bb in SCEN:
        for flags_set, fl_name in ((set(900 + o for o in range(33)) | {925, 3200}, 'all unlocked'),
                                   (set(900 + o for o in range(33)) | {925}, '34 locked'),
                                   ({905, 3200}, 'only 5 + 33 + 34'),      # no vanilla bit aliases 33 (bit 0) / 34 (bit 1)
                                   ({905}, 'only 5 + 33')):
            for chaos in (0, 1):
                for dlc in (0, 1):
                    m = make_mem(img, base, rows, flags_set, reg, bb)
                    n, rok = run(m, WALK_LO, {'a0': LIST_AT, 'a1': 0x23, 'a2': chaos, 'a3': dlc}, dlc)
                    got = read_list(m, n)
                    want = model(rows, flags_set, reg, chaos, dlc, bad_byte=bb)
                    ok_list = [g[0] for g in got[:len(want)]] == want and \
                        all(g[1] == 0x100 + g[0] and g[2] == 0x200 + g[0] for g in got[:len(want)])
                    # DLC append (engine-base assist_drop_words: owner 33 appended only when not listed yet)
                    tail = got[len(want):]
                    if dlc:
                        ok_tail = (tail == [] if 33 in want else [t[0] for t in tail] == [33])
                    else:
                        ok_tail = tail == []
                    ok = ok_list and ok_tail and rok
                    if not ok:
                        bad += 1
                    if not quiet:
                        check('%slist %-24s %-12s chaos %d dlc %d' % (label, name, fl_name, chaos, dlc), ok,
                              'got %s want %s regs %s' % ([g[0] for g in got], want, rok))
            m = make_mem(img, base, rows, flags_set, reg, bb)
            v, rok = run(m, 0x088D5CE8, {})
            want = mask_model(rows, flags_set, reg, bad_byte=bb)
            ok = v == want and rok
            if not ok:
                bad += 1
            if not quiet:
                check('%smask %-24s %-12s' % (label, name, fl_name), ok, 'got %08x want %08x regs %s' % (v, want, rok))
    return bad


def vanilla_equal(img_gate, img_plain, base):
    """with every package owner in the registry, the gated walkers give exactly the ungated (vanilla code) result"""
    rows = [(o, 900 + o, 1, 1, 3600 + o) for o in VANILLA[:-1]] + [(23, 925, -1, -1, 3623)]
    rows += [(33, -1, 1, 1, 3633), (34, 3200, 1, 1, 3634)]
    fs = set(900 + o for o in range(33)) | {925, 3200}
    ok = True
    for chaos in (0, 1):
        for dlc in (0, 1):
            res = []
            for img in (img_gate, img_plain):
                m = make_mem(img, base, rows, fs, [33, 34])
                n, _ = run(m, WALK_LO, {'a0': LIST_AT, 'a1': 0x23, 'a2': chaos, 'a3': dlc}, dlc)
                res.append(read_list(m, n))
            ok &= res[0] == res[1]
    ms = []
    for img in (img_gate, img_plain):
        m = make_mem(img, base, rows, fs, [33, 34])
        ms.append(run(m, 0x088D5CE8, {})[0])
    ok &= ms[0] == ms[1]
    return check('all rows present: gated result == vanilla code result (list + mask)', ok)


def planted(base_clean):
    print('planted bugs (each must FAIL):')
    a, b = G.gate_a(), G.gate_b()
    variants = [
        ('no owner-byte check (A and B)', [x for x in a if not x.startswith(('lbu', 'bne v0,a0'))] + [],
         [x for x in b if not x.startswith(('lbu', 'bne v0,a2'))]),
        ('GATE_B does not restore a0 = 1', a, [x.replace('ori a0,zero,1', 'nop') for x in b]),
        ('gate inverted (lists without a row)', [x.replace('beq v0,zero,A_SKIP', 'bne v0,zero,A_SKIP') for x in a],
         [x.replace('beq v0,zero,B_SKIP', 'bne v0,zero,B_SKIP') for x in b]),
        ('vanilla owners hidden', [x.replace('bltz at,A_BACK', 'bgez at,A_BACK') for x in a],
         [x.replace('bltz at,B_BACK', 'bgez at,B_BACK') for x in b]),
    ]
    for name, va, vb in variants:
        try:
            eds = G.edits(base_clean, va, vb)
            img, base = eboot_words(eds)
            n = cases(img, base, quiet=True)
        except Exception as ex:        # noqa: BLE001  (a crash of the run also counts as caught)
            n = -1
            name += ' (%s)' % type(ex).__name__
        check('planted: %s' % name, n != 0, 'not caught')
    # hook B into GATE_A
    eds = G.edits(base_clean)
    gb_site = '0x%08x' % G.SITE_B
    from mips_asm import asm
    eds = [dict(e, new='0x%08x' % asm(['jal 0x%08x' % G.GATE_A], G.SITE_B)[0]) if e['va'] == gb_site else e for e in eds]
    img, base = eboot_words(eds)
    try:
        n = cases(img, base, quiet=True)
    except Exception:                  # noqa: BLE001
        n = -1
    check('planted: hook B jumps into GATE_A', n != 0, 'not caught')


def main():
    print('P2.9 / E6 visibility gate host test')
    clean = G.clean_eboot()
    eds = G.edits(clean)
    check('gate edits: 2 hooks + %d cave words, old = clean' % (len(eds) - 2), len(eds) == 34)
    pk = pkgapply.load_package(os.path.join(ROOT, 'packages/engine-2.5.1'))
    if G.SITE_ID in pk['patches']:
        check('packages/engine visibility_gate.json = p29_gate.py edits', pk['patches'][G.SITE_ID]['edits'] ==
              sorted(eds, key=lambda e: int(e['va'], 16)))
    img, base = eboot_words(eds)
    plain, _ = eboot_words([])
    cases(img, base)
    vanilla_equal(img, plain, base)
    if '--no-planted' not in sys.argv:
        planted(clean)
    print('RESULT: %s (%d failed)' % ('PASS' if not FAILS else 'FAIL', len(FAILS)))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
