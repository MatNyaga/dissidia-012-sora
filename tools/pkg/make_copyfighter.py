"""F7a (notes/phase2/P2.19-fighter-copy.md): make a TEST FIGHTER package by copying a vanilla fighter into a free
package owner (format 1.1, layout C). Copied fighters are NEVER released.

  python3 -I tools/pkg/make_copyfighter.py --from Lightning --owner 34 --key lgt034 --out packages/copy-lightning
          [--pictures own|borrow] [--shared] [--name "Test Lightning"] [--blurb TEXT] [--id SLUG] [--version V]
          [--registry-out FILE] [--clean CLEAN.iso] [--dry]
  python3 -I tools/pkg/make_copyfighter.py --list          # the vanilla fighters it can copy (name, owner, key)

In plain words: the tool takes one of the game's own fighters (say Lightning) and makes a package that adds her a
second time, under a new fighter number (owner), a new file key and a new name ("Test Lightning"). It is the general
form of tools/pkg/make_testfighter.py (which makes only the Cloud copy "Test Fighter"; that tool and its packages stay
as they are). The copies exist to test the engine with many fighters until the real fighter #2 (Riku) is made.

Nothing of the source fighter is stored in the package. Every game byte is named by WHERE it sits on the player's own
clean disc and copied by the installer at install time, guarded by a sha256 (the P2.9 way):
  files  manifest files[] "produce": "clean_copy" + "from" (obj/P_GST120_1P.gmo -> obj/P_LGT034_1P.gmo ...)
  rows   "raw_from" / "old_from" = {ns, off, len, sha256} slices of clean tables + "set" = the package's own bytes
The package ships only its own data: the registry source, the name / blurb text, ids and offsets.

What a copy contains (same recipe as packages/testfighter, P2.9-build.md §2; every source-specific value is read from
the clean disc, nothing is typed in per fighter):
  files     3 costumes (gmo / cosx / exex / chara_image; fewer when the source has fewer, e.g. Feral Chaos 2), the battle
            file p_<key>.objx (keeps the source's FEP / sound ids: never test a copy against its source), voice list +
            voice bank, the 7 menu pictures loaded by key
  objentry  the source's costume rows with the new owner / name / model at the allocator's ids; owner 34: fix F6
            (Cosmos's rows 1338 / 1339 costume 1 -> 15)
  chrp      owner 34: the source's row over Cosmos's unused P_ORG800 row (row 34), owner byte + key
  amas chrl the source's entry lists as the new owner (odir.v1); its own ability ids (owner << 8 | n) remapped
  acab      acab.v1: share the source's list (like Sora)
  ablt      every ablt row whose owner byte is the source, as (new owner << 8 | n); links remapped; owner 34: the clean
            placeholder row 0x2200 is replaced when the source has an n = 0 row, else left as it is
  eqpm      the source's start preset (EBOOT table 0x089CB7E8[owner]) over Chaos's unreferenced preset 78 (owner 34)
  texts     name entry, select blurb, OQ full name in the text groups Sora uses
  pictures  --pictures borrow (default; any engine >= 2.5.1): no picture rows, registry install.picture_owner = the
            source, so menus show the source's own vanilla pictures (the P2.9 way).
            --pictures own (needs engine >= 2.7.0, the 526-object picture pool of P2.14): the source's pictures are
            copied at the copy's own picture slot (pak-fill.v1 raw_from; 5 Quick Battle + 21 other pictures, the same
            set as the P2.14 crash-repro package); logos / Labyrinth / Records / EX Mode / network pictures are the
            source's vanilla ones (registry qb_logo / labyrinth_icon)
  --shared  (P2.15 codecs) + the source's CPU AI row (seco.v1), its assist (assist.v1 row, kind-8 objentry rows,
            assist files) and a PP Catalog item that sets the unlock flag (catalog.v1). Without it the CPU copy
            stands still (no brai row) and the copy has no assist / no catalog item (unlock flag set on a save copy).
Registry source: built from tools/dlc/registry/testfighter.json (--shared: testfighter-2.json), both read only, with
the source's values (picture slots, setup frame, OQ pictures, start preset, series logo, Labyrinth icon, grwp row,
ablt count, objentry ids). Written to the package (registry.json) and to tools/dlc/registry/<key>.json
(--registry-out to change; data file only). Numbers (flags, ids, record slot, name / museum / OQ indexes, picture
slot) come from tools/pkg/allocate.py plan (run read only) and are re-checked with allocate.py check at the end.

Owners: only 34 today (OWNERS_READY). 35-45 need the Phase 3 engine (docs/PHASE3-PLAN.md, track F6: owner range,
chrp / save-stat / grid tables past 34, assist picker room, a start preset slot per owner); the switch for later is
OWNERS_READY + OWNER_SLOTS below (what each owner reuses: chrp row, preset slot, assist objentry ids, F6 fix).
Guards: OUT must not exist (no --replace: a copy is made once, then frozen read only), must not be a frozen folder
name (engine*, sora*, testfighter*) and must not be under dumps/; the clean disc is only read; the package is written
as OUT.tmp, sealed, validated with tools/pkg/validate.py (packages/engine + packages/sora-C + it) and
allocate.py check, then renamed.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
for _p in (HERE, os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import containers as K  # noqa: E402
import pkgformat as P  # noqa: E402

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
CLEAN_SHA = 'df94177d3e194e82800a574b50b61ee3c7be6caa877c8e82242a41af75d1ab6e'
SORA_C = os.path.join(ROOT, 'packages/sora-C')
ENGINE = os.path.join(ROOT, 'packages/engine')
REGDIR = os.path.join(ROOT, 'tools/dlc/registry')
TEMPLATE = {False: os.path.join(REGDIR, 'testfighter.json'), True: os.path.join(REGDIR, 'testfighter-2.json')}
FROZEN_PREFIXES = ('engine', 'sora', 'testfighter')
SYS = 'pkg:general_archive/main/main.bin!system.bin!'
OBJ = 'pkg:general_archive/main/main.bin!objentry.bin'
BRAI = 'pkg:battle_non_residing.bin!brai.0'
ASSIST = 'pkg:general_archive/main/main.bin!assist.bin'
CATALOG = 'pkg:update_list_param.bin'
SORA_OWNER, SORA_PIC = 33, 245                 # Sora's picture slot: the template for every picture row
LOGO_SIZE = 9500                                # series-logo GIMs (not copied: qb_logo = the source's)
PIC_SKIP_PACKS = ('menu_pk_exmode', 'menu_lpk_exmode', 'menu_pk_network', 'menu_pk_collection', 'menu_pk_dungeon')
OWN_PICTURES_ENGINE = (2, 7, 0)                # P2.14: 526 picture objects (vanilla 270 crash Quick Battle)
# OQ picture bases (registry oq_face_pic = face + slot, oq_banner = face_r + slot, oq_row = [face_r, face_full, name] + slot;
# testfighter.json: 25664 / 25795 / [25795, 25830, 25696] at slot 12, test34.json: 25898 / 26029 / [26029, 26064, 25930] at 246)
OQ_BASES = dict(face=0x6434, face_r=0x64B7, face_full=0x64DA, name=0x6454)
CATALOG_ITEM = dict(cost=10, after=925, tab=0)  # P2.15: listed right after Sora's item 925
PARTY_FRAME = 14                                # the 012 newcomers' party frame (Sora's and the test fighter's)

# Owners a copy may take today. 35..45 need the Phase 3 engine (F6): add them here (and to OWNER_SLOTS) only when
# engine 2.8.0 is the default packages/engine and registry.py accepts the owner (OWNER_LAST).
OWNERS_READY = (34,)
PHASE3_OWNERS = tuple(range(35, 46))
OWNER_SLOTS = {
    34: dict(
        chrp_row='replace',                 # row 34 exists (Cosmos's unused P_ORG800 row, index 33)
        chrp_old_key=b'P_ORG800',
        cosmos_f6=(1338, 1339),             # Cosmos's event-only rows: costume 1 -> 15 (P2.9 fix F6)
        f6_costume=15,
        preset_dst=78, preset_dst_owner=23,  # Chaos's unreferenced start preset 78 (P2.7-capacity §3 #2)
        assist_obj=(1256, 1257, 1258),      # P2.15: kind-8 rows (highest free run of 3 below 1335)
        ablt_placeholder=0x2200,            # the clean owner-34 placeholder ablt row
    ),
    # Phase 3 P3.4 (2026-10-23, Phase 3 helper; notes/phase3/P3.4-unlock-list.md): owners 35 / 36 on an engine >= 2.8.1
    # (P3_ENGINE: the 64-owner tables, the relocated unlock table and the bigger chrp buffer). chrp row APPENDED (owner
    # order, containers GRID_TAIL_APPEND), Chaos's other unreferenced presets 77 / 76 (C5), no assist (the assist
    # picker has room for owner 34 only: P3.7), no Cosmos rows / ablt placeholder above 34. No save record until the
    # package card (P3.8): RECORD_SLOT is left out of the registry.
    35: dict(chrp_row='append', preset_dst=77, preset_dst_owner=23, assist_obj=(), ablt_placeholder=None),
    36: dict(chrp_row='append', preset_dst=76, preset_dst_owner=23, assist_obj=(), ablt_placeholder=None),
}
# 2.9.0 candidate (2026-10-24, Phase 3 helper): owners 37..45 on an engine >= 2.8.3 (P3.9 eqpm buffer): the start
# preset is a NEW eqpm row 214 + owner (allocator rule, after Sora's 250; adds must be dense, so copies at 37.. are made
# in owner order), the rest as owners 35 / 36
for _o in range(37, 46):
    OWNER_SLOTS[_o] = dict(chrp_row='append', preset_dst=214 + _o, preset_add=True, assist_obj=(), ablt_placeholder=None)
P3_PRESET_ENGINE = (2, 8, 3)
P3_ENGINE = (2, 8, 1)                           # engine package version from which owners 35+ may be made

# vanilla fighters (owner = chrp row index + 1 on the clean disc). check_source() re-checks every entry against the
# disc: the key at chrp +0x74 and the English name (scenario-name table 0x089CF350[owner] -> name list). FINDING
# 2026-10-23: the guest keys are gst110 = Prishe (FF XI), gst120 = Vaan (XII), gst130 = Lightning (XIII); a first
# version of this table had 29-31 rotated and built a Vaan copy named "Test Lightning" (the name check catches it now).
NAME_GROUP = 'pkg:text/EN/mess_pk_collection_0.bin#3'    # one of the name-list groups (char_name_lists)
SOURCES = [
    # owner, name, key, pronoun, aliases
    (1, 'Warrior of Light', 'one100', 'his', ('wol', 'warrior')), (2, 'Garland', 'one200', 'his', ()),
    (3, 'Firion', 'two100', 'his', ()), (4, 'Emperor', 'two200', 'his', ('the emperor', 'mateus')),
    (5, 'Onion Knight', 'thr100', 'his', ('ok', 'onion')), (6, 'Cloud of Darkness', 'thr200', 'her', ('cod',)),
    (7, 'Cecil', 'for100', 'his', ()), (8, 'Golbez', 'for200', 'his', ()),
    (9, 'Bartz', 'fiv100', 'his', ()), (10, 'Exdeath', 'fiv200', 'his', ()),
    (11, 'Terra', 'six100', 'her', ()), (12, 'Kefka', 'six200', 'his', ()),
    (13, 'Cloud', 'sev100', 'his', ()), (14, 'Sephiroth', 'sev200', 'his', ()),
    (15, 'Squall', 'eht100', 'his', ()), (16, 'Ultimecia', 'eht200', 'her', ()),
    (17, 'Zidane', 'nin100', 'his', ()), (18, 'Kuja', 'nin200', 'his', ()),
    (19, 'Tidus', 'ten100', 'his', ()), (20, 'Jecht', 'ten200', 'his', ()),
    (21, 'Shantotto', 'gst100', 'her', ()), (22, 'Gabranth', 'gst200', 'his', ()),
    (23, 'Chaos', 'org200', 'its', ()), (24, 'Kain', 'for110', 'his', ()),
    (25, 'Gilgamesh', 'fiv210', 'his', ()), (26, 'Tifa', 'sev110', 'her', ()),
    (27, 'Laguna', 'eht110', 'his', ()), (28, 'Yuna', 'ten110', 'her', ()),
    (29, 'Prishe', 'gst110', 'her', ()), (30, 'Vaan', 'gst120', 'his', ()),
    (31, 'Lightning', 'gst130', 'her', ()), (32, 'Feral Chaos', 'org210', 'its', ('feral',)),
]
REFUSED_SOURCES = {
    23: 'Chaos has no start preset (EBOOT table 0x089CB7E8[23] = -1: a fresh record would have no attacks) and its '
        'unreferenced preset 78 is the slot every owner-34 copy writes',
    33: 'owner 33 is Sora\'s number; on the clean disc it is an assist-only character (no battle file '
        'obj/p_sev120.objx, no costume models): nothing to copy as a fighter',
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def utf16z(s):
    return (s + '\0').encode('utf-16-le').hex()


def fixed(s, n):
    b = s.encode('ascii')
    assert len(b) < n
    return (b + bytes(n - len(b))).hex()


def frm(N, ns, off, n):
    d = N.get(ns)
    b = d[off:off + n]
    assert len(b) == n, (ns, off, n)
    return {'ns': ns, 'off': off, 'len': n, 'sha256': sha(b)}, b


def grid_rows(N, ns):
    spec = K.leaf_codec(ns)
    head, rws, tail, rs, cnt = K.grid_parts(spec, N.get(ns))
    return len(head), rws, rs


def find_source(x):
    s = str(x).strip().lower()
    for o, name, key, pron, al in SOURCES:
        if s in (str(o), name.lower(), key) or s in al:
            return dict(owner=o, name=name, key=key, pron=pron)
    raise SystemExit('--from %r: not a vanilla fighter (see --list)' % x)


def engine_version(path):
    m = json.load(open(os.path.join(path, 'manifest.json'), encoding='utf-8'))
    return tuple(int(x) for x in m['version'].split('.')), m['version']


class Copy:
    """everything the rows / files / registry need: source S, destination owner / key / name, owner slots"""

    def __init__(self, a, N):
        self.N = N
        self.src = find_source(a.src)
        self.so = self.src['owner']
        self.sk = self.src['key']
        self.sname = self.src['name']
        self.pron = self.src['pron']
        self.owner = a.owner
        self.key = a.key
        self.name = a.name or 'Test %s' % self.sname
        self.blurb = a.blurb if a.blurb is not None else '[%s]\nEngine test copy of %s.\nNever released.' % (
            self.name, self.sname)
        self.slots = OWNER_SLOTS[a.owner]
        self.own_pictures = a.pictures == 'own'
        self.shared = a.shared

    # ---- the source fighter on the clean disc
    def check_source(self, R):
        N = self.N
        h, rws, rs = grid_rows(N, SYS + 'chrp')
        b = rws[self.so - 1]
        k = b[0x74:0x7C]
        if b[0] != self.so or k != ('P_' + self.sk.upper()).encode():
            raise SystemExit('clean chrp row %d is owner %d key %r, expected %d / P_%s' % (
                self.so - 1, b[0], k, self.so, self.sk.upper()))
        nidx = struct.unpack('<H', R.bytes_at('EBOOT', 0x089CF350 + 4 * self.so, 2))[0]
        ents = K.text_decode(N.get(NAME_GROUP))[1]
        dname = (ents[nidx] or b'').decode('utf-16-le', 'replace').rstrip('\0') if nidx < len(ents) else ''
        norm = lambda x: re.sub(r'^the ', '', x.strip().lower())  # noqa: E731
        if self.so != 32 and norm(dname) != norm(self.sname):     # Feral Chaos: scenario name index 0 (no entry)
            raise SystemExit('SOURCES table wrong: owner %d is "%s" on the clean disc, the table says "%s"' % (
                self.so, dname, self.sname))
        self.disc_name = dname or self.sname
        if self.so in REFUSED_SOURCES:
            raise SystemExit('refusing --from %s (owner %d): %s' % (self.sname, self.so, REFUSED_SOURCES[self.so]))
        # costumes = the kind-agnostic rows named P_<KEY>_nP (Vaan's are kind 16, everyone else's 0)
        h, rws, rs = grid_rows(N, OBJ)
        self.costumes = {}
        self.assist_rows = {}
        for i, r in enumerate(rws):
            nm = r[0x24:0x34].split(b'\0')[0].decode('ascii', 'replace')
            for n in range(1, 10):
                if r[6] == self.so and nm == 'P_%s_%dP' % (self.sk.upper(), n):
                    assert r[7] == n, (nm, r[7])
                    self.costumes[n] = struct.unpack_from('<h', r, 0)[0]
                if r[6] == self.so and nm == 'P_%s_%dP_A' % (self.sk.upper(), n) and r[8] == 8:
                    assert r[7] == n, (nm, r[7])
                    self.assist_rows[n] = struct.unpack_from('<h', r, 0)[0]
        if sorted(self.costumes) != list(range(1, len(self.costumes) + 1)) or not self.costumes:
            raise SystemExit('%s: costume rows %s are not 1..n' % (self.sname, sorted(self.costumes)))
        # vanilla per-owner values read from the clean code images
        self.preset = struct.unpack('<i', R.bytes_at('EBOOT', 0x089CB7E8 + 4 * self.so, 4))[0]
        qb = [struct.unpack('<HHHHi', R.bytes_at('OVL_MENU_APP', 0x08A864D0 + 12 * i, 12)) for i in range(33)]
        q = [r for r in qb if r[4] == self.so]
        assert len(q) == 1 and q[0][0] == self.so - 1, (self.so, q)
        self.qb_logo = q[0][2]
        self.lab_icon = struct.unpack('<HHh', R.bytes_at('OVL_MENU_APP', 0x08B4173C + 6 * self.so, 6))[0]
        assert self.preset >= 0 and self.lab_icon
        h, rws, rs = grid_rows(N, SYS + 'ablt')
        self.ablt_src = [struct.unpack_from('<H', r, 0)[0] for r in rws if r[27] == self.so]
        assert all(x >> 8 == self.so for x in self.ablt_src), [hex(x) for x in self.ablt_src]

    def oid(self, v):
        return (self.owner << 8) | (v & 0xFF)

    def hexown(self, o):
        return '0x%02Xxx' % o

    # ---- files (copied from the clean disc at install time)
    def files_list(self):
        K_, k_, S_, s_ = self.key.upper(), self.key, self.sk.upper(), self.sk
        out = []
        for n in sorted(self.costumes):
            for ext in ('gmo', 'cosx', 'exex'):
                out.append(('obj/P_%s_%dP.%s' % (K_, n, ext), 'obj/P_%s_%dP.%s' % (S_, n, ext), 'fighter_files'))
            out.append(('menu/JP/battle/chara_image/P_%s_%dP.gim' % (K_, n),
                        'menu/JP/battle/chara_image/P_%s_%dP.gim' % (S_, n), 'fighter_files'))
        out.append(('obj/p_%s.objx' % k_, 'obj/p_%s.objx' % s_, 'own_battle_file'))
        out.append(('voice/EN/voice_load_P_%s.bin' % K_, 'voice/EN/voice_load_P_%s.bin' % S_, 'fighter_files'))
        out.append(('voice/EN/battle/voice_P_%s_00.scd' % K_, 'voice/EN/battle/voice_P_%s_00.scd' % S_, 'fighter_files'))
        for pat in ('menu/EN/common/chara_name/p_%s_name.gim', 'menu/EN/battle/encount/encount_text_tim2/encount_%s.gim',
                    'menu/JP/arcademode/arcade_last_chara_tim2/arcade_last_%s.gim',
                    'menu/JP/character_select/chara2/p_%s_1p.gim', 'menu/JP/story_mode/chara2/p_%s_1p.gim',
                    'menu/JP/common/chara_face_in_name/p_%s_face_in_name.gim',
                    'menu/JP/common/chara_face_in_name_r/p_%s_face_in_name_r.gim'):
            out.append((pat % k_, pat % s_, 'fighter_files'))
        return sorted(out)

    def assist_files_list(self):
        K_, S_ = self.key.upper(), self.sk.upper()
        out = [('obj/P_%s_%dP_A.gmo' % (K_, n), 'obj/P_%s_%dP_A.gmo' % (S_, n), 'fighter_files')
               for n in sorted(self.assist_rows)]
        out.append(('obj/p_%s_a.objx' % self.key, 'obj/p_%s_a.objx' % self.sk, 'fighter_files'))
        out.append(('voice/EN/battle/voice_P_%s_a_00.scd' % K_, 'voice/EN/battle/voice_P_%s_a_00.scd' % S_,
                    'fighter_files'))
        return sorted(out)

    # ---- rows (the recipe of make_testfighter.build_rows, generalised)
    def build_rows(self, sora_rows, objentry_ids):
        N, S, so, sk, own = self.N, self.sname, self.so, self.sk, self.owner
        rows = {}

        def add(t, r):
            rows.setdefault(t, []).append(r)
        h, rws, rs = grid_rows(N, OBJ)
        ids = [struct.unpack_from('<h', r, 0)[0] for r in rws]
        for cos, new_id in zip(sorted(self.costumes), objentry_ids):
            src_id = self.costumes[cos]
            i = ids.index(src_id)
            f, b = frm(N, OBJ, h + i * rs, rs)
            assert b[6] == so and b[7] == cos and b[0x24:0x34].split(b'\0')[0] == ('P_%s_%dP' % (sk.upper(), cos)).encode()
            assert new_id not in ids
            name, model = 'P_%s_%dP' % (self.key.upper(), cos), 'p_%s' % self.key
            add('objentry', {'codec': 'grid-id.v1', 'key': {'at': new_id}, 'ns': OBJ, 'op': 'add', 'raw_from': f,
                             'set': [[0, struct.pack('<h', new_id).hex()], [6, '%02x' % own], [0x24, fixed(name, 16)],
                                     [0x34, fixed(model, 16)]],
                             'fields': {'id': new_id, 'name': name, 'model': model, 'owner': own, 'costume': cos},
                             'note': "copy of %s's objentry id %d (taken from the clean disc at install time)" % (S, src_id)})
        for cid in self.slots.get('cosmos_f6', ()):
            i = ids.index(cid)
            assert rws[i][6] == own and rws[i][7] == 1 and rws[i][0x24:0x2F] == b'P_ORG800_1P'
            add('objentry', {'codec': 'grid-id.v1', 'key': {'at': cid}, 'ns': OBJ, 'op': 'patch', 'offset': 7, 'old': '01',
                             'new': '%02x' % self.slots['f6_costume'], 'fields': {'id': cid, 'costume': self.slots['f6_costume']},
                             'note': 'fix F6 (notes/phase2/P2.9-testfighter.md §3): Cosmos\'s event-only row moves to the '
                                     'unused costume 15, so the (owner 34, costume 1) companion-file lookup finds only the '
                                     'test fighter and Cosmos keeps his own .cosx / .exex'})
        # chrp: owner 34 = replace Cosmos's unused row; owners 35+ = an appended row (engine >= 2.8.1: chrp buffer)
        ns = SYS + 'chrp'
        h, rws, rs = grid_rows(N, ns)
        src, dst = so - 1, own - 1
        f, b = frm(N, ns, h + src * rs, rs)
        ko = b.find(b'P_' + sk.upper().encode())
        assert b[0] == so and ko == 0x74
        if self.slots['chrp_row'] == 'append':
            assert len(rws) == 34 and own > 34, (len(rws), own)
            add('chrp', {'key': {'at': dst}, 'ns': ns, 'op': 'add', 'raw_from': f,
                         'set': [[0, '%02x' % own], [0x74, ('P_' + self.key.upper()).encode().hex()]],
                         'note': "%s's chrp row with owner %d and key P_%s, appended in owner order (engine >= 2.8.1 "
                                 "loads chrp into its 64-row buffer; Phase 3 P3.4)" % (S, own, self.key.upper())})
        else:
            fo, bo = frm(N, ns, h + dst * rs, rs)
            assert bo[0] == own and bo[0x74:0x7C] == self.slots['chrp_old_key']
            add('chrp', {'key': {'at': dst}, 'ns': ns, 'op': 'replace', 'raw_from': f, 'old_from': fo,
                         'set': [[0, '%02x' % own], [0x74, ('P_' + self.key.upper()).encode().hex()]],
                         'note': "%s's chrp row with owner %d and key P_%s over Cosmos's unused row (both from the clean "
                                 "disc)" % (S, own, self.key.upper())})
        # amas / chrl: the source's lists as the new owner, own ability ids remapped
        lows = {x & 0xFF for x in self.ablt_src}
        for t in ('amas', 'chrl'):
            ns = SYS + t
            o = K.odir_decode(N.get(ns))
            r = [x for x in o['rows'] if x[0] == so][0]
            assert own not in [x[0] for x in o['rows']]
            f, lst = frm(N, ns, r[2], 8 * r[1])
            cols = (0, 4) if t == 'amas' else (2, 4, 6)
            st = []
            for e in range(0, len(lst), 8):
                for c in cols:
                    v = struct.unpack_from('<H', lst, e + c)[0]
                    if v != 0xFFFF and v >> 8 == so:
                        if (v & 0xFF) not in lows:
                            raise SystemExit('%s %s names ability 0x%04X, which has no ablt row of owner %d' % (S, t, v, so))
                        st.append([e + c, struct.pack('<H', self.oid(v)).hex()])
            add(t, {'codec': 'odir.v1', 'fields': {'entries': r[1]}, 'key': {'at': own}, 'ns': ns, 'op': 'add',
                    'raw_from': f, 'set': st,
                    'note': "%s's %s list (owner %d), copied from the clean disc; %s ability ids %s -> %s"
                            % (S, t, so, self.pron, self.hexown(so), self.hexown(own))})
        # start preset: the source's over the owner's preset slot (owner 34: Chaos's unreferenced 78)
        ns = SYS + 'eqpm'
        h, rws, rs = grid_rows(N, ns)
        pid = [struct.unpack_from('<H', r, 0)[0] for r in rws]
        dst_p = self.slots['preset_dst']
        f, b = frm(N, ns, h + pid.index(self.preset) * rs, rs)
        if self.slots.get('preset_add'):                # owners 37+: a new preset row (eqpm buffer, engine >= 2.8.3)
            assert b[2] == so, b[:4].hex()
            add('eqpm_presets', {'codec': 'grid-id.v1', 'key': {'at': dst_p}, 'ns': ns, 'op': 'add', 'raw_from': f,
                                 'set': [[0, struct.pack('<H', dst_p).hex()], [2, '%02x' % own]],
                                 'fields': {'id': dst_p, 'owner': own, 'from_id': self.preset},
                                 'note': "%s's start preset %d as the new preset row %d (allocator 214 + owner, eqpm "
                                         "buffer, engine >= 2.8.3)" % (S, self.preset, dst_p)})
        else:
            fo, bo = frm(N, ns, h + pid.index(dst_p) * rs, rs)
            assert b[2] == so and bo[2] == self.slots['preset_dst_owner'], (b[:4].hex(), bo[:4].hex())
            add('eqpm_presets', {'codec': 'grid-id.v1', 'key': {'at': dst_p}, 'ns': ns, 'op': 'replace', 'raw_from': f,
                                 'old_from': fo, 'set': [[0, struct.pack('<H', dst_p).hex()], [2, '%02x' % own]],
                                 'fields': {'id': dst_p, 'owner': own, 'from_id': self.preset},
                                 'note': "%s's start preset %d over Chaos's unreferenced preset %d (P2.7-capacity §3 #2)"
                                         % (S, self.preset, dst_p)})
        add('acab', {'codec': 'acab.v1', 'fields': {'share': so}, 'key': {'at': own}, 'ns': SYS + 'acab', 'op': 'add',
                     'raw': '', 'note': "shares %s's list (like Sora)" % S})
        # ablt: every row of the source owner as (owner << 8 | n)
        ns = SYS + 'ablt'
        h, rws, rs = grid_rows(N, ns)
        aid = [struct.unpack_from('<H', r, 0)[0] for r in rws]
        self.ablt_adds = 0
        for sid in self.ablt_src:
            i = aid.index(sid)
            f, b = frm(N, ns, h + i * rs, rs)
            assert b[27] == so
            nid = self.oid(sid)
            st = [[0, struct.pack('<H', nid).hex()], [27, '%02x' % own]]
            for lo in (6, 8, 10):
                v = struct.unpack_from('<H', b, lo)[0]
                if v != 0xFFFF and v >> 8 == so:
                    st.append([lo, struct.pack('<H', self.oid(v)).hex()])
            row = {'codec': 'grid-id.v1', 'fields': {'id': nid, 'owner': own, 'action': struct.unpack_from('<H', b, 12)[0],
                                                     'from_id': sid},
                   'key': {'at': nid}, 'ns': ns, 'raw_from': f, 'set': st,
                   'note': "copy of %s's ability row 0x%04X (clean disc)" % (S, sid)}
            if nid in aid:
                if nid != self.slots.get('ablt_placeholder'):
                    raise SystemExit('ablt 0x%04X exists on the clean disc and is not the owner placeholder' % nid)
                fo, _ = frm(N, ns, h + aid.index(nid) * rs, rs)
                row.update(op='replace', old_from=fo)
            else:
                row['op'] = 'add'
                self.ablt_adds += 1
            add('ablt_rows', row)
        # texts (own words)
        for t, at, txt in (('char_name_lists', self.alloc['name_index'], self.name),
                           ('char_blurbs', self.alloc['char_number'], self.blurb),
                           ('oq_full_names', self.alloc['oq_name'], self.name)):
            for r in sora_rows[t]:
                if r.get('codec') != 'text.v1' or r['op'] != 'add':
                    continue
                add(t, {'codec': 'text.v1', 'key': {'at': at}, 'ns': r['ns'], 'op': 'add', 'raw': utf16z(txt), 'text': txt})
        # pictures (--pictures own): Sora's picture rows at slot 245 are the template; the copy's pictures go at its
        # own slot (allocator pic_slot), copied from the source's slot (owner - 1)
        self.pic_count = 0
        for t in (('menu_scene_packs', 'qb_pictures') if self.own_pictures else ()):
            for r in sora_rows[t]:
                if r.get('codec') != 'pak-fill.v1' or r['op'] != 'add':
                    continue
                pack = r['ns'][4:]
                if any(x in pack for x in PIC_SKIP_PACKS):
                    continue
                size = len(r['raw']) // 2
                if size == LOGO_SIZE:
                    continue
                k = r['key']['at']
                tpl, new = k - SORA_PIC + (so - 1), k - SORA_PIC + self.alloc['pic_slot']
                src_ns = find_pic(N, pack, tpl)
                data = N.get(src_ns)
                if len(data) != size:
                    raise SystemExit('%s: %s picture %d is %d B, Sora\'s %d is %d B (template rule broken)' % (
                        pack, S, tpl, len(data), k, size))
                f, _ = frm(N, src_ns, 0, len(data))
                add(t, {'codec': 'pak-fill.v1', 'key': {'at': new}, 'ns': r['ns'], 'op': 'add', 'raw_from': f,
                        'note': 'copy of %s\'s picture %d (%s)' % (S, tpl, src_ns[4:])})
                self.pic_count += 1
        return rows

    def shared_rows(self):
        """--shared (P2.15 codecs): CPU AI row, assist (row + kind-8 objentry rows), PP Catalog item"""
        N, S, so, own = self.N, self.sname, self.so, self.owner
        rows = {}

        def add(t, r):
            rows.setdefault(t, []).append(r)
        d = N.get(BRAI)
        head, T = K.seco_decode(d)
        off, tabs = 8, {}
        for f, sz in K.SECO_FIELDS:
            tabs[f] = off
            off += sz if f == 'raw' else 4 + T[f][1] * sz
        ncol = T[0x1b4][1]
        owners = list(struct.unpack('<%dh' % T[0x1a8][1], T[0x1a8][2]))
        assert own not in owners
        if so not in owners:
            raise SystemExit('%s (owner %d) has no CPU AI row in brai seco' % (S, so))
        i = owners.index(so)
        f, b = frm(N, BRAI, tabs[0x1c0] + 4 + i * 2 * ncol, 2 * ncol)
        add('brai_seco', {'codec': 'seco.v1', 'key': {'at': 'owner:%d' % own}, 'ns': BRAI, 'op': 'add', 'raw_from': f,
                          'fields': {'owner': own, 'brain_sets_like': so},
                          'note': "%s's AI row (owner %d: battle styles 0..7 -> brain sets %s), from the clean disc"
                                  % (S, so, list(struct.unpack('<8h', b[:16])))})
        d = N.get(ASSIST)
        ver, rws, acts, tail = K.assist_decode(d)
        aown = [struct.unpack_from('<I', r)[0] for r in rws]
        assert own not in aown
        self.has_assist = so in aown and bool(self.assist_rows)
        if self.has_assist:
            i = aown.index(so)
            f, b = frm(N, ASSIST, 8 + K.ASSIST_ROW * i, K.ASSIST_ROW)
            ids = [acts[s + j] for s, c in K.assist_records(b) for j in range(c)]
            add('assist_bin', {'codec': 'assist.v1', 'key': {'at': own}, 'ns': ASSIST, 'op': 'add', 'raw_from': f,
                               'set': [[0, struct.pack('<I', own).hex()]],
                               'fields': {'actions': ids, 'eqaa_preset': struct.unpack_from('<H', b, 4)[0]},
                               'note': "%s's assist row (owner %d; eqaa preset %d), from the clean disc; the record start "
                                       "indexes are derived by assist.v1" % (S, so, struct.unpack_from('<H', b, 4)[0])})
            h, orws, rs = grid_rows(N, OBJ)
            oids = [struct.unpack_from('<h', r, 0)[0] for r in orws]
            for cos, new_id in zip(sorted(self.assist_rows), self.slots['assist_obj']):
                src_id = self.assist_rows[cos]
                i = oids.index(src_id)
                f, b = frm(N, OBJ, h + i * rs, rs)
                assert b[6] == so and b[7] == cos and b[8] == 8, (src_id, b[:10].hex())
                assert b[0x24:0x34].split(b'\0')[0] == ('P_%s_%dP_A' % (self.sk.upper(), cos)).encode()
                assert new_id not in oids
                name, model = 'P_%s_%dP_A' % (self.key.upper(), cos), 'p_%s_a' % self.key
                add('objentry', {'codec': 'grid-id.v1', 'key': {'at': new_id}, 'ns': OBJ, 'op': 'add', 'raw_from': f,
                                 'set': [[0, struct.pack('<h', new_id).hex()], [6, '%02x' % own], [0x24, fixed(name, 16)],
                                         [0x34, fixed(model, 16)]],
                                 'fields': {'id': new_id, 'name': name, 'model': model, 'owner': own, 'costume': cos,
                                            'kind': 8},
                                 'note': "copy of %s's assist (kind 8) objentry id %d (clean disc)" % (S, src_id)})
        c = dict(CATALOG_ITEM, flag=self.alloc['flags']['unlock_flag'], new=self.alloc['flags']['catalog_new'][0])
        item = struct.pack('<I12h', c['cost'], 21, 1, 90, -1, -1, c['flag'], c['new'], 2, 1, self.alloc['name_index'], 1,
                           self.alloc['name_index'])
        add('pp_catalog', {'codec': 'catalog.v1', 'key': {'at': c['flag']}, 'ns': CATALOG, 'op': 'add', 'raw': item.hex(),
                           'fields': {'tab': c['tab'], 'after': c['after'], 'cost': c['cost'], 'flag': c['flag'],
                                      'new_flag': c['new'], 'name_text': 21, 'help_text': 1, 'message': 2,
                                      'character_name': self.alloc['name_index']},
                           'note': 'PP Catalog character item "%s" (own numbers): buying it sets the unlock flag '
                                   '%d ("You can now play as %s!"); listed right after item %d'
                                   % (self.name, c['flag'], self.name, c['after'])})
        return rows

    # ---- registry source (template = the tested test fighter's, read only; source values filled in)
    def registry(self, objentry_ids):
        reg = json.load(open(TEMPLATE[self.shared], encoding='utf-8'))
        row, ins, S, so, A = reg['row'], reg['install'], self.sname, self.so, self.alloc
        reg['package'] = self.pkg_id
        reg['placeholder'] = False
        reg['note'] = ('F7a fighter copy (notes/phase2/P2.19-fighter-copy.md; made by tools/pkg/make_copyfighter.py): a '
                       'copy of %s (owner %d, key %s) at owner %d, key %s, display name "%s". NEVER released (its files '
                       'are %s\'s, copied from the player\'s own clean disc at install time). Pictures: %s.%s Template: '
                       '%s (read only), source values from the clean disc.' % (
                           S, so, self.sk, self.owner, self.key, self.name, S,
                           'own copies at picture slot %d (engine >= 2.7.0)' % A['pic_slot'] if self.own_pictures
                           else '%s\'s vanilla pictures (install.picture_owner %d)' % (S, so),
                           ' + CPU AI row, %sPP Catalog item (P2.15 codecs).' % ('assist, ' if self.has_assist else '')
                           if self.shared else ' No CPU AI row, assist or PP Catalog item.',
                           os.path.relpath(TEMPLATE[self.shared], ROOT)))
        for d in (ins, reg):                        # the template's dated build comments (_p25, _p29, _p215)
            for k in [k for k in d if k.startswith('_p')]:
                d.pop(k)
        reg['_f7a'] = ('make_copyfighter.py: source %s (owner %d, key %s); pictures %s%s' % (
            S, so, self.sk, self.own_pictures and 'own' or 'borrowed', self.shared and '; shared tables' or ''))
        row['owner'] = [self.owner, 'F7a copy owner (make_copyfighter.py OWNERS_READY)']
        row['key'] = [self.key, 'F7a copy key (files P_%s_*)' % self.key.upper()]
        for f in ('name_index', 'record_slot', 'museum_record', 'oq_name'):
            row[f] = [A[f], 'tools/pkg/allocate.py plan --roster packages/sora-C --owner %d' % self.owner]
        if self.owner > 34 and not A.get('record_slot_live', True):   # Phase 3: no record before the package card
            row['record_slot'] = [0, 'no save record before the package card (Phase 3 P3.8; slot %d reserved)'
                                  % A['record_slot']]
            feats = row['features'][0] if isinstance(row['features'][0], list) else row['features']
            row['features'] = [[f for f in feats if f != 'RECORD_SLOT'],
                               'no RECORD_SLOT before the package card (Phase 3 P3.8)']
            for k in ('record_mark', 'record_legacy'):
                ins.pop(k, None)
        if self.own_pictures:
            ps = A['pic_slot']
            row['pic_slot'] = [ps, 'own picture copies at this slot (allocate.py pic_slot = owner + 212; engine >= 2.7.0)']
            row['pic_slot_party'] = [A['pic_slot_party'], 'pic_slot + 1 (party slots read PIC_IDX + 1)']
            ins.pop('picture_owner', None)
        else:
            ps = so - 1
            row['pic_slot'] = [ps, "%s's own vanilla pictures (install.picture_owner %d): no picture is added to any menu "
                                   "pack (PIC_IDX vanilla = owner - 1)" % (S, so)]
            row['pic_slot_party'] = [ps + 1, 'pic_slot + 1 (party slots read PIC_IDX + 1)']
            ins['picture_owner'] = [so, "reuse %s's menu pictures everywhere (P2.9 way; own pictures need engine >= "
                                        "2.7.0: make_copyfighter.py --pictures own)" % S]
        whose = 'own copies' if self.own_pictures else "%s's" % S
        row['oq_face_pic'] = [OQ_BASES['face'] + ps, 'OQ icon base 0x6434 + %d (%s)' % (ps, whose)]
        row['oq_banner'] = [OQ_BASES['face_r'] + ps, 'OQ face_r base 0x64B7 + %d (%s)' % (ps, whose)]
        row['oq_row'] = [[OQ_BASES['face_r'] + ps, OQ_BASES['face_full'] + ps, OQ_BASES['name'] + ps],
                         'OQ face_r / face / name bases + %d (%s)' % (ps, whose)]
        row['setup_frame'] = [so - 1, "%s's setup frame row (owner - 1)" % S]
        row['party_frame'] = [PARTY_FRAME, "012 newcomers' frame (same as Sora and the test fighter)"]
        ins['grwp_copy_owner'] = [so, "%s's grwp row (max CP growth)" % S]
        ins['labyrinth_icon'] = [self.lab_icon, "%s's vanilla Labyrinth icon (menu 0x08B4173C[%d] = %d): reused, no new "
                                                "picture" % (S, so, self.lab_icon)]
        ins['qb_logo'] = [self.qb_logo, "%s's vanilla series logo (clean grid row %d, logo number %d): no new logo picture"
                          % (S, so - 1, self.qb_logo)]
        ins['char_number'] = [A['char_number'], '= owner (blurb text id)']
        ins['manikin_name'] = [A['name_index'], '= name_index (default)']
        ins['start_preset'] = [self.slots['preset_dst'], ("new preset row %d = %s's start preset %d with owner %d "
                               "(allocator 214 + owner, engine >= 2.8.3)" if self.slots.get('preset_add') else
                               "Chaos's unreferenced preset %d, rewritten by the package with "
                               "%s's start preset %d and owner %d (P2.7-capacity §3 #2)") % (
                                   self.slots['preset_dst'], S, self.preset, self.owner)]
        ins['ablt_rows'] = [self.ablt_adds, "rows ADDED (%s's %d rows as 0x%02Xxx%s; rowgen ablt cap = rows + adds)" % (
            S, len(self.ablt_src), self.owner, "; a source row n = 0 replaces the clean owner-%d placeholder row 0x%04X"
            % (self.owner, self.slots['ablt_placeholder']) if self.slots['ablt_placeholder'] else '')]
        ins['unlock_flag'] = [A['flags']['unlock_flag'], 'flags list (P2.6 pool)']
        ins['seen_flag'] = [A['flags']['seen_flag'], 'flags list (3600 + owner)']
        oids = sorted(objentry_ids + (list(self.slots['assist_obj'][:len(self.assist_rows)]) if self.has_assist else []))
        ins['objentry_ids'] = [oids, 'fighter rows %s (allocate.py: free ids < 1338, Cosmos rule)%s' % (
            objentry_ids, '; assist (kind 8) rows %s (P2.15)' % list(self.slots['assist_obj'][:len(self.assist_rows)])
            if self.has_assist else '')]
        if self.shared and not self.has_assist:
            ins.pop('assist_picker', None)
        fl = [{'flag': A['flags']['unlock_flag'], 'use': 'unlock purchase', 'gate': True,
               'src': 'allocate.py plan owner %d unlock block %s%s' % (
                   self.owner, A['flags']['unlock_block'],
                   '; bought in the PP Catalog (catalog.v1 item after item 925)' if self.shared else
                   '; no PP Catalog item: set on a SAVE COPY for tests')}]
        if self.shared:
            fl.append({'flag': A['flags']['catalog_new'][0], 'use': 'catalog NEW tag of the %s item' % self.name,
                       'src': 'tools/pkg/allocate.py plan owner %d catalog_new (pool 2094-2130)' % self.owner})
        fl.append({'flag': A['flags']['seen_flag'], 'use': 'select-grid SEEN flag (3600 + owner)',
                   'src': 'spot33_newtag pattern'})
        reg['flags'] = fl
        return reg


def find_pic(N, pack, pid):
    """the pak entry pid in the scene's packs (same name with _gim_0.._gim_5, or the EN lpk) (as make_testfighter)"""
    stem = re.sub(r'_gim_\d+\.bin$', '', pack)
    cands = [pack] + ['%s_gim_%d.bin' % (stem, i) for i in range(6)]
    base = stem.split('/')[-1].replace('menu_pk_', 'menu_lpk_')
    cands += ['menu/EN/%s_gim_0.bin' % base]
    for c in cands:
        try:
            d = N.get('pkg:' + c)
        except Exception:        # noqa: BLE001  (not on the disc)
            continue
        units = dict(K.pak_split(d))
        if pid in units and units[pid]:
            return 'pkg:%s#%d' % (c, pid)
    raise SystemExit('picture %d not found near %s' % (pid, pack))


def run_allocate(args):
    """tools/pkg/allocate.py (read only; Phase 3 helper owns it) -> its --json report"""
    with tempfile.TemporaryDirectory(prefix='copyfighter-') as td:
        out = os.path.join(td, 'plan.json')
        r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'allocate.py')] + args + ['--json', out],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(out):
            raise SystemExit('allocate.py %s failed:\n%s%s' % (' '.join(args), r.stdout[-2000:], r.stderr[-2000:]))
        return json.load(open(out, encoding='utf-8'))


def check_out(a):
    out = os.path.realpath(a.out)
    if 'dumps' in out.split(os.sep):
        raise SystemExit('--out must not be under dumps/ (pkgformat.seal refuses it): %s' % out)
    if os.path.basename(out).startswith(FROZEN_PREFIXES):
        raise SystemExit('refusing: %s looks like a frozen folder name (%s*)' % (out, '*, '.join(FROZEN_PREFIXES)))
    for p in (out, out + '.tmp'):
        if os.path.lexists(p):
            raise SystemExit('%s exists (a copy is made once; pick a new folder)' % p)
    return out


def build(a):
    import pkg11
    import rowgen
    from pkghash import pkg_hash
    eng_dir = os.path.realpath(a.engine)
    if a.owner in OWNER_SLOTS and a.owner > 34:      # Phase 3 P3.4: owners 35+ with an engine >= 2.8.1
        need = P3_PRESET_ENGINE if OWNER_SLOTS[a.owner].get('preset_add') else P3_ENGINE
        if engine_version(eng_dir)[0] < need:
            raise SystemExit('owner %d needs an engine package >= %s (--engine): %s is %s' % (
                a.owner, '.'.join(map(str, need)), os.path.relpath(eng_dir, ROOT), engine_version(eng_dir)[1]))
    elif a.owner not in OWNERS_READY:
        if a.owner in PHASE3_OWNERS:
            raise SystemExit('owner %d needs the Phase 3 engine (track F6, engine 2.8.0: owner range past 34, chrp / save '
                             'stats / grid tables, assist picker room, a start-preset slot). Today only %s. Switch for '
                             'later: OWNERS_READY + OWNER_SLOTS in %s' % (a.owner, list(OWNERS_READY),
                                                                         os.path.relpath(__file__, ROOT)))
        raise SystemExit('owner %d is not a package owner (ready: %s; Phase 3: %d-%d)' % (
            a.owner, list(OWNERS_READY), PHASE3_OWNERS[0], PHASE3_OWNERS[-1]))
    if not re.fullmatch(r'[a-z]{3}[0-9]{3}', a.key):
        raise SystemExit('--key must be 3 letters + 3 digits (like tst034), got %r' % a.key)
    if a.key in [s[2] for s in SOURCES] + ['sev120', 'org800']:
        raise SystemExit('--key %s is a vanilla key' % a.key)
    out = check_out(a) if not a.dry else os.path.realpath(a.out)
    ev, evs = engine_version(eng_dir)
    if a.pictures == 'own' and ev < OWN_PICTURES_ENGINE:
        raise SystemExit('--pictures own needs engine >= %s (packages/engine is %s); use --pictures borrow' % (
            '.'.join(map(str, OWN_PICTURES_ENGINE)), evs))
    clean = os.path.realpath(a.clean)
    N = pkg11.Nodes(clean)
    D = N.disc
    R = rowgen.DiscImages(clean, need_clean=True)
    c = Copy(a, N)
    c.check_source(R)
    c.pkg_id = a.id or 'copy-%s' % re.sub(r'[^a-z0-9]+', '-', c.sname.lower()).strip('-')
    # numbers: the allocator (read only), next to Sora only (the copy takes the owner the test fighters use)
    roster = [SORA_C] + [os.path.realpath(x) for x in (a.roster or [])]
    plan = run_allocate(['plan', '--roster'] + roster + [eng_dir, '--owner', str(a.owner), '--key', a.key,
                         '--objentry', str(len(c.costumes))] + (['--catalog-new', '1'] if a.shared else []))
    if not plan.get('ok'):
        raise SystemExit('allocate.py plan refused owner %d: %s' % (a.owner, plan.get('errors')))
    c.alloc = plan['allocation']
    objentry_ids = list(c.alloc['objentry_ids'])
    print('source: %s (owner %d, key %s), %d costumes %s, %d ablt rows, start preset %d, logo %d, Labyrinth icon %d' % (
        c.sname, c.so, c.sk, len(c.costumes), [c.costumes[n] for n in sorted(c.costumes)], len(c.ablt_src), c.preset,
        c.qb_logo, c.lab_icon))
    print('copy:   owner %d key %s name "%s" id %s; allocator: unlock %d, SEEN %d, objentry %s, record slot %d, name %d, '
          'pic_slot %d' % (a.owner, a.key, c.name, c.pkg_id, c.alloc['flags']['unlock_flag'], c.alloc['flags']['seen_flag'],
                           objentry_ids, c.alloc['record_slot'], c.alloc['name_index'], c.alloc['pic_slot']))
    sora_rows = {}
    for fn in os.listdir(os.path.join(SORA_C, 'rows')):
        sora_rows[fn[:-5]] = json.load(open(os.path.join(SORA_C, 'rows', fn), encoding='utf-8'))['rows']
    rows = c.build_rows(sora_rows, objentry_ids)
    c.has_assist = False
    if a.shared:
        for t, rs in c.shared_rows().items():
            rows.setdefault(t, []).extend(rs)
    files = []
    for dst, src, table in sorted(c.files_list() + (c.assist_files_list() if c.has_assist else [])):
        if D.resolve(pkg_hash(dst)) is not None:
            raise SystemExit('%s already exists on the clean disc (key %s taken?)' % (dst, a.key))
        if D.resolve(pkg_hash(src)) is None:
            raise SystemExit('%s: source file %s is not on the clean disc' % (c.sname, src))
        b = N.file(src)
        files.append({'action': 'add', 'from': src, 'note': 'copy of the clean disc file %s, made at install time' % src,
                      'origin': 'derived', 'path': dst, 'produce': 'clean_copy', 'sha256': sha(b), 'size': len(b),
                      'table': table, 'target': 'package'})
    reg = c.registry(objentry_ids)
    print('pictures: %s' % ('%d own copies at slot %d (engine %s)' % (c.pic_count, c.alloc['pic_slot'], evs)
                            if c.own_pictures else "%s's vanilla pictures (install.picture_owner %d): no picture rows"
                            % (c.sname, c.so)))
    if a.shared:
        print('shared: CPU AI row + PP Catalog item%s' % (' + assist' if c.has_assist else ' (no assist: the source has none)'))
    for t, rs in rows.items():
        K.resolve_from(rs, N.get)
    print('files: %d clean copies (%d B, nothing shipped)' % (len(files), sum(f['size'] for f in files)))
    for t in sorted(rows):
        print('rows/%s.json: %d rows (%d copied from the clean disc)' % (
            t, len(rows[t]), sum(1 for r in rows[t] if any(k in r for k in K.FROM_FIELDS))))
    reg_out = os.path.realpath(a.registry_out or os.path.join(REGDIR, '%s.json' % a.key))
    if a.dry:
        print('--dry: nothing written (would write %s and %s)' % (os.path.relpath(out, ROOT), os.path.relpath(reg_out, ROOT)))
        return 0
    if os.path.lexists(reg_out):
        raise SystemExit('%s exists (pick another --key or --registry-out)' % reg_out)
    tmp = out + '.tmp'
    os.makedirs(os.path.join(tmp, 'rows'))
    for t, rs in rows.items():
        rs.sort(key=lambda r: (r['ns'], P.key_tuple(r['key'], ['at'])))
        with open(os.path.join(tmp, 'rows', t + '.json'), 'wb') as f:
            f.write(P.canon_bytes({'format_version': '1.1', 'table': t, 'key_fields': ['at'], 'rows': rs}))
    with open(os.path.join(tmp, 'registry.json'), 'wb') as f:
        f.write(P.canon_bytes(reg))
    oe = sorted(objentry_ids + (list(c.slots['assist_obj'][:len(c.assist_rows)]) if c.has_assist else []))
    spans, s0 = [], None
    for i, v in enumerate(oe):
        if s0 is None:
            s0 = v
        if i + 1 == len(oe) or oe[i + 1] != v + 1:
            spans.append([s0, v])
            s0 = None
    man = {
        'format': P.FORMAT, 'format_version': '1.1', 'id': c.pkg_id, 'version': a.version, 'kind': 'fighter',
        'owner': a.owner, 'key': a.key, 'display_names': {'EN': c.name}, 'distribution': 'never-publish-raw',
        'base': {'serial': 'ULUS10566', 'clean_iso_sha256': CLEAN_SHA},
        'requires': [{'id': 'engine', 'version': '>=2.8.5' if a.owner in PHASE3_OWNERS and c.alloc.get('record_slot_live')
                      else '>=%s' % '.'.join(map(str, P3_ENGINE)) if a.owner in PHASE3_OWNERS
                      else '>=2.7.0' if c.own_pictures else '>=2.5.1'}], 'layouts': ['C'],
        'registry': 'registry.json',
        'allocations': {
            'objentry_id': [{'ids': spans, 'role': 'new_rows',
                             'note': 'objentry rows added (u16 id at +0): fighter rows %s%s' % (
                                 objentry_ids, ', assist (kind 8) rows %s' % list(c.slots['assist_obj'][:len(c.assist_rows)])
                                 if c.has_assist else '')}],
            'name_index': [{'ids': [c.alloc['name_index']], 'note': 'name entry %d in the name-list groups'
                            % c.alloc['name_index']}],
            'record_slot': [{'ids': [c.alloc['record_slot']], 'note': 'save record slot %d = 57 - owner (P2.5)'
                             % c.alloc['record_slot']}],
        } if a.owner not in PHASE3_OWNERS else {    # P3.4: owners 35+ get no record before the package card (P3.8)
            k: v for k, v in [
                ('objentry_id', [{'ids': spans, 'role': 'new_rows', 'note': 'objentry rows added (u16 id at +0): '
                                  'fighter rows %s' % (objentry_ids,)}]),
                ('name_index', [{'ids': [c.alloc['name_index']], 'note': 'name entry %d in the name-list groups'
                                 % c.alloc['name_index']}])] + ([   # P3.8 (engine >= 2.8.5): the packed save record
                ('record_slot', [{'ids': [c.alloc['record_slot']], 'note': 'save record %d = the owner (packed save, '
                                  'P3.8)' % c.alloc['record_slot']}])] if c.alloc.get('record_slot_live') else [])},
        'files': files, 'rows': sorted(rows), 'patches': [], 'features': {},
        'provenance': {'clean_iso_sha256': CLEAN_SHA, 'tool': 'tools/pkg/make_copyfighter.py',
                       'tool_sha256': sha(open(os.path.abspath(__file__), 'rb').read())},
        'notes': ('F7a TEST COPY of %s (owner %d, key %s) at owner %d, key %s ("%s"). NEVER RELEASE: every %s byte is '
                  'copied from the player\'s clean disc at install time (produce clean_copy, raw_from / old_from). Not for '
                  '%s vs %s battles (same FEP / sound ids). Pictures: %s.%s notes/phase2/P2.19-fighter-copy.md' % (
                      c.sname, c.so, c.sk, a.owner, a.key, c.name, c.sname, c.sname, c.name,
                      'own copies (engine >= 2.7.0)' if c.own_pictures else 'the source\'s vanilla ones',
                      ' Shared tables: CPU AI row%s, PP Catalog item.' % (', assist' if c.has_assist else '')
                      if a.shared else '')),
    }
    with open(os.path.join(tmp, 'manifest.json'), 'wb') as f:
        f.write(P.canon_bytes(man))
    P.seal(tmp)
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'validate.py'), eng_dir, SORA_C] +
                       [os.path.realpath(x) for x in (a.roster or [])] + [tmp],
                       capture_output=True, text=True)
    print('validate: ' + (r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-400:]))
    if r.returncode != 0:
        print(r.stdout[-3000:])
        raise SystemExit('validate failed; %s left for inspection' % tmp)
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'allocate.py'), 'check', eng_dir, SORA_C] +
                       [os.path.realpath(x) for x in (a.roster or [])] + [tmp],
                       capture_output=True, text=True)
    print('allocate check: ' + (r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-400:]))
    if r.returncode != 0:
        print(r.stdout[-3000:])
        raise SystemExit('allocate.py check failed; %s left for inspection' % tmp)
    os.rename(tmp, out)
    with open(reg_out, 'wb') as f:
        f.write(P.canon_bytes(reg))
    man = json.load(open(os.path.join(out, 'manifest.json'), encoding='utf-8'))
    print('wrote %s (package_sha256 %s) and %s' % (os.path.relpath(out, ROOT), man['package_sha256'],
                                                     os.path.relpath(reg_out, ROOT)))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--from', dest='src', help='vanilla fighter: name, owner number or key (see --list)')
    ap.add_argument('--owner', type=int, help='package owner (only %s today)' % list(OWNERS_READY))
    ap.add_argument('--key', help='6-character file key, 3 letters + 3 digits (e.g. tst034)')
    ap.add_argument('--out', help='new package folder (must not exist), e.g. packages/copy-lightning')
    ap.add_argument('--pictures', choices=('borrow', 'own'), default='borrow',
                    help="borrow = show the source's vanilla pictures (any engine); own = copies at the copy's own "
                         "picture slot (engine >= 2.7.0)")
    ap.add_argument('--shared', action='store_true', help='+ CPU AI row, assist, PP Catalog item (P2.15 codecs)')
    ap.add_argument('--name', help='display name (default "Test <source>")')
    ap.add_argument('--blurb', help='select-screen blurb (default "[<name>]\\nEngine test copy of <source>.\\nNever released.")')
    ap.add_argument('--id', help='package id (default copy-<source>)')
    ap.add_argument('--version', default='0.1.0')
    ap.add_argument('--registry-out', help='registry source file (default tools/dlc/registry/<key>.json)')
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--engine', default=ENGINE, help='engine package the copy goes with (default packages/engine; owners '
                    '35+ need >= 2.8.1, e.g. packages/engine-2.8.1)')
    ap.add_argument('--roster', nargs='*', help='packages installed next to the copy besides Sora (their numbers are '
                    'taken: e.g. the owner-34 test fighter and a lower Phase 3 copy)')
    ap.add_argument('--dry', action='store_true', help='compute and check everything, write nothing')
    ap.add_argument('--list', action='store_true', help='list the vanilla fighters')
    a = ap.parse_args()
    if a.list:
        for o, name, key, pron, al in SOURCES:
            print('%2d  %-18s %s%s' % (o, name, key, '   refused: ' + REFUSED_SOURCES[o][:70] + '...' if o in REFUSED_SOURCES
                                       else ''))
        print('33  (assist-only on the clean disc; Sora\'s owner) refused')
        return 0
    for f in ('src', 'owner', 'key', 'out'):
        if getattr(a, f) is None:
            ap.error('--from, --owner, --key and --out are required')
    if a.blurb is not None:
        a.blurb = a.blurb.replace('\\n', '\n')
    sys.exit(build(a))


if __name__ == '__main__':
    sys.exit(main())
