"""Phase 3 P3.3 (notes/phase3/P3.3-tables64.md): ENGINE TABLES FOR 64 OWNERS, the code-image side (engine 2.8.0).

In plain words: about 20 small "one row per fighter" tables of the game (names, start equipment, voice / name keys,
Opponent Info, Labyrinth face, Original Quest rows) and of our own engine (picture numbers, frames, Museum viewer,
Records icon, Original Quest faces) end at fighter number 34 or 35. Each place in the code that finds such a table
by its fixed address now reads the address from a POINTER SLOT instead. On the disc every slot holds the table's
usual address (so without the engine program the game reads exactly the tables it always read); the engine program
2.8.0 (tools/pkg/engine/extra/p3/) puts a 64-row copy of each table in its memory and writes the copy's address into
the slot. The rows of the copies come from the installer (EXTRA.REG "owner tables" section, built by otab_bytes()).
The save-record marks (P2.5) must work without the engine program, so they get 64-entry arrays in the EBOOT itself.

EBOOT layout (free words of the engine's code caves, all clean on every engine disc up to 2.7.0):
  0x089C2028  "OTP1" | u16 count, u16 version 1                         (TRI tail, P2.4-freed range)
  0x089C2030  SLOT[count] u32: the address the code uses for table n; on disc = the vanilla table (default)
  ...         H_PIC2 / H_PIC (picture-number helper: t1 = 2 x owner in, t1 = PIC_IDX[owner] out; t2, ra clobbered)
  ...         OQ_LIST default: the Original Quest face pairs of owners 33, 34 + a 0 terminator (installer data)
  ...         REC_MARK64 u8[64], REC_FLAGS64 u8[64] (installer data; read by PKG_REC / OQ has-record)
  0x089A8EBC  NAMEH (OXT spare): the owner -> name-index function body for owners 0..63
Sites (old = the engine 2.7.0 word, see SITES): every lui/addiu pair that builds a vanilla table's address becomes
lui/lw of its slot (same 2 words); the OXT readers call H_PIC / read their slot; the name function jumps to NAMEH;
the Original Quest face builder (OQ_BUILD) walks the OQ_LIST (slot) until 0 and stores handles through the face slot;
PKG_REC / OQ has-record use REC_MARK64 / REC_FLAGS64 and the bound 64. PANEL_SPRITE (Characters panel) is NOT moved
here: the panel page (P3.6) rewrites that block anyway; its readers never see an owner >= 35 before that.

  python3 -I tools/pkg/engine/patches/p33_tables.py --print          the edits vs the engine 2.7.0 words
  python3 -I tools/pkg/engine/patches/p33_tables.py --json OUT       the engine-package patch document (old = CLEAN)
  python3 -I tools/pkg/engine/patches/p33_tables.py --selfcheck      layout + site checks (clean dump, read only)
  python3 -I tools/pkg/engine/patches/p33_tables.py --sites          code_sites.json rows (p3_tables, p3_roster_data)
Read only on every disc.
"""
import glob
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
for _p in (os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/pkg'), os.path.join(ROOT, 'tools/dlc'), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from mips_asm import asm  # noqa: E402

SITE_ID = 'p3_tables'                                  # code_sites.json / owner_tables.json code-site id
ENGINE_270 = os.path.join(ROOT, 'packages/engine-2.7.0')
NOWN = 64                                              # OWNER_TABLE (registry.py): owners 0..63
# ------------------------------------------------------------------ EBOOT layout
OTP_VA = 0x089C2028
OTP_MAGIC = 0x3150544F                                 # "OTP1"
OTP_VERSION = 1
# 2.8.10: OTP2 = the second directory (same format, magic "OTP2"): entry k = slot OTP2_BASE + k. It replaces the dead
# EBOOT function FUN_0886FAC0 (54 words: no jal / j / data word / lui+addiu / lui+ori reference in any image and no
# branch into it from outside; census scratch deadfn.py); 2 + 30 words used, the last 22 stay as they are
OTP2_VA, OTP2_MAGIC, OTP2_BASE, OTP2_WORDS = 0x0886FAC0, 0x3250544F, 34, 54
# slot name, default VA (the address the game / engine code builds today), image of the table, stride, rows the
# image holds (0..n-1, as installed), source of the rows (see otab_bytes)
SLOTS = [
    ('T7', 0x089CF350, 'EBOOT', 4, 35, ('rowgen', 'scenario_names', 'row')),           # scenario names (D1)
    ('T8', 0x089CB7E8, 'EBOOT', 4, 35, ('rowgen', 'start_preset_table', 'row')),       # start preset index (D2)
    ('T9', 0x089D6CA8, 'EBOOT', 4, 35, ('rowgen', 'name_key_ptrs_eboot', 'eboot')),    # voice-file name keys (D5)
    ('T10A', 0x089EA3C0, 'OVL_MENU_APP', 4, 35, ('rowgen', 'menu_name_keys', 'A')),    # menu name keys A / B / C
    ('T10B', 0x089EC568, 'OVL_MENU_APP', 4, 35, ('rowgen', 'menu_name_keys', 'B')),
    ('T10C', 0x08B57FB8, 'OVL_MENU_APP', 4, 35, ('rowgen', 'menu_name_keys', 'C')),
    ('T11', 0x08AFBC68, 'OVL_BATTLE_APP', 4, 35, ('rowgen', 'battle_name_keys', 'battle')),
    ('T12', 0x08AFB6E8, 'OVL_BATTLE_APP', 8, 35, ('rowgen', 'opp_info_name', 'row')),  # Opponent Info names (D6)
    ('T13', 0x08B4173C, 'OVL_MENU_APP', 6, 35, ('rowgen', 'labyrinth_face', 'row')),   # Labyrinth face (D3)
    ('T14N', 0x08A544E0, 'OVL_MENU_APP', 4, 35, ('rowgen', 'oq_slot_tables', 'full_name')),
    ('T14B', 0x08A6B394, 'OVL_MENU_APP', 2, 35, ('rowgen', 'oq_slot_tables', 'banner')),
    ('T14P', 0x08A6CAD0, 'OVL_MENU_APP', 6, 35, ('rowgen', 'oq_slot_tables', 'party_row')),
    ('T14F', 0x08A54638, 'OVL_MENU_APP', 4, 36, ('image', None, None)),               # OQ face handles (runtime)
    ('PIC', 0x089A8B9C, 'EBOOT', 2, 36, ('oxt', 'PIC_IDX', None)),
    ('PFRAME', 0x089A8BE4, 'EBOOT', 2, 36, ('oxt', 'PARTY_FRAME', None)),
    ('SETUP', 0x089A8C2C, 'EBOOT', 2, 36, ('oxt', 'SETUP_OFF', None)),
    ('VIEW', 0x089A8C74, 'EBOOT', 2, 36, ('oxt', 'VIEWER_OWNER', None)),               # indexed by Museum record
    ('RECI', 0x089A8CBC, 'EBOOT', 4, 36, ('oxt', 'REC_ICON', None)),
    ('OQPAIR', None, 'EBOOT', 4, 3, ('oqlist', None, None)),                           # default = OQ_LIST below
    # P3.4 (notes/phase3/P3.4-unlock-list.md): the unlock table (20-B rows: owner, unlock flag, costume flags x2, SEEN
    # flag; -1 end). Rows on disc = up to the -1 end (variable); the copy = those rows + owners >= 35 + the -1 end.
    ('UNLOCK', 0x089D7BE0, 'EBOOT', 20, None, ('unlock', 'unlock_table', 'row')),
    # P3.4: the chrp load buffer (system.bin chrp is copied at load into a static 4,904-B buffer = exactly 34 rows of
    # 144 B; the next game variable follows at 0x09B4E7C8). The record = 9,216 zero bytes (room for 63 rows + the 8-B
    # head); the loader FUN_088B70EC copies into the slot's buffer and, on the static buffer, clamps to 34 rows.
    ('CHRP', 0x09B4D4A0, 'RAM', 36, 0, ('buffer', 256, None)),
    # P3.5 (notes/phase3/P3.5-grid-page2.md, engine 2.8.2): GRID = the select-grid row table the menu getter FUN_08A85ECC
    # returns (default: the GRD1 rows, page 1); the copy = the 34 page-1 rows + the page-2 rows (owners >= 35 and the
    # vanilla rows a package took, in owner order). HOOKS = the menu hook table (no EXTRA.REG record: the module
    # publishes its own table; default = the vanilla table in the menu block MB).
    ('GRID', 0x089C2148, 'EBOOT', 12, None, ('grid', 'qb_grid_rows', 'row')),
    ('HOOKS', 0x08A864D0, 'OVL_MENU_APP', 4, 0, ('hooks', None, None)),
    # P3.6 (engine 2.8.3): the face picture ids of the Characters panel per owner (u16 Customization, Shop, Artifacts);
    # read only by the module (no game reference: the default is any image address, here the hook table)
    ('PANELTEX', 0x08A864D0, 'OVL_MENU_APP', 6, None, ('paneltex', None, None)),
    # P3.7 (engine 2.8.3, notes/phase3/P3.7-menu-lists.md): the EX Mode page list (32-B rows: owner + 14 text ids, -1
    # end; 2 references in FUN_08B22EC0 / FUN_08B2308C) and the assist picker order (s16 owners, 0 end; 1 reference
    # in the picker builder, whose loop bound goes 35 -> 40 = its output arrays): copies = the installed rows + rows of
    # owners >= 34 that rowgen could not place + the end marker
    ('EXPAGE', 0x08B23F28, 'OVL_MENU_APP', 32, None, ('listrow', 'ex_mode_page', 'row')),
    ('ASSIST', 0x08AE45FA, 'OVL_MENU_APP', 2, None, ('listrow', 'assist_picker_order', 'row')),
    # P3.9 (engine 2.8.3): the eqpm (start-equipment presets) load buffer, like CHRP: system.bin eqpm is copied at load
    # into a static 16,136-B buffer (8 + 128 rows of 126 B; the clean file has 127 + Sora's 250 = 128); the loader
    # FUN_088BCB2C copies into the slot's buffer (module: 160 rows) and clamps to 128 rows at the default
    ('EQPM', 0x09B59AF8, 'RAM', 63, 0, ('buffer', 320, None)),     # 20,160 B = 8 + 159 rows (record stride 63 <= 64)
    # P3.9 (engine 2.8.4): the objentry load buffer (static 0x09AFEE58, 0x13D30 B = 8 + 1194 rows of 68 B; 1173
    # vanilla); module record 108,800 B (stride 64 x 1700) = 8 + 1599 rows. Loader FUN_08847158 rewritten (objentry_loader)
    ('OBJENTRY', 0x09AFEE58, 'RAM', 64, 0, ('buffer', 1700, None)),
]
OBJ_LOADER, OBJ_STATIC, OBJ_ROWS, OBJ_WORDS = 0x08847158, 0x09AFEE58, 1194, 51
EQPM_LOADER, EQPM_STATIC, EQPM_ROWS = 0x088BCB2C, 0x09B59AF8, 128
ALL_SLOTS = list(SLOTS) + [
    # 2.8.7 (S1 stage packs, notes/stages/S1-design.md): directory entry 28 = SAVEFN (2.8.5, the statistics function;
    # default ST_VAN, no record), then the four stage tables (records come with the stage packages, S2)
    ('SAVEFN', 0, 'EBOOT', 4, 0, ('hooks', None, None)),
    ('QBUNLOCK', 0x089D6F58, 'EBOOT', 12, 34, ('stages', 'unlock', None)),    # QB stage unlock list (bit, flag, map)
    ('QBDESC', 0x08AB2344, 'OVL_MENU_APP', 4, 0, ('stages', 'desc', None)),   # QB stage-list descriptor block
    ('MAPENTRY', 0x09B49220, 'RAM', 64, 0, ('stages', 'buffer', None)),       # mapentry.bin load buffer
    ('OQPIC', 0x08A58478, 'OVL_MENU_APP', 6, 35, ('stages', 'oqpic', None)),  # OQ editor stage pictures
    # 2.8.9 (S3, notes/stages/S3-design.md): entry 33 = the package stage-code list {SELF name, value} ... {0, 0};
    # default = the one00 value word of the vanilla code table (always 0 = an empty list)
    ('STGCODE', 0x089CAA14, 'EBOOT', 4, 0, ('stages', 'codes', None))]
# Engine package layouts (2026-10-23): 2.8.0 = P3.3 (19 slots, directory 19; the frozen packages/engine-2.8.0),
# 2.8.1 = P3.4 (+ the unlock table, directory 24 with 4 spare 0 slots for later Phase 3 tables). The EBOOT addresses
# after the directory move with its size, so the installer (rostergen p3 mode, the owner-tables section) must use
# the layout of the engine package it installs with: use(version) switches the module globals.
LAYOUTS = {'2.8.0': dict(nslots=19, ndir=19, unlock_refs=False, grid=False),
           '2.8.1': dict(nslots=21, ndir=24, unlock_refs=True, grid=False),
           # 2.8.2 = P3.5 grid page 2: + GRID / HOOKS (slots 21 / 22; same directory size, so every EBOOT address of
           # 2.8.1 stays), the menu block MB (hook table, trampolines, builder helpers) and the grid code sites
           '2.8.2': dict(nslots=23, ndir=24, unlock_refs=True, grid=True),
           # 2.8.3 = P3.6 / P3.7 / P3.9 (Phase 3 batch 2): + PANELTEX (slot 23, the Characters-panel face pictures per
           # owner and scene), the hook table at 24 words, the panel trampolines and call sites
           '2.8.3': dict(nslots=27, ndir=27, unlock_refs=True, grid=True, panel=True),
           # 2.8.4 = P3.9 objentry (notes/phase3/P3.9-capacity.md): REC_FLAGS64 moves into the old SRC1 u8[36] arrays
           # (unread since 2.8.0: PKG_REC / OQ has-record use the 64-entry arrays), so the directory grows to 32
           # entries (28 used: + OBJENTRY 27); the objentry loader FUN_08847158 is rewritten in place
           '2.8.4': dict(nslots=28, ndir=32, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                         zero_buffers=True),
           # 2.8.5 = P3.8 packed save (Mat Q-P38-1 (a)): R2PTR / RESET2 in the dead function FUN_088CB2C0, PKG_REC for
           # the packed layout, the statistics sites (notes/phase3/P3.8-save-v2.md)
           '2.8.5': dict(nslots=28, ndir=32, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                         zero_buffers=True, save_v2=True),
           # 2.8.6 = P3.7 Records list (notes/phase3/P3.7-menu-lists.md §5, census-records-list.md option C): the
           # entries after the W pointer in a bigger scene (64 entries), the sort / reverse / available lists in the
           # dead old entry region, the builder's appends = one loop over REC_LIST (installer data), rank badges 33..64;
           # + Battle Tips text bank (item 2b, census-battle-tips.md §3): id = byte + 256 x (row +1 >> 4);
           # + the Jukebox voice-load array for 64 owners (census-jukebox.md: after the W pointer, 11 words)
           '2.8.6': dict(nslots=28, ndir=32, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                         zero_buffers=True, save_v2=True, records=True, tips_bank=True, jukebox=True),
           # 2.8.7 = S1 stage packs (notes/stages/S1-design.md): directory 34 entries (ST_VAN / H_PIC / OQ_LIST /
           # REC_MARK64 +8 B), slots 28 SAVEFN (as 2.8.5), 29 QBUNLOCK, 30 QBDESC, 31 MAPENTRY, 32 OQPIC; the stage
           # table readers through them, the mapentry loader rewrite, preview helpers H_PREV / H_PREV2 (menu block)
           '2.8.7': dict(nslots=33, ndir=34, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                         zero_buffers=True, save_v2=True, records=True, tips_bank=True, jukebox=True, stages=True),
           # 2.8.8 = Mat 2026-10-23: the Records rank number is hidden for ranks 33+ (no badge art past 32): H_BADGE in
           # the old rank-table extension (P3.7-menu-lists.md §6)
           '2.8.8': dict(nslots=33, ndir=34, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                         zero_buffers=True, save_v2=True, records=True, tips_bank=True, jukebox=True, stages=True,
                         badge_hide=True),
           # 2.8.9 = S3 own stage codes (lookup FUN_088967E0 + entry 33 STGCODE, stage-row guard), the scene-2 stage
           # preview as base + base cell (H_PREV2), the Battle Tips list for 80 entries per category (scene move)
           '2.8.9': dict(nslots=34, ndir=34, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                         zero_buffers=True, save_v2=True, records=True, tips_bank=True, jukebox=True, stages=True,
                         badge_hide=True, stage_codes=True, prev2_off=True, tips_move=True, otb_max=48),
           # 2.8.10 = OTP2: a second pointer-slot directory (30 entries = slots 34..63) in the dead EBOOT function
           # FUN_0886FAC0, so new tables have room again (OTP1 is full since 2.8.9); S3 stage-code ALIAS (dead
           # FUN_0886F5D4): the stage controller, the replay description name and the per-stage rewards look up a
           # package code as its base stage's code (notes/stages/S3-design.md §5)
           '2.8.10': dict(nslots=34, ndir=34, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                          zero_buffers=True, save_v2=True, records=True, tips_bank=True, jukebox=True, stages=True,
                          badge_hide=True, stage_codes=True, prev2_off=True, tips_move=True, otb_max=48, otp2=30,
                          stage_alias=True),
           # 2.9.0 = the release candidate of the Phase 3 engine: the same words as 2.8.10 (no new feature, module p44 =
           # p43 code with ENGINE_VERSION 2.9.0; a project note, not published yet). Not the default (Mat).
           '2.9.0': dict(nslots=34, ndir=34, unlock_refs=True, grid=True, panel=True, rec_flags=0x089C2348,
                         zero_buffers=True, save_v2=True, records=True, tips_bank=True, jukebox=True, stages=True,
                         badge_hide=True, stage_codes=True, prev2_off=True, tips_move=True, otb_max=48, otp2=30,
                         stage_alias=True)}
# otb_max = the module's OTB_MAX (records per OTB1 section, the strings record included): 32 up to 2.8.8; 2.8.9: 48
# (S3 runtime 2026-10-24: 32 slot records + strings = 33 made the 2.8.9 module refuse the whole section)
OTB_MAX_DEFAULT = 32
# (2.8.3 directory 27 = the TRI tail exactly: REC_FLAGS64 ends at 0x089C2140 = GRD1; slots 24 / 25 = P3.7 EXPAGE /
# ASSIST, slot 26 = P3.9 EQPM)
CHRP_LOADER = 0x088B70EC                               # FUN_088B70EC (27 words; P3.4)
CHRP_STATIC, CHRP_STATIC_SIZE = 0x09B4D4A0, 8 + 34 * 144
CHRP_DST = 0x089D2034                                  # helper in the dead jump table's last 20 words (13 used)
LATEST = '2.9.0'
LAYOUT = None


def use(version):
    """select the layout of an engine package version (>= 2.8.0); returns the version used"""
    global SLOTS, SLOT, OTP_DIR_SLOTS, SLOT0, H_PIC2, H_PIC, OQ_LIST, REC_MARK64, REC_FLAGS64, LAYOUT, GRID_ON, ST_VAN
    v = version if version in LAYOUTS else max((k for k in LAYOUTS if tuple(map(int, k.split('.'))) <=
                                                tuple(map(int, str(version).split('.')))), default=None,
                                               key=lambda k: tuple(map(int, k.split('.'))))
    if v is None:
        raise ValueError('no P3 layout for engine %s' % version)
    L = LAYOUTS[v]
    SLOTS = ALL_SLOTS[:L['nslots']]
    SLOT = {s[0]: i for i, s in enumerate(SLOTS)}
    OTP_DIR_SLOTS = L['ndir']                          # directory size: slots after the last used one are 0 (spare)
    SLOT0 = OTP_VA + 8
    H_PIC2 = SLOT0 + 4 * OTP_DIR_SLOTS                 # 1 word: addiu t1,t1,2 then H_PIC
    H_PIC = H_PIC2 + 4                                 # 5 words
    OQ_LIST = H_PIC + 20                               # 3 words: pairs of owners 33, 34 + terminator 0
    REC_MARK64 = OQ_LIST + 12                          # u8[64]
    REC_FLAGS64 = L.get('rec_flags', REC_MARK64 + NOWN)   # u8[64] (2.8.4: in the old SRC1 arrays)
    ST_VAN = REC_MARK64 + NOWN                          # P3.8 (2.8.5): right after REC_MARK64 (2.8.7: + 8 B)
    GRID_ON = L['grid']
    LAYOUT = v
    if 'mb_layout' in globals():
        mb_layout()
    return v


use(LATEST)
TRI_TAIL_HI = 0x089C2140                               # GRD1 starts here (P2.7)
NAMEH = 0x089A8EBC                                     # OXT spare words 0x089A8EBC-0x089A8F0C (20)
OXT_SPARE_HI = 0x089A8F0C
OQ_BUILD = 0x089A8E2C                                  # the P2.3 helper (34 words, up to REC_HELP 0x089A8EB4)
OQ_BUILD_WORDS = 34
NAME_FN = 0x088D6254                                   # FUN_088D6254 (P2.3 generic owner -> name index)
OQ_OWNER0 = 33                                          # OQ_LIST / module copy rows start at owner 33


def hi(a):
    return ((a + 0x8000) >> 16) & 0xFFFF


def lo(a):
    v = a & 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def slot_va(name):
    i = SLOT[name]
    if i >= OTP2_BASE:                                  # 2.8.10: slots 34.. live in the OTP2 directory
        assert LAYOUTS[LAYOUT].get('otp2'), name
        return OTP2_VA + 8 + 4 * (i - OTP2_BASE)
    return SLOT0 + 4 * i


def slot_default(name):
    s = SLOTS[SLOT[name]]
    return OQ_LIST if name == 'OQPAIR' else ST_VAN if name == 'SAVEFN' else s[1]


def otp_block():
    """the OTP1 header + slot defaults (engine data, the same for every roster)"""
    d = bytearray(struct.pack('<IHH', OTP_MAGIC, OTP_DIR_SLOTS, OTP_VERSION) + b''.join(
        struct.pack('<I', slot_default(s[0])) for s in SLOTS) + bytes(4 * (OTP_DIR_SLOTS - len(SLOTS))))
    if LAYOUTS[LAYOUT].get('save_v2'):                  # P3.8 (2.8.5): entry SAVEFN = the vanilla statistics formula
        assert SAVEFN < OTP_DIR_SLOTS and (len(SLOTS) <= SAVEFN or SLOTS[SAVEFN][0] == 'SAVEFN')
        struct.pack_into('<I', d, 8 + 4 * SAVEFN, ST_VAN)
    return bytes(d)


# ------------------------------------------------------------------ images
_IMG = {}


def clean_images(path=None):
    import rostergen as RGN
    return RGN.clean_images(path)


def images270(clean=None):
    """{image: (clean bytes, 2.7.0 bytes, base)}: the clean images + every engine 2.7.0 patch word (old = clean)"""
    import rowgen as RG
    key = id(clean)
    if key in _IMG:
        return _IMG[key]
    clean = clean or clean_images()
    out = {}
    for img in RG.IMAGE_ORDER:
        base = RG.IMAGES[img][1]
        out[img] = [bytes(clean.img[img]), bytearray(clean.img[img]), base]
    for p in sorted(glob.glob(os.path.join(ENGINE_270, 'patches', '*.json'))):
        for e in json.load(open(p, encoding='utf-8'))['edits']:
            c, w, base = out[e['image']]
            o = int(e['va'], 16) - base
            if struct.unpack_from('<I', c, o)[0] != int(e['old'], 16):
                raise SystemExit('%s %s: engine 2.7.0 old word is not the clean word' % (os.path.basename(p), e['va']))
            struct.pack_into('<I', w, o, int(e['new'], 16))
    for img in out:
        out[img][1] = bytes(out[img][1])
    _IMG[key] = out
    return out


def word(imgs, img, va, which=1):
    b, base = imgs[img][which], imgs[img][2]
    return struct.unpack_from('<I', b, va - base)[0]


def words(imgs, img, va, n, which=1):
    return [word(imgs, img, va + 4 * i, which) for i in range(n)]


# ------------------------------------------------------------------ helpers (EBOOT)
def h_pic():
    """H_PIC2: t1 += 2 (callers that index PIC_IDX with owner - 1), then H_PIC: t1 = PIC_IDX[t1 / 2] through the PIC
    slot (s16, like every caller's lh). Clobbers t2 (the callers' own temporary) and ra (jal; every caller's function
    saves ra: selfcheck)."""
    s = slot_va('PIC')
    return ['addiu t1,t1,2',
            'lui t2,0x%x' % hi(s), 'lw t2,%d(t2)' % lo(s), 'addu t1,t1,t2', 'jr ra', 'lh t1,0(t1)']


def nameh():
    """FUN_088D6254 continued (entered by `j NAMEH` with a1 = owner < 64 in the jump's delay slot). Owners >= 64 ->
    owner 0; while the T7 slot still holds the vanilla table (no engine 2.8.0 copy) also owners >= 35 -> owner 0, exactly
    the vanilla rule. v0 = 0x089CC020[owner] (vanilla names, u32) unless owner >= 33, then the scenario-name row's
    first u16 through the T7 slot. Clobbers at, a0, a1, v0 (vanilla: a0, a1, v0; at is never live in compiled code
    across a call). Leaf, no stack."""
    s = slot_va('T7')
    t7 = SLOTS[SLOT['T7']][1]
    return ['movz a0,zero,a1',
            'lui at,0x%x' % hi(s), 'lw at,%d(at)' % lo(s),
            'lui v0,0x%x' % hi(t7), 'addiu v0,v0,%d' % lo(t7),
            'bne at,v0,L', 'sltiu a1,a0,35',
            'movz a0,zero,a1',
            'L:', 'sll a1,a0,2', 'addu at,at,a1', 'lhu at,0(at)',
            'lui v0,0x89d', 'addu v0,v0,a1', 'lw v0,-16352(v0)',
            'sltiu a0,a0,33', 'jr ra', 'movz v0,at,a0']


def chrp_loader():
    """FUN_088B70EC(a0 = chrp chunk, a1 = size), re-laid out: once (the chrp object's table pointer is 0), CHRP_DST
    picks the buffer (s0) and clamps, then memcpy(s0, chunk, size) and FUN_088B706C(object, s0) as before. Frame 16 B."""
    return ['addiu sp,sp,-16', 'sw s0,0(sp)', 'sw ra,4(sp)',
            'lui t0,0x89d', 'lw a3,29544(t0)', 'or a2,a1,zero', 'lw a3,0(a3)', 'or a1,a0,zero',
            'bne a3,zero,RET', 'nop',
            'jal 0x%08x' % CHRP_DST, 'nop',
            'jal 0x08935524', 'or a0,s0,zero',
            'lui a0,0x89d', 'lw a0,29544(a0)', 'jal 0x088b706c', 'or a1,s0,zero',
            'RET:', 'lw s0,0(sp)', 'lw ra,4(sp)', 'jr ra', 'addiu sp,sp,16']


def eqpm_loader():
    """FUN_088BCB2C(a0 = eqpm chunk, a1 = size), re-laid out in its own 26 words (P3.9): once (the eqpm object's table
    pointer 0x089D73B0 -> +0 is 0) memcpy into the EQPM slot's buffer (a0); at the static buffer (slot default = no
    module copy) a chunk of more than 128 rows is cut to 128 (count field + size), so nothing past the buffer is
    written; then the object's table pointer = the buffer (FUN_088BC700 with a non-zero buffer = one store; memcpy
    returns its destination in v0 and leaves t2 alone). Frame 16 B (ra only)."""
    s_ = slot_va('EQPM')
    return ['addiu sp,sp,-16', 'sw ra,4(sp)',
            'lui t0,0x89d', 'lw a3,0x73b0(t0)', 'or a2,a1,zero', 'lw a3,0(a3)', 'or a1,a0,zero',
            'bne a3,zero,RET', 'lui t1,0x%x' % hi(s_),
            'lw a0,%d(t1)' % lo(s_),
            'lui t1,0x%x' % hi(EQPM_STATIC), 'addiu t1,t1,%d' % lo(EQPM_STATIC),
            'bne a0,t1,COPY', 'lw t3,4(a1)',
            'sltiu t4,t3,%d' % (EQPM_ROWS + 1), 'bne t4,zero,COPY', 'ori t3,zero,%d' % EQPM_ROWS,
            'sw t3,4(a1)', 'ori a2,zero,%d' % (8 + 126 * EQPM_ROWS),
            'COPY:', 'jal 0x08935524', 'lui t2,0x89d',
            'lw t2,0x73b0(t2)', 'sw v0,0(t2)',
            'RET:', 'lw ra,4(sp)', 'jr ra', 'addiu sp,sp,16']


def objentry_loader():
    """FUN_08847158(a0 = archive or 0), rewritten in its own 51 words (P3.9, engine 2.8.4). Once (the objentry object
    0x089D4968 -> +0 is 0): buffer s0 = the OBJENTRY slot; archive 0 -> disc read of "objentry.bin" with the vanilla size
    0x13D30 (FUN_08862854, unchanged); else the member from the archive (FUN_08869AB4) copied into s0; at the static
    buffer (slot default = no module copy) a member of more than 1194 rows is cut to 1194 (size + the member's count
    field), so nothing past the buffer is written; then the object's table pointer = s0 (FUN_08846C24). Frame 16 B."""
    s_ = slot_va('OBJENTRY')
    return ['addiu sp,sp,-16', 'sw s0,0(sp)', 'sw s1,4(sp)', 'sw ra,8(sp)',
            'lui s1,0x89d', 'lw a2,0x4968(s1)', 'or a1,a0,zero', 'lw a2,0(a2)',
            'bne a2,zero,RET', 'lui t0,0x%x' % hi(s_),
            'lw s0,%d(t0)' % lo(s_),
            'bne a1,zero,ARC', 'lw t1,0x496c(s1)',
            'or a0,t1,zero', 'or a1,s0,zero', 'lui a2,1', 'addiu a2,a2,0x3d30', 'jal 0x08862854', 'ori a3,zero,1',
            'b SET', 'nop',
            'ARC:', 'or a0,a1,zero', 'or a2,t1,zero', 'jal 0x08869ab4', 'or a1,t1,zero',
            'beq v0,zero,RET', 'nop',
            'lw a2,8(v0)', 'lw a1,4(v0)',
            'lui t0,0x%x' % hi(OBJ_STATIC), 'addiu t0,t0,%d' % lo(OBJ_STATIC),
            'bne s0,t0,COPY', 'lui t1,1',
            'ori t1,t1,0x3d30', 'sltu t2,t1,a2',
            'beq t2,zero,COPY', 'ori t3,zero,%d' % OBJ_ROWS,
            'or a2,t1,zero', 'sw t3,4(a1)',
            'COPY:', 'jal 0x08935524', 'or a0,s0,zero',
            'SET:', 'lw a0,0x4968(s1)', 'jal 0x08846c24', 'or a1,s0,zero',
            'RET:', 'lw s0,0(sp)', 'lw s1,4(sp)', 'lw ra,8(sp)', 'jr ra', 'addiu sp,sp,16']


SAVE_CAVE, SAVE_CAVE_WORDS = 0x088CB2C0, 61            # dead FUN_088CB2C0 (P2.5: nothing calls it; R4's SORA_REC cave)


def r2ptr():
    """R2PTR(a0 = owner, a1 = 0 record / 1 statistics block) -> v0 = the address in the save (registry r2_rec /
    r2_stats). Leaf; clobbers t0-t3, v0 only. P = card 23's start (save + 0x37DE4). Owners 33 / 34: P + 0x10A8 x
    (34 - owner) + 0x10C (= card 57 - owner + 0x10C); 35 / 36: record P + 0x10A8 x (36 - owner) + 0x884 (the tail of
    card 24 / 23), statistics at P - 548 x (owner - 34); 37..61: block P - 1,096 - 2,460 x (owner - 36), the statistics
    1,912 B into it. (39 words: the base is built from P alone so RESET2 fits next to it.)"""
    return ['lui t0,0x89d', 'lw t0,0x712c(t0)', 'lui t1,0x3', 'addu t2,t0,t1', 'addiu t2,t2,0x7de4',
            'slti t1,a0,35', 'beq t1,zero,PK', 'li t1,34',
            'subu t1,t1,a0', 'li t3,0x10a8', 'mult t1,t3', 'mflo t1', 'addu v0,t2,t1', 'jr ra', 'addiu v0,v0,0x10c',
            'PK:', 'addiu t3,a0,-36', 'bgtz t3,GEN', 'li t1,548',
            'addiu t0,t3,2', 'mult t0,t1', 'mflo t0', 'bne a1,zero,RET0', 'subu v0,t2,t0',
            'li t1,0x10a8', 'subu t0,zero,t3', 'mult t0,t1', 'mflo t0', 'addu v0,t2,t0', 'jr ra', 'addiu v0,v0,0x884',
            'GEN:', 'li t1,2460', 'mult t3,t1', 'mflo t1', 'subu v0,t2,t1',
            'beq a1,zero,RET0', 'addiu v0,v0,-1096', 'addiu v0,v0,1912',
            'RET0:', 'jr ra', 'nop']


F_RESET_GAME = 0x088CBBB4                              # the game's record reset (P2.5 F_RESET)


def reset2(r2):
    """RESET2(a0 = record, a1 = owner): owners 35+ get their packed statistics block (548 B) zeroed (the free tails
    are not clean in real saves, P3.0) and then the vanilla start values through STATS(owner, kind 2) (the engine
    program sets them; without it the call is a no-op), then the game's record reset FUN_088CBBB4. Owners below 35
    go straight to the game's reset. Frame 16 B (the STATS call may reach C code)."""
    return ['slti t0,a1,35', 'bne t0,zero,0x%08x' % F_RESET_GAME, 'nop',
            'addiu sp,sp,-16', 'sw ra,0(sp)', 'sw a0,4(sp)', 'sw a1,8(sp)',
            'move a0,a1', 'jal 0x%08x' % r2, 'li a1,1',
            'addiu t2,v0,548', 'Z:', 'addiu t2,t2,-4', 'bne t2,v0,Z', 'sw zero,0(t2)',
            'lw a0,8(sp)', 'jal 0x%08x' % ST_TR, 'ori a3,zero,%d' % K_INIT,
            'lw a0,4(sp)', 'lw a1,8(sp)', 'lw ra,0(sp)', 'j 0x%08x' % F_RESET_GAME, 'addiu sp,sp,16']


def save_cave():
    """-> (words, R2PTR address, RESET2 address)"""
    a = asm(r2ptr(), SAVE_CAVE)
    rs = SAVE_CAVE + 4 * len(a)
    b = asm(reset2(SAVE_CAVE), rs)
    return a + b, SAVE_CAVE, rs


# ------------------------------------------------------------------ P3.8 statistics sites (engine 2.8.5)
# notes/phase3/P3.8-save-v2.md §6. Every place that builds a per-fighter statistics address (census-save-stats.md)
# calls STATS(a0 = owner, a1 = the vanilla base of that area, a2 = k, a3 = kind) through the trampoline ST_TR, which
# jumps to the function in directory entry SAVEFN (28). On the disc that entry = ST_VAN, the vanilla formula
# v0 = a1 + owner x (kind & 0xFFFF) + k x (kind >> 16) (so without the engine program every site computes exactly the
# old address, for every owner); the engine program 2.8.5 puts its own function there (owners 35..61 -> their packed
# block, owners without storage -> a scratch block with the start values; kinds 1 / 2 / 4 = totals / start values /
# read-only Records view). Kinds (a3):
K_S1, K_S2, K_S3W, K_S3B = 200, 0x30, 0x008C0004, 0x0D200060   # S1 row / S2 row / S3 word k / S3 block k
K_TOT, K_INIT, K_REC3 = 1, 2, 4                         # totals += package rows / start values / Records S3 words
SAVEFN = 28                                            # directory entry (2.8.4 spare)
# ST_VAN: 9 words right after REC_MARK64 (the old REC_FLAGS64 place, free since 2.8.4): 0x089C2114 on 2.8.5 / 2.8.6,
# 0x089C211C on 2.8.7 (directory 34); set by use()
ST_VAN_HI = 0x089C2140
ST_TR = CHRP_DST + 4 * 13                              # 4 words in the dead jump table after CHRP_DST (7 free)
ST_TR_HI = 0x089D2084


def st_van():
    """the vanilla STATS formula (leaf, t0 / t1 / v0, hi / lo)"""
    return ['andi t0,a3,0xffff', 'mult a0,t0', 'srl t1,a3,16', 'mflo t0', 'mult a2,t1', 'mflo t1',
            'addu v0,a1,t0', 'jr ra', 'addu v0,v0,t1']


def st_tr():
    s = SLOT0 + 4 * SAVEFN
    return ['lui t9,0x%x' % hi(s), 'lw t9,%d(t9)' % lo(s), 'jr t9', 'nop']


B_S1, B_S2, TOTALS, S3_W, S3_R = 0x08ADCFF4, 0x08ADD02C, 0x088B3060, 0x08902994, 0x089029D4
ARC_W, REC_TOP, REC_S3 = 0x089E9968, 0x08A3F58C, 0x08A3F75C


# ------------------------------------------------------------------ P3.7 Records list (engine 2.8.6)
# notes/phase3/census-records-list.md (option C). Scene S (factory FUN_08A3E334), W = S + 4, the W pointer at
# S + 0x2A14 = W + 0x2A10. New W layout: entries E = W + 0x2A14 (= S + 0x2A18, the first byte past the vanilla scene),
# REC_CAP x 0x10C; sort list L = W + 0x4B8 (64 x 16), reverse buffer W + 0x8B8 (64 x 16; was 32 x 16 on the stack of
# FUN_08A3F80C), available list W + 0xCB8 (64 x 8, walker cap 64): the old entry region 0x4B8..0x2637 is dead.
REC_CAP = 64
REC_E, REC_L, REC_SCR, REC_AV = 0x2A14, 0x4B8, 0x8B8, 0xCB8
REC_ALLOC = 0x2A18 + REC_CAP * 0x10C                   # 0x6D18
REC_RANK, REC_RANK_EXT = 0x08A406E4, 0x08A40724        # u16 rank badge anims: 32 vanilla + 32 (ranks 33..64)
REC_LIST, REC_LIST_HI = 0x08A40764, 0x08A40788         # u8 owners appended after the table loop, 0 = end (36 B)
REC_DATA_LO, REC_DATA_HI = REC_RANK_EXT, REC_LIST_HI   # (the dead icon table 0x08A40720[o]: REC_ICON / RECI since 2.7.0)
REC_VANILLA_APPENDS = (21, 22, 29, 25, 32)             # the builder's vanilla appends; then Chaos 23 (Mat M4: back)
REC_CHAOS = 23
REC_RANK_33 = 0x3F                                     # badge anim for ranks 33..64 (no anims past 0x3F known: runtime)
REC_WORDS = [  # (va, clean word, new word, what)
    (0x08A3E34C, 0x34042A18, 0x34040000 | REC_ALLOC, 'scene allocation (factory FUN_08A3E334)'),
    (0x08A3D6B0, 0x26B504B8, 0x26B50000 | REC_E, 'entries base (totals FUN_08A3D654)'),
    (0x08A3D7BC, 0x248604B8, 0x24860000 | REC_E, 'entries base (append FUN_08A3D790)'),
    (0x08A3D870, 0x249404B8, 0x24940000 | REC_E, 'entries base (builder table loop)'),
    (0x08A3DE60, 0x24A504B8, 0x24A50000 | REC_E, 'entries base (FUN_08A3DE24)'),
    (0x08A3E19C, 0x248404B8, 0x24840000 | REC_E, 'entries memset base (ctor)'),
    (0x08A3E1A4, 0x34062180, 0x34060000 | (REC_CAP * 0x10C), 'entries memset size'),
    (0x08A3F928, 0x26B504B8, 0x26B50000 | REC_E, 'entries base (sort fill)'),
    (0x08A3F99C, 0x26E404B8, 0x26E40000 | REC_E, 'entries base (sort fallback)'),
    (0x08A3D524, 0x24A52638, 0x24A50000 | REC_L, 'sort list base (row icon)'),
    (0x08A3E1B0, 0x24842638, 0x24840000 | REC_L, 'sort list memset base (ctor)'),
    (0x08A3ECC0, 0x25082638, 0x25080000 | REC_L, 'sort list base (detail line)'),
    (0x08A3F08C, 0x24A52638, 0x24A50000 | REC_L, 'sort list base (value bar)'),
    (0x08A3F8F8, 0x26E42638, 0x26E40000 | REC_L, 'sort list memset base (sort)'),
    (0x08A3F934, 0x26F72638, 0x26F70000 | REC_L, 'sort list base (sort fill)'),
    (0x08A3F9A4, 0x26E52638, 0x26E50000 | REC_L, 'sort list base (sort fallback)'),
    (0x08A3F9F0, 0x24A52638, 0x24A50000 | REC_L, 'sort list base (quicksort)'),
    (0x08A3FA44, 0x24842638, 0x24840000 | REC_L, 'sort list base (reverse out)'),
    (0x08A3FAB0, 0x24842638, 0x24840000 | REC_L, 'sort list base (reverse back)'),
    (0x08A3E1B8, 0x34060200, 0x34060000 | (REC_CAP * 16), 'sort list memset size (ctor)'),
    (0x08A3F904, 0x34060200, 0x34060000 | (REC_CAP * 16), 'sort list memset size (sort)'),
    (0x08A3D760, 0x8CC82838, 0x8CC80000 | REC_AV, 'available list reader (FUN_08A3D748)'),
    (0x08A3D810, 0x24842838, 0x24840000 | REC_AV, 'walker buffer (builder)'),
    (0x08A3D80C, 0x34050023, 0x34050000 | REC_CAP, 'walker cap 35 -> 64'),
    (0x08A3FA3C, 0x27A60070, 0x24860000 | REC_SCR, 'reverse buffer out: sp + 0x70 -> W + 0x8B8'),
    (0x08A3FA9C, 0x03A52821, 0x00852821, 'reverse buffer back: addu a1,sp,a1 -> addu a1,a0,a1'),
    (0x08A3FAA0, 0x24A50060, 0x24A50000 | (REC_SCR - 16), 'reverse buffer back: + 0x60 -> + (0x8B8 - 16)')]
REC_LOOP = 0x08A3D8B0                                  # the 6 appends (18 words) -> one loop over REC_LIST


H_BADGE = REC_RANK_EXT                                 # 2.8.8: 16 words (the u16 anims of ranks 33..64 are not needed)
BADGE_CALL = 0x08A3D574                                # FUN_08A3D49C: the call of 0x088D9F5C (badge anim; a2 = 1 set in its delay slot)
BADGE_RET0 = 0x08A430B8                                # FUN_08A430B8 = an empty function returning 0 (a near return)


def h_badge():
    """H_BADGE (2.8.8, Mat: hide the rank number for ranks 33+): in a0 = the row's badge element, a1 = the anim, s4 =
    the rank index (scroll + row). Element flag 0x4000 (hidden) = rank index >= 32, refreshed by FUN_088D9D24 (a leaf:
    keeps a0 / t1-t3); shown badges then get their anim (FUN_088D9F5C, a2 = 1) as before, hidden ones none."""
    return ['move t2,ra', 'move t1,a1', 'lhu t0,0x20(a0)', 'slti a3,s4,32', 'xori a3,a3,1', 'sll a3,a3,14',
            'andi t0,t0,0xbfff', 'or t0,t0,a3', 'sh t0,0x20(a0)', 'jal 0x088d9d24', 'move t3,a3',
            'move ra,t2', 'bne t3,zero,0x%08x' % BADGE_RET0, 'move a1,t1', 'j 0x088d9f5c', 'ori a2,zero,1']


def rec_loop():
    return ['lui s1,0x%x' % hi(REC_LIST), 'addiu s1,s1,%d' % lo(REC_LIST), 'lbu a1,0(s1)',
            'L:', 'beq a1,zero,0x08a3d8f8', 'addiu s1,s1,1', 'jal 0x08a3d790', 'or a0,s0,zero',
            'b L', 'lbu a1,0(s1)']


def rec_list(pkgs=()):
    """REC_LIST bytes: the vanilla appends, Chaos, every installed package owner with a save record (RECORD_SLOT) or
    install.records_append, then 0"""
    own = sorted({p['row']['owner'] for p in pkgs if 'RECORD_SLOT' in p['row']['features'] or
                  p['install'].get('records_append')})
    b = bytes(list(REC_VANILLA_APPENDS) + [REC_CHAOS] + own + [0])
    if len(b) > REC_LIST_HI - REC_LIST:
        raise SystemExit('REC_LIST %d B > %d' % (len(b), REC_LIST_HI - REC_LIST))
    return b + bytes(REC_LIST_HI - REC_LIST - len(b))


def records_roster(pkgs):
    """[(image, va, bytes)] P3.7 installer data (rostergen p3 mode, engine >= 2.8.6)"""
    if not LAYOUTS[LAYOUT].get('records'):
        return []
    return [('OVL_MENU_APP', REC_LIST, rec_list(pkgs))]


def records_sites(imgs):
    M = 'OVL_MENU_APP'
    S = []
    for va, cw, nw, what in REC_WORDS:
        if word(imgs, M, va, 0) != cw:
            raise SystemExit('Records site 0x%08X: clean word %08x, census %08x' % (va, word(imgs, M, va, 0), cw))
        S.append(('P3.7 Records %s' % what, M, va, words(imgs, M, va, 1), [nw], 'code'))
    lw = asm(rec_loop(), REC_LOOP)
    S.append(('P3.7 Records builder appends -> loop over REC_LIST', M, REC_LOOP, words(imgs, M, REC_LOOP, 18),
              lw + [0] * (18 - len(lw)), 'code'))
    if LAYOUTS[LAYOUT].get('badge_hide'):              # 2.8.8 (Mat): ranks 33+ show no number: H_BADGE here
        hb = asm(h_badge(), H_BADGE)
        S.append(('P3.7 Records H_BADGE (rank 33+ badge hidden; old rank-table extension)', M, H_BADGE,
                  words(imgs, M, H_BADGE, 16), hb, 'helper'))
        S.append(('P3.7 Records badge call -> H_BADGE', M, BADGE_CALL, words(imgs, M, BADGE_CALL, 1),
                  asm(['jal 0x%08x' % H_BADGE], BADGE_CALL), 'code'))
    else:
        ext = struct.pack('<32H', *([REC_RANK_33] * 32))
        S.append(('P3.7 Records rank badges 33..64', M, REC_RANK_EXT, words(imgs, M, REC_RANK_EXT, 16),
                  list(struct.unpack('<16I', ext)), 'data'))
    # (REC_LIST itself is installer data: rostergen writes it on every layout-C install, also for an empty roster)
    return S


# ------------------------------------------------------------------ Battle Tips text bank (engine 2.8.6)
# notes/phase3/census-battle-tips.md §3: FUN_088FD4C4 copies a manual_param row into the scene entry E (a1): the high
# nibble of row +1 (zero in every clean row) = the text bank: title / page ids = byte + 256 x bank, sub-list = the low
# nibble. Bank 0 = the vanilla ids. 23 words after the patch (0x088FD65C..0x088FD6B4) are skipped (spare).
TIPS_VA, TIPS_PAGE = 0x088FD620, 0x088FD6F0
TIPS_SPARE = (0x088FD65C, 0x088FD6B8)


def tips_bank():
    d = TIPS_D if LAYOUTS[LAYOUT].get('tips_move') else 0    # 2.8.9: the entries moved +0x1100
    return ['lw a0,8(s0)', 'addu a0,a0,s3', 'lbu t2,1(a0)', 'andi a2,t2,0xf', 'sb a2,%d(a1)' % (27 + d), 'srl t2,t2,4',
            'sll t2,t2,8', 'lh a2,2(a0)', 'sh a2,%d(a1)' % (30 + d), 'sh zero,%d(a1)' % (32 + d), 'lbu a2,12(a0)',
            'addu a2,a2,t2', 'sh a2,%d(a1)' % (34 + d), 'b 0x088fd6b8', 'nop']


def tips_sites(imgs):
    E_ = 'EBOOT'
    w = asm(tips_bank(), TIPS_VA)
    return [('Battle Tips text bank FUN_088FD4C4 (sub-list / id / count / title)', E_, TIPS_VA,
             words(imgs, E_, TIPS_VA, len(w)), w, 'code'),
            ('Battle Tips text bank: page id = byte + bank x 256', E_, TIPS_PAGE, words(imgs, E_, TIPS_PAGE, 1),
             asm(['addu a1,t1,t2'], TIPS_PAGE), 'code')]


# ------------------------------------------------------------------ P3.7 Jukebox voice-load array (engine 2.8.6)
# notes/phase3/census-jukebox.md: the Museum Jukebox scene (factory FUN_08A37A7C, 0xF68 B) holds 35 x 12-B voice-load
# entries at W + 0xDBC, ending at the W pointer (S + 0xF64). New: 64 entries at W + 0xF64 (= S + 0xF68, past the
# vanilla scene) in a 0x1268-B scene; the EBOOT loader FUN_088A3A94 / teardown FUN_088A3C48 loop 64 times; loop 1
# stops at a negative T9 word (the word after the vanilla 35-row table + its 0 row is DAT_089D6D38, bit 31 always
# set by its only writer FUN_088A3CAC), so without the engine program the vanilla table is never read past its end.
JUKE_CAP = 64
JUKE_WORDS = [  # (image, va, clean, new, what)
    ('OVL_MENU_APP', 0x08A37A94, 0x34040F68, 0x34041268, 'scene allocation 0xF68 -> 0x1268 (FUN_08A37A7C)'),
    ('OVL_MENU_APP', 0x08A378B4, 0x26040DC0, 0x26040F68, 'ctor array base (S + 0xF68)'),
    ('OVL_MENU_APP', 0x08A378B8, 0x34050023, 0x34050040, 'ctor entry count 35 -> 64'),
    ('OVL_MENU_APP', 0x08A36680, 0x24840DBC, 0x24840F64, 'lookup base W + 0xF64'),
    ('OVL_MENU_APP', 0x08A37754, 0x24840DBC, 0x24840F64, 'teardown base W + 0xF64'),
    ('OVL_MENU_APP', 0x08A384C0, 0x24840DBC, 0x24840F64, 'loader base W + 0xF64'),
    ('EBOOT', 0x088A3B74, 0x00000000, 0x00803025, 'loader loop 1: or a2,a0,zero into the delay slot'),
    ('EBOOT', 0x088A3B78, 0x00803025, 0x04800013, 'loader loop 1: bltz a0 -> stop (the vanilla table end)'),
    ('EBOOT', 0x088A3BBC, 0x2A240023, 0x2A240040, 'loader loop 1 bound 35 -> 64'),
    ('EBOOT', 0x088A3C08, 0x2A040023, 0x2A040040, 'loader loop 2 bound 35 -> 64'),
    ('EBOOT', 0x088A3C78, 0x2A240023, 0x2A240040, 'teardown loop bound 35 -> 64')]


def jukebox_sites(imgs):
    S = []
    for img, va, cw, nw, what in JUKE_WORDS:
        if word(imgs, img, va, 0) != cw:
            raise SystemExit('Jukebox site 0x%08X: clean word %08x, census %08x' % (va, word(imgs, img, va, 0), cw))
        S.append(('P3.7 Jukebox %s' % what, img, va, words(imgs, img, va, 1), [nw], 'code'))
    return S


# ------------------------------------------------------------------ S1 stage tables (engine 2.8.7)
# notes/stages/S1-design.md, S1-census.md. (The plain lui/addiu readers are VANILLA_REFS rows above.)
QBD_PTRTAB = 0x164                                     # 0x08AB2344 (descriptor) + 0x164 = 0x08AB24A8 (cell -> map ptrs)
QBD_PREV, QBD_PREV2 = 0x30, 0xB0                       # u16[64] preview ids (scenes 1 / 2) in the QBDESC block
QB_MAPT = [(0x08AB1520, 0x08AB1524, 0x08AB1530, 'FUN_08AB1510 cell -> map id (selected cell)'),
           (0x08AB15EC, 0x08AB15F4, 0x08AB15FC, 'FUN_08AB15EC cell -> map id (cell, variant)')]
QB_PREV_SITES = (0x08AA4430, 0x08AA4718)               # scene 1: the picture-id sum and its 16-bit mask (FUN_08AA43EC / 46DC)
QB_PREV2_SITE = 0x08AA93C0                             # scene 2: the picture-id sum and the branch to 0x08AA93F4 (FUN_08AA9350)
H_PREV, H_PREV2 = 0x08A865F8, 0x08A86620               # menu block MB spare (after H_END + the 2.8.6 words)
MAPE_LOADER, MAPE_WORDS = 0x08897190, 43               # FUN_08897190 (mapentry.bin loader)
MAPE_STATIC, MAPE_ROWS_STATIC, MAPE_ROWS_MOD = 0x09B49220, 169, 255


def h_prev():
    """H_PREV (scene 1): in a2 = base + cell, v0 = cell; out a3 = the preview id (cells < 35: a2 & 0xFFFF as before;
    else PREV[cell] of the QBDESC block). t0 / t1 clobbered."""
    s_ = slot_va('QBDESC')
    return ['sltiu t0,v0,35', 'bne t0,zero,RET', 'andi a3,a2,0xffff', 'lui t1,0x%x' % hi(s_), 'lw t1,%d(t1)' % lo(s_),
            'sll t0,v0,1', 'addu t1,t1,t0', 'lhu a3,%d(t1)' % QBD_PREV, 'RET:', 'jr ra', 'nop']


def h_prev2():
    """H_PREV2 (scene 2): in a0 = cell, a2 = base; out a0 = the preview id, continues at 0x08AA93F4 (the vanilla
    join). t0 / t1 clobbered. 2.8.9 (prev2_off): PREV2[cell] is the BASE CELL, the id = base + base cell (so the
    scene's own base, not traced, never matters)."""
    s_ = slot_va('QBDESC')
    if LAYOUTS[LAYOUT].get('prev2_off'):
        return ['sltiu t0,a0,35', 'bne t0,zero,RET', 'addu t1,a2,a0', 'lui t1,0x%x' % hi(s_), 'lw t1,%d(t1)' % lo(s_),
                'sll t0,a0,1', 'addu t1,t1,t0', 'lhu t1,%d(t1)' % QBD_PREV2, 'addu t1,a2,t1',
                'RET:', 'j 0x08aa93f4', 'andi a0,t1,0xffff']
    return ['sltiu t0,a0,35', 'bne t0,zero,RET', 'addu t1,a2,a0', 'lui t1,0x%x' % hi(s_), 'lw t1,%d(t1)' % lo(s_),
            'sll t0,a0,1', 'addu t1,t1,t0', 'lhu t1,%d(t1)' % QBD_PREV2, 'RET:', 'j 0x08aa93f4', 'andi a0,t1,0xffff']


def mapentry_loader():
    """FUN_08897190(a0 = archive) rewritten in its 43 words (S1): once (the mapentry object *0x089D6C10 -> +0 is 0),
    the member "mapentry" (FUN_08869AB4, name *0x089D6C14) is copied into the MAPENTRY slot's buffer; on the static
    buffer (slot default = no module copy) a member of more than 169 rows is cut to 169 (size + the count field: the
    highest map ids go first), in the module buffer to 255 (ids 0..254); then the object's table = the buffer
    (FUN_08897124). Vanilla loaded nothing when the file did not fit."""
    s_ = slot_va('MAPENTRY')
    return ['addiu sp,sp,-16', 'sw s0,0(sp)', 'sw s1,4(sp)', 'sw ra,8(sp)',
            'beq a0,zero,RET', 'lui s0,0x89d',
            'lw a1,0x6c10(s0)', 'lw a1,0(a1)',
            'bne a1,zero,RET', 'lui a1,0x89d',
            'jal 0x08869ab4', 'lw a1,0x6c14(a1)',
            'beq v0,zero,RET', 'lui t0,0x%x' % hi(s_),
            'lw a2,8(v0)', 'lw a1,4(v0)', 'lw s1,%d(t0)' % lo(s_),
            'lui t1,0x%x' % hi(MAPE_STATIC), 'addiu t1,t1,%d' % lo(MAPE_STATIC),
            'li t3,%d' % MAPE_ROWS_STATIC, 'beq s1,t1,CHK', 'li t4,%d' % (8 + 92 * MAPE_ROWS_STATIC),
            'li t3,%d' % MAPE_ROWS_MOD, 'li t4,%d' % (8 + 92 * MAPE_ROWS_MOD),
            'CHK:', 'sltu t2,t4,a2', 'beq t2,zero,COPY', 'nop', 'move a2,t4', 'sw t3,4(a1)',
            'COPY:', 'jal 0x08935524', 'move a0,s1',
            'lw a0,0x6c10(s0)', 'jal 0x08897124', 'move a1,s1',
            'RET:', 'lw s0,0(sp)', 'lw s1,4(sp)', 'lw ra,8(sp)', 'jr ra', 'addiu sp,sp,16']


def stage_sites(imgs):
    M, E_ = 'OVL_MENU_APP', 'EBOOT'
    S = []
    sd = slot_va('QBDESC')
    for va_lui, va_use, va_load, what in QB_MAPT:
        lw_, uw, ld = word(imgs, M, va_lui), word(imgs, M, va_use), word(imgs, M, va_load)
        rx, rd = (lw_ >> 16) & 31, (uw >> 16) & 31
        if lw_ >> 26 != 0x0F or uw >> 26 != 0x09 or ((lw_ & 0xFFFF) << 16) + lo(uw & 0xFFFF) != 0x08AB24A8 or \
                ld >> 26 != 0x23 or ld & 0xFFFF:
            raise SystemExit('S1 %s: not lui / addiu 0x08AB24A8 / lw x,0(y)' % what)
        S.append(('S1 %s lui' % what, M, va_lui, [lw_], [_lui(R[rx], hi(sd))], 'ref'))
        S.append(('S1 %s use (descriptor slot)' % what, M, va_use, [uw], asm(['lw %s,%d(%s)' % (R[rd], lo(sd), R[rx])], 0),
                  'ref'))
        S.append(('S1 %s pointer-table load + 0x164' % what, M, va_load, [ld], [ld | QBD_PTRTAB], 'ref'))
    for va in QB_PREV_SITES:
        old = words(imgs, M, va, 2)
        if old != [0x00C23021, 0x30C7FFFF]:
            raise SystemExit('S1 preview site 0x%08X: %s' % (va, old))
        S.append(('S1 QB preview (scene 1) 0x%08X -> H_PREV' % va, M, va, old,
                  asm(['jal 0x%08x' % H_PREV, 'addu a2,a2,v0'], va), 'code'))
    old = words(imgs, M, QB_PREV2_SITE, 2)
    if old != [0x00C42021, 0x1000000B]:
        raise SystemExit('S1 preview site 0x%08X: %s' % (QB_PREV2_SITE, old))
    S.append(('S1 QB preview (scene 2) -> H_PREV2', M, QB_PREV2_SITE, old,
              asm(['jal 0x%08x' % H_PREV2, 'nop'], QB_PREV2_SITE), 'code'))
    for va, src in ((H_PREV, h_prev()), (H_PREV2, h_prev2())):
        w = asm(src, va)
        S.append(('S1 %s (menu block)' % ('H_PREV' if va == H_PREV else 'H_PREV2'), M, va, words(imgs, M, va, len(w)), w,
                  'helper'))
    w = asm(mapentry_loader(), MAPE_LOADER)
    if len(w) > MAPE_WORDS:
        raise SystemExit('mapentry loader %d words > %d' % (len(w), MAPE_WORDS))
    S.append(('S1 mapentry loader FUN_08897190 (buffer from the MAPENTRY slot)', E_, MAPE_LOADER,
              words(imgs, E_, MAPE_LOADER, MAPE_WORDS), w + [0] * (MAPE_WORDS - len(w)), 'code'))
    return S


# ------------------------------------------------------------------ S2 stage packages: the slot records (installer)
# notes/stages/S2-design.md. A stage package (manifest kind "stage") names its map id (215..254) and a vanilla base
# map; the installer gives every installed stage the next stage bit (34.., dense, in map-id order; cell = bit + 1)
# and builds the four records from the installed images: QBUNLOCK (rows 0..33 as installed + the new rows + the -1
# end), QBDESC (descriptor block with self-pointers: cell rows, the 3 cell -> map tables, preview ids), OQPIC (rows +
# the new rows + the -2 end) and a MAPENTRY load buffer (ZERO, 255 rows).
QB_CELLS_VA, QB_MAP_VA = 0x08AB21A0, (0x08AB23A0, 0x08AB23E8, 0x08AB2430)
QB_PREVIEW_BASE = 0x708B                              # scene-1 preview id = 0x708B + cell (vanilla)
STAGE_BIT0, STAGE_BIT_MAX = 34, 62                    # bits 0..62: the stage list holds 64 bytes, the OQ list 64
STAGE_MAP_LO, STAGE_MAP_HI = 215, 254
MAPE_BUF_ROWS = (8 + 92 * MAPE_ROWS_MOD + 63) // 64   # ZERO record rows (stride 64) for 255 mapentry rows


def stage_plan(stages):
    """[(stage dict, bit, cell)] in map-id order; stage = the manifest's "stage" block + "id" """
    st = sorted(stages, key=lambda s_: s_['map_id'])
    ids = [s_['map_id'] for s_ in st]
    if len(set(ids)) != len(ids):
        raise SystemExit('stage packages: map id twice %s' % ids)
    for s_ in st:
        if not STAGE_MAP_LO <= s_['map_id'] <= STAGE_MAP_HI:
            raise SystemExit('stage %s: map id %d outside %d..%d' % (s_['id'], s_['map_id'], STAGE_MAP_LO, STAGE_MAP_HI))
    if STAGE_BIT0 + len(st) - 1 > STAGE_BIT_MAX:
        raise SystemExit('%d stage packages: the stage list holds %d' % (len(st), STAGE_BIT_MAX - STAGE_BIT0 + 1))
    return [(s_, STAGE_BIT0 + i, STAGE_BIT0 + i + 1) for i, s_ in enumerate(st)]


def stage_code_values(stages):
    """{stage id: code value} for the own-code stages (values 19..30 in map-id order; S3, engine >= 2.8.9)"""
    own = sorted((s_ for s_ in stages if s_.get('code')), key=lambda s_: s_['map_id'])
    codes = [s_['code'].lower() for s_ in own]
    if len(set(codes)) != len(codes):
        raise SystemExit('stage packages: a stage code twice %s' % codes)
    if len(own) > STAGE_CODE_V1 - STAGE_CODE_V0 + 1:
        raise SystemExit('%d own-code stages: music bits 19..30 hold %d' % (len(own), STAGE_CODE_V1 - STAGE_CODE_V0 + 1))
    if own and not LAYOUTS[LAYOUT].get('stage_codes'):
        raise SystemExit('own stage codes %s need engine >= 2.8.9' % codes)
    return {s_['id']: STAGE_CODE_V0 + i for i, s_ in enumerate(own)}


VANILLA_CODE_TABLE, VANILLA_CODES = 0x089CAA10, 20


def vanilla_code_values(work):
    """{code: value} of the vanilla code table (20 entries)"""
    import rowgen as RG
    E_, eb = work['EBOOT'], RG.IMAGES['EBOOT'][1]
    out = {}
    for i in range(VANILLA_CODES):
        ptr, val = struct.unpack_from('<Ii', E_, VANILLA_CODE_TABLE - eb + 8 * i)
        name = bytes(E_[ptr - eb:ptr - eb + 16]).split(b'\0')[0].decode('ascii').lower()
        out[name] = val
    return out


def vanilla_code_index(work):
    """{code: index in the vanilla code table} (2.8.10 ALIAS: the base name = table[index].name)"""
    import rowgen as RG
    E_, eb = work['EBOOT'], RG.IMAGES['EBOOT'][1]
    out = {}
    for i in range(VANILLA_CODES):
        ptr, = struct.unpack_from('<I', E_, VANILLA_CODE_TABLE - eb + 8 * i)
        out.setdefault(bytes(E_[ptr - eb:ptr - eb + 16]).split(b'\0')[0].decode('ascii').lower(), i)
    return out


def stage_tables(stages, work):
    """-> {slot name: (stride, bytes, flags[, rows])} for the stage slots (empty without stage packages)"""
    if not stages or 'QBUNLOCK' not in SLOT:
        return {}
    import rowgen as RG
    eb, mb = RG.IMAGES['EBOOT'][1], RG.IMAGES['OVL_MENU_APP'][1]
    E_, M_ = work['EBOOT'], work['OVL_MENU_APP']
    plan = stage_plan(stages)
    # QBUNLOCK
    o = slot_default('QBUNLOCK') - eb
    rows = []
    while struct.unpack_from('<i', E_, o)[0] != -1:
        rows.append(bytes(E_[o:o + 12]))
        o += 12
    if len(rows) != STAGE_BIT0:
        raise SystemExit('QBUNLOCK: %d installed rows (want %d: row index = bit)' % (len(rows), STAGE_BIT0))
    for s_, bit, cell in plan:
        rows.append(struct.pack('<iii', bit, s_.get('unlock_flag', -1), s_['map_id']))
    unl = b''.join(rows) + struct.pack('<iii', -1, 0, 0)
    # base cells (map table variant 0 -> cell)
    maps = [list(struct.unpack_from('<36h', M_, va - mb)) for va in QB_MAP_VA]
    cells = [struct.unpack_from('<iii', M_, QB_CELLS_VA - mb + 12 * c) for c in range(35)]
    desc = struct.unpack_from('<12I', M_, slot_default('QBDESC') - mb)
    blk = bytearray(0x5F0)
    struct.pack_into('<II', blk, 0, OTB_SELF_BASE | 0x2F0, 35 + len(plan))
    struct.pack_into('<10I', blk, 8, *desc[2:])
    prev = [QB_PREVIEW_BASE + c for c in range(64)]
    for v in range(3):
        struct.pack_into('<I', blk, QBD_PTRTAB + 4 * v, OTB_SELF_BASE | (0x170 + 0x80 * v))
    tabs = [m + [-1] * (64 - len(m)) for m in maps]
    crow = [bytes(struct.pack('<iii', *c)) for c in cells] + [bytes(12)] * 29
    oq_o = slot_default('OQPIC') - mb
    oq = []
    while struct.unpack_from('<h', M_, oq_o)[0] != -2:
        oq.append(bytes(M_[oq_o:oq_o + 6]))
        oq_o += 6
    oq_end = bytes(M_[oq_o:oq_o + 6])
    oq_by_map = {struct.unpack_from('<h', r)[0]: r for r in oq}
    for s_, bit, cell in plan:
        base = s_['base_map']
        if base not in maps[0][1:35]:
            raise SystemExit('stage %s: base map %d is not a Quick Battle stage' % (s_['id'], base))
        c0 = maps[0].index(base)
        prev[cell] = QB_PREVIEW_BASE + c0
        for v in range(3):
            tabs[v][cell] = s_['map_id']
        crow[cell] = struct.pack('<iii', cell, cells[c0][1], cells[c0][2])
        bo = oq_by_map.get(base)
        if bo is None:
            raise SystemExit('stage %s: base map %d has no Original Quest picture row' % (s_['id'], base))
        oq.append(struct.pack('<h', s_['map_id']) + bo[2:])
    struct.pack_into('<64H', blk, QBD_PREV, *prev)
    if LAYOUTS[LAYOUT].get('prev2_off'):                 # 2.8.9: scene 2 = its own base + the base cell
        struct.pack_into('<64H', blk, QBD_PREV2, *[p - QB_PREVIEW_BASE for p in prev])
    else:
        struct.pack_into('<64H', blk, QBD_PREV2, *prev)   # (2.8.7 / 2.8.8: scene 2 assumed to use 0x708B too)
    for v in range(3):
        struct.pack_into('<64h', blk, 0x170 + 0x80 * v, *tabs[v])
    blk[0x2F0:0x5F0] = b''.join(crow)
    oqb = b''.join(oq) + oq_end
    oqb += bytes(-len(oqb) % 6)
    out = {'QBUNLOCK': (12, unl, 0), 'QBDESC': (4, bytes(blk), OTB_SELF),
           'OQPIC': (6, oqb, 0), 'MAPENTRY': (64, b'', OTB_ZERO, MAPE_BUF_ROWS)}
    vals = stage_code_values(stages)
    if vals:                                             # S3 (2.8.9): STGCODE = {SELF name, value} ... {0, 0} + names
        van = vanilla_code_values(work)
        own = sorted((s_ for s_ in stages if s_.get('code')), key=lambda s_: s_['map_id'])
        for s_ in own:
            if s_['code'].lower() in van:
                raise SystemExit('stage %s: code %s is a vanilla stage code' % (s_['id'], s_['code']))
        n = len(own)
        words_b = bytearray(8 * (n + 1))
        names = b''
        vidx = vanilla_code_index(work)
        alias = LAYOUTS[LAYOUT].get('stage_alias')
        for i, s_ in enumerate(own):
            v = vals[s_['id']]
            if alias:                                   # 2.8.10: + the base code's vanilla table index << 8 (the game
                b_ = s_.get('base_code', '').lower()     # uses only v & 31 (music) and v < 19 (save rows))
                if b_ not in vidx:
                    raise SystemExit('stage %s: base code %r is not a vanilla stage code' % (s_['id'], b_))
                v |= vidx[b_] << 8
            struct.pack_into('<Ii', words_b, 8 * i, OTB_SELF_BASE | (8 * (n + 1) + len(names)), v)
            names += s_['code'].lower().encode('ascii') + b'\0'
        rec = bytes(words_b) + names + bytes(-len(names) % 4)
        out['STGCODE'] = (4, rec, OTB_SELF)
    return out


# ------------------------------------------------------------------ S3 own stage codes (engine 2.8.9)
# notes/stages/S3-census.md §5 / §4: FUN_088967E0 (code string -> value: stats row + music bit) keeps the exact
# 20-entry vanilla scan, then scans the package list of directory entry 33 (STGCODE) to its NULL name; unknown -> -1.
# The battle stage-row site (FUN_08ADCFA0 0x08ADD060) writes rows only for values 0..18 (package codes and -1 skip:
# no per-stage statistics for own codes, and the vanilla -1 write into S2 row 34 is gone).
CODE_LOOKUP, CODE_LOOKUP_WORDS = 0x088967E0, 29
STAGE_ROW_SITE = 0x08ADD060
STAGE_CODE_V0, STAGE_CODE_V1 = 19, 30                  # package code values (music bits 19..30; 31 = unknown)


def code_lookup():
    s_ = slot_va('STGCODE')
    return ['addiu sp,sp,-16', 'sw s0,0(sp)', 'sw s1,4(sp)', 'sw s2,8(sp)', 'sw ra,12(sp)', 'or s0,a0,zero',
            'lui s1,0x89d', 'addiu s1,s1,-0x55f0', 'ori s2,zero,20',
            'L:', 'lw a1,0(s1)', 'beq a1,zero,OUT', 'addiu v0,zero,-1',
            'jal 0x0893585c', 'or a0,s0,zero', 'beq v0,zero,OUT', 'lw v0,4(s1)',
            'addiu s2,s2,-1', 'bne s2,zero,L', 'addiu s1,s1,8',
            'lui s1,0x%x' % hi(s_), 'lw s1,%d(s1)' % lo(s_), 'bne s1,zero,L', 'addiu v0,zero,-1',
            'OUT:', 'lw s0,0(sp)', 'lw s1,4(sp)', 'lw s2,8(sp)', 'lw ra,12(sp)', 'jr ra', 'addiu sp,sp,16']


def stage_row_guard():
    return ['sltiu t1,v0,19', 'beq t1,zero,0x08add08c', 'ori t1,zero,44', 'mult v0,t1', 'mflo a1', 'addu a1,s3,a1',
            'addiu a1,a1,0x22fc']


# Battle Tips list for TIPS_CAP entries per category (notes/phase3/census-tips-scene.md): entries move to scene +
# 0x111A (+0x1100), the marks into the dead old entry region (scene + 0x1C), a guard stops the list at TIPS_CAP
TIPS_CAP, TIPS_D, TIPS_MARK = 80, 0x1100, 0x1C
TIPS_ENT = [0x088FBB34, 0x088FBDA4, 0x088FBE10, 0x088FC390, 0x088FC39C, 0x088FC3A8, 0x088FC3DC, 0x088FC840, 0x088FC858,
            0x088FCF2C, 0x088FCFA4, 0x088FD100, 0x088FD134, 0x088FD1AC, 0x088FD348, 0x088FD554,
            0x088FD6EC, 0x088FD6FC, 0x088FD718, 0x088FD720,
            0x088FD75C, 0x088FD794, 0x088FD7C8, 0x088FD80C, 0x088FD830, 0x088FD880, 0x088FD8B0]
TIPS_MARKS = [0x088FC610, 0x088FC644, 0x088FC650, 0x088FC664, 0x088FC698, 0x088FC6A4, 0x088FC6B4, 0x088FC700,
              0x088FC714, 0x088FC754, 0x088FC768, 0x088FC7B0]
TIPS_MARK_BOUNDS = [0x088FC614, 0x088FC670, 0x088FC6BC, 0x088FC814]
TIPS_ENT_BOUND, TIPS_ALLOC, TIPS_GUARD = 0x088FD558, 0x088FD9E8, 0x088FD5E4


def _imm(w, v):
    return (w & 0xFFFF0000) | (v & 0xFFFF)


def tips_move_sites(imgs):
    E_ = 'EBOOT'
    S = []
    for va in TIPS_ENT:
        w = word(imgs, E_, va)
        if not 0x1A <= (w & 0xFFFF) <= 0x35:
            raise SystemExit('tips entry site 0x%08X: %08x' % (va, w))
        S.append(('Battle Tips entries +0x1100 (0x%08X)' % va, E_, va, [w], [_imm(w, (w & 0xFFFF) + TIPS_D)], 'code'))
    w = word(imgs, E_, TIPS_ENT_BOUND)
    assert w & 0xFFFF == 50
    S.append(('Battle Tips entry init bound 50 -> %d' % TIPS_CAP, E_, TIPS_ENT_BOUND, [w], [_imm(w, TIPS_CAP)], 'code'))
    w = word(imgs, E_, TIPS_ALLOC)
    assert w == 0x34051118
    S.append(('Battle Tips scene allocation 0x1118 -> 0x%X' % ((0x111A + 28 * TIPS_CAP + 3) & ~3), E_, TIPS_ALLOC, [w],
              [_imm(w, (0x111A + 28 * TIPS_CAP + 3) & ~3)], 'code'))
    for va in TIPS_MARKS:
        w = word(imgs, E_, va)
        assert (w & 0xFFFF) in (0x592, 0x594), hex(va)
        S.append(('Battle Tips marks -> scene + 0x1C (0x%08X)' % va, E_, va, [w],
                  [_imm(w, TIPS_MARK + (w & 0xFFFF) - 0x592)], 'code'))
    for va in TIPS_MARK_BOUNDS:
        w = word(imgs, E_, va)
        assert w & 0xFFFF == 50
        S.append(('Battle Tips marks bound 50 -> %d (0x%08X)' % (TIPS_CAP, va), E_, va, [w], [_imm(w, TIPS_CAP)], 'code'))
    g = asm(['slti a2,a1,%d' % TIPS_CAP, 'beq a2,zero,0x088fd8e8', 'sll a2,a1,5', 'sll a1,a1,2', 'subu a1,a2,a1',
             'addu a1,a0,a1', 'sh zero,%d(a1)' % (0x1C + TIPS_D), 'lw a0,8(s0)', 'addu a0,a0,s3', 'lb a0,0(a0)',
             'sb a0,%d(a1)' % (0x1A + TIPS_D)], TIPS_GUARD)
    S.append(('Battle Tips list guard (stop at %d entries)' % TIPS_CAP, E_, TIPS_GUARD, words(imgs, E_, TIPS_GUARD, 15),
              g + [0] * (15 - len(g)), 'code'))
    return S


def code_sites(imgs):
    E_, B_ = 'EBOOT', 'OVL_BATTLE_APP'
    w = asm(code_lookup(), CODE_LOOKUP)
    assert len(w) <= CODE_LOOKUP_WORDS, len(w)
    g = asm(stage_row_guard(), STAGE_ROW_SITE)
    return [('S3 stage-code lookup FUN_088967E0 (vanilla 20 + the STGCODE list)', E_, CODE_LOOKUP,
             words(imgs, E_, CODE_LOOKUP, CODE_LOOKUP_WORDS), w + [0] * (CODE_LOOKUP_WORDS - len(w)), 'code'),
            ('S3 stage-row guard FUN_08ADCFA0 (rows only for values 0..18)', B_, STAGE_ROW_SITE,
             words(imgs, B_, STAGE_ROW_SITE, len(g)), g, 'code')]


# 2.8.10 S3 ALIAS (dead FUN_0886F5D4, 45 words): ALIASCMP(a, b) = FUN_0893585C(alias(a), alias(b)); alias(s) = the
# vanilla code name of s's base stage when s is a package code of the STGCODE list (value word bits 8..15 = the base's
# vanilla table index), else s. Without stage packages (empty list) ALIASCMP = the plain compare.
ALIAS_VA, ALIAS_WORDS = 0x0886F5D4, 45
STRCMP_CI = 0x0893585C
ALIAS_SITES = [('OVL_BATTLE_APP', 0x08AFFBFC, 'stage controller FUN_08AFFBA4 (15-name table, row +0x20)'),
               ('EBOOT', 0x088D5214, 'replay description stage index FUN_088D51D0'),
               ('EBOOT', 0x088B2410 + 0x50, 'per-stage reward list FUN_088B2410 (system.bin brwd)')]


def alias_code():
    s_ = slot_va('STGCODE')
    return ['ALIASCMP:',
            'addiu sp,sp,-16', 'sw ra,12(sp)', 'sw s0,8(sp)',
            'jal ALIAS', 'or s0,a1,zero',
            'or a0,s0,zero', 'jal ALIAS', 'or s0,v0,zero',
            'or a1,v0,zero', 'or a0,s0,zero', 'lw s0,8(sp)', 'lw ra,12(sp)', 'j 0x%08x' % STRCMP_CI, 'addiu sp,sp,16',
            'ALIAS:',
            'addiu sp,sp,-16', 'sw ra,12(sp)', 'sw s0,8(sp)', 'sw s1,4(sp)', 'or s0,a0,zero',
            'lui s1,0x%x' % hi(s_), 'lw s1,%d(s1)' % lo(s_),
            'L:', 'lw a1,0(s1)', 'beq a1,zero,OUT', 'or v0,s0,zero',
            'jal 0x%08x' % STRCMP_CI, 'or a0,s0,zero',
            'bne v0,zero,L', 'addiu s1,s1,8',
            'lbu v0,-3(s1)', 'sll v0,v0,3', 'lui t0,0x%x' % hi(VANILLA_CODE_TABLE), 'addu v0,v0,t0',
            'lw v0,%d(v0)' % lo(VANILLA_CODE_TABLE),
            'OUT:', 'lw s1,4(sp)', 'lw s0,8(sp)', 'lw ra,12(sp)', 'jr ra', 'addiu sp,sp,16']


def alias_sites(imgs):
    E_ = 'EBOOT'
    w = asm(alias_code(), ALIAS_VA)
    assert len(w) <= ALIAS_WORDS, len(w)
    S = [('2.8.10 S3 ALIASCMP / ALIAS (dead FUN_0886F5D4)', E_, ALIAS_VA, words(imgs, E_, ALIAS_VA, len(w)), w, 'helper')]
    jal_old = 0x0C000000 | ((STRCMP_CI >> 2) & 0x3FFFFFF)
    jal_new = 0x0C000000 | ((ALIAS_VA >> 2) & 0x3FFFFFF)
    for img, va, lab in ALIAS_SITES:
        if word(imgs, img, va) != jal_old:
            raise SystemExit('alias site 0x%08X: not jal FUN_0893585C' % va)
        S.append(('2.8.10 ALIASCMP at the ' + lab, img, va, [jal_old], [jal_new], 'code'))
    return S


def otp2_block():
    n = LAYOUTS[LAYOUT]['otp2']
    d = [OTP2_MAGIC, n | OTP_VERSION << 16] + [0] * n
    for nm, *rest in SLOTS[OTP2_BASE:]:                   # slot defaults of the OTP2 slots (none yet)
        d[2 + SLOT[nm] - OTP2_BASE] = slot_default(nm)
    assert len(d) <= OTP2_WORDS
    return d


def otp2_sites(imgs):
    d = otp2_block()
    return [('2.8.10 OTP2 header + slot defaults (dead FUN_0886FAC0)', 'EBOOT', OTP2_VA, words(imgs, 'EBOOT', OTP2_VA, len(d)),
             d, 'data')]


def stat_sites():
    """(label, image, va, words) of the P3.8 statistics sites (sizes = the words they replace)"""
    T = 'jal 0x%08x' % ST_TR
    B, E_, M = 'OVL_BATTLE_APP', 'EBOOT', 'OVL_MENU_APP'
    out = [('P3.8 battle result S1 row (own fighter) FUN_08ADCFA0', B, B_S1, 7,
            ['addiu a1,s3,76', T, 'ori a3,zero,%d' % K_S1, 'or a1,v0,zero', 'or a2,s2,zero', 'nop', 'nop']),
           ('P3.8 battle result S2 row (opponent) FUN_08ADCFA0', B, B_S2, 8,
            ['lbu a0,0(a0)', 'addiu a1,s3,0x1c6c', T, 'ori a3,zero,%d' % K_S2, 'or a1,v0,zero', 'or a2,s2,zero',
             'or a3,s1,zero', 'nop']),
           ('P3.8 totals FUN_088B3060 (+ package rows, M9)', E_, TOTALS, 26,
            ['addiu sp,sp,-16', 'sw s0,0(sp)', 'or s0,a0,zero', 'sw s2,8(sp)', 'sw ra,12(sp)', 'addiu s2,s0,7000',
             'jal 0x088b2ed0', 'or a0,s2,zero', 'or a0,s0,zero',
             'L:', 'jal 0x088b2fe8', 'addiu s0,s0,200', 'or a0,s2,zero', 'jal 0x088b2f80', 'addiu a1,s0,-200',
             'bne s0,s2,L', 'or a0,s0,zero',
             'or a1,s2,zero', T, 'ori a3,zero,%d' % K_TOT,
             'lw s0,0(sp)', 'lw s2,8(sp)', 'lw ra,12(sp)', 'jr ra', 'addiu sp,sp,16']),
           ('P3.8 S3 block write FUN_08902994', E_, S3_W, 16,
            ['addiu sp,sp,-16', 'sw ra,0(sp)', 'sw a3,4(sp)', 'or t0,a1,zero', 'addiu a1,a0,0x1a8', 'or a0,a2,zero',
             'or a2,t0,zero', 'lui a3,0x%x' % (K_S3B >> 16), T, 'ori a3,a3,0x%x' % (K_S3B & 0xFFFF),
             'or a0,v0,zero', 'jal 0x08902a5c', 'lw a1,4(sp)', 'lw ra,0(sp)', 'jr ra', 'addiu sp,sp,16']),
           ('P3.8 S3 block read FUN_089029D4', E_, S3_R, 15,
            ['addiu sp,sp,-16', 'sw ra,0(sp)', 'sw a1,4(sp)', 'addiu a1,a0,0x1a8', 'or a0,a3,zero',
             'lui a3,0x%x' % (K_S3B >> 16), T, 'ori a3,a3,0x%x' % (K_S3B & 0xFFFF),
             'or a0,v0,zero', 'jal 0x08902b38', 'lw a1,4(sp)', 'lw ra,0(sp)', 'jr ra', 'addiu sp,sp,16']),
           ('P3.8 course result S3 word FUN_089E98B0 (div after the call)', M, ARC_W, 17,
            ['lw a0,12(s4)', 'lui a1,0x89d', 'lw a1,0x712c(a1)', 'lui a3,0x4', 'addiu a3,a3,-0x485c', 'addu a1,a1,a3',
             'or a2,s0,zero', 'lui a3,0x%x' % (K_S3W >> 16), T, 'ori a3,a3,0x%x' % (K_S3W & 0xFFFF),
             'or s0,v0,zero', 'lw a0,24(s4)', 'ori a1,zero,0xa', 'div a0,a1']),
           ('P3.8 Records reader FUN_08A3F518 S1 / S2 rows', M, REC_TOP, 21,
            ['sw a1,4(s0)', 'lui s1,0x89d', 'lw s4,0x712c(s1)', 'lui a1,0x1', 'addiu a1,a1,0xcec', 'addu s3,s4,a1',
             'addiu a1,s3,76', T, 'ori a3,zero,%d' % K_S1, 'or s2,v0,zero',
             'lw a0,0(s0)', 'addiu a1,s3,0x1c6c', T, 'ori a3,zero,%d' % K_S2, 'or s3,v0,zero',
             'lui a0,0x4', 'addiu a0,a0,-0x485c', 'addu s4,s4,a0']),
           ('P3.8 Records reader FUN_08A3F518 S3 words (k = 0..2 at +0 / +0x8C / +0x118 of a3)', M, REC_S3, 11,
            ['sw a1,124(s0)', 'or a1,s4,zero', T, 'ori a3,zero,%d' % K_REC3, 'or a3,v0,zero', 'lw a1,0(a3)',
             'ori a2,zero,0xa', 'div a1,a2', 'addiu a0,s3,24']),
           ('P3.8 Records reader FUN_08A3F518 S3 word k = 1 (a3 base)', M, REC_S3 + 0x34, 1, ['lw a1,140(a3)'])]
    res = []
    for lab, img, va, n, src in out:
        w = asm(src, va)
        if len(w) > n:
            raise SystemExit('%s: %d words > %d' % (lab, len(w), n))
        res.append((lab, img, va, w + [0] * (n - len(w))))
    return res


def chrp_dst():
    """in a1 = chunk, a2 = size; out s0 = the buffer (CHRP slot). On the static buffer (slot at its default = no engine
    copy) a chunk with more than 34 rows is cut to 34 (its row count and the size), so nothing past the buffer is
    written: the vanilla behaviour without the module. Clobbers t0-t4."""
    s_ = slot_va('CHRP')
    return ['lui t0,0x%x' % hi(s_), 'lw s0,%d(t0)' % lo(s_),
            'lui t1,0x%x' % hi(CHRP_STATIC), 'addiu t1,t1,%d' % lo(CHRP_STATIC),
            'bne s0,t1,DONE', 'lw t3,4(a1)',
            'sltiu t4,t3,35', 'bne t4,zero,DONE', 'ori t3,zero,34',
            'sw t3,4(a1)', 'ori a2,zero,0x%x' % CHRP_STATIC_SIZE,
            'DONE:', 'jr ra', 'nop']


def oq_build():
    """vtable 0x08A63680 +0x3C (P2.3 OQ_BUILD, rewritten): run the clean builder, then one handle per OQ list entry
    that is not -1 (owners 33, 34, ... in order; the list ends with 0), stored in the face table (slot T14F) at
    [owner]. The list comes from the OQPAIR slot (disc: OQ_LIST, 2 owners; engine 2.8.0: owners 33..63). Frame 16 B."""
    sp, sf = slot_va('OQPAIR'), slot_va('T14F')
    assert hi(sp) == hi(sf)
    return ['addiu sp,sp,-16', 'sw s0,0(sp)', 'sw s1,4(sp)', 'sw s3,8(sp)', 'sw ra,12(sp)',
            'jal 0x08a62530', 'lui s3,0x89d',
            'lui t0,0x%x' % hi(sp), 'lw s1,%d(t0)' % lo(sp), 'lw s0,%d(t0)' % lo(sf),
            'addiu s0,s0,%d' % (4 * OQ_OWNER0),
            'L:', 'lw t0,0(s1)', 'beq t0,zero,END', 'addiu t1,t0,1', 'beq t1,zero,NEXT', 'andi a2,t0,0xffff',
            'srl a3,t0,16', 'lw a0,0x7830(s3)', 'jal 0x088d0700', 'ori a1,zero,0x1a',
            'sw v0,0(s0)',
            'lw a0,0x7830(s3)', 'jal 0x088cf970', 'or a1,v0,zero',
            'NEXT:', 'addiu s1,s1,4', 'b L', 'addiu s0,s0,4',
            'END:', 'lw s0,0(sp)', 'lw s1,4(sp)', 'lw s3,8(sp)', 'lw ra,12(sp)', 'jr ra', 'addiu sp,sp,16']


# ------------------------------------------------------------------ P3.5 grid page 2 (engine 2.8.2)
# notes/phase3/P3.5-grid-page2.md. The old QB row table of the menu overlay (0x08A864D0..0x08A8665C, 396 B) has no
# reader since P2.7 (the getter returns the GRD1 rows): engine 2.8.2 keeps its menu block MB there (the rowgen mirror
# of reused rows is off for engine >= 2.8.2).
MB, MB_HI = 0x08A864D0, 0x08A8665C
HK_MAGIC_V = 0x31544B48                                # "HKT1"
(HK_MAGIC, HK_N, HK_INIT, HK_FRAME_A, HK_FRAME_B, HK_PG_START, HK_PG_END, HK_RANDOM, HK_BUILD, HK_CURSOR_OWNER,
 HK_CURSOR_HOME, HK_MARK, HK_PAGE_ROWS, HK_SPARE, HK_WORDS) = range(15)
# 2.8.3 (P3.6 Characters panel page; notes/phase3/P3.6-panel-page.md): the table grows to 24 words (13.. = panel,
# the rest spare for P3.7 / P3.9); 2.8.2 keeps its 14 words (frozen package)
HK_PANEL_OPEN, HK_PANEL_FRAME, HK_PANEL_MASK, HK_PANEL_CELLS = 13, 14, 15, 16
HK_WORDS_BY_LAYOUT = {'2.8.2': 14, '2.8.3': 24, '2.8.4': 24, '2.8.5': 24, '2.8.6': 24, '2.8.7': 24, '2.8.8': 24,
                      '2.8.9': 24, '2.8.10': 24, '2.9.0': 24}
G_PANEL_OPEN, G_PANEL_FRAME, G_PANEL_MASK, PANEL_CELLS = 0x08AFF218, 0x08AF9880, 0x08AF4224, 0x08B0121C
# (the panel's every-frame call while it is shown = FUN_08AF9880, the cell placer, through each scene's wrapper)
PANEL_CALLS = [(0x08A25864, 'T_PANEL_OPEN', 'Artifacts -> panel open'), (0x08AE7E1C, 'T_PANEL_OPEN', 'Customization -> panel open'),
               (0x08B0BF54, 'T_PANEL_OPEN', 'Shop -> panel open'), (0x08A25890, 'T_PANEL_FRAME', 'Artifacts -> panel frame'),
               (0x08AE7E58, 'T_PANEL_FRAME', 'Customization -> panel frame'),
               (0x08B0BF90, 'T_PANEL_FRAME', 'Shop -> panel frame')]
PAGE_ROWS = 34                                         # rows of page 1 (GRD1 capacity) = the first page-2 row index
G_INIT, G_FRAME_A, G_FRAME_B = 0x08A81BB8, 0x08A8255C, 0x08A83304
G_RANDOM, G_BUILD, G_CURSOR_OWNER, G_CURSOR_HOME, G_MARK = 0x08A8067C, 0x08A84FD4, 0x08A81240, 0x08A812FC, 0x08A810A4
GETTER = 0x08A85ECC                                    # FUN_08A85ECC (3 words since P2.7)
B_START, B_LOOP, B_END, B_AFTER = 0x08A85088, 0x08A85090, 0x08A85100, 0x08A8510C   # builder row loop
CALLS = [(0x08A80E1C, G_INIT, 'T_INIT', 'FUN_08A80D8C -> grid init'),
         (0x08A7ED6C, G_FRAME_A, 'T_FRAME_A', 'FUN_08A7EC7C -> frame handler A'),
         (0x08A7EE84, G_FRAME_B, 'T_FRAME_B', 'FUN_08A7EDF0 -> frame handler B'),
         (0x08A800C0, G_RANDOM, 'T_RANDOM', 'random pick (FUN_08A7FFE0 tail)'),
         (0x08A8086C, G_RANDOM, 'T_RANDOM', 'random pick (FUN_08A807EC)'),
         (0x08A809D4, G_RANDOM, 'T_RANDOM', 'random pick (FUN_08A80930)')]
OWNER_BOUNDS = (0x08A8032C, 0x08A80438, 0x08A804C8, 0x08A816F0, 0x08A81760)   # `slti x,y,35` -> 64 (record calls)
ROW_BOUNDS = (0x08A7F30C, 0x08A8019C)                  # rowgen grid_nrows (all rows on engine 2.8.2)
MB_TABLE = MB                                          # HK_WORDS u32
TRAMP_K = {'T_INIT': HK_INIT, 'T_FRAME_A': HK_FRAME_A, 'T_FRAME_B': HK_FRAME_B, 'T_RANDOM': HK_RANDOM,
           'T_MARK': HK_MARK, 'T_PANEL_OPEN': HK_PANEL_OPEN, 'T_PANEL_FRAME': HK_PANEL_FRAME}


def mb_layout():
    """the menu block addresses of the selected layout (use() calls it): table size, trampolines, helpers"""
    global HK_WORDS, MB_MARK, TRAMPS, MB_TRAMP, MB_HSTART, MB_HEND, PANEL_ON
    PANEL_ON = LAYOUTS[LAYOUT].get('panel', False)
    HK_WORDS = HK_WORDS_BY_LAYOUT.get(LAYOUT, 14)
    MB_MARK = MB + 4 * HK_WORDS                        # the 2 words FUN_08A810A4 starts with, then j back
    TRAMPS = ('T_INIT', 'T_FRAME_A', 'T_FRAME_B', 'T_RANDOM', 'T_MARK') + (
        ('T_PANEL_OPEN', 'T_PANEL_FRAME') if PANEL_ON else ())
    MB_TRAMP = MB_MARK + 16
    MB_HSTART = MB_TRAMP + 4 * (4 * len(TRAMPS) + 1)
    MB_HEND = MB_HSTART + 4 * 9
    assert MB_HEND + 32 <= MB_HI


mb_layout()


def tramp_va(name):
    return MB_TRAMP + 16 * TRAMPS.index(name)


def hook_table(pg_end=None):
    """the vanilla hook table (disc default of the HOOKS slot); pg_end = the page-1 build bound (installer value)"""
    t = [0] * HK_WORDS
    t[HK_MAGIC], t[HK_N] = HK_MAGIC_V, HK_WORDS
    t[HK_INIT], t[HK_FRAME_A], t[HK_FRAME_B] = G_INIT, G_FRAME_A, G_FRAME_B
    t[HK_PG_START], t[HK_PG_END] = 0, pg_end if pg_end is not None else 0
    t[HK_RANDOM], t[HK_BUILD], t[HK_CURSOR_OWNER], t[HK_CURSOR_HOME] = G_RANDOM, G_BUILD, G_CURSOR_OWNER, G_CURSOR_HOME
    t[HK_MARK], t[HK_PAGE_ROWS] = MB_MARK, PAGE_ROWS
    if PANEL_ON:                                       # 2.8.3 (P3.6)
        t[HK_PANEL_OPEN], t[HK_PANEL_FRAME], t[HK_PANEL_MASK], t[HK_PANEL_CELLS] = \
            G_PANEL_OPEN, G_PANEL_FRAME, G_PANEL_MASK, PANEL_CELLS
    return t


def tramps():
    """menu trampolines: `jal T_x` lands here; t9 = HOOKS[k] (the slot -> the table); each `jr t9` has the next one's
    first word (lui t9) in its delay slot (harmless: the target is taken before it; no target reads t9 on entry:
    game code and the -fno-pic module); the last one has a nop. Leaves a0-a3 / t0-t3 / sp / ra untouched."""
    sh = slot_va('HOOKS')
    out = []
    for nm in TRAMPS:
        out += ['lui t9,0x%x' % hi(sh), 'lw t9,%d(t9)' % lo(sh), 'lw t9,%d(t9)' % (4 * TRAMP_K[nm]), 'jr t9']
    return out + ['nop']


def h_start():
    """builder FUN_08A84FD4 loop start (entered by j from B_START with `ori s7,zero,0` in the delay slot): s4 = the
    first row = HOOKS[PG_START], s5 (the getter's table) += 12 * s4; back to the loop. a0 is dead there (the loop's
    first word loads it)."""
    sh = slot_va('HOOKS')
    return ['lui a0,0x%x' % hi(sh), 'lw a0,%d(a0)' % lo(sh), 'lw s4,%d(a0)' % (4 * HK_PG_START),
            'sll a0,s4,2', 'addu s5,s5,a0', 'sll a0,a0,1', 'addu s5,s5,a0', 'j 0x%08x' % B_LOOP, 'nop']


def h_end():
    """builder loop end (entered by j from B_END; the `addiu s5,s5,12` of the vanilla delay slot runs in the j's delay
    slot): loop while s4 < HOOKS[PG_END], else continue after the loop. a0 is dead (vanilla: slti a0 here)."""
    sh = slot_va('HOOKS')
    return ['lui a0,0x%x' % hi(sh), 'lw a0,%d(a0)' % lo(sh), 'lw a0,%d(a0)' % (4 * HK_PG_END),
            'slt a0,s4,a0', 'bne a0,zero,0x%08x' % B_LOOP, 'nop', 'j 0x%08x' % B_AFTER, 'nop']


def grid_sites(imgs):
    """P3.5 sites (layout 2.8.2): [(label, image, va, old 2.7.0 words, new words, kind)]"""
    M = 'OVL_MENU_APP'
    S = []
    ht = hook_table()
    for a, b in ((0, HK_PG_END), (HK_PG_END + 1, HK_WORDS)):       # HK_PG_END = installer data (rostergen)
        S.append(('P3.5 hook table words %d..%d (vanilla targets)' % (a, b - 1), M, MB_TABLE + 4 * a,
                  words(imgs, M, MB_TABLE + 4 * a, b - a), ht[a:b], 'data'))
    mk = asm(['addiu sp,sp,-32', 'sw s0,8(sp)', 'j 0x%08x' % (G_MARK + 8), 'nop'], MB_MARK)
    S.append(('P3.5 MARK_ORIG (FUN_08A810A4 first 2 words + j back)', M, MB_MARK, words(imgs, M, MB_MARK, 4), mk,
              'helper'))
    tw = asm(tramps(), MB_TRAMP)
    S.append(('P3.5 trampolines %s' % ' '.join(TRAMPS), M, MB_TRAMP, words(imgs, M, MB_TRAMP, len(tw)), tw, 'helper'))
    hs = asm(h_start(), MB_HSTART)
    S.append(('P3.5 builder H_START', M, MB_HSTART, words(imgs, M, MB_HSTART, len(hs)), hs, 'helper'))
    he = asm(h_end(), MB_HEND)
    S.append(('P3.5 builder H_END', M, MB_HEND, words(imgs, M, MB_HEND, len(he)), he, 'helper'))
    gs = slot_va('GRID')
    S.append(('P3.5 grid getter FUN_08A85ECC -> GRID slot', M, GETTER, words(imgs, M, GETTER, 3),
              asm(['lui v0,0x%x' % hi(gs), 'jr ra', 'lw v0,%d(v0)' % lo(gs)], GETTER), 'code'))
    S.append(('P3.5 builder loop start (s4 = PG_START)', M, B_START, words(imgs, M, B_START, 1),
              asm(['j 0x%08x' % MB_HSTART], B_START), 'code'))
    S.append(('P3.5 builder loop end (s4 < PG_END)', M, B_END, words(imgs, M, B_END, 3),
              asm(['j 0x%08x' % MB_HEND, 'addiu s5,s5,12', 'nop'], B_END), 'code'))
    for va, tgt, tn, what in CALLS:
        S.append(('P3.5 %s: jal %s' % (what, tn), M, va, words(imgs, M, va, 1),
                  asm(['jal 0x%08x' % tramp_va(tn)], va), 'code'))
    S.append(('P3.5 FUN_08A810A4 (mark) entry -> T_MARK', M, G_MARK, words(imgs, M, G_MARK, 2),
              asm(['j 0x%08x' % tramp_va('T_MARK'), 'nop'], G_MARK), 'code'))
    if PANEL_ON:                                        # P3.6: the Characters panel's open / frame calls
        for va, tn, what in PANEL_CALLS:
            w = word(imgs, M, va)
            want = G_PANEL_OPEN if tn == 'T_PANEL_OPEN' else G_PANEL_FRAME
            if w != asm(['jal 0x%08x' % want], va)[0]:
                raise SystemExit('panel call 0x%08X is not jal 0x%08X' % (va, want))
            S.append(('P3.6 %s: jal %s' % (what, tn), M, va, [w], asm(['jal 0x%08x' % tramp_va(tn)], va), 'code'))
    if 'ASSIST' in SLOT:                                # P3.7: the assist picker reads up to 40 order entries
        w = word(imgs, M, ASSIST_BOUND)
        if w != 0x2A640023:
            raise SystemExit('assist picker bound 0x%08X is 0x%08x, not slti a0,s3,35' % (ASSIST_BOUND, w))
        S.append(('P3.7 assist picker loop bound 35 -> 40', M, ASSIST_BOUND, [w], [0x2A640028], 'code'))
    for va in OWNER_BOUNDS:
        w = word(imgs, M, va)
        if w >> 26 != 0x0A or w & 0xFFFF != 35:
            raise SystemExit('owner bound 0x%08X: not slti x,y,35 (0x%08x)' % (va, w))
        S.append(('P3.5 grid owner bound 0x%08X: 35 -> 64' % va, M, va, [w], [(w & 0xFFFF0000) | NOWN], 'code'))
    return S


def engine_owned():
    """[(image, lo, hi)] the code-image ranges engine 2.8.2 owns that rowgen used to write (rostergen leaves them)"""
    if not GRID_ON:
        return []
    return [('OVL_MENU_APP', MB, MB_HI), ('OVL_MENU_APP', B_END, B_END + 4)] + (
        [('OVL_MENU_APP', REC_DATA_LO, REC_DATA_HI)] if LAYOUTS[LAYOUT].get('records') else [])


# ------------------------------------------------------------------ sites
# (a) vanilla table references: lui rX,hi(T) ... addiu rD,rX,lo(T)  ->  lui rX,hi(SLOT) ... lw rD,lo(SLOT)(rX)
VANILLA_REFS = [
    # S1 (engine 2.8.7, notes/stages/S1-census.md): the stage tables (slots exist only in that layout)
    ('QBUNLOCK', 'EBOOT', 0x088AD588, 0x088AD594, 'FUN_088AD574 QB stage unlock mask'),
    ('QBUNLOCK', 'EBOOT', 0x088AD684, 0x088AD688, 'FUN_088AD684 QB stage row -> map id'),
    ('QBUNLOCK', 'EBOOT', 0x088AD6EC, 0x088AD6FC, 'FUN_088AD6D8 random stage'),
    ('QBDESC', 'OVL_MENU_APP', 0x08AB0CE0, 0x08AB0D00, 'FUN_08AB0CC8 QB list init'),
    ('QBDESC', 'OVL_MENU_APP', 0x08AB0E38, 0x08AB0E60, 'FUN_08AB0E30 QB list init (2)'),
    ('QBDESC', 'OVL_MENU_APP', 0x08AB0F84, 0x08AB0F90, 'FUN_08AB0F80 QB list row getter'),
    ('QBDESC', 'OVL_MENU_APP', 0x08AB0FD0, 0x08AB0FD8, 'FUN_08AB0FB8 QB find cell'),
    ('OQPIC', 'OVL_MENU_APP', 0x08A5606C, 0x08A56074, 'FUN_08A56058 OQ editor stage picture'),
    ('OQPIC', 'OVL_MENU_APP', 0x08A5627C, 0x08A56280, 'FUN_08A5627C OQ editor stage text'),
    ('T7', 'EBOOT', 0x08911DB0, 0x08911DBC, 'FUN_08911D68 scenario name'),
    ('T7', 'OVL_MENU_APP', 0x08B4E410, 0x08B4E414, 'menu scenario name (1)'),
    ('T7', 'OVL_MENU_APP', 0x08B4E67C, 0x08B4E688, 'menu scenario name (2)'),
    ('T8', 'EBOOT', 0x088B97D0, 0x088B97D8, 'FUN_088B97D0 start preset'),
    ('T9', 'EBOOT', 0x088A3A9C, 0x088A3AB0, 'FUN_088A3A94 voice-file keys (the "< 35" loop stays: P3.7)'),
    ('T10A', 'OVL_MENU_APP', 0x089E9F18, 0x089E9F20, 'menu name keys A'),
    ('T10B', 'OVL_MENU_APP', 0x089EA528, 0x089EA530, 'menu name keys B'),
    ('T10C', 'OVL_MENU_APP', 0x08B55AF4, 0x08B55B00, 'menu name keys C (addiu s6,a3)'),
    ('T11', 'OVL_BATTLE_APP', 0x08AF6D00, 0x08AF6D18, 'battle name keys'),
    ('T12', 'OVL_BATTLE_APP', 0x08AF90F0, 0x08AF90F4, 'Opponent Info names (1)'),
    ('T12', 'OVL_BATTLE_APP', 0x08AF9DB0, 0x08AF9DB8, 'Opponent Info names (2)'),
    ('T13', 'OVL_MENU_APP', 0x08B3B9C4, 0x08B3B9C8, 'Labyrinth face (1, kept on the stack)'),
    ('T13', 'OVL_MENU_APP', 0x08B414D4, 0x08B414E4, 'Labyrinth face (2)'),
    ('T14N', 'OVL_MENU_APP', 0x08A541F4, 0x08A541FC, 'OQ full name'),
    ('T14P', 'OVL_MENU_APP', 0x08A6BF50, 0x08A6BF58, 'OQ party row (1)'),
    ('T14P', 'OVL_MENU_APP', 0x08A6C0A8, 0x08A6C0B0, 'OQ party row (2)'),
    ('T14B', 'OVL_MENU_APP', 0x08A6AB10, 0x08A6AB18, 'OQ banner / picker'),
    ('VIEW', 'OVL_MENU_APP', 0x08A32010, 0x08A32018, 'Museum viewer FUN_08A3200C (P2.3 OXT)'),
] + [('UNLOCK', 'EBOOT', lu, us, 'unlock table (P3.4) 0x%08X' % us) for lu, us in (
    (0x088D5B90, 0x088D5BA4), (0x088D5D70, 0x088D5D74), (0x088D5E38, 0x088D5E3C), (0x088D5E68, 0x088D5E6C),
    (0x088D5E88, 0x088D5E90), (0x088D5EB0, 0x088D5EB4), (0x088D5F0C, 0x088D5F14), (0x088D5F3C, 0x088D5F40),
    (0x088D5F98, 0x088D5F9C), (0x088D5FBC, 0x088D5FC0), (0x088D60E4, 0x088D60E8), (0x088D617C, 0x088D6180))] + [
    ('EXPAGE', 'OVL_MENU_APP', 0x08B22EF0, 0x08B22EF8, 'EX Mode page list FUN_08B22EC0 (P3.7)'),
    ('EXPAGE', 'OVL_MENU_APP', 0x08B230B4, 0x08B230BC, 'EX Mode page list FUN_08B2308C (P3.7)'),
    ('ASSIST', 'OVL_MENU_APP', 0x08AE4370, 0x08AE437C, 'assist picker order (P3.7; the use is a delay slot)')]
ASSIST_BOUND = 0x08AE44C8                              # picker loop bound 35 -> 40 (its output arrays hold 40)
# P3.4: the list walker FUN_088D5AC8 itself is NOT changed: it walks at most N (= 35, every caller) rows and its only
# extra entry is owner 33 when owner 33 is not listed yet (the P2.x dedupe), and its one caller with the extra entry
# (FUN_08AF4374) skips Chaos: so it can never write more than N entries, however long the table is (host test).
# (b) the 4-word OXT picture remaps (P2.3): sll t1,o,1 / lui t2 / addu t1,t1,t2 / lh t1,PIC(t1)
REMAPS = [(0x08A8D138, 's1'), (0x08A8D190, 's1'), (0x08AAC364, 's1'), (0x08AAC49C, 'a0'), (0x08AACCDC, 's0'),
          (0x08AACE8C, 'a1'), (0x08B263A0, 's0'), (0x08B26400, 's0'), (0x08B2DBA4, 's4'), (0x08B30BE0, 's1'),
          (0x08B30C24, 's1')]


def _lui(rt, imm):
    return asm(['lui %s,0x%x' % (rt, imm)], 0)[0]


R = ('zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra').split()


def sites(imgs=None):
    """[(label, image, va, old words (engine 2.7.0), new words, kind)]; kind: 'ref' | 'oxt' | 'helper' | 'code' |
    'data' (engine data) | 'roster' (installer data, written by rostergen p3 mode)"""
    imgs = imgs or images270()
    S = []
    for name, img, va_lui, va_use, what in VANILLA_REFS:
        if name not in SLOT:                         # a table the selected layout does not move
            continue
        lw_, uw = word(imgs, img, va_lui), word(imgs, img, va_use)
        rx, imm_hi = (lw_ >> 16) & 31, lw_ & 0xFFFF
        if lw_ >> 26 != 0x0F:
            raise SystemExit('%s 0x%08X: not a lui' % (what, va_lui))
        if uw >> 26 != 0x09 or (uw >> 21) & 31 != rx:
            raise SystemExit('%s 0x%08X: not addiu rD,%s,lo' % (what, va_use, R[rx]))
        rd = (uw >> 16) & 31
        tbl = SLOTS[SLOT[name]][1]
        if ((imm_hi << 16) + lo(uw & 0xFFFF)) & 0xFFFFFFFF != tbl:
            raise SystemExit('%s: lui/addiu build 0x%08X, not the table 0x%08X' % (what, (imm_hi << 16) + lo(uw), tbl))
        s = slot_va(name)
        S.append(('%s %s lui' % (name, what), img, va_lui, [lw_], [_lui(R[rx], hi(s))], 'ref'))
        S.append(('%s %s use' % (name, what), img, va_use, [uw], asm(['lw %s,%d(%s)' % (R[rd], lo(s), R[rx])], 0),
                  'ref'))
    M = 'OVL_MENU_APP'
    for va, o in REMAPS:
        new = asm(['jal 0x%08x' % H_PIC, 'sll t1,%s,1' % o, 'nop', 'nop'], va)
        S.append(('PIC remap 0x%08X (%s)' % (va, o), M, va, words(imgs, M, va, 4), new, 'oxt'))
    S.append(('PIC party list FUN_08B2AA04 0x08B2AB64', M, 0x08B2AB64, words(imgs, M, 0x08B2AB64, 4),
              asm(['jal 0x%08x' % H_PIC, 'sll t1,a1,1', 'or a1,t1,zero', 'nop'], 0x08B2AB64), 'oxt'))
    S.append(('PIC party slots FUN_08B2C330 s6', M, 0x08B2C520, words(imgs, M, 0x08B2C520, 4),
              asm(['sll t1,s0,1', 'jal 0x%08x' % H_PIC, 'nop', 'or s6,t1,zero'], 0x08B2C520), 'oxt'))
    pf = slot_va('PFRAME')
    S.append(('PARTY_FRAME party slots (andi a3 dropped: a3 is already andi-ed at 0x08B2C5FC)', M, 0x08B2C604,
              words(imgs, M, 0x08B2C604, 10),
              asm(['jal 0x088d0984', 'lw a0,30768(s2)', 'lw a0,2584(s1)', 'lui a1,0x%x' % hi(pf),
                   'lw a1,%d(a1)' % lo(pf), 'addu a0,a0,s3', 'addu a2,s0,s0', 'lw a0,132(a0)', 'addu a1,a2,a1',
                   'lhu a1,0(a1)'], 0x08B2C604), 'oxt'))
    st = slot_va('SETUP')
    S.append(('SETUP_OFF setup banner frame row (player) FUN_08AA44AC', M, 0x08AA4500, words(imgs, M, 0x08AA4500, 16),
              asm(['sll v0,s4,1', 'lui v1,0x%x' % hi(st), 'lw v1,%d(v1)' % lo(st), 'addu v0,v0,v1', 'lh v0,2(v0)',
                   'bne a1,zero,L2', 'or s1,a3,zero', 'jal 0x088d9cfc', 'addu s5,v0,a2', 'b C', 'lhu a1,0(s5)',
                   'L2:', 'jal 0x088d9cd8', 'addu s5,v0,a2', 'lhu a1,4(s5)',
                   'C:', 'lw a0,0x1ee4(s0)', 'lw a0,0xa8(a0)'], 0x08AA4500), 'oxt'))
    S.append(('PIC setup banner picture (player)', M, 0x08AA4580, words(imgs, M, 0x08AA4580, 4),
              asm(['jal 0x%08x' % H_PIC2, 'sll t1,s4,1', 'or s4,t1,zero', 'nop'], 0x08AA4580), 'oxt'))
    S.append(('SETUP_OFF setup banner frame row (CPU) FUN_08AA6148', M, 0x08AA61D8, words(imgs, M, 0x08AA61D8, 9),
              asm(['sll a1,s5,1', 'lui t1,0x%x' % hi(st), 'lw t1,%d(t1)' % lo(st), 'addu a1,a1,t1', 'lh a1,2(a1)',
                   'addu s6,a1,s6', 'addu a1,s6,t2', 'lhu a1,0(a1)', 'nop'], 0x08AA61D8), 'oxt'))
    S.append(('PIC setup banner picture (CPU)', M, 0x08AA6278, words(imgs, M, 0x08AA6278, 4),
              asm(['jal 0x%08x' % H_PIC2, 'sll t1,s5,1', 'or s5,t1,zero', 'nop'], 0x08AA6278), 'oxt'))
    ri = slot_va('RECI')
    S.append(('REC_ICON Records icon FUN_08A3F518 (base from the slot, -4 load -> 0)', M, 0x08A3F578,
              words(imgs, M, 0x08A3F578, 5),
              asm(['lui a2,0x%x' % hi(ri), 'sll a1,a0,2', 'lw a2,%d(a2)' % lo(ri), 'addu a1,a1,a2', 'lw a1,0(a1)'],
                  0x08A3F578), 'oxt'))
    sfc = slot_va('T14F')
    S.append(('T14F OQ face reader FUN_08A53F58 (a3 = &face[o], a1 = face[o])', M, 0x08A54060,
              words(imgs, M, 0x08A54060, 4),
              asm(['lui a3,0x%x' % hi(sfc), 'lw a3,%d(a3)' % lo(sfc), 'addu a3,a3,a1', 'lw a1,0(a3)'], 0x08A54060),
              'oxt'))
    E_ = 'EBOOT'
    if 'CHRP' in SLOT:                                  # P3.4 (engine 2.8.1): the chrp loader through its slot
        new = asm(chrp_loader(), CHRP_LOADER)
        S.append(('chrp loader FUN_088B70EC (buffer from the CHRP slot, P3.4)', E_, CHRP_LOADER,
                  words(imgs, E_, CHRP_LOADER, 27), new + [0] * (27 - len(new)), 'code'))
        h = asm(chrp_dst(), CHRP_DST)
        S.append(('CHRP_DST helper (dead jump table)', E_, CHRP_DST, words(imgs, E_, CHRP_DST, len(h)), h, 'helper'))
    if 'OBJENTRY' in SLOT:                              # P3.9 (engine 2.8.4): the objentry loader through its slot
        new = asm(objentry_loader(), OBJ_LOADER)
        if len(new) > OBJ_WORDS:
            raise SystemExit('objentry loader %d words > %d' % (len(new), OBJ_WORDS))
        S.append(('objentry loader FUN_08847158 (buffer from the OBJENTRY slot, P3.9)', E_, OBJ_LOADER,
                  words(imgs, E_, OBJ_LOADER, OBJ_WORDS), new + [0] * (OBJ_WORDS - len(new)), 'code'))
    if 'EQPM' in SLOT:                                  # P3.9 (engine 2.8.3): the eqpm loader through its slot
        new = asm(eqpm_loader(), EQPM_LOADER)
        if len(new) != 26:
            raise SystemExit('eqpm loader %d words, the function has 26' % len(new))
        S.append(('eqpm loader FUN_088BCB2C (buffer from the EQPM slot, P3.9)', E_, EQPM_LOADER,
                  words(imgs, E_, EQPM_LOADER, 26), new, 'code'))
    ob = asm(oq_build(), OQ_BUILD)
    S.append(('OQ_BUILD (OQ list + face slot)', E_, OQ_BUILD, words(imgs, E_, OQ_BUILD, OQ_BUILD_WORDS),
              ob + [0] * (OQ_BUILD_WORDS - len(ob)), 'helper'))
    S.append(('name function FUN_088D6254 -> NAMEH (bound 64, T7 slot)', E_, NAME_FN, words(imgs, E_, NAME_FN, 2),
              asm(['j 0x%08x' % NAMEH, 'sltiu a1,a0,64'], NAME_FN), 'code'))
    nh = asm(nameh(), NAMEH)
    S.append(('NAMEH (OXT spare)', E_, NAMEH, words(imgs, E_, NAMEH, len(nh)), nh, 'helper'))
    hp = asm(h_pic(), H_PIC2)
    S.append(('H_PIC2 / H_PIC', E_, H_PIC2, words(imgs, E_, H_PIC2, len(hp)), hp, 'helper'))
    ob_ = otp_block()
    S.append(('OTP1 header + slot defaults', E_, OTP_VA, words(imgs, E_, OTP_VA, len(ob_) // 4),
              list(struct.unpack('<%dI' % (len(ob_) // 4), ob_)), 'data'))
    # P2.5 save code with the 64-entry arrays
    import p25_saves as S25
    r2arg = None
    if LAYOUTS[LAYOUT].get('save_v2'):                  # P3.8 (engine 2.8.5): the packed save
        cw, r2a, rsa = save_cave()
        if len(cw) > SAVE_CAVE_WORDS:
            raise SystemExit('save cave %d words > %d' % (len(cw), SAVE_CAVE_WORDS))
        S.append(('P3.8 R2PTR / RESET2 (dead FUN_088CB2C0)', E_, SAVE_CAVE, words(imgs, E_, SAVE_CAVE, len(cw)), cw,
                  'helper'))
        r2arg = (r2a, rsa)
        sv = asm(st_van(), ST_VAN)
        S.append(('P3.8 ST_VAN (vanilla statistics formula; directory SAVEFN default)', E_, ST_VAN,
                  words(imgs, E_, ST_VAN, len(sv)), sv, 'helper'))
        tr = asm(st_tr(), ST_TR)
        S.append(('P3.8 ST_TR (jump through directory SAVEFN; dead jump table)', E_, ST_TR,
                  words(imgs, E_, ST_TR, len(tr)), tr, 'helper'))
        for lab, img, va, w in stat_sites():
            S.append((lab, img, va, words(imgs, img, va, len(w)), w, 'code'))
    for lab, va, src in (('PKG_REC (REC_MARK64 / REC_FLAGS64, bound 64)', S25.PKG_REC,
                          S25.pkg_rec(NOWN, REC_MARK64, REC_FLAGS64, r2arg)),
                         ('OQ has-record FUN_089293DC (REC_MARK64)', S25.OQ_VA, S25.oq_has_record(REC_MARK64))):
        new = asm(S25.lines(src), va)
        S.append((lab, E_, va, words(imgs, E_, va, len(new)), new, 'code'))
    if GRID_ON:                                         # P3.5 (engine 2.8.2): grid page 2
        S += grid_sites(imgs)
    if LAYOUTS[LAYOUT].get('records'):                  # P3.7 (engine 2.8.6): the Records list for 64 entries
        S += records_sites(imgs)
    if LAYOUTS[LAYOUT].get('tips_bank'):                # item 2b (engine 2.8.6): Battle Tips text ids past 255
        S += tips_sites(imgs)
    if LAYOUTS[LAYOUT].get('jukebox'):                  # P3.7 (engine 2.8.6): the Jukebox voice-load array for 64
        S += jukebox_sites(imgs)
    if LAYOUTS[LAYOUT].get('stages'):                   # S1 (engine 2.8.7): the stage tables through slots 29-32
        S += stage_sites(imgs)
    if LAYOUTS[LAYOUT].get('stage_codes'):              # S3 (engine 2.8.9): own stage codes
        S += code_sites(imgs)
    if LAYOUTS[LAYOUT].get('tips_move'):                # 2.8.9: Battle Tips list for TIPS_CAP entries
        S += tips_move_sites(imgs)
    if LAYOUTS[LAYOUT].get('otp2'):                     # 2.8.10: the second directory
        S += otp2_sites(imgs)
    if LAYOUTS[LAYOUT].get('stage_alias'):              # 2.8.10: package codes as their base code in 3 lookups
        S += alias_sites(imgs)
    return S


def edits(imgs=None):
    """-> {(image, va): (word_270, word_new, word_clean, label)} for every word that changes against engine 2.7.0"""
    imgs = imgs or images270()
    out = {}
    for lab, img, va, old, new, kind in sites(imgs):
        if len(old) != len(new):
            raise SystemExit('%s: %d old words, %d new' % (lab, len(old), len(new)))
        for i, (o, n) in enumerate(zip(old, new)):
            a = va + 4 * i
            if o != n:
                if (img, a) in out:
                    raise SystemExit('%s: 0x%08X edited twice' % (lab, a))
                out[(img, a)] = (o, n, word(imgs, img, a, 0), lab)
    return out


def doc(imgs=None):
    """engine-package patch document: old = the CLEAN word (engine_base words at these addresses are dropped by
    make_engine_pkg.py --module p3)"""
    imgs = imgs or images270()
    E = edits(imgs)
    return {'format_version': '1.1', 'site': SITE_ID, 'set': 'engine', 'layouts': ['C'],
            'note': ('P3.3 engine tables for 64 owners (tools/pkg/engine/patches/p33_tables.py): pointer slots with '
                     'vanilla defaults (OTP1 0x089C2028), helpers H_PIC / NAMEH, OQ_BUILD with the OQ list, PKG_REC with '
                     'REC_MARK64 / REC_FLAGS64; old = clean words (the engine 2.7.0 engine_base words at these addresses '
                     'are replaced)'),
            'edits': [{'image': img, 'va': '0x%08x' % va, 'old': '0x%08x' % c, 'new': '0x%08x' % n}
                      for (img, va), (o, n, c, lab) in sorted(E.items()) if c != n]}


# ------------------------------------------------------------------ installer data (roster)
def oq_list_words(pkgs):
    """OQ_LIST default (2 owners + terminator) = the P2.3 OQ_PAIR values of owners 33, 34, then 0"""
    rows = {p['row']['owner']: p for p in pkgs}
    out = []
    for o in (33, 34):
        p = rows.get(o)
        out.append(p['row']['oq_face_layout'] | p['row']['oq_face_pic'] << 16
                   if p and 'OQ_FACE' in p['row']['features'] else 0xFFFFFFFF)
    return out + [0]


def rec64(pkgs):
    """REC_MARK64 / REC_FLAGS64 (u8[64] each) from the RECORD_SLOT packages (rules of p25_saves.record_data, owners
    33..OWNER_MAX)"""
    import p25_saves as S25
    import registry as REG
    mark, flags = [0] * NOWN, [0] * NOWN
    for p in pkgs:
        r, ins, n = p['row'], p['install'], p['package']
        if 'RECORD_SLOT' not in r['features']:
            continue
        o = r['owner']
        if not 33 <= o <= REG.OWNER_CEILING:
            raise SystemExit('%s: owner %d has no record slot (owners 33..%d)' % (n, o, REG.OWNER_CEILING))
        if r['record_slot'] != REG.record_slot_rule(o):
            raise SystemExit('%s: record_slot %d != %d' % (n, r['record_slot'], REG.record_slot_rule(o)))
        m = ins.get('record_mark')
        if not (isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 255):
            raise SystemExit('%s: RECORD_SLOT needs install.record_mark (u8 1..255)' % n)
        mark[o], flags[o] = m, S25.LEGACY if ins.get('record_legacy') else 0
    return bytes(mark), bytes(flags)


def roster_blocks(pkgs):
    """[(va, bytes)] EBOOT installer data of engine 2.8.0 for the roster (rostergen p3 mode)"""
    m, f = rec64(pkgs)
    return [(OQ_LIST, struct.pack('<3I', *oq_list_words(pkgs))), (REC_MARK64, m), (REC_FLAGS64, f)]


# ------------------------------------------------------------------ P3.5 installer data (engine 2.8.2)
def _clean_word_rows(img, va, st, n):
    import rostergen as RGN
    import rowgen as RG
    c = RGN.clean_images().img[img]
    base = RG.IMAGES[img][1]
    return [bytes(c[va - base + st * i:va - base + st * (i + 1)]) for i in range(n)]


def displaced_unlock(work):
    """{owner: clean 20-B unlock row} of the vanilla owners in the clean unlock table that the installed table lost
    (a package took the row: Sora took Chaos's row 22) - Mat M4: they come back in the extension"""
    import rowgen as RG
    base = RG.IMAGES['EBOOT'][1]
    have = set()
    o = 0x089D7BE0 - base
    while struct.unpack_from('<i', work['EBOOT'], o)[0] != -1:
        have.add(struct.unpack_from('<i', work['EBOOT'], o)[0])
        o += 20
    out = {}
    for r in _clean_word_rows('EBOOT', 0x089D7BE0, 20, 40):
        ow = struct.unpack_from('<i', r, 0)[0]
        if ow == -1:
            break
        if ow not in have:
            out[ow] = r
    return out


def page2_rows(pkgs, work):
    """[(owner, 12-B grid row)] of page 2 in owner order: owners >= 35 with install.qb_row "append" (the rowgen
    qb_grid_rows values) + the vanilla rows a package took (clean menu row table 0x08A864D0; Mat M4: Chaos's row 31,
    Sora's) whose owner is on no page-1 row"""
    import rowgen as RG
    prt = _rowgen_part(RG.load_spec(), 'qb_grid_rows', 'row')
    base = RG.IMAGES['EBOOT'][1]
    p1 = {struct.unpack_from('<i', work['EBOOT'], 0x089C2148 - base + 12 * i + 8)[0] for i in range(PAGE_ROWS)}
    out = {}
    for p in sorted(pkgs, key=lambda q: q['row']['owner']):
        o = p['row']['owner']
        if o >= 35 and p['install'].get('qb_row') == 'append':
            out[o], _ = RG.pack(p, prt, 'GRID page 2 owner %d' % o)
    clean_rows = _clean_word_rows('OVL_MENU_APP', 0x08A864D0, 12, 33)
    for p in pkgs:
        q = p['install'].get('qb_row')
        if isinstance(q, int) and not isinstance(q, bool) and 0 <= q < len(clean_rows):
            ow = struct.unpack_from('<i', clean_rows[q], 8)[0]
            if ow > 0 and ow not in p1:
                out.setdefault(ow, clean_rows[q])
    return sorted(out.items())


PANEL_PART_TOPS = (0x08AEB1FC, 0x08B1B6C8, 0x08A2360C)   # the owner-32 face part word per scene (texture in the high half;
#                                                          owner k's part is 4 * (32 - k) bytes lower; P2.3 PANEL_TEX sites)


def paneltex_rows(pkgs):
    """64 x u16[3]: the Characters-panel face picture of every owner in Customization / Shop / Artifacts. Owners
    1..32 = the clean part textures (Feral Chaos 32 = his own face again); a package = its row.panel_tex, else the
    vanilla face of its install.picture_owner (copies), else of its vanilla picture slot (pic_slot < 32), else 0 (no
    face: not shown on the panel page)"""
    rows = [b'\0' * 6] * NOWN
    van = {}
    for k in range(1, 33):
        ids = []
        for top in PANEL_PART_TOPS:
            w = struct.unpack('<I', _clean_word_rows('OVL_MENU_APP', top - 4 * (32 - k), 4, 1)[0])[0]
            ids.append(w >> 16)
        van[k] = ids
        rows[k] = struct.pack('<3H', *ids)
    for p in pkgs:
        o, tex = p['row']['owner'], p['row'].get('panel_tex') or [0, 0, 0]
        po = p['install'].get('picture_owner')
        ps = p['row'].get('pic_slot')
        if any(tex):
            rows[o] = struct.pack('<3H', *tex)
        elif isinstance(po, int) and po in van:
            rows[o] = struct.pack('<3H', *van[po])
        elif isinstance(ps, int) and ps + 1 in van:     # vanilla pictures by picture slot (the test fighter: Cloud)
            rows[o] = struct.pack('<3H', *van[ps + 1])
    return b''.join(rows)



# ------------------------------------------------------------------ P3.9 picture-pack buffers (engine 2.8.3)
# notes/phase3/P3.9-capacity.md. Each menu scene loads its pack list one file at a time into ONE temporary buffer of a
# fixed size (the a2 immediate of its FUN_088D00FC call; no size check). On engine >= 2.8.3 the installer (layoutc,
# after the container rows) sets each buffer to max(vanilla, the largest installed pack of the list rounded up to
# 64 KB) and refuses a list whose largest pack would need more than PACK_BUF_CAP. (call, list, lui word, addiu word or
# None, scene) - clean words checked by pack_buffer_edits. Lists the game builds at run time (Story top 0x1E, Adjust
# Level, the Shop's two paths) keep their vanilla buffers (packages add little there: P2.14 §3).
PACK_LOADS = [
    (0x08A9D14C, 0x08AA3D38, 0x08A9D134, 0x08A9D148, 'Quick Battle grid (0x1D)'),
    (0x08A4EF88, 0x08A4FFA0, 0x08A4EF8C, None, 'Original Quest editor (0x1A)'),
    (0x08A5178C, 0x08A51C68, 0x08A51790, None, 'Original Quest (0x1A, second call)'),
    (0x08A867E8, 0x08A87DD0, 0x08A867EC, None, 'main-menu select (0x22)'),
    (0x08B28808, 0x08B29C00, 0x08B287F0, 0x08B28804, 'party setting (0x19)'),
    (0x08B31938, 0x08B32C78, 0x08B31914, 0x08B31934, 'party arrange (0x26)'),
    (0x08AFA13C, 0x08B01500, 0x08AFA124, 0x08AFA138, 'Customization (5)'),
    (0x08A40A98, 0x08A45684, 0x08A40A9C, None, 'Museum collection (0x11)'),
    (0x08A20C38, 0x08A23A48, 0x08A20C3C, None, 'Artifacts / network (9)'),
    (0x08B4000C, 0x08B41CC4, 0x08B3FFF0, 0x08B40008, 'Labyrinth dungeon (4)'),
    (0x089FE75C, 0x08A0AEB0, 0x089FE744, 0x089FE758, 'Labyrinth colosseum (0x0E)'),
]
PACK_BUF_CAP = 0x200000                                # 2 MB: Quick Battle has 3.6 MB of heap free with its pictures
PACK_LANGS = ('EN', 'JP', 'FR', 'DE', 'IT', 'ES')


def _menu_word(menu, va):
    import rowgen as RG
    return struct.unpack_from('<I', menu, va - RG.IMAGES['OVL_MENU_APP'][1])[0]


def pack_list(menu, lva):
    """[(kind, file name)] of a pack list (u32 kind, u32 name pointer; kind 0xFFFF ends)"""
    import rowgen as RG
    base = RG.IMAGES['OVL_MENU_APP'][1]
    out = []
    a = lva
    while _menu_word(menu, a) != 0xFFFF and len(out) < 32:
        p = _menu_word(menu, a + 4)
        name = menu[p - base:p - base + 96].split(b'\0')[0].decode('ascii')
        out.append((_menu_word(menu, a), name))
        a += 8
    return out


def pack_buffer_edits(menu, file_size):
    """-> (edits [(va, old word, new word, label)], report lines, errors). menu = the installed menu image (clean words
    at the size sites); file_size(path) -> bytes of that packed file on the installed disc or None"""
    E, rep, err = [], [], []
    for call, lva, lui, low, lab in PACK_LOADS:
        wl = _menu_word(menu, lui)
        wa = _menu_word(menu, low) if low else 0
        if wl >> 16 != 0x3C06 or (low and wa >> 16 != 0x24C6):
            err.append('%s: buffer words at 0x%08X / %s are not lui a2 / addiu a2 (0x%08x 0x%08x)' % (
                lab, lui, '0x%08X' % low if low else '-', wl, wa))
            continue
        old = ((wl & 0xFFFF) << 16) + ((wa & 0xFFFF) - 0x10000 if wa & 0x8000 else wa & 0xFFFF) if low else \
            (wl & 0xFFFF) << 16
        big, which = 0, None
        for kind, name in pack_list(menu, lva):
            names = [name.replace('/JP/', '/%s/' % lg) for lg in PACK_LANGS] if '/JP/' in name else [name]
            for n in names:
                z = file_size(n)
                if z is not None and z > big:
                    big, which = z, n
        need = (big + 0xFFFF) & ~0xFFFF
        rep.append('%s: buffer 0x%X, largest pack %s %d B' % (lab, old, which, big))
        if big <= old:
            continue
        if need > PACK_BUF_CAP:
            err.append('%s: pack %s is %d B > the %d-B cap of a scene buffer (P3.9 rule: move pictures to another pack '
                       'of the scene or make them smaller)' % (lab, which, big, PACK_BUF_CAP))
            continue
        E.append((lui, wl, 0x3C060000 | (need >> 16), '%s buffer 0x%X -> 0x%X (%s)' % (lab, old, need, which)))
        if low:
            E.append((low, wa, 0x24C60000, '%s buffer low half 0' % lab))
    return E, rep, err


MANUAL_ROOM = 0x088FC9BC                               # FUN_088FC938's constant 0xCD: Battle Tips rows the copy has room for


def manual_room_edit(eboot, rows):
    """P3.9: the Battle Tips loader allocates file + (0xCD - rows) x 22 B: with more than 0xCD rows that is LESS than
    the file. Installer word = max(0xCD, rows of the installed manual_param.bin). -> [(va, old, new, label)]"""
    import rowgen as RG
    w = struct.unpack_from('<I', eboot, MANUAL_ROOM - RG.IMAGES['EBOOT'][1])[0]
    if w >> 16 != 0x3408:
        raise SystemExit('Battle Tips room word 0x%08X is 0x%08x, not ori t0,zero,N' % (MANUAL_ROOM, w))
    n = max(0xCD, rows)
    return [] if (w & 0xFFFF) == n else [(MANUAL_ROOM, w, 0x34080000 | n, 'Battle Tips loader room %d rows' % n)]

def grid_roster(pkgs, work):
    """P3.5 (engine 2.8.2) installer words: (page-1 build bound, all rows) -> [(image, va, bytes)] for the hook table's
    PG_END (the rowgen grid_build value) and the two row bounds (grid_nrows = all rows when page 2 has rows)"""
    import rowgen as RG
    n1 = RG.grid_rows_count([p for p in pkgs if p['row']['owner'] < 35], 33, PAGE_ROWS)
    build = 32 if n1 == 33 else n1
    n2 = len(page2_rows(pkgs, work))
    nrows = PAGE_ROWS + n2 if n2 else n1
    out = [('OVL_MENU_APP', MB_TABLE + 4 * HK_PG_END, struct.pack('<I', build))]
    base = RG.IMAGES['OVL_MENU_APP'][1]
    for va in ROW_BOUNDS:
        w = struct.unpack_from('<I', work['OVL_MENU_APP'], va - base)[0]
        out.append(('OVL_MENU_APP', va, struct.pack('<I', (w & 0xFFFF0000) | nrows)))
    return out


# ------------------------------------------------------------------ EXTRA.REG owner-tables section ("OTB1")
OTB_MAGIC = 0x3142544F                                 # "OTB1"
OTB_VERSION = 1
OTB_KEYREF = 1                                         # flags bit 0: u32 entries 0x8000xxxx = strings offset xxxx
OTB_STR = 0xFFFF                                       # slot of the strings record
OTB_ZERO = 2                                           # flags bit 1 (engine >= 2.8.4): a zero buffer, no data in the file
OTB_SELF = 4                                           # flags bit 2 (engine >= 2.8.7): stride 4, u32 0x4000xxxx = this record + xxxx
OTB_SELF_BASE = 0x40000000


def L_ZERO():
    return LAYOUTS[LAYOUT].get('zero_buffers', False)
KEYREF_BASE = 0x80000000


def _rowgen_part(spec, tid, part):
    for t, sp in spec:
        if t == tid:
            for p in sp['parts']:
                if p['part'] == part:
                    return p
    raise SystemExit('owner_tables rowgen %s / %s not found' % (tid, part))


def _key_target(work, img, key):
    """resident 4-aligned "key\\0" in the (installed) image -> its VA, else None"""
    import rowgen as RG
    base = RG.IMAGES[img][1]
    data = work[img]
    k = key.encode('ascii') + b'\0'
    o = data.find(k)
    while o >= 0:
        if o % 4 == 0:
            return o + base
        o = data.find(k, o + 1)
    return None


def otab_tables(pkgs, work):
    """-> {slot name: (stride, rows bytes (64 or the OQ list), flags, strings dict)}. work = {image: installed image
    bytes} (the roster's install: rowgen rows 33 / 34 already in place). Rows 0..n-1 = the installed image's rows (so
    the module's copy reads exactly what the disc reads for every owner the disc already serves); rows above = the
    package rows (owner > the image's last row) or the table's free value."""
    import rowgen as RG
    spec = RG.load_spec()
    rows = {p['row']['owner']: p for p in pkgs}
    strings = {}
    out = {}
    for name, dva, img, st, n_img, (kind, tid, part) in SLOTS:
        if kind == 'unlock':                        # P3.4: the installed rows to the -1 end + owners >= 35 + -1
            base = RG.IMAGES[img][1]
            prt = _rowgen_part(spec, tid, part)
            b = bytearray()
            o = dva - base
            seen = set()
            while struct.unpack_from('<i', work[img], o)[0] != -1:
                b += work[img][o:o + st]
                seen.add(struct.unpack_from('<i', work[img], o)[0])
                o += st
            ext = {}
            for ow in sorted(rows):
                if ow >= 35 and ow not in seen:
                    val, _ = RG.pack(rows[ow], prt, 'UNLOCK owner %d' % ow)
                    ext[ow] = val
            if GRID_ON:                             # P3.5 (Mat M4): a vanilla row a package took comes back here
                for ow, val in displaced_unlock(work).items():
                    ext.setdefault(ow, val)
            for ow in sorted(ext):
                b += ext[ow]
            b += struct.pack('<i', -1) + bytes(st - 4)
            out[name] = (st, bytes(b), 0)
            continue
        if kind == 'grid':                          # P3.5: the 34 page-1 rows (as installed) + the page-2 rows
            base = RG.IMAGES[img][1]
            b = bytes(work[img][dva - base:dva - base + st * PAGE_ROWS])
            out[name] = (st, b + b''.join(v for _, v in page2_rows(pkgs, work)), 0)
            continue
        if kind in ('hooks', 'stages'):             # P3.5: no record (the module publishes its own table); S1 (2.8.7):
            continue                                # the stage tables get records with the stage packages (S2)
        if kind == 'listrow':                       # P3.7: installed rows to the end marker + rows rowgen could not
            base = RG.IMAGES[img][1]               # place (slot "append", owner not listed) + the end marker
            prt = _rowgen_part(spec, tid, part)
            term = bytes.fromhex(prt['terminator'])
            b = bytearray()
            o = dva - base
            seen = set()
            while work[img][o:o + len(term)] != term:
                b += work[img][o:o + st]
                seen.add(struct.unpack_from(prt['fmt'], work[img], o)[0])
                o += st
            for ow in sorted(rows):
                q = rows[ow]
                if q['install'].get(prt['slot'].split('.', 1)[1]) == 'append' and ow not in seen:
                    val, _ = RG.pack(q, prt, '%s owner %d' % (name, ow))
                    b += val
            b += term + bytes(st - len(term))
            out[name] = (st, bytes(b), 0)
            continue
        if kind == 'paneltex':                      # P3.6: face picture ids per owner (Customization, Shop, Artifacts)
            out[name] = (st, paneltex_rows(pkgs), 0)
            continue
        if kind == 'buffer':                        # P3.4: a bigger load buffer (zeros; the game fills it)
            if L_ZERO():                            # 2.8.4: no bytes in the file (flag ZERO, rows = stride x rows)
                out[name] = (st, b'', OTB_ZERO, tid)
            else:
                out[name] = (st, bytes(st * tid), 0)
            continue
        if kind == 'oqlist':
            ent = []
            for o in range(OQ_OWNER0, NOWN):
                p = rows.get(o)
                ent.append(p['row']['oq_face_layout'] | p['row']['oq_face_pic'] << 16
                           if p and 'OQ_FACE' in p['row']['features'] else 0xFFFFFFFF)
            out[name] = (4, struct.pack('<%dI' % (len(ent) + 1), *(ent + [0])), 0)
            continue
        base = RG.IMAGES[img][1]
        b = bytearray(work[img][dva - base:dva - base + st * n_img])
        flags = 0
        for o in range(n_img, NOWN):
            p = rows.get(o)
            if kind == 'rowgen':
                prt = _rowgen_part(spec, tid, part)
                if p is None:
                    val = bytes.fromhex(prt['empty'])
                elif prt['kind'] == 'key_ptr':
                    key = p['row']['key']
                    tgt = _key_target(work, img, key) or _key_target(work, 'EBOOT', key)
                    if tgt is None:                 # no resident string: the strings record (module memory)
                        val = ('KEY', key)
                    else:
                        val = struct.pack('<I', tgt)
                else:
                    val, _ = RG.pack(p, prt, '%s owner %d' % (name, o))
                if prt['kind'] == 'key_ptr':
                    flags |= OTB_KEYREF
            elif kind == 'image':
                val = bytes(st)
            else:                                   # OXT columns above row 35 (vanilla-style default / package value)
                val = _oxt_row(tid, o, p, rows)
            if isinstance(val, tuple):
                b += bytes(4)                       # placeholder, resolved in otab_bytes
                strings[val[1]] = None
                out.setdefault('_keyrefs', []).append((name, o, val[1]))
            else:
                if len(val) != st:
                    raise SystemExit('%s owner %d: row %d B, stride %d' % (name, o, len(val), st))
                b += val
        out[name] = (st, bytes(b), flags)
    return out, strings


def _oxt_row(tid, o, p, rows):
    """OXT column value for owner / record o >= 36: the P2.3 vanilla formulas, the package value when there is one"""
    if tid == 'VIEWER_OWNER':                           # indexed by Museum record
        own = [q for q in rows.values() if q['row']['museum_record'] == o]
        return struct.pack('<h', own[0]['row']['owner'] if own else -1)
    if tid == 'PIC_IDX':
        return struct.pack('<h', p['row']['pic_slot'] if p else o - 1)
    if tid == 'PARTY_FRAME':
        return struct.pack('<H', p['row']['party_frame'] if p else 0)
    if tid == 'SETUP_OFF':
        return struct.pack('<h', 10 * p['row']['setup_frame'] if p else 10 * (o - 1))
    if tid == 'REC_ICON':
        return struct.pack('<I', p['install'].get('records_icon', 0) if p else 0)
    raise SystemExit('unknown OXT column %s' % tid)


def otab_bytes(pkgs, work, stages=()):
    """the EXTRA.REG "OTB1" section: header (magic, u16 count, u16 version), count x 16-B records (u16 slot, u16 stride,
    u16 rows, u16 flags, u32 data offset from the section start, u32 data length), then the data blocks (4-aligned).
    A strings record (slot 0xFFFF, stride 1) holds the name keys that have no resident string; KEYREF tables point at
    them with 0x80000000 | offset (the module relocates)."""
    tabs, strings = otab_tables(pkgs, work)
    tabs.update(stage_tables(stages, work))             # S2 (engine >= 2.8.7): the stage slots
    keyrefs = tabs.pop('_keyrefs', [])
    sblob = b''
    soff = {}
    for k in sorted(strings):
        soff[k] = len(sblob)
        sblob += k.encode('ascii') + b'\0'
    sblob += bytes(-len(sblob) % 4)
    for name, o, key in keyrefs:                        # resolve placeholders
        st, b, fl = tabs[name][:3]
        b = bytearray(b)
        struct.pack_into('<I', b, st * o, KEYREF_BASE | soff[key])
        tabs[name] = (st, bytes(b), fl)
    recs = [(SLOT[name], v[0], v[3] if len(v) > 3 else len(v[1]) // v[0], v[2], v[1])
            for name, v in sorted(tabs.items(), key=lambda kv: SLOT[kv[0]])]
    if sblob:
        recs.append((OTB_STR, 1, len(sblob), 0, sblob))
    cap = LAYOUTS[LAYOUT].get('otb_max', OTB_MAX_DEFAULT)
    if len(recs) > cap:                                 # the module refuses a bigger section (every table vanilla)
        raise ValueError('owner tables: %d records but engine %s takes at most %d per section' % (len(recs), LAYOUT, cap))
    hdr_len = 8 + 16 * len(recs)
    data = b''
    rec_b = b''
    for slot, st, n, fl, b in recs:
        off = hdr_len + len(data)
        rec_b += struct.pack('<HHHHII', slot, st, n, fl, off, len(b))
        data += b + bytes(-len(b) % 4)
    return struct.pack('<IHH', OTB_MAGIC, len(recs), OTB_VERSION) + rec_b + data


def otab_decode(b):
    """-> {slot: dict(stride, rows, flags, data)} (raises on a malformed section; the module's rules)"""
    magic, n, ver = struct.unpack_from('<IHH', b, 0)
    assert magic == OTB_MAGIC and ver == OTB_VERSION and 8 + 16 * n <= len(b), 'bad OTB1 header'
    out = {}
    for i in range(n):
        slot, st, rows, fl, off, ln = struct.unpack_from('<HHHHII', b, 8 + 16 * i)
        assert off % 4 == 0 and off + ln <= len(b) and off >= 8 + 16 * n, 'record %d outside the section' % i
        if fl & OTB_ZERO:                               # 2.8.4: a zero buffer (no data)
            assert ln == 0 and rows, 'record %d: ZERO with data' % i
        else:
            assert st * rows == ln, 'record %d: stride x rows != length' % i
        assert slot not in out, 'slot %d twice' % slot
        out[slot] = dict(stride=st, rows=rows, flags=fl, data=bytes(st * rows) if fl & OTB_ZERO else b[off:off + ln])
    return out


def site_ranges(imgs=None):
    """code_sites.json rows: the runs of words that change against engine 2.7.0 (id p3_tables) + the installer data
    block OQ_LIST .. REC_FLAGS64 (id p3_roster_data)"""
    E = edits(imgs)
    out, cur = [], None
    for (img, va) in sorted(E):
        if cur and cur[0] == img and cur[2] == va:
            cur[2] = va + 4
        else:
            if cur:
                out.append(cur)
            cur = [img, va, va + 4, E[(img, va)][3]]
    if cur:
        out.append(cur)
    rows = [[img, '0x%08x' % lo_, '0x%08x' % hi_, SITE_ID, 'p33_tables.py', 'P3.3: ' + lab] for img, lo_, hi_, lab in out]
    if REC_FLAGS64 >= TRI_TAIL_HI:                      # 2.8.4: REC_FLAGS64 in the old SRC1 arrays
        rows.append(['EBOOT', '0x%08x' % REC_FLAGS64, '0x%08x' % (REC_FLAGS64 + NOWN), 'p3_roster_data',
                     'p33_tables.py', 'P3.9 installer data (engine 2.8.4): REC_FLAGS64 in the old SRC1 arrays'])
    rows.append(['EBOOT', '0x%08x' % OQ_LIST, '0x%08x' % (max(REC_MARK64, REC_FLAGS64 if REC_FLAGS64 < TRI_TAIL_HI else 0) + NOWN), 'p3_roster_data', 'p33_tables.py',
                 'P3.3 installer data (engine 2.8.0): OQ_LIST (OQ face pairs of owners 33, 34 + 0), REC_MARK64, '
                 'REC_FLAGS64'])
    return rows


# ------------------------------------------------------------------ checks
def _saves_ra(imgs, img, va):
    """the function containing va saves ra on its stack (prologue sw ra) - a jal there is safe"""
    for a in range(va, va - 4 * 4000, -4):
        w = word(imgs, img, a)
        if w >> 16 == 0x27BD and w & 0x8000:            # addiu sp,sp,-N
            for b in range(a, a + 4 * 40, 4):
                u = word(imgs, img, b)
                if u >> 16 == 0xAFBF:                    # sw ra,X(sp)
                    return True
            return False
    return False


def _is_branch(w):
    op = w >> 26
    return op in (1, 2, 3, 4, 5, 6, 7, 0x14, 0x15, 0x16, 0x17) or (op == 0 and (w & 63) in (8, 9) and w)


def selfcheck():
    imgs = images270()
    errs = []
    tail_end = max(REC_MARK64, REC_FLAGS64 if REC_FLAGS64 < TRI_TAIL_HI else 0) + NOWN
    if tail_end > TRI_TAIL_HI:
        errs.append('TRI tail overrun: 0x%08X > 0x%08X' % (tail_end, TRI_TAIL_HI))
    if REC_FLAGS64 >= TRI_TAIL_HI and not 0x089C2348 <= REC_FLAGS64 <= 0x089C2390 - NOWN:
        errs.append('REC_FLAGS64 0x%08X outside the old SRC1 arrays' % REC_FLAGS64)
    if NAMEH + 4 * len(nameh()) > OXT_SPARE_HI:
        errs.append('NAMEH overruns the OXT spare words')
    if len(asm(oq_build(), OQ_BUILD)) > OQ_BUILD_WORDS:
        errs.append('OQ_BUILD %d words > %d' % (len(asm(oq_build(), OQ_BUILD)), OQ_BUILD_WORDS))
    for a in range(OTP_VA, tail_end, 4):                 # the new EBOOT data / code lands on clean, untouched words
        if word(imgs, 'EBOOT', a, 0) != word(imgs, 'EBOOT', a, 1):
            errs.append('EBOOT 0x%08X is not clean on engine 2.7.0' % a)
            break
    for a in range(NAMEH, OXT_SPARE_HI, 4):
        if word(imgs, 'EBOOT', a, 0) != word(imgs, 'EBOOT', a, 1):
            errs.append('OXT spare 0x%08X is not clean on engine 2.7.0' % a)
            break
    S = sites(imgs)
    for lab, img, va, old, new, kind in S:
        if kind in ('oxt', 'ref') and any(_is_branch(x) and (x >> 26) == 3 for x in new):
            if not _saves_ra(imgs, img, va):
                errs.append('%s: jal in a function that does not save ra' % lab)
        for i, x in enumerate(new if kind != 'data' else []):   # no branch / jump in another one's delay slot
            if _is_branch(x):
                prev = new[i - 1] if i else word(imgs, img, va - 4)
                if _is_branch(prev):
                    errs.append('%s: branch at 0x%08X in a delay slot' % (lab, va + 4 * i))
    E = edits(imgs)
    n_img = {}
    for (img, va) in E:
        n_img[img] = n_img.get(img, 0) + 1
    return errs, S, E, n_img


def main():
    a = sys.argv[1:]
    if '--selfcheck' in a:
        errs, S, E, n = selfcheck()
        for e in errs:
            print('ERROR', e)
        print('sites %d, changed words vs engine 2.7.0: %d %s' % (len(S), len(E), n))
        print('EBOOT: OTP1 0x%08X (%d slots), H_PIC2 0x%08X, H_PIC 0x%08X, OQ_LIST 0x%08X, REC_MARK64 0x%08X, '
              'REC_FLAGS64 0x%08X .. 0x%08X (TRI tail ends 0x%08X); NAMEH 0x%08X .. 0x%08X' % (
                  OTP_VA, len(SLOTS), H_PIC2, H_PIC, OQ_LIST, REC_MARK64, REC_FLAGS64, REC_FLAGS64 + NOWN, TRI_TAIL_HI,
                  NAMEH, NAMEH + 4 * len(nameh())))
        print('selfcheck: %s' % ('PASS' if not errs else 'FAIL'))
        return 1 if errs else 0
    if '--sites' in a:
        print(json.dumps(site_ranges(), indent=1))
        return 0
    if '--print' in a:
        for (img, va), (o, n, c, lab) in sorted(edits().items()):
            print('%-14s 0x%08X %08x -> %08x  (clean %08x)  %s' % (img, va, o, n, c, lab))
        return 0
    if '--json' in a:
        import pkgformat as P
        out = a[a.index('--json') + 1]
        with open(out, 'wb') as f:
            f.write(P.canon_bytes(doc()))
        print('wrote %s' % out)
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
