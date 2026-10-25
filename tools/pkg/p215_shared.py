"""P2.15 shared-table codecs (notes/phase2/P2.15-shared-tables.md, docs/PACKAGE-FORMAT.md §16.4): proof + host test.
READ-ONLY (reads the clean disc and packages/*; writes nothing).

  python3 -I tools/pkg/p215_shared.py prove [--clean ISO] [--sora DIR] [--second DIR]
      For each shared table (brai seco = CPU AI, assist.bin, update_list_param = PP Catalog):
      1 RE-EXPRESS: turn Sora's bytes.v1 rows (sora-C) into identity rows of the new codec (seco.v1 / assist.v1 /
        catalog.v1) and check that clean + those rows = exactly Sora's bytes (so a later Sora package could switch);
      2 LAYERED: Sora's bytes.v1 rows + the second package's identity rows (default packages/testfighter-2, or the
        rows make_testfighter.py --shared would write) through containers.apply_file, in both package orders = same;
      3 the same result with Sora RE-EXPRESSED (both packages identity-keyed) = the layered bytes;
      4 Sora's own part unchanged (his matrix row / assist row + actions / catalog items, in place).
  python3 -I tools/pkg/p215_shared.py selftest [--clean ISO]
      Synthetic owners on the real clean nodes: round trips, order independence (all permutations of 3 packages),
      chains, pads, and planted bugs that each codec must refuse. Exit 0 = PASS.
"""
import itertools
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

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
SORA = os.path.join(ROOT, 'packages/sora-C')
SECOND = os.path.join(ROOT, 'packages/testfighter-2')
NODES = {'brai_seco': 'pkg:battle_non_residing.bin!brai.0',
         'assist_bin': 'pkg:general_archive/main/main.bin!assist.bin',
         'pp_catalog': 'pkg:update_list_param.bin'}
CODEC = {'brai_seco': 'seco.v1', 'assist_bin': 'assist.v1', 'pp_catalog': 'catalog.v1'}


def load_rows(pkg, table):
    p = os.path.join(pkg, 'rows', table + '.json')
    if not os.path.isfile(p):
        return []
    with open(p, encoding='utf-8') as f:
        return json.load(f)['rows']


# ---------------------------------------------------------------- re-express a bytes.v1 result as identity rows
def seco_rows_from(clean, new, ns):
    """identity rows (seco.v1) that turn clean into new, or raise when new is not clean + appends"""
    _, C = K.seco_decode(clean)
    _, S = K.seco_decode(new)
    rows = []
    for f, _ in K.SECO_FIELDS:
        if f in (0x18, 0x24, 0x1a8, 0x1c0, 0x2a4, 0x2b0) + K.SECO_ID_TABLES:
            if not S[f][2].startswith(C[f][2]):
                raise ValueError('table 0x%x: not clean + appended rows' % f)
        elif C[f] != S[f]:
            raise ValueError('table %s changed in place: not expressible' % f)
    ncol = C[0x1b4][1]
    co = struct.unpack('<%dh' % C[0x1a8][1], C[0x1a8][2])
    so = struct.unpack('<%dh' % S[0x1a8][1], S[0x1a8][2])
    for i, o in enumerate(so[len(co):], len(co)):
        if o != K.SECO_PAD:
            rows.append(('owner:%d' % o, S[0x1c0][2][i * 2 * ncol:(i + 1) * 2 * ncol]))
    for tb in K.SECO_ID_TABLES:
        sz = C[tb][0]
        for r in [S[tb][2][i:i + sz] for i in range(len(C[tb][2]), len(S[tb][2]), sz)]:
            rows.append(('0x%x:%d' % (tb, struct.unpack_from('<i', r)[0]), r))
    b24 = S[0x24][2]
    for r in [S[0x18][2][i:i + 16] for i in range(len(C[0x18][2]), len(S[0x18][2]), 16)]:
        st, cn = struct.unpack_from('<hh', r, 0xc)
        rows.append(('set:%d' % struct.unpack_from('<h', r)[0], r + b24[8 * st:8 * (st + cn)]))
    for r in [S[0x2a4][2][i:i + 4] for i in range(len(C[0x2a4][2]), len(S[0x2a4][2]), 4)]:
        st, cn = struct.unpack('<hh', r)
        run = S[0x2b0][2][4 * st:4 * (st + cn)]
        rows.append(('group:%d' % struct.unpack_from('<i', run)[0], run))
    return [{'codec': 'seco.v1', 'key': {'at': k}, 'ns': ns, 'op': 'add', 'raw': v.hex()} for k, v in rows]


def assist_rows_from(clean, new, ns):
    _, cr, ca, ct = K.assist_decode(clean)
    _, sr, sa, st = K.assist_decode(new)
    if ct != st or len(cr) != len(sr):
        raise ValueError('assist: float block / row count changed')
    rows = []
    for a, b in zip(cr, sr):
        if a == b:
            continue
        o = struct.unpack_from('<I', a)[0]
        ids = [sa[s + j] for s, c in K.assist_records(b) for j in range(c)]
        old = [ca[s + j] for s, c in K.assist_records(a) for j in range(c)]
        rows.append({'codec': 'assist.v1', 'key': {'at': o}, 'ns': ns, 'op': 'replace', 'raw': b.hex(),
                     'old_raw': a.hex(), 'fields': {'actions': ids, 'old_actions': old}})
    return rows


def catalog_rows_from(clean, new, ns):
    _, ct, ctail = K.catalog_decode(clean)
    _, sl, stail = K.catalog_decode(new)
    if ctail != stail:
        raise ValueError('catalog: string block changed')
    rows = []
    for t in range(K.CATALOG_TABS):
        cf = {K.catalog_flag(it): it for it in ct[t]}
        prev = None
        for it in sl[t]:
            f = K.catalog_flag(it)
            if f in cf:
                if cf[f] != it:
                    rows.append({'codec': 'catalog.v1', 'key': {'at': f}, 'ns': ns, 'op': 'replace', 'raw': it.hex(),
                                 'old_raw': cf[f].hex()})
            else:
                rows.append({'codec': 'catalog.v1', 'key': {'at': f}, 'ns': ns, 'op': 'add', 'raw': it.hex(),
                             'fields': {'tab': t, 'after': prev}})
            prev = f
        if [K.catalog_flag(x) for x in sl[t] if K.catalog_flag(x) in cf] != [K.catalog_flag(x) for x in ct[t]]:
            raise ValueError('catalog tab %d: clean items removed or moved' % t)
    return rows


FROM = {'brai_seco': seco_rows_from, 'assist_bin': assist_rows_from, 'pp_catalog': catalog_rows_from}


def node_of(nodes, table):
    return nodes.get(NODES[table])


def apply(ns, data, rows):
    return K.apply_node(ns, data, {ns: list(rows)}, set())


# ---------------------------------------------------------------- prove (real packages)
def prove(a):
    import pkg11
    N = pkg11.Nodes(os.path.realpath(a.clean))
    second = a.second
    if second and not os.path.isdir(second):
        second = None
    if second is None:                                   # the rows make_testfighter.py --shared would write
        import make_testfighter as M
        srows = {t: K.resolve_from(rs, N.get) for t, rs in M.shared_rows(N).items()}
        sname = 'make_testfighter.shared_rows (not written)'
    else:
        srows = {t: K.resolve_from(load_rows(second, t), N.get) for t in NODES}
        sname = os.path.relpath(second, ROOT)
    print('second package: %s' % sname)
    bad = 0
    for t, ns in NODES.items():
        clean = node_of(N, t)
        sb = [r for r in load_rows(a.sora, t) if r['ns'] == ns]
        tf = [r for r in srows.get(t, []) if r['ns'] == ns]
        sora = K.apply_bytes(clean, sb)
        ok = []
        # 1 re-express
        try:
            ident = FROM[t](clean, sora, ns)
            re1 = apply(ns, clean, ident)
            ok.append(('re-express Sora as %d %s rows = sora-C bytes' % (len(ident), CODEC[t]), re1 == sora))
        except (ValueError, K.CodecError) as e:
            ident = None
            ok.append(('re-express Sora: %s' % e, False))
        # 2 layered, both orders
        if tf:
            lay = apply(ns, clean, sb + tf)
            lay2 = apply(ns, clean, tf[::-1] + sb[::-1])
            ok.append(('layered Sora bytes.v1 + %d %s rows: both orders same' % (len(tf), CODEC[t]), lay == lay2))
            if ident is not None:
                both = apply(ns, clean, ident + tf)
                both2 = apply(ns, clean, tf[::-1] + ident[::-1])
                ok.append(('Sora re-expressed + second = layered (both orders)', both == lay and both2 == lay))
            ok.append(('Sora part unchanged', sora_kept(t, clean, sora, lay)))
            ok.append(('second package part present', second_present(t, lay, tf)))
            print('  %s: clean %d B, Sora %d B, both %d B' % (t, len(clean), len(sora), len(lay)))
        for what, v in ok:
            print('  %s %s: %s' % ('PASS' if v else 'FAIL', t, what))
            bad += not v
    print('VERDICT: %s' % ('PASS' if not bad else 'FAIL (%d)' % bad))
    return 0 if not bad else 1


def sora_kept(t, clean, sora, both):
    if t == 'brai_seco':
        _, S = K.seco_decode(sora)
        _, B = K.seco_decode(both)
        ncol = S[0x1b4][1]
        so = struct.unpack('<%dh' % S[0x1a8][1], S[0x1a8][2])
        bo = struct.unpack('<%dh' % B[0x1a8][1], B[0x1a8][2])
        for i, o in enumerate(so):
            if o == K.SECO_PAD:
                continue
            j = bo.index(o)
            if S[0x1c0][2][i * 2 * ncol:(i + 1) * 2 * ncol] != B[0x1c0][2][j * 2 * ncol:(j + 1) * 2 * ncol]:
                return False
        return all(B[f][2].startswith(S[f][2]) for f in (0x18, 0x24, 0x2a4, 0x2b0) + K.SECO_ID_TABLES) and all(
            S[f] == B[f] for f, _ in K.SECO_FIELDS if f not in (0x18, 0x24, 0x2a4, 0x2b0, 0x1a8, 0x1c0) + K.SECO_ID_TABLES)
    if t == 'assist_bin':
        _, sr, sa, st = K.assist_decode(sora)
        _, br, ba, bt = K.assist_decode(both)
        bown = {struct.unpack_from('<I', r)[0]: r for r in br}
        return st == bt and ba[:len(sa)] == sa and all(bown.get(struct.unpack_from('<I', r)[0]) == r for r in sr)
    _, sl, _ = K.catalog_decode(sora)
    _, bl, _ = K.catalog_decode(both)
    for t_ in range(K.CATALOG_TABS):
        keep = [x for x in bl[t_] if x in sl[t_]]
        if keep != sl[t_]:
            return False
    return True


def second_present(t, both, rows):
    if t == 'brai_seco':
        _, B = K.seco_decode(both)
        ncol = B[0x1b4][1]
        bo = list(struct.unpack('<%dh' % B[0x1a8][1], B[0x1a8][2]))
        for r in rows:
            kind, v = K.seco_key(r['key']['at'])
            if kind == 'owner':
                j = bo.index(v)
                if B[0x1c0][2][j * 2 * ncol:(j + 1) * 2 * ncol].hex() != r['raw']:
                    return False
        return True
    if t == 'assist_bin':
        _, br, ba, _ = K.assist_decode(both)
        bown = {struct.unpack_from('<I', r)[0]: r for r in br}
        for r in rows:
            row = bown.get(r['key']['at'])
            if row is None or [ba[s + j] for s, c in K.assist_records(row) for j in range(c)] != r['fields']['actions']:
                return False
        return True
    _, bl, _ = K.catalog_decode(both)
    for r in rows:
        items = bl[r['fields']['tab']]
        fl = [K.catalog_flag(x) for x in items]
        i = fl.index(r['key']['at'])
        if r['fields'].get('after') is not None and r['fields']['after'] not in fl[:i]:
            return False
    return True


# ---------------------------------------------------------------- selftest (synthetic rows on the clean nodes)
def selftest(a):
    import pkg11
    N = pkg11.Nodes(os.path.realpath(a.clean))
    res = []

    def check(name, cond):
        res.append((name, bool(cond)))

    def refuses(name, fn):
        try:
            fn()
        except (K.CodecError, ValueError, KeyError):
            res.append((name + ' (refused)', True))
            return
        res.append((name + ' (NOT refused)', False))
    # ---- seco
    ns = NODES['brai_seco']
    c = N.get(ns)
    _, C = K.seco_decode(c)
    check('seco decode/encode round trip', K.seco_encode(*K.seco_decode(c)) == c)
    ncol = C[0x1b4][1]
    m13 = C[0x1c0][2][5 * 2 * ncol:6 * 2 * ncol]                 # owner list index 5 = owner 13
    own = lambda o, raw=m13: {'codec': 'seco.v1', 'key': {'at': 'owner:%d' % o}, 'ns': ns, 'op': 'add', 'raw': raw.hex()}  # noqa: E731
    p33, p34, p35 = [own(33)], [own(34)], [own(35)]
    outs = {apply(ns, c, sum(p, [])) for p in itertools.permutations([p33, p34, p35])}
    check('seco 3 owners, all 6 package orders same bytes', len(outs) == 1)
    one = apply(ns, c, p34)
    _, O = K.seco_decode(one)
    ol = struct.unpack('<%dh' % O[0x1a8][1], O[0x1a8][2])
    check('seco one owner -> odd count -> pad -1 + copy of row 0', ol[-2:] == (34, -1) and
          O[0x1c0][2][-2 * ncol:] == C[0x1c0][2][:2 * ncol])
    two = apply(ns, c, p33 + p34)
    _, O = K.seco_decode(two)
    check('seco two owners -> even -> no pad', struct.unpack('<%dh' % O[0x1a8][1], O[0x1a8][2])[-2:] == (33, 34))
    check('seco pad of a bytes base is dropped (base [.., 33, -1] + 34 = [.., 33, 34])', apply(ns, one, p35) ==
          apply(ns, c, p34 + p35))
    check('seco alignment: every result re-decodes', all(K.seco_decode(x) for x in (one, two)))
    refuses('seco owner already present', lambda: apply(ns, c, [own(13)]))
    refuses('seco matrix row of the wrong size', lambda: apply(ns, c, [own(34, m13[:-2])]))
    refuses('seco same key twice', lambda: apply(ns, c, p34 + p34))
    refuses('seco replace op', lambda: apply(ns, c, [dict(own(34), op='replace', old_raw='')]))
    refuses('seco bad key', lambda: apply(ns, c, [dict(own(34), key={'at': 'owners:34'})]))
    s18 = C[0x18][2][:16]
    st, cn = struct.unpack_from('<hh', s18, 0xc)
    body = C[0x24][2][8 * st:8 * (st + cn)]
    new18 = bytearray(s18)
    struct.pack_into('<h', new18, 0, 300)
    sets = lambda i: {'codec': 'seco.v1', 'key': {'at': 'set:%d' % i}, 'ns': ns, 'op': 'add',  # noqa: E731
                      'raw': (struct.pack('<h', i) + bytes(new18[2:]) + body).hex()}
    r1 = apply(ns, c, [sets(300), sets(301)])
    r2 = apply(ns, c, [sets(301), sets(300)])
    _, O = K.seco_decode(r1)
    b18 = [O[0x18][2][i:i + 16] for i in range(0, len(O[0x18][2]), 16)]
    check('seco sets: order independent + 0x24 start derived', r1 == r2 and
          struct.unpack_from('<h', b18[-2], 0xc)[0] == C[0x24][1] and
          struct.unpack_from('<h', b18[-1], 0xc)[0] == C[0x24][1] + cn)
    refuses('seco set id already in 0x18', lambda: apply(ns, c, [sets(struct.unpack_from('<h', s18)[0])]))
    refuses('seco set count != rows', lambda: apply(ns, c, [dict(sets(300), raw=(struct.pack('<h', 300) + bytes(new18[2:]) + body[:-8]).hex())]))
    idrow = lambda tb, i: {'codec': 'seco.v1', 'key': {'at': '0x%x:%d' % (tb, i)}, 'ns': ns, 'op': 'add',  # noqa: E731
                           'raw': (struct.pack('<i', i) + C[tb][2][4:C[tb][0]]).hex()}
    check('seco id rows 0xc0 / 0xcc order independent', apply(ns, c, [idrow(0xc0, 120), idrow(0xcc, 120), idrow(0xc0, 121)])
          == apply(ns, c, [idrow(0xc0, 121), idrow(0xcc, 120), idrow(0xc0, 120)]))
    refuses('seco id row already present', lambda: apply(ns, c, [idrow(0xc0, struct.unpack_from('<i', C[0xc0][2])[0])]))
    grp = lambda i: {'codec': 'seco.v1', 'key': {'at': 'group:%d' % i}, 'ns': ns, 'op': 'add',  # noqa: E731
                     'raw': struct.pack('<3i', i, i + 1, i + 2).hex()}
    g1, g2 = apply(ns, c, [grp(300), grp(310)]), apply(ns, c, [grp(310), grp(300)])
    _, O = K.seco_decode(g1)
    check('seco groups: order independent + 0x2b0 start derived', g1 == g2 and
          O[0x2a4][2][-8:] == struct.pack('<hhhh', C[0x2b0][1], 3, C[0x2b0][1] + 3, 3))
    refuses('seco group key != first id', lambda: apply(ns, c, [dict(grp(300), key={'at': 'group:301'})]))
    # ---- assist
    ns = NODES['assist_bin']
    c = N.get(ns)
    ver, rws, acts, tail = K.assist_decode(c)
    cloud = rws[12]
    ids = [acts[s + j] for s, cnt in K.assist_records(cloud) for j in range(cnt)]
    arow = lambda o, ids=ids: {'codec': 'assist.v1', 'key': {'at': o}, 'ns': ns, 'op': 'add',  # noqa: E731
                               'raw': (struct.pack('<I', o) + cloud[4:]).hex(), 'fields': {'actions': list(ids)}}
    outs = {apply(ns, c, p) for p in itertools.permutations([arow(34), arow(35), arow(32)])}
    check('assist 3 rows, all orders same', len(outs) == 1)
    out = outs.pop()
    _, orw, oa, ot = K.assist_decode(out)
    on = [struct.unpack_from('<I', r)[0] for r in orw]
    check('assist rows sorted by owner (binary search), owner 32 inserted before 33', on == sorted(on) and 32 in on)
    r34 = orw[on.index(34)]
    check('assist starts derived + actions appended in owner order + floats kept',
          [oa[s + j] for s, cnt in K.assist_records(r34) for j in range(cnt)] == ids and ot == tail and
          oa[:len(acts)] == acts and len(oa) == len(acts) + 12)
    refuses('assist owner already present', lambda: apply(ns, c, [arow(13)]))
    refuses('assist actions count != record counts', lambda: apply(ns, c, [arow(34, ids[:3])]))
    refuses('assist raw owner != key', lambda: apply(ns, c, [dict(arow(34), key={'at': 36})]))
    rep = {'codec': 'assist.v1', 'key': {'at': 13}, 'ns': ns, 'op': 'replace', 'raw': cloud.hex(), 'old_raw': cloud.hex(),
           'fields': {'actions': [1, 2, 3, 4], 'old_actions': ids}}
    rr = apply(ns, c, [rep])
    check('assist replace writes actions in place', K.assist_decode(rr)[2][48:52] == [1, 2, 3, 4] and len(rr) == len(c))
    refuses('assist replace with wrong old_actions', lambda: apply(ns, c, [dict(rep, fields={'actions': [1, 2, 3, 4],
                                                                                         'old_actions': [9, 9, 9, 9]})]))
    odd = bytearray(cloud)
    struct.pack_into('<H', odd, 8 + 2, 2)                     # record 0 count 2 -> 5 actions -> odd list
    refuses('assist odd action count (float block mis-aligned)', lambda: apply(ns, c, [
        {'codec': 'assist.v1', 'key': {'at': 34}, 'ns': ns, 'op': 'add', 'raw': (struct.pack('<I', 34) + odd[4:]).hex(),
         'fields': {'actions': [1, 2, 3, 4, 5]}}]))
    # ---- catalog
    ns = NODES['pp_catalog']
    c = N.get(ns)
    h, tabs, tail = K.catalog_decode(c)
    item = lambda f, new=-1: struct.pack('<I12h', 10, 21, 1, 90, -1, -1, f, new, 2, 1, 64, 1, 64)  # noqa: E731
    cat = lambda f, tab=0, after=925: {'codec': 'catalog.v1', 'key': {'at': f}, 'ns': ns, 'op': 'add',  # noqa: E731
                                       'raw': item(f).hex(), 'fields': {'tab': tab, 'after': after}}
    outs = {apply(ns, c, sum(p, [])) for p in itertools.permutations([[cat(3200)], [cat(3208)], [cat(3216, 4, None)]])}
    check('catalog 3 packages, all orders same', len(outs) == 1)
    out = outs.pop()
    oh, ot, otail = K.catalog_decode(out)
    fl0 = [K.catalog_flag(x) for x in ot[0]]
    i925 = fl0.index(925)
    check('catalog same anchor -> flag order right after it', fl0[i925 + 1:i925 + 3] == [3200, 3208])
    check('catalog end-of-tab add + counts derived + strings kept', K.catalog_flag(ot[4][-1]) == 3216 and
          oh[1] == h[1] + 2 and oh[5] == h[5] + 1 and otail == tail)
    ch = apply(ns, c, [cat(3200), cat(3208, 0, 3200), cat(3204)])
    fl = [K.catalog_flag(x) for x in K.catalog_decode(ch)[1][0]]
    j = fl.index(925)
    check('catalog chain (an add after another add)', fl[j + 1:j + 4] == [3200, 3208, 3204])
    refuses('catalog purchase flag already in the catalog', lambda: apply(ns, c, [cat(925)]))
    refuses('catalog anchor missing', lambda: apply(ns, c, [cat(3200, 0, 9999)]))
    refuses('catalog anchor in another tab', lambda: apply(ns, c, [cat(3200, 1, 925)]))
    refuses('catalog raw flag != key', lambda: apply(ns, c, [dict(cat(3200), key={'at': 3201})]))
    refuses('catalog bad tab', lambda: apply(ns, c, [cat(3200, 7, None)]))
    # ---- layering rules (apply_node)
    ns = NODES['assist_bin']
    c = N.get(ns)
    b1 = {'codec': 'bytes.v1', 'key': {'at': 4}, 'ns': ns, 'op': 'replace', 'old_raw': c[4:8].hex(), 'raw': c[4:8].hex()}
    check('layered: bytes.v1 + assist.v1 applies', apply(ns, c, [b1, arow(34)]) == apply(ns, c, [arow(34)]))
    refuses('layered: assist.v1 on another node', lambda: apply(NODES['pp_catalog'], N.get(NODES['pp_catalog']),
                                                                  [dict(arow(34), ns=NODES['pp_catalog'])]))
    refuses('layered: two identity codecs on one node', lambda: apply(ns, c, [arow(34), dict(cat(3200), ns=ns)]))
    bad = sum(1 for _, v in res if not v)
    for n_, v in res:
        print('%s %s' % ('PASS' if v else 'FAIL', n_))
    print('selftest: %d checks, %d FAIL -> %s' % (len(res), bad, 'PASS' if not bad else 'FAIL'))
    return 0 if not bad else 1


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('prove', 'selftest'))
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--sora', default=SORA)
    ap.add_argument('--second', default=SECOND)
    a = ap.parse_args()
    sys.exit(prove(a) if a.cmd == 'prove' else selftest(a))


if __name__ == '__main__':
    main()
