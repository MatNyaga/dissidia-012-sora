"""P2.8 step E3 (notes/phase2/P2.8-build.md): the file contents of an install in LAYOUT C, in memory.
Pure / read-only (the clean disc is only read). Used by tools/pkg/install.py --layout C (placement = layout B:
vanilla PACKAGE_INFO untouched, every added / changed PACKAGE file listed in DATA/EXTRA.IDX).

contents(clean_disc, clean_path, pkgs) -> (contents, srcs, report). Order (docs/PACKAGE-FORMAT.md §16, P2.8 §2.4):
  1 exactly one engine package (kind engine); every fighter is format 1.1, layout C, requires the engine
  2 produce eboot_plain (engine package); produce clean_copy (P2.9: a file copied from the clean disc, placed like a
    whole file in step 6)
  3 code images: every package's patches (engine base + loader + menu_clock, fighters' transitional patches), old =
    the clean word (pkgapply.apply_image); img: rows are refused (format 1.1 generates them)
  4 roster words: tools/pkg/rostergen.generate(roster) (rowgen incl. GRD1, OXT tables, SRC1 data, panel_tex): every
    generator byte is written; each one must still hold the clean byte (the engine base leaves those regions to the
    generator) or already the generated value
  5 container rows of all packages + the roster's generated container rows (grwp) through tools/pkg/containers.py
    (P2.9: raw_from / old_from / set are resolved against the clean disc first, containers.resolve_from)
    (format 1.1 codecs: identity keys, counts / offsets / fillers derived; layout pins apply only for a sole editor,
    else the canonical re-encode is used and reported = Mat Q-P28-M2, switch `pins` below)
  6 whole files (PACKAGE + ISO targets; the engine package ships DATA/MODULE/EXTRA.PRX)
  7 DATA/EXTRA.REG = tools/dlc/registry.py build(roster) (no fighter -> no EXTRA.REG: module reg_state -1)
    (P2.9b / E7: with an engine package >= 2.6.0 the file gets the 0x48 header: roster id = registry.roster_id over
    every package's (id, package_sha256) + the stub ABI hash of this disc's XSTB table; report['roster_id'] tells
    tools/pkg/install.py to write the same id into EXTRA.IDX +0x20. Older engine packages: 0x40 header, as before.)
  (Phase 3 P3.3: with an engine package >= 2.8.0 step 4 runs rostergen in p3 mode - EBOOT OQ_LIST + REC_MARK64 /
  REC_FLAGS64 - and EXTRA.REG gets the 0x50 header + the OTB1 owner-tables section, notes/phase3/P3.3-tables64.md.)
The roster = the fighters' registry.json sources (manifest "registry"); nothing here names an owner or a fighter.
"""
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
for _p in (HERE, os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import containers as K  # noqa: E402
import pkgapply  # noqa: E402
from pkghash import pkg_hash  # noqa: E402

REG_PATH = 'PSP_GAME/USRDIR/DATA/EXTRA.REG'
XSTB_VA = 0x089A8B24                    # XSTB v2 header (docs/ENGINE.md): +8 fnptr_base; abi_hash at fnptr_base - 4


def version_tuple(v):
    return tuple(int(x) for x in v.split('.'))


def stub_abi(eboot, base):
    """the stub-table ABI hash the code image carries (XSTB v2), or 0 when there is no XSTB v2 header"""
    o = XSTB_VA - base
    if eboot[o:o + 4] != b'XSTB' or struct.unpack_from('<H', eboot, o + 4)[0] != 2:
        return 0
    fnp = struct.unpack_from('<I', eboot, o + 8)[0]
    return struct.unpack_from('<I', eboot, fnp - 4 - base)[0]
# Mat Q-P28-M2 (pending; recommendation yes): with two editors of a pinned container, re-encode it canonically
# ('canonical', default) or refuse the install ('refuse').
PINS_DEFAULT = 'canonical'


class LayoutCError(ValueError):
    pass


def roster_of(pkgs):
    import registry as REG
    out = []
    for p in pkgs:
        m = p['man']
        if m['kind'] != 'fighter':
            continue
        if m.get('format_version', '1.0') < '1.1' or m.get('registry') != 'registry.json':
            raise LayoutCError('%s: layout C needs a format 1.1 fighter with registry.json' % m['id'])
        src = REG.load_source(os.path.join(p['dir'], 'registry.json'))
        if src['row']['owner'] != m['owner'] or src['package'] != m['id']:
            raise LayoutCError('%s: registry.json owner/package != manifest' % m['id'])
        out.append(src)
    return sorted(out, key=lambda s: s['row']['owner'])


def contents(clean, clean_path, pkgs, pins=PINS_DEFAULT):
    rep = {'engine': None, 'roster': [], 'patch_words': 0, 'generated_bytes': {}, 'generated_rows': 0,
           'limits': [], 'pins_canonical': [], 'notes': []}
    engines = [p for p in pkgs if p['man']['kind'] == 'engine']
    if len(engines) != 1:
        raise LayoutCError('layout C needs exactly one engine package (got %d)' % len(engines))
    eng = engines[0]['man']
    rep['engine'] = '%s %s' % (eng['id'], eng['version'])
    for p in pkgs:
        m = p['man']
        if 'C' not in m.get('layouts', []):
            raise LayoutCError('package %s does not support layout C' % m['id'])
        if m['kind'] in ('fighter', 'stage') and not any(r['id'] == eng['id'] for r in m.get('requires', [])):
            raise LayoutCError('%s %s does not require the engine' % (m['kind'], m['id']))
        for r in p['rows']:
            if r['ns'].startswith('img:'):
                raise LayoutCError('%s rows/%s: img: rows are generated in layout C, never stored' % (m['id'], r['_table']))
    roster = roster_of(pkgs)
    rep['roster'] = [s['package'] for s in roster]
    out, srcs = {}, {}
    # (2) produce
    images = {}
    produced = {}
    for p in pkgs:
        for f in p['man']['files']:
            if f.get('produce'):
                data = pkgapply.produce(f['produce'], clean, f['path'], f)
                if hashlib.sha256(data).hexdigest() != f['sha256'] or len(data) != f['size']:
                    raise LayoutCError('%s: produced %s has the wrong sha256' % (p['man']['id'], f['path']))
                if f['produce'] in ('clean_copy', 'stage_rename'):   # P2.9: a file made from the player's clean disc
                    # (S3: stage_rename = a map pack with the stage code renamed)
                    key = ('package', f['path'].lower()) if f['target'] == 'package' else ('iso', f['path'])
                    if key in produced:
                        raise LayoutCError('%s: produced twice' % f['path'])
                    produced[key] = data
                    continue
                images[f['path']] = data
    # (3) patches on the code images (old = clean)
    work = {}
    for img, (path, base) in pkgapply.IMAGES.items():
        edits = [e for p in pkgs for doc in p['patches'].values() for e in doc['edits'] if e['image'] == img]
        rep['patch_words'] += len(edits)
        data = images.get(path) or clean.file_bytes(path)
        if img == 'EBOOT' and data[:4] != b'\x7fELF':
            raise LayoutCError('layout C needs the plain EBOOT (engine package produce eboot_plain)')
        work[img] = bytearray(pkgapply.apply_image(img, base, data, edits, []))
    # (4) roster words
    import rostergen
    cl = rostergen.clean_images(clean_path)
    import registry as REG
    p3 = version_tuple(eng['version']) >= version_tuple(REG.OTAB_MIN_ENGINE)    # Phase 3 P3.3 (engine 2.8.0)
    stages = [dict(p['man']['stage'], id=p['man']['id']) for p in pkgs if p['man']['kind'] == 'stage']   # S2
    if stages and not p3:
        raise LayoutCError('stage packages need a Phase 3 engine (>= 2.8.7)')
    rep['stages'] = [(s_['id'], s_['map_id']) for s_ in stages]
    g = rostergen.generate(roster, cl, p3=eng['version'] if p3 else False, stages=stages)
    if g.errors:
        raise LayoutCError('roster generator refused: %s' % '; '.join(g.errors[:5]))
    rep['limits'] = list(g.limits)
    for img in rostergen.IMAGES:
        base = pkgapply.IMAGES[img][1]
        cimg = cl.img[img]
        w = work[img]
        n = 0
        for a in sorted(g.cover[img]):
            o = a - base
            want = g.work[img][o]
            if w[o] != want:
                if w[o] != cimg[o]:
                    raise LayoutCError('%s 0x%08X: a package patch wrote inside a generator region (%s)' % (
                        img, a, g.cover[img][a]))
                w[o] = want
                n += 1
        rep['generated_bytes'][img] = n
    for img, (path, base) in pkgapply.IMAGES.items():
        b = bytes(work[img])
        if path in images or b != clean.file_bytes(path):
            out[('iso', path)] = b
            srcs[('iso', path)] = 'image'
    # (5) container rows (packages + generated)
    groups = {}
    allrows = [r for p in pkgs for r in p['rows']] + [dict(r) for r in g.rows]
    if stages:                                         # S3: own-code stages play their base stage's music: OR their
        import p33_tables as P33                       # code bit into every bgm_entry row that has the base's bit
        vals = P33.stage_code_values(stages)
        if vals:
            van = P33.vanilla_code_values({k: bytes(v) for k, v in work.items()})
            bgm_ns = 'pkg:general_archive/main/main.bin!bgm_entry.bin'
            def _cfile(path):
                h = pkg_hash(path)
                _, s_, z_, _ = clean.prows[h]
                return clean.pkg_read(s_, z_)
            bgm = K.CleanNodes(_cfile).get(bgm_ns)
            _, brows, _, _, _ = K.grid_parts(K.leaf_codec(bgm_ns), bgm)
            for s_ in stages:
                if s_['id'] not in vals:
                    continue
                vb = van[s_['base_code']]
                for i, br in enumerate(brows):
                    if struct.unpack_from('<I', br, 24)[0] >> vb & 1:
                        allrows.append({'codec': 'positional.v1', 'ns': bgm_ns, 'op': 'or', 'key': {'at': i},
                                        'offset': 24, 'mask': '%08x' % (1 << vals[s_['id']]),
                                        '_table': 'stage_music', 'note': 'S3 %s' % s_['id']})
            rep['stage_codes'] = sorted(vals.items(), key=lambda kv: kv[1])
    if any(any(k in r for k in K.FROM_FIELDS) for r in allrows):          # P2.9: raw_from / old_from / set

        def _file(path):
            h = pkg_hash(path)
            if h not in clean.prows:
                raise LayoutCError('raw_from names %s, which the clean disc does not have' % path)
            _, s_, z_, _ = clean.prows[h]
            return clean.pkg_read(s_, z_)
        allrows = K.resolve_from(allrows, K.CleanNodes(_file).get)
        rep['rows_from_clean'] = sum(1 for p in pkgs for r in p['rows'] if any(k in r for k in K.FROM_FIELDS))
    rep['generated_rows'] = len(g.rows)
    editors = {}
    for p in pkgs:
        for r in p['rows']:
            root = pkgapply.root_of(r['ns'])
            editors.setdefault(root[1].lower(), set()).add(p['man']['id'])
    for r in allrows:
        k = pkgapply.root_of(r['ns'])
        if k[0] != 'package':
            raise LayoutCError('rows ns %s not supported in layout C' % r['ns'])
        groups.setdefault(k[1].lower(), (k[1], []))[1].append(r)
    for low, (path, rws) in sorted(groups.items()):
        h = pkg_hash(path)
        if h not in clean.prows:
            raise LayoutCError('rows edit %s, which the clean disc does not have' % path)
        _, sec, size, _ = clean.prows[h]
        if len(editors.get(low, ())) > 1 and any(r['key'].get('at') == 'layout' for r in rws):
            if pins == 'refuse':
                raise LayoutCError('%s: a layout pin and %d editors (Q-P28-M2 = refuse)' % (path, len(editors[low])))
            rws = [r for r in rws if r['key'].get('at') != 'layout']
            rep['pins_canonical'].append(path)
        out[('package', low)] = K.apply_file('pkg:' + path, clean.pkg_read(sec, size), rws)
        srcs[('package', low)] = 'rows'
    # (6) whole files (+ the clean_copy files of step 2)
    for key, data in sorted(produced.items()):
        if key in out:
            raise LayoutCError('%s: produced AND built by rows/patches' % key[1])
        out[key] = data
        srcs[key] = 'file'
    if produced:
        rep['files_from_clean'] = len(produced)
    for p in pkgs:
        for f in p['man']['files']:
            if f.get('produce'):
                continue
            key = ('package', f['path'].lower()) if f['target'] == 'package' else ('iso', f['path'])
            if key in out:
                raise LayoutCError('%s: shipped whole AND produced by rows/patches/another package' % f['path'])
            with open(os.path.join(p['dir'], 'files', f['target'], f['path']), 'rb') as fh:
                data = fh.read()
            if hashlib.sha256(data).hexdigest() != f['sha256']:
                raise LayoutCError('%s: %s sha256 differs from the manifest' % (p['man']['id'], f['path']))
            out[key] = data
            srcs[key] = 'file'
    # (6b) Phase 3 P3.9 (engine >= 2.8.3): each menu scene's picture-pack buffer = the largest installed pack of its
    # list (notes/phase3/P3.9-capacity.md); a pack above the cap is refused
    if p3:
        import p33_tables as P33
        if getattr(P33, 'PANEL_ON', False):
            mpath = pkgapply.IMAGES['OVL_MENU_APP'][0]
            menu = out.get(('iso', mpath)) or clean.file_bytes(mpath)

            def _fsize(path):
                k = ('package', path.lower())
                if k in out:
                    return len(out[k])
                h = pkg_hash(path)
                return clean.prows[h][2] if h in clean.prows else None
            edits, prep, perr = P33.pack_buffer_edits(menu, _fsize)
            if perr:
                raise LayoutCError('picture pack buffers: %s' % '; '.join(perr))
            if edits:
                mb = bytearray(menu)
                base = pkgapply.IMAGES['OVL_MENU_APP'][1]
                for va, old, new, lab in edits:
                    struct.pack_into('<I', mb, va - base, new)
                out[('iso', mpath)] = bytes(mb)
                srcs[('iso', mpath)] = 'image'
            rep['pack_buffers'] = prep + ['%s: 0x%08X %08x -> %08x' % (lab, va, o, n) for va, o, n, lab in edits]
            # the Battle Tips loader room (FUN_088FC938) = max(0xCD, installed manual_param rows)
            mk = ('package', 'general_archive/main/main.bin')
            mainb = out.get(mk)
            if mainb is None:
                h = pkg_hash('general_archive/main/main.bin')
                mainb = clean.pkg_read(clean.prows[h][1], clean.prows[h][2])
            units = dict(K.SPLIT[K.kind_of('pkg:general_archive/main/main.bin', mainb)](mainb))
            obj = units.get('objentry.bin')         # P3.9: objentry rows must fit the load buffer (static 1194 rows;
            if obj is not None:                     # engine >= 2.8.4: the module buffer, 1599 rows)
                nobj = struct.unpack_from('<I', obj, 4)[0]
                cap = (P33.SLOTS[P33.SLOT['OBJENTRY']][5][1] * 64 - 8) // 68 if 'OBJENTRY' in P33.SLOT else P33.OBJ_ROWS
                if nobj > cap:
                    raise LayoutCError('objentry: %d rows > the load buffer\'s %d (engine %s)' % (nobj, cap, eng['version']))
                rep['pack_buffers'].append('objentry rows %d of %d' % (nobj, cap))
            man = units.get('manual_param.bin')
            if man is not None:
                rows = struct.unpack_from('<h', man, 0x12)[0]
                epath = pkgapply.IMAGES['EBOOT'][0]
                eb = out.get(('iso', epath)) or clean.file_bytes(epath)
                me = P33.manual_room_edit(eb, rows)
                if me:
                    ebb = bytearray(eb)
                    for va, o, n, lab in me:
                        struct.pack_into('<I', ebb, va - pkgapply.IMAGES['EBOOT'][1], n)
                    out[('iso', epath)] = bytes(ebb)
                    srcs[('iso', epath)] = 'image'
                rep['pack_buffers'].append('Battle Tips rows %d, loader room %s' % (rows, 'written' if me else 'vanilla'))
    # (6b') 2026-10-24: more Battle Tips rows than the vanilla loader room (0xCD) only with the installer-sized room
    # word (step 6b, engine >= 2.8.3); refused elsewhere (the loader would copy the file into a smaller block)
    mk0 = ('package', 'general_archive/main/main.bin')
    if mk0 in out and not (p3 and getattr(sys.modules.get('p33_tables'), 'PANEL_ON', False)):
        mu0 = dict(K.SPLIT[K.kind_of('pkg:general_archive/main/main.bin', out[mk0])](out[mk0]))
        if mu0.get('manual_param.bin') is not None:
            nrow = struct.unpack_from('<h', mu0['manual_param.bin'], 0x12)[0]
            if nrow > K.MANUAL_ROOM:
                raise LayoutCError('Battle Tips: %d rows > the loader room %d (engine >= 2.8.3 sizes it)' % (
                    nrow, K.MANUAL_ROOM))
    # (6c) Phase 3 item 2b (notes/phase3/census-battle-tips.md §3): a Battle Tips row whose +1 byte carries a text
    # bank (high nibble) shows the bank's texts only on engine >= 2.8.6 (FUN_088FD4C4 patch); refuse it elsewhere
    mk = ('package', 'general_archive/main/main.bin')
    if mk in out:
        mu = dict(K.SPLIT[K.kind_of('pkg:general_archive/main/main.bin', out[mk])](out[mk]))
        if mu.get('manual_param.bin') is not None:
            banked = [K.manual_id(r) for r in K.manual_decode(mu['manual_param.bin'])[1] if r[1] >> 4]
            if banked:
                import p33_tables as P33
                if not (p3 and P33.LAYOUTS.get(P33.LAYOUT, {}).get('tips_bank')):
                    raise LayoutCError('Battle Tips rows %s use a text bank (row +1 high nibble): engine >= 2.8.6' %
                                       banked[:5])
    # (7) EXTRA.REG
    if roster:
        import registry as REG
        if ('iso', REG_PATH) in out:
            raise LayoutCError('a package ships EXTRA.REG itself')
        ros = None
        if version_tuple(eng['version']) >= version_tuple(REG.ROSTER_MIN_ENGINE):     # P2.9b (E7)
            rid = REG.roster_id((p['man']['id'], p['man']['package_sha256']) for p in pkgs)
            abi = stub_abi(work['EBOOT'], pkgapply.IMAGES['EBOOT'][1])
            if not abi:
                raise LayoutCError('engine %s: no XSTB v2 stub table in the EBOOT (roster id needs its ABI hash)'
                                   % eng['version'])
            ros = (rid, abi)
            rep['roster_id'] = '%08x' % rid
            rep['stub_abi'] = '%08x' % abi
        otab = None
        if version_tuple(eng['version']) >= version_tuple(REG.OTAB_MIN_ENGINE):  # P3.3: owner-tables section
            otab = g.otab
            rep['otab_bytes'] = len(otab)
        out[('iso', REG_PATH)] = REG.build(roster, ros, otab)
        srcs[('iso', REG_PATH)] = 'registry'
        rep['extra_reg'] = hashlib.sha256(out[('iso', REG_PATH)]).hexdigest()
    return out, srcs, rep


def verify(clean_path, ref_path, pkg_dirs):
    """in-memory: layout-C contents vs a reference disc (every produced file equal; completeness like pkgapply.verify)"""
    import equiv
    pkgs = [pkgapply.load_package(d) for d in pkg_dirs]
    C, R = equiv.Disc(clean_path), equiv.Disc(ref_path)
    out, srcs, rep = contents(C, clean_path, pkgs)
    bad, ok = [], 0
    for (t, path), data in sorted(out.items()):
        if t == 'package':
            r = R.resolve(pkg_hash(path))
            ref = R.pkg_read(r[2], r[3]) if r else None
        else:
            ref = R.file_bytes(path) if path in R.files else None
        if ref is None:
            bad.append('%s %s: not on the reference disc' % (t, path))
        elif ref != data:
            bad.append('%s %s: %d B, reference %d B, bytes differ' % (t, path, len(data), len(ref)))
        else:
            ok += 1
    missing = []
    for h, (_, sec, size, tier) in R.prows.items():
        rc = C.prows.get(h)
        if rc is not None and rc[2] == size and C.pkg_sha(rc[1], rc[2]) == R.pkg_sha(sec, size):
            continue
        if not any(t == 'package' and pkg_hash(p) == h for t, p in out):
            missing.append('PACKAGE %08x (%d B) on the reference disc' % (h, size))
    for p, (s, z) in R.files.items():
        if p in pkgapply.LAYOUT_FILES:
            continue
        e = C.files.get(p)
        if e is not None and e[1] == z and C.sha_extent(*e) == R.sha_extent(s, z):
            continue
        if ('iso', p) not in out:
            missing.append('ISO %s on the reference disc' % p)
    print(json.dumps(rep, indent=1, sort_keys=True))
    print('produced %d files (%d rows, %d whole, %d images, %d registry); equal to the reference: %d' % (
        len(out), sum(v == 'rows' for v in srcs.values()), sum(v == 'file' for v in srcs.values()),
        sum(v == 'image' for v in srcs.values()), sum(v == 'registry' for v in srcs.values()), ok))
    for x in bad:
        print('DIFF ' + x)
    for x in missing:
        print('MISSING ' + x)
    v = not bad and not missing
    print('VERDICT: %s' % ('REPRODUCES the reference content' if v else 'DIFFERENT (%d diff, %d missing)' % (
        len(bad), len(missing))))
    return 0 if v else 1


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) >= 4 and a[0] == 'verify':
        sys.exit(verify(a[1], a[2], a[3:]))
    sys.exit('usage: python3 -I tools/pkg/layoutc.py verify CLEAN.iso REF.iso PKG_DIR [PKG_DIR ...]\n' + __doc__)
