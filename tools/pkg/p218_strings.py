"""P2.18 / F5 identity codecs (notes/phase2/P2.18-string-codecs.md, docs/PACKAGE-FORMAT.md §16.5): proof + host test.
READ-ONLY (reads the clean disc and packages/*; writes nothing).

  python3 -I tools/pkg/p218_strings.py prove [--clean ISO] [--sora DIR] [--second DIR]
      For each node (the 5 string tables, manual_param = Battle Tips, command_list_param = command charts, acas):
      1 RE-EXPRESS: Sora's bytes.v1 rows (sora-C) as identity rows (strtab.v1 / manual.v1 / cmdlist.v1); clean + those
        rows must be EXACTLY Sora's bytes (so a later Sora package can switch without changing a byte);
      2 LAYERED: Sora's bytes.v1 rows + the second package's identity rows (default packages/testfighter-3, or the
        rows tools/pkg/make_testfighter3.py would write) in both orders = same bytes;
      3 Sora re-expressed + second package = the layered bytes;
      4 every Sora entry unchanged and every second-package entry present (decoded, entry by entry).
  python3 -I tools/pkg/p218_strings.py selftest [--clean ISO]
      Synthetic rows on the real clean nodes: round trips, order independence (all orders of 3 packages), in-place vs
      appended texts, header growth, offset-0 gaps, chains of mains, and planted bugs every codec must refuse.
      Exit 0 = PASS.
  python3 -I tools/pkg/p218_strings.py mutants [--clean ISO]
      Plants 9 bugs in the codec code (a changed copy of containers.py in memory) and runs the selftest on each:
      every one must make it FAIL. Exit 0 = every planted bug caught.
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
SECOND = os.path.join(ROOT, 'packages/testfighter-3')
LANG = 'pkg:general_archive/main/EN/main_lang.bin!'
NODES = [  # (owner_tables rows file, ns, codec)
    ('ability_text', LANG + 'ability.bin', 'strtab.v1'),
    ('item_texts', LANG + 'item.bin', 'strtab.v1'),
    ('item_texts', LANG + 'item_help.bin', 'strtab.v1'),
    ('bgm_names', LANG + 'bgm_name.bin', 'strtab.v1'),
    ('voice_subtitles', 'pkg:general_archive/field/EN/field_lang.bin!battle_voice_name.bin', 'strtab.v1'),
    ('battle_tips', 'pkg:general_archive/main/main.bin!manual_param.bin', 'manual.v1'),
    ('cmd_list', 'pkg:command_list_param.bin', 'cmdlist.v1'),
    ('assist_bin', 'pkg:general_archive/main/main.bin!system.bin!acas', 'acas.v1'),
]


def load_rows(pkg, table):
    p = os.path.join(pkg, 'rows', table + '.json')
    if not os.path.isfile(p):
        return []
    with open(p, encoding='utf-8') as f:
        return json.load(f)['rows']


def apply(ns, data, rows):
    return K.apply_node(ns, data, {ns: list(rows)}, set())


# ---------------------------------------------------------------- decoded views (entry by entry)
def entries(codec, d):
    """-> {identity: bytes} of a node"""
    if codec == 'strtab.v1':
        e = K.text_decode(d)[1] if K.strtab_layout(d) == 'off4' else K.strtab_decode(d)[3]
        return {i: x for i, x in enumerate(e) if x is not None}
    if codec == 'manual.v1':
        return {K.manual_id(r): r for r in K.manual_decode(d)[1]}
    if codec == 'cmdlist.v1':
        return {struct.unpack_from('<H', r)[0]: r for r in K.cmdlist_decode(d)[1]}
    return {struct.unpack_from('<h', r)[0]: r for r in K.acas_decode(d)[1]}


def rows_from(codec, clean, new, ns):
    """identity rows that turn clean into new (raise when new is not expressible)"""
    ce, se = entries(codec, clean), entries(codec, new)
    if any(k not in se for k in ce):
        raise ValueError('entries removed')
    out = []
    for k in sorted(se):
        if k in ce and ce[k] == se[k]:
            continue
        r = {'codec': codec, 'key': {'at': k}, 'ns': ns, 'raw': se[k].hex()}
        if k in ce:
            r['op'] = 'replace'
            if codec == 'strtab.v1':
                r['old_sha256'] = K._sha(ce[k])
            else:
                r['old_raw'] = ce[k].hex()
        else:
            r['op'] = 'add'
        out.append(r)
    if codec == 'manual.v1':                         # adds go at the end in id order: check that is what new has
        n0 = len(K.manual_decode(clean)[1])
        if [K.manual_id(r) for r in K.manual_decode(new)[1][n0:]] != sorted(k for k in se if k not in ce):
            raise ValueError('manual: added rows not at the end in id order')
    return out


# ---------------------------------------------------------------- prove (real packages)
def second_rows(a, N):
    if a.second and os.path.isdir(a.second):
        return os.path.relpath(a.second, ROOT), {t: K.resolve_from(load_rows(a.second, t), N.get) for t, _, _ in NODES}
    import make_testfighter3 as M
    return 'make_testfighter3.f5_rows (not written)', {t: K.resolve_from(rs, N.get) for t, rs in M.f5_rows(N).items()}


def prove(a):
    import pkg11
    N = pkg11.Nodes(os.path.realpath(a.clean))
    sname, srows = second_rows(a, N)
    print('second package: %s' % sname)
    bad = 0
    for t, ns, codec in NODES:
        clean = N.get(ns)
        sb = [r for r in load_rows(a.sora, t) if r['ns'] == ns]
        tf = [r for r in srows.get(t, []) if r['ns'] == ns and r.get('codec') == codec]
        sora = K.apply_bytes(clean, sb) if sb else clean
        ok = []
        name = ns.split('!')[-1].split(':')[-1]
        ident = None
        if sb:
            try:
                ident = rows_from(codec, clean, sora, ns)
                ok.append(('re-express Sora (%d bytes.v1 rows) as %d %s rows = sora-C bytes exactly' % (
                    len(sb), len(ident), codec), apply(ns, clean, ident) == sora))
            except (ValueError, K.CodecError) as e:
                ok.append(('re-express Sora: %s' % e, False))
        if tf:
            lay = apply(ns, clean, sb + tf)
            lay2 = apply(ns, clean, tf[::-1] + sb[::-1])
            ok.append(('layered (Sora + %d %s rows): both orders same bytes' % (len(tf), codec), lay == lay2))
            if ident is not None:
                ok.append(('Sora re-expressed + second = layered (both orders)', apply(ns, clean, ident + tf) == lay
                           and apply(ns, clean, tf[::-1] + ident[::-1]) == lay))
            se, le = entries(codec, sora), entries(codec, lay)
            mine = {r['key']['at'] for r in tf}
            if codec == 'acas.v1':                   # main:N changes other rows' masks on purpose: compare the rest
                strip = lambda r: r[:8] + bytes(8)  # noqa: E731
                kept = all(strip(le[k]) == strip(v) for k, v in se.items())
            else:
                kept = all(le.get(k) == v for k, v in se.items() if k not in mine)
            ok.append(('every Sora (and vanilla) entry not named by the second package unchanged (%d)' % len(
                [k for k in se if k not in mine]), kept))
            added = {k for k in le if k not in se or le[k] != se[k]}
            if codec == 'acas.v1':
                exp = {int(x.split(':')[1]) for x in mine if x.startswith('owner:')}
                ok.append(('second package rows present: %s' % sorted(exp), exp <= set(le) and all(
                    struct.unpack_from('<Q', le[k], 8)[0] >> 34 & 1 for k in le if k != 34)))
            else:
                ok.append(('exactly the second package entries changed: %s' % sorted(mine), added == mine and all(
                    le[r['key']['at']].hex() == r['raw'] for r in tf)))
            print('  %s: clean %d B, Sora %d B, both %d B' % (name, len(clean), len(sora), len(lay)))
        for what, v in ok:
            print('  %s %s: %s' % ('PASS' if v else 'FAIL', name, what))
            bad += not v
    print('VERDICT: %s' % ('PASS' if not bad else 'FAIL (%d)' % bad))
    return 0 if not bad else 1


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

    def u16z(s, al=2):
        b = (s + '\0').encode('utf-16-le')
        return b + b'\0' * ((-len(b)) % al)

    def st(ns, i, s, op='add', old=None, al=2, raw=None):
        r = {'codec': 'strtab.v1', 'key': {'at': i}, 'ns': ns, 'op': op,
             'raw': (raw if raw is not None else u16z(s, al)).hex()}
        if old is not None:
            r['old_sha256'] = K._sha(old)
        return r
    # ---- strtab: round trips (no rows -> the node's own bytes)
    nss = {t: ns for t, ns, c in NODES if c == 'strtab.v1'}
    for ns in [n for _, n, c in NODES if c == 'strtab.v1']:
        c = N.get(ns)
        lay = K.strtab_layout(c)
        if lay == 'off4':
            same = K.text_encode('off4', K.text_decode(c)[1]) == c
        else:
            same = K.strtab_encode_keep(c, K.strtab_decode(c)[3]) == c
        check('strtab %s (%s) round trip' % (ns.split('!')[-1], lay), same)
    ab = LANG + 'ability.bin'
    c = N.get(ab)
    _, hl, bo, e = K.strtab_decode(c)
    p1, p2, p3 = [st(ab, 1083, 'Short', 'replace', e[1083])], [st(ab, 1084, 'A much longer name than before', 'replace',
                                                                    e[1084])], [st(ab, 1400, 'New entry')]
    outs = {apply(ab, c, sum(p, [])) for p in itertools.permutations([p1, p2, p3])}
    check('strtab 3 packages (replace in place / replace appended / add), all 6 orders same bytes', len(outs) == 1)
    out = outs.pop()
    _, hl2, bo2, e2 = K.strtab_decode(out)
    k = len(e2) - len(e)
    check('strtab in place: a shorter text keeps its offset (shifted by the header growth)', bo2[1083] == bo[1083] + 2 * k)
    check('strtab appended: a longer text moves to the end', bo2[1084] > bo2[1083] and bo2[1084] >= len(c))
    check('strtab add 1400: header grows to 1401, ids 1307..1399 = offset 0 (no entry), others unchanged',
          len(e2) == 1401 and all(x is None for x in e2[len(e):1400]) and e2[1400] == u16z('New entry') and
          all(e2[i] == e[i] for i in range(len(e)) if i not in (1083, 1084)))
    one = apply(ab, c, p1)
    check('strtab in place without growth: same size, only that entry changed', len(one) == len(c) and
          K.strtab_decode(one)[3][1083] == u16z('Short') and
          sum(1 for x, y in zip(K.strtab_decode(one)[3], e) if x != y) == 1)
    refuses('strtab add an id the table has', lambda: apply(ab, c, [st(ab, 5, 'x')]))
    refuses('strtab replace an id the table lacks', lambda: apply(ab, c, [st(ab, 5000, 'x', 'replace', b'')]))
    refuses('strtab replace with a wrong old_sha256', lambda: apply(ab, c, [st(ab, 1083, 'x', 'replace', e[1082])]))
    refuses('strtab replace without old_sha256', lambda: apply(ab, c, [st(ab, 1083, 'x', 'replace')]))
    refuses('strtab same id twice (two packages)', lambda: apply(ab, c, p1 + [st(ab, 1083, 'Other', 'replace', e[1083])]))
    refuses('strtab raw without the NUL', lambda: apply(ab, c, [st(ab, 1400, '', raw='Ab'.encode('utf-16-le'))]))
    refuses('strtab odd-length raw (u16 table)', lambda: apply(ab, c, [st(ab, 1400, '', raw=b'\0\0\0')]))
    refuses('strtab delete op', lambda: apply(ab, c, [dict(st(ab, 1083, 'x', old=e[1083]), op='delete')]))
    refuses('strtab on another node (manual_param)', lambda: apply(
        'pkg:general_archive/main/main.bin!manual_param.bin', N.get('pkg:general_archive/main/main.bin!manual_param.bin'),
        [st('pkg:general_archive/main/main.bin!manual_param.bin', 1, 'x')]))
    # layering: an entry Sora's bytes.v1 rows changed cannot be replaced again (the clean guard fails = clash)
    sb = [r for r in load_rows(a.sora, 'ability_text') if r['ns'] == ab]
    check('strtab layered: Sora bytes.v1 + identity rows apply', apply(ab, c, sb + p1 + p3) == apply(
        ab, K.apply_bytes(c, sb), p1 + p3))
    refuses('strtab layered: replace an entry Sora already changed (391)', lambda: apply(
        ab, c, sb + [st(ab, 391, 'x', 'replace', e[391])]))
    bg = LANG + 'bgm_name.bin'
    cb = N.get(bg)
    eb = K.strtab_decode(cb)[3]
    empty = [i for i, x in enumerate(eb) if x is None]
    ob = apply(bg, cb, [st(bg, empty[0], 'Filled')])
    check('strtab add into an empty vanilla slot (bgm_name, offset 0)', K.strtab_decode(ob)[3][empty[0]] == u16z('Filled')
          and len(K.strtab_decode(ob)[3]) == len(eb))
    ih = LANG + 'item_help.bin'
    ci = N.get(ih)
    ei = K.strtab_decode(ci)[3]
    u8 = 'Help text é'.encode('utf-8') + b'\0'
    u8 += b'\0' * (len(u8) % 2)
    oi = apply(ih, ci, [st(ih, len(ei) + 1, '', raw=u8), st(ih, len(ei), '', raw=b'A\0')])
    check('strtab utf8 adds: XOR at the index, file padded to 4, others unchanged',
          K.strtab_decode(oi)[3][len(ei) + 1] == u8 and len(oi) % 4 == 0 and K.strtab_decode(oi)[3][:len(ei)] == ei)
    oj = apply(ih, ci, [st(ih, len(ei), '', raw=b'A\0')])
    check('strtab utf8 one 2-B add: header + entry = 6 B, padded to 4 (+8 B)', len(oj) == len(ci) + 8)
    refuses('strtab utf8 raw not ending in NUL', lambda: apply(ih, ci, [st(ih, len(ei), '', raw=b'AB')]))
    vo = nss['voice_subtitles']
    cv = N.get(vo)
    ev = K.text_decode(cv)[1]
    free = [i for i, x in enumerate(ev) if x is None]
    ov = {apply(vo, cv, sum(p, [])) for p in itertools.permutations([[st(vo, free[0], 'One', al=4)], [st(vo, free[1], 'Two', al=4)],
                                                            [st(vo, len(ev) + 2, 'Grow', al=4)]])}
    check('strtab OFF4: free slots + growth, all orders same, canonical', len(ov) == 1 and
          K.text_encode('off4', K.text_decode(next(iter(ov)))[1]) == next(iter(ov)))
    refuses('strtab OFF4 raw length not a multiple of 4', lambda: apply(vo, cv, [st(vo, free[0], 'On', al=2)]))
    # ---- manual
    mn = 'pkg:general_archive/main/main.bin!manual_param.bin'
    cm = N.get(mn)
    _, mr, _ = K.manual_decode(cm)
    mrow = lambda i, cat=16: {'codec': 'manual.v1', 'key': {'at': i}, 'ns': mn, 'op': 'add', 'raw': (  # noqa: E731
        struct.pack('<bBhhhhh', cat, 1, i, -1, -1, -1, -1) + bytes([186, 187]) + b'\xff' * 8).hex()}
    outs = {apply(mn, cm, sum(p, [])) for p in itertools.permutations([[mrow(203)], [mrow(201)], [mrow(202)]])}
    check('manual 3 packages, all orders same', len(outs) == 1)
    mo = K.manual_decode(outs.pop())[1]
    check('manual adds at the end in id order, count derived, clean rows kept',
          [K.manual_id(r) for r in mo[-3:]] == [201, 202, 203] and mo[:len(mr)] == mr)
    refuses('manual id already in the node', lambda: apply(mn, cm, [mrow(5)]))
    refuses('manual raw id != key', lambda: apply(mn, cm, [dict(mrow(202), key={'at': 204})]))
    refuses('manual wrong row size', lambda: apply(mn, cm, [dict(mrow(202), raw=mrow(202)['raw'][:-2])]))
    check('manual past the vanilla loader room (206 rows: the room word is installer-sized on engine >= 2.8.3)',
          len(K.manual_decode(apply(mn, cm, [mrow(i) for i in range(201, 206)]))[1]) == 206)
    big = [mrow(i) for i in range(201, 201 + K.MANUAL_MAX - len(mr))]
    check('manual exactly MANUAL_MAX rows fit', len(K.manual_decode(apply(mn, cm, big))[1]) == K.MANUAL_MAX)
    refuses('manual more than MANUAL_MAX rows (codec cap)', lambda: apply(mn, cm, big + [mrow(201 + K.MANUAL_MAX)]))
    rep = {'codec': 'manual.v1', 'key': {'at': 5}, 'ns': mn, 'op': 'replace', 'raw': mr[5].hex(), 'old_raw': mr[4].hex()}
    refuses('manual replace with a wrong old_raw', lambda: apply(mn, cm, [rep]))
    sbm = [r for r in load_rows(a.sora, 'battle_tips') if r['ns'] == mn]
    refuses('manual layered: Sora\'s 201 again', lambda: apply(mn, cm, sbm + [mrow(201)]))
    # ---- text.v1 u16 group -> OFF4 (Phase 3 item 2b): the Battle Tips texts (group 2) past 128 KB
    tn = 'pkg:text/EN/mess_pk_customize_common_0.bin#2'
    tg = N.get(tn)
    lay, te = K.text_decode(tg)
    trow = lambda i, n: {'codec': 'text.v1', 'key': {'at': i}, 'ns': tn, 'op': 'add', 'raw': (u16z('T%d' % i) +  # noqa: E731
                                                                                     b'\x20\x00' * n).hex()}
    small = apply(tn, tg, [trow(len(te), 10)])
    check('text u16 group + 1 small entry stays u16', lay == 'u16' and small[:4] != b'OFF4' and
          K.text_decode(small)[1][len(te)] == bytes.fromhex(trow(len(te), 10)['raw']))
    big_rows = [trow(len(te) + k, 4000) for k in range(12)]         # 12 x ~8 KB: past the u16 offsets' 128 KB
    big = apply(tn, tg, big_rows)
    bl, be = K.text_decode(big)
    pad = lambda b: b + bytes(-len(b) % 4)                          # noqa: E731
    check('text u16 group past 128 KB -> OFF4, every entry kept (0-2 pad bytes), same ids',
          bl == 'off4' and len(be) == len(te) + 12 and all((x is None and y is None) or (x is not None and y == pad(x))
                                                            for x, y in zip(te, be)) and
          all(be[len(te) + k] == pad(bytes.fromhex(big_rows[k]['raw'])) for k in range(12)) and
          K.text_encode('off4', be) == big)
    os.environ['DISSIDIA_TEXT_FORCE_OFF4'] = 'customize_common_0'
    try:
        forced = K.apply_text(tn, tg, [])
    finally:
        os.environ.pop('DISSIDIA_TEXT_FORCE_OFF4')
    check('text forced OFF4 (test discs) = the clean entries', K.text_decode(forced)[0] == 'off4' and
          [x is None for x in K.text_decode(forced)[1]] == [x is None for x in te])
    # ---- cmdlist
    cn = 'pkg:command_list_param.bin'
    cc = N.get(cn)
    _, cr, _ = K.cmdlist_decode(cc)
    crec = lambda i: {'codec': 'cmdlist.v1', 'key': {'at': i}, 'ns': cn, 'op': 'add',  # noqa: E731
                      'raw': (struct.pack('<H', i) + cr[0][2:]).hex()}
    outs = {apply(cn, cc, sum(p, [])) for p in itertools.permutations([[crec(0x2201)], [crec(0x2200)], [crec(0x2300)]])}
    check('cmdlist 3 packages, all orders same', len(outs) == 1)
    co = K.cmdlist_decode(outs.pop())[1]
    check('cmdlist adds at the end in id order, count derived, clean records kept',
          [struct.unpack_from('<H', r)[0] for r in co[-3:]] == [0x2200, 0x2201, 0x2300] and co[:len(cr)] == cr)
    refuses('cmdlist ability id already has a record', lambda: apply(cn, cc, [crec(struct.unpack_from('<H', cr[3])[0])]))
    refuses('cmdlist raw id != key', lambda: apply(cn, cc, [dict(crec(0x2200), key={'at': 0x2201})]))
    sbc = [r for r in load_rows(a.sora, 'cmd_list') if r['ns'] == cn]
    refuses('cmdlist layered: Sora\'s 0x2100 again', lambda: apply(cn, cc, sbc + [crec(0x2100)]))
    check('cmdlist layered: Sora bytes.v1 + identity record applies', len(K.cmdlist_decode(apply(
        cn, cc, sbc + [crec(0x2200)]))[1]) == len(cr) + 24)
    # ---- acas
    an = 'pkg:general_archive/main/main.bin!system.bin!acas'
    ca = N.get(an)
    _, ar, _ = K.acas_decode(ca)
    cloud = next(r for r in ar if struct.unpack_from('<h', r)[0] == 13)
    arow = lambda o, mask=None: {'codec': 'acas.v1', 'key': {'at': 'owner:%d' % o}, 'ns': an, 'op': 'add',  # noqa: E731
                                 'raw': (struct.pack('<hh', o, -1) + cloud[4:8] + struct.pack(
                                     '<Q', mask if mask is not None else 0x1ff7ffffe)).hex()}
    amain = lambda o, ex=None: dict({'codec': 'acas.v1', 'key': {'at': 'main:%d' % o}, 'ns': an, 'op': 'add',  # noqa: E731
                                     'raw': ''}, **({'fields': {'except': ex}} if ex else {}))
    outs = {apply(an, ca, sum(p, [])) for p in itertools.permutations([[arow(34), amain(34)], [arow(35), amain(35)],
                                                                       [arow(32, 0xff7ffffe)]])}
    check('acas 3 packages (rows + mains), all 6 orders same', len(outs) == 1)
    ao = K.acas_decode(outs.pop())[1]
    own = [struct.unpack_from('<h', r)[0] for r in ao]
    m = {o: struct.unpack_from('<Q', r, 8)[0] for o, r in zip(own, ao)}
    check('acas rows sorted by owner (32 before 33), count derived', own == sorted(own) and len(ao) == len(ar) + 3)
    check('acas main:34 reaches every row except 34 itself (incl. the other package\'s 35)', all(
        m[o] >> 34 & 1 for o in own if o != 34) and not m[34] >> 34 & 1 and not m[35] >> 35 & 1 and m[34] >> 35 & 1)
    check('acas main bits only OR (vanilla bits kept)', all(m[struct.unpack_from('<h', r)[0]] & struct.unpack_from(
        '<Q', r, 8)[0] == struct.unpack_from('<Q', r, 8)[0] for r in ar))
    ex = K.acas_decode(apply(an, ca, [amain(34, [1, 2])]))[1]
    check('acas main:34 fields.except leaves those rows alone', [struct.unpack_from('<Q', r, 8)[0] >> 34 & 1 for r in ex][:3]
          == [0, 0, 1])
    refuses('acas owner already has a row', lambda: apply(an, ca, [arow(13)]))
    refuses('acas raw owner != key', lambda: apply(an, ca, [dict(arow(34), key={'at': 'owner:36'})]))
    refuses('acas own main bit set (self assist)', lambda: apply(an, ca, [arow(34, 0x1ff7ffffe | 1 << 34)]))
    refuses('acas main:N twice', lambda: apply(an, ca, [amain(34), amain(34)]))
    refuses('acas main of a vanilla owner (5)', lambda: apply(an, ca, [amain(5)]))
    refuses('acas main with raw bytes', lambda: apply(an, ca, [dict(amain(34), raw='00')]))
    refuses('acas bad key', lambda: apply(an, ca, [dict(arow(34), key={'at': 34})]))
    refuses('acas on another node (assist.bin)', lambda: apply(
        'pkg:general_archive/main/main.bin!assist.bin', N.get('pkg:general_archive/main/main.bin!assist.bin'),
        [dict(arow(34), ns='pkg:general_archive/main/main.bin!assist.bin')]))
    # ---- start-equipment preset (existing grid-id.v1 replace on eqpm; data only)
    eq = 'pkg:general_archive/main/main.bin!system.bin!eqpm'
    ce = N.get(eq)
    h, erws, et, ers, _ = K.grid_parts(K.leaf_codec(eq), ce)
    eid = {struct.unpack_from('<H', r)[0]: r for r in erws}
    erep = lambda pid, owner: {'codec': 'grid-id.v1', 'key': {'at': pid}, 'ns': eq, 'op': 'replace',  # noqa: E731
                               'old_raw': eid[pid].hex(),
                               'raw': (struct.pack('<H', pid) + bytes([owner]) + eid[7][3:]).hex()}
    e1 = apply(eq, ce, [erep(77, 35), erep(78, 34)])
    e2 = apply(eq, ce, [erep(78, 34), erep(77, 35)])
    check('eqpm: two packages rewrite Chaos presets 77 / 78 in place, both orders same, size unchanged',
          e1 == e2 and len(e1) == len(ce) and all(76 in eid and x in eid for x in (77, 78)))
    refuses('eqpm: two packages rewrite the same preset 78', lambda: apply(eq, ce, [erep(78, 34), erep(78, 35)]))
    # ---- layering rules
    refuses('layered: two identity codecs on one node', lambda: apply(ab, c, p1 + [dict(mrow(202), ns=ab)]))
    bad = sum(1 for _, v in res if not v)
    for n_, v in res:
        print('%s %s' % ('PASS' if v else 'FAIL', n_))
    print('selftest: %d checks, %d FAIL -> %s' % (len(res), bad, 'PASS' if not bad else 'FAIL'))
    return 0 if not bad else 1


MUTANTS = [  # planted bugs in the codec code (containers.py source): each one must make the selftest FAIL
    ('strtab never writes in place', "if i < n0 and bo[i] and bo[i] not in shared and len(e) <= len(old[i]):",
     "if i < n0 and bo[i] and bo[i] not in shared and len(e) < 0:"),
    ('strtab header growth does not shift old offsets', "offs = [o + 2 * k if o else 0 for o in offs]",
     "offs = [o if o else 0 for o in offs]"),
    ('strtab ignores old_sha256', "if _sha(ents[i]) != r['old_sha256']:", "if False:"),
    ('strtab utf8 file not padded to 4', "return out + b'\\0' * ((-len(out)) % 4)", "return out"),
    ('manual adds in package order', "rws += [raw for _, raw in sorted(adds)]", "rws += [raw for _, raw in adds]"),
    ('manual codec cap off by one', "if len(rws) > MANUAL_MAX:", "if len(rws) > MANUAL_MAX + 1:"),
    ('cmdlist count not derived', "struct.pack_into('<h', head, 0x12, len(recs))",
     "struct.pack_into('<h', head, 0x12, len(recs) - len(adds))"),
    ('acas main:N skips package rows', "if o != v and o not in ex:", "if o != v and o not in ex and o < 33:"),
    ('acas self-assist bit allowed', "if v < ACAS_MAIN and struct.unpack_from('<Q', raw, 8)[0] >> v & 1:", "if False:"),
]


def mutants(a):
    import contextlib
    import io
    import types
    global K
    src = open(K.__file__, encoding='utf-8').read()
    good, bad = K, 0
    for name, old, new in MUTANTS:
        if src.count(old) != 1:
            print('MUTANT %s: snippet not found once (source changed?)' % name)
            bad += 1
            continue
        mod = types.ModuleType('containers_mutant')
        mod.__file__ = good.__file__
        exec(compile(src.replace(old, new), good.__file__, 'exec'), mod.__dict__)
        K = mod
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = selftest(a)
        except Exception:                            # a crash also counts as caught
            rc = 1
        finally:
            K = good
        print('%s mutant: %s' % ('CAUGHT' if rc else 'MISSED', name))
        bad += rc == 0
    print('mutants: %d planted bugs, %d missed -> %s' % (len(MUTANTS), bad, 'PASS' if not bad else 'FAIL'))
    return 0 if not bad else 1


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('prove', 'selftest', 'mutants'))
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--sora', default=SORA)
    ap.add_argument('--second', default=SECOND)
    a = ap.parse_args()
    sys.exit({'prove': prove, 'selftest': selftest, 'mutants': mutants}[a.cmd](a))


if __name__ == '__main__':
    main()
