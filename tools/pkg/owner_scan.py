"""P2.0 (Claude P2.0 helper, 2026-10-20) owner-specific constant scan of a fighter package (read-only).
python3 -I tools/pkg/owner_scan.py PKG_DIR [--json OUT] [--all-imm SITE]
python3 -I tools/pkg/owner_scan.py --disc DISC [--json OUT]     (2026-10-20, P2.4 step 1: every executable LOAD
    segment word of EBOOT / OVL_MENU_APP / OVL_BATTLE_APP / OVL_EXTRA_APP on DISC that differs from the clean images in
    dumps/extracted/; prints the xori-0x21 count (the P2.4 "done" number) and the owner-specific / package immediates
    below, incl. lui halves of package constants; site names from tools/pkg/code_sites.json)
Allow-list ALLOW (below): generic owner bounds kept on purpose are printed as ALLOWED and not counted.
--budget XORI,OTHER (2026-10-22, optional, both modes): after the report, print a BUDGET line and exit 1 when the
    xori-0x21 count > XORI or the other owner/package immediates > OTHER (package mode: xori = `xori ...,0x21` hits,
    other = every other hit). Without --budget the exit code stays 0 (the scan is a report).
-h / --help: this text.
Decodes every new code word in PKG/patches/*.json (word edits + appended byte blobs) and lists I-type instructions
whose immediate is owner-specific; lists img:* rows (data-in-code tables) from PKG/rows/*.json.
"""
import json, os, struct, sys, glob

OPS = {0x09: 'addiu', 0x0a: 'slti', 0x0b: 'sltiu', 0x0c: 'andi', 0x0d: 'ori', 0x0e: 'xori'}
REG = ('zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra').split()
# immediate (as the 16-bit field) -> meaning; signed ones given as negative numbers
MEAN = {0x21: 'owner==33', 0x22: 'bound 34', 0x23: 'bound 35', 0x3f: 'name idx 63', 0xf5: 'picture 245',
        0xf6: 'picture 246', 0x340: 'ablt cap 832', 0x7f: 'drop-owner 0x7f', 0x7a: 'OQ full name 122',
        0x2a6: 'item 678', 0x2a7: 'item 679', 0x2a8: 'item 680', 0x2a9: 'item 681', 0x2aa: 'item bound 682',
        -678: 'item base -678', -1263: 'flag base -1263', -925: 'flag -925', -888: 'flag -888',
        0x2135: 'motion 8501', 0x521a: 'voice 21910042 (low half)',
        0x65ac: 'picture 26028 (OQ face_r)', 0x65cf: 'picture 26063 (OQ face)', 0x6549: 'picture 25929 (OQ name)',
        0x6529: 'picture 25897 (OQ icon)', 0x660e: 'OQ face layout 0x660E', 0x40: 'handle >= 64 (OQ owner-33 icon)'}
ARITH_SIGNED = ('addiu', 'slti', 'sltiu')
# Allow-list (PHASE2-START decision 9): generic "first package owner" bounds that P2.3/P2.4 code keeps on purpose.
# (image, VA, exact word) -> reason. Listed as ALLOWED, not counted as owner-specific hits.
ALLOW = {
    ('EBOOT', 0x088D6254, 0x2C850023): 'generic owner range bound sltiu a1,a0,35 (P2.3 names C1, notes/phase2/P2.3-names.md)',
    ('EBOOT', 0x088D6270, 0x2C840021): 'generic "owner >= 33 reads scenario_names" sltiu a0,a0,33 (P2.3 names C1)',
    ('EBOOT', 0x088D5C7C, 0x34060021): 'vanilla constant: ori a2,zero,0x21 = DLC Aerith\'s owner (clean EBOOT has it at '
                                       '0x088D5C84); spot33_assistdup only moved it 2 words for the "skip if already '
                                       'listed" scan, generic (P2.3, notes/phase2/P2.3-lookups.md §0.7)',
    ('EBOOT', 0x089C1F3C, 0x2D080021): 'generic owner >= 33 bound sltiu t0,t0,33 in XSTB v2 fallback 0 (TRI_DISPATCH '
                                       'without the module: package owners -> Cloud variant-0 controller; P2.4 step 1, '
                                       'notes/phase2/P2.4-tri.md)',
}
LUI_MEAN = {0x014E: 'voice 21910042 (high half)', 0x3FB3: 'EX run x1.40 (high half)'}


def words_of(e):
    va = int(e['va'], 16)
    if 'new' in e:
        return [(va, int(e['new'], 16))]
    b = bytes.fromhex(e['new_bytes'])
    return [(va + i, struct.unpack_from('<I', b, i)[0]) for i in range(0, len(b) - 3, 4)]


def decode(w):
    op = w >> 26
    if op not in OPS:
        return None
    rs, rt, imm = (w >> 21) & 31, (w >> 16) & 31, w & 0xffff
    name = OPS[op]
    simm = imm - 0x10000 if imm & 0x8000 else imm
    key = simm if (name in ARITH_SIGNED and simm < 0) else imm
    return name, REG[rt], REG[rs], imm, key


def scan(pkg, all_imm=None):
    hits, totals, allimm, allowed = [], {}, [], []
    for p in sorted(glob.glob(os.path.join(pkg, 'patches', '*.json'))):
        site = os.path.basename(p)[:-5]
        d = json.load(open(p))
        n = 0
        for e in d['edits']:
            for va, w in words_of(e):
                n += 1
                r = decode(w)
                if not r:
                    continue
                name, rt, rs, imm, key = r
                if site == all_imm:
                    allimm.append('0x%08x %s %s,%s,0x%x' % (va, name, rt, rs, imm))
                m = MEAN.get(key)
                if m is None:
                    continue
                if key in (0x40, 0x7a) and site not in ('oq_slot_code',):
                    continue                     # only meaningful in the OQ code
                if key == 0x7f and name != 'ori':
                    continue
                if key in (0x22, 0x23) and name not in ('slti', 'sltiu', 'ori', 'xori', 'addiu'):
                    continue
                h = dict(site=site, image=e['image'], va='0x%08x' % va, asm='%s %s,%s,0x%x' % (name, rt, rs, imm),
                         meaning=m)
                why = ALLOW.get((e['image'], va, w))
                if why:
                    h['allowed'] = why
                    allowed.append(h)
                    continue
                hits.append(h)
        totals[site] = n
    rows = []
    for p in sorted(glob.glob(os.path.join(pkg, 'rows', '*.json'))):
        d = json.load(open(p))
        rr = d.get('rows', d if isinstance(d, list) else [])
        img = [r for r in rr if str(r.get('ns', d.get('ns', ''))).startswith('img:') or 'img:' in json.dumps(r.get('key', ''))]
        if not img and str(d.get('ns', '')).startswith('img:'):
            img = rr
        if img:
            rows.append(dict(table=os.path.basename(p)[:-5], n=len(img),
                             at=[('0x%08x' % r['key']['at']) if isinstance(r.get('key'), dict) and 'at' in r['key'] else '?' for r in img]))
    scan.allowed = allowed
    return hits, totals, rows, allimm


def disc_scan(disc):
    """-> (xori-0x21 hits, owner/package immediate hits, allowed, changed word count per image)"""
    root = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../..'))
    sys.path.insert(0, os.path.join(root, 'tools/pkg/engine'))
    import isolib
    sites = json.load(open(os.path.join(root, 'tools/pkg/code_sites.json')))['ranges']
    imgs = [('EBOOT', ['PSP_GAME', 'SYSDIR'], b'EBOOT.BIN', 'EBOOT.elf'),
            ('OVL_MENU_APP', ['PSP_GAME', 'USRDIR', 'DATA'], b'OVL_MENU_APP.ELF', 'OVL_MENU_APP.ELF'),
            ('OVL_BATTLE_APP', ['PSP_GAME', 'USRDIR', 'DATA'], b'OVL_BATTLE_APP.ELF', 'OVL_BATTLE_APP.ELF'),
            ('OVL_EXTRA_APP', ['PSP_GAME', 'USRDIR', 'DATA'], b'OVL_EXTRA_APP.ELF', 'OVL_EXTRA_APP.ELF')]
    xo, hits, allowed, changed = [], [], [], {}
    pics = []          # 2026-10-21 (P2.3): picture constants 245 / 246 in changed words (R4 picture remaps), own group

    def site_of(img, va):
        for r in sites:                         # first match = the extractor's rule
            if r[0] == img and int(r[1], 16) <= va < int(r[2], 16):
                return r[3]
        return '?'
    with open(disc, 'rb') as f:
        for img, path, name, clean_name in imgs:
            sec, size = isolib.find_file(f, path, name)
            new = isolib.read_at(f, sec * isolib.SECTOR, size)
            old = open(os.path.join(root, 'dumps/extracted', clean_name), 'rb').read()
            if new[:4] != b'\x7fELF':
                raise SystemExit('%s on %s is not a plain ELF' % (img, disc))
            phoff, = struct.unpack_from('<I', new, 0x1C)
            phnum, = struct.unpack_from('<H', new, 0x2C)
            n = 0
            for k in range(phnum):
                ty, off, va, _, filesz, _, flags, _ = struct.unpack_from('<8I', new, phoff + 32 * k)
                if ty != 1 or not flags & 1:
                    continue
                for o in range(0, filesz - 3, 4):
                    w, = struct.unpack_from('<I', new, off + o)
                    c = struct.unpack_from('<I', old, off + o)[0] if off + o + 4 <= len(old) else None
                    if w == c:
                        continue
                    n += 1
                    a = va + o
                    op, imm = w >> 26, w & 0xFFFF
                    if op == 0x0E and imm == 0x21:
                        xo.append(dict(image=img, va='0x%08x' % a, word='%08x' % w, site=site_of(img, a)))
                    if op == 0x0F and imm in LUI_MEAN:
                        hits.append(dict(site=site_of(img, a), image=img, va='0x%08x' % a,
                                         asm='lui %s,0x%x' % (REG[(w >> 16) & 31], imm), meaning=LUI_MEAN[imm]))
                        continue
                    r = decode(w)
                    if not r:
                        continue
                    nm, rt, rs, imm, key = r
                    m = MEAN.get(key)
                    if key in (0xf5, 0xf6) and nm in ('addiu', 'ori') and rs == 'zero':
                        pics.append(dict(site=site_of(img, a), image=img, va='0x%08x' % a,
                                         asm='%s %s,%s,0x%x' % (nm, rt, rs, imm), meaning=m))
                    if m is None or (key in (0x40, 0x7a, 0x22, 0x23, 0x3f, 0xf5, 0xf6, 0x7f, 0x340)) or \
                            (key in (0x2a6, 0x2a7, 0x2a8, 0x2a9, 0x2aa) and nm not in ('ori', 'addiu', 'sltiu', 'slti')):
                        continue                # (bounds / pictures: too common in vanilla-looking code to judge here)
                    h = dict(site=site_of(img, a), image=img, va='0x%08x' % a, asm='%s %s,%s,0x%x' % (nm, rt, rs, imm),
                             meaning=m)
                    why = ALLOW.get((img, a, w))
                    if why:
                        h['allowed'] = why
                        allowed.append(h)
                    else:
                        hits.append(h)
            changed[img] = n
    disc_scan.pictures = pics
    return xo, hits, allowed, changed


def parse_budget(argv):
    """--budget XORI,OTHER -> (xori, other) or None"""
    if '--budget' not in argv:
        return None
    try:
        x, o = argv[argv.index('--budget') + 1].split(',')
        b = (int(x), int(o))
    except (IndexError, ValueError):
        raise SystemExit('--budget needs XORI,OTHER (two numbers, e.g. --budget 0,0)')
    if min(b) < 0:
        raise SystemExit('--budget values must be >= 0')
    return b


def budget_exit(budget, n_xori, n_other):
    if budget is None:
        return 0
    ok = n_xori <= budget[0] and n_other <= budget[1]
    print('BUDGET: %s (xori-0x21 %d, max %d; other owner/package immediates %d, max %d)' % (
        'PASS' if ok else 'FAIL', n_xori, budget[0], n_other, budget[1]))
    return 0 if ok else 1


if __name__ == '__main__':
    if len(sys.argv) < 2 or any(a in ('-h', '--help') for a in sys.argv[1:]):     # 2026-10-22: was scanned as a dir
        print(__doc__.strip())
        sys.exit(0 if len(sys.argv) >= 2 else 2)
    budget = parse_budget(sys.argv)
    if '--disc' in sys.argv:
        disc = sys.argv[sys.argv.index('--disc') + 1]
        xo, hits, allowed, changed = disc_scan(disc)
        print('disc %s: changed executable words %s' % (os.path.basename(disc), changed))
        print('xori ...,0x21: %d  (%s)' % (len(xo), ', '.join('%s %d' % (i[:5], sum(1 for x in xo if x['image'] == i))
                                                            for i in ('EBOOT', 'OVL_MENU_APP', 'OVL_BATTLE_APP',
                                                                      'OVL_EXTRA_APP'))))
        for x in xo:
            print('    XORI   %-5s %s %s  %s' % (x['image'][:5], x['va'], x['word'], x['site']))
        for h in hits:
            print('    HIT    %-5s %s %-24s %-28s %s' % (h['image'][:5], h['va'], h['asm'], h['meaning'], h['site']))
        for h in allowed:
            print('    ALLOWED %-5s %s %-24s %s' % (h['image'][:5], h['va'], h['asm'], h['allowed']))
        pics = getattr(disc_scan, 'pictures', [])
        for h in pics:
            print('    PICTURE %-5s %s %-24s %-28s %s' % (h['image'][:5], h['va'], h['asm'], h['meaning'], h['site']))
        print('TOTAL xori-0x21 %d, other owner/package immediates %d, allowed %d; package picture constants 245/246 '
              '(li in changed words, separate group) %d' % (len(xo), len(hits), len(allowed), len(pics)))
        if '--json' in sys.argv:
            json.dump(dict(disc=disc, xori=xo, hits=hits, allowed=allowed, changed=changed, pictures=pics),
                      open(sys.argv[sys.argv.index('--json') + 1], 'w'), indent=1)
        sys.exit(budget_exit(budget, len(xo), len(hits)))
    pkg = sys.argv[1]
    out = sys.argv[sys.argv.index('--json') + 1] if '--json' in sys.argv else None
    ai = sys.argv[sys.argv.index('--all-imm') + 1] if '--all-imm' in sys.argv else None
    hits, totals, rows, allimm = scan(pkg, ai)
    by = {}
    for h in hits:
        by.setdefault(h['site'], []).append(h)
    for s in sorted(totals):
        print('%-22s words %4d  hits %d' % (s, totals[s], len(by.get(s, []))))
        for h in by.get(s, []):
            print('    %s %-14s %-24s %s' % (h['image'][:5], h['va'], h['asm'], h['meaning']))
    for h in getattr(scan, 'allowed', []):
        print('ALLOWED %s %s %-24s %s' % (h['image'][:5], h['va'], h['asm'], h['allowed']))
    print('img rows:')
    for r in rows:
        print('   %-20s %d %s' % (r['table'], r['n'], ' '.join(r['at'][:6])))
    kinds = {}
    for h in hits:
        kinds[h['meaning']] = kinds.get(h['meaning'], 0) + 1
    print('TOTAL hits %d in %d sites; code words %d; img row tables %d' % (
        len(hits), len(by), sum(totals.values()), len(rows)))
    print(json.dumps(kinds, sort_keys=True))
    for l in allimm:
        print('ALL', l)
    if out:
        json.dump(dict(hits=hits, allowed=getattr(scan, 'allowed', []), words=totals, img_rows=rows), open(out, 'w'),
                  indent=1)
    nx = sum(1 for h in hits if h['asm'].startswith('xori ') and h['asm'].endswith(',0x21'))
    sys.exit(budget_exit(budget, nx, len(hits) - nx))
