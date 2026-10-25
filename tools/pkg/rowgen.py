"""P2.3 step 1: installer row generator. Registry sources + the owner_tables.json table spec -> the per-owner rows of
every table-shaped lookup site, in the exact byte format of each table (notes/phase2/P2.3-rowgen.md).

  python3 -I tools/pkg/rowgen.py gen   --registry sora [--registry test34] [--clean CLEAN.iso] [--json OUT.json]
  python3 -I tools/pkg/rowgen.py check --disc ISO --registry sora [--clean CLEAN.iso] [--json OUT.json]
  python3 -I tools/pkg/rowgen.py check --pkg PKG_DIR --registry sora [--clean CLEAN.iso]
  python3 -I tools/pkg/rowgen.py tables                       (the spec, one line per part)
  python3 -I tools/pkg/rowgen.py selftest [--clean CLEAN.iso]  (refusal cases on synthetic registries)

--registry NAME|PATH: tools/dlc/registry/<NAME>.json or a path (repeatable; packages are processed in owner order).
READ-ONLY: every disc is opened 'rb'; nothing is written except --json OUT (refused under packages/ and for .iso).

What it generates (owner_tables.json entry field `rowgen`, P2.3 Q10):
  img: rows   (ns img:<IMAGE>, op replace, key at = VA): the clean image with every package's table entries written,
              word-diffed against the clean image inside the table's range, contiguous changed words merged; this is
              exactly how tools/pkg/extract.py cuts img: rows, so a package's stored rows can be compared 1:1.
  pkg rows    (grid_append, e.g. grwp): containers.py grid 'add' rows (key at = final row index).
  edits       (imm): patch edits {image, va, old, new} for installer-computed 16-bit immediates (caps, drop words).
  blocks      (moved_rows, P2.7): whole installer-written blocks at a NEW home (the QB / select-grid row table, EBOOT
              "GRD1" block): header + rows; checked on a disc only when its header is there (pre-P2.7 discs keep the
              table at the old home only). Kept out of the work images, so word-level users of rowgen (p28_plan) see
              the same words as before P2.7.
  key pool    (key_pool, P2.7): a package key with no resident "key\\0" string in an image of the key tables gets a
              slot of the EBOOT KEY_POOL (P2.3 Q8; the EBOOT is always mapped, so menu / battle tables can point there).
A table with no free row for an owner is REFUSED for that owner with the reason (P2.7 capacity), never guessed.

check --disc: the disc's bytes over every table range == clean + generated rows (per table IDENTICAL / DIFF + VAs);
check --pkg : the generated rows / edits == the package's rows/<table>.json img:/grid rows and patches/<id>.json
              edits at the generated sites (IDENTICAL / DIFF). Package rows rowgen does not make (pictures, GIM
              entries) are listed as "kept".
Exit: gen 0 = no refusal, 3 = refusals (listed); check 0 = all IDENTICAL, 1 = DIFF; 2 = bad input.
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for _p in (HERE, os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.dont_write_bytecode = True
import containers as K  # noqa: E402
import equiv  # noqa: E402
import registry as REG  # noqa: E402  (tools/dlc/registry.py: load_source)
from pkghash import pkg_hash  # noqa: E402

OWNER_TABLES = os.path.join(ROOT, 'tools/dlc/owner_tables.json')
CODE_SITES = os.path.join(HERE, 'code_sites.json')
REGDIR = os.path.join(ROOT, 'tools/dlc/registry')
CLEAN_DEFAULT = os.path.join(ROOT, 'dumps/ULUS10566.iso')
EBOOT = 'PSP_GAME/SYSDIR/EBOOT.BIN'
DATA = 'PSP_GAME/USRDIR/DATA/'
IMAGES = {'EBOOT': (EBOOT, 0x08804040 - 0x1018),
          'OVL_MENU_APP': (DATA + 'OVL_MENU_APP.ELF', 0x089DD4C0 - 0x54),
          'OVL_BATTLE_APP': (DATA + 'OVL_BATTLE_APP.ELF', 0x089DD4C0 - 0x54)}
IMAGE_ORDER = ('EBOOT', 'OVL_MENU_APP', 'OVL_BATTLE_APP')       # extract.py order (code_diffs per image)


class RowgenError(Exception):
    pass


# ---------------------------------------------------------------- inputs
def load_spec(path=OWNER_TABLES):
    """-> [(table id, rowgen spec)] in owner_tables order (only entries with a generated kind)"""
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    out = []
    for t in d['tables']:
        g = t.get('rowgen')
        if g and g.get('kind') != 'not_generated':
            out.append((t['id'], g))
    return out


def not_generated(path=OWNER_TABLES):
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    return [(t['id'], t['rowgen']) for t in d['tables'] if t.get('rowgen', {}).get('kind') == 'not_generated']


def registry_path(x):
    if os.path.exists(x):
        return x
    p = os.path.join(REGDIR, x if x.endswith('.json') else x + '.json')
    if not os.path.exists(p):
        raise RowgenError('no registry source %s (tried %s)' % (x, p))
    return p


def load_registries(names):
    pkgs = [REG.load_source(registry_path(n)) for n in names]
    owners = [p['row']['owner'] for p in pkgs]
    if len(set(owners)) != len(owners):
        raise RowgenError('duplicate owners %s' % owners)
    return sorted(pkgs, key=lambda p: p['row']['owner'])


def load_sites():
    with open(CODE_SITES, encoding='utf-8') as f:
        return [(img, int(lo, 16), int(hi, 16), sid, script, note) for img, lo, hi, sid, script, note in json.load(f)['ranges']]


def hx(s):
    return int(s, 16) if isinstance(s, str) else s


class DiscImages:
    """code images (plain EBOOT) + container chunks of one disc, read-only"""

    def __init__(self, path, need_clean=False):
        self.path = path
        self.disc = equiv.Disc(path)
        self.img = {}
        self._chunks = {}
        for name, (p, base) in IMAGES.items():
            b = self.disc.file_bytes(p)
            if name == 'EBOOT' and b[:4] != b'\x7fELF':
                import eboot_plain as E
                import hashlib
                if len(b) != E.ENC_SIZE or hashlib.sha256(b).hexdigest() != E.ENC_SHA:
                    raise RowgenError('%s: EBOOT is neither plain nor the known encrypted ULUS10566 EBOOT' % path)
                b, _ = E.decrypt(b)
            elif need_clean and name == 'EBOOT':
                raise RowgenError('%s: the EBOOT is already plain: not the clean dump (use --clean)' % path)
            self.img[name] = b

    def chunk(self, ns):
        """pkg:<path>!<member>!<chunk> -> bytes (MPK member / ARC chunk path)"""
        if ns in self._chunks:
            return self._chunks[ns]
        parts = ns[4:].split('!')
        r = self.disc.resolve(pkg_hash(parts[0]))
        if r is None:
            raise RowgenError('%s: %s not on the disc' % (self.path, parts[0]))
        data = self.disc.pkg_read(r[2], r[3])
        for p in parts[1:]:
            if data[:4] == b'MPK ':
                units = dict(K.mpk_split(data))
            elif data[:4] == b'ARC\x01':
                units = dict(K.arc_split(data))
            else:
                raise RowgenError('%s: %s is not an MPK / ARC container' % (self.path, ns))
            if p not in units:
                raise RowgenError('%s: no member %s in %s' % (self.path, p, ns))
            data = units[p]
        self._chunks[ns] = data
        return data

    def word(self, img, va):
        return struct.unpack_from('<I', self.img[img], va - IMAGES[img][1])[0]

    def bytes_at(self, img, va, n):
        o = va - IMAGES[img][1]
        if o < 0 or o + n > len(self.img[img]):
            raise RowgenError('%s 0x%08x + %d outside the image' % (img, va, n))
        return bytes(self.img[img][o:o + n])


# ---------------------------------------------------------------- field values
def field(p, path, what):
    """registry path -> list of ints. row.X / install.X, X.N = list item, X.* = whole list, int = constant"""
    if isinstance(path, int):
        return [path]
    if path == 'install.manikin_name' and 'manikin_name' not in p['install']:
        return [p['row']['name_index']]                 # P2.3 Q9 default: manikin name = name_index
    keys = path.split('.')
    node = p.get(keys[0])
    for k in keys[1:]:
        if k == '*':
            break
        if isinstance(node, list):
            node = node[int(k)] if int(k) < len(node) else None
        elif isinstance(node, dict):
            node = node.get(k)
        else:
            node = None
        if node is None:
            raise RowgenError('%s: registry %s has no %s (needed by %s)' % (p['package'], p['package'], path, what))
    vals = node if isinstance(node, list) else [node]
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
        raise RowgenError('%s: %s = %r is not an integer (needed by %s)' % (p['package'], path, node, what))
    return list(vals)


def pack(p, part, what):
    vals = []
    for f in part['fields']:
        vals += field(p, f, what)
    try:
        return struct.pack(part['fmt'], *vals), vals
    except struct.error as ex:
        raise RowgenError('%s: values %s do not fit %s (%s): %s' % (p['package'], vals, part['fmt'], what, ex))


def cstr(img_bytes, base, va, limit=64):
    o = va - base
    if not 0 <= o < len(img_bytes):
        return None
    e = img_bytes.find(b'\0', o, o + limit)
    return img_bytes[o:e] if e >= 0 else None


# ---------------------------------------------------------------- generator
class Gen:
    """result of generate(): per table {step, kind, regions, rows, pkg_rows, edits, entries, refused, info}"""

    def __init__(self, clean, pkgs):
        self.clean = clean
        self.pkgs = pkgs
        self.work = {k: bytearray(v) for k, v in clean.img.items()}
        self.tables = {}
        self.order = []
        self.key_pool = {}          # key -> EBOOT VA of its KEY_POOL slot (P2.7)

    def t(self, tid, spec):
        if tid not in self.tables:
            self.tables[tid] = dict(step=spec.get('step', ''), kind=spec.get('kind', 'rows'), regions=[], rows=[],
                                    pkg_rows=[], edits=[], entries=[], refused=[], info=[], chunks={}, blocks=[])
            self.order.append(tid)
        return self.tables[tid]

    def put(self, img, va, data):
        o = va - IMAGES[img][1]
        self.work[img][o:o + len(data)] = data

    def cur(self, img, va, n):
        o = va - IMAGES[img][1]
        return bytes(self.work[img][o:o + n])

    def refusals(self):
        return [(tid, o, why) for tid in self.order for o, why in self.tables[tid]['refused']]


def _region_owner(part):
    base, st = hx(part['base_va']), part['stride']
    return base, base + st * (part['max_owner'] - part['index_base'] + 1)


def _resident(g, specs, key, img):
    """rules 2-3 of _key_target: a key-table pointer in img points at "key", or a 4-aligned copy of "key\\0" is in img"""
    base = IMAGES[img][1]
    data = g.clean.img[img]
    for tid, sp in specs:
        for q in sp.get('parts', []):
            if q['kind'] != 'key_ptr' or q['image'] != img:
                continue
            lo, hi = _region_owner(q)
            for a in range(lo, hi, 4):
                w = struct.unpack_from('<I', data, a - base)[0]
                if w and cstr(data, base, w) == key:
                    return w, 'string of %s 0x%08x' % (tid, a)
    o = data.find(key + b'\0')
    while o >= 0:
        if o % 4 == 0:
            return o + base, 'aligned copy in the image'
        o = data.find(key + b'\0', o + 1)
    return None, None


def _key_target(g, part, specs, p, va):
    """address of the key string for this slot (P2.3 D5): (1) the slot already points at it, (2) a pointer in a
    same-image key table points at it (spec order, index order), (3) any 4-aligned copy in the image, (4) the key's
    EBOOT KEY_POOL slot (P2.7; the EBOOT is mapped while every overlay runs); else None"""
    img = part['image']
    base = IMAGES[img][1]
    data = g.clean.img[img]
    key = p['row']['key'].encode('ascii')
    v = struct.unpack_from('<I', data, va - base)[0]
    if v and cstr(data, base, v) == key:
        return v, 'already points at "%s"' % key.decode()
    r = _resident(g, specs, key, img)
    if r[0] is not None:
        return r
    if key.decode() in g.key_pool:
        return g.key_pool[key.decode()], 'KEY_POOL slot (EBOOT)'
    return None, None


def _owner_row(g, tid, spec, part, specs):
    T = g.t(tid, spec)
    img, base, st = part['image'], hx(part['base_va']), part['stride']
    lo, hi = _region_owner(part)
    T['regions'].append((img, lo, hi))
    empty = bytes.fromhex(part['empty'])
    label = '%s%s' % (tid, '' if part['part'] == 'row' else '.' + part['part'])
    for p in g.pkgs:
        o = p['row']['owner']
        idx = o - part['index_base']
        if o > part['max_owner'] or idx < 0:
            T['refused'].append((o, '%s: no row for owner %d (the table ends at owner %d%s)' % (
                label, o, part['max_owner'], '; ' + part['full'] if part.get('full') else '')))
            continue
        va = base + st * idx
        try:
            if part['kind'] == 'key_ptr':
                tgt, how = _key_target(g, part, specs, p, va)
                if tgt is None:
                    T['refused'].append((o, '%s: no resident key string "%s" in %s (P2.3 Q8: the installer needs a '
                                            'fixed string home first)' % (label, p['row']['key'], img)))
                    continue
                val, vals = struct.pack('<I', tgt), [tgt]
            else:
                val, vals = pack(p, part, label)
                how = None
        except RowgenError as ex:
            T['refused'].append((o, str(ex)))
            continue
        old = bytes(g.clean.img[img][va - IMAGES[img][1]:va - IMAGES[img][1] + st])
        if old != empty and old != val:
            T['refused'].append((o, '%s: slot 0x%08x holds %s (vanilla data, not the free value %s)' % (
                label, va, old.hex(), empty.hex())))
            continue
        g.put(img, va, val)
        T['entries'].append(dict(part=part['part'], owner=o, image=img, va='0x%08x' % va, old=old.hex(), new=val.hex(),
                                 values=vals, note=how))


def _list_row(g, tid, spec, part):
    T = g.t(tid, spec)
    img, base, st = part['image'], hx(part['base_va']), part['stride']
    term = bytes.fromhex(part['terminator']) if part.get('terminator') else None
    end = hx(part['end_va']) if term else base + st * part['rows']
    T['regions'].append((img, base, end))
    clean = g.clean.img[img]
    cb = IMAGES[img][1]

    def term_index(data):
        i = 0
        while base + st * i + len(term) <= end:
            o = base + st * i - cb
            if data[o:o + len(term)] == term:
                return i
            i += 1
        return None
    nrows = term_index(clean) if term else part['rows']
    if nrows is None:
        raise RowgenError('%s: no terminator %s before 0x%08x in the clean image' % (tid, part['terminator'], end))
    used = {}
    for p in g.pkgs:
        o = p['row']['owner']
        if part.get('optional') and p['install'].get(part['slot'].split('.', 1)[1]) is None:
            # P2.15: an optional list (the assist picker order): a package without the field is not listed, no refusal
            T['info'].append('%s.%s: owner %d has no %s: not listed' % (tid, part['part'], o, part['slot']))
            continue
        try:
            slot = p['install'].get(part['slot'].split('.', 1)[1])
            if slot is None:
                raise RowgenError('%s: registry %s has no %s' % (tid, p['package'], part['slot']))
            val, vals = pack(p, part, tid)
        except RowgenError as ex:
            T['refused'].append((o, str(ex)))
            continue
        if isinstance(slot, int) and not isinstance(slot, bool):
            if not 0 <= slot < nrows:
                T['refused'].append((o, '%s: slot %d outside rows 0..%d' % (tid, slot, nrows - 1)))
                continue
            if slot in used:
                T['refused'].append((o, '%s: row %d already taken by owner %d' % (tid, slot, used[slot])))
                continue
            va = base + st * slot
            old = g.cur(img, va, st)
            note = 'reuses row %d (clean values %s)' % (slot, list(struct.unpack(part['fmt'], old)))
        elif slot == 'append':
            if term is None:
                T['refused'].append((o, '%s: no free row for owner %d (%s)' % (tid, o, part.get('full', 'table full'))))
                continue
            t = term_index(g.work[img])
            nxt = base + st * (t + 1)
            va = base + st * t
            pad = g.cur(img, va + len(term), st)          # rest of the terminator row + the new terminator's bytes
            if nxt + len(term) > end or any(pad):
                T['refused'].append((o, '%s: no free row for owner %d (row %d at 0x%08x is the -1 end; the new end '
                                        'would be at 0x%08x, limit 0x%08x%s)' % (
                                            tid, o, t, va, nxt, end, '; ' + part['full'] if part.get('full') else '')))
                continue
            old = g.cur(img, va, st)
            slot = t
            note = 'appended at row %d, new end at 0x%08x' % (t, nxt)
            g.put(img, nxt, term)
        else:
            T['refused'].append((o, '%s: slot %r is neither a row number nor "append"' % (tid, slot)))
            continue
        used[slot] = o
        g.put(img, va, val)
        T['entries'].append(dict(part=part['part'], owner=o, image=img, va='0x%08x' % va, old=old.hex(), new=val.hex(),
                                 values=vals, note=note))


def _fixed_slots(g, tid, spec, part):
    T = g.t(tid, spec)
    img, base, st = part['image'], hx(part['base_va']), part['stride']
    T['regions'].append((img, base, base + st * part['slots']))
    empty = bytes.fromhex(part['empty'])
    k = 0
    for p in g.pkgs:
        o = p['row']['owner']
        if part.get('when_feature') and part['when_feature'] not in p['row']['features']:
            T['info'].append('%s.%s: owner %d has no %s feature: no slot' % (tid, part['part'], o, part['when_feature']))
            continue
        if k >= part['slots']:
            if part.get('overflow') == 'superseded':     # P2.7: an unread legacy copy (the live table is elsewhere)
                T['info'].append('%s.%s: owner %d not written here (%s)' % (tid, part['part'], o, part.get('superseded_by')))
                continue
            T['refused'].append((o, '%s.%s: no free slot for owner %d (%d slot(s) used; %s)' % (
                tid, part['part'], o, part['slots'], part.get('full', 'full'))))
            continue
        va = base + st * k
        try:
            val, vals = pack(p, part, tid)
        except RowgenError as ex:
            T['refused'].append((o, str(ex)))
            continue
        old = g.cur(img, va, st)
        if old != empty and old != val:
            T['refused'].append((o, '%s.%s: slot 0x%08x holds %s' % (tid, part['part'], va, old.hex())))
            continue
        g.put(img, va, val)
        T['entries'].append(dict(part=part['part'], owner=o, image=img, va='0x%08x' % va, old=old.hex(), new=val.hex(),
                                 values=vals, note='slot %d' % k))
        k += 1


def _key_pool(g, tid, spec, part, specs):
    """P2.7 (P2.3 Q8): every package key that is not resident (rules 2-3) in EVERY image of the key_ptr tables gets a
    KEY_POOL slot (owner order): "key\\0" padded to `size`. Slots nobody needs stay as they are (the OXT block writes
    them 0), so a roster without new keys has no region here (pre-P2.7 discs check IDENTICAL)."""
    T = g.t(tid, spec)
    img, base, size, slots = part['image'], hx(part['base_va']), part['size'], part['slots']
    imgs = sorted({q['image'] for _, sp in specs for q in sp.get('parts', []) if q['kind'] == 'key_ptr'},
                  key=IMAGE_ORDER.index)
    k = 0
    for p in g.pkgs:
        o, key = p['row']['owner'], p['row']['key']
        need = [im for im in imgs if _resident(g, specs, key.encode('ascii'), im)[0] is None]
        if not need:
            T['info'].append('%s: key "%s" is resident in %s: no pool slot' % (tid, key, ', '.join(imgs)))
            continue
        if len(key) + 1 > size:
            T['refused'].append((o, '%s: key "%s" + NUL does not fit a %d-B slot' % (tid, key, size)))
            continue
        if k >= slots:
            T['refused'].append((o, '%s: no free KEY_POOL slot for owner %d ("%s"; %d slot(s): %s)' % (
                tid, o, key, slots, part.get('full', 'full'))))
            continue
        va = base + size * k
        val = key.encode('ascii') + bytes(size - len(key))
        T['regions'].append((img, va, va + size))
        old = g.cur(img, va, size)
        g.put(img, va, val)
        g.key_pool[key] = va
        T['entries'].append(dict(part=part['part'], owner=o, image=img, va='0x%08x' % va, old=old.hex(), new=val.hex(),
                                 values=[key], note='KEY_POOL slot %d (not resident in %s)' % (k, ', '.join(need))))
        k += 1


def grid_rows_count(pkgs, src_rows, cap_rows):
    """rows of the moved QB / select-grid table: the vanilla rows (row src_rows - 1 = the random cell) + one per
    package with install.qb_row "append", at most cap_rows (34 cells per page, P0.5)"""
    return min(cap_rows, src_rows + sum(1 for p in pkgs if p['install'].get('qb_row') == 'append'))


def _int_slot(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _moved_rows(g, tid, spec, part):
    """P2.7 (P0.5 recipe): a table that moves to a new home. Old home (src) = the vanilla rows; rows the packages
    REUSE (int slot) are also written at the old home ("mirror": the old bytes stay what pre-P2.7 discs carry);
    "append" rows exist at the new home only. New home block = magic (4 B), u8 rows, u8 capacity, u8 1, u8 0, then
    cap_rows rows (unused rows 0) -> T['blocks'] (not in the work images)."""
    T = g.t(tid, spec)
    simg, sva, st, srows = part['src_image'], hx(part['src_va']), part['stride'], part['src_rows']
    cap, hva = part['cap_rows'], hx(part['header_va'])
    rva = hva + 8
    sb = IMAGES[simg][1]
    T['regions'].append((simg, sva, sva + st * srows))
    rows = [bytes(g.clean.img[simg][sva + st * i - sb:sva + st * (i + 1) - sb]) for i in range(srows)]
    used, n = {}, srows
    for p in g.pkgs:
        o = p['row']['owner']
        try:
            slot = p['install'].get(part['slot'].split('.', 1)[1])
            if slot is None:
                raise RowgenError('%s: registry %s has no %s' % (tid, p['package'], part['slot']))
            val, vals = pack(p, part, tid)
        except RowgenError as ex:
            T['refused'].append((o, str(ex)))
            continue
        if _int_slot(slot):
            if not 0 <= slot < srows or slot in part.get('reserved_rows', []):
                T['refused'].append((o, '%s: row %d is not a reusable vanilla row (0..%d, reserved %s)' % (
                    tid, slot, srows - 1, part.get('reserved_rows', []))))
                continue
            if slot in used:
                T['refused'].append((o, '%s: row %d already taken by owner %d' % (tid, slot, used[slot])))
                continue
            old = rows[slot]
            rows[slot] = val
            if part.get('mirror'):
                g.put(simg, sva + st * slot, val)
            note = 'reuses row %d (clean values %s)%s' % (slot, list(struct.unpack(part['fmt'], old)),
                                                          ', mirrored at the old home' if part.get('mirror') else '')
        elif slot == 'append':
            if n >= cap:
                T['refused'].append((o, '%s: no free row for owner %d (%d rows = %d cells per page; %s)' % (
                    tid, o, n, cap, part.get('full', 'full'))))
                continue
            slot, old, note = n, bytes(st), 'appended at row %d (new home only)' % n
            rows.append(val)
            n += 1
        else:
            T['refused'].append((o, '%s: slot %r is neither a row number nor "append"' % (tid, slot)))
            continue
        used[slot] = o
        T['entries'].append(dict(part=part['part'], owner=o, image=part['image'], va='0x%08x' % (rva + st * slot),
                                 old=old.hex(), new=val.hex(), values=vals, note=note))
    rows += [bytes(st)] * (cap - len(rows))
    magic = part['magic'].encode('ascii')
    data = magic + struct.pack('<BBBB', n, cap, 1, 0) + b''.join(rows)
    T['nrows'] = n
    T['blocks'].append(dict(image=part['image'], va=hva, data=data, magic=magic,
                            note='%s new home: %d of %d rows (old home %s 0x%08x, %d rows)' % (
                                tid, n, cap, simg, sva, srows)))


def title_callers(pkgs):
    """[(package, install.title_call)] in owner order: caller index = vanilla callers + position (P2.7)"""
    return [(p, p['install']['title_call']) for p in pkgs if p['install'].get('title_call')]


def _title_call(g, tid, spec):
    """P2.7 #17 (D13): the title-call caller tables (menu FUN_089deaa8 / picker FUN_089dfd6c), R4's layout made
    generic. N = vanilla callers (34) + packages with install.title_call {sqe, ddd, days}; caller index = 34 + position
    (owner order). With packages: the DDD pointer table moves to `ddd_table` (N words; base word ddd_base_va), the
    vanilla DDD strings + every package string are packed (NUL-terminated) first-fit into the free bytes after the DDD
    table (up to a_end) and after the SQE table (up to b_end), the rest of both areas 0; bound word = sltiu N; the day
    table entries of each package's days = its index. No package -> the clean bytes. Sora-only = R4's 155 words.
    Output = imm-style edits (the package stores title_call as a patch)."""
    T = g.t(tid, spec)
    pr = spec['params']
    img = pr['image']
    base = IMAGES[img][1]
    cl = g.clean.img[img]
    bound, dbase = hx(pr['bound_va']), hx(pr['ddd_base_va'])
    sqe_t, old_ddd, new_ddd = hx(pr['sqe_table']), hx(pr['ddd_table_old']), hx(pr['ddd_table'])
    a_end, b_end, day_t = hx(pr['a_end']), hx(pr['b_end']), hx(pr['day_table'])
    lo, hi = hx(pr['area'][0]), hx(pr['area'][1])
    nv = pr['vanilla_callers']
    for r in ((img, bound, bound + 4), (img, dbase, dbase + 4), (img, lo, hi), (img, day_t, day_t + 4 * 31)):
        T['regions'].append(r)
    cw = g.clean.word(img, bound)
    if cw & 0xFFFF != nv or cw >> 16 != 0x2CA6 or g.clean.word(img, dbase) & 0xFFFF != old_ddd & 0xFFFF:
        raise RowgenError('%s: clean bound / DDD base words are not the vanilla title-call code' % tid)
    callers = title_callers(g.pkgs)
    days = list(struct.unpack_from('<31I', cl, day_t - base))
    taken = {}
    ok = []
    for p, tc in callers:
        o = p['row']['owner']
        try:
            sqe, ddd, dd = tc['sqe'], tc.get('ddd'), tc['days']
            if not (isinstance(sqe, str) and sqe and (ddd is None or isinstance(ddd, str) and ddd)):
                raise RowgenError('%s: install.title_call needs sqe (file stem) and ddd (file stem or null)' % tid)
            if not isinstance(dd, list) or not all(_int_slot(d) and 1 <= d <= 31 for d in dd):
                raise RowgenError('%s: install.title_call.days must be days of the month 1..31' % tid)
            clash = [d for d in dd if d in taken]
            if clash:
                raise RowgenError('%s: day(s) %s already taken by owner %s' % (tid, clash, [taken[d] for d in clash]))
        except (RowgenError, KeyError, TypeError) as ex:
            T['refused'].append((o, str(ex) if isinstance(ex, RowgenError) else '%s: bad install.title_call %r' % (tid, tc)))
            continue
        for d in dd:
            taken[d] = o
        ok.append((p, sqe, ddd, dd))
    if not ok:
        return
    n = nv + len(ok)
    mem = bytearray(cl[lo - base:hi - base])

    def put(va, raw):
        mem[va - lo:va - lo + len(raw)] = raw
    put(new_ddd, bytes(a_end - new_ddd))
    put(sqe_t + 4 * nv, bytes(b_end - sqe_t - 4 * nv))
    free = [[new_ddd + 4 * n, a_end], [sqe_t + 4 * n, b_end]]
    if free[0][0] > a_end or free[1][0] > b_end:
        T['refused'].append((ok[-1][0]['row']['owner'], '%s: %d callers: the pointer tables do not fit (%s)' % (
            tid, n, pr.get('full', 'full'))))
        return
    vdd = []
    for i in range(nv):
        ptr = struct.unpack_from('<I', cl, old_ddd + 4 * i - base)[0]
        vdd.append(cstr(cl, base, ptr).decode('ascii') if ptr else None)
    ptrs = {}
    for st in [x for x in vdd if x] + [x for _, sq, dd_, _ in ok for x in (sq, dd_) if x]:
        if st in ptrs:
            continue
        raw = st.encode('ascii') + b'\0'
        for f in free:
            if f[0] + len(raw) <= f[1]:
                put(f[0], raw)
                ptrs[st] = f[0]
                f[0] += len(raw)
                break
        else:
            T['refused'].append((None, '%s: string "%s" does not fit (%d callers; %s)' % (tid, st, n, pr.get('full', 'full'))))
            return
    ddd_ptrs = [ptrs[x] if x else 0 for x in vdd] + [ptrs[d] if d else 0 for _, _, d, _ in ok]
    put(new_ddd, struct.pack('<%dI' % n, *ddd_ptrs))
    put(sqe_t + 4 * nv, struct.pack('<%dI' % len(ok), *[ptrs[sq] for _, sq, _, _ in ok]))
    for i, (p, sq, d, dd) in enumerate(ok):
        for day in dd:
            days[day - 1] = nv + i
        T['entries'].append(dict(part='caller', owner=p['row']['owner'], image=img, va='0x%08x' % (sqe_t + 4 * (nv + i)),
                                 old='', new='%08x' % ptrs[sq], values=[nv + i] + dd,
                                 note='caller %d: %s / %s, days %s' % (nv + i, sq, d, dd)))
    T['info'].append('%s: %d callers, free string bytes %d + %d' % (tid, n, free[0][1] - free[0][0], free[1][1] - free[1][0]))
    new = {bound: (cw & 0xFFFF0000) | n, dbase: (g.clean.word(img, dbase) & 0xFFFF0000) | (new_ddd & 0xFFFF)}
    for va in range(lo, hi, 4):
        new[va] = struct.unpack_from('<I', mem, va - lo)[0]
    for i, v in enumerate(days):
        new[day_t + 4 * i] = v
    for va in sorted(new):
        w = new[va]
        c = g.clean.word(img, va)
        if w != c:
            T['edits'].append({'image': img, 'new': '0x%08x' % w, 'old': '0x%08x' % c, 'va': '0x%08x' % va})
            g.put(img, va, struct.pack('<I', w))


def _grid_append(g, tid, spec, part):
    T = g.t(tid, spec)
    ns = part['ns']
    data = g.clean.chunk(ns)
    codec = K.leaf_codec(ns)
    if codec is None or codec[0] != 'grid' or codec[2] != part['row_size']:
        raise RowgenError('%s: %s is not a grid of %d-B rows in containers.py' % (tid, ns, part['row_size']))
    head, rows, tail, rsz, cnt = K.grid_parts(codec, data)
    owners = [struct.unpack_from('<H', r, 2)[0] for r in rows]
    T['chunks'][ns] = data
    n = len(rows)
    for p in g.pkgs:
        o = p['row']['owner']
        try:
            src = field(p, part['tail_from_owner'], tid)[0]
        except RowgenError as ex:
            T['refused'].append((o, str(ex)))
            continue
        if o in owners:
            T['refused'].append((o, '%s: owner %d already has a row in the clean table' % (tid, o)))
            continue
        if src not in owners:
            T['refused'].append((o, '%s: no clean row for owner %d to copy' % (tid, src)))
            continue
        if n >= part['max_rows']:
            T['refused'].append((o, '%s: %d rows = the table limit %d' % (tid, n, part['max_rows'])))
            continue
        vals = []
        for f in part['fields']:
            vals += [n] if f == '@index' else field(p, f, tid)
        raw = struct.pack(part['fmt'], *vals)
        raw += rows[owners.index(src)][len(raw):]
        T['pkg_rows'].append({'key': {'at': n}, 'ns': ns, 'op': 'add', 'raw': raw.hex()})
        T['entries'].append(dict(part=part['part'], owner=o, image=ns, va=None, old='', new=raw.hex(), values=vals,
                                 note='row %d = copy of owner %d\'s row' % (n, src)))
        n += 1


def imm_values(spec, pkgs, clean):
    pr = spec.get('params', {})
    names = {s['value'] for s in spec['sites']}
    out = {}
    if 'ablt_cap' in names:
        codec = K.leaf_codec(pr['rows_ns'])
        rows = K.grid_parts(codec, clean.chunk(pr['rows_ns']))[1]
        out['ablt_cap'] = max(pr['floor'], len(rows) + sum(p['install'].get('ablt_rows', 0) for p in pkgs))
        miss = [p['package'] for p in pkgs if 'ablt_rows' not in p['install']]
        if miss:
            raise RowgenError('ablt_cap: registry %s has no install.ablt_rows' % ', '.join(miss))
    if any(n.startswith('jb_') for n in names):
        n = pr['vanilla_n'] + sum(1 for p in pkgs if p['install'].get('jukebox_group') is True)
        rb = pr['char_list'] + 2 * n
        cap = (pr['row_end'] - rb) // 2
        if cap < pr.get('min_row_cap', 0):        # P2.7 B#6a: the voice-row list must still hold the largest group
            raise RowgenError('jukebox_list_code: %d Jukebox characters leave %d voice rows < the largest voice group '
                              '(%d rows): move the buffer (module) first' % (n, cap, pr['min_row_cap']))
        out.update(jb_n_plus_1=n + 1, jb_n=n, jb_2n=2 * n, jb_rowcap_plus_1=cap + 1, jb_rowcap=cap, jb_rowbase=rb,
                   jb_2rowcap=2 * cap)
    if 'assist_drop' in names:
        out['assist_drop'] = 0x7F if any(p['row']['owner'] == 33 for p in pkgs) else 0x21
    if 'card_cap' in names:
        import registry as REGM                 # P3.8: the packed save's cap (= 57 - owner for owners 33 / 34)
        slots = [REGM.r2_card(p['row']['owner']) for p in pkgs if 'RECORD_SLOT' in p['row']['features']]
        out['card_cap'] = min(slots) if slots else pr['vanilla']
    if 'uicn_alloc' in names:                   # P2.7 B#4: FUN_088cc1d0's heap buffer for the uicn chunk
        codec = K.leaf_codec(pr['rows_ns'])
        rows = K.grid_parts(codec, clean.chunk(pr['rows_ns']))[1]
        miss = [p['package'] for p in pkgs if 'uicn' not in p['install']]
        if miss:
            raise RowgenError('uicn_alloc: registry %s has no install.uicn (list of added icon rows)' % ', '.join(miss))
        n = len(rows) + sum(len(p['install']['uicn']) for p in pkgs)
        out['uicn_alloc'] = max(pr['floor'], pr['header'] + pr['row'] * n)
    if any(n.startswith('grid_') for n in names):   # P2.7 B#16: row bounds of the moved QB / select-grid table
        n = grid_rows_count(pkgs, pr['src_rows'], pr['cap_rows'])
        out['grid_nrows'] = n
        out['grid_build'] = pr['src_rows'] - 1 if n == pr['src_rows'] else n
    return out


def _imm(g, tid, spec):
    T = g.t(tid, spec)
    try:
        vals = imm_values(spec, g.pkgs, g.clean)
    except RowgenError as ex:
        T['refused'].append((None, str(ex)))
        return
    for s in spec['sites']:
        img, va = s['image'], hx(s['va'])
        T['regions'].append((img, va, va + 4))
        cw = g.clean.word(img, va)
        if s['value'] not in vals:
            raise RowgenError('%s: no value rule %s' % (tid, s['value']))
        if cw != hx(s['clean']):
            raise RowgenError('%s %s 0x%08x: clean word 0x%08x != spec 0x%08x' % (tid, img, va, cw, hx(s['clean'])))
        v = vals[s['value']]
        if not 0 <= v <= 0x7FFF:
            T['refused'].append((None, '%s 0x%08x: %s = %d does not fit the immediate' % (tid, va, s['value'], v)))
            continue
        nw = (cw & 0xFFFF0000) | v
        if nw != cw:
            T['edits'].append({'image': img, 'new': '0x%08x' % nw, 'old': '0x%08x' % cw, 'va': '0x%08x' % va})
            g.put(img, va, struct.pack('<I', nw))
        T['entries'].append(dict(part=s['value'], owner=None, image=img, va='0x%08x' % va, old='%08x' % cw,
                                 new='%08x' % nw, values=[v], note=None))


def _img_rows(g, sites):
    """cut img: rows per table exactly like extract.code_diffs (changed words, contiguous words merged)"""
    for tid in g.order:
        T = g.tables[tid]
        if T['kind'] in ('imm', 'title_call'):
            continue
        words = set()
        for img, lo, hi in T['regions']:
            for va in range(lo & ~3, (hi + 3) & ~3, 4):
                words.add((IMAGE_ORDER.index(img), va, img))
        rows = []
        for _, va, img in sorted(words):
            base = IMAGES[img][1]
            a = g.clean.img[img][va - base:va - base + 4]
            b = bytes(g.work[img][va - base:va - base + 4])
            if a == b:
                continue
            if rows and rows[-1]['ns'] == 'img:' + img and rows[-1]['_end'] == va:
                rows[-1]['_old'] += a
                rows[-1]['_new'] += b
                rows[-1]['_end'] = va + 4
                continue
            s = next((x for x in sites if x[0] == img and x[1] <= va < x[2] and x[3] == tid), None)
            note = (s[5] or s[4]) if s else 'rowgen %s (no code_sites.json range yet)' % tid
            rows.append({'fields': {'va': '0x%08x' % va}, 'key': {'at': va}, 'note': note, 'ns': 'img:' + img,
                         '_old': a, '_new': b, '_end': va + 4, 'op': 'replace'})
        for r in rows:
            r['old_raw'], r['raw'] = r.pop('_old').hex(), r.pop('_new').hex()
            r.pop('_end')
        T['rows'] = rows


def generate(pkgs, clean, spec=None):
    """pkgs: registry.load_source dicts; clean: DiscImages of the clean dump -> Gen"""
    spec = spec if spec is not None else load_spec()
    g = Gen(clean, pkgs)
    for tid, sp in spec:                        # P2.7: key pool slots first (key_ptr rule 4 reads them)
        for part in sp.get('parts', []):
            if part['kind'] == 'key_pool':
                _key_pool(g, tid, sp, part, spec)
    for tid, sp in spec:
        if sp.get('kind') == 'imm':
            _imm(g, tid, sp)
            continue
        if sp.get('kind') == 'title_call':
            _title_call(g, tid, sp)
            continue
        for part in sp['parts']:
            k = part['kind']
            if k == 'key_pool':
                continue
            if k == 'moved_rows':
                _moved_rows(g, tid, sp, part)
            elif k in ('owner_row', 'key_ptr'):
                _owner_row(g, tid, sp, part, spec)
            elif k == 'list_row':
                _list_row(g, tid, sp, part)
            elif k == 'fixed_slots':
                _fixed_slots(g, tid, sp, part)
            elif k == 'grid_append':
                _grid_append(g, tid, sp, part)
            else:
                raise RowgenError('%s: unknown part kind %s' % (tid, k))
    _img_rows(g, load_sites())
    return g


def expected_chunk(g, tid, ns):
    """clean chunk + the generated grid rows (containers.apply_grid)"""
    T = g.tables[tid]
    return K.apply_grid(K.leaf_codec(ns), T['chunks'][ns], [r for r in T['pkg_rows'] if r['ns'] == ns])


# ---------------------------------------------------------------- checks
def check_disc(g, disc):
    """-> [(table, verdict, [detail lines])]"""
    out = []
    for tid in g.order:
        T = g.tables[tid]
        det = []
        for img, lo, hi in T['regions']:
            base = IMAGES[img][1]
            exp = bytes(g.work[img][lo - base:hi - base])
            got = disc.bytes_at(img, lo, hi - lo)
            if exp != got:
                offs = [i for i in range(len(exp)) if exp[i] != got[i]]
                for i in offs[:8]:
                    det.append('%s 0x%08x: expected %02x, disc %02x' % (img, lo + i, exp[i], got[i]))
                if len(offs) > 8:
                    det.append('... %d differing bytes in %s 0x%08x-0x%08x' % (len(offs), img, lo, hi))
        for ns in T['chunks']:
            exp = expected_chunk(g, tid, ns)
            got = disc.chunk(ns)
            if exp != got:
                i = next((k for k in range(min(len(exp), len(got))) if exp[k] != got[k]), min(len(exp), len(got)))
                det.append('%s: %d B expected, disc %d B, first difference at +0x%x' % (ns, len(exp), len(got), i))
        for b in T['blocks']:                   # P2.7 moved tables: checked where the disc has the new home
            got = disc.bytes_at(b['image'], b['va'], len(b['data']))
            if got[:len(b['magic'])] != b['magic']:
                T.setdefault('notes', []).append('no %s block at %s 0x%08x on this disc (table not moved: pre-P2.7 '
                                                 'layout): old home checked only' % (b['magic'].decode(), b['image'],
                                                                                     b['va']))
                continue
            if got != b['data']:
                offs = [i for i in range(len(got)) if got[i] != b['data'][i]]
                for i in offs[:8]:
                    det.append('%s 0x%08x (%s block): expected %02x, disc %02x' % (
                        b['image'], b['va'] + i, b['magic'].decode(), b['data'][i], got[i]))
                if len(offs) > 8:
                    det.append('... %d differing bytes in the %s block' % (len(offs), b['magic'].decode()))
            else:
                T.setdefault('notes', []).append('%s block at %s 0x%08x IDENTICAL (%s)' % (
                    b['magic'].decode(), b['image'], b['va'], b['note']))
        out.append((tid, 'IDENTICAL' if not det else 'DIFF', det))
    return out


def norm_row(r):
    return {k: r.get(k) for k in ('ns', 'op', 'key', 'old_raw', 'raw', 'fields', 'note') if k in r}


def check_pkg(g, pkg_dir):
    with open(os.path.join(pkg_dir, 'manifest.json'), encoding='utf-8') as f:
        man = json.load(f)
    out = []
    for tid in g.order:
        T = g.tables[tid]
        det = []
        if T['kind'] in ('imm', 'title_call'):
            have = []
            if tid in man.get('patches', []):
                with open(os.path.join(pkg_dir, 'patches', tid + '.json'), encoding='utf-8') as f:
                    have = json.load(f)['edits']
            mine = sorted((e['va'], e['image'], e['old'], e['new']) for e in T['edits'])
            theirs = sorted((e['va'], e['image'], e.get('old'), e.get('new')) for e in have
                            if any(e['image'] == img and lo <= int(e['va'], 16) < hi for img, lo, hi in T['regions']))
            if mine != theirs:
                det.append('generated %s' % mine)
                det.append('package   %s' % theirs)
            kept = len(have) - len(theirs)
            info = '%d edit(s)%s' % (len(mine), ', %d other edit(s) of the patch kept' % kept if kept else '')
            out.append((tid, 'IDENTICAL' if not det else 'DIFF', det, info))
            continue
        rows = []
        if tid in man.get('rows', []):
            with open(os.path.join(pkg_dir, 'rows', tid + '.json'), encoding='utf-8') as f:
                rows = json.load(f)['rows']
        gen_ns = {r['ns'] for r in T['pkg_rows']} | {'img:'}
        cover = [r for r in rows if r['ns'].startswith('img:') or r['ns'] in gen_ns]
        kept = len(rows) - len(cover)
        mine = [norm_row(r) for r in T['rows'] + T['pkg_rows']]
        theirs = [norm_row(r) for r in cover]
        key = lambda r: (r['ns'], str(r['key']['at']))  # noqa: E731
        mine.sort(key=key)
        theirs.sort(key=key)
        if mine != theirs:
            bytes_same = [{k: v for k, v in r.items() if k != 'note'} for r in mine] == \
                         [{k: v for k, v in r.items() if k != 'note'} for r in theirs]
            if bytes_same:
                det.append('bytes identical, note text differs')
            for r in mine:
                if r not in theirs:
                    det.append('generated only: %s' % json.dumps(r, sort_keys=True))
            for r in theirs:
                if r not in mine:
                    det.append('package only:   %s' % json.dumps(r, sort_keys=True))
        info = '%d row(s)%s' % (len(mine), ', %d asset row(s) kept from the package' % kept if kept else '')
        out.append((tid, 'IDENTICAL' if not det else 'DIFF', det, info))
    return out


# ---------------------------------------------------------------- reports
def summary(g):
    lines = []
    for tid in g.order:
        T = g.tables[tid]
        n = len(T['rows']) + len(T['pkg_rows']) + len(T['edits'])
        lines.append('%-4s %-20s %d row(s)/edit(s), %d entr%s, %d refused' % (
            T['step'], tid, n, len(T['entries']), 'y' if len(T['entries']) == 1 else 'ies', len(T['refused'])))
        for e in T['entries']:
            lines.append('       %-10s owner %-4s %-15s %-10s %s -> %s%s' % (
                e['part'], e['owner'] if e['owner'] is not None else '-', e['image'], e['va'] or '', e['old'] or '-',
                e['new'], '  (%s)' % e['note'] if e['note'] else ''))
        for b in T['blocks']:
            lines.append('       block %s %s 0x%08x %d B: %s' % (b['magic'].decode(), b['image'], b['va'], len(b['data']),
                                                             b['note']))
        for o, why in T['refused']:
            lines.append('       REFUSED owner %s: %s' % (o if o is not None else '-', why))
        for i in T['info']:
            lines.append('       note: %s' % i)
    for tid, sp in not_generated():
        lines.append('%-4s %-20s not generated: %s' % (sp.get('step', ''), tid, sp['why']))
    return lines


def to_json(g):
    return {'format': 'rowgen v1 (P2.3 step 1)', 'clean': os.path.basename(g.clean.path),
            'registries': [p['package'] for p in g.pkgs],
            'tables': {tid: dict({k: g.tables[tid][k] for k in ('step', 'kind', 'rows', 'pkg_rows', 'edits', 'entries',
                                                                 'refused', 'info')},
                                 blocks=[dict(image=b['image'], va='0x%08x' % b['va'], data=b['data'].hex(),
                                              magic=b['magic'].decode(), note=b['note']) for b in g.tables[tid]['blocks']])
                       for tid in g.order}}


def write_json(path, obj):
    real = os.path.realpath(path)
    if real.lower().endswith('.iso') or os.sep + 'packages' + os.sep in real:
        raise RowgenError('refusing to write %s (iso / packages/)' % path)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1)
        f.write('\n')
    print('wrote %s' % path)


# ---------------------------------------------------------------- selftest
def selftest(clean):
    """refusal cases on synthetic copies of the registry sources (no disc written)"""
    import copy
    ok = True
    sora = REG.load_source(registry_path('sora'))
    t34 = REG.load_source(registry_path('test34'))

    def run(name, pkgs, expect, spec=None):
        nonlocal ok
        g = generate(pkgs, clean, spec)
        got = [(tid, o) for tid, o, _ in g.refusals()]
        hit = all(x in got for x in expect)
        print('case %-40s %s' % (name, 'OK' if hit else 'MISSED (refused %s)' % got))
        ok &= hit
        return g
    g = run('sora alone: no refusal', [sora], [])
    ok &= not g.refusals()
    # P2.7: the grid rows moved (GRD1 block) and new keys have a KEY_POOL slot -> only these stay full for owner 34
    exp34 = [('records_icons', 34), ('select_panel_list', 34), ('ex_mode_page', 34)]
    g = run('sora+test34: full tables refuse 34', [sora, t34], exp34)
    extra = [x for x in [(tid, o) for tid, o, _ in g.refusals()] if x not in exp34]
    print('case %-40s %s' % ('sora+test34: nothing else refused', 'OK' if not extra else 'UNEXPECTED %s' % extra))
    ok &= not extra

    def imm(g, tid):
        return [int(e['new'], 16) & 0xFFFF for e in g.tables[tid]['entries']]
    blk = g.tables['qb_grid_rows']['blocks'][0]['data']
    want = (imm(g, 'qb_grid_bounds') == [0x22, 0x22, 0x22] and blk[:8] == b'GRD1\x22\x22\x01\x00'
            and struct.unpack_from('<HHHHi', blk, 8 + 12 * 33) == (246, 246, 149, 34, 34)
            and struct.unpack_from('<i', blk, 8 + 12 * 31 + 8)[0] == 33
            and g.key_pool == {'tst034': 0x089A8D7C}
            and all(e['new'] == '7c8d9a08' for t in ('name_key_ptrs_eboot', 'battle_name_keys', 'menu_name_keys')
                    for e in g.tables[t]['entries'] if e['owner'] == 34))
    print('case %-40s %s' % ('sora+test34: grid row 33, bounds 34, pool', 'OK' if want else 'WRONG'))
    ok &= want
    g1 = generate([sora], clean)
    b1 = g1.tables['qb_grid_rows']['blocks'][0]['data']
    want = (imm(g1, 'qb_grid_bounds') == [0x20, 0x21, 0x21] and b1[4] == 33 and b1[8 + 12 * 33:] == bytes(12)
            and not g1.key_pool and not g1.tables['key_pool']['regions']
            and imm(g1, 'uicn_alloc') == [0xD24] and imm(g1, 'ablt_cap') == [832])
    print('case %-40s %s' % ('sora alone: vanilla bounds, no pool slot', 'OK' if want else 'WRONG'))
    ok &= want
    t35g = copy.deepcopy(t34)
    t35g['row']['owner'], t35g['package'], t35g['row']['key'] = 35, 'test35', 'tst035'
    run('grid: a 2nd appended row (35 entries)', [sora, t34, t35g], [('qb_grid_rows', 35)])
    t36g = copy.deepcopy(t35g)
    t36g['row']['owner'], t36g['package'], t36g['row']['key'] = 36, 'test36', 'tst036'
    run('key pool: 3 new keys, 2 slots', [t34, t35g, t36g], [('key_pool', 36)])
    reuse32 = copy.deepcopy(t34)
    reuse32['install']['qb_row'] = 32
    run('grid: reuse of the random row 32', [reuse32], [('qb_grid_rows', 34)])
    nouicn = copy.deepcopy(t34)
    del nouicn['install']['uicn']
    run('uicn_alloc: no install.uicn', [nouicn], [('uicn_alloc', None)])
    big = copy.deepcopy(t34)
    big['install']['uicn'] = list(range(20))
    g2 = generate([sora, big], clean)
    want = imm(g2, 'uicn_alloc') == [4 + 8 * (413 + 4 + 20)]
    print('case %-40s %s' % ('uicn_alloc: 437 rows -> 0xDAC', 'OK' if want else 'WRONG %s' % imm(g2, 'uicn_alloc')))
    ok &= want
    # title call (P2.7 #17): Sora alone = R4's 155 words; + test34 = 36 callers; day clash; too many callers
    tc1 = len(g1.tables['title_call']['edits'])
    bw = {e['va']: int(e['new'], 16) for e in g.tables['title_call']['edits']}
    want = tc1 == 155 and bw.get('0x089dec04') == 0x2CA60024 and bw.get('0x089e083c') == 35
    print('case %-40s %s' % ('title call: 155 R4 words; 36 callers', 'OK' if want else 'WRONG (%d, %s)' % (tc1, bw.get('0x089dec04'))))
    ok &= want
    clash = copy.deepcopy(t34)
    clash['install']['title_call'] = dict(clash['install']['title_call'], days=[29])
    run('title call: day 29 taken twice', [sora, clash], [('title_call', 34)])
    many = []
    for k in range(4):
        x = copy.deepcopy(t34)
        x['row']['owner'], x['package'] = 34 + k, 'tc%d' % k
        x['install']['title_call'] = dict(sqe='title_x%d_SQE' % k, ddd='title_x%d_DDD' % k, days=[])
        many.append(x)
    run('title call: 5 package callers do not fit', [sora] + many, [('title_call', None)])
    sp = copy.deepcopy(load_spec())
    for tid, x in sp:
        if tid == 'jukebox_list_code':
            x['params']['min_row_cap'] = 600
    run('jukebox: voice rows below the largest group', [sora], [('jukebox_list_code', None)], sp)
    t35 = copy.deepcopy(t34)
    t35['row']['owner'] = 35
    t35['package'] = 'test35'
    run('owner 35: owner tables end at 34', [t35], [('scenario_names', 35), ('opp_info_name', 35), ('start_preset_table', 35)])
    dup = copy.deepcopy(t34)
    dup['install']['unlock_row'] = 22
    run('reused unlock row taken twice', [sora, dup], [('unlock_table', 34)])
    bad = copy.deepcopy(t34)
    bad['install']['labyrinth_icon'] = 70000
    run('labyrinth icon > u16', [bad], [('labyrinth_face', 34)])
    miss = copy.deepcopy(t34)
    del miss['install']['start_preset']
    run('missing start_preset', [miss], [('start_preset_table', 34)])
    print('SELFTEST', 'PASS' if ok else 'FAIL')
    return ok


# ---------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['gen', 'check', 'tables', 'selftest'])
    ap.add_argument('--registry', action='append', default=[])
    ap.add_argument('--clean', default=CLEAN_DEFAULT)
    ap.add_argument('--disc')
    ap.add_argument('--pkg')
    ap.add_argument('--json')
    ap.add_argument('--dry', action='store_true', help='gen: print only (same as no --json)')
    a = ap.parse_args()
    try:
        if a.cmd == 'tables':
            for tid, sp in load_spec():
                if sp.get('kind') == 'imm':
                    print('%-4s %-20s imm  %s' % (sp['step'], tid, ', '.join('%s %s=%s' % (s['image'][:6], s['va'], s['value'])
                                                                          for s in sp['sites'])))
                    continue
                if 'parts' not in sp:            # title_call (D13): one generated block, described by its params
                    pr = sp.get('params', {})
                    print('%-4s %-20s %-11s %-9s %-14s %s' % (sp['step'], tid, sp.get('kind', ''), '-', pr.get('image', ''),
                          ' '.join('%s=%s' % (k, pr[k]) for k in ('bound_va', 'ddd_table', 'day_table', 'vanilla_callers')
                                   if k in pr)))
                    continue
                for p in sp['parts']:
                    print('%-4s %-20s %-11s %-9s %-14s %s' % (sp['step'], tid, p['kind'], p['part'], p.get('image', p.get('ns', '')),
                          ' '.join('%s=%s' % (k, p[k]) for k in ('base_va', 'stride', 'index_base', 'fmt', 'max_owner', 'slot', 'end_va')
                                   if k in p)))
            for tid, sp in not_generated():
                print('%-4s %-20s not generated: %s' % (sp['step'], tid, sp['why']))
            return 0
        clean = DiscImages(a.clean, need_clean=True)
        if a.cmd == 'selftest':
            return 0 if selftest(clean) else 1
        if not a.registry:
            raise RowgenError('--registry is required')
        pkgs = load_registries(a.registry)
        g = generate(pkgs, clean)
        print('rowgen: registries %s, clean %s' % (', '.join('%s (owner %d)' % (p['package'], p['row']['owner']) for p in pkgs),
                                                    os.path.basename(a.clean)))
        if a.cmd == 'gen':
            for line in summary(g):
                print(line)
            ref = g.refusals()
            print('REFUSED: %d (table, owner) item(s)' % len(ref) if ref else 'no refusal')
            if a.json and not a.dry:
                write_json(a.json, to_json(g))
            return 3 if ref else 0
        # check
        if bool(a.disc) == bool(a.pkg):
            raise RowgenError('check needs exactly one of --disc / --pkg')
        if g.refusals():
            for tid, o, why in g.refusals():
                print('REFUSED %s owner %s: %s' % (tid, o, why))
        if a.disc:
            res = [(t, v, d, '') for t, v, d in check_disc(g, DiscImages(a.disc))]
            what = 'disc %s' % os.path.basename(a.disc)
        else:
            res = check_pkg(g, a.pkg)
            what = 'package %s' % a.pkg
        print('check vs %s' % what)
        for tid, v, det, info in res:
            print('  %-4s %-20s %s%s' % (g.tables[tid]['step'], tid, v, '  (%s)' % info if info else ''))
            for d in det:
                print('         %s' % d)
            for nt in g.tables[tid].get('notes', []):
                print('         note: %s' % nt)
        bad = [t for t, v, _, _ in res if v != 'IDENTICAL']
        print('VERDICT: %s' % ('IDENTICAL (%d tables)' % len(res) if not bad else 'DIFF in %s' % ', '.join(bad)))
        if a.json:
            write_json(a.json, {'check': what, 'registries': [p['package'] for p in pkgs],
                                'tables': {t: {'verdict': v, 'details': d, 'info': i} for t, v, d, i in res}})
        return 0 if not bad else 1
    except RowgenError as ex:
        print('rowgen: %s' % ex, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
