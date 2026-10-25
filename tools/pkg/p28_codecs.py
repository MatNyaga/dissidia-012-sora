"""P2.8 prototype codecs that close the package MERGE GAP (notes/phase2/P2.8-sora-package.md §4). READ-ONLY.

Today's Sora rows for several shared tables are byte diffs of the clean node that include the node's count / offset
bytes (bytes leaves), or grid adds keyed by the FINAL row index, or empty picture-pack fillers. A second package that
appends to the same table must touch the same keys -> "same row touched twice" (PACKAGE-FORMAT §7), or the rows land
in the wrong place. These codecs key every package edit by its IDENTITY (owner, entry index, sort id, picture id) and
derive every count / offset / filler / final index at install time, from the clean node + ALL packages' rows.

  python3 -I tools/pkg/p28_codecs.py prove [--clean ISO] [--ref ISO] [--pkg DIR] [--fast]
      For each family: take the reference disc's (oracle R4) node, re-express Sora's change as identity-keyed rows,
      re-encode clean + those rows and compare with the reference bytes (must be IDENTICAL); then add a synthetic
      owner-34 entry and check that Sora's part is unchanged and the result does not depend on the row order.
      --fast skips the 17,999-entry-sized OFF4 command-chart group (decode ~1 s with this codec, fine either way).
  python3 -I tools/pkg/p28_codecs.py selftest
      Synthetic bytes only (no disc): round trips, composition, order independence, planted errors.

Families (codec ids proposed for PACKAGE-FORMAT v1.1):
  odir.v1   system.bin amas / chrl: 16-B header (u32 count @8), count x 16-B rows (u32 owner, u32 n, u32 offset, 0)
            sorted by owner, then the entry data. Row key {owner}; raw = the owner's entry list (n x 8 B). Encode:
            rows sorted by owner, the clean data region verbatim, package lists appended in owner order, offsets
            derived. (tools/scripts/spot33_amas.py, spot33_save.py write exactly this.)
  acab.v1   system.bin acab: 16-B header (u32 count @8), count x 8-B entries (s16 owner, s16 n, u32 offset), then lists.
            Row key {owner}; value = share another owner's list ({"share": 13}) or an own list (appended).
            (tools/scripts/spot33_ai.py acab_patch.)
  text.v1   mess-pak text group, both layouts: "u16" (u16 n, u16 word offsets, u16 length + XOR(lid) bytes;
            tools/scripts/spot33_museum.decode/encode) and "OFF4" (magic, u32 n, u32 word offsets, u32 length +
            XOR(lid) bytes; tools/scripts/spot33_cmdlist.off4_*). Row key {entry}; value = the PLAIN entry bytes
            (XOR is derived from the final index). Vanilla entries: replace by clean index; package entries: add at
            the allocated index (name_index 63/64, oq_name 122/123, blurb = owner, ...). Gaps -> empty entries.
  grid-id   grid leaves whose order is an id (ablt u16 @0 sorted, objentry s16 @0 sorted, binary-searched): add rows
            keyed by their id, not by the final index; the installer merges all packages' adds into the clean order.
  pak-fill  menu picture packs: package rows = real pictures keyed by their absolute picture id (an allocation);
            the size-0 filler entries that keep ids contiguous (pak_join requires it) are derived, not shipped.
"""
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
sys.dont_write_bytecode = True
import containers as K  # noqa: E402

KEY = bytes.fromhex('57a6bfc833009a5727f24c4ba7367d929d73ce8498edab90285e4284b132da2d')   # tools/scripts/voice_text.KEY
CLEAN_DEFAULT = os.path.join(ROOT, 'dumps/ULUS10566.iso')
REF_DEFAULT = os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso')
PKG_DEFAULT = os.path.join(ROOT, 'packages/sora-R4')
SYS = 'pkg:general_archive/main/main.bin!system.bin!'


class CodecError(ValueError):
    pass


# ---------------------------------------------------------------- odir.v1 (amas, chrl)
def odir_decode(d):
    n, = struct.unpack_from('<I', d, 8)
    rows = [struct.unpack_from('<IIII', d, 16 + 16 * i) for i in range(n)]
    owners = [r[0] for r in rows]
    if owners != sorted(owners) or len(set(owners)) != n:
        raise CodecError('odir: owners not sorted / unique')
    first = 16 + 16 * n
    if rows and min(r[2] for r in rows) != first:
        raise CodecError('odir: data does not start right after the row table')
    lists = {r[0]: d[r[2]:r[2] + 8 * r[1]] for r in rows}
    return {'head': d[:16], 'rows': rows, 'data': d[first:], 'lists': lists}


def odir_encode(clean, adds):
    """clean node + {owner: entry list bytes} (owners not in clean) -> node bytes"""
    c = odir_decode(clean)
    have = {r[0] for r in c['rows']}
    for o, lst in adds.items():
        if o in have:
            raise CodecError('odir: owner %d already has a row in the clean node' % o)
        if len(lst) % 8:
            raise CodecError('odir: owner %d list is not a multiple of 8 B' % o)
    k = len(adds)
    n = len(c['rows']) + k
    rows = [(r[0], r[1], r[2] + 16 * k, r[3]) for r in c['rows']]
    pos = 16 + 16 * n + len(c['data'])
    extra = b''
    for o in sorted(adds):
        rows.append((o, len(adds[o]) // 8, pos + len(extra), 0))
        extra += adds[o]
    rows.sort(key=lambda r: r[0])
    head = bytearray(c['head'])
    struct.pack_into('<I', head, 8, n)
    return bytes(head) + b''.join(struct.pack('<IIII', *r) for r in rows) + c['data'] + extra


# ---------------------------------------------------------------- acab.v1
def acab_decode(d):
    n, = struct.unpack_from('<I', d, 8)
    ents = [struct.unpack_from('<hhI', d, 16 + 8 * i) for i in range(n)]
    if [e[0] for e in ents] != sorted(e[0] for e in ents):
        raise CodecError('acab: owners not sorted')
    first = 16 + 8 * n
    if ents and min(e[2] for e in ents) != first:
        raise CodecError('acab: lists do not start right after the entry table')
    return {'head': d[:16], 'ents': ents, 'lists': d[first:]}


def acab_encode(clean, adds):
    """adds: {owner: {'share': other_owner} | {'list': bytes, 'n': count}}"""
    c = acab_decode(clean)
    by = {e[0]: e for e in c['ents']}
    k = len(adds)
    n = len(c['ents']) + k
    ents = [(e[0], e[1], e[2] + 8 * k) for e in c['ents']]
    shifted = {e[0]: e for e in ents}
    pos = 16 + 8 * n + len(c['lists'])
    extra = b''
    for o in sorted(adds):
        if o in by:
            raise CodecError('acab: owner %d already listed' % o)
        a = adds[o]
        if 'share' in a:
            if a['share'] not in shifted:
                raise CodecError('acab: owner %d shares unknown owner %d' % (o, a['share']))
            s = shifted[a['share']]
            ents.append((o, s[1], s[2]))
        else:
            ents.append((o, a['n'], pos + len(extra)))
            extra += a['list']
    ents.sort(key=lambda e: e[0])
    head = bytearray(c['head'])
    struct.pack_into('<I', head, 8, n)
    return bytes(head) + b''.join(struct.pack('<hhI', *e) for e in ents) + c['lists'] + extra


# ---------------------------------------------------------------- text.v1 (u16 + OFF4 mess groups)
def _xor(b, lid, base):
    return bytes(c ^ KEY[(2 * lid + base + j) % 32] for j, c in enumerate(b))


def text_decode(g):
    """-> ('u16' | 'off4', [plain entry bytes or None])"""
    if g[:4] == b'OFF4':
        n, = struct.unpack_from('<I', g, 4)
        offs = struct.unpack_from('<%dI' % n, g, 8)
        out = []
        for lid, o in enumerate(offs):
            if o == 0:
                out.append(None)
                continue
            ln, = struct.unpack_from('<I', g, 4 * o)
            out.append(_xor(g[4 * o + 4:4 * o + 4 + ln], lid, 20))
        return 'off4', out
    n, = struct.unpack_from('<H', g, 0)
    if 2 * (n + 1) > len(g):
        raise CodecError('text: u16 group header past the end')
    offs = struct.unpack_from('<%dH' % (n + 1), g, 0)
    out = []
    for lid in range(1, n + 1):
        if offs[lid] == 0:
            out.append(None)
            continue
        p = 2 * offs[lid]
        ln, = struct.unpack_from('<H', g, p)
        out.append(_xor(g[p + 2:p + 2 + ln], lid, 18))
    return 'u16', out


def text_encode(layout, ents):
    if layout == 'off4':
        n = len(ents)
        pos = 8 + 4 * n
        offs, body = [], bytearray()
        for lid, e in enumerate(ents):
            if e is None:
                offs.append(0)
                continue
            if (pos + len(body)) % 4 or len(e) % 4:
                raise CodecError('text off4: entry %d not 4-aligned' % lid)
            offs.append((pos + len(body)) // 4)
            body += struct.pack('<I', len(e)) + _xor(e, lid, 20)
        return b'OFF4' + struct.pack('<I', n) + struct.pack('<%dI' % n, *offs) + bytes(body)
    n = len(ents)
    out = bytearray(2 * (n + 1))
    struct.pack_into('<H', out, 0, n)
    for lid, e in enumerate(ents, 1):
        if e is None:
            continue
        out += b'\0' * (len(out) % 2)
        if len(out) // 2 > 0xFFFF:
            raise CodecError('text u16: group too big for u16 word offsets (needs OFF4)')
        struct.pack_into('<H', out, 2 * lid, len(out) // 2)
        out += struct.pack('<H', len(e)) + _xor(e, lid, 18)
    out += b'\0' * (len(out) % 2)
    return bytes(out)


def text_apply(clean, rows):
    """rows: [{'entry': i, 'op': 'replace'|'add'|'delete', 'text': plain bytes}] -> group bytes.
    replace/delete use the clean index (< clean n); add uses the allocated index (>= clean n); gaps = None."""
    layout, ents = text_decode(clean)
    ents = list(ents)
    n0 = len(ents)
    adds = {}
    for r in rows:
        i, op = r['entry'], r['op']
        if op == 'add':
            if i < n0:
                raise CodecError('text: add at %d inside the clean group (%d entries): use replace' % (i, n0))
            if i in adds:
                raise CodecError('text: entry %d added twice' % i)
            adds[i] = r['text']
        elif not 0 <= i < n0:
            raise CodecError('text: %s at %d outside the clean group' % (op, i))
        elif op == 'replace':
            ents[i] = r['text']
        elif op == 'delete':
            ents[i] = None
        else:
            raise CodecError('text: op %s' % op)
    if adds:
        ents += [None] * (max(adds) + 1 - n0)
        for i, t in adds.items():
            ents[i] = t
    return text_encode(layout, ents)


# ---------------------------------------------------------------- grid-id (ablt, objentry)
GRID_ID = {'ablt': ('<H', 0), 'objentry.bin': ('<h', 0)}


def grid_id_merge(spec, clean, replaces, adds, idfmt):
    """clean grid leaf + replaces {clean index: raw} + adds [raw] (identity = the id field) -> leaf bytes.
    Adds are inserted after every row whose id <= the new id (stable; vanilla duplicate ids keep their order)."""
    head, rows, tail, rs, cnt = K.grid_parts(spec, clean)
    rows = list(rows)
    for i, raw in replaces.items():
        rows[i] = raw
    ids = [struct.unpack_from(idfmt, r)[0] for r in rows]
    if ids != sorted(ids):
        raise CodecError('grid-id: clean rows not sorted by id')
    for raw in sorted(adds, key=lambda r: struct.unpack_from(idfmt, r)[0]):
        if len(raw) != rs:
            raise CodecError('grid-id: row of %d B in a %d-B table' % (len(raw), rs))
        v = struct.unpack_from(idfmt, raw)[0]
        if v in ids:
            raise CodecError('grid-id: id %d already in the table' % v)
        k = next((j for j, x in enumerate(ids) if x > v), len(ids))
        rows.insert(k, raw)
        ids.insert(k, v)
    return K.grid_join(spec, head, rows, tail)


# ---------------------------------------------------------------- pak-fill
def pak_fill(clean, entries):
    """clean menu pak + {picture id: blob} (replace or add) -> pak bytes; missing ids up to the highest = size-0 fillers"""
    units = dict(K.pak_split(clean))
    base = min(units) if units else struct.unpack_from('<I', clean, 12)[0]
    for i, blob in entries.items():
        units[i] = blob
    top = max(units)
    full = [(i, units.get(i, b'')) for i in range(base, top + 1)]
    return K.pak_join(clean, full)


# ---------------------------------------------------------------- disc access (read-only)
class Nodes:
    def __init__(self, path):
        import equiv
        self.disc = equiv.Disc(path)
        self.cache = {}

    def file(self, path):
        from pkghash import pkg_hash
        r = self.disc.resolve(pkg_hash(path))
        if r is None:
            raise CodecError('%s: %s not on the disc' % (self.disc.path, path))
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


def load_rows(pkg):
    man = json.load(open(os.path.join(pkg, 'manifest.json'), encoding='utf-8'))
    out = []
    for t in man['rows']:
        for r in json.load(open(os.path.join(pkg, 'rows', t + '.json'), encoding='utf-8'))['rows']:
            out.append(dict(r, _table=t))
    return out


# ---------------------------------------------------------------- prove (clean + reference disc)
def prove(clean_path, ref_path, pkg, fast=False):
    C, R = Nodes(clean_path), Nodes(ref_path)
    rows = load_rows(pkg)
    res = []

    def rec(fam, ns, ok, note=''):
        res.append((fam, ns, ok, note))
        print('%-4s %-9s %-62s %s' % ('OK' if ok else 'FAIL', fam, ns[-62:], note), flush=True)

    # odir
    for t in ('amas', 'chrl'):
        ns = SYS + t
        c, r = C.get(ns), R.get(ns)
        dc, dr = odir_decode(c), odir_decode(r)
        new = {o: l for o, l in dr['lists'].items() if o not in dc['lists']}
        same = odir_encode(c, new) == r and all(dr['lists'][o] == l for o, l in dc['lists'].items())
        rec('odir.v1', ns, same, 'Sora = %s, %d keyed row(s) instead of %d byte rows' % (
            {o: len(l) // 8 for o, l in new.items()}, len(new), sum(1 for x in rows if x['ns'] == ns)))
        both = dict(new)
        both[34] = dc['lists'][13]
        e1, e2 = odir_encode(c, both), odir_encode(c, dict(reversed(list(both.items()))))
        d2 = odir_decode(e1)
        comp = e1 == e2 and d2['lists'][33] == new.get(33) and d2['lists'][34] == dc['lists'][13] and all(
            d2['lists'][o] == l for o, l in dc['lists'].items())
        rec('odir.v1', ns + ' +34', comp, 'synthetic owner 34 (= Cloud\'s list): Sora + vanilla lists unchanged, order-free')
    # acab
    ns = SYS + 'acab'
    c, r = C.get(ns), R.get(ns)
    dc, dr = acab_decode(c), acab_decode(r)
    e33 = next(e for e in dr['ents'] if e[0] == 33)
    share = next((e[0] for e in dr['ents'] if e[0] != 33 and e[1:] == e33[1:]), None)
    ok = share is not None and acab_encode(c, {33: {'share': share}}) == r
    rec('acab.v1', ns, ok, 'Sora = share owner %s\'s list, 1 keyed row instead of %d byte rows' % (
        share, sum(1 for x in rows if x['ns'] == ns)))
    e1 = acab_encode(c, {33: {'share': 13}, 34: {'share': 13}})
    rec('acab.v1', ns + ' +34', e1 == acab_encode(c, {34: {'share': 13}, 33: {'share': 13}}) and
        acab_decode(e1)['lists'] == dc['lists'], 'synthetic owner 34 shares Cloud\'s list too; order-free')
    # text groups
    for ns in sorted({x['ns'] for x in rows if '#' in x['ns']}):
        c, r = C.get(ns), R.get(ns)
        if fast and c[:4] == b'OFF4':
            rec('text.v1', ns, True, 'skipped (--fast)')
            continue
        lc, ec = text_decode(c)
        lr, er = text_decode(r)
        trows = [{'entry': i, 'op': 'replace', 'text': er[i]} for i in range(len(ec)) if i < len(er) and er[i] != ec[i]]
        trows += [{'entry': i, 'op': 'add', 'text': er[i]} for i in range(len(ec), len(er)) if er[i] is not None]
        if len(er) < len(ec):
            rec('text.v1', ns, False, 'reference group is SHORTER than clean (%d < %d)' % (len(er), len(ec)))
            continue
        try:
            ok = text_apply(c, trows) == r
        except CodecError as ex:
            ok, trows = False, trows
            rec('text.v1', ns, False, str(ex))
            continue
        nrep = sum(1 for x in trows if x['op'] == 'replace')
        nadd = len(trows) - nrep
        rec('text.v1', ns, ok, '%s %d -> %d entries; %d replace + %d add keyed rows (today %d byte rows)' % (
            lc, len(ec), len(er), nrep, nadd, sum(1 for x in rows if x['ns'] == ns)))
        if nadd and lc == 'u16':
            extra = trows + [{'entry': len(er), 'op': 'add', 'text': 'Test Fighter\0'.encode('utf-16-le')}]
            g2 = text_apply(c, extra)
            _, e2 = text_decode(g2)
            comp = e2[:len(er)] == er and text_apply(c, list(reversed(extra))) == g2
            rec('text.v1', ns + ' +34', comp, 'synthetic entry %d after Sora\'s: Sora + vanilla entries unchanged' % len(er))
    # grid-id
    for leaf, (fmt, _) in GRID_ID.items():
        ns = next(x['ns'] for x in rows if x['ns'].endswith('!' + leaf))
        c, r = C.get(ns), R.get(ns)
        spec = K.leaf_codec(ns)
        mine = [x for x in rows if x['ns'] == ns]
        reps = {}
        _, crow, _, rs, _ = K.grid_parts(spec, c)
        for x in mine:
            if x['op'] == 'replace':
                reps[x['key']['at']] = bytes.fromhex(x['raw'])
            elif x['op'] == 'patch':
                cur = reps.get(x['key']['at'], crow[x['key']['at']])
                o, new = x['offset'], bytes.fromhex(x['new'])
                reps[x['key']['at']] = cur[:o] + new + cur[o + len(new):]
        adds = [bytes.fromhex(x['raw']) for x in mine if x['op'] == 'add']
        got = grid_id_merge(spec, c, reps, adds, fmt)
        at = sorted(x['key']['at'] for x in mine if x['op'] == 'add')
        rec('grid-id', ns, got == r, '%d adds keyed by id %s (today: final index %s..%s)' % (
            len(adds), sorted(struct.unpack_from(fmt, a)[0] for a in adds)[:3], at[0], at[-1]))
        # second package: ids that sort BEFORE / AFTER Sora's
        tmpl = crow[0]
        if leaf == 'ablt':
            tf_ids = [0x2201, 0x2202, 0x2203]
        else:
            tf_ids = [1335, 1336, 1337]
        tf = [struct.pack(fmt, v) + tmpl[2:] for v in tf_ids]
        both = grid_id_merge(spec, c, reps, adds + tf, fmt)
        _, brow, _, _, _ = K.grid_parts(spec, both)
        pos = [i for i, x in enumerate(brow) if x in adds]
        shift = pos[0] - at[0]
        rec('grid-id', ns + ' +34', grid_id_merge(spec, c, reps, tf + adds, fmt) == both,
            'synthetic owner-34 ids %s: Sora\'s rows now at final %d..%d (stored keys %d..%d: %s)' % (
                tf_ids, pos[0], pos[-1], at[0], at[-1], 'shift %+d -> final-index keys break' % shift if shift
                else 'unchanged; but the TF rows\' final index depends on Sora (+%d)' % len(adds)))
    # pak fillers
    paks = {}
    for x in rows:
        if x['ns'].startswith('pkg:menu/') and '!' not in x['ns'] and '#' not in x['ns']:
            paks.setdefault(x['ns'], []).append(x)
    for ns, rs in sorted(paks.items()):
        pinned = any(x['key']['at'] == 'layout' for x in rs)
        real = {x['key']['at']: bytes.fromhex(x['raw']) for x in rs if x['key']['at'] != 'layout' and x['op'] in
                ('add', 'replace') and x['raw']}
        fill = sum(1 for x in rs if x['op'] == 'add' and not x['raw'])
        c, r = C.file(ns[4:]), R.file(ns[4:])
        got = pak_fill(c, real)
        if pinned:
            same_units = dict(K.pak_split(got)) == dict(K.pak_split(r))
            rec('pak-fill', ns, same_units, '%d real + %d fillers derived; LAYOUT PIN: entries equal, bytes %s' % (
                len(real), fill, 'equal' if got == r else 'differ (pin = history filler)'))
        else:
            rec('pak-fill', ns, got == r, '%d real pictures, %d fillers derived (today shipped as rows)' % (len(real), fill))
    bad = [x for x in res if not x[2]]
    print('prove: %d checks, %d FAIL -> %s' % (len(res), len(bad), 'PASS' if not bad else 'FAIL'))
    return 0 if not bad else 1


# ---------------------------------------------------------------- selftest (synthetic, no disc)
def selftest():
    ok = []

    def case(name, cond):
        ok.append(bool(cond))
        print('case %-58s %s' % (name, 'OK' if cond else 'WRONG'))

    # odir: 2 owners, add 33 + 34
    def mk_odir(lists):
        own = sorted(lists)
        n = len(own)
        rows, data, pos = [], b'', 16 + 16 * n
        for o in own:
            rows.append((o, len(lists[o]) // 8, pos + len(data), 0))
            data += lists[o]
        head = b'AMAS' + b'\0' * 4 + struct.pack('<I', n) + b'\0' * 4
        return head + b''.join(struct.pack('<IIII', *r) for r in rows) + data
    clean = mk_odir({1: b'A' * 16, 13: b'C' * 24})
    want = mk_odir({1: b'A' * 16, 13: b'C' * 24})
    case('odir: no adds = clean', odir_encode(clean, {}) == want)
    e = odir_encode(clean, {33: b'S' * 8, 34: b'T' * 16})
    d = odir_decode(e)
    case('odir: 33 + 34 decode back, vanilla lists kept', d['lists'] == {1: b'A' * 16, 13: b'C' * 24, 33: b'S' * 8, 34: b'T' * 16})
    case('odir: order-free', e == odir_encode(clean, {34: b'T' * 16, 33: b'S' * 8}))
    try:
        odir_encode(clean, {13: b'x' * 8})
        case('odir: refuses an owner the clean node has', False)
    except CodecError:
        case('odir: refuses an owner the clean node has', True)
    # acab
    n = 2
    lists = b'L' * 12 + b'M' * 8
    ac = b'ACAB' + b'\0' * 4 + struct.pack('<I', n) + b'\0' * 4 + struct.pack('<hhI', 1, 3, 32) + struct.pack(
        '<hhI', 13, 2, 44) + lists
    e = acab_encode(ac, {33: {'share': 13}, 34: {'list': b'Z' * 4, 'n': 1}})
    d = acab_decode(e)
    case('acab: share + own list', [x[0] for x in d['ents']] == [1, 13, 33, 34] and d['ents'][2][1:] == d['ents'][1][1:]
         and e.endswith(b'Z' * 4) and d['lists'].startswith(lists))
    # text u16 + off4
    g = text_encode('u16', [b'W\0o\0L\0\0\0', None, b'C\0\0\0'])
    lay, ents = text_decode(g)
    case('text u16: round trip', lay == 'u16' and ents == [b'W\0o\0L\0\0\0', None, b'C\0\0\0'] and text_encode(lay, ents) == g)
    a = text_apply(g, [{'entry': 4, 'op': 'add', 'text': b'T\0\0\0'}, {'entry': 3, 'op': 'add', 'text': b'S\0\0\0'}])
    case('text u16: adds at 3 + 4 (allocated), order-free', text_decode(a)[1][3:] == [b'S\0\0\0', b'T\0\0\0'] and a == text_apply(
        g, [{'entry': 3, 'op': 'add', 'text': b'S\0\0\0'}, {'entry': 4, 'op': 'add', 'text': b'T\0\0\0'}]))
    case('text u16: XOR depends on the index (raw bytes differ at 3 vs 4)', text_encode('u16', [b'S\0\0\0']) != text_encode(
        'u16', [None, b'S\0\0\0'])[-6:])
    try:
        text_apply(g, [{'entry': 1, 'op': 'add', 'text': b'x\0'}])
        case('text: refuses add inside the clean group', False)
    except CodecError:
        case('text: refuses add inside the clean group', True)
    o4 = text_encode('off4', [b'A\0\0\0', b'BB\0\0\0\0\0\0'])
    case('text off4: round trip', text_decode(o4) == ('off4', [b'A\0\0\0', b'BB\0\0\0\0\0\0']) and o4[:4] == b'OFF4')
    # grid-id
    spec = ('grid', 8, 4, (4, '<I'))
    gl = b'HDR0' + struct.pack('<I', 3) + b''.join(struct.pack('<HH', i, 0) for i in (5, 9, 20))
    m = grid_id_merge(spec, gl, {}, [struct.pack('<HH', 12, 1), struct.pack('<HH', 7, 1)], '<H')
    _, rr, _, _, _ = K.grid_parts(spec, m)
    case('grid-id: sorted inserts + count derived', [struct.unpack_from('<H', x)[0] for x in rr] == [5, 7, 9, 12, 20]
         and struct.unpack_from('<I', m, 4)[0] == 5)
    try:
        grid_id_merge(spec, gl, {}, [struct.pack('<HH', 9, 1)], '<H')
        case('grid-id: refuses a duplicate id', False)
    except CodecError:
        case('grid-id: refuses a duplicate id', True)
    # pak-fill
    pk = bytearray(b'menu pak' + b'\0\0' + struct.pack('<HI', 2, 100))
    pk += struct.pack('<II', 32, 4) + struct.pack('<II', 48, 4)
    pk += b'\0' * (32 - len(pk)) + b'AAAA' + b'\0' * 12 + b'BBBB' + b'\0' * 12
    f = pak_fill(bytes(pk), {104: b'SORA', 106: b'TEST'})
    u = K.pak_split(f)
    case('pak-fill: fillers 102, 103, 105 derived, ids contiguous', [k for k, _ in u] == list(range(100, 107)) and
         [len(b) for _, b in u] == [4, 4, 0, 0, 4, 0, 4])
    print('selftest: %s (%d cases)' % ('PASS' if all(ok) else 'FAIL', len(ok)))
    return 0 if all(ok) else 1


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ('prove', 'selftest'):
        sys.exit(__doc__)
    if a[0] == 'selftest':
        sys.exit(selftest())

    def opt(name, default):
        return a[a.index(name) + 1] if name in a else default
    sys.exit(prove(opt('--clean', CLEAN_DEFAULT), opt('--ref', REF_DEFAULT), opt('--pkg', PKG_DEFAULT), '--fast' in a))


if __name__ == '__main__':
    main()
