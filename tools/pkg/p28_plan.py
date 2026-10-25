"""P2.8 dry run: what a GENERIC install of "engine + Sora package" would write (notes/phase2/P2.8-sora-package.md).
READ-ONLY: opens discs 'rb', never writes a disc, a package or a shared file. Writes only the --json file you name.

  python3 -I tools/pkg/p28_plan.py words    [--engine-disc ISO] [--json OUT]
      Every code word that differs between the clean dump and the tested engine disc (default since 2026-10-22
      dumps/ULUS10566-P27-capacity.iso = oracle + P2.4 stubs + P2.3 names/lookups + P2.5 save records + P2.7 capacity
      + engine 2.5.0 + Sora EXTRA.REG; older discs P23-flags / P25-saves still classify), split into
        LOADER     the P0.2 module-loader words (tools/pkg/engine/patches/extra_prx.json)
        ROWGEN / OXT / SRC1 / PANEL_TEX  installer words (tools/pkg/rostergen.py = p27_words' logic: rowgen incl. the
                   GRD1 block, OXT tables, SRC1 roster data, panel_tex) where the roster's value differs from the
                   EMPTY roster's; covered words where both agree are engine base (and checked against the disc);
                   GRD1 / SRC1 count only where the disc carries their magic
        SORA_LEFT  owner-33 transitional code still on the disc: save_record_hooks only before P2.5 (no SRC1 block),
                   title_call never since P2.7 (rowgen generates it)
        ENGINE     everything else = the engine base (roster-independent); ENGINE_R4 = engine words whose bytes come
                   ONLY from Sora's R4 transitional patches today (the engine writers assume an oracle base)
      Every class except ENGINE is PREDICTED from its generator and compared with the disc (must all match).
  python3 -I tools/pkg/p28_plan.py package  [--pkg DIR] [--engine-disc ISO]
      Fate of every patch file and rows table of the package (retire / generated / keep) + merge-gap class (G1..G5).
  python3 -I tools/pkg/p28_plan.py plan     [--pkg DIR] [--engine-disc ISO]
      The generic install, step by step, with counts (engine base, package rows/files, roster-wide generated tables,
      EXTRA.REG / EXTRA.IDX), and the EXTRA.REG the disc carries vs registry.py build of the package's source.
  python3 -I tools/pkg/p28_plan.py leftovers
      Sora-specific constants / names still in the installer, engine tools and registry tools (file:line, where to).
  python3 -I tools/pkg/p28_plan.py selftest
      Synthetic cases (no disc).
Exit: 0 = consistent / PASS, 1 = a prediction or check failed, 2 = usage.
"""
import hashlib
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, os.path.join(HERE, 'engine'), os.path.join(HERE, 'engine', 'patches'), os.path.join(ROOT, 'tools/scripts'),
          os.path.join(ROOT, 'tools/dlc')):
    sys.path.insert(0, p)
sys.dont_write_bytecode = True

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
ORACLE = os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso')
ENGINE_DISC = os.path.join(ROOT, 'dumps/ULUS10566-P27-capacity.iso')
PKG = os.path.join(ROOT, 'packages/sora-R4')
REG_SRC = os.path.join(ROOT, 'tools/dlc/registry/sora.json')
LOADER_JSON = os.path.join(HERE, 'engine/patches/extra_prx.json')
IMAGES = ('EBOOT', 'OVL_MENU_APP', 'OVL_BATTLE_APP')
# Characters-panel atlas words (code_sites char_panel_sprites "part N texture"): hi half = texture id, row.panel_tex order
PANEL_TEX_SITES = (('OVL_MENU_APP', 0x08AEB1FC, 0), ('OVL_MENU_APP', 0x08B1B6C8, 1), ('OVL_MENU_APP', 0x08A2360C, 2))
SORA_LEFT_PATCHES = ('save_record_hooks', 'title_call')         # P2.5 / P2.7 owners
ALLOW_IMM = {('EBOOT', 0x088D6270), ('EBOOT', 0x088D5C7C), ('EBOOT', 0x089C1F3C)}   # = owner_scan.ALLOW (imm 0x21)
IMM_OPS = {0x09: 'addiu', 0x0A: 'slti', 0x0B: 'sltiu', 0x0D: 'ori', 0x0E: 'xori'}


# ---------------------------------------------------------------- pure helpers (selftest covers them)
def classify(diff, loader, preds, r4):
    """diff {(img, va): (clean_w, disc_w)}; loader set; preds {cls: {(img, va): expected}} (in priority order);
    r4 {(img, va): word}. -> ({key: cls}, [mismatches (key, cls, expected, got)])"""
    out, bad = {}, []
    for k, (cw, dw) in diff.items():
        if k in loader:
            out[k] = 'LOADER'
            continue
        for cls, pm in preds.items():
            if k in pm:
                out[k] = cls
                if pm[k] != dw:
                    bad.append((k, cls, pm[k], dw))
                break
        else:
            out[k] = 'ENGINE_R4' if r4.get(k) == dw else 'ENGINE'
    for cls, pm in preds.items():                  # a predicted change the disc does not have
        for k, w in pm.items():
            if k not in diff and k not in out:
                bad.append((k, cls, w, None))
    return out, bad


def owner_imms(words):
    """[(img, va, word)] -> I-type instructions with immediate 0x21 (owner 33)"""
    hits = []
    for img, va, w in words:
        op = w >> 26
        if op in IMM_OPS and (w & 0xFFFF) == 0x21:
            hits.append((img, va, w, IMM_OPS[op]))
    return hits


def merge_class(ns, op, at, raw, codec_kind):
    """merge-gap class of one package row (PACKAGE-FORMAT §7/§15 + notes/phase2/P2.8-sora-package.md §4)"""
    if ns.startswith('img:'):
        return 'G5'                                 # data in a code image: rowgen generates it roster-wide
    if at == 'layout':
        return 'G4'                                 # layout pin: single-editor only
    if codec_kind == 'pak' and op == 'add' and not raw:
        return 'G3'                                 # size-0 filler entry: derived
    if codec_kind == 'bytes':
        return 'G1'                                 # byte offsets incl. counts / offset tables
    if codec_kind in ('grid', 'grid-sec') and op == 'add':
        return 'G2'                                 # final-index add
    return 'OK'


LEFTOVER_RULES = [
    # (file regex, line regex, destination)
    (r'tools/dlc/registry\.py$', r"GRANDFATHERED = \{'sora'\}",
     'registry source: declare reused vanilla ids/flags per package (allocations role reused_rows, flags reuse_vanilla); '
     'validator checks the declaration, not the package name'),
    (r'tools/pkg/rowgen\.py$', r"== 33 for p in pkgs",
     'owner_tables.json assist_drop_words spec: vanilla_assist_owner 33 (a vanilla fact = data, not code)'),
    (r'tools/pkg/engine/patches/p23_lookups\.py$', r"or \['sora'\]",
     'installer passes the roster (all packages\' registry sources); no default roster'),
    (r'tools/pkg/engine/patches/p23_lookups\.py$', r"tools/dlc/registry/%s\.json",
     'read registry sources from the packages (manifest "registry"), not tools/dlc/registry/<name>.json'),
    (r'tools/pkg/rowgen\.py$', r"REGDIR = ",
     'rowgen.registry_path: also accept a package dir (manifest "registry"); keep REGDIR only for tests'),
    (r'tools/pkg/extract\.py$', r"OWNER, KEY = 33, 'sev120'",
     'extractor arguments --owner/--key (authoring tool; only used to make a package from a reference build)'),
    (r'tools/pkg/extract\.py$', r"'id': 'sora'",
     'extractor argument --id / display names from the registry source'),
    (r'tools/pkg/extract\.py$', r"sora-extract-report",
     'report name from --id'),
    (r'tools/pkg/install\.py$', r"extra', 'extra\.prx'",
     'load the engine from the engine PACKAGE (packages/engine: EXTRA.PRX v2 + base patch set), not v1 from tools/pkg/engine'),
    (r'tools/pkg/make_release\.py$', r"Sora|sorapatch",
     'release text / names from a release profile (roster -> title, file name, README) (P2.11); app binary name later'),
    (r'tools/pkg/engine/install_engine\.py$', r"Sora build",
     'message text only (no behaviour)'),
    (r'tools/pkg/engine/p24_stubs\.py$', r"IS_SORA_EX",
     'comment / label only (R4 routine name)'),
    (r'tools/pkg/engine/patches/p23_lookups\.py$', r"Sora reuses sev120",
     'label text only; KEY_POOL content is roster-generated'),
    (r'tools/pkg/engine/find_status\.py$', r"owner - 33|33 \+ i",
     'generic first package owner (REG_FIRST) - fine'),
    (r'tools/pkg/rowgen\.py$', r"python3 -I tools/pkg/rowgen\.py",
     'usage text: example roster (fine); the installer passes package dirs'),
    (r'tools/pkg/rowgen\.py$|tools/dlc/registry\.py$', r"sora|flag_ranges\(|rr ==|unsorted",
     'selftest fixture (fine: tests use the real Sora source on purpose)'),
    (r'tools/pkg/engine/patches/p23_(lookups|names)\.py$', r"R4|Sora|owner 33\.\.34|f == 0x21|--registry default|addiu t3,zero,245",
     'R4 history / scanner text in docstrings + comments, or the R4 "before" guard words (fine; the guard becomes '
     '"clean or R4 or new" when the engine package is extracted, step E1)'),
    (r'tools/pkg/engine/p24_stubs\.py$', r"sltiu t0,t0,0x21",
     'generic owner >= 33 bound in fallback 0 (allow-listed in owner_scan.ALLOW)'),
    (r'tools/dlc/registry\.py$', r"\('name_index', 63\)",
     'first package value per space = vanilla max + 1 (vanilla facts): move to owner_tables.json spaces (data)'),
    (r'tools/pkg/extract\.py$', r".",
     'extractor (authoring only, never in the install path): Sora-era table rules / notes; parameterise with '
     '--owner/--key/--id'),
    (r'tools/pkg/make_release\.py$', r".",
     'release branding (title, README, file name, app binary): release profile from the roster (P2.11)'),
]
LEFTOVER_FILES = ['tools/pkg/install.py', 'tools/pkg/pkgapply.py', 'tools/pkg/containers.py', 'tools/pkg/validate.py',
                  'tools/pkg/pkgformat.py', 'tools/pkg/make_release.py', 'tools/pkg/rowgen.py', 'tools/pkg/extract.py',
                  'tools/pkg/equiv.py', 'tools/pkg/engine/install_engine.py', 'tools/pkg/engine/p24_stubs.py',
                  'tools/pkg/engine/patches/p23_lookups.py', 'tools/pkg/engine/patches/p23_names.py',
                  'tools/pkg/engine/xidx.py', 'tools/pkg/engine/find_status.py', 'tools/dlc/registry.py']
LEFTOVER_RX = re.compile(r"extra', 'extra\.prx|sora|sev120|owner ?33|\b0x21\b|\b67[89]\b|\b68[01]\b|\b219[01]00\b|21910042|\b245\b|\b925\b",
                         re.I)


def leftover_scan(files, read):
    """-> [(file, line no, text, destination or None)]; skips comment-only lines and test/selftest blocks' asserts"""
    out = []
    for f in files:
        try:
            lines = read(f)
        except OSError:
            continue
        for i, ln in enumerate(lines, 1):
            s = ln.strip()
            if not LEFTOVER_RX.search(s) or s.startswith('#'):
                continue
            dest = None
            for frx, lrx, d in LEFTOVER_RULES:
                if re.search(frx, f) and re.search(lrx, ln):
                    dest = d
                    break
            out.append((f, i, s[:150], dest))
    return out


# ---------------------------------------------------------------- disc work
def _opt(a, name, default):
    return a[a.index(name) + 1] if name in a else default


def images(path):
    import equiv
    import pkgapply
    D = equiv.Disc(path)
    out = {}
    for img in IMAGES:
        p, base = pkgapply.IMAGES[img]
        b = D.file_bytes(p)
        if img == 'EBOOT' and b[:4] != b'\x7fELF':
            b = pkgapply.produce('eboot_plain', D, p)
        out[img] = (b, base)
    return out, D


def word_at(imgs, img, va):
    b, base = imgs[img]
    o = va - base
    return struct.unpack_from('<I', b, o)[0] if 0 <= o and o + 4 <= len(b) else None


def roster_sources(pkg_dir):
    """registry sources of the roster: the package's own registry.json if it has one (P2.8 format), else today's
    tools/dlc/registry/<id>.json"""
    import registry as REG
    own = os.path.join(pkg_dir, 'registry.json')
    if os.path.exists(own):
        return [REG.load_source(own)]
    man = json.load(open(os.path.join(pkg_dir, 'manifest.json'), encoding='utf-8'))
    return [REG.load_source(os.path.join(ROOT, 'tools/dlc/registry/%s.json' % man['id']))]


def predictions(clean_imgs, pkgs, pkg_dir, disc_imgs=None):
    """2026-10-22 (P2.8 build): the installer-word classes come from tools/pkg/rostergen.py (= p27_words' logic:
    rowgen incl. the GRD1 block + OXT tables + SRC1 roster data + panel_tex) for the roster vs the EMPTY roster.
    A word where roster and empty roster differ is generated (class ROWGEN / OXT / SRC1 / PANEL_TEX, predicted);
    a covered word where both agree is engine base and returned in base_pred (the disc must hold that value).
    Blocks (GRD1, SRC1) count only where the disc carries their magic (pre-P2.7 / pre-P2.5 discs).
    SORA_LEFT = the package's transitional patch words outside every generator and not retired: save_record_hooks
    retires once the disc has the SRC1 block (P2.5), title_call is generated by rowgen (P2.7)."""
    import rostergen
    clean = rostergen.clean_images(CLEAN)
    gs = rostergen.generate(pkgs, clean)
    g0 = rostergen.generate([], clean)
    for e in gs.errors + g0.errors:
        print('ROSTERGEN ERROR %s' % e)
    ws, w0 = gs.words(), g0.words()

    def word(res, k):
        img, va = k
        return struct.unpack_from('<I', res.work[img], va - rostergen.RG.IMAGES[img][1])[0]
    absent = []
    for img, lo, hi, magic in gs.blocks:
        if disc_imgs is not None:
            b, base = disc_imgs[img]
            if b[lo - base:lo - base + len(magic)] != magic:
                absent.append((img, lo, hi))
    preds = {'ROWGEN': {}, 'OXT': {}, 'SRC1': {}, 'PANEL_TEX': {}}
    base_pred = {}
    for k in sorted(set(ws) | set(w0)):
        if any(k[0] == i and lo <= k[1] < hi for i, lo, hi in absent):
            continue
        kind = (ws.get(k) or w0.get(k))[0]
        vs, v0 = word(gs, k), word(g0, k)
        if vs != v0 and vs != word_at(clean_imgs, *k):
            preds[kind][k] = vs
        else:
            base_pred[k] = vs
    covered = set(ws) | set(w0)
    has_src1 = not any(i == 'EBOOT' and lo == __import__('p25_saves').P25_LO for i, lo, hi in absent) if disc_imgs else True
    ps = {}
    for s in SORA_LEFT_PATCHES:
        if s == 'save_record_hooks' and has_src1:
            continue                                # P2.5: generic save records (p25_saves engine words + SRC1 data)
        f = os.path.join(pkg_dir, 'patches', s + '.json')
        if not os.path.exists(f):
            continue
        for e in json.load(open(f, encoding='utf-8'))['edits']:
            k = (e['image'], int(e['va'], 16))
            if 'new' in e and k not in covered:
                ps[k] = int(e['new'], 16)
    preds['SORA_LEFT'] = ps
    return preds, base_pred


def cmd_words(a):
    eng = _opt(a, '--engine-disc', ENGINE_DISC)
    pkg_dir = _opt(a, '--pkg', PKG)
    C, _ = images(CLEAN)
    E, ED = images(eng)
    R, _ = images(ORACLE)
    pkgs = roster_sources(pkg_dir)
    preds, base_pred = predictions(C, pkgs, pkg_dir, E)
    if os.path.join(HERE, 'engine/patches') not in sys.path:
        sys.path.append(os.path.join(HERE, 'engine/patches'))
    import gamewords as GW                         # F9: the old words come from the clean dump (checked)
    loader = {(e['image'], int(e['va'], 16)) for e in GW.extra_prx_doc(LOADER_JSON)['edits'] if e['old'] != e['new']}
    diff, r4 = {}, {}
    for img in IMAGES:
        cb, base = C[img]
        eb, _ = E[img]
        if len(eb) != len(cb):
            print('NOTE %s: engine disc image %d B, clean %d B (sizes must match: engine discs keep clean sizes)' % (
                img, len(eb), len(cb)))
        for o in range(0, min(len(cb), len(eb)) - 3, 4):
            if cb[o:o + 4] != eb[o:o + 4]:
                k = (img, o + base)
                diff[k] = (struct.unpack_from('<I', cb, o)[0], struct.unpack_from('<I', eb, o)[0])
                w = word_at(R, img, o + base)
                if w is not None:
                    r4[k] = w
    cls, bad = classify(diff, loader, preds, r4)
    for k, w in base_pred.items():                 # generator-covered engine-base words: disc must hold the value
        dw = diff[k][1] if k in diff else word_at(C, *k)
        if dw != w:
            bad.append((k, 'BASE_GEN', w, dw))
    import collections
    sites = json.load(open(os.path.join(HERE, 'code_sites.json')))['ranges']

    def site(img, va):
        hit = [(int(h, 16) - int(lo, 16), i) for (im, lo, h, i, *_r) in sites if im == img and int(lo, 16) <= va < int(h, 16)]
        return min(hit)[1] if hit else ('extra_prx (loader)' if (img, va) in loader else '-')
    by = collections.Counter(cls.values())
    print('engine disc %s: %d code words differ from the clean dump' % (os.path.basename(eng), len(diff)))
    for c in ('LOADER', 'ENGINE', 'ENGINE_R4', 'ROWGEN', 'OXT', 'SRC1', 'PANEL_TEX', 'SORA_LEFT'):
        per = collections.Counter(k[0][:5] for k, v in cls.items() if v == c)
        print('  %-10s %4d  %s' % (c, by.get(c, 0), dict(per)))
    r4s = collections.Counter(site(*k) for k, v in cls.items() if v == 'ENGINE_R4')
    print('ENGINE_R4 by code_sites id (generic words that today exist only in Sora\'s R4 patches): %s' % dict(r4s))
    es = collections.Counter(site(*k) for k, v in cls.items() if v == 'ENGINE')
    print('ENGINE by code_sites id: %s' % dict(es))
    ls = collections.Counter(site(*k) for k, v in cls.items() if v == 'SORA_LEFT')
    print('SORA_LEFT by code_sites id: %s' % dict(ls))
    nb = sum(1 for k in base_pred if k in diff)
    print('engine base words inside generator regions (roster value = empty-roster value != clean): %d' % nb)
    imms = owner_imms([(k[0], k[1], diff[k][1]) for k, v in cls.items() if v in ('ENGINE', 'ENGINE_R4', 'LOADER')])
    left = [h for h in imms if (h[0], h[1]) not in ALLOW_IMM]
    for h in imms:
        print('  imm 0x21 in engine base: %s 0x%08X %08x %s %s' % (h[0], h[1], h[2], h[3],
                                                                 'ALLOWED' if (h[0], h[1]) in ALLOW_IMM else 'NOT ALLOWED'))
    for k, c, want, got in bad[:20]:
        print('MISMATCH %s %s 0x%08X: predicted %s, disc %s' % (c, k[0], k[1], '%08x' % want if want is not None else '-',
                                                               '%08x' % got if got is not None else 'unchanged'))
    ok = not bad and not left
    print('words: %d predicted words all match: %s; owner-33 immediates in the engine base outside the allow-list: %d -> %s'
          % (sum(len(p) for p in preds.values()), 'yes' if not bad else 'NO (%d)' % len(bad), len(left),
             'PASS' if ok else 'FAIL'))
    out = _opt(a, '--json', None)
    if out:
        rows = [{'image': k[0], 'va': '0x%08x' % k[1], 'clean': '0x%08x' % diff[k][0], 'new': '0x%08x' % diff[k][1],
                 'class': cls[k], 'site': site(*k)} for k in sorted(diff, key=lambda k: (IMAGES.index(k[0]), k[1]))]
        with open(out, 'w', encoding='utf-8') as f:
            json.dump({'engine_disc': os.path.basename(eng), 'words': rows}, f, indent=1)
        print('wrote %s' % out)
    return 0 if ok else 1, cls, diff


def cmd_package(a):
    import containers as K
    pkg_dir = _opt(a, '--pkg', PKG)
    rc, cls, diff = cmd_words(a + ['--quiet'])
    man = json.load(open(os.path.join(pkg_dir, 'manifest.json'), encoding='utf-8'))
    print('\nPATCH FILES (%d): fate on the engine disc (word classes of each edit)' % len(man['patches']))
    import collections
    tot = collections.Counter()
    for s in man['patches']:
        doc = json.load(open(os.path.join(pkg_dir, 'patches', s + '.json'), encoding='utf-8'))
        c = collections.Counter()
        for e in doc['edits']:
            k = (e['image'], int(e['va'], 16))
            if 'new' not in e:
                c['GONE(append)'] += 1
            elif k not in diff:
                c['CLEAN'] += 1
            else:
                c[cls[k]] += 1
        fate = ('KEEP (transitional: %s)' % s if c.get('SORA_LEFT') else
                'GENERATED (rowgen imm) + engine' if c.get('ROWGEN') and set(c) - {'ROWGEN'} else
                'GENERATED (rowgen imm)' if c.get('ROWGEN') else
                'ROSTER DATA (panel_tex) + engine' if c.get('PANEL_TEX') else
                'RETIRE (engine base)')
        tot[fate.split(' ')[0]] += 1
        print('  %-22s %-36s %s' % (s, fate, dict(c)))
    print('  -> %s' % dict(tot))
    print('\nROWS TABLES (%d): merge-gap class per row (G1 bytes offsets/counts, G2 grid final-index add, G3 pak filler, '
          'G4 layout pin, G5 img: data = rowgen, OK composable)' % len(man['rows']))
    gt = collections.Counter()
    for t in man['rows']:
        doc = json.load(open(os.path.join(pkg_dir, 'rows', t + '.json'), encoding='utf-8'))
        c = collections.Counter()
        for r in doc['rows']:
            spec = K.leaf_codec(r['ns'])
            kind = spec[0] if spec else ('pak' if r['ns'].startswith('pkg:menu/') and '!' not in r['ns'] else 'container')
            c[merge_class(r['ns'], r['op'], r['key']['at'], r.get('raw', ''), kind)] += 1
        gt.update(c)
        print('  %-20s %s' % (t, dict(c)))
    print('  -> rows by class %s' % dict(gt))
    return rc


def cmd_plan(a):
    import isolib
    import registry as REG
    pkg_dir = _opt(a, '--pkg', PKG)
    eng = _opt(a, '--engine-disc', ENGINE_DISC)
    rc, cls, diff = cmd_words(a)
    import collections
    by = collections.Counter(cls.values())
    man = json.load(open(os.path.join(pkg_dir, 'manifest.json'), encoding='utf-8'))
    srcs = roster_sources(pkg_dir)
    reg = REG.build(srcs)
    import equiv
    D = equiv.Disc(eng)
    on = D.file_bytes('PSP_GAME/USRDIR/DATA/EXTRA.REG') if 'PSP_GAME/USRDIR/DATA/EXTRA.REG' in D.files else None
    prx = D.file_bytes('PSP_GAME/USRDIR/DATA/MODULE/EXTRA.PRX') if 'PSP_GAME/USRDIR/DATA/MODULE/EXTRA.PRX' in D.files else None
    eng_json = json.load(open(os.path.join(HERE, 'engine/engine_v2.json')))
    files_pkg = [f for f in man['files'] if f['target'] == 'package']
    files_iso = [f for f in man['files'] if f['target'] == 'iso' and not f.get('produce')]
    img_rows = sum(1 for t in man['rows'] for r in json.load(open(os.path.join(pkg_dir, 'rows', t + '.json')))['rows']
                   if r['ns'].startswith('img:'))
    print('\nGENERIC INSTALL (layout C), clean dump -> new ISO; nothing below names an owner:')
    print(' 1 check CLEAN sha256; OUT must not exist; packages in requires/install_after order (engine first), ids sorted')
    print(' 2 produce: eboot_plain (engine package; today listed in the Sora manifest)')
    print(' 3 engine base patch set: %d LOADER + %d ENGINE + %d ENGINE_R4 words (roster-independent; old = clean words;'
          ' incl. the words inside generator regions, which the engine package leaves to the generator)'
          % (by['LOADER'], by['ENGINE'], by['ENGINE_R4']))
    print(' 4 package transitional patches still needed: %d SORA_LEFT words (%s) until P2.5 / P2.7 land'
          % (by['SORA_LEFT'], ', '.join(SORA_LEFT_PATCHES)))
    print(' 5 roster-wide generated code-image data: %d ROWGEN + %d OXT + %d PANEL_TEX words from the registry sources'
          ' (package img: rows = %d, NOT applied: generated instead)' % (by['ROWGEN'], by['OXT'], by['PANEL_TEX'], img_rows))
    print(' 6 container rows of all packages per node through the codecs (identity keys; counts/offsets/fillers derived)')
    print(' 7 whole files: %d PACKAGE files + %d ISO files (BGM)' % (len(files_pkg), len(files_iso)))
    print(' 8 EXTRA.REG = registry.py build(roster): %d B sha %s; on the engine disc: %s' % (
        len(reg), hashlib.sha256(reg).hexdigest()[:16],
        ('%d B sha %s -> %s' % (len(on), hashlib.sha256(on).hexdigest()[:16], 'SAME' if on == reg else 'DIFFERENT'))
        if on is not None else 'none'))
    print(' 9 EXTRA.PRX v2 (%s, %s B) on the engine disc: %s; EXTRA.IDX = every changed/added PACKAGE file of the roster '
          '(override bit = hash in the clean PACKAGE_INFO)' % (eng_json.get('version'), eng_json.get('size'),
                                                            ('sha %s' % hashlib.sha256(prx).hexdigest()[:16] +
                                                             (' = engine_v2.json' if hashlib.sha256(prx).hexdigest() ==
                                                              eng_json.get('sha256') else ' != engine_v2.json'))
                                                            if prx else 'none'))
    print('10 directory records, PVD, self-check (every produced file read back), rename .part -> OUT')
    same = on == reg
    if not same:
        print('NOTE: the EXTRA.REG on the engine disc is not what registry.py builds from the source today')
    return rc if same else 1


def cmd_leftovers(a):
    def read(f):
        with open(os.path.join(ROOT, f), encoding='utf-8', errors='replace') as fh:
            return fh.read().splitlines()
    hits = leftover_scan(LEFTOVER_FILES, read)
    # tests / selftests use Sora on purpose
    import collections
    known = [h for h in hits if h[3]]
    unk = [h for h in hits if not h[3]]
    for f, i, s, d in known:
        print('KNOWN  %s:%d  %s\n         -> %s' % (f, i, s, d))
    for f, i, s, d in unk:
        print('REVIEW %s:%d  %s' % (f, i, s))
    print('leftovers: %d hits in %d files (%d with a destination, %d to review); per file %s' % (
        len(hits), len({h[0] for h in hits}), len(known), len(unk), dict(collections.Counter(h[0] for h in hits))))
    return 0


def selftest():
    ok = []

    def case(name, cond):
        ok.append(bool(cond))
        print('case %-60s %s' % (name, 'OK' if cond else 'WRONG'))
    diff = {('EBOOT', 0x100): (1, 2), ('EBOOT', 0x104): (1, 3), ('EBOOT', 0x108): (5, 6), ('OVL_MENU_APP', 0x10): (0, 7),
            ('EBOOT', 0x10C): (0, 9)}
    preds = {'ROWGEN': {('EBOOT', 0x104): 3}, 'OXT': {('EBOOT', 0x108): 6}, 'SORA_LEFT': {('OVL_MENU_APP', 0x10): 7}}
    c, bad = classify(diff, {('EBOOT', 0x10C)}, preds, {('EBOOT', 0x100): 2})
    case('classify: loader / predicted / ENGINE_R4', c == {('EBOOT', 0x100): 'ENGINE_R4', ('EBOOT', 0x104): 'ROWGEN',
                                                         ('EBOOT', 0x108): 'OXT', ('OVL_MENU_APP', 0x10): 'SORA_LEFT',
                                                         ('EBOOT', 0x10C): 'LOADER'} and not bad)
    c, bad = classify(diff, set(), {'ROWGEN': {('EBOOT', 0x104): 4, ('EBOOT', 0x200): 1}}, {})
    case('classify: wrong prediction + predicted-but-unchanged reported', len(bad) == 2 and c[('EBOOT', 0x100)] == 'ENGINE')
    h = owner_imms([('EBOOT', 0, 0x38420021), ('EBOOT', 4, 0x2C840021), ('EBOOT', 8, 0x24020022), ('EBOOT', 12, 0x00000021)])
    case('owner_imms: xori + sltiu 0x21 found, 0x22 / R-type ignored', [x[3] for x in h] == ['xori', 'sltiu'])
    case('merge_class: G1..G5 + OK', [merge_class('img:EBOOT', 'replace', 1, 'aa', None),
                                      merge_class('pkg:a.bin', 'replace', 'layout', 'aa', 'pak'),
                                      merge_class('pkg:menu/x.bin', 'add', 5, '', 'pak'),
                                      merge_class('pkg:x!acab', 'replace', 8, '22', 'bytes'),
                                      merge_class('pkg:x!ablt', 'add', 621, 'aa', 'grid'),
                                      merge_class('pkg:x!chrp', 'replace', 33, 'aa', 'grid')] ==
         ['G5', 'G4', 'G3', 'G1', 'G2', 'OK'])
    src = {'tools/dlc/registry.py': ["GRANDFATHERED = {'sora'}", '# sora in a comment', 'x = 1'],
           'tools/pkg/new.py': ['if o == 0x21: pass']}
    hits = leftover_scan(list(src), lambda f: src[f])
    case('leftover_scan: rule hit + unknown hit, comments skipped', len(hits) == 2 and hits[0][3] and hits[1][3] is None)
    print('selftest: %s (%d cases)' % ('PASS' if all(ok) else 'FAIL', len(ok)))
    return 0 if all(ok) else 1


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    cmd = a[0]
    if cmd == 'selftest':
        sys.exit(selftest())
    if cmd == 'words':
        sys.exit(cmd_words(a)[0])
    if cmd == 'package':
        sys.exit(cmd_package(a))
    if cmd == 'plan':
        sys.exit(cmd_plan(a))
    if cmd == 'leftovers':
        sys.exit(cmd_leftovers(a))
    sys.exit(__doc__)


if __name__ == '__main__':
    main()
