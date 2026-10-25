"""P2.7 (notes/phase2/P2.7-capacity.md): ONE generic writer for the installer-computed data in the code images.

Every value comes from the registry sources of the roster, through the generators that already exist; nothing here
knows a fighter, an owner number or a key:
  rowgen  (tools/pkg/rowgen.py + owner_tables.json `rowgen` specs): every table row and installer immediate in
          EBOOT / OVL_MENU_APP / OVL_BATTLE_APP - unlock row (#1), name-key slots + KEY_POOL strings (#11), Opponent
          Info row (#12), scenario names, start preset, Labyrinth face, OQ tables, EX page / select-panel rows (where
          they fit), ablt cap (#5), uicn buffer (#4), Jukebox in-place shift (#6a, from the Jukebox entries), friend-card
          caps, assist drop words, QB / select-grid bounds (#16), title-call tables (#17) and the moved QB / select-grid
          row table = the "GRD1" block (#16, header + rows)
  OXT     (p23_lookups.tables(roster)): the roster columns of the P2.3 per-owner tables
  SRC1    (p25_saves.record_data(roster)): REC_CAP / REC_MARK / REC_FLAGS of the P2.5 save-record block
For the Sora-only roster every word equals the P2.5 disc (the oracle's values) except the new GRD1 block.

  python3 -I tools/pkg/engine/patches/p27_words.py DISC [--registry NAME ...] [--from NAME ...] [--dry] [--rollback]
  python3 -I tools/pkg/engine/patches/p27_words.py --plan [--registry NAME ...]      what would be written (no disc)
  --registry default: sora.  --from NAME: an extra roster the disc may already carry (default: sora = the oracle's
  rows; the clean words are always accepted).  --rollback: the Sora-only words and the GRD1 block back to the clean
  dead-function bytes (p27_grid.py --rollback must run first: the menu getter must not point at the block any more).
Container rows (grwp in main.bin) are not code-image words: reported, written by the installer's container step.
Refusals of the known-limit tables (Mat Q-M1 / P2.7 note) are reported; any other refusal stops the write.
Guards as p23_lookups.py (protected discs, hard links, read-only, open in another process); every region is checked
against (target | an accepted roster's bytes | the clean bytes) before the first write; read-back after fsync.
"""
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
import p23_names as N     # noqa: E402  (ISO helpers)
import p23_lookups as L   # noqa: E402  (OXT tables)
import p25_saves as S25   # noqa: E402  (SRC1 data)
import rowgen as RG       # noqa: E402

PROTECTED = S25.PROTECTED + ['ULUS10566-P25-saves.iso']
BATTLE_PATH = ('PSP_GAME', 'USRDIR', 'DATA', 'OVL_BATTLE_APP.ELF')
SHORT = {'EBOOT': 'E', 'OVL_MENU_APP': 'M', 'OVL_BATTLE_APP': 'B'}
GRD_TABLE = 'qb_grid_rows'
# tables whose refusal for a package is an accepted known limit (P2.9 PASS with known limits, Mat Q-M1 2026-10-20);
# a real second fighter needs them (notes/phase2/P2.7-capacity.md §3)
KNOWN_LIMITS = {
    'records_icons': 'Records list (B#7; the icon itself is the OXT REC_ICON column since P2.3, this table is unread)',
    'select_panel_list': 'Characters panel (B#8 / #9: 31 layout cells)',
    'ex_mode_page': 'EX Mode page (B#21: row 33 is other data)',
}


def load(iso):
    img = N.load(iso)
    with open(iso, 'rb') as f:
        img['B'] = N.Image(f, BATTLE_PATH, N.MENU_SEG, 'OVL_BATTLE_APP')
    return img


def guard_disc(path):
    N.PROTECTED[:] = PROTECTED
    N.PROTECTED_GLOBS[:] = S25.PROTECTED_GLOBS
    return N.guard_disc(path)


def runs(addrs):
    """sorted addresses -> [(lo, hi)] contiguous byte runs"""
    out = []
    for a in sorted(addrs):
        if out and out[-1][1] == a:
            out[-1][1] += 1
        else:
            out.append([a, a + 1])
    return [tuple(x) for x in out]


class Plan:
    def __init__(self, names, from_names, rollback):
        self.clean = RG.DiscImages(RG.CLEAN_DEFAULT, need_clean=True)
        self.names = ['sora'] if rollback else names
        self.pkgs = RG.load_registries(self.names)
        self.g = RG.generate(self.pkgs, self.clean)
        self.refs = [(r, RG.load_registries(r)) for r in [['sora']] + [[x] if isinstance(x, str) else x
                                                                       for x in from_names]]
        self.ref_g = [(r, RG.generate(p, self.clean)) for r, p in self.refs]
        self.rollback = rollback
        self.items = []          # (kind, label, short image, va, want bytes, [accepted before bytes])
        self.notes, self.limits, self.errors = [], [], []
        self._rowgen()
        self._oxt()
        self._src1()

    def _rowgen(self):
        g = self.g
        for tid, o, why in g.refusals():
            if tid in KNOWN_LIMITS:
                self.limits.append('%s owner %s: %s -- known limit: %s' % (tid, o, why, KNOWN_LIMITS[tid]))
            else:
                self.errors.append('rowgen refused %s owner %s: %s' % (tid, o, why))
        for tid in g.order:
            T = g.tables[tid]
            if T['chunks']:
                self.notes.append('%s: container rows (%s) are the installer\'s container step, not code-image words'
                                  % (tid, ', '.join(T['chunks'])))
                continue
            addrs = {}
            for gg in [g] + [x for _, x in self.ref_g]:
                for img, lo, hi in gg.tables.get(tid, {}).get('regions', []):
                    addrs.setdefault(img, set()).update(range(lo, hi))
            for img, aset in addrs.items():
                base = RG.IMAGES[img][1]
                for lo, hi in runs(aset):
                    want = bytes(g.work[img][lo - base:hi - base])
                    alts = [bytes(x.work[img][lo - base:hi - base]) for _, x in self.ref_g]
                    alts.append(bytes(self.clean.img[img][lo - base:hi - base]))
                    if img == 'EBOOT' and L.OXT_LO <= lo and hi <= L.OXT_HI:     # e.g. KEY_POOL: OXT engine bytes
                        alts += [self.oxt_block(p)[lo - L.OXT_LO:hi - L.OXT_LO] for _, p in self.refs]
                    self.items.append(('rowgen', '%s %s' % (T['step'], tid), SHORT[img], lo, want, alts))
            for k, b in enumerate(T['blocks']):
                base = RG.IMAGES[b['image']][1]
                cl = bytes(self.clean.img[b['image']][b['va'] - base:b['va'] - base + len(b['data'])])
                alts = [x.tables[tid]['blocks'][k]['data'] for _, x in self.ref_g] + [cl]
                want = cl if self.rollback else b['data']
                self.items.append(('block', '%s %s block (%s)' % (T['step'], b['magic'].decode(), b['note']),
                                   SHORT[b['image']], b['va'], want, alts))

    def oxt_block(self, pkgs):
        """the OXT block as p23_lookups writes it for a roster (clean dead-function bytes + its tables)"""
        base = RG.IMAGES['EBOOT'][1]
        blk = bytearray(self.clean.img['EBOOT'][L.OXT_LO - base:L.OXT_HI - base])
        for _, _, va, data in L.tables(pkgs):
            blk[va - L.OXT_LO:va - L.OXT_LO + len(data)] = data
        return bytes(blk)

    def _oxt(self):
        def tabs(pkgs):
            return {va: (lab, data) for lab, step, va, data in L.tables(pkgs) if not lab.startswith('code ')}
        mine = tabs(self.pkgs)
        others = [tabs(p) for _, p in self.refs]
        for va, (lab, data) in sorted(mine.items()):
            alts = [o[va][1] for o in others]
            if all(a == data for a in alts):
                continue                         # roster-independent part (engine base, written by p23_lookups)
            self.items.append(('oxt', 'OXT %s' % lab, 'E', va, data, alts))

    def _src1(self):
        def data(pkgs):
            cap, mark, flags, _ = S25.record_data(pkgs)
            return S25.block_bytes(cap, mark, flags)[:S25.PKG_REC - S25.P25_LO]
        mine = data(self.pkgs)
        alts = [data(p) for _, p in self.refs]
        if any(a != mine for a in alts):
            self.items.append(('src1', 'SRC1 REC_CAP / REC_MARK / REC_FLAGS', 'E', S25.P25_LO, mine, alts))


def context_errors(img):
    errs = []
    E = img['E']
    if E.words(0x089A8B24, 1) != [0x42545358]:
        errs.append('no XSTB header at 0x089A8B24 (P2.4 layout v2i first)')
    if E.words(L.OXT_LO, 1) != [L.OXT_MAGIC]:
        errs.append('no OXT1 header at 0x%08X (p23_lookups.py first)' % L.OXT_LO)
    if E.words(S25.P25_LO, 1) != [S25.P25_MAGIC]:
        errs.append('no SRC1 header at 0x%08X (p25_saves.py first)' % S25.P25_LO)
    return errs


def grid_pointed(img):
    """True when the menu getter FUN_08a85ecc points at the GRD1 rows (p27_grid.py written)"""
    import p27_grid as G
    return img['M'].words(G.GETTER_VA, 3) == G.getter_words()


def plan_disc(iso, names, from_names, rollback):
    P = Plan(names, from_names, rollback)
    img = load(iso)
    errs = list(P.errors) + context_errors(img)
    if rollback and grid_pointed(img):
        errs.append('the menu getter still points at the GRD1 rows: run p27_grid.py --rollback first')
    out = []
    for kind, lab, im, va, want, alts in P.items:
        d = img[im]
        cur = d.data[d.off(va):d.off(va) + len(want)]
        st = 'already' if cur == want else 'accepted' if cur in alts else None
        if st is None:
            diff = next(i for i in range(len(want)) if cur[i] != want[i])
            errs.append('%s %s 0x%08X: neither the target nor an accepted roster / the clean bytes (first difference '
                        '+0x%x: %02x, want %02x)' % (lab, im, va, diff, cur[diff], want[diff]))
        out.append((kind, lab, im, va, cur, want, st))
    return P, img, out, errs


def write(iso, img, out, dry):
    todo = [x for x in out if x[4] != x[5]]
    if dry or not todo:
        return todo
    with open(iso, 'r+b') as f:
        for kind, lab, im, va, cur, want, st in todo:
            f.seek(img[im].iso_off(va))
            f.write(want)
        f.flush()
        os.fsync(f.fileno())
    img2 = load(iso)
    for kind, lab, im, va, cur, want, st in todo:
        d = img2[im]
        if d.data[d.off(va):d.off(va) + len(want)] != want:
            raise SystemExit('read-back failed at %s 0x%08X' % (im, va))
    return todo


def main():
    a = sys.argv[1:]

    def opt(name):
        return [a[i + 1] for i, x in enumerate(a) if x == name]
    regs = opt('--registry') or ['sora']
    froms = opt('--from')
    vals = set(regs) | set(froms)
    rollback, dry = '--rollback' in a, '--dry' in a
    if '--plan' in a:
        P = Plan(regs, froms, rollback)
        for kind, lab, im, va, want, alts in P.items:
            same = alts[0] == want
            print('  %-6s %-62s %s 0x%08X %4d B %s' % (kind, lab[:62], im, va, len(want),
                                                     '= sora roster' if same else 'roster-specific'))
        for x in P.limits:
            print('  LIMIT', x)
        for x in P.errors:
            print('  ERROR', x)
        for x in P.notes:
            print('  note', x)
        print('plan: %d items, %d known limits, %d errors (roster %s)' % (len(P.items), len(P.limits), len(P.errors),
                                                                         ', '.join(P.names)))
        return 1 if P.errors else 0
    args = [x for x in a if not x.startswith('--') and x not in vals]
    if len(args) != 1:
        raise SystemExit(__doc__)
    iso = guard_disc(args[0]) if not dry else os.path.realpath(args[0])
    P, img, out, errs = plan_disc(iso, regs, froms, rollback)
    for x in P.limits:
        print('  LIMIT', x)
    for x in P.notes:
        print('  note', x)
    for e in errs:
        print('ERROR', e)
    if errs:
        raise SystemExit('refused before any write (%d errors)' % len(errs))
    todo = write(iso, img, out, dry)
    for kind, lab, im, va, cur, want, st in out:
        if cur != want or '--verbose' in a:
            print('  %-6s %-62s %s 0x%08X %s' % (kind, lab[:62], im, va, 'already' if cur == want else
                                                 ('would write' if dry else 'written') + ' (was %s)' % st))
    print('%s: %s (%d of %d items %s; roster %s%s)' % (
        os.path.basename(iso), 'dry run' if dry else 'done', len(todo), len(out), 'to change' if dry else 'changed',
        ', '.join(P.names), '; ROLLBACK' if rollback else '') if todo else
        '%s: already (roster %s, %d items, nothing to do)' % (os.path.basename(iso), ', '.join(P.names), len(out)))


if __name__ == '__main__':
    main()
