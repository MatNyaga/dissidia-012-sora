"""P2.8 (notes/phase2/P2.8-build.md): the installer-computed code-image words of a ROSTER, in memory, from the clean
images. One function used by the layout-C installer (tools/pkg/install.py --layout C), by the engine-package maker
(tools/pkg/engine/make_engine_pkg.py) and by tools/pkg/p28_plan.py words. READ-ONLY (never writes a disc or a file).

It is the logic of tools/pkg/engine/patches/p27_words.py (the P2.7 generic writer) without the disc: three
generators, all driven by the registry sources of the roster only (no owner number, key or fighter name here):
  ROWGEN     rowgen.generate(roster): every table row / installer immediate of EBOOT / OVL_MENU_APP / OVL_BATTLE_APP
             (regions) + the moved QB / select-grid row table (the EBOOT "GRD1" block: header + rows)
  OXT        p23_lookups.tables(roster): the per-owner tables of the OXT block (not its helper code = engine base)
  SRC1       p25_saves.record_data(roster): REC_CAP / REC_MARK / REC_FLAGS of the P2.5 save-record block header
  PANEL_TEX  Characters-panel atlas texture ids (registry row.panel_tex) in the high half of 3 menu words
  P3         (engine >= 2.8.0 only, generate(..., p3=True); Phase 3 P3.3, notes/phase3/P3.3-tables64.md) the EBOOT
             OQ_LIST + REC_MARK64 / REC_FLAGS64 (tools/pkg/engine/patches/p33_tables.py roster_blocks) and .otab = the
             EXTRA.REG owner-tables section built from the installed images (p33_tables.otab_bytes); the rows of an
             owner past a moved table's last row go there instead of being refused
generate(roster) -> Result: .work {image: bytes} (clean + every write), .cover {image: {byte address: kind}},
.limits (known-limit refusals, P2.7 KNOWN_LIMITS) and .errors (any other refusal / a clash between generators).
The empty roster (engine-only disc) is valid: vanilla columns, GRD1 = the 33 vanilla rows, ablt cap floor.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
for _p in (os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc'), os.path.join(HERE, 'engine'),
           os.path.join(HERE, 'engine', 'patches'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import rowgen as RG       # noqa: E402

IMAGES = ('EBOOT', 'OVL_MENU_APP', 'OVL_BATTLE_APP')
# Characters-panel atlas words (code_sites char_panel_sprites "part N texture"): hi half = texture id, row.panel_tex order
PANEL_TEX_SITES = (('OVL_MENU_APP', 0x08AEB1FC, 0), ('OVL_MENU_APP', 0x08B1B6C8, 1), ('OVL_MENU_APP', 0x08A2360C, 2))
KNOWN_LIMITS = {          # = p27_words.KNOWN_LIMITS (accepted for the test fighter, Mat Q-M1; P2.7 note §3)
    'records_icons': 'Records list (B#7)',
    'select_panel_list': 'Characters panel (B#8 / #9)',
    'ex_mode_page': 'EX Mode page (B#21)',
}
_CLEAN_CACHE = {}


def clean_images(path=None):
    """rowgen.DiscImages of the clean dump (plain EBOOT), cached per path"""
    path = os.path.realpath(path or RG.CLEAN_DEFAULT)
    if path not in _CLEAN_CACHE:
        _CLEAN_CACHE[path] = RG.DiscImages(path, need_clean=True)
    return _CLEAN_CACHE[path]


def _bind_lookups(clean):
    """p23_lookups / p25_saves read clean values from dumps/extracted/*.ELF by default: give them the clean disc's
    images instead (same bytes when the extracted files are the clean ones; checked)"""
    import p23_lookups as L
    import p23_names as N
    for im, name, seg in (('E', 'EBOOT', N.EBOOT_SEG), ('M', 'OVL_MENU_APP', N.MENU_SEG)):
        foff, base = seg
        if foff - base != -RG.IMAGES[name][1]:          # both conventions: file offset = va - image base
            raise RuntimeError('address conventions of p23_names and rowgen differ for %s' % name)
        L._CLEAN[im] = (bytes(clean.img[name]), seg)
    return L


class Result:
    def __init__(self, clean):
        self.clean = clean
        self.work = {k: bytearray(clean.img[k]) for k in IMAGES}
        self.cover = {k: {} for k in IMAGES}
        self.limits, self.errors, self.notes = [], [], []
        self.blocks = []          # (img, lo, hi, magic bytes): whole installer-written blocks (GRD1, SRC1)
        self.rows = []            # container rows rowgen generates for the roster (grwp: grid add, key at = final index)
        self.otab = None          # P3.3 (p3=True): the EXTRA.REG owner-tables section

    def put(self, kind, img, va, data, label):
        base = RG.IMAGES[img][1]
        o = va - base
        if o < 0 or o + len(data) > len(self.work[img]):
            self.errors.append('%s %s 0x%08X: outside the image' % (label, img, va))
            return
        cov = self.cover[img]
        for i, b in enumerate(data):
            a = va + i
            if a in cov and self.work[img][o + i] != b:
                self.errors.append('%s %s 0x%08X: clashes with %s (byte %02x vs %02x)' % (
                    label, img, a, cov[a], self.work[img][o + i], b))
                return
        self.work[img][o:o + len(data)] = data
        for i in range(len(data)):
            cov.setdefault(va + i, kind)

    def words(self):
        """{(img, va): (kind, word)} for every word with at least one generator-covered byte"""
        out = {}
        for img in IMAGES:
            base = RG.IMAGES[img][1]
            w = self.work[img]
            for a, kind in self.cover[img].items():
                va = a & ~3
                if (img, va) not in out:
                    out[(img, va)] = (kind, struct.unpack_from('<I', w, va - base)[0])
        return out


def _moved_tids():
    import p33_tables as P33
    return {s[5][1] for s in P33.SLOTS if s[5][0] in ('rowgen', 'unlock', 'listrow')}


def generate(pkgs, clean=None, p3=False, stages=()):
    """pkgs: registry.load_source dicts (any order; sorted by owner here) -> Result. p3 = the roster's engine package
    version when it is >= 2.8.0 (P3.3: 64-owner tables; True = the latest layout)"""
    import p25_saves as S25
    clean = clean or clean_images()
    L = _bind_lookups(clean)
    pkgs = sorted(pkgs, key=lambda p: p['row']['owner'])
    R = Result(clean)
    if p3:                    # P3.3 / P3.4: the EBOOT layout of the roster's engine package (version string; True = latest)
        import p33_tables as P33
        P33.use(p3 if isinstance(p3, str) else P33.LATEST)
    moved = _moved_tids() if p3 else set()
    grid = bool(p3) and P33.GRID_ON           # P3.5 (engine 2.8.2): grid page 2
    skip = []
    rg_pkgs = pkgs
    if grid:                  # owners >= 35 take no page-1 grid row (Mat M3: page 2 = the GRID record); the menu block and
        # the builder's bound word are engine words; the row bounds are written below (all rows)
        rg_pkgs = [dict(p, install=dict(p['install'], qb_row=None)) if p['row']['owner'] >= 35 else p for p in pkgs]
        skip = P33.engine_owned() + [('OVL_MENU_APP', va, va + 4) for va in P33.ROW_BOUNDS]
    # ROWGEN
    g = RG.generate(rg_pkgs, clean)
    for tid, o, why in g.refusals():
        if tid in moved and ('no row for owner' in why or 'no free row for owner' in why):   # P3.3 / P3.4: the
            # row goes into the owner-tables section
            continue
        if p3 and tid == 'key_pool' and isinstance(o, int) and o >= 35:   # P3.4: an owner >= 35's key lives in the
            continue                                                       # section's strings record (moved tables)
        if p3 and tid == 'qb_grid_rows' and isinstance(o, int) and o >= 35:
            if not grid:
                R.limits.append('%s owner %s: %s -- Phase 3: grid page 2 (P3.5)' % (tid, o, why))
            continue
        if p3 and P33.PANEL_ON and tid == 'select_panel_list' and isinstance(o, int) and o >= 34:
            continue                                  # P3.6 (engine 2.8.3): the Characters panel page 2
        if p3 and P33.LAYOUTS[P33.LAYOUT].get('records') and tid == 'records_icons' and isinstance(o, int) and o >= 34:
            continue                                  # P3.7 (engine 2.8.6): the Records list holds 64; icons = RECI
        if tid in KNOWN_LIMITS:
            R.limits.append('%s owner %s: %s -- known limit: %s' % (tid, o, why, KNOWN_LIMITS[tid]))
        else:
            R.errors.append('rowgen refused %s owner %s: %s' % (tid, o, why))
    g0 = RG.generate([], clean) if pkgs else g
    for tid in g.order:
        T = g.tables[tid]
        if T['chunks']:
            R.rows.extend(dict(r, _table=tid) for r in T['pkg_rows'])
            R.notes.append('%s: container rows (%s): the container step, not code-image words' % (tid, ', '.join(T['chunks'])))
            continue
        regs = list(T['regions']) + list(g0.tables.get(tid, {}).get('regions', []))
        for img, lo, hi in sorted(set(regs)):
            base = RG.IMAGES[img][1]
            for a, b in _minus(lo, hi, [(l_, h_) for i_, l_, h_ in skip if i_ == img]):
                R.put('ROWGEN', img, a, bytes(g.work[img][a - base:b - base]), 'rowgen %s' % tid)
        for b in T['blocks']:
            R.put('ROWGEN', b['image'], b['va'], b['data'], 'rowgen %s block' % tid)
            R.blocks.append((b['image'], b['va'], b['va'] + len(b['data']), bytes(b['magic'])))
    # OXT per-owner tables (the helper code in the block is engine base); P3.3: owners >= 36 / Museum records >= 36
    # live only in the owner-tables section (the EBOOT OXT keeps its 36 rows = the module-missing default)
    oxt_pkgs = pkgs
    if p3:
        oxt_pkgs = [dict(p, row=dict(p['row'], museum_record=p['row']['museum_record']
                                     if p['row']['museum_record'] < 36 else 0)) for p in pkgs if p['row']['owner'] < 36]
    for lab, step, va, data in L.tables(oxt_pkgs):
        if lab.startswith('code '):
            continue
        R.put('OXT', 'EBOOT', va, data, 'OXT %s' % lab)
    # SRC1 roster data (header + REC_MARK + REC_FLAGS; PKG_REC code = engine base)
    cap, mark, flags, _ = S25.record_data([p for p in pkgs if p['row']['owner'] <= S25.OWNER_MAX] if p3 else pkgs)
    if p3 and P33.LAYOUTS[P33.LAYOUT].get('save_v2'):  # P3.8 (engine 2.8.5): the friend-card cap = the card that holds
        import registry as REG                        # the lowest packed byte (registry.r2_card), below which no
        rc = [REG.r2_card(p['row']['owner']) for p in pkgs   # card is live (found by the strict save run)
              if 'RECORD_SLOT' in p['row']['features'] and p['row']['owner'] > S25.OWNER_MAX]
        cap = min([cap] + rc)
    src1 = S25.block_bytes(cap, mark, flags)[:S25.PKG_REC - S25.P25_LO]
    if p3 and P33.REC_FLAGS64 >= S25.P25_LO:  # 2.8.4 (P3.9): REC_FLAGS64 lives in the old u8[36] arrays: header only
        src1 = src1[:8]
    R.put('SRC1', 'EBOOT', S25.P25_LO, src1, 'SRC1 data')
    R.blocks.append(('EBOOT', S25.P25_LO, S25.PKG_REC, struct.pack('<I', S25.P25_MAGIC)))
    # PANEL_TEX
    for p in pkgs:
        tex = p['row'].get('panel_tex')
        if tex and any(tex):
            for img, va, i in PANEL_TEX_SITES:
                base = RG.IMAGES[img][1]
                cw = struct.unpack_from('<I', clean.img[img], va - base)[0]
                R.put('PANEL_TEX', img, va, struct.pack('<I', (tex[i] << 16) | (cw & 0xFFFF)), 'panel_tex %s' % p['package'])
    if p3:                    # P3.3 (engine 2.8.0): EBOOT roster data + the owner-tables section
        import p33_tables as P33
        for va, data in P33.roster_blocks(pkgs):
            R.put('P3', 'EBOOT', va, data, 'p33 roster data 0x%08X' % va)
        if grid:              # P3.5: the hook table's page-1 bound + the row bounds (all rows)
            for img, va, data in P33.grid_roster(pkgs, {k: bytes(v) for k, v in R.work.items()}):
                R.put('P3', img, va, data, 'p35 grid data 0x%08X' % va)
        for img, va, data in P33.records_roster(pkgs):   # P3.7 (engine 2.8.6): REC_LIST
            R.put('P3', img, va, data, 'p37 Records list 0x%08X' % va)
        if stages and 'QBUNLOCK' not in P33.SLOT:
            R.errors.append('stage packages need engine >= 2.8.7 (the stage slots)')
        try:
            R.otab = P33.otab_bytes(pkgs, {k: bytes(v) for k, v in R.work.items()}, stages)
        except ValueError as ex:                        # too many records for the engine's module (clean refusal)
            R.errors.append(str(ex))
    return R


def _minus(lo, hi, cuts):
    """[lo, hi) minus the ranges in cuts -> list of [a, b) pieces"""
    out = [(lo, hi)]
    for cl, ch in cuts:
        nxt = []
        for a, b in out:
            if ch <= a or cl >= b:
                nxt.append((a, b))
                continue
            if a < cl:
                nxt.append((a, cl))
            if ch < b:
                nxt.append((ch, b))
        out = nxt
    return out


def selftest():
    """needs the clean dump (read only): empty roster vs sora roster basics"""
    import registry as REG
    ok = []

    def case(name, cond):
        ok.append(bool(cond))
        print('case %-62s %s' % (name, 'OK' if cond else 'WRONG'))
    clean = clean_images()
    r0 = generate([], clean)
    case('empty roster: no errors', not r0.errors)
    w0 = r0.words()
    ablt = [k for k, v in w0.items() if v[0] == 'ROWGEN' and k == ('EBOOT', 0x088B1CF0)]
    case('empty roster covers the ablt cap word', bool(ablt))
    s = REG.load_source(os.path.join(ROOT, 'tools/dlc/registry/sora.json'))
    r1 = generate([s], clean)
    case('sora roster: no errors', not r1.errors)
    w1 = r1.words()
    diff = [k for k in w1 if w1[k][1] != w0.get(k, (None, None))[1]]
    case('sora roster differs from the empty roster in some words', len(diff) > 0)
    try:
        bad = dict(s, row=dict(s['row'], panel_tex=[1, 2, 3]))
        r2 = generate([bad], clean)
        case('panel_tex goes to the 3 atlas words', all(r2.cover['OVL_MENU_APP'].get(va + 2) == 'PANEL_TEX'
                                                         for _, va, _ in PANEL_TEX_SITES))
    except Exception as ex:      # noqa: BLE001
        case('panel_tex goes to the 3 atlas words (%s)' % ex, False)
    print('selftest: %s (%d cases)' % ('PASS' if all(ok) else 'FAIL', len(ok)))
    return 0 if all(ok) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['selftest']:
        sys.exit(selftest())
    sys.exit(__doc__)
