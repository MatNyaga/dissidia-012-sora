"""P2.2: registry builder + validator for EXTRA.REG v1 (docs/ENGINE.md "Registry + stubs v2 (DRAFT, P2.1)").

Input: one registry-source JSON per package (tools/dlc/registry/<pkg>.json; every value is [value, source]).
Output: EXTRA.REG bytes exactly per the P2.1 layout (64-B rows, item-owner / item-fx / flag-map / aux / strings
sections, 32-bit sum). Static tool: reads JSON, tools/dlc/flag_map.json (P2.6) and, with --disc, an ISO READ-ONLY
(text/picture packs via comb_patch; a layout-A/R disc such as test352, not layout B). Writes only -o OUT.

  python3 -I tools/dlc/registry.py build SRC.json [SRC2.json ...] -o OUT [--disc ISO] [--engine ...] [--dry]
  python3 -I tools/dlc/registry.py validate SRC.json [...] [--disc ISO] [--engine N.N.N|ENGINE_PKG]
        (build / validate: --engine = the engine package the roster goes with, default packages/engine; owners
         35..45 need its Phase 3 features, P3.2 notes/phase3/P3.2-owner-range.md)
  python3 -I tools/dlc/registry.py decode EXTRA.REG [-o OUT.json]
  python3 -I tools/dlc/registry.py selftest [--disc ISO]     (round trip + tools/dlc/registry/tests/cases.json)
  python3 -I tools/dlc/registry.py --help                    (this text)
Exit code 1 when a check fails (errors); warnings never fail; 2 = bad command line.
"""
import copy
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
SCRIPTS = os.path.join(ROOT, 'tools', 'scripts')
REGDIR = os.path.join(HERE, 'registry')
FLAG_MAP = os.path.join(HERE, 'flag_map.json')
ID_SPACES = os.path.join(HERE, 'id_spaces.json')

VERSION = 1
HEADER = 0x40
ROW = 64
MAX_ROWS = 31                                  # owners 33..63 (64-bit music mask ceiling)
# 2026-10-21 (P2.4 step 4): files now carry the start-owned bit (bit 7 of the item_owner byte) and the aux EXPAGE /
# SCALE records; an older module (2.3.x and below) would read 0x80 | owner as a foreign owner and lose every item
# effect, so a file built from here on asks for engine 2.4.0 (older modules refuse it: reg_state -7, vanilla).
MIN_ENGINE = 0x00020400
# 2026-10-21 (P2.3 flag gate, notes/phase2/P2.3-flags.md): the gate flags are a LIST OF FLAG RANGES now (header +0x20
# u32 franges_off, +0x24 u16 frange_count, +0x26 u16 0; entries u32 lo | count << 16, sorted, non-overlapping, at most
# FRANGE_MAX) instead of one bitmap over [flag_lo, flag_lo + flag_bits): Sora + test34 used to need a 2,313-bit map
# (888..3200). EXTRA.PRX 2.5.0 publishes the list (XSTB REG block FLAG_PTR / FLAG_N) for the EBOOT helper FLAGPKG
# (Jukebox gates). An older module would read +0x24 as a bitmap range, so files ask for engine 2.5.0.
MIN_ENGINE = 0x00020500
FRANGE_MAX = 16                                # module table size
MAGIC = b'XREG'
FEATURES = {'EX_RUN': 1, 'REFLECT_GUARD': 2, 'EX_BURST_SOUND_SKIP': 3, 'ITEM_OWNER': 4, 'ITEM_EFFECTS': 5,
            'ITEM_SCALING': 6, 'BURST_MODULE': 7, 'PKG_FLAGS': 8, 'RECORD_SLOT': 9, 'OQ_FACE': 10}
FEAT_MASK = sum(1 << (i - 1) for i in FEATURES.values())
BEHAVIOUR = {'REFLECT_GUARD', 'ITEM_EFFECTS', 'ITEM_SCALING', 'BURST_MODULE', 'EX_BURST_SOUND_SKIP'}
EFFECTS = {'EX_HIT_GAIN': 1, 'EX_GUARD_GAIN': 2, 'REFLECT_POWER': 3, 'EX_DRAIN': 4}
BURST_CHRP, BURST_MODULE0 = 0xFF, 0x80
OWNER_TABLES = os.path.join(HERE, 'owner_tables.json')


def _owner_tables_ceiling():
    """2026-10-22 (P2.7 #18): the item id ceiling has ONE source, owner_tables.json item_rows.ceiling (loader +
    save-inventory limit, ids 0..ceiling-1). The module's ITEM_CEIL is generated from the same field
    (tools/pkg/engine/gen_limits.py -> tools/pkg/engine/extra/engine_limits.h)."""
    with open(OWNER_TABLES, encoding='utf-8') as f:
        t = [x for x in json.load(f)['tables'] if x['id'] == 'item_rows']
    if len(t) != 1 or not isinstance(t[0].get('ceiling'), int):
        raise SystemExit('owner_tables.json item_rows.ceiling missing (P2.7 one-source item ceiling)')
    return t[0]['ceiling']


ITEM_CEILING = _owner_tables_ceiling()         # 683 = ids 0..682
OWNER_LAST = 34                                # last package owner of the Phase 2 engine: save stats blocks, chrp rows,
#                                                Opponent Info rows, grid owner bounds and the name-key tables end at 34
# 2026-10-23 (Phase 3 P3.2, notes/phase3/P3.2-owner-range.md; Mat M1 2026-10-22): package owners 33..OWNER_MAX = 45
# (13 package fighters incl. Sora; the unlock-flag pool 3200-3295 ends at owner 45), engine tables for OWNER_TABLE = 64
# owners (0..63 = the 64-bit music mask / EXTRA.REG ceiling). An owner 35..45 needs the Phase 3 engine features of
# PHASE3; an engine package that has them is listed in ENGINE_PHASE3 (feature -> first engine package version). Until
# then registry.py refuses such an owner and names the Phase 3 task that removes each blocker ("[Phase 3 P3.x]").
OWNER_MAX = 45
OWNER_TABLE = 64
# 2026-10-23 (Mat, Q-P38-1 (a), notes/phase3/P3.8-save-v2.md §3): the FINAL ceiling is owner 61 (Sora + 28 new fighters):
# the packed save keeps every statistic (2,460 B per owner) and 8 friend cards always stay; owners 62 / 63 are refused
# for good (the tables stay sized for 64). OWNER_MAX is the build target (45) and may rise up to OWNER_CEILING later.
OWNER_CEILING = 61
# P3.8 packed save R2 (Mat Q-P38-1 (a), notes/phase3/P3.8-save-v2.md): friend-card list = save base + 0x1FECC, cards of
# 0x10A8 B; package owners 33 / 34 keep their record in card 57 - owner (+0x10C). Owners 35 / 36: record in the free
# tail of card 24 / 23 (+0x884); their statistics block (548 B: S1 200, S2 48, S3 words 12, S3 blocks 288) at
# P - 548 * (owner - 34), P = card 23's start. Owners 37..61: one 2,460-B block each (record 1,912 + statistics 548)
# at P - 1,096 - 2,460 * (owner - 36). record_slot (registry row) = 57 - owner for 33 / 34 and = owner for 35+ (an
# identity); the friend-card cap = the card holding the lowest byte of the highest record owner (r2_card).
R2_LIST, R2_CARD, R2_REC, R2_STATS, R2_BLOCK = 0x1FECC, 0x10A8, 0x778, 548, 0x778 + 548
R2_P = R2_LIST + R2_CARD * 23


def r2_rec(o):
    """save-base offset of owner o's record (33..61)"""
    if o <= 34:
        return R2_LIST + R2_CARD * (57 - o) + 0x10C
    if o <= 36:
        return R2_P + R2_CARD * (36 - o) + 0x884
    return R2_P - 2 * R2_STATS - R2_BLOCK * (o - 36)


def r2_stats(o):
    """save-base offset of owner o's packed statistics block (35..61)"""
    return R2_P - R2_STATS * (o - 34) if o <= 36 else r2_rec(o) + R2_REC


def r2_card(o):
    """the friend-card index holding the lowest byte owner o's save data uses (33..61)"""
    low = r2_rec(o) if o <= 34 else min(r2_rec(o), r2_stats(o))
    return (low - R2_LIST) // R2_CARD


def record_slot_rule(o):
    return 57 - o if o <= OWNER_LAST else o
PHASE3_FIRST = OWNER_LAST + 1                  # 35
# (feature, task, error = unsafe without it / False = a known limit (warning), what owner >= 35 runs into)
PHASE3 = (
    ('tables64', 'P3.3', True, 'the per-owner tables end at owner 34 / 35 (scenario names, start preset, voice / menu / '
                               'battle name keys, Opponent Info names, Labyrinth face, Original Quest tables, the '
                               'engine OXT and SRC1 tables); slot 35 of several is other live data'),
    ('full_list', 'P3.4', True, 'the unlock table has no row after owner 34 and every "who is unlocked" list holds 35 '
                                'entries'),
    ('grid_page', 'P3.5', True, 'the grid scenes refuse owners >= 35 ("< 35" owner bounds) and page 1 has no free cell '
                                '(Mat M3: owners >= 35 go on grid page 2)'),
    ('save_v2', 'P3.8', True, 'the save statistics end at owner 34 (row 35 = the totals row, "vs" row 35 = the stage '
                              'block): a battle as / against this owner would corrupt them; its record and statistics '
                              'go into its package card (Mat M5)'),
    ('panel_page', 'P3.6', False, 'not shown in the Characters panel (Mat M6: panel page 2)'),
    ('menu_lists', 'P3.7', False, 'not listed in Records and the Jukebox voice list (the EX Mode page and the assist '
                                   'picker list are in engine 2.8.3; Records after the save work P3.8)'),
)
PHASE3_ALL = frozenset(f for f, *_ in PHASE3)
ENGINE_PHASE3 = {'tables64': '2.8.0', 'full_list': '2.8.2', 'grid_page': '2.8.2', 'panel_page': '2.8.3', 'save_v2': '2.8.5',
                 'menu_lists': '2.8.6'}
# feature -> first engine package version with it (Phase 3 tasks add): tables64 = P3.3 (packages/engine-2.8.0,
# notes/phase3/P3.3-tables64.md); full_list + grid_page = P3.4 + P3.5 (packages/engine-2.8.2: the unlock table moved in
# 2.8.1, the grid pages' full list and page 2 in 2.8.2; notes/phase3/P3.4-unlock-list.md, P3.5-grid-page2.md);
# panel_page = P3.6 (packages/engine-2.8.3, notes/phase3/P3.6-panel-page.md)
# save_v2 = P3.8 (packages/engine-2.8.5, notes/phase3/P3.8-save-v2.md: the packed save, Mat Q-P38-1 (a)); menu_lists =
# P3.7 Records + Jukebox voice array for 64 (packages/engine-2.8.6, notes/phase3/P3.7-menu-lists.md §3 / §4)
DEFAULT_ENGINE = os.path.join(ROOT, 'packages', 'engine')   # the default engine package (its manifest version)
GRID_PAGE_CELLS = 34                           # cells per grid page (rows 6 / 10 / 10 / 8)
GRID_PAGE2_SPECIALS = 4                        # page 2: "?" random + empty / delete + Chaos + Feral Chaos (Mat M3 / M4)
GRID_APPEND_ROWS = 1                           # QB / select grid: 34 cells per page = 33 rows + 1 appended (P2.7 #16)
TITLE_VANILLA_KEYS = set('wo ga fn em on cd ce gb ca bu ed gi ti cf cl sf tf la sq am zi kj td yu je pr sh va gs li co '
                         'ch na ae'.split())   # vanilla title-call callers 0..33 (menu 0x089E08B0 SQE strings)
TITLE_FREE_DAYS = (26, 31)                     # vanilla second days nobody else needs (Sora took 25 + 29; P2.7 #17)
TITLE_CALLERS_MAX = 2                          # string room: 36 callers with title_xx_SQE / DDD names (rowgen D13)
OBJENTRY_COSMOS = 1338                         # owner 34: own rows must sort before P_ORG800_1P (owner_tables)
OQ_FACE_OWNERS = (33, 34)                      # OQ face pairs: the OXT OQ_PAIR u32[2] of P2.3 (OQ_BUILD adds one handle
#                                                per pair after the clean builder; notes/phase2/P2.3-oqface.md) = owners 33, 34;
#                                                was OQ_EXTRA_FACES = 1 (R4's in-place builder had room for one pair)
FRIEND_CARDS = 25
# 2026-10-20 (start-guide helper, P2.9 note §6): package #1 keeps its 1.0 numbers (objentry rows taken over from
# Aerith's P_SEV120, flags 888/925/1263-1270/...). Every other package must take objentry ids that id_spaces.json
# lists as free and flags from the P2.6 package pools (notes/dlc-phase2.md §P2.6 "Proposed allocation").
GRANDFATHERED = {'sora'}
# 2026-10-22 (Mat, P2.6 R check on the 100 % save, notes/phase2/P2.6-allocator.md): the game itself sets 3311-3455, so
# the unlock pool is 3200-3295 (save words 100-102, 12 packages x 8). The icon-viewed (2997-3040) and Museum-viewed
# (3686-3720) pools are CLOSED: the played save has vanilla-set flags inside both (3000-3033, 3701-3719 odd), and no
# static reader proves the rest free; a package's viewed flags go into its own unlock block instead (allocate.py).
PACKAGE_FLAG_POOLS = ((3200, 3295, 'purchase / unlock'), (2094, 2130, 'catalog NEW tag'), (3632, 3650, 'SEEN'),
                      (889, 891, 'Encounter Voice'))
# Original Quest picture bases (spot33_menuart SCENES['original_quest'], owner-1 runs) and owner-icon layout
OQ_ICON, OQ_FACE_R, OQ_FACE, OQ_NAME, OQ_LAYOUT = 0x6434, 0x64B7, 0x64DA, 0x6454, 0x660E
# 64-B row: owner, row_flags, feat, panel_tex[3], panel_sprite, name_index, record_slot, museum_record, pic_slot,
# pic_slot_party, party_frame, setup_frame, oq_name, oq_face_pic, oq_face_layout, oq_banner, oq_row[3], burst_ctl,
# reserved, ex_run_mult, key_off, params[16]
ROW_FMT = '<BBH3HHHBBHHHHHHHH3HBBfI16s'
PARAMS_V1 = '<4HBBHf'                          # items[4], voice_bar, voice_reflect, reserved (0), crown_drain
# 2026-10-21 (P2.4 step 3, notes/phase2/P2.4-shield.md): the u16 at params +0x0C was `shield_pct` (192 = Save the King
# x1.5 in 128ths). It said the same thing as the item_fx REFLECT_POWER row of item 680 and nothing read it; the module's
# SHIELD reads item_fx REFLECT_POWER (like HELM reads EX_DRAIN), so shield_pct is RETIRED: the slot stays in the layout
# (behaviours-v1 byte offsets unchanged), must be 0, and a source that still sets shield_pct is refused.
# 2026-10-21 (P2.4 step 4, coordinator decision): the f32 at params +0x0C `crown_drain` (0.769 = Crown Pendant EX drain)
# was the same kind of unread duplicate of the item_fx EX_DRAIN row of item 681 (HELM reads item_fx since step 2):
# RETIRED the same way (slot kept, written 0, a source that sets it is refused).
RETIRED_PARAMS = {'shield_pct': 'Save the King\'s factor is the item_fx REFLECT_POWER row of the item (P2.4 step 3)',
                  'crown_drain': 'the Crown Pendant\'s EX drain factor is the item_fx EX_DRAIN row of the item (P2.4 step 4)'}
REFLECT_POWER_MAX = 3.0                        # spot33_exitems SHIELD_MULT range 1.0..3.0; module: 0 < v <= 3
assert struct.calcsize(ROW_FMT) == ROW and struct.calcsize(PARAMS_V1) == 16
HDR_FMT = '<4sHHHHIIHHIIIHHIIIIII'
assert struct.calcsize(HDR_FMT) == HEADER
# 2026-10-22 (P2.9b, E7 roster id, notes/phase2/P2.9b-roster.md): an EXTRA.REG may carry a 0x48-byte header = the
# 0x40 header + u32 roster_id (+0x40) + u32 stub_abi_hash (+0x44). build(..., roster=...) writes it; without `roster`
# the 0x40 header is written exactly as before (older outputs byte-identical). Engine 2.6.0 compares roster_id with
# EXTRA.IDX +0x20 (tools/pkg/engine/xidx.py) and refuses a mismatch (reg_state -9, nothing published); a file without
# an id is accepted while the module's ROSTER_ACCEPT_OLD switch is 1 (Q3 transition). Older modules read every section
# from the header size, so they load a 0x48 file unchanged (no min_engine bump). The sum still starts after the header.
HEADER_ROSTER = 0x48
ROSTER_FMT = '<II'
ROSTER_MIN_ENGINE = '2.6.0'                    # engine package version from which layout C writes the roster ids
# 2026-10-23 (Phase 3 P3.3, notes/phase3/P3.3-tables64.md): header 0x50 = the 0x48 header + u32 otab_off (+0x48) + u32
# otab_size (+0x4C): the "OTB1" owner-tables section (tools/pkg/engine/patches/p33_tables.py otab_bytes) that engine
# 2.8.0 copies into its memory and publishes through the EBOOT pointer slots (OTP1). The section follows the strings
# and is inside the sum. Older modules read the sections from the header size and ignore +0x48 / +0x4C, so a roster of
# owners <= 34 stays loadable by them (same tables); a roster with an owner >= 35 asks for engine 2.8.0
# (OTAB_MIN_ENGINE_VALUE: older modules refuse it, reg_state -7, vanilla). The gate-flag range list may hold
# FRANGE_MAX_P3 = 64 entries in a 0x50 file (engine 2.8.0 table), 16 otherwise.
HEADER_OTAB = 0x50
OTAB_MIN_ENGINE = '2.8.0'                      # engine package version from which layout C writes the section
OTAB_MIN_ENGINE_VALUE = 0x00020800
FRANGE_MAX_P3 = 64


def version_tuple(v):
    return tuple(int(x) for x in str(v).split('.'))


def engine_version(engine=None):
    """-> engine package version tuple: None = the default packages/engine manifest; 'N.N.N' / a tuple; a package
    folder (its manifest.json version). None when the default package cannot be read (then no Phase 3 feature)."""
    if isinstance(engine, tuple):
        return engine
    if engine is None or os.path.isdir(str(engine)):
        mp = os.path.join(DEFAULT_ENGINE if engine is None else engine, 'manifest.json')
        try:
            with open(mp, encoding='utf-8') as f:
                man = json.load(f)
        except (OSError, ValueError):
            if engine is None:
                return None
            raise ValueError('%s: no readable engine manifest' % mp)
        if man.get('kind') != 'engine':
            raise ValueError('%s is not an engine package' % engine)
        return version_tuple(man['version'])
    return version_tuple(engine)


def engine_caps(version):
    """the Phase 3 features an engine package version has (ENGINE_PHASE3)"""
    if version is None:
        return frozenset()
    return frozenset(f for f, v in ENGINE_PHASE3.items() if tuple(version) >= version_tuple(v))


def phase3_missing(owner, caps):
    """-> [(feature, task, error, what)] the Phase 3 features owner needs and caps lacks (owners <= 34: none)"""
    if owner < PHASE3_FIRST:
        return []
    return [x for x in PHASE3 if x[0] not in caps]


def roster_id(packages):
    """E7 roster id = the first 4 bytes (little-endian u32) of sha256 over the sorted lines "<package id> <package_sha256>\n"
    of EVERY package on the disc (engine + fighters). packages: iterable of (id, package_sha256)."""
    import hashlib
    text = ''.join('%s %s\n' % (i, h) for i, h in sorted(packages))
    return struct.unpack('<I', hashlib.sha256(text.encode('ascii')).digest()[:4])[0]
# aux section, layout "behaviours-v1 aux" (P2.4 step 1, notes/phase2/P2.4-tri.md §3): records sorted by owner, kind;
# each = u8 owner, u8 kind, u16 size (bytes incl. this 4-B head, multiple of 4). Readers skip unknown kinds and read
# only the first known bytes of a longer record (append-only growth).
#   kind 1 TRI (module EX Burst controller 0): u32 voice_bank (bar-full voice id = voice_bank * 100 + params.voice_bar),
#          u16 full_motion, u16 inc_motion (every incomplete grade), u16 follow_motion (0 = none), i8 banner_full,
#          i8 banner_name, u8 prompt_text, 3 pad
#   kind 2 EE (item / reflect EX-gauge tunables): u16 combo_cap, u16 combo_gap (frames), u16 hpref_gain, u16 dup_frames,
#          u8 hit_in_ex, 3 pad
#   kind 3 EXPAGE (P2.4 step 4; Customization EX Mode page header, PICID stubs 18/19): u16 face_pic, u16 name_pic =
#          the picture ids the EX page shows for this owner instead of base + owner - 1 (0 = keep that arithmetic);
#          the two EX-scene bases (15395 face, 15363 name) are vanilla game constants in the module
#   kind 4 SCALE (P2.4 step 4; feature ITEM_SCALING, stubs 21/22): n entries of u16 item, u8 slot (0..3 = the item
#          row's fixed stat slots: ATK, DEF, HP, BRV order of spot33_exitems), u8 0, u16 points[5] (stat at Lv1, 33,
#          65, 97 and the slope point so Lv100 = top tier; piecewise linear in 32-level segments, R4's SCALE)
AUX_TRI, AUX_EE, AUX_EXPAGE, AUX_SCALE = 1, 2, 3, 4
AUX_TRI_FMT, AUX_EE_FMT, AUX_EXPAGE_FMT, AUX_SCALE_ENT = '<BBHIHHHbbB3x', '<BBHHHHHB3x', '<BBHHH', '<HBB5H'
assert struct.calcsize(AUX_TRI_FMT) == 20 and struct.calcsize(AUX_EE_FMT) == 16
assert struct.calcsize(AUX_EXPAGE_FMT) == 8 and struct.calcsize(AUX_SCALE_ENT) == 14
SCALE_MAX = 16                                 # module table size (entries over every row)
ITEM_START = 0x80                              # item_owner byte: bit 7 = start-owned (bits 0-5 = owner, bit 6 = 0)
TRI_FIELDS = ('voice_bank', 'full_motion', 'inc_motion', 'follow_motion', 'banner_full', 'banner_name', 'prompt_text')
EE_FIELDS = ('combo_cap', 'combo_gap', 'hpref_gain', 'dup_frames', 'hit_in_ex')
EXPAGE_FIELDS = ('face_pic', 'name_pic')
U16_FIELDS = ('panel_sprite', 'name_index', 'pic_slot', 'pic_slot_party', 'party_frame', 'setup_frame', 'oq_name',
              'oq_face_pic', 'oq_face_layout', 'oq_banner')


# ---------------------------------------------------------------- source JSON
def val(x):
    """[value, source] -> value; anything else as is"""
    return x[0] if isinstance(x, list) and len(x) == 2 and isinstance(x[1], str) else x


def load_source(path_or_dict):
    s = json.load(open(path_or_dict)) if isinstance(path_or_dict, str) else copy.deepcopy(path_or_dict)
    r = {k: val(v) for k, v in s['row'].items() if k != 'params'}
    p = s['row'].get('params', {'layout': 'none'})
    r['params'] = {k: val(v) for k, v in p.items() if not k.startswith('_')}
    it = s.get('items', {})
    return dict(package=s['package'], placeholder=bool(s.get('placeholder')), row=r,
                items=val(it.get('owned', [[], ''])), fx=it.get('fx', []),
                start=val(it.get('start_owned', [[], ''])),
                scale=[dict(item=e['item'], slot=e['slot'], points=list(e['points'])) for e in it.get('scale', [])],
                flags=s.get('flags', []), install={k: val(v) for k, v in s.get('install', {}).items()},
                behaviours={b: {k: val(v) for k, v in d.items() if not k.startswith('_')}
                            for b, d in s.get('behaviours', {}).items() if not b.startswith('_')})


def feat_bits(names):
    return sum(1 << (FEATURES[n] - 1) for n in names)


def feat_names(bits):
    return [n for n, i in sorted(FEATURES.items(), key=lambda kv: kv[1]) if bits >> (i - 1) & 1]


def pack_params(p):
    if p.get('layout') == 'behaviours-v1':
        it = list(p['items']) + [0] * (4 - len(p['items']))
        return struct.pack(PARAMS_V1, *it, p['voice_bar'], p['voice_reflect'], 0, 0.0)   # 0x0A / 0x0C retired
    return bytes(16)


def unpack_params(b):
    if not any(b):
        return {'layout': 'none'}
    v = struct.unpack(PARAMS_V1, b)
    out = {'layout': 'behaviours-v1', 'items': [x for x in v[:4]], 'voice_bar': v[4], 'voice_reflect': v[5]}
    if v[6]:
        out['retired_shield_pct'] = v[6]            # a file from before 2026-10-21 (P24-reflect and older): 192
    if v[7]:
        out['retired_crown_drain'] = v[7]           # a file from before P2.4 step 4 (P24-shield and older): 0.769
    return out


def pack_aux(pkgs):
    out = b''
    for p in sorted(pkgs, key=lambda p: p['row']['owner']):
        o, bh = p['row']['owner'], p.get('behaviours', {})
        if 'tri' in bh:
            t = bh['tri']
            out += struct.pack(AUX_TRI_FMT, o, AUX_TRI, 20, t['voice_bank'], t['full_motion'], t['inc_motion'],
                               t['follow_motion'], t['banner_full'], t['banner_name'], t['prompt_text'])
        if 'ee' in bh:
            t = bh['ee']
            out += struct.pack(AUX_EE_FMT, o, AUX_EE, 16, t['combo_cap'], t['combo_gap'], t['hpref_gain'],
                               t['dup_frames'], 1 if t['hit_in_ex'] else 0)
        if 'ex_page' in bh:
            t = bh['ex_page']
            out += struct.pack(AUX_EXPAGE_FMT, o, AUX_EXPAGE, 8, t['face_pic'], t['name_pic'])
        sc = sorted(p.get('scale', []), key=lambda e: e['item'])
        if sc:
            body = b''.join(struct.pack(AUX_SCALE_ENT, e['item'], e['slot'], 0, *e['points']) for e in sc)
            body = pad4(body)
            out += struct.pack('<BBH', o, AUX_SCALE, 4 + len(body)) + body
    return out


def unpack_aux(b, owners):
    """aux bytes -> ({owner: {'tri': {...}, 'ee': {...}}}, [errors]) with the module's rules"""
    out, e, k = {}, [], 0
    while k < len(b):
        if len(b) - k < 4:
            e.append('aux: %d stray bytes at +0x%x' % (len(b) - k, k))
            break
        o, kind, size = struct.unpack_from('<BBH', b, k)
        if size < 4 or size % 4 or k + size > len(b):
            e.append('aux record at +0x%x: size %d' % (k, size))
            break
        if o not in owners:
            e.append('aux record at +0x%x: owner %d has no row' % (k, o))
        elif kind == AUX_TRI:
            if size < 20:
                e.append('aux TRI record of owner %d: size %d < 20' % (o, size))
            else:
                out.setdefault(o, {})['tri'] = dict(zip(TRI_FIELDS, struct.unpack_from(AUX_TRI_FMT, b, k)[3:]))
        elif kind == AUX_EE:
            if size < 16:
                e.append('aux EE record of owner %d: size %d < 16' % (o, size))
            else:
                v = list(struct.unpack_from(AUX_EE_FMT, b, k)[3:])
                v[4] = bool(v[4])
                out.setdefault(o, {})['ee'] = dict(zip(EE_FIELDS, v))
        elif kind == AUX_EXPAGE:
            if size < 8:
                e.append('aux EXPAGE record of owner %d: size %d < 8' % (o, size))
            else:
                out.setdefault(o, {})['ex_page'] = dict(zip(EXPAGE_FIELDS, struct.unpack_from(AUX_EXPAGE_FMT, b, k)[3:]))
        elif kind == AUX_SCALE:
            n = (size - 4) // 14
            ents = []
            for j in range(n):
                it, slot, z, *pts = struct.unpack_from(AUX_SCALE_ENT, b, k + 4 + 14 * j)
                if slot > 3 or z:
                    e.append('aux SCALE record of owner %d: entry %d slot %d / pad %d' % (o, j, slot, z))
                ents.append(dict(item=it, slot=slot, points=pts))
            if not n:
                e.append('aux SCALE record of owner %d: no entry' % o)
            out.setdefault(o, {})['_scale'] = ents
        k += size
    return out, e


# ---------------------------------------------------------------- build / decode
def pad4(b):
    return b + bytes(-len(b) % 4)


def build(pkgs, roster=None, otab=None):
    """list of loaded sources -> EXTRA.REG bytes (rows sorted by owner). roster = None (0x40 header, as before) or
    (roster_id, stub_abi_hash) -> 0x48 header (P2.9b, E7). otab = the OTB1 owner-tables section bytes (P3.3, engine
    2.8.0) -> 0x50 header (needs roster)."""
    pkgs = sorted(pkgs, key=lambda p: p['row']['owner'])
    if otab is not None and roster is None:
        raise ValueError('an owner-tables section needs the roster header (engine >= 2.8.0 writes both)')
    strings = b''
    key_off = {}
    for p in pkgs:
        key_off[p['package']] = len(strings)
        strings += p['row']['key'].encode('ascii') + b'\0'
    strings = pad4(strings)
    rows = b''
    for p in pkgs:
        r = p['row']
        rows += struct.pack(ROW_FMT, r['owner'], 1, feat_bits(r['features']), *r['panel_tex'], r['panel_sprite'],
                            r['name_index'], r['record_slot'], r['museum_record'], r['pic_slot'], r['pic_slot_party'],
                            r['party_frame'], r['setup_frame'], r['oq_name'], r['oq_face_pic'], r['oq_face_layout'],
                            r['oq_banner'], *r['oq_row'], r['burst_ctl'], 0, r['ex_run_mult'], key_off[p['package']],
                            pack_params(r['params']))
    owned = {i: p['row']['owner'] for p in pkgs for i in p['items']}
    start = {i for p in pkgs for i in p.get('start', [])}
    item_lo = min(owned) if owned else 0
    item_count = (max(owned) - item_lo + 1) if owned else 0
    item_owner = pad4(bytes(owned.get(item_lo + k, 0) | (ITEM_START if item_lo + k in start else 0)
                            for k in range(item_count)))
    fx = b''.join(struct.pack('<HBBf', f['item'], EFFECTS[f['effect']], 0, f['value'])
                  for p in pkgs for f in sorted(p['fx'], key=lambda f: f['item']))
    franges = flag_ranges(sorted({f['flag'] for p in pkgs for f in p['flags'] if f.get('gate')}))
    if len(franges) > (FRANGE_MAX_P3 if otab is not None else FRANGE_MAX):
        raise ValueError('%d gate-flag ranges > %d (module table)' % (
            len(franges), FRANGE_MAX_P3 if otab is not None else FRANGE_MAX))
    flagmap = b''.join(struct.pack('<I', lo | n << 16) for lo, n in franges)
    aux = pack_aux(pkgs)                        # behaviours-v1 aux records (P2.4 step 1: TRI, EE)
    hsize = HEADER if roster is None else HEADER_ROSTER if otab is None else HEADER_OTAB
    off = hsize
    rows_off = off; off += len(rows)
    io_off = off; off += len(item_owner)
    fx_off = off; off += len(fx)
    fm_off = off; off += len(flagmap)
    aux_off = off; off += len(aux)
    st_off = off; off += len(strings)
    ot = pad4(otab or b'')
    ot_off = off; off += len(ot)
    body = rows + item_owner + fx + flagmap + aux + strings + ot
    assert len(body) % 4 == 0
    total = sum(struct.unpack('<%dI' % (len(body) // 4), body)) & 0xFFFFFFFF
    min_eng = MIN_ENGINE
    if otab is not None and any(p['row']['owner'] > OWNER_LAST for p in pkgs):
        min_eng = OTAB_MIN_ENGINE_VALUE         # P3.3: owners >= 35 need the module's 64-owner copies
    hdr = struct.pack(HDR_FMT, MAGIC, VERSION, hsize, ROW, len(pkgs), rows_off, io_off, item_lo, item_count,
                      fx_off, len(fx) // 8, fm_off, len(franges), 0, aux_off, len(aux), st_off, len(strings),
                      total, min_eng)
    if roster is not None:
        hdr += struct.pack(ROSTER_FMT, roster[0] & 0xFFFFFFFF, roster[1] & 0xFFFFFFFF)
    if otab is not None:
        hdr += struct.pack('<II', ot_off, len(ot))
    return hdr + body


def flag_ranges(flags):
    """sorted unique flags -> [(lo, count)] runs of consecutive flags"""
    out = []
    for f in flags:
        if out and out[-1][0] + out[-1][1] == f:
            out[-1][1] += 1
        else:
            out.append([f, 1])
    return [tuple(x) for x in out]


def frange_checks(words, zero=0, limit=FRANGE_MAX):
    """the module's rules for the flag-range list (EXTRA.PRX 2.5.0 reg_load; 2.8.0: limit 64): -> errors"""
    e, end = [], 0
    if zero:
        e.append('flag ranges: header +0x26 must be 0 (was flag_bits before engine 2.5.0)')
    if len(words) > limit:
        e.append('flag ranges: %d > %d' % (len(words), limit))
    for k, x in enumerate(words):
        lo, n = x & 0xFFFF, x >> 16
        if n == 0 or lo + n > 5120 or lo < end:
            e.append('flag range %d (%d, %d): empty, past flag 5119, or not sorted / overlapping' % (k, lo, n))
        end = lo + n
    return e


def decode(b):
    """EXTRA.REG -> dict (raises AssertionError on anything the module's load rules would refuse)"""
    errs = file_checks(b)
    assert not errs, '; '.join(errs)
    h = dict(zip(('magic', 'version', 'header_size', 'row_size', 'row_count', 'rows_off', 'item_owner_off',
                  'item_lo', 'item_count', 'item_fx_off', 'item_fx_count', 'franges_off', 'frange_count', 'frange_zero',
                  'aux_off', 'aux_size', 'strings_off', 'strings_size', 'sum', 'min_engine_version'),
                 struct.unpack_from(HDR_FMT, b, 0)))
    strings = b[h['strings_off']:h['strings_off'] + h['strings_size']]
    rows = []
    for i in range(h['row_count']):
        v = struct.unpack_from(ROW_FMT, b, h['rows_off'] + i * h['row_size'])
        ko = v[24]
        rows.append(dict(owner=v[0], row_flags=v[1], features=feat_names(v[2]), panel_tex=list(v[3:6]),
                         panel_sprite=v[6], name_index=v[7], record_slot=v[8], museum_record=v[9], pic_slot=v[10],
                         pic_slot_party=v[11], party_frame=v[12], setup_frame=v[13], oq_name=v[14],
                         oq_face_pic=v[15], oq_face_layout=v[16], oq_banner=v[17], oq_row=list(v[18:21]),
                         burst_ctl=v[21], ex_run_mult=v[23], key=strings[ko:strings.index(b'\0', ko)].decode('ascii'),
                         params=unpack_params(v[25])))
    io = b[h['item_owner_off']:h['item_owner_off'] + h['item_count']]
    items = {h['item_lo'] + k: o & 0x3F for k, o in enumerate(io) if o & 0x3F}
    start = [h['item_lo'] + k for k, o in enumerate(io) if o & ITEM_START]
    fx = []
    for k in range(h['item_fx_count']):
        it, ef, _, value = struct.unpack_from('<HBBf', b, h['item_fx_off'] + 8 * k)
        fx.append(dict(item=it, effect={v: n for n, v in EFFECTS.items()}[ef], value=value))
    if h['min_engine_version'] >= 0x00020500:
        fr = [struct.unpack_from('<I', b, h['franges_off'] + 4 * k)[0] for k in range(h['frange_count'])]
        flags = [lo + i for lo, n in ((x & 0xFFFF, x >> 16) for x in fr) for i in range(n)]
        h['flag_ranges'] = [[x & 0xFFFF, x >> 16] for x in fr]
    else:                                # a pre-2.5.0 file: +0x24 flag_lo, +0x26 flag_bits, bitmap at +0x20
        lo_, bits = h['frange_count'], h['frange_zero']
        fm = b[h['franges_off']:h['franges_off'] + (bits + 7) // 8]
        flags = [lo_ + i for i in range(bits) if fm[i >> 3] >> (i & 7) & 1]
        h['flag_ranges'] = [list(x) for x in flag_ranges(flags)]
        h['old_bitmap'] = dict(flag_lo=lo_, flag_bits=bits)
    h['magic'] = h['magic'].decode('ascii')
    if h['header_size'] >= HEADER_ROSTER:     # P2.9b (E7): only files that carry the id get the keys
        h['roster_id'], h['stub_abi_hash'] = struct.unpack_from(ROSTER_FMT, b, HEADER)
    otab = None
    if h['header_size'] >= HEADER_OTAB:       # P3.3: owner-tables section (records: slot, stride, rows, flags, length)
        h['otab_off'], h['otab_size'] = struct.unpack_from('<II', b, HEADER_ROSTER)
        if h['otab_size']:
            ob = b[h['otab_off']:h['otab_off'] + h['otab_size']]
            _, n, _ = struct.unpack_from('<IHH', ob, 0)
            otab = [dict(zip(('slot', 'stride', 'rows', 'flags', 'off', 'length'), struct.unpack_from('<HHHHII', ob, 8 + 16 * i)))
                    for i in range(n)]
    beh, _ = unpack_aux(b[h['aux_off']:h['aux_off'] + h['aux_size']], {r['owner'] for r in rows})
    for r in rows:
        r['behaviours'] = dict(beh.get(r['owner'], {}))
        r['scale'] = r['behaviours'].pop('_scale', [])
    out = dict(header=h, rows=rows, item_owner=items, start_owned=start, item_fx=fx, gate_flags=flags)
    if otab is not None:
        out['owner_tables'] = otab
    return out


def file_checks(b):
    """the module's load rules (ENGINE.md P2.1 section 6) on raw bytes -> list of errors"""
    e = []
    if len(b) < HEADER:
        return ['file shorter than the header']
    h = struct.unpack_from(HDR_FMT, b, 0)
    (magic, ver, hsz, rsz, rcnt, rows_off, io_off, item_lo, item_cnt, fx_off, fx_cnt, fm_off, fr_cnt, fr_zero,
     aux_off, aux_sz, st_off, st_sz, total, min_eng) = h
    if magic != MAGIC:
        e.append('bad magic %r' % magic)
    if ver != VERSION:
        e.append('version %d != %d' % (ver, VERSION))
    if hsz < HEADER or rsz < ROW or rcnt > MAX_ROWS:
        e.append('header/row size or row count out of range (%d, %d, %d)' % (hsz, rsz, rcnt))
    secs = [('rows', rows_off, rsz * rcnt), ('item_owner', io_off, item_cnt), ('item_fx', fx_off, 8 * fx_cnt),
            ('flag ranges', fm_off, 4 * fr_cnt if min_eng >= 0x00020500 else (fr_zero + 7) // 8),
            ('aux', aux_off, aux_sz), ('strings', st_off, st_sz)]
    otab_off = otab_sz = 0
    if hsz >= HEADER_OTAB and len(b) >= HEADER_OTAB:    # P3.3 owner-tables section
        otab_off, otab_sz = struct.unpack_from('<II', b, HEADER_ROSTER)
        if otab_sz:
            secs.append(('owner tables', otab_off, otab_sz))
    for name, o, n in secs:
        if o < hsz or o + n > len(b):
            e.append('section %s outside the file (0x%x + %d)' % (name, o, n))
    if len(b) % 4:
        e.append('file size not a multiple of 4')
    else:
        body = b[hsz:]
        s = sum(struct.unpack('<%dI' % (len(body) // 4), body)) & 0xFFFFFFFF
        if s != total:
            e.append('sum 0x%08x != header 0x%08x' % (s, total))
    if min_eng > (OTAB_MIN_ENGINE_VALUE if hsz >= HEADER_OTAB else MIN_ENGINE):   # P3.3: 0x50 files may ask 2.8.0
        e.append('needs engine 0x%08x' % min_eng)
    if e:
        return e
    if min_eng >= 0x00020500:            # older files (frozen P2.4 recipes) carry the one-range bitmap
        e += frange_checks([struct.unpack_from('<I', b, fm_off + 4 * k)[0] for k in range(fr_cnt)], fr_zero,
                           FRANGE_MAX_P3 if hsz >= HEADER_OTAB else FRANGE_MAX)
    if otab_sz:                          # P3.3: the module's OTB1 rules (tools/pkg/engine/patches/p33_tables.py)
        try:
            sys.path.insert(0, os.path.join(ROOT, 'tools', 'pkg', 'engine', 'patches'))
            import p33_tables
            p33_tables.otab_decode(b[otab_off:otab_off + otab_sz])
        except AssertionError as ex:
            e.append('owner tables: %s' % ex)
    last = 0
    for i in range(rcnt):
        v = struct.unpack_from(ROW_FMT, b, rows_off + i * rsz)
        own, rflags, feat, bctl, ko = v[0], v[1], v[2], v[21], v[24]
        if not 33 <= own <= 63 or own <= last:
            e.append('row %d: owner %d not ascending/unique in 33..63' % (i, own))
        last = own
        if not rflags & 1:
            e.append('row %d: valid bit clear' % i)
        if feat & ~FEAT_MASK:
            e.append('row %d: unknown feature bits 0x%x' % (i, feat & ~FEAT_MASK))
        if bctl not in (BURST_CHRP, BURST_MODULE0):
            e.append('row %d: burst_ctl 0x%x' % (i, bctl))
        if ko >= st_sz or b'\0' not in b[st_off + ko:st_off + st_sz]:
            e.append('row %d: key string outside the strings section' % i)
    owners = {struct.unpack_from('<B', b, rows_off + i * rsz)[0] for i in range(rcnt)}
    e += unpack_aux(b[aux_off:aux_off + aux_sz], owners)[1]
    for k in range(item_cnt):                   # item_owner bytes: owner (bits 0-5) | start-owned (bit 7), bit 6 = 0
        ob = b[io_off + k]
        if ob & 0x40 or (ob & 0x3F and ob & 0x3F not in owners) or (ob & ITEM_START and not ob & 0x3F):
            e.append('item_owner byte 0x%02x of item %d: owner without a row / start-owned without an owner / bit 6'
                     % (ob, item_lo + k))
    return e


# ---------------------------------------------------------------- validator (sources)
def load_flag_map():
    if not os.path.exists(FLAG_MAP):
        return None
    d = json.load(open(FLAG_MAP))
    return d


def load_id_spaces():
    """-> (free ranges below 1338, max vanilla id) from tools/dlc/id_spaces.json (P2.6), or None"""
    if not os.path.exists(ID_SPACES):
        return None
    o = json.load(open(ID_SPACES))['objentry']
    r = o['free_id_ranges_below_1338']
    return (json.loads(r) if isinstance(r, str) else r), o['max_id']


def is_free(fmap, n):
    return any(a <= n <= b for a, b in fmap['free_ranges'])


def code_writers(fmap, n):
    return [u for u in fmap['flags'].get(str(n)) or [] if 'W' in u['kind'] and u['site'].startswith('code')]


def validate(pkgs, disc=None, engine=None, caps=None):
    """-> (errors, warnings); checks list in notes/dlc-phase2.md 'P2.2 registry builder'. engine = the engine package
    the roster is installed with (engine_version(): None = packages/engine); caps = its Phase 3 features (default
    engine_caps(engine)); P3.2: owners 35..OWNER_MAX need them (PHASE3)."""
    E, W = [], []
    if caps is None:
        ev = engine_version(engine)
        caps = engine_caps(ev)
        eng_txt = 'engine %s' % '.'.join(map(str, ev)) if ev else 'no engine package'
    else:
        eng_txt = 'this engine'
    rows = [p['row'] for p in pkgs]
    # V1 owners
    owners = [r['owner'] for r in rows]
    for p in pkgs:
        o = p['row']['owner']
        if not isinstance(o, int) or not 33 <= o <= 63:
            E.append('%s: owner %r outside 33..63' % (p['package'], o))
        elif o > OWNER_CEILING:                 # Q-P38-1 (a): no save room for owners 62 / 63
            E.append('%s: owner %d > the final ceiling %d (Mat Q-P38-1: every statistic kept, 2,460 B per owner in the '
                     'packed save; owners 62 / 63 have no save room)' % (p['package'], o, OWNER_CEILING))
        elif o > OWNER_MAX:                     # 2026-10-23 (P3.2): owners 35..45 are Phase 3 (Mat M1), 46+ refused
            E.append('%s: owner %d > OWNER_MAX %d (Mat M1: 13 package fighters incl. Sora; the unlock-flag pool '
                     '3200-3295 ends at owner 45; more = future research, notes/phase3/P3-beyond-45.md)' % (
                         p['package'], o, OWNER_MAX))
        else:                                   # 2026-10-22 (P2.7): owner > 34 was an error; P3.2: per Phase 3 task
            for feat, task, err, what in phase3_missing(o, caps):
                (E if err else W).append('[Phase 3 %s] %s: owner %d needs %s (%s has not): %s' % (
                    task, p['package'], o, feat, eng_txt, what))
    if len(set(owners)) != len(owners):
        E.append('duplicate owners %s' % owners)
    if len(pkgs) > MAX_ROWS:
        E.append('%d packages > %d rows' % (len(pkgs), MAX_ROWS))
    for p in pkgs:
        r, n = p['row'], p['package']
        # V2 field ranges
        for f in U16_FIELDS:
            if not isinstance(r[f], int) or not 0 <= r[f] <= 0xFFFF:
                E.append('%s: %s %r not u16' % (n, f, r[f]))
        for f in ('panel_tex', 'oq_row'):
            if len(r[f]) != 3 or not all(isinstance(x, int) and 0 <= x <= 0xFFFF for x in r[f]):
                E.append('%s: %s %r not 3 x u16' % (n, f, r[f]))
        for f in ('record_slot', 'museum_record'):
            if not isinstance(r[f], int) or not 0 <= r[f] <= 0xFF:
                E.append('%s: %s %r not u8' % (n, f, r[f]))
        # V3 features vs fields
        unknown = [f for f in r['features'] if f not in FEATURES]
        if unknown:
            E.append('%s: unknown features %s' % (n, unknown))
        fs = set(r['features'])
        if ('EX_RUN' in fs) != (r['ex_run_mult'] != 0):
            E.append('%s: EX_RUN feature and ex_run_mult %r disagree' % (n, r['ex_run_mult']))
        if r['ex_run_mult'] and not 1.0 <= r['ex_run_mult'] <= 3.0:
            E.append('%s: ex_run_mult %r outside 1.0..3.0' % (n, r['ex_run_mult']))
        if r['burst_ctl'] not in (BURST_CHRP, BURST_MODULE0):
            E.append('%s: burst_ctl %r not 0xFF (chrp) / 0x80 (module TRI)' % (n, r['burst_ctl']))
        if ('BURST_MODULE' in fs) != (r['burst_ctl'] == BURST_MODULE0):
            E.append('%s: BURST_MODULE feature and burst_ctl 0x%x disagree' % (n, r['burst_ctl']))
        if ('RECORD_SLOT' in fs) != (r['record_slot'] != 0):
            E.append('%s: RECORD_SLOT feature and record_slot %r disagree' % (n, r['record_slot']))
        if ('ITEM_OWNER' in fs) != bool(p['items']):
            E.append('%s: ITEM_OWNER feature and owned items %s disagree' % (n, p['items']))
        if ('ITEM_EFFECTS' in fs) != bool(p['fx']):
            E.append('%s: ITEM_EFFECTS feature and item effects disagree' % n)
        if fs & BEHAVIOUR and r['params'].get('layout') != 'behaviours-v1':
            E.append('%s: behaviour features %s need params layout behaviours-v1' % (n, sorted(fs & BEHAVIOUR)))
        if r['params'].get('layout') == 'behaviours-v1':
            pr = r['params']
            if len(pr['items']) > 4 or not set(pr['items']) <= set(p['items']):
                E.append('%s: params items %s not among owned items' % (n, pr['items']))
            for k, why in RETIRED_PARAMS.items():
                if k in pr:
                    E.append('%s: params.%s is retired: %s' % (n, k, why))
            if not (0 <= pr['voice_bar'] <= 255 and 0 <= pr['voice_reflect'] <= 255):
                E.append('%s: params out of range %s' % (n, pr))
        # V3b behaviour aux records (P2.4 step 1): TRI needs its record, item/reflect effects their tunables
        bh = p.get('behaviours', {})
        unknown_b = sorted(set(bh) - {'tri', 'ee', 'ex_page'})
        if unknown_b:
            E.append('%s: unknown behaviours %s' % (n, unknown_b))
        if ('BURST_MODULE' in fs) != ('tri' in bh):
            E.append('%s: BURST_MODULE feature and behaviours.tri disagree' % n)
        if 'tri' in bh:
            t = bh['tri']
            miss = [k for k in TRI_FIELDS if k not in t]
            if miss:
                E.append('%s: behaviours.tri misses %s' % (n, miss))
            else:
                vb = t['voice_bank']
                if not isinstance(vb, int) or vb < 0 or vb % 100 or vb * 100 + 99 > 0x7FFFFFFF:
                    E.append('%s: voice_bank %r must be a sound bank base (multiple of 100, voice id = bank * 100 + '
                             'slot fits s32)' % (n, vb))
                elif vb and not r['params'].get('voice_bar'):
                    E.append('%s: voice_bank set but params.voice_bar is 0' % n)
                if not all(isinstance(t[k], int) and 1 <= t[k] <= 0xFFFF for k in ('full_motion', 'inc_motion')) or \
                        not (isinstance(t['follow_motion'], int) and 0 <= t['follow_motion'] <= 0xFFFF):
                    E.append('%s: behaviours.tri motions out of range (full/inc 1..65535, follow 0..65535)' % n)
                if not all(isinstance(t[k], int) and -1 <= t[k] <= 127 for k in ('banner_full', 'banner_name')) or \
                        not (isinstance(t['prompt_text'], int) and 0 <= t['prompt_text'] <= 255):
                    E.append('%s: behaviours.tri banner / prompt text out of range' % n)
        if bool(fs & {'ITEM_EFFECTS', 'REFLECT_GUARD'}) != ('ee' in bh):
            E.append('%s: ITEM_EFFECTS/REFLECT_GUARD features and behaviours.ee disagree' % n)
        if 'ee' in bh:
            t = bh['ee']
            miss = [k for k in EE_FIELDS if k not in t]
            if miss:
                E.append('%s: behaviours.ee misses %s' % (n, miss))
            elif not (0 <= t['combo_cap'] <= 10000 and 1 <= t['combo_gap'] < 0x7FFF and 0 <= t['hpref_gain'] <= 10000
                      and 1 <= t['dup_frames'] < 0x7FFF and isinstance(t['hit_in_ex'], bool)):
                E.append('%s: behaviours.ee out of range %s' % (n, t))
        # V3c P2.4 step 4: EX-page pictures (aux EXPAGE), start-owned items, level-scaled items (aux SCALE)
        if 'ex_page' in bh:
            t = bh['ex_page']
            if sorted(t) != sorted(EXPAGE_FIELDS) or not all(_int(t[k]) and 0 < t[k] <= 0xFFFF for k in EXPAGE_FIELDS):
                E.append('%s: behaviours.ex_page needs face_pic and name_pic, picture ids 1..65535 (%s)' % (n, t))
        st = p.get('start', [])
        if st and 'ITEM_OWNER' not in fs:
            E.append('%s: start-owned items %s need the ITEM_OWNER feature' % (n, st))
        if not set(st) <= set(p['items']) or len(set(st)) != len(st):
            E.append('%s: start-owned items %s must be owned items, each once' % (n, st))
        sc = p.get('scale', [])
        if ('ITEM_SCALING' in fs) != bool(sc):
            E.append('%s: ITEM_SCALING feature and items.scale disagree' % n)
        if len({e['item'] for e in sc}) != len(sc):
            E.append('%s: items.scale lists an item twice' % n)
        for e in sc:
            if e['item'] not in p['items']:
                E.append('%s: items.scale item %d is not owned by the package' % (n, e['item']))
            if not (_int(e['slot']) and 0 <= e['slot'] <= 3 and len(e['points']) == 5 and
                    all(_int(x) and 0 <= x <= 0xFFFF for x in e['points'])):
                E.append('%s: items.scale item %d needs slot 0..3 and 5 u16 points (%s)' % (n, e['item'], e))
        # V4 key
        if not re.fullmatch(r'[a-z0-9]{6}', r['key']):
            E.append('%s: key %r is not 6 x [a-z0-9]' % (n, r['key']))
        # V5 Original Quest consistency (pictures derive from pic_slot)
        ps = r['pic_slot']
        if r['pic_slot_party'] != ps + 1:
            E.append('%s: pic_slot_party %d != pic_slot + 1 (%d)' % (n, r['pic_slot_party'], ps + 1))
        if r['oq_face_pic'] != OQ_ICON + ps:
            E.append('%s: oq_face_pic %d != OQ icon base + pic_slot (%d)' % (n, r['oq_face_pic'], OQ_ICON + ps))
        if list(r['oq_row']) != [OQ_FACE_R + ps, OQ_FACE + ps, OQ_NAME + ps]:
            E.append('%s: oq_row %s != OQ bases + pic_slot %s' % (n, r['oq_row'], [OQ_FACE_R + ps, OQ_FACE + ps, OQ_NAME + ps]))
        if r['oq_banner'] != r['oq_row'][0]:
            E.append('%s: oq_banner %d != oq_row face_r %d' % (n, r['oq_banner'], r['oq_row'][0]))
        if r['oq_face_layout'] != OQ_LAYOUT:
            E.append('%s: oq_face_layout 0x%x != owner-icon layout 0x%x' % (n, r['oq_face_layout'], OQ_LAYOUT))
        # V6 install-time id rules
        ids = p['install'].get('objentry_ids', [])
        if r['owner'] >= 34 and any(i >= OBJENTRY_COSMOS for i in ids):     # P3.2: every owner >= 34 (allocate.py)
            E.append('%s: owner %d objentry ids %s must be < %d (Cosmos rows)' % (n, r['owner'], ids, OBJENTRY_COSMOS))
        # P3.2 (Mat M8, 2026-10-22): no own items for fighters #3+ (owners >= 35) for now: the save inventory ends at
        # item 683 (one slot per item id, P3.0); own items need package-card item slots + the inventory loops
        if r['owner'] >= PHASE3_FIRST and p['items']:
            E.append('%s: owner %d owns items %s: no own items for fighters #3+ (Mat M8; the save inventory ends at '
                     'item %d)' % (n, r['owner'], p['items'], ITEM_CEILING))
        # P3.2: the Museum viewer (OXT VIEWER_OWNER) is indexed by record = owner + 1: 36 entries (records 0..35) in
        # the Phase 2 engine, OWNER_TABLE entries with the 64-owner tables (P3.3)
        mr_cap = OWNER_TABLE if 'tables64' in caps else PHASE3_FIRST + 1
        if r['museum_record'] and not r['museum_record'] < mr_cap:
            E.append('[Phase 3 P3.3] %s: museum_record %d >= %d (the Museum viewer table has records 0..%d on %s)' % (
                n, r['museum_record'], mr_cap, mr_cap - 1, eng_txt))
        spaces = load_id_spaces()
        if spaces is None:
            W.append('no tools/dlc/id_spaces.json (P2.6): objentry ids not checked against vanilla rows')
        elif n not in GRANDFATHERED:
            free, max_id = spaces
            for i in ids:
                if i < OBJENTRY_COSMOS and not any(a <= i <= b for a, b in free):
                    E.append('%s: objentry id %d is used by a vanilla row (id_spaces.json free_id_ranges_below_1338)'
                             % (n, i))
                elif OBJENTRY_COSMOS <= i <= max_id:
                    E.append('%s: objentry id %d is inside the vanilla id range %d..%d and cannot be proven free '
                             '(id_spaces.json lists free ids below %d only)' % (n, i, OBJENTRY_COSMOS, max_id,
                                                                            OBJENTRY_COSMOS))
        for it in p['items']:
            if not 0 <= it < ITEM_CEILING:
                E.append('%s: item %d >= item ceiling %d (P2.7 must raise it first)' % (n, it, ITEM_CEILING))
        for f in p['fx']:
            if f['effect'] not in EFFECTS:
                E.append('%s: unknown item effect %r' % (n, f['effect']))
            if f['item'] not in p['items']:
                E.append('%s: effect on item %d that the package does not own' % (n, f['item']))
            if f['effect'] == 'REFLECT_POWER':          # module SHIELD: power * round(v * 128) >> 7, as R4
                v = f['value']
                if not (isinstance(v, (int, float)) and 0 < v <= REFLECT_POWER_MAX and float(v) * 128 == int(v * 128)):
                    E.append('%s: REFLECT_POWER value %r on item %d must be 0 < v <= %g and a whole number of 128ths '
                             '(the module multiplies the hit power by v x 128 / 128 like R4: 1.5 = 192/128)'
                             % (n, v, f['item'], REFLECT_POWER_MAX))
    # V7 uniqueness across packages
    reuse = {p['row']['owner']: p['install'].get('picture_owner') for p in pkgs}
    for f, lo in (('name_index', 63), ('oq_name', 122), ('museum_record', 34), ('pic_slot', 245)):
        vs = [r[f] for r in rows]
        if len(set(vs)) != len(vs):
            E.append('duplicate %s %s' % (f, vs))
        for r in rows:
            if f == 'pic_slot' and _int(reuse.get(r['owner'])):     # P2.9: declared reuse of a vanilla picture set
                if r[f] != reuse[r['owner']] - 1:
                    E.append('owner %d: install.picture_owner %d needs pic_slot %d (= that owner - 1), not %d' % (
                        r['owner'], reuse[r['owner']], reuse[r['owner']] - 1, r[f]))
                continue
            if r[f] < lo:
                E.append('owner %d: %s %d < %d (vanilla range)' % (r['owner'], f, r[f], lo))
    keys = [r['key'] for r in rows]
    if len(set(keys)) != len(keys):
        E.append('duplicate keys %s' % keys)
    tci = [p['install'].get('title_call_index') for p in pkgs if p['install'].get('title_call_index') is not None]
    if len(set(tci)) != len(tci):
        E.append('duplicate title_call_index %s' % tci)
    # V13 (P2.7 #17): title-call callers (rowgen D13 generator): index = 34 + position among the roster packages with
    # install.title_call (owner order); 2-letter caller key in the file names, days unique and from the free pool
    callers = [p for p in sorted(pkgs, key=lambda p: p['row']['owner']) if p['install'].get('title_call')]
    if len(callers) > TITLE_CALLERS_MAX:
        E.append('%d packages with a title call > %d (string room of the caller tables, P2.7)' % (len(callers), TITLE_CALLERS_MAX))
    tdays = {}
    for k, p in enumerate(callers):
        n, tc = p['package'], p['install']['title_call']
        if not isinstance(tc, dict) or set(tc) - {'sqe', 'ddd', 'days'} or 'sqe' not in tc or 'days' not in tc:
            E.append('%s: install.title_call must be {sqe, ddd, days}' % n)
            continue
        names = [tc['sqe']] + ([tc['ddd']] if tc.get('ddd') is not None else [])
        bad = [x for x in names if not (isinstance(x, str) and re.fullmatch(r'title_[a-z0-9]{2}_(SQE|DDD)', x))]
        if bad:
            E.append('%s: install.title_call file stems %s must be title_<xx>_SQE / title_<xx>_DDD' % (n, bad))
        elif n not in GRANDFATHERED and not p['placeholder'] and tc['sqe'][6:8] in TITLE_VANILLA_KEYS:
            E.append('%s: title-call key "%s" is a vanilla caller' % (n, tc['sqe'][6:8]))
        dd = tc['days']
        if not isinstance(dd, list) or not all(_int(d) and 1 <= d <= 31 for d in dd) or len(set(dd)) != len(dd):
            E.append('%s: install.title_call.days %r must be unique days 1..31' % (n, dd))
            continue
        for d in dd:
            if d in tdays:
                E.append('title-call day %d used by %s and %s' % (d, tdays[d], n))
            tdays[d] = n
            if n not in GRANDFATHERED and d not in TITLE_FREE_DAYS:
                W.append('%s: title-call day %d takes a vanilla caller\'s only day (free second days: %s; Mat decides)' % (
                    n, d, ', '.join(map(str, TITLE_FREE_DAYS))))
        ti = p['install'].get('title_call_index')
        if ti is not None and ti != 34 + k:
            W.append('%s: install.title_call_index %r is informational; this roster gives caller index %d' % (n, ti, 34 + k))
    # V14 (P2.7 #16): QB / select grid rows: 33 rows + at most one appended row (34 cells per page). P3.2 (Mat M3):
    # page 1 stays as it is (the one appended row = an owner <= 34); owners >= 35 always go on page 2 (P3.5), in owner
    # order, so a pack never moves when other packs come and go
    ga = [p['package'] for p in pkgs if p['install'].get('qb_row') == 'append' and p['row']['owner'] < PHASE3_FIRST]
    if len(ga) > GRID_APPEND_ROWS:
        E.append('install.qb_row "append" in %d packages %s with owner <= 34: grid page 1 has room for %d (34 cells; '
                 'owners >= 35 go on page 2)' % (len(ga), ga, GRID_APPEND_ROWS))
    g2 = [p['package'] for p in pkgs if p['row']['owner'] >= PHASE3_FIRST]
    if len(g2) > GRID_PAGE_CELLS - GRID_PAGE2_SPECIALS:
        E.append('grid page 2: %d packages > %d cells (%d specials)' % (len(g2), GRID_PAGE_CELLS - GRID_PAGE2_SPECIALS,
                                                                       GRID_PAGE2_SPECIALS))
    for p in pkgs:
        q = p['install'].get('qb_row')
        if _int(q) and q == 32:
            E.append('%s: install.qb_row 32 is the random cell (reserved)' % p['package'])
        if p['row']['owner'] >= PHASE3_FIRST and p['install'].get('jukebox_group') is True and 'menu_lists' not in caps:
            # P3.7 finding (2026-10-23): the Jukebox voice-load array is 35 x 12 B at scene +0xDBC, indexed by owner
            # (FUN_088A3C98): a voice group for an owner >= 35 would read past it until the array moves (after P3.8)
            E.append('[Phase 3 P3.7] %s: install.jukebox_group true for owner %d: the Jukebox voice array ends at '
                     'owner 34 (notes/phase3/P3.7-menu-lists.md)' % (p['package'], p['row']['owner']))
        if p['row']['owner'] >= PHASE3_FIRST:   # P3.2: page-2 owners take no page-1 row, list entry or panel cell
            for k, where in (('qb_row', 'grid page 2 (Mat M3)'), ('select_panel_pos', 'Characters panel page 2 (Mat M6)')):
                v = p['install'].get(k)
                if v is not None and v != 'append':
                    E.append('%s: owner %d install.%s %r: owners >= %d go on %s, "append" (or leave it out)' % (
                        p['package'], p['row']['owner'], k, v, PHASE3_FIRST, where))
        u = p['install'].get('uicn')
        if u is not None and not (isinstance(u, list) and all(_int(x) and 0 <= x <= 0xFFFF for x in u)):
            E.append('%s: install.uicn must be a list of icon ids' % p['package'])
    if sum(len(p.get('scale', [])) for p in pkgs) > SCALE_MAX:
        E.append('items.scale: %d entries over all packages > the module table (%d)' % (
            sum(len(p.get('scale', [])) for p in pkgs), SCALE_MAX))
    for what, getter in (('item', lambda p: p['items']), ('objentry id', lambda p: p['install'].get('objentry_ids', []))):
        seen = {}
        for p in pkgs:
            for x in getter(p):
                if x in seen:
                    E.append('%s %d used by %s and %s' % (what, x, seen[x], p['package']))
                seen[x] = p['package']
    # V8 record slots (0-based friend-card slot index): DECIDED 2026-10-20 slot = 57 - owner (33 -> 24 = 25th card,
    # 34 -> 23 = 24th card), fixed per owner so it never moves when packs change (notes/phase2/P2.5-P2.7 §A.2);
    # friend-card limit = lowest installed slot index
    slots = sorted((r['record_slot'] for r in rows if r['record_slot']), reverse=True)
    if len(set(slots)) != len(slots):
        E.append('duplicate record_slot %s' % slots)
    for r in rows:
        if r['record_slot'] and r['record_slot'] != record_slot_rule(r['owner']):
            E.append('owner %d: record_slot %d must be %d (57 - owner for 33 / 34; the owner for 35+: P3.8 packed '
                     'save)' % (r['owner'], r['record_slot'], record_slot_rule(r['owner'])))
    rec_owners = [r['owner'] for r in rows if r['record_slot']]
    if rec_owners and min(r2_card(o) for o in rec_owners if o <= OWNER_CEILING) < 8:
        E.append('friend-card cap below 8 (8 cards can be locked): highest record owner too high')
    # V8b (P2.5, 2026-10-21): the SRC1 save-record block (tools/pkg/engine/patches/p25_saves.py) needs a catch-up
    # marker per record owner; the save stats blocks hold owners 0..34 (35 = the totals row) -> records for 33..34 only;
    # record_legacy (marker 0 counts as a valid record) only for grandfathered packages (Sora's pre-marker saves)
    for p in pkgs:
        r, ins, n = p['row'], p['install'], p['package']
        if not r['record_slot']:
            if 'record_mark' in ins or ins.get('record_legacy'):
                E.append('%s: install.record_mark / record_legacy without RECORD_SLOT' % n)
            continue
        if r['owner'] > OWNER_LAST and 'save_v2' not in caps:   # P3.2: the package card (P3.8) lifts it
            E.append('[Phase 3 P3.8] %s: owner %d cannot have a save record on %s (the save stats blocks end at owner '
                     '34; the package card = P3.8)' % (n, r['owner'], eng_txt))
        if 'record_mark' not in ins:
            E.append('%s: RECORD_SLOT needs install.record_mark (catch-up marker, u8 1..255)' % n)
        if ins.get('record_legacy') is True and n not in GRANDFATHERED:
            E.append('%s: install.record_legacy is only for grandfathered packages (%s)' % (n, ', '.join(sorted(GRANDFATHERED))))
    # V9 OQ face-handle capacity
    oqf = [r['owner'] for r in rows if 'OQ_FACE' in r['features']]
    oq_ok = oq_face_owners(caps)
    bad = [o for o in oqf if o not in oq_ok]
    if bad:
        E.append('%sOQ_FACE on owners %s: the OQ face-handle list (OXT OQ_PAIR) has pairs for owners %s only' % (
            '[Phase 3 P3.3] ' if 'tables64' not in caps else '', bad,
            ', '.join(map(str, OQ_FACE_OWNERS)) if 'tables64' not in caps else '33..%d' % OWNER_MAX))
    # V10 flags (P2.6 map)
    fmap = load_flag_map()
    seen = {}
    for p in pkgs:
        for f in p['flags']:
            fl = f['flag']
            if fl in seen:
                E.append('flag %d used by %s and %s' % (fl, seen[fl], p['package']))
            seen[fl] = p['package']
            if not 0 <= fl <= 5119:
                E.append('%s: flag %d outside the save flag space 0..5119' % (p['package'], fl))
                continue
            if p['package'] not in GRANDFATHERED and not any(a <= fl <= b for a, b, _ in PACKAGE_FLAG_POOLS):
                E.append('%s: flag %d is outside the package flag pools (%s)' % (
                    p['package'], fl, ', '.join('%d-%d %s' % x for x in PACKAGE_FLAG_POOLS)))
            if fmap is None:
                continue
            if is_free(fmap, fl):
                continue
            cw = code_writers(fmap, fl)
            users = fmap['flags'].get(str(fl)) or []
            if f.get('reuse_vanilla') and not cw:
                W.append('%s: flag %d reuses a vanilla flag (%s); vanilla users: %s' % (
                    p['package'], fl, f['reuse_vanilla'], ', '.join(u['site'] for u in users[:3])))
            else:
                E.append('%s: flag %d is not free%s; users: %s' % (
                    p['package'], fl, ' and the game CODE writes it' if cw else '',
                    ', '.join('%s %s' % (u['kind'], u['site']) for u in users[:4])))
    if fmap is None:
        W.append('no tools/dlc/flag_map.json (P2.6): flags not checked against vanilla users')
    # V12 install-time row fields (P2.3 step 1, tools/pkg/rowgen.py; added 2026-10-20 by the P2.3 rowgen helper)
    re_, rw_ = rowgen_field_checks(pkgs)
    E += re_
    W += rw_
    # V11 disc checks (read-only)
    if disc:
        de, dw = disc_checks(pkgs, disc)
        E += de
        W += dw
    return E, W


# install.* fields read by tools/pkg/rowgen.py (owner_tables.json `rowgen` specs): name -> (check, what)
ROWGEN_FIELDS = {
    'manikin_name': (lambda v: _int(v) and 0 <= v <= 0xFFFF, 'u16 (default = name_index)'),
    'start_preset': (lambda v: _int(v) and -1 <= v < 0x7FFFFFFF, 'preset id or -1'),
    'labyrinth_icon': (lambda v: _int(v) and 0 <= v <= 0xFFFF, 'u16 picture id'),
    'records_icon': (lambda v: _int(v) and 0 <= v <= 0xFFFFFFFF, 'u32 picture id'),
    'unlock_row': (lambda v: v == 'append' or (_int(v) and v >= 0), 'row number or "append"'),
    'unlock_flag': (lambda v: _int(v) and 0 <= v <= 5119, 'save flag'),
    'costume_flags': (lambda v: isinstance(v, list) and len(v) == 2 and all(_int(x) and -1 <= x <= 5119 for x in v),
                      '2 x (save flag or -1)'),
    'seen_flag': (lambda v: _int(v) and 0 <= v <= 5119, 'save flag'),
    'qb_row': (lambda v: v == 'append' or (_int(v) and v >= 0), 'row number or "append"'),
    'qb_logo': (lambda v: _int(v) and 0 <= v <= 0xFFFF, 'u16'),
    'char_number': (lambda v: _int(v) and 0 <= v <= 0xFFFF, 'u16'),
    'select_panel_pos': (lambda v: v == 'append' or (_int(v) and v >= 0), 'list position or "append"'),
    'ex_page_row': (lambda v: v == 'append' or (_int(v) and v >= 0), 'row number or "append"'),
    'ex_page_texts': (lambda v: isinstance(v, list) and len(v) == 14 and all(_int(x) and -0x8000 <= x <= 0x7FFF for x in v),
                      '14 x i16'),
    'grwp_copy_owner': (lambda v: _int(v) and 1 <= v <= 32, 'vanilla owner 1..32'),
    'ablt_rows': (lambda v: _int(v) and v >= 0, 'count of added ablt rows'),
    'jukebox_group': (lambda v: isinstance(v, bool), 'true / false'),
}


# install.* fields read by tools/pkg/engine/patches/p23_lookups.py (P2.3 OXT tables; optional, default = vanilla)
OXT_FIELDS = {
    'records_append': (lambda v: isinstance(v, bool), 'true / false (true = this owner takes the Records list append '
                                                       'that vanilla gives Chaos, owner 23; at most one package)'),
    # P2.5 (2026-10-21): read by tools/pkg/engine/patches/p25_saves.py (EBOOT SRC1 save-record block)
    'record_mark': (lambda v: _int(v) and 1 <= v <= 255, 'u8 1..255 (catch-up marker at record +0x777; bump when the '
                                                         'chrl learning table changes)'),
    'record_legacy': (lambda v: isinstance(v, bool), 'true / false (true = a record with marker 0 counts as valid in the '
                                                      'friend-card migration; grandfathered packages only)'),
    # P2.9 (2026-10-22): a package that shows a VANILLA fighter's menu pictures instead of its own (test fighter,
    # palette swap). Then pic_slot = that owner - 1 (= the vanilla PIC_IDX) and no picture is added to any pack (the
    # menu scenes load at most 270 pictures at once and the Quick Battle scene has only 2 left with Sora:
    # notes/phase2/P2.9-build.md)
    'picture_owner': (lambda v: _int(v) and 1 <= v <= 32, 'vanilla owner 1..32 whose menu pictures are reused'),
}


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def oq_face_owners(caps):
    """owners that may carry OQ_FACE: the OXT OQ_PAIR pairs (33, 34), or 33..OWNER_MAX once the OQ_PAIR list grows with
    the 64-owner tables (P3.3)"""
    return tuple(range(33, OWNER_MAX + 1)) if 'tables64' in caps else OQ_FACE_OWNERS


def rowgen_field_checks(pkgs):
    """V12: types of the install-time row fields; flags must be the package's own; slots / ids unique"""
    E, W = [], []
    for p in pkgs:
        n, ins = p['package'], p['install']
        missing = [k for k in ROWGEN_FIELDS if k not in ins and k != 'manikin_name']
        if missing:
            W.append('%s: install fields missing for tools/pkg/rowgen.py (those tables are refused): %s' % (n, ', '.join(missing)))
        for k, (ok, what) in ROWGEN_FIELDS.items():
            if k in ins and not ok(ins[k]):
                E.append('%s: install.%s %r is not %s' % (n, k, ins[k], what))
        for k, (ok, what) in OXT_FIELDS.items():
            if k in ins and not ok(ins[k]):
                E.append('%s: install.%s %r is not %s' % (n, k, ins[k], what))
        own = {f['flag'] for f in p['flags']}
        for k in ('unlock_flag', 'seen_flag'):
            if _int(ins.get(k)) and ins[k] not in own:
                E.append('%s: install.%s %d is not in the package flags list' % (n, k, ins[k]))
    ra = [p['package'] for p in pkgs if p['install'].get('records_append') is True]
    if len(ra) > 1:
        E.append('install.records_append true in more than one package: %s (one Records append slot)' % ', '.join(ra))
    for k in ('unlock_row', 'qb_row', 'select_panel_pos', 'ex_page_row', 'labyrinth_icon', 'records_icon'):
        vs = [p['install'][k] for p in pkgs if _int(p['install'].get(k))]
        if len(set(vs)) != len(vs):
            E.append('duplicate install.%s %s' % (k, vs))
    return E, W


def disc_checks(pkgs, disc):
    """names and pictures must exist in the packs of a layout-A/R disc (placeholder packages: warnings only)"""
    sys.path.insert(0, SCRIPTS)
    sys.dont_write_bytecode = True
    from comb_patch import use_iso, pkg_offset, read_at  # noqa: E402
    from voice_text import KEY  # noqa: E402
    import spot33_menuart as MA  # noqa: E402  (scene picture runs)
    import spot33_oqslot as OQ  # noqa: E402  (full-name groups)
    import spot33_ownername as ON  # noqa: E402  (name-list groups)
    use_iso(disc)
    import comb_patch  # noqa: E402
    comb_patch.enable_extra_idx()      # 2026-10-22 P2.8: layout B / C discs list package files in EXTRA.IDX
    cache = {}

    def get(path):
        if path not in cache:
            try:
                st, sz = pkg_offset(path)
                with open(disc, 'rb') as f:
                    cache[path] = read_at(f, st, sz)
            except Exception as ex:                   # missing from this disc's index
                cache[path] = ex
        return cache[path]

    def group(path, gi):
        d = get(path)
        if isinstance(d, Exception) or d[:8] != b'mess pak':
            return None
        go, gs = struct.unpack_from('<II', d, 0x10 + 8 * gi)
        g = d[go:go + gs]
        n, = struct.unpack_from('<H', g, 0)
        offs = struct.unpack_from('<%dH' % (n + 1), g, 0)
        out = []
        for lid in range(1, n + 1):
            if offs[lid] == 0:
                out.append(None)
                continue
            p = offs[lid] * 2
            ln, = struct.unpack_from('<H', g, p)
            out.append(bytes(c ^ KEY[(2 * lid + 18 + j) % 32] for j, c in enumerate(g[p + 2:p + 2 + ln])))
        return out

    def pic_ok(packs, pid):
        for path in packs:
            b = get(path)
            if isinstance(b, Exception):
                continue
            cnt, base = struct.unpack_from('<HH', b, 0x0A)
            if base <= pid < base + cnt and struct.unpack_from('<II', b, 0x10 + 8 * (pid - base))[1] > 0:
                return True
        return False

    E, W = [], []
    for p in pkgs:
        r, n = p['row'], p['package']
        out = W if p['placeholder'] else E
        for texts, idx, what in ((ON.TEXTS, r['name_index'], 'name_index'), (OQ.TEXTS, r['oq_name'], 'oq_name')):
            for path, gi in texts.items():
                raws = group(path, gi)
                if raws is None:
                    W.append('%s: %s group %d unreadable on this disc' % (n, path, gi))
                elif idx >= len(raws) or raws[idx] is None:
                    out.append('%s: %s %d missing in %s group %d (%d entries)' % (n, what, idx, path, gi, len(raws)))
        for scene, (_, packs, _, bases) in MA.SCENES.items():
            for tag, base in bases.items():
                if tag in ('logo', 'art'):             # logo = base + 148, art = portrait: not registry fields
                    continue
                if not pic_ok(packs, base + r['pic_slot']):
                    out.append('%s: picture %s/%s %d (base 0x%x + %d) missing on the disc' % (
                        n, scene, tag, base + r['pic_slot'], base, r['pic_slot']))
    return E, W


# ---------------------------------------------------------------- CLI
def report(E, W):
    for w in W:
        print('  WARN  %s' % w)
    for e in E:
        print('  ERROR %s' % e)
    print('  %d error(s), %d warning(s)' % (len(E), len(W)))


def selftest(disc=None):
    ok = True
    sora = load_source(os.path.join(REGDIR, 'sora.json'))
    t34 = load_source(os.path.join(REGDIR, 'test34.json'))
    for name, pk in (('sora', [sora]), ('sora+test34', [sora, t34])):
        E, W = validate(pk, disc)
        b = build(pk)
        d = decode(b)
        # round trip: decoded rows -> sources -> bytes again
        back = []
        for row in d['rows']:
            src = next(p for p in pk if p['row']['owner'] == row['owner'])
            r2 = dict(row)
            for k in ('row_flags',):
                r2.pop(k)
            r2.pop('behaviours')
            r2.pop('scale')
            mine = [i for i, o in d['item_owner'].items() if o == row['owner']]
            back.append(dict(src, row=r2, behaviours=row['behaviours'], items=mine,
                             start=[i for i in d['start_owned'] if i in mine], scale=row['scale'],
                             fx=[f for f in d['item_fx'] if d['item_owner'].get(f['item']) == row['owner']]))
        same = build(back) == b
        print('%-12s EXTRA.REG %d B, rows %d, errors %d, warnings %d, round trip %s' % (
            name, len(b), len(d['rows']), len(E), len(W), 'OK' if same else 'MISMATCH'))
        ok &= same and not E
        for e in E:
            print('   ERROR', e)
    # P3.2 (2026-10-23): the throw-away Phase 3 fixtures test35 / test36 (copies of two vanilla fighters by owner
    # number, registry sources only). On the default engine (2.7.0) the only errors are the Phase 3 blockers of the
    # four unsafe features, for both owners; with every Phase 3 feature the roster validates clean and round-trips.
    t35 = load_source(os.path.join(REGDIR, 'test35.json'))
    t36 = load_source(os.path.join(REGDIR, 'test36.json'))
    p3 = [sora, t34, t35, t36]
    E, W = validate(p3, engine=(2, 7, 0))
    want = {(t, o) for f, t, err, _ in PHASE3 if err for o in (35, 36)}
    got = {(e.split(']')[0][len('[Phase 3 '):], int(e.split('owner ')[1].split()[0])) for e in E
           if e.startswith('[Phase 3 ') and 'needs' in e}
    w_sora = validate([sora], engine=(2, 7, 0))[1]   # Sora's two grandfathered flag-reuse warnings
    only = all(e.startswith('[Phase 3 ') for e in E) and all(w.startswith('[Phase 3 ') or w in w_sora for w in W)
    hit = only and want == got and len(E) == len(want) + 4      # + "cannot have a save record" + museum_record, x 2
    print('case %-34s %s' % ('P3: test35+36 on 2.7.0 = Phase 3 only', 'OK (%d errors, %d warnings)' % (len(E), len(W))
                             if hit else 'WRONG %s' % E))
    ok &= hit
    E, W = validate(p3, caps=PHASE3_ALL)
    b = build(p3)
    d = decode(b)
    hit = not E and W == w_sora and [r['owner'] for r in d['rows']] == [33, 34, 35, 36]
    print('case %-34s %s' % ('P3: test35+36, all Phase 3 features', 'OK (EXTRA.REG %d B)' % len(b) if hit else
                             'WRONG %s %s' % (E, W)))
    ok &= hit
    hit = (engine_caps((2, 7, 0)) == engine_caps(None) == frozenset() if not ENGINE_PHASE3 else True) and \
        engine_version('2.8.0') == (2, 8, 0) and engine_version((2, 7, 0)) == (2, 7, 0)
    print('case %-34s %s' % ('P3: engine versions / features', 'OK %s' % sorted(ENGINE_PHASE3.items()) if hit else 'WRONG'))
    ok &= hit
    cases = json.load(open(os.path.join(REGDIR, 'tests', 'cases.json')))
    for c in cases['cases']:
        srcs = {'sora': json.load(open(os.path.join(REGDIR, 'sora.json'))),
                'test34': json.load(open(os.path.join(REGDIR, 'test34.json'))),
                'test35': json.load(open(os.path.join(REGDIR, 'test35.json'))),
                'test36': json.load(open(os.path.join(REGDIR, 'test36.json')))}
        for pkg, path, value in c['set']:
            node = srcs[pkg]
            keys = path.split('.')
            for k in keys[:-1]:
                node = node[int(k)] if isinstance(node, list) else node[k]
            last = keys[-1]
            if isinstance(node, list):
                node[int(last)] = value
            elif isinstance(node.get(last), list) and len(node[last]) == 2 and isinstance(node[last][1], str):
                node[last] = [value, 'test case']      # sourced pair: replace the value, keep the shape
            else:
                node[last] = value
        pk = [load_source(srcs[x]) for x in c['packages']]
        cc = c.get('caps')                      # P3.2: "all" = every Phase 3 feature; a list = those; absent = 2.7.0
        E, _ = validate(pk, engine=(2, 7, 0), caps=PHASE3_ALL if cc == 'all' else frozenset(cc) if cc else None)
        hit = any(c['expect'] in e for e in E)
        print('case %-34s %s' % (c['name'], 'caught' if hit else 'MISSED (errors: %s)' % E))
        ok &= hit
    # file-level rules on a corrupted file
    b = bytearray(build([sora, t34]))
    b[-1] ^= 1
    ferr = file_checks(bytes(b))
    print('case %-34s %s' % ('file: corrupted byte -> sum', 'caught' if any('sum' in e for e in ferr) else 'MISSED'))
    ok &= any('sum' in e for e in ferr)
    b = bytearray(build([sora]))                # aux record of an owner without a row (module: bad section)
    h = struct.unpack_from(HDR_FMT, b, 0)
    b[h[14]] = 40
    body = b[h[2]:]
    struct.pack_into('<I', b, 0x38, sum(struct.unpack('<%dI' % (len(body) // 4), body)) & 0xFFFFFFFF)
    ferr = file_checks(bytes(b))
    hit = any('owner 40 has no row' in e for e in ferr)
    print('case %-34s %s' % ('file: aux record owner without row', 'caught' if hit else 'MISSED %s' % ferr))
    ok &= hit
    # flag ranges (P2.3): runs, sorted / overlap / empty / past 5119 / old header field
    rr = flag_ranges([888, 925, 1263, 1264, 1265, 1266, 1267, 1268, 1269, 1270, 3200])
    hit = rr == [(888, 1), (925, 1), (1263, 8), (3200, 1)]
    print('case %-34s %s' % ('flag ranges: runs of sora + test34', 'OK %s' % rr if hit else 'WRONG %s' % rr))
    ok &= hit
    for lab, words, zero, want in (('flag ranges: overlap', [888 | 2 << 16, 889 | 1 << 16], 0, 'overlapping'),
                                   ('flag ranges: unsorted', [925 | 1 << 16, 888 | 1 << 16], 0, 'not sorted'),
                                   ('flag ranges: empty run', [888], 0, 'empty'),
                                   ('flag ranges: past 5119', [5119 | 2 << 16], 0, 'past flag 5119'),
                                   ('flag ranges: old bitmap header', [888 | 1 << 16], 383, 'must be 0'),
                                   ('flag ranges: too many', [100 * k | 1 << 16 for k in range(17)], 0, '17 > 16')):
        ferr = frange_checks(words, zero)
        hit = any(want in x for x in ferr)
        print('case %-34s %s' % (lab, 'caught' if hit else 'MISSED %s' % ferr))
        ok &= hit
    # roster id header (P2.9b, E7): 0x48 header, same sections / rows / sum, id + abi round trip, old header untouched
    plain, ros = build([sora, t34]), build([sora, t34], roster=(0x89ABCDEF, 0x2F2EAE84))
    dp, dr = decode(plain), decode(ros)
    hp, hr = dict(dp['header']), dict(dr['header'])
    for k in ('rows_off', 'item_owner_off', 'item_fx_off', 'franges_off', 'aux_off', 'strings_off'):
        hr[k] -= HEADER_ROSTER - HEADER
    hit = (len(ros) == len(plain) + 8 and ros[HEADER_ROSTER:] == plain[HEADER:] and not file_checks(ros) and
           hr.pop('roster_id') == 0x89ABCDEF and hr.pop('stub_abi_hash') == 0x2F2EAE84 and hr.pop('header_size') == 0x48 and
           hp.pop('header_size') == 0x40 and hr == hp and dr['rows'] == dp['rows'] and 'roster_id' not in dp['header'])
    print('case %-34s %s' % ('roster header 0x48 round trip', 'OK' if hit else 'WRONG'))
    ok &= hit
    a = roster_id([('engine', 'a' * 64), ('sora-c', 'b' * 64)])
    hit = a == roster_id([('sora-c', 'b' * 64), ('engine', 'a' * 64)]) != roster_id([('engine', 'a' * 64)])
    print('case %-34s %s' % ('roster id order-free / roster-bound', 'OK %08x' % a if hit else 'WRONG'))
    ok &= hit
    print('SELFTEST', 'PASS' if ok else 'FAIL')
    return ok


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help', 'help'):
        print(__doc__)
        sys.exit(0 if a else 2)
    cmd = a.pop(0)
    if cmd not in ('build', 'validate', 'decode', 'selftest'):
        print('registry.py: unknown command %r (build | validate | decode | selftest | --help)' % cmd, file=sys.stderr)
        sys.exit(2)
    disc = None
    if '--disc' in a:
        i = a.index('--disc')
        disc = a[i + 1]
        del a[i:i + 2]
    engine = None                               # P3.2: the engine package the roster goes with (default packages/engine)
    if '--engine' in a:
        i = a.index('--engine')
        engine = a[i + 1]
        del a[i:i + 2]
    dry = '--dry' in a
    a = [x for x in a if x != '--dry']
    out = None
    if '-o' in a:
        i = a.index('-o')
        out = a[i + 1]
        del a[i:i + 2]
    if cmd == 'selftest':
        sys.exit(0 if selftest(disc) else 1)
    if cmd == 'decode':
        d = decode(open(a[0], 'rb').read())
        s = json.dumps(d, indent=1)
        if out and not dry:
            open(out, 'w').write(s + '\n')
            print('wrote', out)
        else:
            print(s)
        return
    pkgs = [load_source(x) for x in a]
    ev = engine_version(engine)
    E, W = validate(pkgs, disc, ev)
    print('validate %s%s, engine %s (Phase 3 features: %s)' % (
        ' + '.join(p['package'] for p in pkgs), ' (disc %s)' % os.path.basename(disc) if disc else '',
        '.'.join(map(str, ev)) if ev else 'none', ', '.join(sorted(engine_caps(ev))) or 'none'))
    report(E, W)
    if cmd == 'validate':
        sys.exit(1 if E else 0)
    if cmd != 'build':
        sys.exit('unknown command %s' % cmd)
    if E:
        sys.exit('not building: %d error(s)' % len(E))
    b = build(pkgs)
    decode(b)                                   # must pass the module's load rules
    print('EXTRA.REG %d bytes (%d rows)' % (len(b), len(pkgs)))
    if dry or not out:
        print('(dry: nothing written)' if dry else '(no -o: nothing written)')
        return
    open(out, 'wb').write(b)
    print('wrote', out)


if __name__ == '__main__':
    main()
