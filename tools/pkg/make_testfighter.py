"""P2.9 (notes/phase2/P2.9-build.md): make the owner-34 TEST FIGHTER package (format 1.1, layout C) from the clean disc.

  python3 -I tools/pkg/make_testfighter.py [--clean CLEAN.iso] [--out packages/testfighter] [--replace] [--dry]
  python3 -I tools/pkg/make_testfighter.py --shared [--out packages/testfighter-2] ...   (P2.15 variant, see below)

In plain words: the test fighter is Cloud under a new name ("Test Fighter"), on the game's spare fighter number 34,
with the file key tst034. It exists only to prove that a SECOND extra fighter installs and plays next to Sora with no
new fighter-specific game code. It is NEVER released.

Nothing of Cloud is stored in the package. Every Cloud-derived byte is named by WHERE it sits on the player's own clean
disc and copied by the installer at install time, guarded by a sha256:
  files  manifest files[] with "produce": "clean_copy" + "from": the clean file (obj/P_SEV100_1P.gmo -> P_TST034_1P.gmo ...)
  rows   "raw_from" / "old_from" = {ns, off, len, sha256} (a slice of a clean table node) + "set" = [[offset, hex]] =
         the package's own bytes written over the copy (owner 34, new ids, the key strings P_TST034 / p_tst034)
The package ships only its own data: the registry source, the text "Test Fighter" (+ a blurb), ids and offsets.

What it contains (recipe: notes/phase2/P2.9-testfighter.md §4; deviations in P2.9-build.md):
  files     3 costumes (gmo / cosx / exex), the battle file p_tst034.objx (keeps Cloud's FEP / sound ids: never test
            Test Fighter against Cloud), voice list + voice bank, the menu pictures loaded by key (chara_image 1-3,
            name, encounter text, arcade ending, select / story portrait, face-in-name 2x)
  objentry  ids 1335-1337 = Cloud's 1P/2P/3P rows with owner 34, name P_TST034_nP, model p_tst034; and FIX F6:
            Cosmos's rows 1338 / 1339 costume byte 1 -> 15 (story scenes re-resolve .cosx/.exex by (owner, costume))
  eqpm      Chaos's unreferenced start preset 78 = Cloud's preset 7 with owner 34 (registry start_preset 78)
  chrp      row 34 (Cosmos's unused P_ORG800 row) = Cloud's row with owner 34 and key P_TST034
  amas chrl Cloud's entry lists as owner 34 (odir.v1), his own ability ids 0x0Dxx -> 0x22xx; acab: share Cloud's list
  ablt      Cloud's 17 rows 0x0D00-0x0D0E, 0x0D11, 0x0D12 as 0x2200.. (0x2200 replaces the clean owner-34 placeholder row;
            ability links 0x0Dxx -> 0x22xx; owner byte 34)
  texts     name entry 64 in the 9 name-list groups Sora uses, select blurb entry 34 (5 groups), OQ full name 123 (4)
  pictures  none: the registry says install.picture_owner 13, so every menu shows Cloud's own vanilla pictures
            (pic_slot 12) and the logo is Cloud's (qb_logo 6). Reason: a menu scene loads at most 270 pictures at once and
            the Quick Battle scene has only 2 free with Sora (first build added 5 copies -> crash, notes P2.9-build §2).
            Without picture_owner the tool would add copies at base + 246 (pak-fill.v1 raw_from Cloud's base + 12).
  NOT here (known limits / hand-offs): CPU AI (brai seco), assist (assist.bin), PP Catalog item (update_list_param),
  command list, battle tips, voice subtitles (all bytes.v1 tables Sora edits: no identity codec yet), Museum record,
  Records line, Characters panel, Jukebox entry, OQ face, EX Mode page, title call.
Registry source: tools/dlc/registry/testfighter.json (-> registry.json). READ ONLY on every disc; OUT is written as
OUT.tmp, sealed, validated together with packages/engine + packages/sora-C, then renamed.

--shared (P2.15, notes/phase2/P2.15-shared-tables.md): the same fighter (version 0.2.0, registry source
tools/dlc/registry/testfighter-2.json, default OUT packages/testfighter-2) PLUS the three shared-table rows that the
new identity codecs (tools/pkg/containers.py seco.v1 / assist.v1 / catalog.v1) let a second package add next to Sora:
  brai_seco  seco.v1 owner:34 = Cloud's AI matrix row (brain sets 29..36), taken from the clean disc -> the CPU uses
             Cloud's AI (his brat table is already in the copied p_tst034.objx)
  assist_bin assist.v1 owner 34 = Cloud's assist row (eqaa preset 301, his 4 records), action ids 314/321/326/328;
             + objentry kind-8 rows 1256-1258 (copies of Cloud's 995-997 as P_TST034_nP_A / p_tst034_a) and the assist
             files obj/P_TST034_{1,2,3}P_A.gmo, obj/p_tst034_a.objx, voice/EN/battle/voice_P_TST034_a_00.scd (clean_copy)
  pp_catalog catalog.v1 item 3200 in tab 0 after item 925 (Sora's; Chaos's on a disc without Sora): "Test Fighter",
             10 PP, sets the unlock flag 3200, NEW flag 2094 (allocator: tools/pkg/allocate.py plan, catalog_new)
Without --shared the output is the P2.9 package (rows and files unchanged; provenance.tool_sha256 is this file's sha).
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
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
OUT = os.path.join(ROOT, 'packages/testfighter')
REGISTRY = os.path.join(ROOT, 'tools/dlc/registry/testfighter.json')
SORA_C = os.path.join(ROOT, 'packages/sora-C')
ENGINE = os.path.join(ROOT, 'packages/engine')
OWNER, KEY, SRC_OWNER, SRC_KEY = 34, 'tst034', 13, 'sev100'
NAME = 'Test Fighter'
BLURB = '[Test Fighter]\nEngine test copy of Cloud.\nNever released.'
SYS = 'pkg:general_archive/main/main.bin!system.bin!'
OBJ = 'pkg:general_archive/main/main.bin!objentry.bin'
OBJ_IDS = {1: (0, 1335), 2: (49, 1336), 3: (552, 1337)}          # costume -> (Cloud's id, test fighter id)
PRESET_SRC, PRESET_DST = 7, 78                                 # Cloud's start preset -> Chaos's unused 78
COSMOS_IDS = (1338, 1339)                                         # P_ORG800_1P / _1P_W: F6 costume 1 -> 15
F6_COSTUME = 15
ABLT_SRC = list(range(0x0D00, 0x0D0F)) + [0x0D11, 0x0D12]        # Cloud's 17 ability rows
PIC_OLD, PIC_NEW, PIC_CLOUD = 245, 246, 12                        # Sora's / the test fighter's / Cloud's picture slot
SHARED = dict(out=os.path.join(ROOT, 'packages/testfighter-2'), registry=os.path.join(ROOT, 'tools/dlc/registry/testfighter-2.json'),
              version='0.2.0')
ASSIST_OBJ = {1: (995, 1256), 2: (996, 1257), 3: (997, 1258)}   # P2.15: Cloud's kind-8 (assist) rows -> owner 34 ids
CATALOG_ITEM = dict(flag=3200, new=2094, cost=10, after=925, tab=0)  # P2.15 PP Catalog item (allocate.py plan owner 34)
BRAI = 'pkg:battle_non_residing.bin!brai.0'
ASSIST = 'pkg:general_archive/main/main.bin!assist.bin'
CATALOG = 'pkg:update_list_param.bin'
LOGO_SIZE = 9500                                                  # series-logo GIMs (not copied: qb_logo = Cloud's 6)
PIC_SKIP_PACKS = ('menu_pk_exmode', 'menu_lpk_exmode', 'menu_pk_network', 'menu_pk_collection', 'menu_pk_dungeon')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def files_list():
    """(test fighter path, Cloud path, owner_tables table)"""
    K_, k_ = KEY.upper(), KEY
    S_, s_ = SRC_KEY.upper(), SRC_KEY
    out = []
    for n in (1, 2, 3):
        for ext in ('gmo', 'cosx', 'exex'):
            out.append(('obj/P_%s_%dP.%s' % (K_, n, ext), 'obj/P_%s_%dP.%s' % (S_, n, ext), 'fighter_files'))
        out.append(('menu/JP/battle/chara_image/P_%s_%dP.gim' % (K_, n), 'menu/JP/battle/chara_image/P_%s_%dP.gim' % (S_, n),
                    'fighter_files'))
    out.append(('obj/p_%s.objx' % k_, 'obj/p_%s.objx' % s_, 'own_battle_file'))
    out.append(('voice/EN/voice_load_P_%s.bin' % K_, 'voice/EN/voice_load_P_%s.bin' % S_, 'fighter_files'))
    out.append(('voice/EN/battle/voice_P_%s_00.scd' % K_, 'voice/EN/battle/voice_P_%s_00.scd' % S_, 'fighter_files'))
    for pat in ('menu/EN/common/chara_name/p_%s_name.gim', 'menu/EN/battle/encount/encount_text_tim2/encount_%s.gim',
                'menu/JP/arcademode/arcade_last_chara_tim2/arcade_last_%s.gim', 'menu/JP/character_select/chara2/p_%s_1p.gim',
                'menu/JP/story_mode/chara2/p_%s_1p.gim', 'menu/JP/common/chara_face_in_name/p_%s_face_in_name.gim',
                'menu/JP/common/chara_face_in_name_r/p_%s_face_in_name_r.gim'):
        out.append((pat % k_, pat % s_, 'fighter_files'))
    return sorted(out)


def assist_files_list():
    """P2.15 --shared: Cloud's assist files under the test fighter's key (copied from the clean disc at install time)"""
    K_, S_ = KEY.upper(), SRC_KEY.upper()
    out = [('obj/P_%s_%dP_A.gmo' % (K_, n), 'obj/P_%s_%dP_A.gmo' % (S_, n), 'fighter_files') for n in (1, 2, 3)]
    out.append(('obj/p_%s_a.objx' % KEY, 'obj/p_%s_a.objx' % SRC_KEY, 'fighter_files'))
    out.append(('voice/EN/battle/voice_P_%s_a_00.scd' % K_, 'voice/EN/battle/voice_P_%s_a_00.scd' % S_, 'fighter_files'))
    return sorted(out)


def shared_rows(N):
    """P2.15 --shared: the rows for the three shared tables (seco.v1 / assist.v1 / catalog.v1) + the kind-8 objentry
    rows of the assist. Cloud-derived bytes are raw_from slices of the clean disc; own bytes are numbers only."""
    rows = {}

    def add(t, r):
        rows.setdefault(t, []).append(r)
    # --- CPU AI: owner 34 -> Cloud's row of the seco owner x brain-x matrix (0x1a8 owners / 0x1c0 matrix)
    d = N.get(BRAI)
    head, T = K.seco_decode(d)
    off, tabs = 8, {}
    for f, sz in K.SECO_FIELDS:
        tabs[f] = off
        off += sz if f == 'raw' else 4 + T[f][1] * sz
    ncol = T[0x1b4][1]
    owners = list(struct.unpack('<%dh' % T[0x1a8][1], T[0x1a8][2]))
    assert OWNER not in owners
    i = owners.index(SRC_OWNER)
    f, b = frm(N, BRAI, tabs[0x1c0] + 4 + i * 2 * ncol, 2 * ncol)
    add('brai_seco', {'codec': 'seco.v1', 'key': {'at': 'owner:%d' % OWNER}, 'ns': BRAI, 'op': 'add', 'raw_from': f,
                      'fields': {'owner': OWNER, 'brain_sets_like': SRC_OWNER},
                      'note': "Cloud's AI row (owner 13: battle styles 0..7 -> brain sets %s), from the clean disc"
                              % list(struct.unpack('<8h', b[:16]))})
    # --- assist: Cloud's assist.bin row as owner 34 (+ his 4 action ids), objentry kind-8 rows, files (assist_files_list)
    d = N.get(ASSIST)
    ver, rws, acts, tail = K.assist_decode(d)
    own = [struct.unpack_from('<I', r)[0] for r in rws]
    assert OWNER not in own
    i = own.index(SRC_OWNER)
    f, b = frm(N, ASSIST, 8 + K.ASSIST_ROW * i, K.ASSIST_ROW)
    ids = [acts[s + j] for s, c in K.assist_records(b) for j in range(c)]
    add('assist_bin', {'codec': 'assist.v1', 'key': {'at': OWNER}, 'ns': ASSIST, 'op': 'add', 'raw_from': f,
                       'set': [[0, struct.pack('<I', OWNER).hex()]],
                       'fields': {'actions': ids, 'eqaa_preset': struct.unpack_from('<H', b, 4)[0]},
                       'note': "Cloud's assist row (owner 13; eqaa preset %d), from the clean disc; the record start "
                               "indexes are derived by assist.v1" % struct.unpack_from('<H', b, 4)[0]})
    h, rws, rs = grid_rows(N, OBJ)
    oids = [struct.unpack_from('<h', r, 0)[0] for r in rws]
    for cos, (src_id, new_id) in sorted(ASSIST_OBJ.items()):
        i = oids.index(src_id)
        f, b = frm(N, OBJ, h + i * rs, rs)
        assert b[6] == SRC_OWNER and b[7] == cos and b[8] == 8, (src_id, b[:10].hex())
        assert b[0x24:0x34].split(b'\0')[0] == ('P_%s_%dP_A' % (SRC_KEY.upper(), cos)).encode()
        assert new_id not in oids
        name, model = 'P_%s_%dP_A' % (KEY.upper(), cos), 'p_%s_a' % KEY
        add('objentry', {'codec': 'grid-id.v1', 'key': {'at': new_id}, 'ns': OBJ, 'op': 'add', 'raw_from': f,
                         'set': [[0, struct.pack('<h', new_id).hex()], [6, '%02x' % OWNER], [0x24, fixed(name, 16)],
                                 [0x34, fixed(model, 16)]],
                         'fields': {'id': new_id, 'name': name, 'model': model, 'owner': OWNER, 'costume': cos, 'kind': 8},
                         'note': "copy of Cloud's assist (kind 8) objentry id %d (clean disc)" % src_id})
    # --- PP Catalog: "Test Fighter" (name 21 = "%s" + the character name 64), unlock flag 3200, NEW flag 2094
    c = CATALOG_ITEM
    item = struct.pack('<I12h', c['cost'], 21, 1, 90, -1, -1, c['flag'], c['new'], 2, 1, 64, 1, 64)
    add('pp_catalog', {'codec': 'catalog.v1', 'key': {'at': c['flag']}, 'ns': CATALOG, 'op': 'add', 'raw': item.hex(),
                       'fields': {'tab': c['tab'], 'after': c['after'], 'cost': c['cost'], 'flag': c['flag'],
                                  'new_flag': c['new'], 'name_text': 21, 'help_text': 1, 'message': 2,
                                  'character_name': 64},
                       'note': 'PP Catalog character item "Test Fighter" (own numbers): buying it sets the unlock flag '
                               '%d ("You can now play as Test Fighter!"); listed right after item %d' % (c['flag'], c['after'])})
    return rows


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


def build_rows(N, sora_rows, own_pictures=False):
    rows = {}

    def add(t, r):
        rows.setdefault(t, []).append(r)
    # --- objentry: 3 own rows (copies of Cloud's) + F6 on Cosmos's 2 rows
    h, rws, rs = grid_rows(N, OBJ)
    ids = [struct.unpack_from('<h', r, 0)[0] for r in rws]
    for cos, (src_id, new_id) in sorted(OBJ_IDS.items()):
        i = ids.index(src_id)
        f, b = frm(N, OBJ, h + i * rs, rs)
        assert b[6] == SRC_OWNER and b[7] == cos and b[0x24:0x34].split(b'\0')[0] == ('P_%s_%dP' % (SRC_KEY.upper(), cos)).encode()
        assert new_id not in ids
        name, model = 'P_%s_%dP' % (KEY.upper(), cos), 'p_%s' % KEY
        add('objentry', {'codec': 'grid-id.v1', 'key': {'at': new_id}, 'ns': OBJ, 'op': 'add', 'raw_from': f,
                         'set': [[0, struct.pack('<h', new_id).hex()], [6, '%02x' % OWNER], [0x24, fixed(name, 16)],
                                 [0x34, fixed(model, 16)]],
                         'fields': {'id': new_id, 'name': name, 'model': model, 'owner': OWNER, 'costume': cos},
                         'note': "copy of Cloud's objentry id %d (taken from the clean disc at install time)" % src_id})
    for cid in COSMOS_IDS:
        i = ids.index(cid)
        assert rws[i][6] == OWNER and rws[i][7] == 1 and rws[i][0x24:0x2F] == b'P_ORG800_1P'
        add('objentry', {'codec': 'grid-id.v1', 'key': {'at': cid}, 'ns': OBJ, 'op': 'patch', 'offset': 7, 'old': '01',
                         'new': '%02x' % F6_COSTUME, 'fields': {'id': cid, 'costume': F6_COSTUME},
                         'note': 'fix F6 (notes/phase2/P2.9-testfighter.md §3): Cosmos\'s event-only row moves to the '
                                 'unused costume 15, so the (owner 34, costume 1) companion-file lookup finds only the '
                                 'test fighter and Cosmos keeps his own .cosx / .exex'})
    # --- chrp row 34 (index 33 = owner - 1; today Cosmos's P_ORG800 row, unused by the vanilla game)
    ns = SYS + 'chrp'
    h, rws, rs = grid_rows(N, ns)
    src, dst = SRC_OWNER - 1, OWNER - 1
    f, b = frm(N, ns, h + src * rs, rs)
    fo, bo = frm(N, ns, h + dst * rs, rs)
    ko = b.find(b'P_' + SRC_KEY.upper().encode())
    assert b[0] == SRC_OWNER and ko == 0x74 and bo[0] == OWNER and bo[0x74:0x7C] == b'P_ORG800'
    add('chrp', {'key': {'at': dst}, 'ns': ns, 'op': 'replace', 'raw_from': f, 'old_from': fo,
                 'set': [[0, '%02x' % OWNER], [0x74, ('P_' + KEY.upper()).encode().hex()]],
                 'note': "Cloud's chrp row with owner 34 and key P_TST034 over Cosmos's unused row (both from the clean disc)"})
    # --- amas / chrl: Cloud's entry lists as owner 34
    for t in ('amas', 'chrl'):
        ns = SYS + t
        o = K.odir_decode(N.get(ns))
        r = [x for x in o['rows'] if x[0] == SRC_OWNER][0]
        assert OWNER not in [x[0] for x in o['rows']]
        f, lst = frm(N, ns, r[2], 8 * r[1])
        # the lists name Cloud's OWN ability ids (0x0Dxx, the high byte = owner): point them at the copies (0x22xx).
        # amas entry = u16 ability, u16 1, u16 prerequisite, u16 -1; chrl entry = u8 level, u8 flags, 3 x u16 ability.
        # (P2.9 runtime finding: without this the test fighter's fresh record learned nothing.)
        cols = (0, 4) if t == 'amas' else (2, 4, 6)
        st = []
        for e in range(0, len(lst), 8):
            for c in cols:
                v = struct.unpack_from('<H', lst, e + c)[0]
                if v != 0xFFFF and v >> 8 == SRC_OWNER:
                    assert (v & 0xFF) in {x & 0xFF for x in ABLT_SRC}, (t, hex(v))
                    st.append([e + c, struct.pack('<H', (OWNER << 8) | (v & 0xFF)).hex()])
        add(t, {'codec': 'odir.v1', 'fields': {'entries': r[1]}, 'key': {'at': OWNER}, 'ns': ns, 'op': 'add', 'raw_from': f,
                'set': st, 'note': "Cloud's %s list (owner 13), copied from the clean disc; his ability ids 0x0Dxx -> 0x22xx"
                % t})
    # --- start preset: P2.7 §3 #2 recipe: rewrite Chaos's unreferenced preset 78 in place with Cloud's preset 7, owner
    # byte 34 (a preset names abilities as owner << 8 | index, so Cloud's own preset would give his 0x0Dxx ids)
    ns = SYS + 'eqpm'
    h, rws, rs = grid_rows(N, ns)
    pid = [struct.unpack_from('<H', r, 0)[0] for r in rws]
    f, b = frm(N, ns, h + pid.index(PRESET_SRC) * rs, rs)
    fo, bo = frm(N, ns, h + pid.index(PRESET_DST) * rs, rs)
    assert b[2] == SRC_OWNER and bo[2] == 23, (b[:4].hex(), bo[:4].hex())
    add('eqpm_presets', {'codec': 'grid-id.v1', 'key': {'at': PRESET_DST}, 'ns': ns, 'op': 'replace', 'raw_from': f,
                         'old_from': fo, 'set': [[0, struct.pack('<H', PRESET_DST).hex()], [2, '%02x' % OWNER]],
                         'fields': {'id': PRESET_DST, 'owner': OWNER, 'from_id': PRESET_SRC},
                         'note': "Cloud's start preset 7 over Chaos's unreferenced preset 78 (P2.7-capacity §3 #2)"})
    add('acab', {'codec': 'acab.v1', 'fields': {'share': SRC_OWNER}, 'key': {'at': OWNER}, 'ns': SYS + 'acab', 'op': 'add',
                 'raw': '', 'note': "shares Cloud's list (like Sora)"})
    # --- ablt: Cloud's 17 rows as 0x22xx
    ns = SYS + 'ablt'
    h, rws, rs = grid_rows(N, ns)
    aid = [struct.unpack_from('<H', r, 0)[0] for r in rws]
    for sid in ABLT_SRC:
        i = aid.index(sid)
        f, b = frm(N, ns, h + i * rs, rs)
        assert b[27] == SRC_OWNER
        nid = (OWNER << 8) | (sid & 0xFF)
        st = [[0, struct.pack('<H', nid).hex()], [27, '%02x' % OWNER]]
        for lo in (6, 8, 10):                       # ability links to Cloud's own rows -> the copies
            v = struct.unpack_from('<H', b, lo)[0]
            if v != 0xFFFF and v >> 8 == SRC_OWNER:
                st.append([lo, struct.pack('<H', (OWNER << 8) | (v & 0xFF)).hex()])
        row = {'codec': 'grid-id.v1', 'fields': {'id': nid, 'owner': OWNER, 'action': struct.unpack_from('<H', b, 12)[0],
                                                 'from_id': sid},
               'key': {'at': nid}, 'ns': ns, 'raw_from': f, 'set': st,
               'note': "copy of Cloud's ability row 0x%04X (clean disc)" % sid}
        if nid in aid:                              # the clean owner-34 placeholder row 0x2200
            fo, _ = frm(N, ns, h + aid.index(nid) * rs, rs)
            row.update(op='replace', old_from=fo)
        else:
            row['op'] = 'add'
        add('ablt_rows', row)
    # --- texts (own words): name 64, blurb 34, OQ full name 123 in the groups Sora uses
    for t, at, txt in (('char_name_lists', 64, NAME), ('char_blurbs', OWNER, BLURB), ('oq_full_names', 123, NAME)):
        for r in sora_rows[t]:
            if r.get('codec') != 'text.v1' or r['op'] != 'add':
                continue
            add(t, {'codec': 'text.v1', 'key': {'at': at}, 'ns': r['ns'], 'op': 'add', 'raw': utf16z(txt), 'text': txt})
    # --- pictures: only without install.picture_owner (the registry default since the P2.9 finding: a menu scene loads
    # at most 270 pictures and Quick Battle has 2 left with Sora). Kept for a fighter that brings its own pictures:
    # Sora's base + 245 adds -> base + 246 copies of Cloud's base + 12.
    for t in (('menu_scene_packs', 'qb_pictures') if own_pictures else ()):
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
            tpl, new = k - PIC_OLD + PIC_CLOUD, k - PIC_OLD + PIC_NEW
            src_ns = find_pic(N, pack, tpl)
            data = N.get(src_ns)
            if len(data) != size:
                raise SystemExit('%s: Cloud picture %d is %d B, Sora\'s %d is %d B (template rule broken)' % (
                    pack, tpl, len(data), k, size))
            f, _ = frm(N, src_ns, 0, len(data))
            add(t, {'codec': 'pak-fill.v1', 'key': {'at': new}, 'ns': r['ns'], 'op': 'add', 'raw_from': f,
                    'note': 'copy of Cloud\'s picture %d (%s)' % (tpl, src_ns[4:])})
    return rows


def find_pic(N, pack, pid):
    """the pak entry pid in the scene's packs (same name with _gim_0.._gim_5, or the EN lpk)"""
    import re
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


def build(a):
    import pkg11
    out = os.path.realpath(a.out)
    if os.path.commonpath([out, os.path.join(ROOT, 'packages')]) != os.path.join(ROOT, 'packages'):
        raise SystemExit('--out must be a folder under packages/')
    if os.path.basename(out).startswith(('sora', 'engine')):
        raise SystemExit('refusing: %s is not a test-fighter folder' % out)
    if os.path.lexists(out) and not a.replace:
        raise SystemExit('%s exists (--replace rebuilds it)' % out)
    N = pkg11.Nodes(os.path.realpath(a.clean))
    D = N.disc
    from pkghash import pkg_hash
    files = []
    for dst, src, table in sorted(files_list() + (assist_files_list() if a.shared else [])):
        if D.resolve(pkg_hash(dst)) is not None:
            raise SystemExit('%s already exists on the clean disc' % dst)
        b = N.file(src)
        files.append({'action': 'add', 'from': src, 'note': 'copy of the clean disc file %s, made at install time' % src,
                      'origin': 'derived', 'path': dst, 'produce': 'clean_copy', 'sha256': sha(b), 'size': len(b),
                      'table': table, 'target': 'package'})
    sora_rows = {}
    for fn in os.listdir(os.path.join(SORA_C, 'rows')):
        sora_rows[fn[:-5]] = json.load(open(os.path.join(SORA_C, 'rows', fn), encoding='utf-8'))['rows']
    reg = json.load(open(a.registry, encoding='utf-8'))
    po = reg.get('install', {}).get('picture_owner')
    po = po[0] if isinstance(po, list) else po
    rows = build_rows(N, sora_rows, own_pictures=not po)
    if a.shared:                                    # P2.15: CPU AI row, assist, PP Catalog item
        for t, rs in shared_rows(N).items():
            rows.setdefault(t, []).extend(rs)
    print('pictures: %s' % ('Cloud\'s vanilla pictures (install.picture_owner %s): no picture rows' % po if po else
                            'copies at base + 246'))
    # every raw_from / old_from resolves on this disc and every row applies (the codecs check it again at install)
    for t, rs in rows.items():
        K.resolve_from(rs, N.get)
    print('files: %d clean copies (%d B, nothing shipped)' % (len(files), sum(f['size'] for f in files)))
    for t in sorted(rows):
        print('rows/%s.json: %d rows (%d copied from the clean disc)' % (
            t, len(rows[t]), sum(1 for r in rows[t] if any(k in r for k in K.FROM_FIELDS))))
    if a.dry:
        print('--dry: nothing written')
        return 0
    tmp = out + '.tmp'
    if os.path.lexists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(os.path.join(tmp, 'rows'))
    for t, rs in rows.items():
        rs.sort(key=lambda r: (r['ns'], P.key_tuple(r['key'], ['at'])))
        with open(os.path.join(tmp, 'rows', t + '.json'), 'wb') as f:
            f.write(P.canon_bytes({'format_version': '1.1', 'table': t, 'key_fields': ['at'], 'rows': rs}))
    with open(os.path.join(tmp, 'registry.json'), 'wb') as f:
        f.write(P.canon_bytes(reg))
    man = {
        'format': P.FORMAT, 'format_version': '1.1', 'id': 'testfighter', 'version': a.version, 'kind': 'fighter',
        'owner': OWNER, 'key': KEY, 'display_names': {'EN': NAME}, 'distribution': 'never-publish-raw',
        'base': {'serial': 'ULUS10566', 'clean_iso_sha256': 'df94177d3e194e82800a574b50b61ee3c7be6caa877c8e82242a41af75d1ab6e'},
        'requires': [{'id': 'engine', 'version': '>=2.5.1'}], 'layouts': ['C'], 'registry': 'registry.json',
        'allocations': {
            'objentry_id': [{'ids': [[1335, 1337]], 'note': 'objentry rows added (u16 id at +0)', 'role': 'new_rows'}]
            if not a.shared else [{'ids': [[1256, 1258], [1335, 1337]], 'role': 'new_rows',
                                   'note': 'objentry rows added (u16 id at +0): 1256-1258 the assist (kind 8) rows (P2.15), '
                                           '1335-1337 the fighter rows'}],
            'name_index': [{'ids': [64], 'note': 'name entry 64 in the name-list groups'}],
            'record_slot': [{'ids': [23], 'note': 'save record slot 23 = 57 - owner (P2.5)'}],
        },
        'files': files, 'rows': sorted(rows), 'patches': [], 'features': {},
        'provenance': {'clean_iso_sha256': 'df94177d3e194e82800a574b50b61ee3c7be6caa877c8e82242a41af75d1ab6e',
                       'tool': 'tools/pkg/make_testfighter.py',
                       'tool_sha256': sha(open(os.path.abspath(__file__), 'rb').read())},
        'notes': ('P2.9 owner-34 TEST FIGHTER (Cloud copy, key tst034). NEVER RELEASE: every Cloud byte is copied from the '
                  'player\'s clean disc at install time (produce clean_copy, raw_from / old_from). Not for Cloud vs Test '
                  'Fighter battles (same FEP / sound ids). notes/phase2/P2.9-build.md') + (
                      ' P2.15 variant (--shared): + Cloud\'s CPU AI row (seco.v1), assist (assist.v1 + kind-8 objentry rows '
                      '+ assist files), PP Catalog item flag 3200 (catalog.v1). notes/phase2/P2.15-shared-tables.md'
                      if a.shared else ''),
    }
    with open(os.path.join(tmp, 'manifest.json'), 'wb') as f:
        f.write(P.canon_bytes(man))
    P.seal(tmp)
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'validate.py'), ENGINE, SORA_C, tmp],
                       capture_output=True, text=True)
    print(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-400:])
    if r.returncode != 0:
        print(r.stdout[-3000:])
        raise SystemExit('validate failed; %s left for inspection' % tmp)
    if os.path.lexists(out):
        shutil.rmtree(out)
    os.rename(tmp, out)
    man = json.load(open(os.path.join(out, 'manifest.json'), encoding='utf-8'))
    print('wrote %s, package_sha256 %s' % (os.path.relpath(out, ROOT), man['package_sha256']))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--out')
    ap.add_argument('--replace', action='store_true')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--shared', action='store_true', help='P2.15 variant: + CPU AI row, assist, PP Catalog item '
                    '(version %s, registry %s, default out %s)' % (SHARED['version'], os.path.relpath(SHARED['registry'], ROOT),
                                                                   os.path.relpath(SHARED['out'], ROOT)))
    a = ap.parse_args()
    a.out = a.out or (SHARED['out'] if a.shared else OUT)
    a.registry = SHARED['registry'] if a.shared else REGISTRY
    a.version = SHARED['version'] if a.shared else '0.1.0'
    sys.exit(build(a))


if __name__ == '__main__':
    main()
