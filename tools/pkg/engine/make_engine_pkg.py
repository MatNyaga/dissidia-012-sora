"""P2.8 step E1 (notes/phase2/P2.8-build.md): freeze the engine as a PACKAGE (packages/engine, kind engine, format 1.1).

  python3 -I tools/pkg/engine/make_engine_pkg.py [--engine-disc ISO] [--clean ISO] [--out DIR] [--no-menu-clock]
                                                 [--no-gate] [--module flags|roster|pool|p3|p31] [--replace] [--dry]

From the clean dump and the tested engine disc (default dumps/ULUS10566-P27-capacity.iso, the P2.7 disc) it takes every
code word that differs, and keeps the ENGINE part only (classes of tools/pkg/p28_plan.py words):
  patches/extra_prx.json    the P0.2 module-loader words (= tools/pkg/engine/patches/extra_prx.json with the old words
                            read from the clean dump, gamewords.py; checked on the disc)
  patches/menu_clock.json   menus at 333 MHz (the Vita menu-lag fix, 5 EBOOT words). ONE switch (Mat Q-P28-M1, default
                            ON): --no-menu-clock leaves the file out, so the engine keeps the game's own clock.
  patches/visibility_gate.json  (P2.9 / E6, default ON; --no-gate leaves it out) the unlock walkers list an owner >= 33
                            only with a registry row of that owner (tools/pkg/engine/patches/p29_gate.py, 34 EBOOT words,
                            old = clean). With the gate the engine PACKAGE version is 2.5.1 (the module stays 2.5.0);
                            without it 2.5.0. The P2.8 package (2.5.0, no gate, 7093ed41...) is kept frozen as
                            packages/engine-2.5.0 (the recipe of dumps/ULUS10566-P28-*.iso).
  patches/engine_base.json  every other engine word (XSTB stub table + hooks + fallbacks, OXT block helper code + names
                            C1/C2 + P2.3 sites, P2.5 SRC1 code + GET_RECORD / OQ has-record, P2.7 grid getter + GRID_CAP,
                            freed ranges back to clean words), old = CLEAN words
  files/iso/PSP_GAME/USRDIR/DATA/MODULE/EXTRA.PRX   engine 2.5.0 = the frozen tools/pkg/engine/extra/flags/ module
                            (P2.9b: --module roster ships the frozen engine 2.6.0 module tools/pkg/engine/extra/roster/
                            instead = E7 roster id; package version 2.6.0, default --out packages/engine-2.6.0, gate
                            required. The engine disc must still carry the 2.5.0 module the code words were tested with;
                            the code words are the same, only EXTRA.PRX differs. Layout C then writes the roster ids.)
                            (P2.14: --module pool ships the frozen engine 2.7.0 module tools/pkg/engine/extra/pool/ =
                            2.6.0 + the bigger menu picture pool, plus patches/picture_pool_splice.json (18 EBOOT words in
                            FUN_088CE968, tools/pkg/engine/patches/p214_pool.py, old = clean); package version 2.7.0,
                            default --out packages/engine-2.7.0 (frozen since 2026-10-23: packages/engine = a copy of it), gate required;
                            notes/phase2/P2.14-picture-pool.md)
  produce eboot_plain       the decrypted EBOOT (no bytes shipped), before every EBOOT patch
  allocations.code_cave     the EBOOT room the engine owns (XSTB/OXT dead function, TRI range, dead jump table)
NOT in the package (the installer generates them for the roster, tools/pkg/rostergen.py): rowgen rows / immediates
incl. the GRD1 block, OXT per-owner tables, SRC1 roster data, panel_tex; EXTRA.REG; EXTRA.IDX. Words of the disc that
lie inside a generator region are left to the generator (a check proves that the empty roster and the Sora roster
both reproduce the disc's value there or a roster value).
Refuses: an existing --out (unless --replace, and never a folder other than packages/engine-like new folders),
owner immediates in the base outside the owner_scan allow-list, a disc word the classes cannot explain, a module whose
sha differs from engine_v2.json, a disc EXTRA.PRX that is not that module. READ-ONLY on every disc.
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKGDIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(PKGDIR))
sys.dont_write_bytecode = True
for _p in (PKGDIR, HERE, os.path.join(HERE, 'patches'), os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import pkgformat as P  # noqa: E402

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
ENGINE_DISC = os.path.join(ROOT, 'dumps/ULUS10566-P27-capacity.iso')
OUT = os.path.join(ROOT, 'packages/engine')
MODULE = os.path.join(HERE, 'extra/flags/extra_v2_flags.prx')
MODULE_JSON = os.path.join(HERE, 'engine_v2.json')
# P2.9b: which frozen module the package ships (--module); the engine disc is always checked against MODULE (2.5.0)
MODULES = {'flags': (MODULE, MODULE_JSON),
           'roster': (os.path.join(HERE, 'extra/roster/extra_v2_roster.prx'),
                      os.path.join(HERE, 'extra/roster/engine_v2_roster.json')),
           'pool': (os.path.join(HERE, 'extra/pool/extra_v2_pool.prx'),
                    os.path.join(HERE, 'extra/pool/engine_v2_pool.json')),
           'p3': (os.path.join(HERE, 'extra/p3/extra_v2_p3.prx'),          # Phase 3 P3.3 (engine 2.8.0, frozen)
                  os.path.join(HERE, 'extra/p3/engine_v2_p3.json')),
           'p31': (os.path.join(HERE, 'extra/p31/extra_v2_p31.prx'),       # Phase 3 P3.4 (engine 2.8.1, frozen)
                   os.path.join(HERE, 'extra/p31/engine_v2_p31.json')),
           'p32': (os.path.join(HERE, 'extra/p32/extra_v2_p32.prx'),       # Phase 3 P3.5 (engine 2.8.2, frozen)
                   os.path.join(HERE, 'extra/p32/engine_v2_p32.json')),
           'p36': (os.path.join(HERE, 'extra/p36/extra_v2_p36.prx'),       # Phase 3 P3.6 / P3.7 / P3.9 (engine 2.8.3, frozen)
                   os.path.join(HERE, 'extra/p36/engine_v2_p36.json')),
           'p37': (os.path.join(HERE, 'extra/p37/extra_v2_p37.prx'),       # Phase 3 P3.9 objentry (engine 2.8.4, frozen)
                   os.path.join(HERE, 'extra/p37/engine_v2_p37.json')),
           'p38': (os.path.join(HERE, 'extra/p38/extra_v2_p38.prx'),       # Phase 3 P3.8 packed save (engine 2.8.5)
                   os.path.join(HERE, 'extra/p38/engine_v2_p38.json')),
           'p39': (os.path.join(HERE, 'extra/p39/extra_v2_p39.prx'),       # Phase 3 P3.7 lists + Battle Tips bank (2.8.6)
                   os.path.join(HERE, 'extra/p39/engine_v2_p39.json')),
           'p40': (os.path.join(HERE, 'extra/p40/extra_v2_p40.prx'),       # S1 stage tables (2.8.7)
                   os.path.join(HERE, 'extra/p40/engine_v2_p40.json')),
           'p41': (os.path.join(HERE, 'extra/p41/extra_v2_p41.prx'),       # Records badge hide + S2 (2.8.8)
                   os.path.join(HERE, 'extra/p41/engine_v2_p41.json')),
           'p42': (os.path.join(HERE, 'extra/p42/extra_v2_p42.prx'),       # S3 stage codes, tips list 80 (2.8.9)
                   os.path.join(HERE, 'extra/p42/engine_v2_p42.json')),
           'p43': (os.path.join(HERE, 'extra/p43/extra_v2_p43.prx'),       # OTP2 directory, stage-code alias (2.8.10)
                   os.path.join(HERE, 'extra/p43/engine_v2_p43.json')),
           'p44': (os.path.join(HERE, 'extra/p44/extra_v2_p44.prx'),       # 2.9.0 candidate (= 2.8.10 code)
                   os.path.join(HERE, 'extra/p44/engine_v2_p44.json'))}
P3_MODULE_LAYOUT = {'p3': '2.8.0', 'p31': '2.8.1', 'p32': '2.8.2', 'p36': '2.8.3', 'p37': '2.8.4', 'p38': '2.8.5', 'p39': '2.8.6', 'p40': '2.8.7', 'p41': '2.8.8', 'p42': '2.8.9', 'p43': '2.8.10', 'p44': '2.9.0'}
OUT_ROSTER = os.path.join(ROOT, 'packages/engine-2.6.0')
OUT_POOL = os.path.join(ROOT, 'packages/engine-2.7.0')     # P2.14
OUT_P3 = os.path.join(ROOT, 'packages/engine-2.8.5')       # Phase 3 layout 2.8.5 (2.8.0-2.8.4 frozen) (not the default engine; 2.8.0 = P3.3,
#                                                            frozen: p33_tables.use('2.8.0') reproduces its patch file)
P3_SITE = 'p3_tables'                                          # P3.3 patch file (only with --module p3)
POOL_SITE = 'picture_pool_splice'                              # P2.14 patch file (only with --module pool)
LOADER_JSON = os.path.join(HERE, 'patches/extra_prx.json')
PRX_PATH = 'PSP_GAME/USRDIR/DATA/MODULE/EXTRA.PRX'
EBOOT = 'PSP_GAME/SYSDIR/EBOOT.BIN'
EBOOT_PLAIN_SHA = '0bc8e779aad2814a3d1bd77346f69ca5e16665845ed053cd0ad44a9cbfaefe6d'
CLEAN_SHA = 'df94177d3e194e82800a574b50b61ee3c7be6caa877c8e82242a41af75d1ab6e'
IMAGES = ('EBOOT', 'OVL_MENU_APP', 'OVL_BATTLE_APP')
ALLOW_IMM = {('EBOOT', 0x088D6270), ('EBOOT', 0x088D5C7C), ('EBOOT', 0x089C1F3C)}   # = owner_scan.ALLOW
# EBOOT room owned by the engine (moved from the Sora manifest; the battle-overlay cave is gone since P2.4 step 3)
CODE_CAVE = [
    {'ids': [[0x089A8B24, 0x089A8F0B]], 'note': 'dead function 0x089a8b14: XSTB header + REG block + OXT block', 'ns': 'EBOOT'},
    {'ids': [[0x089C1C8C, 0x089C250F]], 'note': 'dead controller body (TRI range): stub table, fallbacks, GRD1, SRC1',
     'ns': 'EBOOT'},
    {'ids': [[0x089D1FB4, 0x089D2083]], 'note': 'dead jump table (free, 52 words)', 'ns': 'EBOOT'},
]
MENU_CLOCK_SITE = 'menu_clock'
GATE_SITE = 'visibility_gate'
GATE_VERSION = '2.5.1'          # engine package version with the E6 gate (module unchanged: engine 2.5.0)
FROZEN_OUT = ('engine-2.5.0', 'engine-2.5.1',  # frozen package folders this tool never writes (P2.8 discs were built from them)
              'engine-2.6.0',                # P2.14: the P29-roster recipe (2645ef23...), frozen since the 2.6.0 swap
              'engine-2.7.0',                # 2026-10-23: the P214-pool recipe (6f4dc8a0...); packages/engine = a copy of it
              'engine-2.8.0',                # 2026-10-23 (Phase 3 P3.3): the P33-sora / P33-tables recipe
              'engine-2.8.1',                # 2026-10-23 (Phase 3 P3.4): the P34-owners recipe (ec119fbc...)
              'engine-2.8.2',                # 2026-10-23 (Phase 3 P3.5): the P35-grid recipe (59110772...)
              'engine-2.8.3',                # 2026-10-23 (Phase 3 batch 2): the P36-panel recipe (8ec3dde3...)
              'engine-2.8.4',                # 2026-10-23 (Phase 3 P3.9 objentry): the P37-objentry recipe (a44fdea4...)
              'engine-2.8.5',                # 2026-10-23 (Phase 3 P3.8 packed save): the P38-save recipe (042a8d6c...)
              'engine-2.8.6',                # 2026-10-23 (P3.7 Records / Jukebox, Battle Tips bank): P39-lists (e2227d65...)
              'engine-2.8.7',                # 2026-10-23 (S1 stage tables): the P40-stages recipe (c98019f6...)
              'engine-2.8.8',                # 2026-10-24 (Records rank 33+ hidden, S2 stages): P41-stage (63fddb76...)
              'engine-2.8.9',                # 2026-10-24 (S3 stage codes, Battle Tips 80, OTB_MAX 48): P42c-codes (38a7ee94...)
              'engine-2.8.10',               # 2026-10-24 (OTP2 directory, stage-code alias): P43-otp2 (6883e38a...)
              'engine-2.9.0')                # 2026-10-24 (release CANDIDATE = 2.8.10 words): C1 / C2 / C3 (9b1240dc...)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def code_sites():
    with open(os.path.join(PKGDIR, 'code_sites.json'), encoding='utf-8') as f:
        return [(img, int(lo, 16), int(hi, 16), sid) for img, lo, hi, sid, *_ in json.load(f)['ranges']]


def site_of(sites, img, va):
    hit = [(hi - lo, sid) for i, lo, hi, sid in sites if i == img and lo <= va < hi]
    return min(hit)[1] if hit else None


def registry_sources():
    import registry as REG
    d = os.path.join(ROOT, 'tools/dlc/registry')
    s = REG.load_source(os.path.join(d, 'sora.json'))
    rosters = [[], [s]]
    t = os.path.join(d, 'test34.json')
    if os.path.exists(t):
        rosters.append([s, REG.load_source(t)])
    return s, rosters


def gate_doc(clean_eboot):
    import p29_gate
    return p29_gate.doc(clean_eboot)


def classify(engine_disc, clean_path, menu_clock=True, gate=True):
    """-> dict with the three patch sets + report; raises SystemExit on anything unexplained"""
    import p28_plan as PL
    import rostergen as RG
    C, _ = PL.images(clean_path)
    E, ED = PL.images(engine_disc)
    sora, rosters = registry_sources()
    clean = RG.clean_images(clean_path)
    gens = [RG.generate(r, clean) for r in rosters]
    for g in gens:
        if g.errors:
            raise SystemExit('rostergen errors: %s' % g.errors[:3])
    covered = set()
    for g in gens:
        covered |= set(g.words())
    gs = gens[1]                                   # the Sora roster: what the tested disc carries
    if os.path.join(HERE, 'patches') not in sys.path:
        sys.path.append(os.path.join(HERE, 'patches'))
    import gamewords as GW                         # F9: the game's words come from the clean dump (checked)
    loader_doc = GW.extra_prx_doc(LOADER_JSON, clean_path)
    loader = {(e['image'], int(e['va'], 16)): e for e in loader_doc['edits']}
    sites = code_sites()
    rep = {'diff': 0, 'loader': 0, 'menu_clock': 0, 'base': 0, 'generated': 0, 'generated_value_ok': 0,
           'base_in_region': 0, 'by_site': {}, 'by_image': {}, 'gate_on_disc': 0}
    base, clock, bad = [], [], []
    gdoc = gate_doc(C['EBOOT'])
    gate_w = {('EBOOT', int(e['va'], 16)): e for e in gdoc['edits']}
    for img in IMAGES:
        cb, b0 = C[img]
        eb, _ = E[img]
        if len(cb) != len(eb):
            bad.append('%s: engine disc image %d B, clean %d B (engine discs keep clean sizes)' % (img, len(eb), len(cb)))
            continue
        for o in range(0, len(cb) - 3, 4):
            if cb[o:o + 4] == eb[o:o + 4]:
                continue
            va = o + b0
            k = (img, va)
            cw, dw = struct.unpack_from('<I', cb, o)[0], struct.unpack_from('<I', eb, o)[0]
            rep['diff'] += 1
            if k in loader:
                e = loader[k]
                if int(e['old'], 16) != cw or int(e['new'], 16) != dw:
                    bad.append('loader word %s 0x%08X: patch %s->%s, clean %08x disc %08x' % (img, va, e['old'], e['new'], cw, dw))
                rep['loader'] += 1
                continue
            if k in covered:
                want = struct.unpack_from('<I', gs.work[img], va - RG.RG.IMAGES[img][1])[0]
                if want != dw:
                    bad.append('generated word %s 0x%08X: sora roster %08x, disc %08x' % (img, va, want, dw))
                rep['generated'] += 1
                continue
            sid = site_of(sites, img, va)
            ent = {'image': img, 'va': '0x%08x' % va, 'old': '0x%08x' % cw, 'new': '0x%08x' % dw}
            if sid == MENU_CLOCK_SITE:
                clock.append(ent)
                rep['menu_clock'] += 1
                continue
            if k in gate_w:             # an engine disc built with the gate (e.g. P29-gate): must be the writer's words
                if gate_w[k]['new'] != ent['new']:
                    bad.append('gate word %s 0x%08X: disc %s, p29_gate %s' % (img, va, ent['new'], gate_w[k]['new']))
                rep['gate_on_disc'] += 1
                continue
            op = dw >> 26
            if op in (0x09, 0x0A, 0x0B, 0x0D, 0x0E) and (dw & 0xFFFF) == 0x21 and k not in ALLOW_IMM:
                bad.append('owner immediate 0x21 in the engine base at %s 0x%08X (%08x)' % (img, va, dw))
            base.append(ent)
            rep['base'] += 1
            rep['by_site'][sid or '-'] = rep['by_site'].get(sid or '-', 0) + 1
            rep['by_image'][img] = rep['by_image'].get(img, 0) + 1
    # every generator-covered word that differs from clean in the Sora roster must be on the disc (else the disc is
    # not a Sora-roster engine disc)
    for k in sorted(set(gs.words())):
        img, va = k
        o = va - RG.RG.IMAGES[img][1]
        want = struct.unpack_from('<I', gs.work[img], o)[0]
        if want != struct.unpack_from('<I', E[img][0], o)[0]:
            bad.append('generated word %s 0x%08X: sora roster %08x not on the disc' % (img, va, want))
    missing_loader = [k for k in loader if loader[k]['old'] != loader[k]['new'] and
                      struct.unpack_from('<I', E[k[0]][0], k[1] - E[k[0]][1])[0] != int(loader[k]['new'], 16)]
    if missing_loader:
        bad.append('loader words not on the disc: %d' % len(missing_loader))
    if bad:
        for x in bad[:20]:
            print('REFUSED ' + x)
        raise SystemExit('make_engine_pkg: %d problem(s); nothing written' % len(bad))
    if not menu_clock:
        rep['menu_clock_off'] = len(clock)
    taken = {(e['image'], int(e['va'], 16)) for e in base + clock} | set(loader) | covered
    clash = sorted(k for k in gate_w if k in taken)
    if clash:
        raise SystemExit('make_engine_pkg: gate words clash with other engine words at %s' % [hex(v) for _, v in clash[:5]])
    if rep['gate_on_disc'] and rep['gate_on_disc'] != len(gate_w):
        raise SystemExit('make_engine_pkg: the engine disc has %d of the %d gate words' % (rep['gate_on_disc'], len(gate_w)))
    if rep['gate_on_disc'] and not gate:
        raise SystemExit('make_engine_pkg: --no-gate, but the engine disc carries the gate')
    return {'base': base, 'clock': clock, 'loader': loader_doc, 'rep': rep, 'disc': ED, 'gate': gdoc if gate else None}


def build(a):
    eng = os.path.realpath(a.engine_disc)
    clean = os.path.realpath(a.clean)
    if a.out is None:
        a.out = {'roster': OUT_ROSTER, 'pool': OUT_POOL, 'p3': os.path.join(ROOT, 'packages/engine-2.8.0'),
                 'p31': os.path.join(ROOT, 'packages/engine-2.8.1'), 'p32': os.path.join(ROOT, 'packages/engine-2.8.2'),
                 'p36': os.path.join(ROOT, 'packages/engine-2.8.3'), 'p37': os.path.join(ROOT, 'packages/engine-2.8.4'),
                 'p38': OUT_P3, 'p39': os.path.join(ROOT, 'packages/engine-2.8.6'),
                 'p40': os.path.join(ROOT, 'packages/engine-2.8.7'),
                 'p41': os.path.join(ROOT, 'packages/engine-2.8.8'),
                 'p42': os.path.join(ROOT, 'packages/engine-2.8.9'),
                 'p43': os.path.join(ROOT, 'packages/engine-2.8.10'),
                 'p44': os.path.join(ROOT, 'packages/engine-2.9.0')}.get(a.module, OUT)
    if a.module in ('roster', 'pool', 'p3', 'p31', 'p32', 'p36', 'p37', 'p38', 'p39', 'p40', 'p41', 'p42', 'p43', 'p44') and a.no_gate:
        raise SystemExit('--module %s (engine %s) needs the E6 gate (no --no-gate)' % (
            a.module, {'roster': '2.6.0', 'pool': '2.7.0', 'p3': '2.8.0', 'p31': '2.8.1', 'p32': '2.8.2',
                       'p36': '2.8.3', 'p37': '2.8.4', 'p38': '2.8.5', 'p39': '2.8.6', 'p40': '2.8.7', 'p41': '2.8.8', 'p42': '2.8.9', 'p43': '2.8.10', 'p44': '2.9.0'}[a.module]))
    out = os.path.realpath(a.out)
    if os.path.commonpath([out, os.path.join(ROOT, 'packages')]) != os.path.join(ROOT, 'packages'):
        raise SystemExit('--out must be a folder under packages/')
    if os.path.basename(out).startswith('sora'):
        raise SystemExit('refusing: %s looks like a fighter package folder' % out)
    if os.path.basename(out) in FROZEN_OUT:
        raise SystemExit('refusing: %s is a frozen engine package (the P2.8 discs were built from it)' % out)
    if os.path.lexists(out) and not a.replace:
        raise SystemExit('%s exists (use --replace to rebuild this engine package folder)' % out)
    if os.path.lexists(out) and a.replace:
        man = os.path.join(out, 'manifest.json')
        if not os.path.exists(man) or json.load(open(man, encoding='utf-8')).get('kind') != 'engine':
            raise SystemExit('refusing --replace: %s is not an engine package' % out)
    base_mod = open(MODULE, 'rb').read()
    base_mj = json.load(open(MODULE_JSON, encoding='utf-8'))
    if sha(base_mod) != base_mj['sha256'] or len(base_mod) != base_mj['size']:
        raise SystemExit('frozen module %s != engine_v2.json' % MODULE)
    mpath, mjpath = MODULES[a.module]
    mod = open(mpath, 'rb').read()
    mj = json.load(open(mjpath, encoding='utf-8'))
    if sha(mod) != mj['sha256'] or len(mod) != mj['size']:
        raise SystemExit('frozen module %s != %s' % (mpath, os.path.basename(mjpath)))
    R = classify(eng, clean, not a.no_menu_clock, not a.no_gate)
    D = R['disc']
    pool = p3 = None
    if a.module in P3_MODULE_LAYOUT:    # Phase 3 P3.3 / P3.4: pointer slots + 64-owner code words (old = clean words); the
        import p33_tables              # engine_base words at the same addresses are replaced by them
        p33_tables.use(P3_MODULE_LAYOUT[a.module])
        p3 = p33_tables.doc()
        p3a = {(e['image'], int(e['va'], 16)) for e in p3['edits']}
        dropped = [e for e in R['base'] if (e['image'], int(e['va'], 16)) in p3a]
        R['base'] = [e for e in R['base'] if (e['image'], int(e['va'], 16)) not in p3a]
        R['rep']['p3_replaced_base'] = len(dropped)
        other = {(e['image'], int(e['va'], 16)) for e in R['clock']}
        other |= {(e['image'], int(e['va'], 16)) for e in R['loader']['edits']}
        other |= {(e['image'], int(e['va'], 16)) for e in (R['gate'] or {}).get('edits', [])}
        clash = sorted(va for img, va in p3a if (img, va) in other)
        if clash:
            raise SystemExit('make_engine_pkg: p3_tables words clash with loader / clock / gate words at %s' %
                             [hex(v) for v in clash[:5]])
    if a.module in ('pool', 'p3', 'p31', 'p32', 'p36', 'p37', 'p38', 'p39', 'p40', 'p41', 'p42', 'p43', 'p44'):   # P2.14: the FUN_088CE968 ring splice (old = clean words)
        import p214_pool
        pool = p214_pool.doc(p214_pool.clean_eboot(clean))
        taken = {(e['image'], int(e['va'], 16)) for e in R['base'] + R['clock']}
        taken |= {(e['image'], int(e['va'], 16)) for e in R['loader']['edits']}
        taken |= {(e['image'], int(e['va'], 16)) for e in (R['gate'] or {}).get('edits', [])}
        if p3:
            taken |= {(e['image'], int(e['va'], 16)) for e in p3['edits']}
        clash = sorted(va for img, va in ((e['image'], int(e['va'], 16)) for e in pool['edits']) if (img, va) in taken)
        if clash:
            raise SystemExit('make_engine_pkg: picture_pool words clash with other engine words at %s' %
                             [hex(v) for v in clash[:5]])
    on = D.file_bytes(PRX_PATH) if PRX_PATH in D.files else None
    if on != base_mod:
        raise SystemExit('EXTRA.PRX on %s is not the frozen engine %s module' % (os.path.basename(eng),
                                                                                 base_mj['version']))
    if a.module != 'flags':
        print('module: shipping the frozen engine %s module %s (%s...) instead of %s (engine disc carries %s)' % (
            mj['version'], os.path.relpath(mpath, ROOT), mj['sha256'][:16], base_mj['version'], base_mj['version']))
    rep = R['rep']
    print('engine disc %s: %d words differ from clean = loader %d + menu_clock %d + base %d + generated %d' % (
        os.path.basename(eng), rep['diff'], rep['loader'], rep['menu_clock'], rep['base'], rep['generated']))
    print('base by image %s' % rep['by_image'])
    print('base by code_sites id %s' % dict(sorted(rep['by_site'].items())))
    if a.no_menu_clock:
        print('menu_clock: OFF (--no-menu-clock): patches/menu_clock.json left out (%d words stay clean)' % len(R['clock']))
    if R['gate']:
        print('visibility_gate: ON (%d words, p29_gate.py%s); engine package version %s' % (
            len(R['gate']['edits']), ', already on the engine disc' if rep['gate_on_disc'] else '',
            mj['version'] if a.module != 'flags' else GATE_VERSION))
    else:
        print('visibility_gate: OFF (--no-gate); engine package version %s' % mj['version'])
    if pool:
        print('picture_pool: ON (%d words, p214_pool.py; engine 2.7.0 module adds the extra picture objects)' %
              len(pool['edits']))
    if p3:
        print('p3_tables: ON (%d words, p33_tables.py; %d engine_base words replaced; engine 2.8.0 module publishes '
              'the 64-owner table copies)' % (len(p3['edits']), rep['p3_replaced_base']))
    if a.dry:
        print('--dry: nothing written')
        return 0
    eng_sha = isolib_sha(eng)
    tmp = out + '.tmp'
    if os.path.lexists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(os.path.join(tmp, 'patches'))
    os.makedirs(os.path.join(tmp, 'files/iso', os.path.dirname(PRX_PATH)))
    with open(os.path.join(tmp, 'files/iso', PRX_PATH), 'wb') as f:
        f.write(mod)
    note = ('frozen from %s (sha %s) minus the clean dump by tools/pkg/engine/make_engine_pkg.py; old = clean words'
            % (os.path.basename(eng), eng_sha[:16]))
    docs = {
        'engine_base': {'format_version': '1.1', 'site': 'engine_base', 'set': 'engine', 'layouts': ['C'], 'note': note,
                        'edits': sorted(R['base'], key=lambda e: (e['image'], int(e['va'], 16)))},
        'extra_prx': {'format_version': '1.1', 'site': 'extra_prx', 'set': 'engine', 'layouts': ['C'],
                      'note': R['loader']['note'],
                      'edits': sorted([e for e in R['loader']['edits'] if e['old'] != e['new']],
                                      key=lambda e: (e['image'], int(e['va'], 16)))},
    }
    if R['gate']:
        docs['visibility_gate'] = R['gate']
    if pool:
        docs[POOL_SITE] = pool
    if p3:
        docs[P3_SITE] = p3
    if not a.no_menu_clock:
        docs['menu_clock'] = {'format_version': '1.1', 'site': 'menu_clock', 'set': 'engine', 'layouts': ['C'],
                              'note': 'menus at 333/333/166 MHz (Vita menu-lag fix; Mat Q-P28-M1 switch: remove this file '
                                      '= make_engine_pkg.py --no-menu-clock)',
                              'edits': sorted(R['clock'], key=lambda e: int(e['va'], 16))}
    for k, d in docs.items():
        with open(os.path.join(tmp, 'patches', k + '.json'), 'wb') as f:
            f.write(P.canon_bytes(d))
    man = {
        'format': P.FORMAT, 'format_version': '1.1', 'id': 'engine',
        'version': (P3_MODULE_LAYOUT.get(a.module) or mj['version']) if a.module != 'flags' else
                   GATE_VERSION if R['gate'] else mj['version'],
        'kind': 'engine',
        'display_names': {'EN': 'Fighter engine'}, 'distribution': 'never-publish-raw',
        'base': {'serial': 'ULUS10566', 'clean_iso_sha256': CLEAN_SHA}, 'requires': [], 'layouts': ['C'],
        'allocations': {'code_cave': CODE_CAVE},
        'files': [
            {'action': 'replace', 'origin': 'derived', 'path': EBOOT, 'produce': 'eboot_plain', 'sha256': EBOOT_PLAIN_SHA,
             'size': 4640948, 'table': 'eboot_plain', 'target': 'iso',
             'note': 'decrypted clean EBOOT (tools/pspdecrypt); every EBOOT patch applies after this transform'},
            {'action': 'add', 'origin': 'own', 'path': PRX_PATH, 'sha256': sha(mod), 'size': len(mod), 'table': 'extra_prx',
             'target': 'iso', 'note': 'engine %s module (tools/pkg/engine/extra/%s/, abi_hash %s)' % (
                 mj['version'], a.module, mj['stub_table']['abi_hash'])},
        ],
        'rows': [], 'patches': sorted(docs), 'features': {},
        'provenance': {'clean_iso_sha256': CLEAN_SHA, 'reference_iso_sha256': eng_sha,
                       'tool': 'tools/pkg/engine/make_engine_pkg.py',
                       'tool_sha256': sha(open(os.path.abspath(__file__), 'rb').read())},
        'notes': ('Engine package (format 1.1, layout C; notes/phase2/P2.8-build.md). No owner, no registry row. The '
                  'installer adds the roster-generated words (tools/pkg/rostergen.py), EXTRA.REG and EXTRA.IDX. '
                  'menu_clock %s (Q-P28-M1).' % ('ON' if not a.no_menu_clock else 'OFF') +
                  (' Visibility gate ON (E6, patches/visibility_gate.json; engine package %s, module %s; notes/phase2/'
                   'P2.9-build.md).' % (GATE_VERSION, mj['version']) if R['gate'] and a.module == 'flags' else '') +
                  (' Visibility gate ON (E6) + roster id (E7): module %s (tools/pkg/engine/extra/%s/) compares the '
                   'EXTRA.REG and EXTRA.IDX roster ids the layout-C installer writes (notes/phase2/P2.9b-roster.md).'
                   % (mj['version'], a.module) if a.module != 'flags' else '') +
                  (' Bigger menu picture pool (P2.14, patches/picture_pool_splice.json): the module adds 256 picture objects '
                   'to the menu manager ring (notes/phase2/P2.14-picture-pool.md).' if pool else '') +
                  (' Engine tables for 64 owners (Phase 3 P3.3, patches/p3_tables.json): pointer slots with vanilla '
                   'defaults (EBOOT OTP1 0x089C2028), the module publishes 64-row copies from the EXTRA.REG owner-tables '
                   'section (notes/phase3/P3.3-tables64.md).' if p3 else '')),
    }
    with open(os.path.join(tmp, 'manifest.json'), 'wb') as f:
        f.write(P.canon_bytes(man))
    P.seal(tmp)
    if os.path.lexists(out):
        shutil.rmtree(out)
    os.rename(tmp, out)
    man = json.load(open(os.path.join(out, 'manifest.json'), encoding='utf-8'))
    print('wrote %s: %d + %d + %d + %d + %d + %d edits (base, loader, menu_clock, gate, picture_pool, p3_tables), '
          'version %s, package_sha256 %s' % (
              os.path.relpath(out, ROOT), len(docs['engine_base']['edits']), len(docs['extra_prx']['edits']),
              len(docs.get('menu_clock', {}).get('edits', [])), len(docs.get('visibility_gate', {}).get('edits', [])),
              len(docs.get(POOL_SITE, {}).get('edits', [])), len(docs.get(P3_SITE, {}).get('edits', [])),
              man['version'], man['package_sha256']))
    return 0


KNOWN_SHA = {'ULUS10566-P27-capacity.iso': '387b0a7e90dbb2c131fdf3dc14c0c47a82ae98cd37bd27a531cc1ea81311fb40'}


def isolib_sha(path):
    """sha256 of the reference disc for provenance. The finished, read-only (chmod 444) P2 discs have a recorded sha
    (notes/phase2/P2.7-capacity.md); hashing 1.8 GB on a loaded disk takes long, so a recorded read-only disc is not
    re-hashed (pass --hash to force it)."""
    import isolib
    k = os.path.basename(path)
    if k in KNOWN_SHA and not os.access(path, os.W_OK) and '--hash' not in sys.argv:
        return KNOWN_SHA[k]
    return isolib.sha256_file(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--engine-disc', default=ENGINE_DISC)
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--out', default=None, help='default packages/engine (packages/engine-2.6.0 with --module roster, '
                    'packages/engine-2.7.0 with --module pool)')
    ap.add_argument('--no-menu-clock', action='store_true')
    ap.add_argument('--no-gate', action='store_true', help='leave the E6 visibility gate out (engine package 2.5.0)')
    ap.add_argument('--module', default='flags', choices=sorted(MODULES),
                    help='frozen EXTRA.PRX to ship: flags (2.5.0, default), roster (2.6.0, E7 roster id), pool '
                    '(2.7.0, E7 + the P2.14 picture pool), p3 (2.8.0 = 2.7.0 + the Phase 3 64-owner tables; frozen '
                    'packages/engine-2.8.0) or p31 (2.8.1 = + unlock table + chrp buffer, default --out '
                    'packages/engine-2.8.1)')
    ap.add_argument('--replace', action='store_true')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--hash', action='store_true', help='re-hash the engine disc for provenance')
    sys.exit(build(ap.parse_args()))


if __name__ == '__main__':
    main()
