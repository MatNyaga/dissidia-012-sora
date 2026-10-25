"""Container codecs + row apply for fighter packages (P1.2 extractor, P1.3/P1.5 installers). Pure functions on bytes;
never opens an ISO. docs/PACKAGE-FORMAT.md §7 + the codec registry below (spec §14 "row sizes / codecs per table").

A rows/<table>.json row edits one NODE of a PACKAGE (or ISO) file, named by its ns:
  pkg:<path>                       the file itself
  pkg:<path>!<member>              MPK member (by name) | ARC chunk (by tag; a repeated tag = tag.N, N-th occurrence)
                                   | collection_param section (sec0..sec8)
  pkg:<path>#<g>                   mess pak group g (text group)
Every row key is {"at": X}. What X means depends on the node's codec:
  container  mpk  : X = member name   (add / replace / delete a whole member)
             arc  : X = chunk key     (replace a whole chunk)
             pak  : X = entry id      (menu pak picture etc.; add / replace / delete a whole entry)
             sections: X = section key
  leaf       grid : X = row index ("hdr" / "tail" = the bytes before / after the rows).
                    replace / patch / delete use the CLEAN row index, add uses the FINAL row index (apply: patches and
                    replaces, then deletes, then adds in ascending final index). Row-count fields named in the registry
                    are derived (rewritten from the row count), so they never appear in a row.
             bytes: X = byte offset in the CLEAN node; replace = old_raw -> raw (lengths may differ), add = insert raw,
                    delete = remove old_raw. Edits never overlap; applied from the highest offset down.
  any container node: X = "layout" (op replace) = layout pin: the exact non-member bytes of the reference container
                    (index table, gaps, filler, tail). Used only where the canonical re-encoder of that container kind
                    does not reproduce today's bytes (history-dependent filler / in-place writes). Guard: old_raw = the
                    skeleton of the CANONICAL re-encode of the new member list (so it also proves the members are the
                    expected ones); raw replaces it. Makes the container single-package in layout A.
Canonical re-encoders (no pin): mpk = header + entry table + names, members 16-aligned, end padded to 16
(tools/scripts/mpk.py / spot33_museum.mpk_add); arc = per ARC_RULES (pack4 = spot33_save.arc_join, grow16 =
arcfile.py); pak = header + table, first entry 16-aligned, entries 16-aligned, zero filler, zero-size entries offset 0,
end padded to 16; sections = 20 x u16 header (2, 9, counts, sizes) + sections back to back.

Format 1.1 (P2.8, docs/PACKAGE-FORMAT.md §16): a row may carry "codec"; the key stays {"at": X} but X is the row's
IDENTITY, and counts / offsets / final indexes / fillers are derived from the clean node + ALL rows (any package):
  odir.v1      system.bin amas / chrl (owner directories)   X = owner; op add, raw = the owner's entry list
  acab.v1      system.bin acab                               X = owner; op add, fields {"share": other owner} (raw "")
                                                             or raw = own list + fields {"n": count}
  text.v1      mess-pak text group (u16 or OFF4 layout)      X = entry index; raw = PLAIN entry bytes (the XOR from
                                                             the final index is applied here); replace / delete are
                                                             guarded by old_sha256 (sha256 of the clean plain entry)
  grid-id.v1   sorted grids (ablt / eqpm u16 id, objentry s16)  X = the row id; add inserts in id order; replace /
                                                             patch address the clean row with that (unique) id
  positional.v1  grids where the index is the identity       X = final row index (an allocated position >= clean
                 (bgm_entry, item, uicn, jobp, eqpm, sections) count); adds must be dense (a gap = refused, open)
  append.v1    VOLD lists (one row per other fighter)        X = "owner:k"; appended after the clean rows in
                                                             (owner, k) order
  pak-fill.v1  menu picture pack entries                     X = absolute picture id; size-0 filler entries that
                                                             keep the ids contiguous are derived, never shipped
  bytes.v1     a bytes leaf without an identity codec yet    X = byte offset in the clean node (1.0 meaning); ONE
                                                             editor per ns (validate.py)
Shared tables (P2.15, notes/phase2/P2.15-shared-tables.md, docs/PACKAGE-FORMAT.md §16.4): identity codecs for three
bytes leaves, so several packages can add their own rows and the result does not depend on package order:
  seco.v1      battle_non_residing.bin brai seco (CPU AI)    X = "owner:N" (matrix row), "set:ID" (brain set + its
                                                             0x24 rows), "0xc0:ID" / "0xcc:ID" / "0xb4:ID" / "0xf0:ID"
                                                             (id rows), "group:ID" (style group: 0x2a4 entry + 0x2b0
                                                             run); counts, 0x24 / 0x2b0 start indexes and the owner
                                                             pad (-1, keeps 4-B alignment) are derived
  assist.v1    main.bin assist.bin                           X = owner; raw = the 104-B row, fields.actions = the
                                                             action ids of its 4 records (start indexes derived; rows
                                                             kept sorted by owner = the game's binary search)
  catalog.v1   update_list_param.bin (PP Catalog)            X = the item's purchase flag (unique on the catalog);
                                                             add: fields {tab, after: flag of the item it follows, or
                                                             none = end of the tab}; tab counts derived
These three may share a node with ONE package's bytes.v1 rows (a package made before the codec, e.g. sora-C): the
bytes.v1 rows apply to the clean node first (their offsets are clean offsets), the identity rows then apply to that
result. Which package comes first never matters: the order is codec layer, then key.
String tables etc. (P2.18 / F5, notes/phase2/P2.18-string-codecs.md, docs/PACKAGE-FORMAT.md §16.5), same rules:
  strtab.v1    main_lang ability / item / item_help / bgm_name, X = entry index (text id); raw = PLAIN entry; add an
               field_lang battle_voice_name (string tables)   absent id (gaps = offset 0) or replace with old_sha256 of
                                                             the clean entry; u16 / UTF8 keep the layout, OFF4 canonical
  manual.v1    main.bin manual_param.bin (Battle Tips)       X = row id (s16 +2); adds appended in id order; <= 205 rows
  cmdlist.v1   command_list_param.bin (command charts)       X = ability id (u16 +0); adds appended in id order
  acas.v1      system.bin acas (CPU random assist)           X = "owner:N" (16-B row, owner order) or "main:N" (bit N
                                                             of every row's u64 main-fighter mask, except N's own row)
strtab / manual / cmdlist layer over ONE package's bytes.v1 rows like the P2.15 three; acas.v1 has no bytes layer.
"""
import os
import re
import struct

# ---------------------------------------------------------------- registry
# leaf codecs by ns regex (lower case). grid = (header bytes, row size, count field (offset, struct fmt) or None)
LEAVES = [
    (r'main\.bin!objentry\.bin$', ('grid', 8, 68, (4, '<I'))),
    (r'main\.bin!mapentry\.bin$', ('grid', 8, 92, (4, '<I'))),      # S2 (stages): u32 version 9, u32 count, 92-B rows
    (r'main\.bin!bgm_entry\.bin$', ('grid', 16, 44, (8, '<I'))),
    (r'main\.bin!manual_param\.bin$', ('bytes',)),
    (r'main\.bin!assist\.bin$', ('bytes',)),
    (r'system\.bin!chrp$', ('grid', 8, 144, (4, '<I'))),
    (r'system\.bin!ablt$', ('grid', 16, 40, (8, '<I'))),
    (r'system\.bin!item$', ('grid', 16, 104, (8, '<I'))),
    (r'system\.bin!eqpm$', ('grid', 8, 126, (4, '<I'))),
    (r'system\.bin!jobp$', ('grid', 8, 112, (4, '<I'))),
    (r'system\.bin!uicn$', ('grid', 4, 8, (2, '<H'))),
    (r'system\.bin!grwp$', ('grid', 8, 28, (4, '<I'))),       # Max CP growth: u32 3, u32 count, 0x1C rows (RC3, spot33_grwp)
    (r'system\.bin!(chrl|amas|acab|eqaa)$', ('bytes',)),
    (r'^pkg:battle_non_residing\.bin!brai\.0$', ('bytes',)),
    (r'^pkg:voice/[a-z]+/voice_load_p_[a-z0-9]+\.bin$', ('grid', 16, 24, (8, '<I'))),
    (r'^pkg:voice/[a-z]+/voice_load_parameter\.mpk!voice_load_p_[a-z0-9]+\.bin$', ('grid', 16, 24, (8, '<I'))),  # Museum VOLD copies
    (r'^pkg:collection_param\.bin!sec[0-8]$', ('grid-sec',)),
    (r'^pkg:collection_param\.bin!tail$', ('bytes',)),
    (r'^pkg:(command_list_param|update_list_param)\.bin$', ('bytes',)),
    (r'main_lang\.bin!(bgm_name|ability|item|item_help)\.bin$', ('bytes',)),
    (r'field_lang\.bin!battle_voice_name\.bin$', ('bytes',)),
    (r'#[0-9]+$', ('bytes',)),                       # mess pak text group
]
# containers that are descended by structure (path regex -> kind); others by magic
CONTAINERS = [(r'^pkg:collection_param\.bin$', 'sections')]
# ARC re-encode rule per ns (default grow16 = arcfile.py: grown chunks padded so growth is a multiple of 16)
ARC_RULES = [(r'main\.bin!system\.bin$', 'pack4')]
# MPK members / pak entries that are opaque (never descended; replaced whole): anything without a leaf codec


def leaf_codec(ns):
    low = ns.lower()
    for rx, spec in LEAVES:
        if re.search(rx, low):
            return spec
    return None


def kind_of(ns, data):
    low = ns.lower()
    for rx, k in CONTAINERS:
        if re.search(rx, low):
            return k
    if data[:4] == b'MPK ':
        return 'mpk'
    if data[:4] == b'ARC\x01':
        return 'arc'
    if data[:8] in (b'mess pak', b'menu pak'):
        return 'pak'
    spec = leaf_codec(ns)
    if spec:
        return spec[0]
    return None


def arc_rule(ns):
    for rx, r in ARC_RULES:
        if re.search(rx, ns.lower()):
            return r
    return 'grow16'


# ---------------------------------------------------------------- containers: split / join / skeleton
def _pad(n, a):
    return (-n) % a


def mpk_split(d):
    count, = struct.unpack_from('<I', d, 8)
    out = []
    for i in range(count):
        noff, doff, size, _ = struct.unpack_from('<IIII', d, 16 + 16 * i)
        name = d[noff:d.index(b'\0', noff)].decode('ascii')
        out.append((name, d[doff:doff + size]))
    return out


def mpk_index(d):
    count, = struct.unpack_from('<I', d, 8)
    return [struct.unpack_from('<II', d, 16 + 16 * i + 4) for i in range(count)], 16 + 16 * count


def mpk_join(clean, units):
    head = bytearray(clean[:16])
    struct.pack_into('<I', head, 8, len(units))
    table = bytearray(16 * len(units))
    names, noffs = bytearray(), []
    base = 16 + len(table)
    for n, _ in units:
        noffs.append(base + len(names))
        names += n.encode('ascii') + b'\0'
    out = head + table + names
    for i, (n, blob) in enumerate(units):
        out += b'\0' * _pad(len(out), 16)
        struct.pack_into('<IIII', out, 16 + 16 * i, noffs[i], len(out), len(blob), 0)
        out += blob
    out += b'\0' * _pad(len(out), 16)
    return bytes(out)


def arc_keys(d):
    count, = struct.unpack_from('<I', d, 4)
    tags = [struct.unpack_from('<4s', d, 16 + 16 * i + 4)[0].decode('latin-1') for i in range(count)]
    seen, keys = {}, []
    for t in tags:
        if tags.count(t) > 1:
            keys.append('%s.%d' % (t, seen.get(t, 0)))
            seen[t] = seen.get(t, 0) + 1
        else:
            keys.append(t)
    return keys


def arc_split(d):
    count, = struct.unpack_from('<I', d, 4)
    keys = arc_keys(d)
    out = []
    for i in range(count):
        _, _, o, z = struct.unpack_from('<I4sII', d, 16 + 16 * i)
        out.append((keys[i], d[o:o + z]))
    return out


def arc_index(d):
    count, = struct.unpack_from('<I', d, 4)
    return [struct.unpack_from('<II', d, 16 + 16 * i + 8) for i in range(count)], 16 + 16 * count


def arc_join(clean, units, rule):
    count, = struct.unpack_from('<I', clean, 4)
    ents = [list(struct.unpack_from('<I4sII', clean, 16 + 16 * i)) for i in range(count)]
    keys = arc_keys(clean)
    if [k for k, _ in units] != keys:
        raise ValueError('ARC chunk list changed (add/remove of chunks is not supported)')
    body = {k: b for k, b in units}
    if rule == 'pack4':
        out = bytearray(clean[:16 + 16 * count])
        pos = 16 + 16 * count
        for i in range(count):
            blob = body[keys[i]]
            pad = _pad(len(blob), 4) if i < count - 1 else 0
            struct.pack_into('<I4sII', out, 16 + 16 * i, ents[i][0], ents[i][1], pos, len(blob))
            out += blob + b'\0' * pad
            pos += len(blob) + pad
        return bytes(out)
    # grow16 (arcfile.py ArcFile.save): chunks in offset order, original gaps kept, a grown chunk is followed by
    # (-growth) % 16 zero bytes so later chunks keep their alignment
    order = sorted(range(count), key=lambda i: ents[i][2])
    out, pos = bytearray(), 0
    new = [e[:] for e in ents]
    for i in order:
        _, _, off, size = ents[i]
        out += clean[pos:off]
        blob = body[keys[i]]
        grow = len(blob) - size
        if grow < 0:
            raise ValueError('ARC chunk %s shrinks (grow16 cannot encode)' % keys[i])
        new[i][2], new[i][3] = len(out), len(blob)
        out += blob + b'\0' * (_pad(grow, 16) if grow else 0)
        pos = off + size
    out += clean[pos:]
    for i, e in enumerate(new):
        struct.pack_into('<I4sII', out, 16 + 16 * i, *e)
    return bytes(out)


def pak_split(d):
    cnt, base = struct.unpack_from('<HI', d, 10)
    out = []
    for i in range(cnt):
        o, z = struct.unpack_from('<II', d, 16 + 8 * i)
        out.append((base + i, d[o:o + z]))
    return out


def pak_index(d):
    cnt, = struct.unpack_from('<H', d, 10)
    return [struct.unpack_from('<II', d, 16 + 8 * i) for i in range(cnt)], 16 + 8 * cnt


def pak_join(clean, units):
    base, = struct.unpack_from('<I', clean, 12)
    ids = [k for k, _ in units]
    if ids != list(range(base, base + len(units))):
        raise ValueError('pak entry ids not contiguous from the base id')
    head = bytearray(clean[:16])
    struct.pack_into('<H', head, 10, len(units))
    out = head + bytearray(8 * len(units))
    for i, (_, blob) in enumerate(units):
        if not blob:
            continue
        out += b'\0' * _pad(len(out), 16)
        struct.pack_into('<II', out, 16 + 8 * i, len(out), len(blob))
        out += blob
    out += b'\0' * _pad(len(out), 16)
    return bytes(out)


SEC_HDR = 40


def sec_split(d):
    h = struct.unpack_from('<20H', d, 0)
    if h[0] != 2 or h[1] != 9:
        raise ValueError('collection_param header %r' % (h[:2],))
    out, pos = [], SEC_HDR
    for i in range(9):
        out.append(('sec%d' % i, d[pos:pos + h[11 + i]]))
        pos += h[11 + i]
    if pos > len(d):
        raise ValueError('collection_param sections end at %d, file %d' % (pos, len(d)))
    out.append(('tail', d[pos:]))                    # bytes after section 8 (kept as they are)
    return out


def sec_rowsize(clean, key):
    h = struct.unpack_from('<20H', clean, 0)
    i = int(key[3:])
    return h[11 + i] // h[2 + i] if h[2 + i] else None


def sec_join(clean, units):
    h = list(struct.unpack_from('<20H', clean, 0))
    for i, (k, blob) in enumerate(units):
        if k == 'tail':
            continue
        rs = sec_rowsize(clean, k)
        if rs is None or len(blob) % rs:
            raise ValueError('section %s: %d B is not a whole number of %s-B rows' % (k, len(blob), rs))
        h[2 + i], h[11 + i] = len(blob) // rs, len(blob)
    return struct.pack('<20H', *h) + b''.join(b for _, b in units)


SPLIT = {'mpk': mpk_split, 'arc': arc_split, 'pak': pak_split, 'sections': sec_split}
INDEX = {'mpk': mpk_index, 'arc': arc_index, 'pak': pak_index}


def join(kind, ns, clean, units):
    """canonical re-encode of a container from its (new) member list"""
    if kind == 'mpk':
        return mpk_join(clean, units)
    if kind == 'arc':
        return arc_join(clean, units, arc_rule(ns))
    if kind == 'pak':
        return pak_join(clean, units)
    if kind == 'sections':
        return sec_join(clean, units)
    raise ValueError(kind)


def skeleton(kind, data):
    """non-member bytes of a container in file order (index table, gaps, filler, tail)"""
    idx, hlen = INDEX[kind](data)
    cover = bytearray(len(data))
    cover[:hlen] = b'\0' * hlen
    for o, z in idx:
        if z:
            cover[o:o + z] = b'\1' * z
    return bytes(b for b, c in zip(data, cover) if not c)


def join_pinned(kind, skel, units):
    """container = skeleton (its index table names every member's offset/size) + member bytes at those offsets"""
    blobs = [b for _, b in units]
    if kind == 'mpk':
        n = len(blobs)
        hlen = 16 + 16 * n
        idx = [struct.unpack_from('<II', skel, 16 + 16 * i + 4) for i in range(n)]
    elif kind == 'arc':
        n = len(blobs)
        hlen = 16 + 16 * n
        idx = [struct.unpack_from('<II', skel, 16 + 16 * i + 8) for i in range(n)]
    elif kind == 'pak':
        n = len(blobs)
        hlen = 16 + 8 * n
        idx = [struct.unpack_from('<II', skel, 16 + 8 * i) for i in range(n)]
    else:
        raise ValueError('no layout pin for %s' % kind)
    cover = {}
    for (o, z), b in zip(idx, blobs):
        if z != len(b):
            raise ValueError('layout pin: member size %d != %d' % (len(b), z))
        for j in range(z):
            if cover.get(o + j, b[j]) != b[j]:
                raise ValueError('layout pin: overlapping members disagree')
        if z:
            cover.update(zip(range(o, o + z), b))
    total = len(skel) + len(cover)
    out = bytearray(total)
    s = 0
    for p in range(total):
        if p in cover:
            out[p] = cover[p]
        else:
            out[p] = skel[s]
            s += 1
    if s != len(skel) or bytes(out[:hlen]) != skel[:hlen]:
        raise ValueError('layout pin does not fit the members')
    return bytes(out)


# ---------------------------------------------------------------- leaves
def grid_parts(spec, data, rs=None):
    if spec[0] == 'grid-sec':
        hdr, row, cnt = 0, rs, None
    else:
        _, hdr, row, cnt = spec
    n = (len(data) - hdr) // row if cnt is None else struct.unpack_from(cnt[1], data, cnt[0])[0]
    rows = [data[hdr + i * row:hdr + (i + 1) * row] for i in range(n)]
    head = bytearray(data[:hdr])
    if cnt is not None:
        struct.pack_into(cnt[1], head, cnt[0], 0)          # derived field: never part of a header edit
    return bytes(head), rows, data[hdr + n * row:], row, cnt


def grid_join(spec, head, rows, tail, rs=None):
    h = bytearray(head)
    if spec[0] != 'grid-sec' and spec[3] is not None:
        struct.pack_into(spec[3][1], h, spec[3][0], len(rows))
    return bytes(h) + b''.join(rows) + tail


def apply_grid(spec, data, rows, rs=None):
    head, rws, tail, row, cnt = grid_parts(spec, data, rs)
    head = bytearray(head)
    keep = list(rws)
    dels, adds = set(), []
    for r in rows:
        at, op = r['key']['at'], r['op']
        if at == 'hdr' or at == 'tail':
            buf = head if at == 'hdr' else bytearray(tail)
            if op == 'patch':
                o, old, new = r['offset'], bytes.fromhex(r['old']), bytes.fromhex(r['new'])
                if bytes(buf[o:o + len(old)]) != old:
                    raise ValueError('%s %s: old bytes do not match' % (r['ns'], at))
                buf[o:o + len(old)] = new
            elif op == 'replace':
                if bytes(buf) != bytes.fromhex(r['old_raw']):
                    raise ValueError('%s %s: old_raw does not match' % (r['ns'], at))
                buf = bytearray(bytes.fromhex(r['raw']))
            else:
                raise ValueError('%s %s: op %s' % (r['ns'], at, op))
            if at == 'hdr':
                head = buf
            else:
                tail = bytes(buf)
            continue
        if op == 'add':
            adds.append((at, bytes.fromhex(r['raw'])))
            continue
        if not 0 <= at < len(keep):
            raise ValueError('%s row %s: no such clean row' % (r['ns'], at))
        cur = rws[at]
        if op == 'replace':
            if cur != bytes.fromhex(r['old_raw']):
                raise ValueError('%s row %d: old_raw does not match' % (r['ns'], at))
            keep[at] = bytes.fromhex(r['raw'])
        elif op == 'patch':
            o, old, new = r['offset'], bytes.fromhex(r['old']), bytes.fromhex(r['new'])
            if cur[o:o + len(old)] != old:
                raise ValueError('%s row %d: old bytes do not match' % (r['ns'], at))
            keep[at] = cur[:o] + new + cur[o + len(new):]
        elif op == 'delete':
            if cur != bytes.fromhex(r['old_raw']):
                raise ValueError('%s row %d: old_raw does not match' % (r['ns'], at))
            dels.add(at)
    out = [b for i, b in enumerate(keep) if i not in dels]
    tail_ok = any(re.search(rx, str(rows[0].get('ns', '')).lower()) for rx in GRID_TAIL_APPEND) if rows else False
    for at, raw in sorted(adds, key=lambda x: x[0]):
        if at > len(out):
            if not tail_ok:
                raise ValueError('add at %d past the end (%d rows)' % (at, len(out)))
            at = len(out)                       # Phase 3 P3.4: owner-indexed table, a gap below -> appended in order
        out.insert(at, raw)
    for b in out:
        if len(b) != row:
            raise ValueError('row of %d B in a %d-B table' % (len(b), row))
    return grid_join(spec, bytes(head), out, tail, rs)


def apply_bytes(data, rows):
    eds = sorted(rows, key=lambda r: r['key']['at'], reverse=True)
    buf = bytearray(data)
    prev = None
    for r in eds:
        at, op = r['key']['at'], r['op']
        old = bytes.fromhex(r.get('old_raw', ''))
        if prev is not None and at + len(old) > prev:
            raise ValueError('%s: byte edits overlap at %d' % (r['ns'], at))
        if bytes(buf[at:at + len(old)]) != old:
            raise ValueError('%s @%d: old bytes do not match' % (r['ns'], at))
        new = bytes.fromhex(r['raw']) if op in ('add', 'replace') else b''
        if op not in ('add', 'replace', 'delete'):
            raise ValueError('%s: op %s in a bytes node' % (r['ns'], op))
        buf[at:at + len(old)] = new
        prev = at
    return bytes(buf)


# ---------------------------------------------------------------- apply a whole file
def node_children(kind, ns, data):
    """-> (units, {child ns: unit key}) for a container node"""
    units = SPLIT[kind](data)
    if kind == 'pak' and data[:8] == b'mess pak':
        return units, {'%s#%d' % (ns, k): k for k, _ in units}
    if kind == 'pak':
        return units, {}                              # menu pak entries are opaque pictures
    return units, {'%s!%s' % (ns, k): k for k, _ in units}


# ---------------------------------------------------------------- format 1.1 identity codecs (P2.8)
TEXT_KEY = bytes.fromhex('57a6bfc833009a5727f24c4ba7367d929d73ce8498edab90285e4284b132da2d')   # voice_text.KEY
# Phase 3 P3.4 (2026-10-23, Phase 3 helper): owner-indexed grids where a package row of owner o is added at index
# o - 1 and owners may be missing below it (chrp: rows sorted by owner, read by binary search FUN_088B7080): an add
# past the current end is appended, adds keep their index order (= owner order). Other grids still refuse it.
GRID_TAIL_APPEND = (r'system\.bin!chrp$',)
GRID_ID = [(r'system\.bin!ablt$', '<H'), (r'main\.bin!objentry\.bin$', '<h'), (r'system\.bin!eqpm$', '<H'),
           (r'main\.bin!mapentry\.bin$', '<I')]          # S2: mapentry rows sorted by the u32 map id (binary search)
CODECS_11 = ('odir.v1', 'acab.v1', 'text.v1', 'grid-id.v1', 'positional.v1', 'append.v1', 'pak-fill.v1', 'bytes.v1',
             'seco.v1', 'assist.v1', 'catalog.v1',
             'strtab.v1', 'manual.v1', 'cmdlist.v1', 'acas.v1')          # P2.18 (F5)


class CodecError(ValueError):
    pass


def _sha(b):
    import hashlib
    return hashlib.sha256(b or b'').hexdigest()


# ---- format 1.1 (P2.9, notes/phase2/P2.9-build.md): row bytes named by where they sit on the CLEAN disc ----------
FROM_FIELDS = ('raw_from', 'old_from', 'set')


class CleanNodes:
    """clean node bytes by ns ('pkg:<PACKAGE path>' + '!member' / '#index' steps), from file(path) -> bytes"""

    def __init__(self, file):
        self.file, self.cache = file, {}

    def get(self, ns):
        if ns in self.cache:
            return self.cache[ns]
        m = re.match(r'^(.*)([!#])([^!#]+)$', ns)
        if not m:
            if not ns.startswith('pkg:'):
                raise CodecError('%s: only pkg: nodes can be named by raw_from / old_from' % ns)
            d = self.file(ns[4:])
        else:
            parent, sep, name = m.groups()
            pd = self.get(parent)
            kind = kind_of(parent, pd)
            if kind not in SPLIT:
                raise CodecError('%s: %s is not a container' % (ns, parent))
            units = dict(SPLIT[kind](pd))
            k = int(name) if (sep == '#' or kind == 'pak') else name
            if k not in units:
                raise CodecError('%s: no member %r on the clean disc' % (ns, k))
            d = units[k]
        self.cache[ns] = d
        return d


def resolve_from(rows, node):
    """rows whose raw / old_raw are taken at install time from the CLEAN disc ('raw_from' / 'old_from' =
    {ns, off, len, sha256}: the bytes [off, off + len) of that clean node, sha256-guarded) and 'set' = [[offset, hex],
    ...] = the package's own bytes written over the copied raw (an owner number, an id, a key string). node(ns) -> the
    clean node bytes. -> new row dicts with raw / old_raw filled and the three fields removed (other rows unchanged).
    Nothing of the copied bytes is in the package: a fighter made from game data the player owns ships only where it
    is (P2.9 test fighter)."""
    out = []
    for r in rows:
        if not any(k in r for k in FROM_FIELDS):
            out.append(r)
            continue
        r = dict(r)
        for fld, dst in (('raw_from', 'raw'), ('old_from', 'old_raw')):
            f = r.pop(fld, None)
            if f is None:
                continue
            if dst in r:
                raise CodecError('%s %r: both %s and %s' % (r.get('ns'), r.get('key'), fld, dst))
            d = node(f['ns'])
            b = d[f['off']:f['off'] + f['len']]
            if len(b) != f['len'] or _sha(b) != f['sha256']:
                raise CodecError('%s %r: %s %s [%d, +%d) is not the expected clean bytes (sha256 guard)' % (
                    r.get('ns'), r.get('key'), fld, f['ns'], f['off'], f['len']))
            r[dst] = b.hex()
        st = r.pop('set', None)
        if st:
            if 'raw' not in r:
                raise CodecError('%s %r: set without raw / raw_from' % (r.get('ns'), r.get('key')))
            b = bytearray.fromhex(r['raw'])
            for off, hx in st:
                v = bytes.fromhex(hx)
                if off < 0 or off + len(v) > len(b):
                    raise CodecError('%s %r: set at %d (+%d) past the row (%d B)' % (r.get('ns'), r.get('key'), off,
                                                                                  len(v), len(b)))
                b[off:off + len(v)] = v
            r['raw'] = b.hex()
        out.append(r)
    return out


def odir_decode(d):
    n, = struct.unpack_from('<I', d, 8)
    rows = [struct.unpack_from('<IIII', d, 16 + 16 * i) for i in range(n)]
    owners = [r[0] for r in rows]
    if owners != sorted(owners) or len(set(owners)) != n:
        raise CodecError('odir: owners not sorted / unique')
    first = 16 + 16 * n
    if rows and min(r[2] for r in rows) != first:
        raise CodecError('odir: data does not start right after the row table')
    return {'head': d[:16], 'rows': rows, 'data': d[first:], 'lists': {r[0]: d[r[2]:r[2] + 8 * r[1]] for r in rows}}


def odir_encode(clean, adds):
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
    by = {e[0] for e in c['ents']}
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


def _txor(b, lid, base):
    return bytes(c ^ TEXT_KEY[(2 * lid + base + j) % 32] for j, c in enumerate(b))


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
            out.append(_txor(g[4 * o + 4:4 * o + 4 + ln], lid, 20))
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
        out.append(_txor(g[p + 2:p + 2 + ln], lid, 18))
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
            body += struct.pack('<I', len(e)) + _txor(e, lid, 20)
        return b'OFF4' + struct.pack('<I', n) + struct.pack('<%dI' % n, *offs) + bytes(body)
    n = len(ents)
    out = bytearray(2 * (n + 1))
    struct.pack_into('<H', out, 0, n)
    for lid, e in enumerate(ents, 1):
        if e is None:
            continue
        out += b'\0' * (len(out) % 2)
        if len(out) // 2 > 0xFFFF:
            raise CodecError('text u16: group too big for u16 word offsets')
        struct.pack_into('<H', out, 2 * lid, len(out) // 2)
        out += struct.pack('<H', len(e)) + _txor(e, lid, 18)
    out += b'\0' * (len(out) % 2)
    return bytes(out)


def apply_text(ns, data, rows):
    layout, ents = text_decode(data)
    ents = list(ents)
    n0 = len(ents)
    adds = {}
    for r in rows:
        i, op = r['key']['at'], r['op']
        if not isinstance(i, int):
            raise CodecError('%s: text.v1 key at must be an entry index' % ns)
        if op == 'add':
            if i < n0:
                raise CodecError('%s: text add at %d inside the clean group (%d entries)' % (ns, i, n0))
            if i in adds:
                raise CodecError('%s: entry %d added twice' % (ns, i))
            adds[i] = bytes.fromhex(r['raw'])
            continue
        if not 0 <= i < n0:
            raise CodecError('%s: text %s at %d outside the clean group' % (ns, op, i))
        if r.get('old_sha256') and _sha(ents[i]) != r['old_sha256']:
            raise CodecError('%s entry %d: old_sha256 does not match the clean entry' % (ns, i))
        if op == 'replace':
            ents[i] = bytes.fromhex(r['raw'])
        elif op == 'delete':
            ents[i] = None
        else:
            raise CodecError('%s: text op %s' % (ns, op))
    if adds:
        ents += [None] * (max(adds) + 1 - n0)
        for i, t in adds.items():
            ents[i] = t
    if layout == 'u16' and not re.search(os.environ.get('DISSIDIA_TEXT_FORCE_OFF4', '^$'), ns):
        try:
            return text_encode(layout, ents)
        except CodecError as ex:
            if 'group too big' not in str(ex):
                raise
    elif layout == 'off4':
        return text_encode(layout, ents)
    # 2026-10-23 (Phase 3 item 2b, notes/phase3/census-battle-tips.md §4.2): a u16 group whose entries start past
    # 128 KB (u16 word offsets) is written as OFF4 (u32 word offsets; the game reads either layout per group, magic
    # test FUN_0887A8F0). Text id k stays entry k (u16 entry k = halfword k + 1, OFF4 entry k = word k; the same XOR
    # key 2k + 20); OFF4 entries are 4-aligned, so each gets 0-2 zero bytes after its text.
    # (DISSIDIA_TEXT_FORCE_OFF4 = a regex of node names: test discs only, forces the conversion.)
    return text_encode('off4', [None if e is None else e + bytes(-len(e) % 4) for e in ents])


def grid_id_fmt(ns):
    for rx, fmt in GRID_ID:
        if re.search(rx, ns.lower()):
            return fmt
    raise CodecError('%s: no grid-id table' % ns)


def apply_grid_id(ns, data, rows):
    spec = leaf_codec(ns)
    fmt = grid_id_fmt(ns)
    head, rws, tail, rs, cnt = grid_parts(spec, data)
    rws = list(rws)
    ids = [struct.unpack_from(fmt, r)[0] for r in rws]
    if ids != sorted(ids):
        raise CodecError('%s: clean rows not sorted by id' % ns)
    adds = []
    for r in rows:
        v, op = r['key']['at'], r['op']
        if op == 'add':
            raw = bytes.fromhex(r['raw'])
            if len(raw) != rs or struct.unpack_from(fmt, raw)[0] != v:
                raise CodecError('%s: add row id/size does not match key %r' % (ns, v))
            adds.append(raw)
            continue
        hit = [i for i, x in enumerate(ids) if x == v]
        if len(hit) != 1:
            raise CodecError('%s: %s by id %r needs exactly one clean row with that id (%d)' % (ns, op, v, len(hit)))
        i = hit[0]
        cur = rws[i]
        if op == 'replace':
            if cur != bytes.fromhex(r['old_raw']):
                raise CodecError('%s id %r: old_raw does not match' % (ns, v))
            rws[i] = bytes.fromhex(r['raw'])
        elif op == 'patch':
            o, old, new = r['offset'], bytes.fromhex(r['old']), bytes.fromhex(r['new'])
            if cur[o:o + len(old)] != old:
                raise CodecError('%s id %r: old bytes do not match' % (ns, v))
            rws[i] = cur[:o] + new + cur[o + len(new):]
        else:
            raise CodecError('%s: grid-id op %s' % (ns, op))
    for raw in sorted(adds, key=lambda x: struct.unpack_from(fmt, x)[0]):
        v = struct.unpack_from(fmt, raw)[0]
        if v in ids:
            raise CodecError('%s: id %d already in the table' % (ns, v))
        k = next((j for j, x in enumerate(ids) if x > v), len(ids))
        rws.insert(k, raw)
        ids.insert(k, v)
    return grid_join(spec, head, rws, tail)


def apply_positional(ns, data, rows, rs=None):
    """adds at absolute final indexes; all adds of all packages form ONE contiguous block [s, s + k) with s <= the
    clean row count (s < count: the block goes in before the clean rows from s on, e.g. collection_param sec8 row 32 =
    owner - 1 before the last clean row). A gap / two blocks = refused (open question, P2.8 §3.3)."""
    spec = leaf_codec(ns)
    head, rws, tail, row, cnt = grid_parts(spec, data, rs)
    n0 = len(rws)
    adds = {}
    rws = list(rws)
    for r in rows:                                     # S3 (2026-10-24): op "or" = set bits in a clean row's u32 field
        if r['op'] != 'or':                            # (stage music bits; order-free, several packages may OR)
            continue
        i, off = r['key']['at'], r.get('offset')
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < n0 or not isinstance(off, int) or \
                not 0 <= off <= row - 4:
            raise CodecError('%s: positional or: a clean row index and a u32 field offset' % ns)
        b = bytearray(rws[i])
        struct.pack_into('<I', b, off, struct.unpack_from('<I', b, off)[0] | int(r['mask'], 16))
        rws[i] = bytes(b)
    rows = [r for r in rows if r['op'] != 'or']
    for r in rows:
        i = r['key']['at']
        if r['op'] != 'add' or not isinstance(i, int) or isinstance(i, bool):
            raise CodecError('%s: positional.v1 rows are adds at an absolute index' % ns)
        if i in adds:
            raise CodecError('%s: positional add at %d twice' % (ns, i))
        raw = bytes.fromhex(r['raw'])
        if len(raw) != row:
            raise CodecError('%s: row of %d B in a %d-B table' % (ns, len(raw), row))
        adds[i] = raw
    if not adds:
        return grid_join(spec, head, rws, tail, rs)
    idx = sorted(adds)
    s0 = idx[0]
    if idx != list(range(s0, s0 + len(idx))) or s0 > n0:
        raise CodecError('%s: positional rows %s are not one contiguous block at or before the clean end (%d rows; a '
                         'package that owns lower positions is missing? P2.8 open question)' % (ns, idx, n0))
    return grid_join(spec, head, list(rws[:s0]) + [adds[i] for i in idx] + list(rws[s0:]), tail, rs)


def _append_key(at):
    try:
        o, k = str(at).split(':')
        return int(o), int(k)
    except ValueError:
        raise CodecError('append.v1 key at %r must be "owner:k"' % (at,))


def apply_append(ns, data, rows, rs=None):
    spec = leaf_codec(ns)
    head, rws, tail, row, cnt = grid_parts(spec, data, rs)
    adds = {}
    for r in rows:
        if r['op'] != 'add':
            raise CodecError('%s: append.v1 rows are adds' % ns)
        k = _append_key(r['key']['at'])
        if k in adds:
            raise CodecError('%s: %r twice' % (ns, k))
        adds[k] = bytes.fromhex(r['raw'])
    return grid_join(spec, head, list(rws) + [adds[k] for k in sorted(adds)], tail, rs)


def apply_odir(ns, data, rows):
    adds = {}
    for r in rows:
        if r['op'] != 'add':
            raise CodecError('%s: odir.v1 rows are adds (one per owner)' % ns)
        adds[r['key']['at']] = bytes.fromhex(r['raw'])
    return odir_encode(data, adds)


def apply_acab(ns, data, rows):
    adds = {}
    for r in rows:
        f = r.get('fields') or {}
        if r['op'] != 'add':
            raise CodecError('%s: acab.v1 rows are adds (one per owner)' % ns)
        if 'share' in f:
            adds[r['key']['at']] = {'share': f['share']}
        else:
            adds[r['key']['at']] = {'list': bytes.fromhex(r['raw']), 'n': f['n']}
    return acab_encode(data, adds)


# ---- P2.15 shared tables (notes/phase2/P2.15-shared-tables.md, docs/PACKAGE-FORMAT.md §16.4) -------------------------
# brai seco layout (EBOOT parser FUN_08aad8f8; tools/scripts/spot33_ai.py FIELDS): "seco", f32 4.36, then 58 tables in
# this order, each u32 count + count x fixed-size rows (used in place: every table stays 4-byte aligned), except 'raw'
# = 0x74 bytes without a count.
SECO_FIELDS = [(0x18, 0x10), (0x24, 8), (0x30, 0x28), (0x3c, 4), (0x48, 4), (0x54, 4), (0x60, 4), (0x6c, 4),
               (0x78, 4), (0x84, 4), (0x90, 4), (0x9c, 4), (0xa8, 4), (0xb4, 0x14), (0xc0, 0x18), (0xcc, 0x14),
               (0xd8, 0xc), (0xe4, 0x24), (0xf0, 8), (0xfc, 4), (0x108, 8), (0x114, 4), (0x120, 8), (0x12c, 8),
               (0x138, 4), (0x144, 8), (0x150, 0x188), (0x15c, 8), (0x168, 0xc), (0x174, 4), (0x180, 4), ('raw', 0x74),
               (0x190, 8), (0x19c, 0x10), (0x1a8, 2), (0x1b4, 2), (0x1c0, 2), (0x1cc, 0x1c), (0x1d8, 0x10),
               (0x1e4, 8), (0x1f0, 0x28), (0x1fc, 8), (0x208, 0xc), (0x214, 8), (0x220, 8), (0x22c, 0xc), (0x238, 8),
               (0x244, 8), (0x250, 0xc), (0x25c, 8), (0x268, 0x10), (0x274, 4), (0x280, 4), (0x28c, 4), (0x298, 0xc),
               (0x2a4, 4), (0x2b0, 4), (0x2bc, 4)]
SECO_ID_TABLES = (0xb4, 0xc0, 0xcc, 0xf0)          # rows that start with a unique i32 id (spacing / reaction / ...)
SECO_PAD = -1                                       # owner-list pad (never matches an owner)
SECO_KEY = re.compile(r'^(owner|set|group|0x(?:b4|c0|cc|f0)):(-?[0-9]+)$')


def seco_decode(d):
    """-> (head 8 B, {tag: [row size, count, data]}); the whole node must be the 58 tables, nothing after"""
    if d[:4] != b'seco':
        raise CodecError('seco: not a seco table')
    o, T = 8, {}
    for f, sz in SECO_FIELDS:
        if f == 'raw':
            T[f] = [sz, None, d[o:o + sz]]
            o += sz
            continue
        if o + 4 > len(d):
            raise CodecError('seco: table 0x%x past the end' % f)
        n, = struct.unpack_from('<I', d, o)
        T[f] = [sz, n, d[o + 4:o + 4 + n * sz]]
        o += 4 + n * sz
    if o != len(d):
        raise CodecError('seco: %d bytes after the last table' % (len(d) - o))
    return d[:8], T


def seco_encode(head, T):
    out = bytearray(head)
    for f, sz in SECO_FIELDS:
        if len(out) % 4:
            raise CodecError('seco: table 0x%x would not be 4-byte aligned' % f)
        t = T[f]
        if f == 'raw':
            out += t[2]
            continue
        if len(t[2]) != t[1] * sz:
            raise CodecError('seco: table 0x%x size' % f)
        out += struct.pack('<I', t[1]) + t[2]
    return bytes(out)


def _seco_rows(t):
    return [t[2][i * t[0]:(i + 1) * t[0]] for i in range(t[1])]


def _seco_set(t, rows):
    t[1], t[2] = len(rows), b''.join(rows)


def seco_key(at):
    m = SECO_KEY.match(str(at))
    if not m:
        raise CodecError('seco.v1 key at %r must be owner:N / set:ID / group:ID / 0xc0:ID (0xb4, 0xcc, 0xf0)' % (at,))
    return m.group(1), int(m.group(2))


def apply_seco(ns, data, rows):
    """CPU AI table. Every row is an add (identity = key); appended after the node's rows in key order:
      owner:N   raw = the owner's matrix row (0x1b4 count x s16): owner N goes to the end of the 0x1a8 list (a list
                the game searches linearly), its row to the end of the 0x1c0 matrix. Trailing pad owners (-1) of the
                node are dropped first; if the count is then odd, one pad (-1) is added with a copy of matrix row 0
                (0x1a8 holds s16: an odd count would mis-align every later table).
      set:ID    raw = the 16-B 0x18 brain-set row (s16 id at +0 = ID, s16 count at +0xe) + count x 8-B 0x24 rows; the
                0x24 rows go to the end of 0x24 and +0xc (their first index) is written here.
      0xc0:ID   (0xb4 / 0xcc / 0xf0 too) raw = one row whose i32 id at +0 = ID, appended to that table.
      group:ID  raw = k x i32 brain-set ids (the first = ID): a style-switch group = 0x2a4 entry (s16 start, s16 k)
                + the run at the end of 0x2b0.
    An id that the node already has is refused (clash), so is the same key twice."""
    head, T = seco_decode(data)
    by = {}
    for r in rows:
        if r['op'] != 'add':
            raise CodecError('%s: seco.v1 rows are adds (got %s)' % (ns, r['op']))
        kind, v = seco_key(r['key']['at'])
        if (kind, v) in by:
            raise CodecError('%s: %s:%d twice' % (ns, kind, v))
        by[(kind, v)] = bytes.fromhex(r['raw'])
    ncol = T[0x1b4][1]
    # owners + matrix
    owners = list(struct.unpack('<%dh' % T[0x1a8][1], T[0x1a8][2]))
    mat = [T[0x1c0][2][i * 2 * ncol:(i + 1) * 2 * ncol] for i in range(len(owners))]
    if T[0x1c0][1] != len(owners) * ncol:
        raise CodecError('%s: matrix 0x1c0 is not owners x columns' % ns)
    while owners and owners[-1] == SECO_PAD:
        owners.pop()
        mat.pop()
    if SECO_PAD in owners:
        raise CodecError('%s: pad owner -1 inside the owner list' % ns)
    adds = sorted(v for k, v in by if k == 'owner')
    for o in adds:
        if o in owners or o < 0:
            raise CodecError('%s: owner %d already has an AI row (or is not an owner)' % (ns, o))
        raw = by[('owner', o)]
        if len(raw) != 2 * ncol:
            raise CodecError('%s: owner %d matrix row is %d B, not %d' % (ns, o, len(raw), 2 * ncol))
        owners.append(o)
        mat.append(raw)
    if adds or len(owners) % 2:
        if len(owners) % 2:
            owners.append(SECO_PAD)
            mat.append(mat[0])
        T[0x1a8][1], T[0x1a8][2] = len(owners), struct.pack('<%dh' % len(owners), *owners)
        T[0x1c0][1], T[0x1c0][2] = len(owners) * ncol, b''.join(mat)
    # id rows
    for tb in SECO_ID_TABLES:
        mine = sorted(v for k, v in by if k == '0x%x' % tb)
        if not mine:
            continue
        rs = _seco_rows(T[tb])
        have = {struct.unpack_from('<i', x)[0] for x in rs}
        for v in mine:
            raw = by[('0x%x' % tb, v)]
            if len(raw) != T[tb][0] or struct.unpack_from('<i', raw)[0] != v:
                raise CodecError('%s: 0x%x:%d row size / id does not match its key' % (ns, tb, v))
            if v in have:
                raise CodecError('%s: 0x%x id %d already in the table' % (ns, tb, v))
            rs.append(raw)
        _seco_set(T[tb], rs)
    # brain sets + their 0x24 rows
    sets = sorted(v for k, v in by if k == 'set')
    if sets:
        b18, b24 = _seco_rows(T[0x18]), _seco_rows(T[0x24])
        have = {struct.unpack_from('<h', x)[0] for x in b18}
        for v in sets:
            raw = by[('set', v)]
            row, extra = bytearray(raw[:0x10]), raw[0x10:]
            cn = struct.unpack_from('<h', row, 0xe)[0]
            if len(raw) < 0x10 or struct.unpack_from('<h', row)[0] != v or cn < 0 or len(extra) != 8 * cn:
                raise CodecError('%s: set:%d = 16-B row with id %d + count (+0xe) x 8-B 0x24 rows' % (ns, v, v))
            if v in have:
                raise CodecError('%s: brain set %d already in the table' % (ns, v))
            struct.pack_into('<h', row, 0xc, len(b24))
            b18.append(bytes(row))
            b24 += [extra[i:i + 8] for i in range(0, len(extra), 8)]
        _seco_set(T[0x18], b18)
        _seco_set(T[0x24], b24)
    # style groups
    groups = sorted(v for k, v in by if k == 'group')
    if groups:
        g, run = _seco_rows(T[0x2a4]), _seco_rows(T[0x2b0])
        for v in groups:
            raw = by[('group', v)]
            if not raw or len(raw) % 4 or struct.unpack_from('<i', raw)[0] != v:
                raise CodecError('%s: group:%d = k x i32 brain-set ids starting with %d' % (ns, v, v))
            g.append(struct.pack('<hh', len(run), len(raw) // 4))
            run += [raw[i:i + 4] for i in range(0, len(raw), 4)]
        _seco_set(T[0x2a4], g)
        _seco_set(T[0x2b0], run)
    return seco_encode(head, T)


ASSIST_ROW = 104


def assist_decode(d):
    ver, n = struct.unpack_from('<II', d, 0)
    if ver != 0x15:
        raise CodecError('assist: version 0x%x' % ver)
    rows = [d[8 + ASSIST_ROW * i:8 + ASSIST_ROW * (i + 1)] for i in range(n)]
    o = 8 + ASSIST_ROW * n
    m, = struct.unpack_from('<I', d, o)
    acts = list(struct.unpack_from('<%dH' % m, d, o + 4))
    tail = d[o + 4 + 2 * m:]
    owners = [struct.unpack_from('<I', r)[0] for r in rows]
    if owners != sorted(owners) or len(set(owners)) != n:
        raise CodecError('assist: rows not sorted / unique by owner (the game binary-searches them)')
    return d[:4], rows, acts, tail


def assist_records(row):
    """[(start, count)] of the 4 move records"""
    return [struct.unpack_from('<HH', row, 8 + 24 * k) for k in range(4)]


def apply_assist(ns, data, rows):
    """assist.v1: X = owner. add: raw = the 104-B row (u32 owner at +0 = X), fields.actions = the u16 action ids of its
    records in record order (sum of the record counts at +2); the run is appended to the action list in owner order and
    each record's start (+0) is written here; the row goes in owner order (binary search). replace: an owner the node
    has; old_raw = its current row (guard); the record counts must stay; fields.actions overwrite its runs in place
    (fields.old_actions, when given, must equal them)."""
    ver, rws, acts, tail = assist_decode(data)
    pos = {struct.unpack_from('<I', r)[0]: i for i, r in enumerate(rws)}
    adds = {}
    for r in rows:
        o, op = r['key']['at'], r['op']
        raw = bytes.fromhex(r['raw'])
        ids = list((r.get('fields') or {}).get('actions', []))
        if len(raw) != ASSIST_ROW or struct.unpack_from('<I', raw)[0] != o:
            raise CodecError('%s: assist.v1 owner %r: raw must be a 104-B row with that owner at +0' % (ns, o))
        recs = assist_records(raw)
        if sum(c for _, c in recs) != len(ids) or any(not 0 <= a <= 0xFFFF for a in ids):
            raise CodecError('%s: owner %d: fields.actions must hold %d action ids (record counts)' % (
                ns, o, sum(c for _, c in recs)))
        if op == 'replace':
            if o not in pos:
                raise CodecError('%s: replace owner %d, which has no assist row' % (ns, o))
            cur = rws[pos[o]]
            if cur != bytes.fromhex(r['old_raw']):
                raise CodecError('%s: owner %d: old_raw does not match' % (ns, o))
            old = assist_records(cur)
            if [c for _, c in old] != [c for _, c in recs]:
                raise CodecError('%s: owner %d: replace must keep the record counts' % (ns, o))
            oa = (r.get('fields') or {}).get('old_actions')
            if oa is not None and oa != [acts[s + j] for s, c in old for j in range(c)]:
                raise CodecError('%s: owner %d: fields.old_actions do not match' % (ns, o))
            new = bytearray(raw)
            k = 0
            for j, (s, c) in enumerate(old):
                struct.pack_into('<H', new, 8 + 24 * j, s)
                for i in range(c):
                    acts[s + i] = ids[k]
                    k += 1
            rws[pos[o]] = bytes(new)
        elif op == 'add':
            if o in pos or o in adds:
                raise CodecError('%s: owner %d already has an assist row' % (ns, o))
            adds[o] = (raw, ids)
        else:
            raise CodecError('%s: assist.v1 op %s' % (ns, op))
    for o in sorted(adds):
        raw, ids = adds[o]
        new = bytearray(raw)
        k = 0
        for j, (_, c) in enumerate(assist_records(raw)):
            struct.pack_into('<H', new, 8 + 24 * j, len(acts))
            acts += ids[k:k + c]
            k += c
        rws.append(bytes(new))
    rws.sort(key=lambda x: struct.unpack_from('<I', x)[0])
    if len(acts) > 0xFFFF:
        raise CodecError('%s: action list too long' % ns)
    body = ver + struct.pack('<I', len(rws)) + b''.join(rws) + struct.pack('<I', len(acts)) + \
        struct.pack('<%dH' % len(acts), *acts)
    if len(body) % 4:
        raise CodecError('%s: action list leaves the float block mis-aligned (odd action count %d)' % (ns, len(acts)))
    return body + tail


CATALOG_ITEM = 28
CATALOG_TABS = 5
CATALOG_FLAG = 14                                     # s16 purchase flag (set when bought); unique on the catalog


def catalog_decode(d):
    h = list(struct.unpack_from('<8h', d, 0))
    if h[0] != 4:
        raise CodecError('catalog: header %r' % h[:2])
    tabs, o = [], 16
    for n in h[1:1 + CATALOG_TABS]:
        tabs.append([d[o + CATALOG_ITEM * i:o + CATALOG_ITEM * (i + 1)] for i in range(n)])
        o += CATALOG_ITEM * n
    return h, tabs, d[o:]


def catalog_flag(item):
    return struct.unpack_from('<h', item, CATALOG_FLAG)[0]


def apply_catalog(ns, data, rows):
    """catalog.v1 (PP Catalog, update_list_param.bin): X = the item's purchase flag (s16 at +14; unique on the whole
    catalog, so it names the item). add: raw = the 28-B item (flag = X), fields {"tab": 0..4, "after": flag of the item
    it follows (an item of that tab), or absent / null = end of the tab}; several adds after the same item go in flag
    order; an add may follow another package's added item. replace: X = an item the node has, old_raw = its bytes,
    raw keeps flag X. Tab counts are derived; the 32 path strings after the items are kept."""
    h, tabs, tail = catalog_decode(data)
    where = {}
    for t, items in enumerate(tabs):
        for i, it in enumerate(items):
            f = catalog_flag(it)
            if f in where:
                raise CodecError('%s: purchase flag %d twice in the catalog' % (ns, f))
            where[f] = (t, i)
    adds = []
    for r in rows:
        x, op = r['key']['at'], r['op']
        raw = bytes.fromhex(r['raw'])
        if len(raw) != CATALOG_ITEM or catalog_flag(raw) != x:
            raise CodecError('%s: catalog.v1 %r: raw must be a 28-B item with purchase flag %r at +14' % (ns, x, x))
        if op == 'replace':
            if x not in where:
                raise CodecError('%s: replace item %d, which is not in the catalog' % (ns, x))
            t, i = where[x]
            if tabs[t][i] != bytes.fromhex(r['old_raw']):
                raise CodecError('%s: item %d: old_raw does not match' % (ns, x))
            tabs[t][i] = raw
        elif op == 'add':
            f = r.get('fields') or {}
            t, after = f.get('tab'), f.get('after')
            if not isinstance(t, int) or not 0 <= t < CATALOG_TABS:
                raise CodecError('%s: item %d: fields.tab must be 0..%d' % (ns, x, CATALOG_TABS - 1))
            if x in where or any(a[0] == x for a in adds):
                raise CodecError('%s: purchase flag %d already in the catalog' % (ns, x))
            adds.append((x, t, after, raw))
        else:
            raise CodecError('%s: catalog.v1 op %s' % (ns, op))
    adds.sort(key=lambda a: a[0])
    todo = [a for a in adds if a[2] is not None]
    for x, t, after, raw in [a for a in adds if a[2] is None]:
        tabs[t].append(raw)
    while todo:                                         # anchored adds; an anchor may be another add (chains)
        flags = {catalog_flag(it): (t, i) for t, items in enumerate(tabs) for i, it in enumerate(items)}
        ready = [a for a in todo if a[2] in flags]
        if not ready:
            raise CodecError('%s: catalog items %s follow items that are not in the catalog' % (
                ns, sorted(a[0] for a in todo)))
        for x, t, after, raw in sorted(ready, key=lambda a: -a[0]):   # same anchor: highest flag first -> flag order
            if flags[after][0] != t:
                raise CodecError('%s: item %d: anchor %d is in tab %d, not %d' % (ns, x, after, flags[after][0], t))
            i = next(j for j, it in enumerate(tabs[t]) if catalog_flag(it) == after)
            tabs[t].insert(i + 1, raw)
        todo = [a for a in todo if a not in ready]
    for t in range(CATALOG_TABS):
        h[1 + t] = len(tabs[t])
        if h[1 + t] > 0x7FFF:
            raise CodecError('%s: tab %d too long' % (ns, t))
    return struct.pack('<8h', *h) + b''.join(b''.join(items) for items in tabs) + tail


# ---------------------------------------------------------------- P2.18 (F5): string tables, manual, command list, acas
# notes/phase2/P2.18-string-codecs.md, docs/PACKAGE-FORMAT.md §16.5. Same idea as P2.15: X = what the row IS (a text
# id, a tips row id, an ability id, an owner); positions, counts, offset tables and fillers are derived from the node
# and ALL rows, sorted by key, so the package order never matters. Two rows with the same key = refused.
STRTAB_NS = r'(main_lang\.bin!(ability|item|item_help|bgm_name)\.bin|field_lang\.bin!battle_voice_name\.bin)$'


def strtab_layout(d):
    if d[:4] == b'OFF4':
        return 'off4'
    if d[:4] == b'UTF8':
        return 'utf8'
    return 'u16'


def strtab_decode(d):
    """u16 / utf8 string tables (the game's decoder FUN_0887a6a0; offset 0 = no entry, skipped by the game) ->
    (layout, header length, [byte offset or 0], [plain entry or None]). Entry i is XOR-ed with TEXT_KEY from
    2 * i + 20 (the EBOOT's 16-word key 0x089D68AA is TEXT_KEY rotated by 20 bytes)."""
    lay = strtab_layout(d)
    if lay == 'u16':
        n, = struct.unpack_from('<H', d, 0)
        offs, hl = struct.unpack_from('<%dH' % n, d, 2), 2 * (n + 1)
    elif lay == 'utf8':
        n, = struct.unpack_from('<I', d, 4)
        offs, hl = struct.unpack_from('<%dH' % n, d, 8), 8 + 2 * n
    else:
        raise CodecError('strtab: OFF4 tables use text_decode')
    if hl > len(d):
        raise CodecError('strtab: header past the end')
    out, bo = [], []
    for i, o in enumerate(offs):
        if o == 0:
            out.append(None)
            bo.append(0)
            continue
        p = 2 * o
        ln, = struct.unpack_from('<H', d, p)
        if p + 2 + ln > len(d):
            raise CodecError('strtab: entry %d past the end' % i)
        out.append(_txor(d[p + 2:p + 2 + ln], i, 20))
        bo.append(p)
    return lay, hl, bo, out


def strtab_encode_keep(d, ents):
    """u16 / utf8: keep the node's layout (= the game's files and Sora's proven tools, ability_text.set): an entry
    whose plain bytes changed is written IN PLACE when it fits the old entry (length <= old length, offset not shared),
    else appended at the end (2-aligned) in id order; new ids >= count grow the header (every old offset + k words,
    the data moves 2k bytes) and are appended in id order; ids nobody adds below them get offset 0 (no entry, the
    game skips it). utf8 tables end padded to 4 (as the game's file)."""
    lay, hl, bo, old = strtab_decode(d)
    n0, n = len(old), len(ents)
    if n < n0:
        raise CodecError('strtab: entries cannot be removed')
    if lay == 'u16' and n > 0x7FFF:
        raise CodecError('strtab: more than 0x7FFF entries')
    k = n - n0
    shared = {o for o in bo if o and bo.count(o) > 1}
    ends = [p + 2 + len(e) for p, e in zip(bo, old) if p]
    dend = max(ends) if ends else hl
    data = bytearray(d[hl:dend])
    data += b'\0' * (len(data) % 2)
    offs = [p for p in bo]
    moved = []
    for i in range(n):
        e = ents[i]
        if i < n0 and e == old[i]:
            continue
        if e is None:
            if i < n0:
                raise CodecError('strtab: entry %d cannot be removed' % i)
            offs.append(0)
            continue
        if len(e) % 2 or len(e) > 0xFFFF:
            raise CodecError('strtab: entry %d has an odd length' % i)
        if i < n0 and bo[i] and bo[i] not in shared and len(e) <= len(old[i]):
            q = bo[i] - hl
            data[q:q + 2 + len(e)] = struct.pack('<H', len(e)) + _txor(e, i, 20)
            continue
        moved.append(i)
        if i >= n0:
            offs.append(0)
    hl2 = hl + 2 * k
    offs = [o + 2 * k if o else 0 for o in offs]
    for i in moved:
        pos = hl2 + len(data)
        offs[i] = pos
        data += struct.pack('<H', len(ents[i])) + _txor(ents[i], i, 20)
        data += b'\0' * (len(data) % 2)
    if any(o and o // 2 > 0xFFFF for o in offs):
        raise CodecError('strtab: table too big for u16 word offsets (128 KB)')
    words = [o // 2 for o in offs]
    if lay == 'u16':
        head = struct.pack('<H', n) + struct.pack('<%dH' % n, *words)
        return head + bytes(data)
    out = d[:4] + struct.pack('<I', n) + struct.pack('<%dH' % n, *words) + bytes(data)
    return out + b'\0' * ((-len(out)) % 4)


def apply_strtab(ns, data, rows):
    """strtab.v1 (the string tables ability / item / item_help / bgm_name in main_lang.bin, battle_voice_name in
    field_lang.bin): X = the entry index (= the game's text id / subtitle line id). raw = the PLAIN entry (UTF-16LE text
    + NUL; item_help: UTF-8 + NUL, padded to even; battle_voice_name: padded to 4); the XOR from the index is applied
    here. add: an id the node does not have (>= its count, or an empty slot = offset 0); replace: an id it has,
    guarded by old_sha256 = sha256 of the CLEAN plain entry (+ old_raw "" as in text.v1; so no game text is shipped;
    an entry another package's bytes.v1 rows already changed fails the guard = a clash). u16 / utf8 keep the layout
    (strtab_encode_keep), OFF4 is re-encoded canonically (text_encode, as the game's file and Sora's voice tool)."""
    if not re.search(STRTAB_NS, ns.lower()):
        raise CodecError('%s: strtab.v1 does not apply to this node' % ns)
    lay = strtab_layout(data)
    if lay == 'off4':
        ents = list(text_decode(data)[1])
        align = 4
    else:
        ents = list(strtab_decode(data)[3])
        align = 2
    n0 = len(ents)
    seen = set()
    adds = {}
    for r in sorted(rows, key=lambda r: r['key']['at'] if isinstance(r['key']['at'], int) else -1):
        i, op = r['key']['at'], r['op']
        if not isinstance(i, int) or isinstance(i, bool) or i < 0:
            raise CodecError('%s: strtab.v1 key at must be an entry index' % ns)
        if i in seen:
            raise CodecError('%s: entry %d edited twice' % (ns, i))
        seen.add(i)
        raw = bytes.fromhex(r.get('raw', ''))
        nul = b'\0' if lay == 'utf8' else b'\0\0'
        if len(raw) < align or len(raw) % align or not raw.endswith(nul):
            raise CodecError('%s entry %d: raw must be a NUL-terminated plain entry, length a multiple of %d' % (
                ns, i, align))
        if op == 'add':
            if i < n0 and ents[i] is not None:
                raise CodecError('%s: add entry %d, which the node already has (use replace + old_sha256)' % (ns, i))
            adds[i] = raw
        elif op == 'replace':
            if not (i < n0 and ents[i] is not None):
                raise CodecError('%s: replace entry %d, which the node does not have' % (ns, i))
            if not r.get('old_sha256'):
                raise CodecError('%s entry %d: replace needs old_sha256' % (ns, i))
            if _sha(ents[i]) != r['old_sha256']:
                raise CodecError('%s entry %d: old_sha256 does not match (changed by another package?)' % (ns, i))
            ents[i] = raw
        else:
            raise CodecError('%s: strtab.v1 op %s' % (ns, op))
    if adds:
        ents += [None] * (max(max(adds) + 1, n0) - n0)
        for i, t in adds.items():
            ents[i] = t
    if lay == 'off4':
        return text_encode('off4', ents)
    return strtab_encode_keep(data, ents)


MANUAL_HEAD, MANUAL_CAT, MANUAL_ROW, MANUAL_ROOM = 0x18, 8, 22, 0xCD    # loader FUN_088fc938: room for 0xCD rows
MANUAL_MAX = 1024      # 2026-10-24: codec cap; more than MANUAL_ROOM rows need the installer-sized room word (engine >= 2.8.3, layoutc)


def manual_decode(d):
    if d[:4] != b'MANU':
        raise CodecError('manual: not a MANU file')
    nc, nr = struct.unpack_from('<hh', d, 0x10)
    o = MANUAL_HEAD + MANUAL_CAT * nc
    rows = [d[o + MANUAL_ROW * i:o + MANUAL_ROW * (i + 1)] for i in range(nr)]
    tail = d[o + MANUAL_ROW * nr:]
    if len(rows[-1:]) and len(rows[-1]) != MANUAL_ROW:
        raise CodecError('manual: rows past the end')
    return d[:o], rows, tail


def manual_id(row):
    return struct.unpack_from('<h', row, 2)[0]


def apply_manual(ns, data, rows):
    """manual.v1 (main.bin manual_param.bin = Battle Tips topics): X = the row id (s16 at +2; the game matches rows by
    this id, FUN_088fc6d0, and lists them in file order per category, FUN_088fd4c4). add: raw = the 22-B row (id = X,
    not in the node), appended after the node's rows in id order; replace: an id the node has, old_raw guard, same id.
    The row count (+0x12) is derived; the loader has room for 0xCD = 205 rows (more = refused)."""
    head, rws, tail = manual_decode(data)
    ids = [manual_id(r) for r in rws]
    if len(set(ids)) != len(ids):
        raise CodecError('%s: row id twice in the node' % ns)
    seen, adds = set(), []
    for r in rows:
        x, op = r['key']['at'], r['op']
        raw = bytes.fromhex(r['raw'])
        if not isinstance(x, int) or isinstance(x, bool) or len(raw) != MANUAL_ROW or manual_id(raw) != x:
            raise CodecError('%s: manual.v1 %r: raw must be a 22-B row with id %r at +2' % (ns, x, x))
        if x in seen:
            raise CodecError('%s: row %d edited twice' % (ns, x))
        seen.add(x)
        if op == 'add':
            if x in ids:
                raise CodecError('%s: row id %d already in the node' % (ns, x))
            adds.append((x, raw))
        elif op == 'replace':
            if x not in ids:
                raise CodecError('%s: replace row %d, which is not in the node' % (ns, x))
            i = ids.index(x)
            if rws[i] != bytes.fromhex(r['old_raw']):
                raise CodecError('%s: row %d: old_raw does not match' % (ns, x))
            rws[i] = raw
        else:
            raise CodecError('%s: manual.v1 op %s' % (ns, op))
    rws += [raw for _, raw in sorted(adds)]
    if len(rws) > MANUAL_MAX:
        raise CodecError('%s: %d rows > %d (the codec cap; the loader room word FUN_088fc938 is installer-sized on '
                         'engine >= 2.8.3, vanilla 0xCD)' % (ns, len(rws), MANUAL_MAX))
    head = bytearray(head)
    struct.pack_into('<h', head, 0x12, len(rws))
    return bytes(head) + b''.join(rws) + tail


CMD_HEAD, CMD_SMALL, CMD_REC = 0x14, 8, 40


def cmdlist_decode(d):
    if d[:4] != b'ACMD':
        raise CodecError('cmdlist: not an ACMD file')
    n8, n40 = struct.unpack_from('<hh', d, 0x10)
    o = CMD_HEAD + CMD_SMALL * n8
    recs = [d[o + CMD_REC * i:o + CMD_REC * (i + 1)] for i in range(n40)]
    if recs and len(recs[-1]) != CMD_REC:
        raise CodecError('cmdlist: records past the end')
    return d[:o], recs, d[o + CMD_REC * n40:]


def apply_cmdlist(ns, data, rows):
    """cmdlist.v1 (command_list_param.bin = the Customization command charts): X = the ability id (u16 at +0; the game
    searches the records linearly by it, FUN_08ad113c). add: raw = the 40-B record (id = X, not in the node), appended
    after the node's records in id order; replace: an id the node has, old_raw guard, same id. Count (+0x12) derived;
    the texts it names are text.v1 rows of mess_pk_customize_ability_0 group 1."""
    head, recs, tail = cmdlist_decode(data)
    ids = [struct.unpack_from('<H', r)[0] for r in recs]
    if len(set(ids)) != len(ids):
        raise CodecError('%s: ability id twice in the node' % ns)
    seen, adds = set(), []
    for r in rows:
        x, op = r['key']['at'], r['op']
        raw = bytes.fromhex(r['raw'])
        if not isinstance(x, int) or isinstance(x, bool) or len(raw) != CMD_REC or \
                struct.unpack_from('<H', raw)[0] != x:
            raise CodecError('%s: cmdlist.v1 %r: raw must be a 40-B record with ability id %r at +0' % (ns, x, x))
        if x in seen:
            raise CodecError('%s: record %d edited twice' % (ns, x))
        seen.add(x)
        if op == 'add':
            if x in ids:
                raise CodecError('%s: ability id %d already has a record' % (ns, x))
            adds.append((x, raw))
        elif op == 'replace':
            if x not in ids:
                raise CodecError('%s: replace record %d, which is not in the node' % (ns, x))
            i = ids.index(x)
            if recs[i] != bytes.fromhex(r['old_raw']):
                raise CodecError('%s: record %d: old_raw does not match' % (ns, x))
            recs[i] = raw
        else:
            raise CodecError('%s: cmdlist.v1 op %s' % (ns, op))
    recs += [raw for _, raw in sorted(adds)]
    if len(recs) > 0x7FFF:
        raise CodecError('%s: too many records' % ns)
    head = bytearray(head)
    struct.pack_into('<h', head, 0x12, len(recs))
    return bytes(head) + b''.join(recs) + tail


ACAS_ROW, ACAS_MAIN = 16, 64                          # 16-B rows; u64 main-fighter mask = owners 0..63


def acas_decode(d):
    if d[:4] != b'ACAS':
        raise CodecError('acas: not an ACAS chunk')
    n, = struct.unpack_from('<I', d, 8)
    rows = [d[16 + ACAS_ROW * i:16 + ACAS_ROW * (i + 1)] for i in range(n)]
    if rows and len(rows[-1]) != ACAS_ROW:
        raise CodecError('acas: rows past the end')
    return d[:16], rows, d[16 + ACAS_ROW * n:]


def acas_key(at):
    m = re.match(r'^(owner|main):([0-9]+)$', at) if isinstance(at, str) else None
    if not m:
        raise CodecError('acas.v1 key at must be "owner:N" or "main:N", got %r' % (at,))
    return m.group(1), int(m.group(2))


def apply_acas(ns, data, rows):
    """acas.v1 (system.bin acas = the CPU's random assist pick, FUN_088b4f9c / FUN_088b50a4): row = s16 assist owner,
    s16 flag (-1 = always, else that save flag must be set), u32 CPU-style mask (bit = style 0..7), u64 main-fighter
    mask (bit N = a CPU main fighter of owner N may get this assist). Keys:
      "owner:N"  add: raw = the 16-B row (owner N at +0, own bit N clear), inserted in owner order (the clean table is
                 sorted); replace: an owner the node has, old_raw guard, same owner.
      "main:N"   op add, raw "": main fighter N (33..63) may get a random assist: bit N is set in EVERY row (the
                 node's, and every package's owner rows) except the row of owner N itself and the owners in the
                 optional fields.except list. Applied after the owner rows, so it reaches the other packages' rows.
    The count (+8) is derived; same key twice = refused."""
    head, rws, tail = acas_decode(data)
    own = {struct.unpack_from('<h', r)[0]: i for i, r in enumerate(rws)}
    if len(own) != len(rws):
        raise CodecError('%s: owner twice in the node' % ns)
    seen, adds, mains = set(), [], []
    for r in rows:
        kind, v = acas_key(r['key']['at'])
        if (kind, v) in seen:
            raise CodecError('%s: %s:%d twice' % (ns, kind, v))
        seen.add((kind, v))
        if kind == 'main':
            if r['op'] != 'add' or r.get('raw', ''):
                raise CodecError('%s: main:%d is an add with raw ""' % (ns, v))
            if not 33 <= v < ACAS_MAIN:
                raise CodecError('%s: main:%d: only owners 33..63 (1..32 are the game\'s own bits)' % (ns, v))
            ex = (r.get('fields') or {}).get('except', [])
            if not isinstance(ex, list) or not all(isinstance(e, int) for e in ex):
                raise CodecError('%s: main:%d: fields.except must be a list of owners' % (ns, v))
            mains.append((v, set(ex)))
            continue
        raw = bytes.fromhex(r['raw'])
        if len(raw) != ACAS_ROW or struct.unpack_from('<h', raw)[0] != v:
            raise CodecError('%s: owner:%d: raw must be a 16-B row with owner %d at +0' % (ns, v, v))
        if v < ACAS_MAIN and struct.unpack_from('<Q', raw, 8)[0] >> v & 1:
            raise CodecError('%s: owner:%d: its own main-fighter bit is set (a fighter cannot assist itself)' % (ns, v))
        if r['op'] == 'add':
            if v in own:
                raise CodecError('%s: owner %d already has an acas row' % (ns, v))
            adds.append((v, raw))
        elif r['op'] == 'replace':
            if v not in own:
                raise CodecError('%s: replace owner %d, which has no acas row' % (ns, v))
            if rws[own[v]] != bytes.fromhex(r['old_raw']):
                raise CodecError('%s: owner %d: old_raw does not match' % (ns, v))
            rws[own[v]] = raw
        else:
            raise CodecError('%s: acas.v1 op %s' % (ns, r['op']))
    allr = sorted([(struct.unpack_from('<h', x)[0], x) for x in rws] + adds, key=lambda t: t[0])
    out = []
    for o, row in allr:
        m, = struct.unpack_from('<Q', row, 8)
        for v, ex in mains:
            if o != v and o not in ex:
                m |= 1 << v
        out.append(row[:8] + struct.pack('<Q', m) + row[16:])
    head = bytearray(head)
    struct.pack_into('<I', head, 8, len(out))
    return bytes(head) + b''.join(out) + tail


LEAF_11 = {'odir.v1': apply_odir, 'acab.v1': apply_acab, 'text.v1': apply_text, 'grid-id.v1': apply_grid_id,
           'positional.v1': apply_positional, 'append.v1': apply_append,
           'seco.v1': apply_seco, 'assist.v1': apply_assist, 'catalog.v1': apply_catalog,
           'strtab.v1': apply_strtab, 'manual.v1': apply_manual, 'cmdlist.v1': apply_cmdlist, 'acas.v1': apply_acas}
# P2.15: identity codecs that may sit on top of ONE package's bytes.v1 rows on the same node (bytes first, then these)
LAYERED_11 = {'seco.v1': r'^pkg:battle_non_residing\.bin!brai\.0$',
              'assist.v1': r'main\.bin!assist\.bin$',
              'catalog.v1': r'^pkg:update_list_param\.bin$',
              # P2.18 (F5): the string tables, Battle Tips topics and command charts (sora-C edits them with bytes.v1)
              'strtab.v1': STRTAB_NS,
              'manual.v1': r'main\.bin!manual_param\.bin$',
              'cmdlist.v1': r'^pkg:command_list_param\.bin$'}
# P2.18: identity codecs on a node no package edits with bytes.v1 (refused on any other node)
NODE_11 = {'acas.v1': r'main\.bin!system\.bin!acas$'}


def row_codec(rows, ns):
    cs = {r.get('codec') for r in rows}
    if len(cs) > 1:
        raise CodecError('%s: rows with different codecs %s on one node' % (ns, sorted(map(str, cs))))
    return cs.pop() if cs else None


def pak_fill(units):
    """menu pak units with gaps -> contiguous ids from the lowest; missing ids = size-0 filler entries"""
    have = dict(units)
    lo, hi = min(have), max(have)
    return [(i, have.get(i, b'')) for i in range(lo, hi + 1)]


def apply_node(ns, data, by_ns, used):
    """apply every row whose ns is ns or below it; returns the new bytes. `used` collects the ns that were applied."""
    kind = kind_of(ns, data)
    own = by_ns.get(ns, [])
    below = [n for n in by_ns if n != ns and (n.startswith(ns + '!') or n.startswith(ns + '#'))]
    if kind in SPLIT:
        units, kids = node_children(kind, ns, data)
        units = [list(u) for u in units]
        pos = {k: i for i, (k, _) in enumerate(units)}
        inside = lambda n, c: n == c or n.startswith(c + '!') or n.startswith(c + '#')  # noqa: E731
        for n in below:
            if not any(inside(n, c) for c in kids):
                raise ValueError('rows for %s: no such member under %s' % (n, ns))
        for cns, k in kids.items():
            if any(inside(n, cns) for n in below):
                units[pos[k]][1] = apply_node(cns, units[pos[k]][1], by_ns, used)
        pin = None
        dels = set()
        adds = []
        for r in own:
            at, op = r['key']['at'], r['op']
            if at == 'layout':
                pin = (bytes.fromhex(r['old_raw']), bytes.fromhex(r['raw']))
                continue
            if op == 'add':
                if at in pos:
                    raise ValueError('%s: add %r but it exists' % (ns, at))
                adds.append((at, bytes.fromhex(r['raw'])))
                continue
            if at not in pos:
                raise ValueError('%s: no member %r' % (ns, at))
            cur = units[pos[at]][1]
            if op == 'replace':
                if cur != bytes.fromhex(r['old_raw']):
                    raise ValueError('%s %r: old_raw does not match' % (ns, at))
                units[pos[at]][1] = bytes.fromhex(r['raw'])
            elif op == 'delete':
                if cur != bytes.fromhex(r['old_raw']):
                    raise ValueError('%s %r: old_raw does not match' % (ns, at))
                dels.add(at)
            else:
                raise ValueError('%s: op %s on a container member' % (ns, op))
        units = [u for u in units if u[0] not in dels]
        if kind == 'pak':
            units += sorted(adds, key=lambda x: x[0])
            units.sort(key=lambda u: u[0])
            if any(r.get('codec') == 'pak-fill.v1' for r in own):
                units = pak_fill(units)                  # format 1.1: fillers derived
        else:
            units += sorted(adds, key=lambda x: str(x[0]))   # appended in key order
        units = [tuple(u) for u in units]
        used.add(ns)
        canon = join(kind, ns, data, units)
        if pin is not None:
            if skeleton(kind, canon) != pin[0]:
                raise ValueError('%s: layout pin guard (canonical skeleton) does not match' % ns)
            return join_pinned(kind, pin[1], units)
        return canon
    if below:
        raise ValueError('%s is a leaf but rows name nodes below it' % ns)
    used.add(ns)
    cs = {r.get('codec') for r in own}
    lay = [c for c in cs if c in LAYERED_11]
    if len(lay) == 1 and cs == {'bytes.v1', lay[0]}:      # P2.15: one package's bytes.v1 rows, then the identity rows
        if not re.search(LAYERED_11[lay[0]], ns.lower()):
            raise CodecError('%s: codec %s does not apply to this node' % (ns, lay[0]))
        data = apply_bytes(data, [r for r in own if r.get('codec') == 'bytes.v1'])
        own = [r for r in own if r.get('codec') == lay[0]]
    codec = row_codec(own, ns)
    if codec in LAYERED_11 and not re.search(LAYERED_11[codec], ns.lower()):
        raise CodecError('%s: codec %s does not apply to this node' % (ns, codec))
    if codec in NODE_11 and not re.search(NODE_11[codec], ns.lower()):
        raise CodecError('%s: codec %s does not apply to this node' % (ns, codec))
    if codec in LEAF_11:
        return LEAF_11[codec](ns, data, own)
    if codec not in (None, 'bytes.v1'):
        raise CodecError('%s: codec %s does not apply to a leaf' % (ns, codec))
    if kind in ('grid', 'grid-sec'):
        spec = leaf_codec(ns)
        rs = None
        if spec[0] == 'grid-sec':
            raise ValueError('grid-sec needs its parent (use apply_section)')
        return apply_grid(spec, data, own)
    if kind == 'bytes':
        return apply_bytes(data, own)
    raise ValueError('%s: no codec for this node (kind %s)' % (ns, kind))


def apply_file(root_ns, data, rows):
    """rows: every row (dicts as in rows/*.json, any table) whose ns starts with root_ns. -> new file bytes"""
    by_ns = {}
    for r in rows:
        by_ns.setdefault(r['ns'], []).append(r)
    used = set()
    out = _apply(root_ns, data, by_ns, used)
    missing = set(by_ns) - used
    if missing:
        raise ValueError('rows never applied: %s' % sorted(missing))
    return out


def _apply(ns, data, by_ns, used):
    # collection_param sections need the parent's row sizes: handle the sections container here
    if kind_of(ns, data) == 'sections':
        units = [list(u) for u in sec_split(data)]
        for u in units:
            cns = '%s!%s' % (ns, u[0])
            if cns in by_ns:
                spec = leaf_codec(cns)
                codec = row_codec(by_ns[cns], cns)
                if codec == 'positional.v1':
                    u[1] = apply_positional(cns, u[1], by_ns[cns], rs=sec_rowsize(data, u[0]))
                elif codec is None:
                    u[1] = apply_grid(spec, u[1], by_ns[cns], rs=sec_rowsize(data, u[0]))
                else:
                    raise CodecError('%s: codec %s on a collection_param section' % (cns, codec))
                used.add(cns)
        if ns in by_ns:
            raise ValueError('%s: rows on the sections container itself are not supported' % ns)
        used.add(ns)
        return sec_join(data, [tuple(u) for u in units])
    return apply_node(ns, data, by_ns, used)
