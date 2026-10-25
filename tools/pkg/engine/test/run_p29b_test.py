"""P2.9b (E7 roster id, notes/phase2/P2.9b-roster.md): host test of the frozen engine 2.6.0 module (extra/roster/).

  python3 -I tools/pkg/engine/test/run_p29b_test.py [ISO]     (ISO default = the frozen oracle, READ ONLY: only its
                                                              PACKAGE_INFO.BIN rows / PACKAGE.BIN size, for EXTRA.IDX)

The module C (extra/roster/{extra,v2,beh}_roster.c + stub_abi_roster.h, copied under their build names into a temp
dir) is compiled for x86-64 with host_test_v2.c (-DENGINE_V2 -DHOST_TEST), twice: with the Q3 transition ON
(ROSTER_ACCEPT_OLD = 1, the shipped setting) and OFF (-DROSTER_ACCEPT_OLD=0). Disc files per case: EXTRA.REG
(tools/dlc/registry.py build, header 0x40 = old / 0x48 = with id), EXTRA.IDX (tools/pkg/engine/xidx.py, header 0x20 =
old / 0x24 = with id; rows = test/p14_rows.json on the ISO's PACKAGE_INFO), the EBOOT windows of the v2i layout.
Checked per case: idx state, reg_state, stub_state, stub_written, reg_slots, the live XSTB REG block (REG_PTR /
REG_COUNT = what the EBOOT gate REG_ROW reads), the roster status words (+0x170 reg id, +0x174 idx id, +0x178 info,
+0x17C abi). Cases: ids equal / differ (also only in the high byte) / id 0 on both / old REG + new IDX / new REG + old
IDX / both old / IDX missing (with a new and with an old REG) / IDX bad header / IDX without REG / two rows.
Planted bugs (mutated copies of the module C, never the real files; each must make its case FAIL): compare skipped,
REG id read at the wrong offset (+0x44), IDX id taken from the wrong header word (+0x1C), the missing-IDX rule
dropped, the switch ignored (transition always on), only 16 bits compared.
Python side: registry.build / xidx.build without an id = the old bytes (EXTRA.REG 74eeaa85... = extra/flags/EXTRA.REG,
sora + testfighter e232beb4... = P29-test34's), with an id = old body + the id words, roster_id order-free.
Exit 0 = all PASS. Writes only its temp dir.
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENG = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(ENG, '../../..'))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, ENG)
sys.path.insert(0, os.path.join(ROOT, 'tools/dlc'))
import install_engine as ie  # noqa: E402
import isolib as iso  # noqa: E402
import registry  # noqa: E402
import run_host_test_v2 as hv2  # noqa: E402
import xidx  # noqa: E402

FROZEN = 'roster'
ID_A, ID_B, ID_HI = 0x5EC0FFEE, 0x0BADF00D, 0xDEC0FFEE      # ID_HI differs from ID_A only in the top byte
ABI = 0x2F2EAE84
XSTB = 0x089A8B24
REG_SORA = '74eeaa855d705420b50aec068cf1a40976aff5fd0ae2cf1140bbc84cafce06d8'
REG_TWO = 'e232beb4d1df291317d6ed76d1ffb6a96c9bfc0aefd467bff4a41096776e42cc'
# (name, old text, new text, build with ROSTER_ACCEPT_OLD=0?, case name)
PLANTS = [('compare skipped', 'v2.c', '\tif (!roster_ok())\n\t\tREG_FAIL(REG_ROSTER);\n', '', False, 'ids_differ'),
          ('REG id at +0x44', 'v2.c', 'g_extra.roster_reg = *(const unsigned int *)(b + 0x40);',
           'g_extra.roster_reg = *(const unsigned int *)(b + 0x44);', False, 'ids_equal'),
          ('IDX id from +0x1C', 'extra.c', '\t\tif (!read_full(fd, &g_extra.roster_idx, 4)) {',
           '\t\tg_extra.roster_idx = h.r1;\n\t\tif (0) {', False, 'ids_equal'),
          ('missing-IDX rule dropped', 'v2.c', '\tif ((ri & RI_REG_ID) && !(ri & RI_IDX_SEEN))\n\t\treturn 0;\n', '',
           False, 'idx_missing_new_reg'),
          ('switch ignored', 'v2.c', '\treturn ROSTER_ACCEPT_OLD;\n}', '\treturn 1;\n}', True, 'off_old_reg_new_idx'),
          ('16-bit compare', 'v2.c', 'return g_extra.roster_reg == g_extra.roster_idx;',
           'return (g_extra.roster_reg & 0xFFFFu) == (g_extra.roster_idx & 0xFFFFu);', False, 'ids_differ_high')]


def compile_tree(tmp, tag, accept_old=True, plant=None):
    ex, te = hv2.frozen_tree(os.path.join(tmp, tag), FROZEN)
    if plant:
        _, fn, old, new = plant[:4]
        p = os.path.join(ex, fn)
        s = open(p).read()
        if s.count(old) != 1:
            raise SystemExit('plant %s: text not found once in %s' % (plant[0], fn))
        open(p, 'w').write(s.replace(old, new))
    exe = os.path.join(tmp, tag, 'host_test_v2')
    cmd = ['gcc', '-O1', '-w' if plant else '-Wall', '-DHOST_TEST', '-DENGINE_V2', '-I', ex, '-o', exe,
           os.path.join(te, 'host_test_v2.c')]
    if not plant:
        cmd.insert(3, '-Wextra')
    if not accept_old:
        cmd.insert(1, '-DROSTER_ACCEPT_OLD=0')
    subprocess.run(cmd, check=True)
    return exe


def run_case(exe, d, reg, idx, disc):
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    w, t = hv2.windows()
    open(os.path.join(d, 'eboot.bin'), 'wb').write(struct.pack('<128I', *w))
    open(os.path.join(d, 'tri.bin'), 'wb').write(struct.pack('<576I', *t))
    if reg is not None:
        open(os.path.join(d, 'EXTRA.REG'), 'wb').write(reg)
    if idx is not None:
        open(os.path.join(d, 'EXTRA.IDX'), 'wb').write(idx)
        open(os.path.join(d, 'PACKAGE_INFO.BIN'), 'wb').write(disc['info'])
        open(os.path.join(d, 'PACKAGE.BIN.size'), 'w').write(str(disc['pkg_size']))
    out = subprocess.run([exe] + hv2.FIGHTERS, env=dict(os.environ, XDIR=d), capture_output=True, text=True,
                         check=True).stdout.splitlines()
    kv = dict(p.split('=', 1) for p in out[0].split())
    ro = [ln for ln in out if ln.startswith('roster ')]
    kv.update(dict(p.split('=', 1) for p in ro[0].split()[1:]) if ro else {'reg': None})
    eb = [ln for ln in out if ln.startswith('eboot ')][0].split()[1:]       # words 0x089A8B24.. (XSTB header + REG block)
    kv['REG_PTR'], kv['REG_COUNT'] = eb[(XSTB + 0x18 - 0x089A8B24) // 4], eb[(XSTB + 0x1C - 0x089A8B24) // 4]
    return kv


def main():
    src = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso'))
    with open(src, 'rb') as f:
        info_off, info_size = iso.find_file(f, ie.DATA_DIR, b'PACKAGE_INFO.BIN')
        disc = dict(info=iso.read_at(f, info_off * iso.SECTOR, info_size),
                    pkg_size=iso.find_file(f, ie.DATA_DIR, b'PACKAGE.BIN')[1], rows=ie.info_rows(f))
    rows = ie.rows_from_file(os.path.join(HERE, 'p14_rows.json'), disc['rows'])
    good = [dict(hash=r['hash'], sector=r['sector'], size=r['size'], override=r['override'], path=r['path']) for r in rows]
    sora = registry.load_source(os.path.join(ROOT, 'tools/dlc/registry/sora.json'))
    tf = registry.load_source(os.path.join(ROOT, 'tools/dlc/registry/testfighter.json'))
    reg_old = registry.build([sora])

    def reg(i, pk=None):
        return registry.build(pk or [sora], roster=(i, ABI))

    def idx(i):
        return xidx.build(good, i)
    idx_old = xidx.build(good)
    bad_idx = b'YIDX' + idx(ID_A)[4:]
    on_all = '%08x' % hv2.V2_WRITTEN
    live = dict(reg_state=2, stub_state=2, stub_written=on_all, reg_slots=1, REG_COUNT='00000001')
    refused = dict(reg_state=-9, stub_state=1, stub_written='00000000', reg_slots=0, REG_PTR='00000000',
                   REG_COUNT='00000000')
    # (name, accept_old, reg bytes, idx bytes, expected)
    cases = [
        ('ids_equal', 1, reg(ID_A), idx(ID_A), dict(live, state=2, reg='%08x' % ID_A, idx='%08x' % ID_A, info='107',
                                                     abi='%08x' % ABI)),
        ('ids_differ', 1, reg(ID_A), idx(ID_B), dict(refused, state=2, reg='%08x' % ID_A, idx='%08x' % ID_B, info='107')),
        ('ids_differ_high', 1, reg(ID_A), idx(ID_HI), dict(refused, state=2, info='107')),
        ('ids_zero_equal', 1, reg(0), idx(0), dict(live, state=2, reg='00000000', idx='00000000', info='107')),
        ('old_reg_new_idx', 1, reg_old, idx(ID_A), dict(live, state=2, reg='00000000', info='103', abi='00000000')),
        ('new_reg_old_idx', 1, reg(ID_A), idx_old, dict(live, state=2, idx='00000000', info='105')),
        ('both_old', 1, reg_old, idx_old, dict(live, state=2, info='101')),
        ('idx_missing_new_reg', 1, reg(ID_A), None, dict(refused, state=-1, info='104')),
        ('idx_missing_old_reg', 1, reg_old, None, dict(live, state=-1, info='100')),
        ('idx_bad_header', 1, reg(ID_A), bad_idx, dict(refused, state=-2, info='104')),
        ('idx_no_reg', 1, None, idx(ID_A), dict(state=2, reg_state=-1, stub_state=1, stub_written='00000000',
                                                 info='103')),
        ('two_rows_equal', 1, reg(ID_B, [sora, tf]), idx(ID_B), dict(state=2, reg_state=2, stub_state=2, reg_slots=2,
                                                                      reg_rows=2, REG_COUNT='00000002', info='107')),
        ('two_rows_differ', 1, reg(ID_B, [sora, tf]), idx(ID_A), dict(refused, state=2, info='107')),
        # transition OFF (-DROSTER_ACCEPT_OLD=0): every file without an id is refused like a mismatch
        ('off_ids_equal', 0, reg(ID_A), idx(ID_A), dict(live, state=2, info='7')),
        ('off_ids_differ', 0, reg(ID_A), idx(ID_B), dict(refused, info='7')),
        ('off_old_reg_new_idx', 0, reg_old, idx(ID_A), dict(refused, info='3')),
        ('off_new_reg_old_idx', 0, reg(ID_A), idx_old, dict(refused, info='5')),
        ('off_both_old', 0, reg_old, idx_old, dict(refused, info='1')),
        ('off_idx_missing_old_reg', 0, reg_old, None, dict(refused, state=-1, info='0')),
        ('off_idx_missing_new_reg', 0, reg(ID_A), None, dict(refused, state=-1, info='4')),
    ]
    ok = []
    tmp = tempfile.mkdtemp(prefix='xtra_p29b_')
    try:
        exes = {1: compile_tree(tmp, 'on', True), 0: compile_tree(tmp, 'off', False)}
        by_name = {}
        for name, acc, r, x, want in cases:
            kv = run_case(exes[acc], os.path.join(tmp, 'case', name), r, x, disc)
            bad = {k: (kv.get(k), str(v)) for k, v in want.items() if kv.get(k) != str(v)}
            if kv.get('version') != '20600' and kv.get('reg') is None:
                bad['module'] = 'not the 2.6.0 roster module (no roster status line)'
            by_name[name] = (acc, r, x, want)
            print('%-24s %s  idx=%s reg=%s stub=%s written=%s slots=%s REG_COUNT=%s roster reg=%s idx=%s info=%s%s' % (
                name, 'PASS' if not bad else 'FAIL', kv['state'], kv['reg_state'], kv['stub_state'], kv['stub_written'],
                kv['reg_slots'], kv['REG_COUNT'], kv.get('reg'), kv.get('idx'), kv.get('info'),
                ('  ' + str(bad)) if bad else ''))
            ok.append(not bad)
        # planted bugs: each mutated module must FAIL its case
        for k, pl in enumerate(PLANTS):
            name, _, _, _, off, case = pl
            acc, r, x, want = by_name[case]
            exe = compile_tree(tmp, 'plant%d' % k, not off, pl)
            kv = run_case(exe, os.path.join(tmp, 'case', 'plant%d' % k), r, x, disc)
            caught = any(kv.get(kk) != str(v) for kk, v in want.items())
            print('plant %-26s %s' % (name, 'caught (%s: reg_state %s)' % (case, kv['reg_state']) if caught else
                                      'MISSED (%s still passes)' % case))
            ok.append(caught)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # Python side (format, additive)
    sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
    two = registry.build([sora, tf])
    chk = [('registry.build([sora]) = extra/flags/EXTRA.REG (74eeaa85...)', sha(reg_old) == REG_SORA and
            open(os.path.join(ENG, 'extra/flags/EXTRA.REG'), 'rb').read() == reg_old),
           ('registry.build([sora, testfighter]) = P29-test34 EXTRA.REG (e232beb4...)', sha(two) == REG_TWO),
           ('0x48 file = 0x40 header + id words + the same body',
            reg(ID_A)[:4] == reg_old[:4] and reg(ID_A)[0x48:] == reg_old[0x40:] and
            struct.unpack_from('<HII', reg(ID_A), 6)[0] == 0x48 and
            struct.unpack_from('<II', reg(ID_A), 0x40) == (ID_A, ABI)),
           ('decode(0x48 file) roster_id / stub_abi_hash', registry.decode(reg(ID_A))['header'].get('roster_id') == ID_A
            and registry.decode(reg(ID_A))['header'].get('stub_abi_hash') == ABI and
            'roster_id' not in registry.decode(reg_old)['header']),
           ('xidx without id: header 32, parse has no roster_id', struct.unpack_from('<H', idx_old, 6)[0] == 32 and
            'roster_id' not in xidx.parse(idx_old)),
           ('xidx with id: header 0x24, +0x20 = id, same rows / overrides',
            struct.unpack_from('<HI', idx(ID_A), 6)[0] == 0x24 and xidx.parse(idx(ID_A))['roster_id'] == ID_A and
            xidx.parse(idx(ID_A))['rows'] == xidx.parse(idx_old)['rows'] and
            xidx.parse(idx(ID_A))['overrides'] == xidx.parse(idx_old)['overrides'] and
            xidx.parse(idx(ID_A))['names'] == xidx.parse(idx_old)['names']),
           ('roster_id order-free, bound to every package sha',
            registry.roster_id([('engine', '1' * 64), ('sora', '2' * 64)]) ==
            registry.roster_id([('sora', '2' * 64), ('engine', '1' * 64)]) !=
            registry.roster_id([('engine', '1' * 64), ('sora', '3' * 64)]))]
    for lab, r in chk:
        print('py %-70s %s' % (lab, 'PASS' if r else 'FAIL'))
        ok.append(r)
    print('P2.9b host test: %d/%d PASS' % (sum(ok), len(ok)))
    return 0 if all(ok) else 1


if __name__ == '__main__':
    sys.exit(main())
