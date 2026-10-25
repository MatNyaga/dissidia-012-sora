#!/usr/bin/env python3
"""P2.6 id / flag allocator (docs/PHASE2-PLAN.md P2.6, notes/phase2/P2.6-allocator.md). Static, read-only on its inputs.

Gives every fighter package its numbers (save flags, objentry ids, record slot, sound banks, FEP id, registry row ids)
so that no two packages clash and no package ever gets a number the game itself uses. The "vanilla writers" list is
tools/dlc/flag_map.json (flag_writers.py on the clean disc): a flag that vanilla code (or a code table) writes is never
handed out, and neither is any flag that vanilla data or code uses at all. Objentry ids come from
tools/dlc/id_spaces.json (free ids below 1338 for owners >= 34, the Cosmos rule), sound banks and FEP ids too.
Runtime half (P2.6 "R" check, 2026-10-22): tools/pkg/ref/flags_runtime_set.json = every flag SET on the 100 % save copy
(read live); those are refused too, and an unlock-pool word holding one is refused whole (safe today: 3200-3295).

  python3 -I tools/pkg/allocate.py reproduce [PKG ...]        Sora + the test fighter: the allocator's numbers = theirs
                                                               (default packages/sora-C packages/testfighter)
  python3 -I tools/pkg/allocate.py check PKG [PKG ...]         clashes across the packages + with vanilla users / writers
  python3 -I tools/pkg/allocate.py plan [--roster PKG ...] [--owner N] [--key KEY] [needs] [--out FILE] [--dry]
                                                               a clash-free block for the next package (default owner =
                                                               highest roster owner + 1, roster = the reproduce default)
        needs: --unlock-flags N (1..8, default 1)  --catalog-new N (1)  --ev N (1)  --museum-viewed N (1)
               --icons N (0)  --objentry N (3)  --assist (also the two assist sound banks)  --strict (capacity
               blockers -> exit 1)
  python3 -I tools/pkg/allocate.py selftest                    host test: real packages + planted bugs + mutants
  common: --json FILE (report), --flag-map FILE, --id-spaces FILE, --help

PKG = a package folder (manifest.json + registry.json; a format-1.0 package without registry.json uses
tools/dlc/registry/<id>.json) or a registry-source JSON (tools/dlc/registry/<id>.json). Engine packages are skipped
(no owner); plan reads an engine package's version for the picture-pool blocker (lifted by engine >= 2.7.0).
Output files: only --json / --out, never into packages/ or tools/dlc/ or onto an .iso; --dry prints what
would be written and writes nothing.
Exit codes: 0 = OK (clash-free / reproduced / selftest PASS), 1 = a clash, a refusal, a mismatch or a FAIL,
2 = bad command line or unreadable input.

Rules (fixed per owner, so a number never moves when other packages come and go):
  unlock / purchase flags  block 3200 + 8 x (owner - 34) .. +7 (pool 3200-3295 = words 100-102 = owners 34-45, Mat
                           2026-10-22: the game sets 3311-3455 on a played save; word-aligned so the gate test is a
                           word range; no word with a vanilla writer); package #1 (sora) keeps its 1.0 numbers
  Museum viewed / icon viewed  the next flags of the package's OWN unlock block, after its unlock flags (the old pools
                           3686-3720 / 2997-3040 are closed: vanilla-set flags inside on the 100 % save); block full ->
                           refused
  SEEN flag                3600 + owner (select-grid pattern; pool 3632-3650 = owners 32-50); owners >= 51: the
                           last flag of the package's own unlock block (P3.2, sized for 64 owners)
  catalog NEW / Encounter Voice   first free in the pools 2094-2130 / 889-891, packages in owner order
  objentry ids (owner >= 34) the highest run of N consecutive free ids below 1338 not taken by a lower owner
  record slot              57 - owner (P2.5; owners >= 35 only with the package card, Phase 3 P3.8: until an engine
                           package has it the slot is reserved, not given)
  Phase 3 (P3.2)           owners 35..45 (registry.OWNER_MAX, Mat M1): plan lists every Phase 3 task the roster's
                           engine still lacks as a "[Phase 3 P3.x]" capacity blocker (registry.PHASE3 / ENGINE_PHASE3);
                           no engine package in the roster = the default packages/engine
  sound banks              block 210000 + 1000 x (slot - 24): +0 snd, +100 voice, +500 / +600 assist; slot = the
                           (owner - 34)-th 1000-block from slot 34 up that is wholly free on the clean disc (= owner for
                           owners 34-43; vanilla banks fill the blocks of 44-47 and 54-55, so owner 44 -> slot 48),
                           inside the id_spaces scan window 210000-279999 (P3.2); Sora keeps 219000
  FEP id                   the (owner - 33)-th free id from 3146 up in id_spaces fep 3100-3199, then the free ids
                           below 3146 (= 3146 + (owner - 33) for owners 33-39; owner 40 -> 3156: 3153-3155 are game
                           ids; P3.2, F8 finding)
  name_index 30 + owner, museum_record owner + 1, oq_name owner + 89, char_number / manikin_name, pic_slot owner + 212
  (party + 1) unless install.picture_owner reuses a vanilla set (then picture_owner - 1)
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'dlc'))
import registry as R  # noqa: E402  (tools/dlc/registry.py: load_source, pools, constants)

FLAG_MAP = os.path.join(ROOT, 'tools', 'dlc', 'flag_map.json')
ID_SPACES = os.path.join(ROOT, 'tools', 'dlc', 'id_spaces.json')
# R check of P2.6 (P2.10 dry run 2026-10-22): flags SET on the 100 % save copy, read live. Table-driven vanilla code
# sets 521 flags the static map calls unused (e.g. 3311-3312, 3334, 3344-3347, 3360-3364, 3401-3455 inside the
# unlock pool; 3000-3033 in the icon pool; 3701-3719 odd in the Museum pool). Every set flag is refused, and an
# unlock-pool word holding one is refused as a whole (word-range gate). notes/phase2/P2.10-runtime-dryrun.md.
RUNTIME_SET = os.path.join(ROOT, 'tools', 'pkg', 'ref', 'flags_runtime_set.json')
DEFAULT_ROSTER = [os.path.join(ROOT, 'packages', 'sora-C'), os.path.join(ROOT, 'packages', 'testfighter')]

FLAG_LO, FLAG_HI, BLOCK2_LO = 0, 5119, 4096    # flag space; block 2 (4096-5119) has no known reader: never handed out
UNLOCK_POOL = (3200, 3295)                     # purchase / unlock pool, 8 flags per package (owner 34 = first block)
UNLOCK_BLOCK = 8
POOLS = {name: (a, b) for a, b, name in R.PACKAGE_FLAG_POOLS}
P_UNLOCK, P_NEW, P_SEEN, P_EV = 'purchase / unlock', 'catalog NEW tag', 'SEEN', 'Encounter Voice'
assert POOLS[P_UNLOCK] == UNLOCK_POOL
COSMOS = R.OBJENTRY_COSMOS                     # 1338
SOUND_BASE, FEP_BASE = 210000, 3146
SOUND_ROLES = (('snd', 0), ('voice', 100), ('assist_snd', 500), ('assist_voice', 600))

# Package #1 (sora) keeps its release-1.0 numbers (registry.GRANDFATHERED). These are the numbers the rules cannot
# produce (taken over from Chaos / Aerith or chosen before the pools existed); `reproduce` checks the package still
# holds exactly these, and `check` treats them as taken.
GRANDFATHERED = {
    'sora': {
        'unlock_flag': 925,                    # Chaos's unlock flag (row 22), reused on purpose
        'block_flags': list(range(1263, 1271)),  # BGM x3, icons, avatar, 3 reserved (1271-1284 = vanilla icon flags)
        'ev_flags': [888],
        'new_flags': [2093, 2263],             # 2263 = Chaos's catalog NEW tag (reused)
        'museum_flags': [3681],
        'icon_flags': [2993, 2994, 2995, 2996],
        'objentry': [1183, 1184, 1187, 1259, 1334, 1350, 1351, 1436, 1437, 1457, 1458, 1459],
        'items': [678, 679, 680, 681],
        'uicn': [414, 415, 416, 417],
        'bgm': [131, 132, 133],
    }
}

_MUT = set()                                   # selftest mutants only (a broken allocator must be caught)


class InputError(Exception):
    """a refusal (a number cannot be handed out) -> exit 1"""


class UsageError(InputError):
    """bad command line / unreadable input / forbidden output path -> exit 2"""


# ------------------------------------------------------------------------------------------------ inputs
def load_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise UsageError('cannot read %s: %s' % (path, e))


class Vanilla:
    """the clean disc's users of every id space (flag_map.json + id_spaces.json)"""

    def __init__(self, fmap, spaces, runtime_set=None):
        self.fmap, self.spaces = fmap, spaces
        if not str(fmap.get('format', '')).startswith('flag_map v1'):
            raise UsageError('flag map: unknown format %r' % fmap.get('format'))
        self.users = {int(k): v for k, v in fmap['flags'].items()}
        self.free = [tuple(x) for x in fmap['free_ranges']]
        self.writer_ranges = [tuple(x) for x in fmap['code_writers']]
        self.writers = set()
        for a, b in self.writer_ranges:
            self.writers.update(range(a, b + 1))
        for n, us in self.users.items():         # code / code-bytes / code-table writers (incl. the bytes-only 1372 W)
            if any('W' in u['kind'] and (u['site'].startswith('code') or u['site'].startswith('table')) for u in us):
                self.writers.add(n)
        for line in fmap.get('bytes_only', []):  # e.g. '1372 W menu 0x08A44EF4'
            p = line.split()
            if len(p) >= 2 and 'W' in p[1]:
                self.writers.add(int(p[0]))
        self.writer_words = {n >> 5 for n in self.writers}
        self.runtime_set = set(runtime_set or ())
        for n in self.runtime_set:              # set on a played save = a vanilla (table-driven) writer exists
            if n not in self.users:
                self.users[n] = [{'kind': 'RW', 'site': 'runtime: set on the 100 % save (flags_runtime_set.json)'}]
        self.writer_words |= {n >> 5 for n in self.runtime_set}
        o = spaces['objentry']
        r = o['free_id_ranges_below_1338']
        self.obj_free = [tuple(x) for x in (json.loads(r) if isinstance(r, str) else r)]
        self.obj_max = o['max_id']
        self.fep_used = set(spaces['fep']['fighter_series_3100_3199'])
        self.fep_free = set(spaces['fep']['free_in_3100_3199'])
        sb = spaces['sound_banks']
        # P3.2 (F8 finding): banks are proven only inside the scanned window; the wide scan (210000-249999 = owners
        # up to 63) is used when id_spaces.json has it, else the old 210000-229999 list (owners <= 43)
        if 'scan_210000_279999' in sb:
            self.banks, self.bank_window = set(sb['scan_210000_279999']), (210000, 280000)
        else:
            self.banks, self.bank_window = set(sb['newcomer_h14_form_210000_229999']), (210000, 230000)
        # P3.2: vanilla banks sit in the 1000-blocks of owners 44-47 and 54-55 (wide scan 2026-10-23), so owner o >= 34
        # takes the (o - 34)-th FREE block slot from slot 34 up (= its own block for owners 34-43, as before)
        lo, hi = self.bank_window
        self.bank_slots = [j for j in range(34, (hi - SOUND_BASE) // 1000 + 24)
                           if not any(SOUND_BASE + 1000 * (j - 24) <= b < SOUND_BASE + 1000 * (j - 23) for b in self.banks)]
        # P3.2 (F8 finding): FEP rule = the (owner - 33)-th free id from 3146 up (then the free ids below 3146):
        # 3146 + (owner - 33) for owners 33-39 as before; 3153-3155 are game ids, so owner 40 gets 3156
        self.fep_seq = sorted(x for x in self.fep_free if x >= FEP_BASE) + sorted(x for x in self.fep_free
                                                                                 if x < FEP_BASE)

    def fep_rule(self, owner):
        k = owner - 33
        return self.fep_seq[k] if 0 <= k < len(self.fep_seq) else None

    def bank_slot(self, owner):
        """block slot j of owner (bank base 210000 + 1000 x (j - 24)); owner 33 (Sora) keeps its own; None = none left"""
        if owner <= 33:
            return owner
        k = owner - 34
        return self.bank_slots[k] if k < len(self.bank_slots) else None

    def bank_proven(self, base):
        return self.bank_window[0] <= base and base + 1000 <= self.bank_window[1]

    def flag_free(self, n):
        return any(a <= n <= b for a, b in self.free) and n not in self.users

    def obj_is_free(self, n):
        return n < COSMOS and any(a <= n <= b for a, b in self.obj_free)


def load_vanilla(flag_map=FLAG_MAP, id_spaces=ID_SPACES, runtime_set=RUNTIME_SET):
    fm = flag_map if isinstance(flag_map, dict) else load_json(flag_map)
    sp = id_spaces if isinstance(id_spaces, dict) else load_json(id_spaces)
    rs = None
    if runtime_set:
        rs = runtime_set if not isinstance(runtime_set, str) else (
            load_json(runtime_set)['flags'] if os.path.exists(runtime_set) else None)
    return Vanilla(fm, sp, rs)


def ids_of(alloc_list):
    out = []
    for a in alloc_list:
        for x in a.get('ids', []):
            if isinstance(x, list):
                out.extend(range(x[0], x[1] + 1))
            else:
                out.append(x)
    return out


def load_pkg(path):
    """-> package dict (name, owner, src = registry.load_source(...), alloc = manifest allocations) or None (engine)"""
    path = os.path.abspath(path)
    man, srcpath = None, None
    if os.path.isdir(path):
        mp = os.path.join(path, 'manifest.json')
        if not os.path.exists(mp):
            raise UsageError('%s: no manifest.json' % path)
        man = load_json(mp)
        if man.get('kind') == 'engine' or man.get('owner') is None:
            return None
        srcpath = os.path.join(path, 'registry.json')
        if not os.path.exists(srcpath):
            srcpath = os.path.join(ROOT, 'tools', 'dlc', 'registry', '%s.json' % man.get('id'))
        if not os.path.exists(srcpath):
            raise UsageError('%s: no registry.json and no tools/dlc/registry/%s.json' % (path, man.get('id')))
    elif path.endswith('.json'):
        srcpath = path
    else:
        raise UsageError('%s: not a package folder or a registry-source JSON' % path)
    try:
        src = R.load_source(load_json(srcpath))
    except (KeyError, TypeError, ValueError) as e:
        raise UsageError('%s: bad registry source (%s)' % (srcpath, e))
    name = man['id'] if man else src['package']
    owner = src['row']['owner']
    if man and man.get('owner') != owner:
        raise UsageError('%s: manifest owner %r != registry owner %r' % (path, man.get('owner'), owner))
    return dict(name=name, owner=owner, src=src, alloc=(man or {}).get('allocations', {}), path=path,
                id=src['package'])


def load_pkgs(paths):
    out = []
    for p in paths:
        k = load_pkg(p)
        if k is not None:
            out.append(k)
    return sorted(out, key=lambda k: k['owner'])


# ------------------------------------------------------------------------------------------------ what a package holds
def holdings(k):
    """-> {space: [(number, what)]} of everything the package takes"""
    s, ins, row = k['src'], k['src']['install'], k['src']['row']
    h = {}

    def add(space, n, what):
        if (n, what) not in h.setdefault(space, []):
            h[space].append((n, what))
    for f in s['flags']:
        add('flag', f['flag'], f.get('use', 'flag'))
    for fl, what in ((ins.get('unlock_flag'), 'unlock_flag'), (ins.get('seen_flag'), 'seen_flag')):
        if isinstance(fl, int):
            add('flag', fl, what)
    for n in ids_of(k['alloc'].get('save_flag', [])):
        add('flag', n, 'manifest save_flag')
    for n in ins.get('objentry_ids', []) or []:
        add('objentry', n, 'install.objentry_ids')
    for a in k['alloc'].get('objentry_id', []):
        for n in ids_of([a]):
            add('objentry', n, 'manifest %s' % a.get('role', 'objentry_id'))
    if row.get('record_slot'):
        add('record_slot', row['record_slot'], 'row.record_slot')
    for n in ids_of(k['alloc'].get('record_slot', [])):
        add('record_slot', n, 'manifest record_slot')
    for a in k['alloc'].get('sound_bank', []):
        for n in ids_of([a]):
            add('sound_bank', n, a.get('role', 'sound_bank'))
    for n in ids_of(k['alloc'].get('fep_id', [])):
        add('fep_id', n, 'manifest fep_id')
    for f in ('name_index', 'museum_record', 'oq_name'):
        add(f, row[f], 'row.' + f)
    if not ins.get('picture_owner'):
        add('pic_slot', row['pic_slot'], 'row.pic_slot')
        add('pic_slot_party', row['pic_slot_party'], 'row.pic_slot_party')
    add('key', row['key'], 'row.key')
    if isinstance(ins.get('char_number'), int):
        add('char_number', ins['char_number'], 'install.char_number')
    for n in s['items']:
        add('item', n, 'items.owned')
    for n in ins.get('uicn', []) or []:
        add('uicn', n, 'install.uicn')
    for n in ids_of(k['alloc'].get('bgm_id', [])):
        add('bgm', n, 'manifest bgm_id')
    return h


def flag_set(k):
    return sorted({n for n, _ in holdings(k).get('flag', [])})


# ------------------------------------------------------------------------------------------------ rules
def unlock_block(owner):
    lo = UNLOCK_POOL[0] + UNLOCK_BLOCK * (owner - 34)
    return list(range(lo, lo + UNLOCK_BLOCK))


def rule_values(owner, picture_owner=None, V=None):
    """the per-owner numbers. P3.2 (F8 finding, notes/phase3/P3-beyond-45.md §7): FEP id = V.fep_rule (the
    (owner - 33)-th free id from 3146; without V the old 3146 + owner - 33); SEEN flag = 3600 + owner inside the SEEN
    pool (owners <= 50), past it the LAST flag of the package's own unlock block (sized for 64 owners)"""
    seen = 3600 + owner
    if seen > POOLS[P_SEEN][1]:
        seen = UNLOCK_POOL[0] + UNLOCK_BLOCK * (owner - 34) + UNLOCK_BLOCK - 1
    v = dict(record_slot=R.record_slot_rule(owner), seen_flag=seen, name_index=30 + owner, museum_record=owner + 1,
             oq_name=owner + 89, char_number=owner, manikin_name=30 + owner,
             fep_id=V.fep_rule(owner) if V is not None else FEP_BASE + owner - 33,
             sound_bank={r: SOUND_BASE + 1000 * ((V.bank_slot(owner) if V is not None and V.bank_slot(owner) else owner)
                                                 - 24) + d for r, d in SOUND_ROLES})
    if picture_owner:
        v['pic_slot'], v['pic_slot_party'] = picture_owner - 1, picture_owner
    else:
        v['pic_slot'], v['pic_slot_party'] = owner + 212, owner + 213
    if owner >= 34:
        v['unlock_block'] = unlock_block(owner)
    return v


def flag_refusal(V, n, pool=None, grandfathered=False, reuse=False):
    """-> None when flag n may be handed out / kept, else the reason"""
    if not FLAG_LO <= n <= FLAG_HI:
        return 'outside the save flag space %d-%d' % (FLAG_LO, FLAG_HI)
    if n >= BLOCK2_LO:
        return 'in flag block 2 (4096-5119): no known reader, never handed out'
    if 'no_vanilla' not in _MUT:
        if n in V.writers:
            return 'written by vanilla code (flag_map.json code writers)'
        us = V.users.get(n)
        if us and not (reuse and grandfathered):
            return 'used by vanilla (%s)' % ', '.join('%s %s' % (u['kind'], u['site']) for u in us[:3])
        if not us and not V.flag_free(n) and not reuse:
            return 'not in the flag map free ranges'
    if not grandfathered:
        if pool is not None and not POOLS[pool][0] <= n <= POOLS[pool][1]:
            return 'outside the %s pool %d-%d' % (pool, POOLS[pool][0], POOLS[pool][1])
        if pool is None and not any(a <= n <= b for a, b in POOLS.values()):
            return 'outside the package flag pools'
        if 'no_vanilla' not in _MUT and UNLOCK_POOL[0] <= n <= UNLOCK_POOL[1] and (n >> 5) in V.writer_words:
            return 'its save word %d also holds a vanilla code-written flag' % (n >> 5)
    return None


def pool_of(n):
    for name, (a, b) in POOLS.items():
        if a <= n <= b:
            return name
    return None


# ------------------------------------------------------------------------------------------------ check
def check(pkgs, V, extra=(), caps=None):
    """-> (errors, warnings, info); extra = planned packages (same dict shape); caps = the roster engine's Phase 3
    features (registry.engine_caps; default: the default engine package's)"""
    E, W = [], []
    if caps is None:
        caps = R.engine_caps(R.engine_version(None))
    allp = sorted(list(pkgs) + list(extra), key=lambda k: k['owner'])
    seen = {}
    owners = {}
    for k in allp:
        if k['owner'] in owners and 'no_dup' not in _MUT:
            E.append('owner %d used by %s and %s' % (k['owner'], owners[k['owner']], k['name']))
        owners[k['owner']] = k['name']
    for k in allp:
        o, name, ins = k['owner'], k['name'], k['src']['install']
        gf = name in GRANDFATHERED or k['id'] in GRANDFATHERED
        h = holdings(k)
        reuse = {f['flag'] for f in k['src']['flags'] if f.get('reuse_vanilla')}
        for space, items in sorted(h.items()):
            for n, what in items:
                key = (space, n)
                if key in seen and seen[key] != name and 'no_dup' not in _MUT:
                    E.append('%s %s: used by %s and %s (%s)' % (space, n, seen[key], name, what))
                seen.setdefault(key, name)
        rv = rule_values(o, ins.get('picture_owner'), V)
        for n, what in h.get('flag', []):
            why = flag_refusal(V, n, None, gf, n in reuse)
            if why:
                E.append('%s: flag %d (%s) %s' % (name, n, what, why))
            if not gf and 'no_slot_rule' not in _MUT:
                pl = pool_of(n)
                if pl == P_UNLOCK and n not in rv.get('unlock_block', []):
                    lo, hi = _blk(n)
                    E.append('%s: flag %d is in owner %d\'s unlock block %d-%d, not its own%s' % (
                        name, n, 34 + (n - UNLOCK_POOL[0]) // UNLOCK_BLOCK, lo, hi,
                        ' (%d-%d)' % (rv['unlock_block'][0], rv['unlock_block'][-1]) if 'unlock_block' in rv else ''))
                if pl == P_SEEN and n != rv['seen_flag']:
                    E.append('%s: SEEN flag %d != 3600 + owner = %d' % (name, n, rv['seen_flag']))
        uf = ins.get('unlock_flag')
        if not gf and isinstance(uf, int) and 'no_slot_rule' not in _MUT and uf not in rv.get('unlock_block', []):
            E.append('%s: install.unlock_flag %d is not in its unlock block %s' % (name, uf, rv.get('unlock_block')))
        sf = ins.get('seen_flag')
        if isinstance(sf, int) and sf != rv['seen_flag'] and 'no_slot_rule' not in _MUT:
            E.append('%s: install.seen_flag %d != 3600 + owner = %d' % (name, sf, rv['seen_flag']))
        for n, what in h.get('objentry', []):
            if gf:
                continue
            if o >= 34 and n >= COSMOS and 'no_cosmos' not in _MUT:
                E.append('%s: owner %d objentry id %d must be < %d (Cosmos rows)' % (name, o, n, COSMOS))
            elif not V.obj_is_free(n) and 'no_vanilla' not in _MUT and n < COSMOS:
                E.append('%s: objentry id %d is a vanilla row (id_spaces.json free_id_ranges_below_1338)' % (name, n))
            elif n >= COSMOS and n <= V.obj_max and 'no_vanilla' not in _MUT:
                E.append('%s: objentry id %d inside the vanilla id range %d..%d' % (name, n, COSMOS, V.obj_max))
        for n, what in h.get('record_slot', []):
            if 'no_slot_rule' not in _MUT and n != rv['record_slot']:
                E.append('%s: record slot %d != %d (57 - owner; the owner for 35+)' % (name, n, rv['record_slot']))
        if h.get('record_slot') and o > R.OWNER_LAST and 'save_v2' not in caps:     # P3.2: lifted by P3.8
            E.append('[Phase 3 P3.8] %s: owner %d cannot have a save record (save stats blocks end at owner %d; the '
                     'package card = P3.8)' % (name, o, R.OWNER_LAST))
        for n, role in h.get('sound_bank', []):
            if gf:
                continue
            base = rv['sound_bank']['snd']
            if 'no_slot_rule' not in _MUT and not base <= n < base + 1000:
                E.append('%s: sound bank %d outside owner %d\'s block %d-%d' % (name, n, o, base, base + 999))
            if 'no_vanilla' not in _MUT and not V.bank_proven(base):
                E.append('%s: sound block %d-%d is outside the scanned window %d-%d (unproven; tools/dlc/id_spaces.py)'
                         % (name, base, base + 999, V.bank_window[0], V.bank_window[1] - 1))
            if 'no_vanilla' not in _MUT and any(base <= b < base + 1000 for b in V.banks):
                E.append('%s: sound block %d-%d has vanilla banks %s' % (
                    name, base, base + 999, sorted(b for b in V.banks if base <= b < base + 1000)))
        for n, what in h.get('fep_id', []):
            if not gf and 'no_vanilla' not in _MUT and (n in V.fep_used or (3100 <= n <= 3199 and n not in V.fep_free)):
                E.append('%s: FEP id %d is used on the clean disc' % (name, n))
        for f in ('name_index', 'museum_record', 'oq_name', 'pic_slot', 'pic_slot_party'):
            for n, what in h.get(f, []):
                if not gf and n != rv[f] and 'no_slot_rule' not in _MUT:
                    W.append('%s: %s %d != the per-owner rule %d' % (name, f, n, rv[f]))
    # capacity (P2.7 limits the numbers cannot fix)
    gates = sorted({f['flag'] for k in allp for f in k['src']['flags'] if f.get('gate')})
    ranges = R.flag_ranges(gates)
    if len(ranges) > R.FRANGE_MAX:
        E.append('%d gate-flag ranges > %d (module table)' % (len(ranges), R.FRANGE_MAX))
    info = dict(gate_flag_ranges=[list(x) for x in ranges], gate_ranges_left=R.FRANGE_MAX - len(ranges))
    return E, W, info


def _blk(n):
    lo = UNLOCK_POOL[0] + (n - UNLOCK_POOL[0]) // UNLOCK_BLOCK * UNLOCK_BLOCK
    return lo, lo + UNLOCK_BLOCK - 1


POOL_ENGINE = (2, 7, 0)                         # P2.14: engine 2.7.0 grows the menu picture pool 270 -> 526 objects


def roster_engine(paths, default=False):
    """-> version tuple of the newest engine package (manifest kind 'engine') among the roster paths, or None
    (default=True: the default packages/engine version instead of None, P3.2)"""
    vs = []
    for p in paths:
        mp = os.path.join(os.path.abspath(p), 'manifest.json')
        if os.path.isdir(p) and os.path.exists(mp):
            man = load_json(mp)
            if man.get('kind') == 'engine':
                try:
                    vs.append(tuple(int(x) for x in str(man.get('version', '')).split('.')))
                except ValueError:
                    raise UsageError('%s: engine version %r is not N.N.N' % (mp, man.get('version')))
    if vs:
        return max(vs)
    return R.engine_version(None) if default else None


def capacity_blockers(pkgs, owner, needs, engine=None, caps=None):
    """known shared-capacity limits (registry.py / P2.7) that a new package at `owner` runs into; engine = the
    roster's engine version tuple (roster_engine) or None (no engine package given); caps = its Phase 3 features
    (default registry.engine_caps(engine)). P3.2: every limit Phase 3 lifts is tagged "[Phase 3 P3.x]"."""
    B = []
    if caps is None:
        caps = R.engine_caps(engine)
    etxt = 'engine %s' % '.'.join(map(str, engine)) if engine else 'a roster without an engine package'
    if owner > R.OWNER_CEILING:                 # Mat Q-P38-1 (a), 2026-10-23: the final ceiling
        B.append('owner %d > the final ceiling %d (no packed-save room: every statistic kept, 2,460 B per owner)' % (
            owner, R.OWNER_CEILING))
    for feat, task, err, what in R.phase3_missing(owner, caps):      # P3.2: owners 35..45 (Mat M1)
        B.append('[Phase 3 %s] owner %d needs %s, not in %s: %s%s%s' % (
            task, owner, feat, etxt, what, '' if err else ' (a known limit until then)',
            '; record slot %d (57 - owner) is reserved, given with the package card' % (57 - owner)
            if feat == 'save_v2' else ''))
    app = [k['name'] for k in pkgs if k['src']['install'].get('qb_row') == 'append' and k['owner'] < R.PHASE3_FIRST]
    if owner < R.PHASE3_FIRST and len(app) >= R.GRID_APPEND_ROWS:
        B.append('Quick Battle / select grid page 1: the one appended row is taken by %s (34 cells per page; owners '
                 '>= 35 go on page 2 = Phase 3 P3.5)' % ', '.join(app))
    if owner not in R.oq_face_owners(caps):
        B.append('[Phase 3 P3.3] OQ_FACE: face-handle pairs exist for owners %s only (the OQ_PAIR list grows with the '
                 '64-owner tables)' % (R.OQ_FACE_OWNERS,))
    used_items = {n for k in pkgs for n in k['src']['items']}
    if needs.get('items') and owner >= R.PHASE3_FIRST:
        B.append('items: no own items for fighters #3+ (owner >= 35; Mat M8, decided 2026-10-23: they use the game\'s existing items)')
    if needs.get('items'):
        free_items = [i for i in range(678, R.ITEM_CEILING) if i not in used_items]
        if len(free_items) < needs['items']:
            B.append('items: %d free below the ceiling %d (%s), %d needed' % (
                len(free_items), R.ITEM_CEILING, free_items, needs['items']))
    if engine is None or engine < POOL_ENGINE:
        B.append('menu picture pool: Quick Battle scene has 2 free picture objects with Sora (P2.9 Q2) on %s - lifted '
                 'by engine >= 2.7.0 (packages/engine-2.7.0: 526 objects, P2.14) - own pictures need it, a reused '
                 'vanilla set (install.picture_owner) does not' % (
                     'engine %s' % '.'.join(map(str, engine)) if engine else 'a roster without an engine package'))
    if engine is None or tuple(engine) < SHARED_CAP_ENGINE:
        B.append('[Phase 3 P3.9] menu picture FILE buffers (engine < 2.8.3): each scene loads its picture packs into one '
                 'fixed-size buffer; Quick Battle fits ~5-6 more fighters\' own picture sets (main select ~4, OQ editor '
                 '~7) before its buffer word must grow (engine >= 2.8.3: the installer sizes every buffer, up to 2 MB; '
                 'notes/phase3/P3.9-capacity.md) - own pictures need room, a reused vanilla set (install.picture_owner) '
                 'does not')
    return B


# ------------------------------------------------------------------------------------------------ more spaces
SHARED_CAP_ENGINE = (2, 8, 3)   # Phase 3 P3.9: the eqpm buffer slot, the Battle Tips room word and the pack buffers
TIPS_BANK_ENGINE = (2, 8, 6)    # Phase 3 item 2b: Battle Tips text bank (row +1 high nibble)


def text_rules(owner, engine=None):
    """P3.2 (2026-10-23), the codec helper's proposals (notes/phase2/P2.18-string-codecs.md §8.2): numbers of the
    string / manual / AI spaces, fixed per owner (no package declares them in its manifest yet, so `check` does not
    compare them; plan prints them and lists the owners a rule cannot serve as blockers). -> (numbers, blockers)"""
    k = owner - 34
    v = {'item_text': [766 + 8 * k, 766 + 8 * k + 7], 'item_help': [788 + 8 * k, 788 + 8 * k + 7],
         'bgm_ids': [134 + 4 * k, 134 + 4 * k + 3], 'bgm_names': [135 + 4 * k, 135 + 4 * k + 3],
         'battle_tips_row': 168 + owner, 'battle_tips_texts': [186 + 8 * k, 186 + 8 * k + 7],
         'cmd_list_texts': [2672 + 96 * k, 2672 + 96 * k + 95],
         'cpu_ai_brain_ids': [200 + 8 * (owner - 33), 200 + 8 * (owner - 33) + 7],
         'cpu_ai_row_ids': [100 + 20 * (owner - 33), 100 + 20 * (owner - 33) + 19],
         'start_preset': {34: 78, 35: 77, 36: 76}.get(owner)}
    big = engine is not None and tuple(engine) >= SHARED_CAP_ENGINE
    if big and owner >= 37:                    # P3.9 (engine 2.8.3): new preset rows after Sora's 250 (EQPM buffer)
        v['start_preset'] = 214 + owner
    if owner <= 40:
        v['subtitles'] = [1 + 140 * k, 1 + 140 * k + 139]
    else:                                       # 2026-10-23 (Phase 3 item 2): owners 41..61 above the clean 3,261 lines:
        # the VOLD row's line id is u16 (voice_lines.py), strtab.v1 grows the OFF4 table (P2.18 selftest), the game
        # copies battle_voice_name.bin into a heap block of the file's size (FUN_0887AC70, no fixed bound)
        b = 3261 + 140 * (owner - 41)
        v['subtitles'] = [b, b + 139]
    B = []
    if owner > 36 and not big:
        B.append('[Phase 3 P3.9] Battle Tips topic row %d: the loader room (0xCD rows, FUN_088fc938) has 3 free rows '
                 '(owners 34-36); an installer word first (engine >= 2.8.3)' % v['battle_tips_row'])
        B.append('[Phase 3 P3.9] start-equipment preset: Chaos\'s spare presets 78 / 77 / 76 serve owners 34-36; owner %d '
                 'needs the eqpm buffer slot (engine >= 2.8.3)' % owner)
    bank = engine is not None and tuple(engine) >= TIPS_BANK_ENGINE
    if owner >= 42 and bank:                    # 2026-10-23 (Phase 3 item 2b, census-battle-tips.md §3): engine 2.8.6
        b = 256 + 8 * (owner - 42)              # reads the text bank in row +1 (high nibble): bank 1 = 256..511
        v['battle_tips_texts'] = [b, b + 7]     # (a row's title and pages share one bank; 511 is never reached)
        v['battle_tips_bank'] = 1
    if v['battle_tips_texts'][1] > 254 and not bank:
        B.append('Battle Tips texts %s: the row holds u8 text numbers (254 = end: owners 34-41); the text bank needs '
                 'engine >= 2.8.6' % v['battle_tips_texts'])
    if v['bgm_ids'][1] > 255:
        B.append('BGM ids %s past the bgm cap 255' % v['bgm_ids'])
    return v, B


# ------------------------------------------------------------------------------------------------ allocation
def first_free(pool, n, taken, V):
    a, b = POOLS[pool]
    out = []
    for x in range(a, b + 1):
        if len(out) == n:
            break
        if x in taken or flag_refusal(V, x, pool) is not None:
            continue
        out.append(x)
    if len(out) < n:
        raise InputError('pool %s %d-%d: only %d of %d free' % (pool, a, b, len(out), n))
    return out


def objentry_run(n, taken, V):
    """the highest run of n consecutive free ids below 1338, none taken"""
    if n == 0:
        return []
    x = COSMOS - 1
    while x - n + 1 >= 0:
        run = list(range(x - n + 1, x + 1))
        bad = [y for y in run if y in taken or not V.obj_is_free(y)]
        if not bad:
            return run
        x = min(bad) - 1
    raise InputError('objentry: no run of %d free ids below %d' % (n, COSMOS))


def taken_by(pkgs, space):
    return {n for k in pkgs for n, _ in holdings(k).get(space, [])}


def allocate(pkgs, owner, V, needs, key=None, name=None, caps=frozenset()):
    """-> (planned package dict, allocation dict) for a new package at `owner` (lower owners first); caps = the
    roster engine's Phase 3 features (P3.2: the record slot of an owner >= 35 is live only with save_v2 = P3.8)"""
    if owner < 34:
        raise InputError('owner %d: new packages start at owner 34 (33 = package #1, grandfathered)' % owner)
    if any(k['owner'] == owner for k in pkgs):
        raise InputError('owner %d is already in the roster' % owner)
    flags_taken = taken_by(pkgs, 'flag')
    rv = rule_values(owner, None, V)
    nu = needs.get('unlock_flags', 1)
    nm, ni = needs.get('museum_viewed', 1), needs.get('icons', 0)
    if not 1 <= nu <= UNLOCK_BLOCK:
        raise UsageError('--unlock-flags %d: 1..%d' % (nu, UNLOCK_BLOCK))
    if nu + nm + ni > UNLOCK_BLOCK:
        raise InputError('owner %d: %d unlock + %d Museum-viewed + %d icon-viewed flags do not fit the %d-flag block' % (
            owner, nu, nm, ni, UNLOCK_BLOCK))
    if not UNLOCK_POOL[0] <= rv['unlock_block'][-1] <= UNLOCK_POOL[1]:
        raise InputError('owner %d: unlock block %s outside the pool %d-%d' % (owner, rv['unlock_block'],
                                                                              *UNLOCK_POOL))
    bad = [(x, flag_refusal(V, x, P_UNLOCK)) for x in rv['unlock_block'] if flag_refusal(V, x, P_UNLOCK)]
    bad += [(x, 'taken') for x in rv['unlock_block'] if x in flags_taken]
    if bad:
        raise InputError('owner %d unlock block %d-%d refused: %s' % (
            owner, rv['unlock_block'][0], rv['unlock_block'][-1], '; '.join('%d %s' % b for b in bad)))
    seen_in_block = rv['seen_flag'] in rv['unlock_block']        # owners >= 51 (P3.2): the block's last flag
    if seen_in_block and nu + nm + ni > UNLOCK_BLOCK - 1:
        raise InputError('owner %d: %d unlock + %d Museum-viewed + %d icon-viewed flags + the SEEN flag do not fit the '
                         '%d-flag block' % (owner, nu, nm, ni, UNLOCK_BLOCK))
    why = flag_refusal(V, rv['seen_flag'], P_UNLOCK if seen_in_block else P_SEEN)
    if why or rv['seen_flag'] in flags_taken:
        raise InputError('owner %d SEEN flag %d refused: %s' % (owner, rv['seen_flag'], why or 'taken'))
    t = set(flags_taken)
    for k in sorted(pkgs, key=lambda k: k['owner']):
        if k['owner'] > owner:              # numbers of higher owners stay theirs; first-fit skips them
            t.update(flag_set(k))
    pick = {}
    for pool, cnt in ((P_NEW, needs.get('catalog_new', 1)), (P_EV, needs.get('ev', 1))):
        pick[pool] = first_free(pool, cnt, t, V) if cnt else []
        t.update(pick[pool])
    blk = rv['unlock_block']
    museum, icons = blk[nu:nu + nm], blk[nu + nm:nu + nm + ni]   # viewed flags: own block (pools closed 2026-10-22)
    obj = objentry_run(needs.get('objentry', 3), set() if 'objentry_ignore_taken' in _MUT
                       else taken_by(pkgs, 'objentry'), V)
    banks = {r: b for r, b in rv['sound_bank'].items() if needs.get('assist') or r in ('snd', 'voice')}
    if V.bank_slot(owner) is None:
        raise InputError('owner %d: no free sound-bank block left in the scanned window %d-%d' % (
            owner, V.bank_window[0], V.bank_window[1] - 1))
    base = rv['sound_bank']['snd']
    if not V.bank_proven(base):
        raise InputError('owner %d sound block %d-%d is outside the scanned window %d-%d (unproven; re-run '
                         'tools/dlc/id_spaces.py with a wider window)' % (owner, base, base + 999, V.bank_window[0],
                                                                   V.bank_window[1] - 1))
    vb = sorted(b for b in V.banks if base <= b < base + 1000)
    if vb:
        raise InputError('owner %d sound block %d-%d has vanilla banks %s' % (owner, base, base + 999, vb))
    if rv['fep_id'] is None or rv['fep_id'] not in V.fep_free or rv['fep_id'] in taken_by(pkgs, 'fep_id'):
        raise InputError('owner %d FEP id %d is not free' % (owner, rv['fep_id']))
    flags = [dict(flag=rv['unlock_block'][0], use='unlock purchase', gate=True)]
    flags += [dict(flag=x, use='package flag (purchase / unlock block)', gate=True) for x in rv['unlock_block'][1:nu]]
    flags += [dict(flag=rv['seen_flag'], use='select-grid SEEN flag (3600 + owner)')]
    flags += [dict(flag=x, use='catalog NEW tag') for x in pick[P_NEW]]
    flags += [dict(flag=x, use='Encounter Voice purchase', gate=True) for x in pick[P_EV]]
    flags += [dict(flag=x, use='Museum Character File viewed (own unlock block)') for x in museum]
    flags += [dict(flag=x, use='Player Icon viewed (own unlock block)') for x in icons]
    key = key or 'new%03d' % owner
    alloc = dict(owner=owner, key=key,
                 flags=dict(unlock_block=[rv['unlock_block'][0], rv['unlock_block'][-1]], unlock_flag=rv['unlock_block'][0],
                            seen_flag=rv['seen_flag'], catalog_new=pick[P_NEW], encounter_voice=pick[P_EV],
                            museum_viewed=museum, icon_viewed=icons, all=sorted(f['flag'] for f in flags)),
                 objentry_ids=obj, record_slot=rv['record_slot'], sound_banks=banks, fep_id=rv['fep_id'],
                 name_index=rv['name_index'], manikin_name=rv['manikin_name'], museum_record=rv['museum_record'],
                 oq_name=rv['oq_name'], char_number=owner, pic_slot=rv['pic_slot'], pic_slot_party=rv['pic_slot_party'])
    has_rec = owner <= R.OWNER_LAST or 'save_v2' in caps    # P3.2: owners >= 35 = the package card (P3.8)
    alloc['record_slot_live'] = has_rec
    row = dict(owner=owner, features=['PKG_FLAGS'] + (['RECORD_SLOT'] if has_rec else []), name_index=rv['name_index'],
               record_slot=rv['record_slot'] if has_rec else 0, museum_record=rv['museum_record'], pic_slot=rv['pic_slot'],
               pic_slot_party=rv['pic_slot_party'], oq_name=rv['oq_name'], key=key)
    src = dict(package=name or key, placeholder=True, row=row, items=[], fx=[], start=[], scale=[], flags=flags,
               install=dict(objentry_ids=obj, unlock_flag=rv['unlock_block'][0], seen_flag=rv['seen_flag'],
                            char_number=owner, manikin_name=rv['manikin_name']), behaviours={})
    man_alloc = dict(sound_bank=[dict(ids=[b], role=r) for r, b in sorted(banks.items(), key=lambda kv: kv[1])],
                     fep_id=[dict(ids=[rv['fep_id']])], record_slot=[dict(ids=[rv['record_slot']])] if has_rec else [],
                     objentry_id=[dict(ids=[[obj[0], obj[-1]]], role='new_rows')] if obj else [])
    planned = dict(name=name or key, id=name or key, owner=owner, src=src, alloc=man_alloc, path='(planned)')
    return planned, alloc


# ------------------------------------------------------------------------------------------------ reproduce
def reproduce(pkgs, V):
    """-> (rows [(package, what, package value, allocator value, MATCH|DIFF|n/a)], errors)"""
    rows, E = [], []
    done = []

    def put(k, what, have, want):
        st = 'MATCH' if have == want else 'DIFF'
        if want is None:
            st = 'n/a'
        rows.append((k['name'], what, have, want, st))
        if st == 'DIFF':
            E.append('%s: %s = %s, allocator gives %s' % (k['name'], what, have, want))
    for k in sorted(pkgs, key=lambda k: k['owner']):
        o, ins, row = k['owner'], k['src']['install'], k['src']['row']
        h = holdings(k)
        fl = flag_set(k)
        po = ins.get('picture_owner')
        rv = rule_values(o, po, V)
        g = GRANDFATHERED.get(k['id'])
        put(k, 'record_slot (57 - owner)', row.get('record_slot') or None, rv['record_slot'])
        put(k, 'seen_flag (3600 + owner)', ins.get('seen_flag'), rv['seen_flag'])
        for f in ('name_index', 'museum_record', 'oq_name', 'pic_slot', 'pic_slot_party'):
            put(k, '%s (rule%s)' % (f, ', picture_owner %d' % po if po else ''), row[f], rv[f])
        put(k, 'char_number (owner)', ins.get('char_number'), rv['char_number'])
        put(k, 'manikin_name (= name_index)', ins.get('manikin_name'), rv['manikin_name'])
        have_banks = {r: n for n, r in h.get('sound_bank', [])}
        if have_banks:
            put(k, 'sound banks (k-th free block from 210000 + 1000 x (owner - 24) + role)', have_banks,
                {r: b for r, b in rv['sound_bank'].items() if r in have_banks})
        else:
            rows.append((k['name'], 'sound banks', 'none declared (uses a vanilla fighter\'s files)',
                         'reserved %s' % rv['sound_bank']['snd'], 'n/a'))
        have_fep = sorted(n for n, _ in h.get('fep_id', []))
        rows.append((k['name'], 'FEP id ((owner - 33)-th free id from 3146)', have_fep or 'not in the manifest',
                     rv['fep_id'], 'n/a' if not have_fep else ('MATCH' if have_fep == [rv['fep_id']] else 'DIFF')))
        if g:
            put(k, 'unlock_flag (grandfathered)', ins.get('unlock_flag'), g['unlock_flag'])
            for what, lst in (('package flag block', 'block_flags'), ('Encounter Voice flags', 'ev_flags'),
                              ('catalog NEW flags', 'new_flags'), ('Museum viewed flags', 'museum_flags'),
                              ('icon viewed flags', 'icon_flags')):
                put(k, what + ' (grandfathered)', [x for x in fl if x in g[lst]], g[lst])
            put(k, 'all flags = grandfathered numbers', fl,
                sorted(set(sum((g[x] for x in ('block_flags', 'ev_flags', 'new_flags', 'museum_flags', 'icon_flags')),
                               [g['unlock_flag'], rv['seen_flag']]))))
            put(k, 'objentry ids (grandfathered)', sorted({n for n, _ in h.get('objentry', [])}), g['objentry'])
            put(k, 'items (grandfathered)', sorted(k['src']['items']), g['items'])
            put(k, 'uicn (grandfathered)', sorted(ins.get('uicn', [])), g['uicn'])
            put(k, 'bgm ids (grandfathered)', sorted(n for n, _ in h.get('bgm', [])), g['bgm'])
        else:
            # what the allocator hands out for this owner, given only the lower owners
            needs = dict(unlock_flags=len([x for x in fl if pool_of(x) == P_UNLOCK]) or 1,
                         catalog_new=len([x for x in fl if pool_of(x) == P_NEW]),
                         ev=len([x for x in fl if pool_of(x) == P_EV]),
                         museum_viewed=0, icons=0,     # block-hosted viewed flags count as block flags here
                         objentry=len({n for n, _ in h.get('objentry', [])}))
            try:
                pl, al = allocate(done, o, V, needs, key=row['key'], name=k['name'])
            except InputError as e:
                E.append('%s: allocator refused: %s' % (k['name'], e))
                done.append(k)
                continue
            put(k, 'unlock_flag (block 3200 + 8 x (owner - 34))', ins.get('unlock_flag'), al['flags']['unlock_flag'])
            put(k, 'all flags', fl, al['flags']['all'][:len(fl)] if len(fl) == len(al['flags']['all']) else al['flags']['all'])
            put(k, 'objentry ids (highest free run below 1338)', sorted({n for n, _ in h.get('objentry', [])}),
                al['objentry_ids'])
        done.append(k)
    return rows, E


# ------------------------------------------------------------------------------------------------ output
def safe_out(path):
    ap = os.path.abspath(path)
    for bad in (os.path.join(ROOT, 'packages'), os.path.join(ROOT, 'tools', 'dlc')):
        if ap == bad or ap.startswith(bad + os.sep):
            raise UsageError('refusing to write into %s' % os.path.relpath(bad, ROOT))
    if ap.lower().endswith('.iso') or os.path.isdir(ap):
        raise UsageError('refusing to write %s' % path)
    return ap


def write_out(path, obj, dry):
    ap = safe_out(path)
    data = json.dumps(obj, indent=2, sort_keys=True) + '\n'
    if dry:
        print('--dry: would write %s (%d bytes)' % (os.path.relpath(ap, ROOT), len(data)))
        return
    with open(ap, 'w', encoding='utf-8') as f:
        f.write(data)
    print('wrote %s' % os.path.relpath(ap, ROOT))


def show(rows):
    w = max([len(r[1]) for r in rows] + [10])
    cur = None
    for name, what, have, want, st in rows:
        if name != cur:
            print('== %s' % name)
            cur = name
        print('  %-5s %-*s package %s | allocator %s' % (st, w, what, have, want))


# ------------------------------------------------------------------------------------------------ selftest
def _cases(V, roster):
    """every host-test case, computed fresh -> [(group, name, ok, detail)] (re-run under each mutant)"""
    res = []

    def case(group, name, ok, detail=''):
        res.append((group, name, bool(ok), detail))
    g = 'real packages'
    case(g, 'flag_map self-test all true', all(V.fmap['self_test'].values()))
    rows, E = reproduce(roster, V)
    case(g, 'reproduce sora-C + testfighter: no DIFF', not E, '; '.join(E))
    case(g, 'reproduce: test fighter unlock 3200', ('testfighter', 'unlock_flag (block 3200 + 8 x (owner - 34))', 3200,
                                                    3200, 'MATCH') in rows)
    case(g, 'reproduce: test fighter objentry 1335-1337', any(
        r[0] == 'testfighter' and r[1].startswith('objentry') and r[3] == [1335, 1336, 1337] and r[4] == 'MATCH'
        for r in rows))
    case(g, 'reproduce: Sora sound banks = rule', any(r[0] == 'sora' and r[1].startswith('sound') and r[4] == 'MATCH'
                                                     for r in rows))
    for x in ('sora-R4', 'sora', 'sora-R2'):
        _, e2 = reproduce(load_pkgs([os.path.join(ROOT, 'packages', x)]), V)
        case(g, 'reproduce %s (format 1.0 + tools/dlc/registry/sora.json)' % x, not e2, '; '.join(e2))
    E0, _, info = check(roster, V)
    case(g, 'check sora-C + testfighter: 0 errors', not E0, '; '.join(E0))
    case(g, 'gate ranges sora + testfighter = 4', len(info['gate_flag_ranges']) == 4, str(info['gate_flag_ranges']))
    g = 'plan'
    try:
        pl, al = allocate(roster, 35, V, dict())
        pl_b, al_b = allocate(list(reversed(roster)), 35, V, dict())
        pl36, al36 = allocate(roster + [pl], 36, V, dict(assist=True, icons=2))
    except InputError as e:
        case(g, 'plan owners 35 / 36 allocate', False, str(e))
        return res
    E1, _, _ = check(roster, V, [pl])
    case(g, 'plan owner 35 clash-free (check roster + plan)', not E1, '; '.join(E1))
    allf = al['flags']['all']
    case(g, 'plan 35: unlock 3208, SEEN 3635, record 22 (reserved), sound 221000, FEP 3148',
         al['flags']['unlock_flag'] == 3208 and al['flags']['seen_flag'] == 3635 and al['record_slot'] == 35
         and al['sound_banks']['snd'] == 221000 and al['fep_id'] == 3148, json.dumps(al['flags']))
    case(g, 'plan 35: no flag in the vanilla flag map / writers', all(x not in V.users and x not in V.writers
                                                                    for x in allf), str(allf))
    case(g, 'plan 35: flags in the pools, not block 2', all(pool_of(x) and x < BLOCK2_LO for x in allf))
    case(g, 'plan 35: objentry ids free, < 1338, not the test fighter\'s or Sora\'s',
         all(V.obj_is_free(x) for x in al['objentry_ids'])
         and not set(al['objentry_ids']) & {n for k in roster for n, _ in holdings(k).get('objentry', [])},
         str(al['objentry_ids']))
    case(g, 'plan deterministic (roster order)', al == al_b)
    E2, _, _ = check(roster, V, [pl, pl36])
    case(g, 'plan owner 36 on top of 35: clash-free', not E2 and not set(al36['flags']['all']) & set(allf)
         and not set(al36['objentry_ids']) & set(al['objentry_ids']), '; '.join(E2))
    try:
        allocate(roster, 34, V, dict())
        case(g, 'plan owner 34 (taken) refused', False)
    except InputError:
        case(g, 'plan owner 34 (taken) refused', True)
    g = 'phase 3 (P3.2)'
    B = capacity_blockers(roster, 35, {}, (2, 7, 0))
    tasks = {b.split(']')[0][len('[Phase 3 '):] for b in B if b.startswith('[Phase 3 ')}
    case(g, 'plan 35 on engine 2.7.0: every blocker is a Phase 3 task (P3.3-P3.9)',
         all(b.startswith('[Phase 3 ') for b in B) and tasks == {'P3.3', 'P3.4', 'P3.5', 'P3.6', 'P3.7', 'P3.8', 'P3.9'},
         '; '.join(B))
    B = capacity_blockers(roster, 35, {}, (2, 7, 0), R.PHASE3_ALL)
    case(g, 'plan 35 with every Phase 3 feature: only the picture-FILE buffer line (P3.9)',
         len(B) == 1 and B[0].startswith('[Phase 3 P3.9]'), '; '.join(B))
    case(g, 'plan 34 on engine 2.7.0: no Phase 3 blocker except the FILE buffers',
         [b for b in capacity_blockers([k for k in roster if k['owner'] != 34], 34, {}, (2, 7, 0))
          if b.startswith('[Phase 3 ')] == [b for b in B])
    case(g, 'FEP rule: owners 33-39 = 3146 + (owner - 33); owner 40 -> 3156 (3153-3155 are game ids), all free',
         [V.fep_rule(o) for o in range(33, 40)] == list(range(3146, 3153)) and V.fep_rule(40) == 3156
         and all(V.fep_rule(o) in V.fep_free for o in range(33, 64)) and len({V.fep_rule(o) for o in range(33, 64)}) == 31,
         str([V.fep_rule(o) for o in range(33, 64)]))
    case(g, 'SEEN rule: 3600 + owner to owner 50, owner 51 -> its own block\'s last flag (3343)',
         rule_values(50)['seen_flag'] == 3650 and rule_values(51)['seen_flag'] == 3343 == rule_values(51)['unlock_block'][-1])
    case(g, 'sound blocks: owners 34-43 = own block, 44 -> slot 48 (234000), 45 -> 235000 (vanilla banks in 44-47)',
         [V.bank_slot(o) for o in range(34, 44)] == list(range(34, 44)) and V.bank_slot(44) == 48
         and rule_values(45, None, V)['sound_bank']['snd'] == 235000 and V.bank_slot(63) is not None,
         str([V.bank_slot(o) for o in range(34, 64)]))
    sp = copy.deepcopy(V.spaces)
    sp['sound_banks'].pop('scan_210000_279999', None)
    Vn = Vanilla(V.fmap, sp)
    try:
        allocate(roster, 44, Vn, dict())
        case(g, 'sound block outside the scanned window (owner 44, narrow scan) refused', False)
    except InputError as e:
        case(g, 'sound block outside the scanned window (owner 44, narrow scan) refused', 'scanned window' in str(e))
    _, al_r = allocate(roster, 35, V, dict(), caps=R.PHASE3_ALL)
    case(g, 'plan 35 with save_v2: record slot 35 (packed save) live', al_r['record_slot_live'] and al_r['record_slot'] == 35)
    case(g, 'plan 35 without save_v2: record slot reserved only', not al['record_slot_live'])
    b35 = capacity_blockers(roster, 35, dict(items=1), (2, 8, 7), R.PHASE3_ALL)
    b34 = capacity_blockers(roster, 34, dict(items=1), (2, 8, 7), R.PHASE3_ALL)
    case(g, 'items (Mat M8, decided 2026-10-23): owner 35 with own items blocked; owner 34 may take a free id below '
         'the ceiling', any('no own items' in x for x in b35) and not any(x.startswith('items') for x in b34),
         str((b35, b34)))
    t41, b41 = text_rules(41, (2, 8, 6))
    t42, b42 = text_rules(42, (2, 8, 6))
    t61, b61 = text_rules(61, (2, 8, 6))
    t42o, b42o = text_rules(42, (2, 8, 5))
    case(g, 'Battle Tips texts: owner 41 bank 0 (242-249), 42 / 61 bank 1 (256-263 / 408-415) on 2.8.6, 42 blocked on '
         '2.8.5', t41['battle_tips_texts'] == [242, 249] and t42['battle_tips_texts'] == [256, 263] and
         t61['battle_tips_texts'] == [408, 415] and not [x for x in b42 + b61 if 'Battle Tips texts' in x] and
         [x for x in b42o if 'Battle Tips texts' in x], str((t42['battle_tips_texts'], b42o)))
    fxp = [os.path.join(ROOT, 'packages', 'sora-C'), os.path.join(ROOT, 'packages', 'testfighter-2'),
           os.path.join(ROOT, 'tools', 'dlc', 'registry', 'test35.json'),
           os.path.join(ROOT, 'tools', 'dlc', 'registry', 'test36.json')]
    fx = load_pkgs(fxp)
    rows_f, _ = reproduce(fx, V)
    bad = [r for r in rows_f if r[0] in ('test35', 'test36') and r[4] == 'DIFF']
    case(g, 'fixtures test35 / test36 = the allocator\'s numbers (roster sora-C + testfighter-2)',
         not bad and sum(r[0] in ('test35', 'test36') and r[4] == 'MATCH' for r in rows_f) >= 20, str(bad))
    Ef, _, _ = check(fx, V, caps=R.PHASE3_ALL)
    case(g, 'check sora-C + testfighter-2 + test35 + test36 (all Phase 3 features): 0 errors', not Ef, '; '.join(Ef))
    Ef, _, _ = check(fx, V, caps=frozenset())
    case(g, 'same on engine 2.7.0: only the two [Phase 3 P3.8] record errors',
         len(Ef) == 2 and all(e.startswith('[Phase 3 P3.8]') for e in Ef), '; '.join(Ef))
    g = 'vanilla writers'
    wr = sorted(V.writers)
    case(g, 'every vanilla code-writer flag refused (%d flags)' % len(wr),
         all(flag_refusal(V, x, P_UNLOCK) for x in wr) and all(flag_refusal(V, x, None, True, True) for x in wr))
    case(g, 'vanilla icon flags 1271-1284 refused', all(flag_refusal(V, x, None) for x in range(1271, 1285)))
    case(g, 'every flag with a vanilla user refused (%d)' % len(V.users), all(flag_refusal(V, x, None) for x in V.users))
    case(g, 'block 2 refused', all(flag_refusal(V, x, None) for x in (4096, 4100, 5119)))
    case(g, '1372 (Jukebox show-all, set at 100 % Museum) is a vanilla writer', 1372 in V.writers)
    if V.runtime_set:                         # tools/pkg/ref/flags_runtime_set.json (100 % save, read live)
        case(g, 'runtime-set flags refused (%d; e.g. 3311, 3401, 3000, 3701)' % len(V.runtime_set),
             all(flag_refusal(V, x, None) for x in V.runtime_set) and all(
                 flag_refusal(V, x, None) for x in (3311, 3401, 3000, 3701)))
        case(g, 'unlock word with a runtime-set flag refused whole (3296 = owner 46 block)',
             flag_refusal(V, 3296, P_UNLOCK) is not None and flag_refusal(V, 3208, P_UNLOCK) is None)
    # planted bugs: each must give an error containing `expect` from check (or a refusal)
    g = 'planted'
    sora = [k for k in roster if k['name'] == 'sora'][0]

    def tf():
        return copy.deepcopy([k for k in roster if k['name'] == 'testfighter'][0])

    def planted(name, pk_list, extra=(), expect=''):
        Ex, _, _ = check(pk_list, V, extra)
        case(g, name, [e for e in Ex if expect in e], 'no error containing %r (errors: %s)' % (expect, Ex))
    a = tf(); a['src']['flags'][0]['flag'] = 1263; a['src']['install']['unlock_flag'] = 1263
    planted('flag clash with Sora (1263)', [sora, a], expect='used by sora and testfighter')
    a = tf(); a['src']['install']['objentry_ids'] = [1187, 1336, 1337]; a['alloc'] = {}
    planted('objentry clash with Sora (1187)', [sora, a], expect='objentry 1187: used by')
    p2 = copy.deepcopy(pl); p2['src']['flags'].append(dict(flag=1250, use='planted'))
    planted('vanilla code-written flag 1250 handed out', roster, [p2], expect='flag 1250 (planted) written by vanilla')
    p2 = copy.deepcopy(pl); p2['src']['flags'].append(dict(flag=1372, use='planted'))
    planted('flag 1372 (Jukebox show-all) handed out', roster, [p2], expect='flag 1372 (planted) written by vanilla')
    p2 = copy.deepcopy(pl); p2['src']['flags'].append(dict(flag=1271, use='planted'))
    planted('vanilla icon flag 1271 handed out', roster, [p2], expect='flag 1271 (planted) used by vanilla')
    p2 = copy.deepcopy(pl); p2['src']['flags'].append(dict(flag=1268, use='planted'))
    planted('Sora\'s reserved flag 1268 handed out', roster, [p2], expect='flag 1268: used by sora')
    a = tf(); a['src']['install']['objentry_ids'] = [1338]; a['alloc'] = {}
    planted('objentry 1338 for owner 34', [sora, a], expect='must be < 1338')
    used = next(x for x in range(1300, 1338) if not V.obj_is_free(x))
    a = tf(); a['src']['install']['objentry_ids'] = [used]; a['alloc'] = {}
    planted('objentry %d = a vanilla row' % used, [sora, a], expect='vanilla row')
    a = tf(); a['src']['row']['record_slot'] = 24; a['alloc'] = {}
    planted('record slot 24 for owner 34', [sora, a], expect='57 - owner')
    p2 = copy.deepcopy(pl); p2['src']['flags'].append(dict(flag=4100, use='planted'))
    planted('flag in block 2 (4100)', roster, [p2], expect='block 2')
    p2 = copy.deepcopy(pl); p2['src']['flags'].append(dict(flag=2000, use='planted'))
    planted('free flag outside the pools (2000)', roster, [p2], expect='outside the package flag pools')
    for f_old in (3311, 3401, 3686, 3701, 2997, 3000):   # pools shrunk / closed 2026-10-22 (runtime-set or old pools)
        p2 = copy.deepcopy(pl); p2['src']['flags'].append(dict(flag=f_old, use='planted'))
        planted('flag %d (old pool / set on the 100 %% save) handed out' % f_old, roster, [p2], expect='flag %d' % f_old)
    case(g, 'pool shrink: unlock pool 3200-3295, no icon / Museum pool',
         POOLS[P_UNLOCK] == (3200, 3295) and set(POOLS) == {P_UNLOCK, P_NEW, P_SEEN, P_EV})
    case(g, 'plan 35: Museum-viewed flag = the next flag of its own block (3209)', al['flags']['museum_viewed'] == [3209],
         str(al['flags']))
    try:
        allocate(roster, 46, V, dict())
        case(g, 'owner 46 (block 3296-3303 past the pool) refused', False)
    except InputError:
        case(g, 'owner 46 (block 3296-3303 past the pool) refused', True)
    try:
        allocate(roster, 35, V, dict(unlock_flags=4, museum_viewed=1, icons=4))
        case(g, 'block overflow (4 + 1 + 4 > 8) refused', False)
    except InputError:
        case(g, 'block overflow (4 + 1 + 4 > 8) refused', True)
    p2 = copy.deepcopy(pl); p2['src']['flags'][0]['flag'] = 3201; p2['src']['install']['unlock_flag'] = 3201
    planted('owner 35 takes a flag of owner 34\'s unlock block (3201)', roster, [p2], expect='owner 34\'s unlock block')
    p2 = copy.deepcopy(pl); p2['alloc']['sound_bank'] = [dict(ids=[219000], role='snd')]
    planted('sound bank clash with Sora (219000)', roster, [p2], expect='sound_bank 219000: used by')
    p2 = copy.deepcopy(pl); p2['src']['row']['name_index'] = 64
    planted('name_index 64 twice', roster, [p2], expect='name_index 64: used by')
    s2 = copy.deepcopy(sora); s2['src']['flags'].append(dict(flag=1251, use='planted', reuse_vanilla='planted'))
    planted('grandfathered reuse of a code-written flag (1251)', [s2, tf()], expect='written by vanilla code')
    p2 = copy.deepcopy(pl); p2['src']['install']['seen_flag'] = 3640
    planted('SEEN flag != 3600 + owner', roster, [p2], expect='3600 + owner')
    p2 = copy.deepcopy(pl); p2['owner'] = 34; p2['src']['row']['owner'] = 34
    planted('two packages at owner 34', roster, [p2], expect='owner 34 used by')
    p2 = copy.deepcopy(pl); p2['alloc']['fep_id'] = [dict(ids=[3133])]
    planted('FEP id 3133 (vanilla fighter series)', roster, [p2], expect='FEP id 3133')
    fm = copy.deepcopy(V.fmap); fm['code_writers'] = fm['code_writers'] + [[3210, 3210]]
    try:
        allocate(roster, 35, Vanilla(fm, V.spaces), dict())
        case(g, 'vanilla writer planted at 3210 -> plan for owner 35 refused', False)
    except InputError as e:
        case(g, 'vanilla writer planted at 3210 -> plan for owner 35 refused', '3210' in str(e), str(e))
    sp = copy.deepcopy(V.spaces)
    fr = [list(x) for x in sp['objentry']['free_id_ranges_below_1338'] if list(x) != [1335, 1337]]
    sp['objentry']['free_id_ranges_below_1338'] = fr + [[1335, 1335], [1337, 1337]]
    _, e3 = reproduce(roster, Vanilla(V.fmap, sp))
    case(g, 'id_spaces says 1336 is used -> test fighter objentry DIFF', any('objentry' in e for e in e3), str(e3))
    return res


MUTANTS = ('no_vanilla', 'no_dup', 'no_cosmos', 'no_slot_rule', 'objentry_ignore_taken')


def selftest():
    V = load_vanilla()
    roster = load_pkgs(DEFAULT_ROSTER)
    res = _cases(V, roster)
    out = []
    grp = None
    for g, n, ok, d in res:
        if g != grp:
            print(g)
            grp = g
        print('  %s %s%s' % ('PASS' if ok else 'FAIL', n, (' - ' + d) if d and not ok else ''))
        out.append((g + ': ' + n, ok, d))
    print('mutants (a broken allocator: at least one case above must FAIL)')
    for m in MUTANTS:
        _MUT.clear()
        _MUT.add(m)
        try:
            mres = _cases(V, roster)
        except Exception as e:                  # a crash under the mutant also counts as caught
            mres = [('mutant', 'crash', False, repr(e))]
        finally:
            _MUT.clear()
        failed = [n for _, n, ok, _ in mres if not ok]
        out.append(('mutant %s caught' % m, bool(failed), ', '.join(failed[:3])))
        print('  %s mutant %s caught by %d case(s): %s' % ('PASS' if failed else 'FAIL', m, len(failed),
                                                         '; '.join(failed[:3])))
    n_fail = sum(1 for _, ok, _ in out if not ok)
    np_ = sum(1 for g, _, _, _ in res if g == 'planted')
    print('selftest: %d cases (%d planted bugs) + %d mutants, %d FAIL -> %s' % (
        len(res), np_, len(MUTANTS), n_fail, 'PASS' if not n_fail else 'FAIL'))
    return n_fail == 0, out


# ------------------------------------------------------------------------------------------------ main
def main(argv):
    if not argv or argv[0] in ('-h', '--help', 'help'):
        print(__doc__.strip())
        return 0
    mode, rest = argv[0], argv[1:]
    if mode not in ('reproduce', 'check', 'plan', 'selftest'):
        print('unknown mode %r (reproduce | check | plan | selftest; --help)' % mode, file=sys.stderr)
        return 2
    opts = dict(json=None, out=None, dry=False, strict=False, owner=None, key=None, flag_map=FLAG_MAP,
                id_spaces=ID_SPACES, roster=None)
    needs = {}
    num = {'--unlock-flags': 'unlock_flags', '--catalog-new': 'catalog_new', '--ev': 'ev',
           '--museum-viewed': 'museum_viewed', '--icons': 'icons', '--objentry': 'objentry'}
    pos = []
    i = 0
    try:
        while i < len(rest):
            a = rest[i]
            if a in ('-h', '--help'):
                print(__doc__.strip())
                return 0
            if a in ('--json', '--out', '--flag-map', '--id-spaces', '--key'):
                opts[a[2:].replace('-', '_')] = rest[i + 1]
                i += 2
            elif a == '--owner':
                opts['owner'] = int(rest[i + 1]); i += 2
            elif a in num:
                needs[num[a]] = int(rest[i + 1]); i += 2
            elif a == '--assist':
                needs['assist'] = True; i += 1
            elif a == '--dry':
                opts['dry'] = True; i += 1
            elif a == '--strict':
                opts['strict'] = True; i += 1
            elif a == '--roster':
                opts['roster'] = []
                i += 1
                while i < len(rest) and not rest[i].startswith('--'):
                    opts['roster'].append(rest[i]); i += 1
            elif a.startswith('--'):
                print('unknown option %s (--help)' % a, file=sys.stderr)
                return 2
            else:
                pos.append(a); i += 1
    except (IndexError, ValueError):
        print('bad value for %s (--help)' % rest[i], file=sys.stderr)
        return 2
    if opts['out'] and mode != 'plan':
        print('--out is for plan only', file=sys.stderr)
        return 2
    if any(v < 0 for v in needs.values() if not isinstance(v, bool)):
        print('needs must be >= 0', file=sys.stderr)
        return 2
    try:
        for p in (opts['json'], opts['out']):
            if p:
                safe_out(p)
        if mode == 'selftest':
            ok, res = selftest()
            if opts['json']:
                write_out(opts['json'], dict(mode='selftest', ok=ok, cases=[dict(name=n, ok=o, detail=d)
                                                                          for n, o, d in res]), opts['dry'])
            return 0 if ok else 1
        V = load_vanilla(opts['flag_map'], opts['id_spaces'])
        if mode == 'reproduce':
            pk = load_pkgs(pos or DEFAULT_ROSTER)
            rows, E = reproduce(pk, V)
            show(rows)
            for e in E:
                print('DIFF: ' + e)
            print('reproduce: %d values, %d MATCH, %d n/a, %d DIFF -> %s' % (
                len(rows), sum(r[4] == 'MATCH' for r in rows), sum(r[4] == 'n/a' for r in rows), len(E),
                'PASS' if not E else 'FAIL'))
            if opts['json']:
                write_out(opts['json'], dict(mode='reproduce', ok=not E, errors=E, rows=[
                    dict(package=r[0], what=r[1], package_value=r[2], allocator=r[3], status=r[4]) for r in rows]),
                    opts['dry'])
            return 0 if not E else 1
        if mode == 'check':
            if not pos:
                print('check needs package paths (--help)', file=sys.stderr)
                return 2
            pk = load_pkgs(pos)
            E, W, info = check(pk, V, caps=R.engine_caps(roster_engine(pos, default=True)))
            for k in pk:
                print('%s owner %d: flags %s' % (k['name'], k['owner'], flag_set(k)))
            for w in W:
                print('WARN: ' + w)
            for e in E:
                print('ERROR: ' + e)
            print('gate-flag ranges %s (%d of %d left)' % (info['gate_flag_ranges'], info['gate_ranges_left'],
                                                           R.FRANGE_MAX))
            print('check: %d packages, %d errors, %d warnings -> %s' % (len(pk), len(E), len(W),
                                                                        'PASS' if not E else 'FAIL'))
            if opts['json']:
                write_out(opts['json'], dict(mode='check', ok=not E, errors=E, warnings=W, info=info), opts['dry'])
            return 0 if not E else 1
        # plan
        rp = opts['roster'] if opts['roster'] is not None else (pos or DEFAULT_ROSTER)
        pk = load_pkgs(rp)
        owner = opts['owner'] if opts['owner'] is not None else max([33] + [k['owner'] for k in pk]) + 1
        ev = roster_engine(rp, default=True)       # P3.2: no engine package in the roster = the default packages/engine
        caps = R.engine_caps(ev)
        pl, al = allocate(pk, owner, V, needs, key=opts['key'], caps=caps)
        E, W, info = check(pk, V, [pl], caps)
        B = capacity_blockers(pk, owner, needs, ev, caps)
        B += [e for e in E if e.startswith('[Phase 3 ')]   # P3.2: a roster member's Phase 3 limit is no number clash
        E = [e for e in E if not e.startswith('[Phase 3 ')]
        print('plan for owner %d (roster: %s)' % (owner, ', '.join('%s %d' % (k['name'], k['owner']) for k in pk)))
        print('  engine          %s%s, Phase 3 features: %s' % (
            '.'.join(map(str, ev)) if ev else 'none', '' if roster_engine(rp) else ' (default packages/engine)',
            ', '.join(sorted(caps)) or 'none'))
        for k2 in ('flags', 'objentry_ids', 'record_slot', 'sound_banks', 'fep_id', 'name_index', 'manikin_name',
                   'museum_record', 'oq_name', 'char_number', 'pic_slot', 'pic_slot_party', 'key'):
            print('  %-15s %s' % (k2, json.dumps(al[k2], sort_keys=True)))
        print('  gate-flag ranges with it: %s (%d of %d left)' % (info['gate_flag_ranges'], info['gate_ranges_left'],
                                                                  R.FRANGE_MAX))
        tv, tb = text_rules(owner, ev)
        print('  other numbers (P2.18 §8.2 rules; packages do not declare them yet): %s' % json.dumps(tv, sort_keys=True))
        B += tb
        for w in W:
            print('WARN: ' + w)
        for b in B:
            print('BLOCKER (capacity, not a number clash): ' + b)
        for e in E:
            print('ERROR: ' + e)
        bad = bool(E) or (opts['strict'] and bool(B))
        print('plan: %s, %d errors, %d capacity blockers -> %s' % ('clash-free' if not E else 'CLASH', len(E), len(B),
                                                                  'FAIL' if bad else 'OK'))
        report = dict(mode='plan', ok=not bad, owner=owner, allocation=dict(al, other_numbers=tv), errors=E, warnings=W,
                      blockers=B, info=info,
                      registry_fragment=dict(flags=pl['src']['flags'], install=pl['src']['install'], row=pl['src']['row']),
                      manifest_allocations=pl['alloc'])
        if opts['json']:
            write_out(opts['json'], report, opts['dry'])
        if opts['out']:
            write_out(opts['out'], report['registry_fragment'] | dict(manifest_allocations=pl['alloc']), opts['dry'])
        return 1 if bad else 0
    except InputError as e:
        print('allocate: %s' % e, file=sys.stderr)
        return 2 if isinstance(e, UsageError) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
