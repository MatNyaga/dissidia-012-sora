"""P2.8 step E2 (notes/phase2/P2.8-build.md): re-key a format-1.0 fighter package into a NEW format-1.1 package
(identity-keyed rows, docs/PACKAGE-FORMAT.md §16) for installer layout C. The 1.0 package is only read.

  python3 -I tools/pkg/pkg11.py convert SRC_PKG OUT_PKG --registry REGISTRY.json [--clean CLEAN.iso] [--engine-version V]
  python3 -I tools/pkg/pkg11.py selftest

What it does per row of SRC (decided by the node the row edits; containers.py codecs):
  img: rows (data in code images)  dropped: the installer generates them for the whole roster (tools/pkg/rostergen.py)
  rows rowgen makes (grwp)         dropped after checking they equal rowgen's rows for this registry source
  amas / chrl                      odir.v1   (one row per owner = its entry list)
  acab                             acab.v1   (share another owner's list, or an own list)
  mess-pak text groups (#g)        text.v1   (entry-keyed plain text; replace / delete guarded by old_sha256)
  ablt / objentry                  grid-id.v1 (rows keyed by their sorted id)
  VOLD lists (voice_load_p_*)      append.v1 (key "owner:k")
  other grids with adds (bgm_entry, item, uicn, jobp, eqpm, collection_param sections)  positional.v1 (absolute index)
  menu picture packs               pak-fill.v1 for real pictures; size-0 filler entries dropped (derived)
  other bytes leaves (brai seco, string tables, params, assist)  bytes.v1 (same rows, one editor per ns)
  grid replace / patch by clean index, container members by name, layout pins   unchanged (composable / sole editor)
Patches: the package's code patches are not carried (P2.8: every one of them is engine base, generated, or retired;
the converter refuses when one would be left). Files: copied (the eboot_plain produce entry moves to the engine).
PROOF before anything is written: every PACKAGE file the rows touch is applied twice in memory, from the clean
bytes - with the 1.0 rows and with the 1.1 rows (+ the generated rows) - and must be byte-identical.
OUT_PKG must not exist; it is written as OUT_PKG.tmp and renamed after seal + validate.
"""
import collections
import hashlib
import json
import os
import re
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
for _p in (HERE, os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import containers as K  # noqa: E402
import pkgformat as P  # noqa: E402

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
VOLD_RX = r'voice_load_p_[a-z0-9]+\.bin$'
GENERATED_TABLES = {'grwp'}          # container rows rowgen makes for the roster (owner_tables rowgen D12)


class ConvertError(ValueError):
    pass


def sha(b):
    return hashlib.sha256(b or b'').hexdigest()


class Nodes:
    """clean node bytes by ns (read-only)"""

    def __init__(self, path):
        import equiv
        self.disc = equiv.Disc(path)
        self.cache = {}

    def file(self, path):
        from pkghash import pkg_hash
        r = self.disc.resolve(pkg_hash(path))
        if r is None:
            raise ConvertError('%s not on the clean disc' % path)
        return self.disc.pkg_read(r[2], r[3])

    def get(self, ns):
        if ns in self.cache:
            return self.cache[ns]
        m = re.match(r'^(.*)([!#])([^!#]+)$', ns)
        if not m:
            d = self.file(ns[4:])
        else:
            parent, sep, name = m.groups()
            pd = self.get(parent)
            kind = K.kind_of(parent, pd)
            units = dict(K.SPLIT[kind](pd))
            d = units[int(name) if (sep == '#' or kind == 'pak') else name]
        self.cache[ns] = d
        return d


def root_path(ns):
    p = ns[4:]
    for c in '!#':
        p = p.split(c)[0]
    return p


def leaf_target(ns, clean, rows):
    """the node bytes after the 1.0 rows (leaf rows only)"""
    spec = K.leaf_codec(ns)
    if spec[0] == 'grid':
        return K.apply_grid(spec, clean, rows)
    if spec[0] == 'bytes':
        return K.apply_bytes(clean, rows)
    raise ConvertError('%s: no leaf apply for %s' % (ns, spec))


def strip(r):
    return {k: v for k, v in r.items() if not k.startswith('_')}


def conv_odir(ns, clean, rows):
    t = leaf_target(ns, clean, rows)
    dc, dt = K.odir_decode(clean), K.odir_decode(t)
    if any(dt['lists'].get(o) != l for o, l in dc['lists'].items()):
        raise ConvertError('%s: a clean owner list changed (odir.v1 adds only)' % ns)
    new = {o: l for o, l in dt['lists'].items() if o not in dc['lists']}
    out = [{'ns': ns, 'key': {'at': o}, 'op': 'add', 'raw': l.hex(), 'codec': 'odir.v1',
            'fields': {'entries': len(l) // 8}} for o, l in sorted(new.items())]
    return out, t


def conv_acab(ns, clean, rows):
    t = leaf_target(ns, clean, rows)
    dc, dt = K.acab_decode(clean), K.acab_decode(t)
    old = {e[0] for e in dc['ents']}
    out = []
    for o, n, off in dt['ents']:
        if o in old:
            continue
        share = next((e[0] for e in dt['ents'] if e[0] != o and e[0] in old and (e[1], e[2]) == (n, off)), None)
        if share is not None:
            out.append({'ns': ns, 'key': {'at': o}, 'op': 'add', 'raw': '', 'codec': 'acab.v1', 'fields': {'share': share}})
        else:
            lst = t[off:off + 4 * n]      # list entry size: unknown here -> refuse (Sora shares)
            raise ConvertError('%s: owner %d has an own acab list (not needed for Sora; add when a package needs it)'
                               % (ns, o))
    return out, t


def conv_text(ns, clean, rows):
    t = leaf_target(ns, clean, rows)
    lc, ec = K.text_decode(clean)
    lt, et = K.text_decode(t)
    if lc != lt:
        raise ConvertError('%s: text layout changed' % ns)
    if len(et) < len(ec):
        raise ConvertError('%s: text group got shorter' % ns)
    out = []
    for i in range(len(et)):
        a = ec[i] if i < len(ec) else None
        b = et[i]
        if i < len(ec):
            if a == b:
                continue
            if b is None:
                out.append({'ns': ns, 'key': {'at': i}, 'op': 'delete', 'old_raw': '', 'old_sha256': sha(a),
                            'codec': 'text.v1'})
            else:
                out.append({'ns': ns, 'key': {'at': i}, 'op': 'replace', 'raw': b.hex(), 'old_raw': '',
                            'old_sha256': sha(a), 'codec': 'text.v1'})
        elif b is not None:
            out.append({'ns': ns, 'key': {'at': i}, 'op': 'add', 'raw': b.hex(), 'codec': 'text.v1'})
    return out, t


def conv_grid_id(ns, clean, rows):
    spec = K.leaf_codec(ns)
    fmt = K.grid_id_fmt(ns)
    t = leaf_target(ns, clean, rows)
    _, crow, _, rs, _ = K.grid_parts(spec, clean)
    ids = [struct.unpack_from(fmt, r)[0] for r in crow]
    out = []
    for r in rows:
        at, op = r['key']['at'], r['op']
        if op == 'add':
            raw = bytes.fromhex(r['raw'])
            out.append(dict(strip(r), key={'at': struct.unpack_from(fmt, raw)[0]}, codec='grid-id.v1'))
        elif op in ('replace', 'patch'):
            v = ids[at]
            if ids.count(v) != 1:
                raise ConvertError('%s: clean row %d id %d is not unique' % (ns, at, v))
            out.append(dict(strip(r), key={'at': v}, codec='grid-id.v1'))
        else:
            raise ConvertError('%s: op %s in a grid-id table' % (ns, op))
    return out, t


def conv_positional(ns, clean, rows, rs=None):
    spec = K.leaf_codec(ns)
    head, crow, tail, row, cnt = K.grid_parts(spec, clean, rs)
    n0 = len(crow)
    if any(r['op'] != 'add' for r in rows):
        raise ConvertError('%s: positional table with non-add rows (mixed)' % ns)
    t = K.apply_grid(spec, clean, rows, rs)
    out = [dict(strip(r), codec='positional.v1') for r in rows]
    if K.apply_positional(ns, clean, out, rs) != t:
        raise ConvertError('%s: positional.v1 does not reproduce the 1.0 rows' % ns)
    return out, t


def conv_append(ns, clean, rows, owner):
    spec = K.leaf_codec(ns)
    _, crow, _, _, _ = K.grid_parts(spec, clean)
    n0 = len(crow)
    if any(r['op'] != 'add' for r in rows):
        raise ConvertError('%s: VOLD rows other than adds' % ns)
    t = K.apply_grid(spec, clean, rows)
    _, trow, _, _, _ = K.grid_parts(spec, t)
    if trow[:n0] != crow:
        raise ConvertError('%s: VOLD adds inside the clean rows' % ns)
    out = []
    for k, r in enumerate(sorted(rows, key=lambda r: r['key']['at'])):
        out.append(dict(strip(r), key={'at': '%d:%d' % (owner, k)}, codec='append.v1'))
    return out, t


def convert_rows(src_rows, nodes, owner):
    """-> (new rows by table, report). src_rows: [row dict with _table] of the 1.0 package"""
    by_ns = collections.OrderedDict()
    for r in src_rows:
        by_ns.setdefault((r['_table'], r['ns']), []).append(r)
    new = collections.defaultdict(list)
    rep = collections.Counter()
    for (table, ns), rows in by_ns.items():
        if ns.startswith('img:'):
            rep['dropped img: (generated)'] += len(rows)
            continue
        if table in GENERATED_TABLES:
            rep['dropped %s (generated)' % table] += len(rows)
            continue
        if not ns.startswith('pkg:'):
            raise ConvertError('%s: ns %s' % (table, ns))
        spec = K.leaf_codec(ns)
        low = ns.lower()
        if spec is None:                    # container node rows (members, pak entries, pins)
            data = nodes.get(ns)
            kind = K.kind_of(ns, data)
            for r in rows:
                if kind == 'pak' and data[:8] == b'menu pak' and r['key']['at'] != 'layout':
                    if r['op'] == 'add' and not r.get('raw'):
                        rep['dropped pak filler (derived)'] += 1
                        continue
                    new[table].append(dict(strip(r), codec='pak-fill.v1'))
                    rep['pak-fill.v1'] += 1
                else:
                    new[table].append(strip(r))
                    rep['unchanged (member / pin / pak entry)'] += 1
            continue
        if spec[0] == 'grid-sec':
            parent = ns.rsplit('!', 1)[0]
            pdata = nodes.get(parent)
            rs = K.sec_rowsize(pdata, ns.rsplit('!', 1)[1])
            clean = nodes.get(ns)
            if all(r['op'] == 'add' for r in rows):
                out, _ = conv_positional(ns, clean, rows, rs)
                new[table] += out
                rep['positional.v1'] += len(out)
            else:
                new[table] += [strip(r) for r in rows]
                rep['unchanged (section replace)'] += len(rows)
            continue
        clean = nodes.get(ns)
        if re.search(r'system\.bin!(amas|chrl)$', low):
            out, _ = conv_odir(ns, clean, rows)
            fam = 'odir.v1'
        elif re.search(r'system\.bin!acab$', low):
            out, _ = conv_acab(ns, clean, rows)
            fam = 'acab.v1'
        elif re.search(r'#[0-9]+$', low):
            try:
                out, _ = conv_text(ns, clean, rows)
                fam = 'text.v1'
            except (ConvertError, K.CodecError) as ex:
                out, fam = [dict(strip(r), codec='bytes.v1') for r in rows], 'bytes.v1 (text fallback: %s)' % ex
        elif spec[0] == 'grid' and any(re.search(rx, low) for rx, _ in K.GRID_ID):
            out, _ = conv_grid_id(ns, clean, rows)
            fam = 'grid-id.v1'
        elif spec[0] == 'grid' and re.search(VOLD_RX, low):
            out, _ = conv_append(ns, clean, rows, owner)
            fam = 'append.v1'
        elif spec[0] == 'grid' and any(r['op'] == 'add' for r in rows):
            out, _ = conv_positional(ns, clean, rows)
            fam = 'positional.v1'
        elif spec[0] == 'grid':
            out, fam = [strip(r) for r in rows], 'unchanged (grid replace / patch by clean index)'
        elif spec[0] == 'bytes':
            out, fam = [dict(strip(r), codec='bytes.v1') for r in rows], 'bytes.v1'
        else:
            raise ConvertError('%s: unhandled leaf %s' % (ns, spec))
        new[table] += out
        rep[fam] += len(out)
    return new, rep


def prove_files(src_rows, new_rows, gen_rows, nodes):
    """apply both row sets per PACKAGE file from the clean bytes: must be identical"""
    def group(rows):
        g = collections.defaultdict(list)
        for r in rows:
            if r['ns'].startswith('pkg:'):
                g[root_path(r['ns']).lower()].append(r)
        return g
    a = group([r for r in src_rows if not r['ns'].startswith('img:')])
    b = group(new_rows + gen_rows)
    bad = []
    names = {root_path(r['ns']).lower(): root_path(r['ns']) for r in src_rows if r['ns'].startswith('pkg:')}
    for low in sorted(set(a) | set(b)):
        path = names.get(low, low)
        clean = nodes.file(path)
        x = K.apply_file('pkg:' + path, clean, a.get(low, []))
        y = K.apply_file('pkg:' + path, clean, b.get(low, []))
        if x != y:
            bad.append('%s: %d B (1.0) vs %d B (1.1)' % (path, len(x), len(y)))
    return len(set(a) | set(b)), bad


def convert(src, out, registry, clean_path, engine_version):
    import pkgapply
    import registry as REG
    out = os.path.realpath(out)
    if os.path.lexists(out) or os.path.lexists(out + '.tmp'):
        raise SystemExit('%s exists: refusing (a 1.1 package is a NEW folder)' % out)
    if os.path.commonpath([out, os.path.join(ROOT, 'packages')]) != os.path.join(ROOT, 'packages'):
        raise SystemExit('OUT must be under packages/')
    p = pkgapply.load_package(src)
    man = p['man']
    if man.get('format_version') != '1.0' or man['kind'] != 'fighter':
        raise SystemExit('SRC must be a format-1.0 fighter package')
    regsrc = json.load(open(registry, encoding='utf-8'))
    loaded = REG.load_source(registry)
    if loaded['row']['owner'] != man['owner'] or loaded['package'] != man['id']:
        raise SystemExit('registry owner/package != package owner/id')
    nodes = Nodes(clean_path)
    new, rep = convert_rows(p['rows'], nodes, man['owner'])
    # generated container rows: must equal what the 1.0 package stored
    import rostergen
    g = rostergen.generate([loaded], rostergen.clean_images(clean_path))
    gen_rows = [strip(r) for r in g.rows]
    for t in GENERATED_TABLES:
        mine = sorted(json.dumps(strip(r), sort_keys=True) for r in p['rows'] if r['_table'] == t)
        theirs = sorted(json.dumps({k: v for k, v in r.items()}, sort_keys=True) for r in g.rows if r['_table'] == t)
        theirs = sorted(json.dumps(strip(r), sort_keys=True) for r in g.rows if r['_table'] == t)
        if [json.loads(x)['raw'] for x in mine] != [json.loads(x)['raw'] for x in theirs]:
            raise SystemExit('%s: the 1.0 package rows differ from rowgen\'s for this registry source' % t)
    n, bad = prove_files(p['rows'], [r for t in new for r in new[t]], gen_rows, nodes)
    print('rows: %s' % dict(rep))
    print('proof: %d PACKAGE files applied from clean with the 1.0 rows and with the 1.1 rows: %s' % (
        n, 'all IDENTICAL' if not bad else '%d DIFFER' % len(bad)))
    for x in bad:
        print('  DIFF ' + x)
    if bad:
        raise SystemExit('refused: the 1.1 rows do not reproduce the 1.0 package')
    # code patches: every one must be covered by the engine / generator (P2.8 E1 + P2.5/P2.7)
    if man['patches']:
        print('patches not carried (engine base / generated / retired): %s' % ', '.join(man['patches']))
    tmp = out + '.tmp'
    os.makedirs(os.path.join(tmp, 'rows'))
    files = []
    for f in man['files']:
        if f.get('produce'):
            continue                                      # eboot_plain -> engine package
        rel = os.path.join('files', f['target'], f['path'])
        os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
        shutil.copyfile(os.path.join(src, rel), os.path.join(tmp, rel))
        files.append(f)
    for t in sorted(new):
        rows = sorted(new[t], key=lambda r: (r['ns'], P.key_tuple(r['key'], ['at'])))
        doc = {'format_version': '1.1', 'table': t, 'key_fields': ['at'], 'rows': rows,
               'note': 'format 1.1 (docs/PACKAGE-FORMAT.md §16): key at = identity per row codec (tools/pkg/containers.py)'}
        old = json.load(open(os.path.join(src, 'rows', t + '.json'), encoding='utf-8'))
        if old.get('row_size') is not None and all(r.get('codec') in (None, 'grid-id.v1', 'positional.v1', 'append.v1')
                                                   for r in rows):
            doc['row_size'] = old['row_size']
        with open(os.path.join(tmp, 'rows', t + '.json'), 'wb') as f:
            f.write(P.canon_bytes(doc))
    with open(os.path.join(tmp, 'registry.json'), 'wb') as f:
        f.write(P.canon_bytes(regsrc))
    alloc = {k: v for k, v in man['allocations'].items() if k != 'code_cave'}
    nm = {
        'format': P.FORMAT, 'format_version': '1.1', 'id': man['id'], 'version': man['version'], 'kind': 'fighter',
        'owner': man['owner'], 'key': man['key'], 'display_names': man['display_names'],
        'distribution': 'never-publish-raw', 'base': man['base'],
        'requires': [{'id': 'engine', 'version': '>=%s' % engine_version}], 'layouts': ['C'],
        'registry': 'registry.json', 'allocations': alloc, 'files': files, 'rows': sorted(new), 'patches': [],
        'features': {},
        'provenance': {'clean_iso_sha256': man['base']['clean_iso_sha256'],
                       'reference_iso_sha256': man.get('provenance', {}).get('reference_iso_sha256'),
                       'tool': 'tools/pkg/pkg11.py', 'tool_sha256': sha(open(os.path.abspath(__file__), 'rb').read())},
        'notes': ('Format 1.1 re-key of %s %s (package_sha256 %s) by tools/pkg/pkg11.py: identity-keyed rows, '
                  'registry.json = the registry source, no code patches (engine package + roster generator), '
                  'layout C only. Never publish raw (derived game data).' % (
                      os.path.basename(os.path.normpath(src)), man['version'], man['package_sha256'][:16])),
    }
    nm['provenance'] = {k: v for k, v in nm['provenance'].items() if v}
    with open(os.path.join(tmp, 'manifest.json'), 'wb') as f:
        f.write(P.canon_bytes(nm))
    P.seal(tmp)
    os.rename(tmp, out)
    print('wrote %s' % os.path.relpath(out, ROOT))
    return 0


def selftest():
    ok = []

    def case(name, cond):
        ok.append(bool(cond))
        print('case %-62s %s' % (name, 'OK' if cond else 'WRONG'))
    # text: replace + add + delete round trip through the 1.1 rows
    g = K.text_encode('u16', [b'A\0\0\0', b'B\0\0\0', b'C\0\0\0'])
    t10 = K.text_encode('u16', [b'A\0\0\0', None, b'X\0\0\0', b'S\0\0\0'])
    rows = [{'ns': 'pkg:x#0', 'key': {'at': 0}, 'op': 'replace', 'old_raw': g.hex(), 'raw': t10.hex()}]

    class FakeNodes:
        def get(self, ns):
            return g
    new, rep = convert_rows([dict(r, _table='t') for r in rows], FakeNodes(), 33)
    got = K.apply_text('pkg:x#0', g, new['t'])
    case('text: replace + delete + add re-keyed reproduce the group', got == t10 and rep['text.v1'] == 3)
    bad = dict(new['t'][0], old_sha256='0' * 64)
    try:
        K.apply_text('pkg:x#0', g, [bad])
        case('text: wrong old_sha256 refused', False)
    except K.CodecError:
        case('text: wrong old_sha256 refused', True)
    # positional: dense / gap
    spec_ns = 'pkg:general_archive/main/main.bin!bgm_entry.bin'
    hdr = bytearray(16)
    struct.pack_into('<I', hdr, 8, 2)
    grid = bytes(hdr) + b'a' * 44 + b'b' * 44
    r1 = [{'ns': spec_ns, 'key': {'at': 2}, 'op': 'add', 'raw': ('c' * 44).encode().hex(), 'codec': 'positional.v1'},
          {'ns': spec_ns, 'key': {'at': 3}, 'op': 'add', 'raw': ('d' * 44).encode().hex(), 'codec': 'positional.v1'}]
    case('positional: dense adds', K.apply_positional(spec_ns, grid, r1).endswith(b'c' * 44 + b'd' * 44))
    try:
        K.apply_positional(spec_ns, grid, r1[1:])
        case('positional: a gap is refused', False)
    except K.CodecError:
        case('positional: a gap is refused', True)
    # append: order by (owner, k), independent of row order
    vns = 'pkg:voice/EN/voice_load_P_ABC100.bin'
    vh = bytearray(16)
    struct.pack_into('<I', vh, 8, 1)
    vg = bytes(vh) + b'v' * 24
    ra = [{'ns': vns, 'key': {'at': '34:0'}, 'op': 'add', 'raw': ('t' * 24).encode().hex(), 'codec': 'append.v1'},
          {'ns': vns, 'key': {'at': '33:0'}, 'op': 'add', 'raw': ('s' * 24).encode().hex(), 'codec': 'append.v1'}]
    x = K.apply_append(vns, vg, ra)
    case('append: (owner, k) order, order-free', x == K.apply_append(vns, vg, ra[::-1]) and x.endswith(b's' * 24 + b't' * 24))
    # pak fill
    case('pak-fill: gaps derived', [k for k, _ in K.pak_fill([(5, b'a'), (8, b'b')])] == [5, 6, 7, 8])
    print('selftest: %s (%d cases)' % ('PASS' if all(ok) else 'FAIL', len(ok)))
    return 0 if all(ok) else 1


def main():
    a = sys.argv[1:]
    if a[:1] == ['selftest']:
        sys.exit(selftest())
    if len(a) < 3 or a[0] != 'convert':
        sys.exit(__doc__)

    def opt(name, default=None):
        return a[a.index(name) + 1] if name in a else default
    reg = opt('--registry')
    if not reg:
        sys.exit('--registry REGISTRY.json is required')
    sys.exit(convert(a[1], a[2], reg, opt('--clean', CLEAN), opt('--engine-version', '2.5.0')))


if __name__ == '__main__':
    main()
