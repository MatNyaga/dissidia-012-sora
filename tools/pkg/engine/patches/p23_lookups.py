"""P2.3 steps 4-7 (notes/phase2/P2.3-home.md, P2.3-pictures.md, P2.3-museum.md, P2.3-oqface.md, P2.3-flags.md):
the table-shaped owner lookups of R4 move to small per-owner tables written by the installer ("OXT", decision 1)
in the freed EBOOT block 0x089A8B94-0x089A8F0C, plus three small EBOOT helpers (BGM fallback -> REG_ROW, Jukebox
gates -> package flag ranges, Original Quest face builder). No owner-33 constant is left at these sites.

  python3 -I tools/pkg/engine/patches/p23_lookups.py DISC [--upto STEP] [--registry NAME ...] [--dry] [--rollback]
  python3 -I tools/pkg/engine/patches/p23_lookups.py --sites [--upto STEP]       code_sites.json ranges (json)
  python3 -I tools/pkg/engine/patches/p23_lookups.py --selfcheck                 re-assemble + layout checks
  STEP = pictures | museum | oqface | flags (cumulative, default flags = everything); --registry default: sora

Steps (each its own test disc, one cumulative recipe tools/pkg/engine/build_p23.sh):
  pictures (C3 + C4 + C5, C9): PIC_IDX (13 + 2 picture sites), PARTY_FRAME (party slots), SETUP_OFF (setup banner
           frame rows, player + CPU), PANEL_SPRITE (Characters panel sprite cell)
  museum   (C6 + D4, Records append): VIEWER_OWNER (Museum View Character), REC_ICON (Records icon), REC_APPEND (the
           6th Records-list append, Chaos's in vanilla)
  oqface   (C7): OQ_PAIR + the EBOOT builder OQ_BUILD (vtable word 0x08A636BC); the menu builder back to clean
  flags    (C10 + BGM): FLAGPKG (Jukebox gates x3 -> EXTRA.REG flag ranges published by EXTRA.PRX >= 2.5.0) and
           BGM_FB (Labyrinth mode-7 fallback -> REG_ROW, decision 4); case 0xC tail + jump-table entry back to clean
Every site's "before" words are the R4 words (the oracle; P2.4 already cleaned the OXT block); the tables' before
bytes are the clean dead-function words. --rollback writes those back. Guards as p23_names.py (protected discs,
hard links, read-only, open in another process); every word is checked before the first write.
The R4 and clean words are not stored here (F9, 2026-10-25): each site keeps address, count and a sha256;
tools/pkg/engine/patches/gamewords.py reads them from the oracle disc / the clean dump and checks them. The new words
are our own code, assembled from their source lines.
"""
import glob
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
sys.path.insert(0, os.path.join(ROOT, 'tools/dlc'))
sys.path.insert(0, HERE)
from mips_asm import asm  # noqa: E402
import gamewords as GW    # noqa: E402  (F9: game words by address + sha256, read from the disc)
import p23_names as N     # noqa: E402  (ISO helpers)

STEPS = ['pictures', 'museum', 'oqface', 'flags']
DUMPS = os.path.join(ROOT, 'dumps')
PROTECTED = ['ULUS10566.iso', 'ULUS10566-P2-oracle-R4.iso', 'ULUS10566-R3.iso', 'ULUS10566-R4-test.iso',
             'ULUS10566-p18-installB.iso', 'ULUS10566-P23-rowgen.iso', 'ULUS10566-P23-names.iso',
             'ULUS10566-P24-exrun.iso', 'ULUS10566-P24-tri.iso', 'ULUS10566-P24-tri2.iso', 'ULUS10566-P24-reflect.iso',
             'ULUS10566-P24-shield.iso', 'ULUS10566-P24-items.iso']     # finished P23-<step> discs: chmod 444
PROTECTED_GLOBS = ['ULUS10566-test35*.iso', '*release*', 'release*/*.iso', 'release*/**/*.iso']
CLEAN = {'E': os.path.join(ROOT, 'dumps/extracted/EBOOT.elf'), 'M': os.path.join(ROOT, 'dumps/extracted/OVL_MENU_APP.ELF')}
IMG_NAME = {'E': 'EBOOT', 'M': 'OVL_MENU_APP'}

# ------------------------------------------------------------------ the OXT block (EBOOT, freed by P2.4)
OXT_LO, OXT_HI = 0x089A8B94, 0x089A8F0C            # 222 words of the never-called function 0x089A8B14
NOWN = 36                                           # owners 0..35 (35 = the hard owner limit; 34 = last package)
OXT_MAGIC = 0x3154584F                              # "OXT1"
HDR = OXT_LO                                        # u32 magic, u16 entries per table (36), s16 -2 = PIC_IDX[-1]
PIC_IDX = OXT_LO + 0x008                            # s16[36] picture index of owner o (vanilla o - 1)
PARTY_FRAME = OXT_LO + 0x050                        # u16[36] party-slot frame (vanilla 0x08B2D168[o - 1])
SETUP_OFF = OXT_LO + 0x098                          # s16[36] setup-banner frame row byte offset (vanilla 10 (o - 1))
VIEWER_OWNER = OXT_LO + 0x0E0                       # s16[36] Museum record -> owner (vanilla 0x08A358FC[rec])
REC_ICON = OXT_LO + 0x128                           # u32[36] Records icon of owner o (vanilla 0x08A40720[o])
PANEL_SPRITE = OXT_LO + 0x1B8                       # u8[36]  Characters-panel sprite owner (vanilla o)
OQ_PAIR = OXT_LO + 0x1DC                            # u32[2]  OQ face (layout | picture << 16) of owners 33, 34; -1 none
REC_APPEND = OXT_LO + 0x1E4                         # u8 (+3 pad) owner of the 6th Records append (vanilla 23 Chaos)
KEY_POOL = OXT_LO + 0x1E8                           # 2 x 8 B name-key strings for new keys (owners 34, 35; P2.3 Q8)
CODE_LO = OXT_LO + 0x1F8                            # helpers (96 words) up to OXT_HI
OQ_OWNERS = (33, 34)                                # FUN_08A53F58 shows faces for owners 1..34 (slti 35)
REG_ROW = 0x089A8B60                                # XSTB REG_ROW (12 words, P2.4 step 0)
FLAG_PTR, FLAG_N = 0x089A8B44, 0x089A8B48           # XSTB REG block +0x20 / +0x24 (EXTRA.PRX >= 2.5.0 publishes)

# vanilla sources of the table columns (clean images)
V_PARTY_FRAME = 0x08B2D168                          # u16, owner o reads [o - 1] (owner 32 reads the next table)
V_VIEWER = 0x08A358FC                               # s16 [rec] (34 entries; [34] = a live word = 8)
V_REC_ICON = 0x08A40720                             # u32 [o]
V_REC_APPEND = 23                                   # Chaos (the game's constant argument at 0x08A3D8F4)


def hi(a):
    return ((a + 0x8000) >> 16) & 0xFFFF


def lo(a):
    v = a & 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def W(s):
    return [int(x, 16) for x in s.split()]


# ------------------------------------------------------------------ code sites
# (label, step, image, va, R4 words (the oracle = "before"), new asm lines or ('clean', words) / ('words', words))


def remap(o):
    """R4: t1 = owner == 33 ? 245 : owner - 1 (t2, t3 temps).  OXT: t1 = PIC_IDX[owner] (t2 temp)."""
    return ['sll t1,%s,1' % o, 'lui t2,0x%x' % hi(PIC_IDX), 'addu t1,t1,t2', 'lh t1,%d(t1)' % lo(PIC_IDX)]


def remap_r4(o):
    w = asm(['addiu t1,%s,-1' % o, 'xori t2,t1,0x20', 'addiu t3,zero,245', 'movz t1,t3,t2'], 0)
    return w


def clean_party():
    return GW.clean('M', 0x08B2C520, 69, 'dae79ee4330ac84e2234ddb9ebafead9ad56de6508e46a259a85cc7763c9b04a')


def r4_party():
    return GW.r4('M', 0x08B2C520, 69, '40bd4e6df728927aa6d88ae04bcee161508828b0cd44c143b8f5af80fb5299a7')


def party_slots():
    """FUN_08B2C330 party member slots, 0x08B2C520..0x08B2C634 (69 words). Clean code with: s6 = PIC_IDX[owner]
    (s6 is free until 0x08B2C654; R4 used it the same way) in the first block (re-laid out like R4: redundant andi's
    dropped, lbu straight into a2, the lw into the jal delay slot); the three pictures add s6 (no `- 1`); the frame
    reads PARTY_FRAME[owner] instead of the stack copy 0x784(sp) = 0x08B2D168 [owner - 1]."""
    w = list(clean_party())
    first = asm(['sll t0,s0,1',                                   # beq delay slot (s0 == 0 leaves; t0 as R4)
                 'lui t1,0x%x' % hi(PIC_IDX), 'addu t0,t0,t1', 'lh s6,%d(t0)' % lo(PIC_IDX),
                 'lhu a1,0x14(a0)', 'lw a2,0x18(a0)', 'addu a1,a1,s7', 'sll a1,a1,2', 'addu a1,a2,a1',
                 'lhu a2,0x734(a0)', 'lw a1,4(a1)', 'addu a2,a2,s6', 'andi a3,a2,0xffff', 'lbu a2,0x16(a0)',
                 'lui s2,0x89d', 'jal 0x088d0984', 'lw a0,0x7830(s2)'], 0x08B2C520)
    w[0:17] = first
    base = 0x08B2C520
    ix = lambda va: (va - base) >> 2    # noqa: E731
    w[ix(0x08B2C5A0)] = asm(['addu a2,a2,s6'], 0)[0]              # face_r: base + PIC_IDX[owner]
    w[ix(0x08B2C5A8)] = 0                                          # (the game's `- 1` goes)
    w[ix(0x08B2C5F0)] = asm(['addu a2,a2,s6'], 0)[0]              # name
    w[ix(0x08B2C5F8)] = 0
    w[ix(0x08B2C614)] = asm(['lui a1,0x%x' % hi(PARTY_FRAME)], 0)[0]   # the game loads the stack copy 0x784(sp) here
    w[ix(0x08B2C628)] = asm(['lhu a1,%d(a1)' % lo(PARTY_FRAME)], 0)[0]  # the game reads frame [owner - 1] here
    return w


def setup_player_frame():
    """FUN_08AA44AC 0x08AA4500 (16 words): s5 = row table 0x08AA8864 (a2) + SETUP_OFF[owner] (s4 = owner - 1)."""
    return ['sll v0,s4,1', 'lui v1,0x%x' % hi(SETUP_OFF + 2), 'addu v0,v0,v1', 'lh v0,%d(v0)' % lo(SETUP_OFF + 2),
            'bne a1,zero,L2', 'or s1,a3,zero',
            'jal 0x088d9cfc', 'addu s5,v0,a2',                      # s5 is callee-saved: set in the delay slot
            'b C', 'lhu a1,0(s5)',
            'L2:', 'jal 0x088d9cd8', 'addu s5,v0,a2', 'lhu a1,4(s5)',
            'C:', 'lw a0,0x1ee4(s0)', 'lw a0,0xa8(a0)', 'nop']


def setup_pic(reg, lw_off):
    """FUN_08AA44AC 0x08AA4580 / FUN_08AA6148 0x08AA6278 (17 words): REG (owner - 1) = PIC_IDX[owner], then the
    vanilla picture call with its duplicate andi dropped and the lw in the jal delay slot."""
    return ['sll t0,%s,1' % reg, 'lui t1,0x%x' % hi(PIC_IDX + 2), 'addu t0,t0,t1', 'lh %s,%d(t0)' % (reg, lo(PIC_IDX + 2)),
            'lhu a1,8(a0)', 'lw a2,0xc(a0)', 'sll a1,a1,2', 'addu a1,a2,a1', 'lhu a2,0x582(a0)',
            'lw a1,%d(a1)' % lw_off, 'lbu a0,0xa(a0)', 'addu a2,a2,%s' % reg, 'andi a3,a2,0xffff', 'andi a2,a0,0xff',
            'lui s1,0x89d', 'jal 0x088d0984', 'lw a0,0x7830(s1)']


def setup_cpu_frame():
    """FUN_08AA6148 0x08AA61D8 (9 words): s6 = row table + SETUP_OFF[owner] (s5 = owner - 1, 0 on the random path)."""
    return ['sll a1,s5,1', 'lui t1,0x%x' % hi(SETUP_OFF + 2), 'addu a1,a1,t1', 'lh a1,%d(a1)' % lo(SETUP_OFF + 2),
            'addu s6,a1,s6', 'addu a1,s6,t2', 'lhu a1,0(a1)', 'nop', 'nop']


def char_panel():
    """FUN_08AFF218 0x08AFF2E4 (14 words): t9 = PANEL_SPRITE[owner]; s4 = sprite owner after the equip-bit test
    (R4: t9 = (owner < 33) + owner, s4 = t9 - 1). `bgez s4` replaces the game's two-word compare with -1 (the list
    ends with -1, every other entry is an owner >= 1; checked on the disc)."""
    return ['lui t9,0x%x' % hi(PANEL_SPRITE), 'bgez s4,0x08aff2fc', 'addu t9,t9,s4',
            'ori a1,zero,0', 'b 0x08aff3a4', 'ori a0,zero,0',
            'addiu a0,s4,-1', 'ori a1,zero,1', 'sllv a0,a1,a0', 'and a0,s3,a0', 'beq a0,zero,0x08aff380',
            'lbu t9,%d(t9)' % lo(PANEL_SPRITE),                     # delay: both paths need the sprite owner
            'addiu a0,s4,-1', 'or s4,t9,zero']


def viewer():
    """FUN_08A3200C (7 words): vanilla shape, base 0x08A358FC -> VIEWER_OWNER."""
    return ['lw a0,0x44(a0)', 'lui a1,0x%x' % hi(VIEWER_OWNER), 'addu a0,a0,a0', 'addiu a1,a1,%d' % lo(VIEWER_OWNER),
            'addu a0,a0,a1', 'jr ra', 'lh v0,0(a0)']


def rec_append():
    """0x08A3D8F0 (2 words): the 6th Records append (the game calls 0x08a3d790 with the constant 23 = Chaos, R4 33)
    goes through REC_HELP, which loads the owner from REC_APPEND and tail-jumps (ra = 0x08A3D8F8 as before). No room
    in place: the following word sets the next call's argument (host test)."""
    return ['jal 0x%08x' % REC_HELP, 'lui a1,0x%x' % hi(REC_APPEND)]


def rec_help():
    return ['j 0x08a3d790', 'lbu a1,%d(a1)' % lo(REC_APPEND)]


def gate(ovr, one):
    """Jukebox gate tail (4 words at L1): a2 = FLAGPKG(a1); listed by the 1372 override only when not a package flag."""
    return ['jal 0x%08x' % FLAGPKG, 'nop', 'sltu a2,a2,%s' % ovr, 'movn a0,%s,a2' % one]


# helper addresses (CODE_LO..OXT_HI)
FLAGPKG = CODE_LO
BGM_FB = CODE_LO + 4 * 26
OQ_BUILD = CODE_LO + 4 * 40
REC_HELP = CODE_LO + 4 * 74


def flagpkg():
    """in a1 = flag (u16), out a2 = 1 when a1 lies in a package gate-flag range (EXTRA.REG, published by EXTRA.PRX:
    FLAG_PTR = u32 array lo | count << 16, FLAG_N = ranges); 0 without module / registry. Clobbers at, a2 only (v0/v1
    saved on a 16-B frame). List builders only (Jukebox), never per frame."""
    return ['lui at,0x%x' % hi(FLAG_N), 'lw a2,%d(at)' % lo(FLAG_N), 'beq a2,zero,NO', 'lw at,%d(at)' % lo(FLAG_PTR),
            'addiu sp,sp,-16', 'sw v1,0(sp)', 'sw v0,4(sp)',
            'L:', 'lw v1,0(at)', 'andi v0,v1,0xffff', 'subu v0,a1,v0', 'srl v1,v1,16', 'sltu v1,v0,v1',
            'bne v1,zero,YES', 'addiu a2,a2,-1', 'bne a2,zero,L', 'addiu at,at,4',
            'b OUT', 'ori a2,zero,0',
            'YES:', 'ori a2,zero,1',
            'OUT:', 'lw v1,0(sp)', 'lw v0,4(sp)', 'jr ra', 'addiu sp,sp,16',
            'NO:', 'jr ra', 'nop']


def bgm_fb():
    """FUN_0888B544 case 7 (Labyrinth) after the pick (+0x804 = v0 stored, entered by `j`): a pick -> epilogue;
    no BGM (-1) for an opponent with a registry row (REG_ROW, decision 4) -> the mode-0/4 stage picker at 0x0888B5B0
    with s1 = 0x09AFC900 and s2 = 0 (R4's join); anything else -> epilogue (vanilla -1, e.g. Chaos / Feral Chaos)."""
    return ['bgez v0,EPI', 'lui s1,0x9b0', 'addiu s1,s1,-0x3700',
            'jal 0x%08x' % REG_ROW, 'lbu a0,0(s1)',
            'beq v0,zero,EPI', 'ori s2,zero,0',
            'lbu v0,0(v0)', 'bne v0,a0,EPI', 'nop',
            'j 0x0888b5b0', 'nop',
            'EPI:', 'j 0x0888b6c4', 'nop']


def oq_build():
    """vtable 0x08A63680 +0x3C (was FUN_08A62530): run the clean builder (38 vanilla handles, base-class call
    included), then one handle per OQ_PAIR entry that is not -1, stored in the face table 0x08A54638[owner]
    (FUN_08A53F58 treats an entry >= 64 as a handle, R4). Frame 16 B (game calls)."""
    face = 0x08A54638 + 4 * OQ_OWNERS[0]
    end = OQ_PAIR + 4 * len(OQ_OWNERS)
    return ['addiu sp,sp,-16', 'sw s0,0(sp)', 'sw s1,4(sp)', 'sw ra,8(sp)',
            'jal 0x08a62530', 'nop',
            'lui s0,0x%x' % hi(face), 'addiu s0,s0,%d' % lo(face),
            'lui s1,0x%x' % hi(OQ_PAIR), 'addiu s1,s1,%d' % lo(OQ_PAIR),
            'L:', 'lw t0,0(s1)', 'addiu t1,t0,1', 'beq t1,zero,NEXT', 'andi a2,t0,0xffff',
            'srl a3,t0,16', 'lui a0,0x89d', 'lw a0,0x7830(a0)', 'jal 0x088d0700', 'ori a1,zero,0x1a',
            'sw v0,0(s0)',
            'lui a0,0x89d', 'lw a0,0x7830(a0)', 'jal 0x088cf970', 'or a1,v0,zero',
            'NEXT:', 'addiu s1,s1,4', 'lui t0,0x%x' % hi(end), 'addiu t0,t0,%d' % lo(end),
            'bne s1,t0,L', 'addiu s0,s0,4',
            'lw s0,0(sp)', 'lw s1,4(sp)', 'lw ra,8(sp)', 'jr ra', 'addiu sp,sp,16']


def code_lines():
    return [(FLAGPKG, flagpkg(), 'flags'), (BGM_FB, bgm_fb(), 'flags'), (OQ_BUILD, oq_build(), 'oqface'),
            (REC_HELP, rec_help(), 'museum')]


R4_GATES = [(0x08A36DDC, 'e89083777196ae02bbe3dd1d04e1a5eb50e407cbb7df2135a83d394c8bf70f3c', 'fp', 's3', 'FUN_08a36d1c music records (R4: 1263..1270)'),
            (0x08A36FA8, 'c7bfc023931dde32e24eb99bb65e6dfd971d3487fc57cbc85c7b22fded7ac464', 's3', 's7', 'FUN_08a36ee8 voice characters (R4: 925)'),
            (0x08A37104, '7dae5afa4f63fc649f913fd3df58ebe483de74b2e16c68baa7e56f05bb34d5d6', 's7', 's3', 'FUN_08a37024 voice rows (R4: 888)')]
REMAPS = [(0x08A8D138, 's1', 'story FUN_08a8d0d8 face_r'), (0x08A8D190, 's1', 'story FUN_08a8d0d8 name'),
          (0x08AAC364, 's1', 'free-battle party module'), (0x08AAC49C, 'a0', 'free-battle party module'),
          (0x08AACCDC, 's0', 'free-battle party module'), (0x08AACE8C, 'a1', 'free-battle party module'),
          (0x08B263A0, 's0', 'Level Adjust face'), (0x08B26400, 's0', 'Level Adjust name'),
          (0x08B2DBA4, 's4', 'party select / arrange'), (0x08B30BE0, 's1', 'Original Quest grid face'),
          (0x08B30C24, 's1', 'Original Quest grid name')]


def sites():
    """[(label, step, image, va, old words (R4), new words, source lines or note)]"""
    S = []
    for va, o, what in REMAPS:
        S.append(('C3 %s 0x%08X' % (what, va), 'pictures', 'M', va, remap_r4(o), asm(remap(o), va), remap(o)))
    S.append(('C3 party list FUN_08b2aa04 0x08B2AB64', 'pictures', 'M', 0x08B2AB64, GW.r4('M', 0x08B2AB64, 4, '3ffccb9c938c711cb25b11e0be42a41f7fa528e4f361f4d9796b8a22dea91148'),
              asm(['sll a1,a1,1', 'lui t1,0x%x' % hi(PIC_IDX), 'addu a1,a1,t1', 'lh a1,%d(a1)' % lo(PIC_IDX)], 0x08B2AB64),
              'a1 = PIC_IDX[a1] (R4: a1 = a1 - 1, 32 -> 245)'))
    S.append(('C3+C4 party slots FUN_08b2c330', 'pictures', 'M', 0x08B2C520, r4_party(), party_slots(),
              'clean + PIC_IDX in s6 + PARTY_FRAME (party_slots doc)'))
    pf = setup_player_frame()
    S.append(('C5 setup banner frame row (player) FUN_08aa44ac', 'pictures', 'M', 0x08AA4500,
              GW.r4('M', 0x08AA4500, 16, '4b690427e2e5c13cf1d2928073fef65a34ed846acf071aa5696d387f371f3692'), asm(pf, 0x08AA4500), pf))
    sp = setup_pic('s4', 0)
    S.append(('C5 setup banner picture (player) FUN_08aa44ac', 'pictures', 'M', 0x08AA4580,
              GW.r4('M', 0x08AA4580, 17, '43ec4bc4b3cc9a7f392d525b8bacda3e7928f55b58779182d6234bbb9d7f188e'), asm(sp, 0x08AA4580), sp))
    cf = setup_cpu_frame()
    S.append(('C5 setup banner frame row (CPU) FUN_08aa6148', 'pictures', 'M', 0x08AA61D8,
              GW.r4('M', 0x08AA61D8, 9, '2333974e14c5ab4d0afe0abf4129a86b04f7413bd937cb21c9a39e517c21ecb0'),
              asm(cf, 0x08AA61D8), cf))
    cp = setup_pic('s5', 4)
    S.append(('C5 setup banner picture (CPU) FUN_08aa6148', 'pictures', 'M', 0x08AA6278,
              GW.r4('M', 0x08AA6278, 17, '7923277d91ed53bdab4c4f12ee1ddeb2851f2c6a17f459739baa466527fa492e'), asm(cp, 0x08AA6278), cp))
    ch = char_panel()
    S.append(('C9 Characters panel FUN_08aff218 sprite owner', 'pictures', 'M', 0x08AFF2E4,
              GW.r4('M', 0x08AFF2E4, 14, '6d7c9396c69d5dc38c97ca5ec6faffd4702e77b820acf9e6891f46d6c88a038d'), asm(ch, 0x08AFF2E4), ch))
    S.append(('C9 Characters panel hide path (clean lw 4(a0), t9 = sprite owner)', 'pictures', 'M', 0x08AFF398,
              GW.r4('M', 0x08AFF398, 1, '2b98c079faecdca039c731111048be20845a735c64e0584d4c8eeb561bf605d8'), GW.clean('M', 0x08AFF398, 1, 'be0b06aeb4f7d0d24557f04c3145558005d951b1a6ef41a7e0d2bb383bfe35c0'), 'clean word'))
    # museum
    vw = viewer()
    S.append(('C6 Museum viewer FUN_08a3200c record -> owner', 'museum', 'M', 0x08A3200C,
              GW.r4('M', 0x08A3200C, 7, '557f29cbbf6a5f2235ac05c6971944fe0acee52e5fbc9d06998067d4c0f12139'), asm(vw, 0x08A3200C), vw))
    S.append(('C6 Museum viewer FUN_08a32284 back to clean', 'museum', 'M', 0x08A32288,
              GW.r4('M', 0x08A32288, 30, 'e3970123fa9ca4d4cbf8f6e9f40d306a0bb58244c488ef2b6c62698149ba190b'),
              GW.clean('M', 0x08A32288, 30, 'f665e65b98dab58cf70d02a03a9c73d17e635e10b49a65cfc3fa1825b1269756'), 'clean words'))
    ri = ['lui a2,0x%x' % hi(REC_ICON + 4), 'sll a1,a0,2', 'addiu a2,a2,%d' % lo(REC_ICON + 4)]
    S.append(('D4 Records icon FUN_08a3f518 base 0x08A40724 -> REC_ICON + 4', 'museum', 'M', 0x08A3F578,
              GW.r4('M', 0x08A3F578, 3, '77c0b9506b107ed352a0f2b9132489c3ad6c6ebeaaeb27aa15a0190f713d4eea'), asm(ri, 0x08A3F578), ri))
    ra = rec_append()
    S.append(('C8 Records list 6th append (owner from REC_APPEND)', 'museum', 'M', 0x08A3D8F0,
              GW.r4('M', 0x08A3D8F0, 2, '9a408fffd274f74a5b6cfacd18444569ac7b3a220a5227c0e4e83689e8cd2b86'), asm(ra, 0x08A3D8F0), ra))
    # OQ face
    S.append(('C7 OQ handle builder FUN_08a62530 back to clean', 'oqface', 'M', 0x08A62530,
              GW.r4('M', 0x08A62530, 38, '678b7363dd5ff12a0d1f2dbb043e606cd29b1f9f6970537caae372f3ba7a2aed'),
              GW.clean('M', 0x08A62530, 38, '12a812c574d3890841579125168bd06cc9803b30a5707a043398505cbdba5870'), 'clean words'))
    S.append(('C7 OQ scene vtable 0x08A63680 +0x3C -> OQ_BUILD (EBOOT)', 'oqface', 'M', 0x08A636BC,
              GW.r4('M', 0x08A636BC, 1, 'b1762ebd422b3651edf95f200953381e4c4c29abc5b390185e5ec9464faa4b7d'), [OQ_BUILD], 'data word'))
    # flags
    for va, old, ovr, one, what in R4_GATES:
        g = gate(ovr, one)
        S.append(('C10 Jukebox gate %s' % what, 'flags', 'M', va, GW.r4('M', va, 4, old), asm(g, va), g))
    S.append(('BGM case 7 back to clean, tail -> BGM_FB', 'flags', 'E', 0x0888B61C,
              GW.r4('E', 0x0888B61C, 22, 'f2e7778fd6a749da93d32785bc2f48be190a603a0c92d9dd797aaf0f426624cb'),
              GW.clean('E', 0x0888B61C, 20, '1d34085e65de470673995595953bc69144ac3df93f0508ee4f35062a6efd3757') +
              asm(['j 0x%08x' % BGM_FB, 'nop'], 0x0888B66C), 'clean case 7 + j BGM_FB / nop at 0x0888B66C'))
    S.append(('BGM case 0xC back to clean (R4 tail)', 'flags', 'E', 0x0888B6A4, GW.r4('E', 0x0888B6A4, 4, '02c10515626674609ed6fa5b0d31774eab086e1feaf8affd7850882df536ff22'),
              GW.clean('E', 0x0888B6A4, 4, '952f42d80aab85709009f8fb54c1ffcf6ab24fd9307950ea451ddf21233a01b2'), 'clean words'))
    S.append(('BGM jump-table entry 12 back to clean', 'flags', 'E', 0x089CA530, GW.r4('E', 0x089CA530, 1, 'f53e3782e8a2a3d6893267f6d1e634d43dce5d996e3db7919616c0310d187497'), GW.clean('E', 0x089CA530, 1, '783faccae4be984fe2f4ec63e72aaf669d5931176f448e8ab6140d9fc51a4c5d'),
              'clean word'))
    return S


# ------------------------------------------------------------------ tables (install-time data)
_CLEAN = {}


def _clean(im):
    if im not in _CLEAN:
        d = open(CLEAN[im], 'rb').read()
        seg = N.EBOOT_SEG if im == 'E' else N.MENU_SEG
        _CLEAN[im] = (d, seg)
    return _CLEAN[im]


def cu(im, fmt, va):
    d, (foff, base) = _clean(im)
    return struct.unpack_from(fmt, d, foff + va - base)


def roster(names):
    import registry as R
    out = []
    for n in names:
        s = R.load_source(os.path.join(ROOT, 'tools/dlc/registry/%s.json' % n))
        out.append(s)
    out.sort(key=lambda s: s['row']['owner'])
    own = [s['row']['owner'] for s in out]
    if len(set(own)) != len(own) or any(not 33 <= o <= 34 for o in own):
        raise SystemExit('roster owners %s: need unique owners 33..34 (owner limit; P2.7 for more)' % own)
    return out


def tables(pkgs):
    """[(label, step, va, bytes)] for the roster; vanilla columns from the clean images"""
    rows = {p['row']['owner']: p for p in pkgs}
    T = []
    hdr = struct.pack('<IHh', OXT_MAGIC, NOWN, -2)     # the -2 doubles as PIC_IDX[-1] (vanilla owner -1 -> base - 2)
    pic = [o - 1 for o in range(NOWN)]
    frame = [cu('M', '<H', V_PARTY_FRAME + 2 * (o - 1))[0] for o in range(NOWN)]
    setup = [10 * (o - 1) for o in range(NOWN)]
    sprite = list(range(NOWN))
    for o, p in rows.items():
        r = p['row']
        pic[o] = r['pic_slot']
        frame[o] = r['party_frame']
        setup[o] = 10 * r['setup_frame']
        sprite[o] = r['panel_sprite']
        if r['pic_slot_party'] != r['pic_slot'] + 1:
            raise SystemExit('%s: pic_slot_party must be pic_slot + 1 (party slots read PIC_IDX + 1)' % p['package'])
    T.append(('OXT header', 'pictures', HDR, hdr))
    T.append(('PIC_IDX s16[36]', 'pictures', PIC_IDX, struct.pack('<%dh' % NOWN, *pic)))
    T.append(('PARTY_FRAME u16[36]', 'pictures', PARTY_FRAME, struct.pack('<%dH' % NOWN, *frame)))
    T.append(('SETUP_OFF s16[36]', 'pictures', SETUP_OFF, struct.pack('<%dh' % NOWN, *setup)))
    T.append(('PANEL_SPRITE u8[36]', 'pictures', PANEL_SPRITE, bytes(sprite)))
    view = [cu('M', '<h', V_VIEWER + 2 * k)[0] for k in range(NOWN)]       # vanilla reads (34, 35 past the table)
    icon = [cu('M', '<I', V_REC_ICON + 4 * o)[0] for o in range(NOWN)]
    app = V_REC_APPEND
    for o, p in rows.items():
        r, ins = p['row'], p['install']
        mr = r['museum_record']
        if mr:
            if not 34 <= mr < NOWN:
                raise SystemExit('%s: museum_record %d (vanilla records 0..33; table 0..35)' % (p['package'], mr))
            view[mr] = o
        if 'records_icon' in ins:
            icon[o] = ins['records_icon']
        if ins.get('records_append'):
            if app != V_REC_APPEND:
                raise SystemExit('two packages claim the Records append slot')
            app = o
    T.append(('VIEWER_OWNER s16[36]', 'museum', VIEWER_OWNER, struct.pack('<%dh' % NOWN, *view)))
    T.append(('REC_ICON u32[36]', 'museum', REC_ICON, struct.pack('<%dI' % NOWN, *icon)))
    T.append(('REC_APPEND u8', 'museum', REC_APPEND, bytes([app, 0, 0, 0])))
    pairs = []
    for o in OQ_OWNERS:
        p = rows.get(o)
        if p and 'OQ_FACE' in p['row']['features']:
            pairs.append(p['row']['oq_face_layout'] | p['row']['oq_face_pic'] << 16)
        else:
            pairs.append(0xFFFFFFFF)
    T.append(('OQ_PAIR u32[2]', 'oqface', OQ_PAIR, struct.pack('<2I', *pairs)))
    T.append(('KEY_POOL 2 x 8 B (roster keys without a resident string; Sora reuses sev120)', 'pictures', KEY_POOL,
              key_pool_bytes(pkgs)))
    for va, lines, step in code_lines():
        T.append(('code %s' % {FLAGPKG: 'FLAGPKG', BGM_FB: 'BGM_FB', OQ_BUILD: 'OQ_BUILD', REC_HELP: 'REC_HELP'}[va], step, va,
                  struct.pack('<%dI' % len(asm(lines, va)), *asm(lines, va))))
    return T


def key_pool_bytes(pkgs):
    """KEY_POOL content (16 B): 0, and the roster's new keys at their slots. 2026-10-22 (P2.7): the slot rule is
    rowgen's key_pool part (owner_tables key_pool; a key gets a slot when an image of the 5 key tables has no resident
    string for it), so the installer words (rowgen / p27_words.py) and this table always agree. A roster whose keys
    are all resident (Sora: sev120) -> 16 zero bytes, as before."""
    out = bytearray(16)
    if not pkgs:
        return bytes(out)
    sys.path.insert(0, os.path.join(ROOT, 'tools/pkg'))
    import rowgen
    g = rowgen.generate(pkgs, rowgen.DiscImages(rowgen.CLEAN_DEFAULT, need_clean=True))
    for key, va in g.key_pool.items():
        if not KEY_POOL <= va < KEY_POOL + 16:
            raise SystemExit('rowgen KEY_POOL slot 0x%08X outside the OXT KEY_POOL 0x%08X' % (va, KEY_POOL))
        k = va - KEY_POOL
        out[k:k + 8] = key.encode('ascii') + bytes(8 - len(key))
    return bytes(out)


# ------------------------------------------------------------------ checks
def selfcheck():
    errs = []
    lay = [(HDR, 8), (PIC_IDX, 2 * NOWN), (PARTY_FRAME, 2 * NOWN), (SETUP_OFF, 2 * NOWN), (VIEWER_OWNER, 2 * NOWN),
           (REC_ICON, 4 * NOWN), (PANEL_SPRITE, NOWN), (OQ_PAIR, 4 * len(OQ_OWNERS)), (REC_APPEND, 4), (KEY_POOL, 16)]
    for (a, n), (b, _) in zip(lay, lay[1:]):
        if a + n != b:
            errs.append('layout gap/overlap 0x%08X + %d != 0x%08X' % (a, n, b))
    if KEY_POOL + 16 != CODE_LO:
        errs.append('KEY_POOL end != CODE_LO')
    for va, lines, _ in code_lines():
        n = len(asm(lines, va))
        nxt = {FLAGPKG: BGM_FB, BGM_FB: OQ_BUILD, OQ_BUILD: REC_HELP, REC_HELP: OXT_HI}[va]
        if va + 4 * n > nxt:
            errs.append('helper 0x%08X: %d words overrun 0x%08X' % (va, n, nxt))
    for lab, step, im, va, old, new, src in sites():
        if len(old) != len(new):
            errs.append('%s: %d old words vs %d new' % (lab, len(old), len(new)))
    used = REC_HELP + 4 * len(asm(rec_help(), REC_HELP))
    return errs, used


def upto_steps(upto):
    return STEPS[:STEPS.index(upto) + 1]


def guard_disc(path):
    N.PROTECTED[:] = PROTECTED
    N.PROTECTED_GLOBS[:] = PROTECTED_GLOBS
    return N.guard_disc(path)


def plan(iso, steps, pkgs, rollback):
    img = N.load(iso)
    errs, out = [], []
    clean_oxt = cu('E', '<%dI' % ((OXT_HI - OXT_LO) // 4), OXT_LO)
    oxt_disc = img['E'].words(OXT_LO, (OXT_HI - OXT_LO) // 4)
    # context checks: the select-panel list (bgez in C9), the vtable word, REG block 0 on disc
    lst = [struct.unpack_from('<i', img['M'].data, img['M'].off(0x08B0119C + 4 * k))[0] for k in range(32)]
    end = lst.index(-1) if -1 in lst else None
    if end is None or any(not 1 <= x <= 34 for x in lst[:end]):
        errs.append('select-panel list 0x08B0119C: entries before -1 must be owners 1..34 (C9 bgez): %s' % lst)
    if img['E'].words(0x089A8B3C, 8) != [0] * 8:
        errs.append('XSTB REG block 0x089A8B3C..5B is not 0 on the disc')
    if img['E'].words(0x089A8B24, 1) != [0x42545358]:
        errs.append('no XSTB header at 0x089A8B24 (build the P2.4 layout first: p24_stubs.py --layout v2i)')
    for lab, step, im, va, old, new, src in sites():
        if step not in steps:
            continue
        cur = img[im].words(va, len(old))
        st = 'new' if cur == new else 'old' if cur == old else None
        if st is None:
            errs.append('%s %s 0x%08X: neither R4 nor P2.3 words: %s' % (lab, im, va, ' '.join('%08x' % x for x in cur)))
        out.append(('site', lab, im, va, cur, old if rollback else new, st))
    for lab, step, va, data in tables(pkgs):
        if step not in steps:
            continue
        n = len(data)
        k = (va - OXT_LO)
        cl = struct.pack('<%dI' % (OXT_HI - OXT_LO >> 2), *clean_oxt)[k:k + n]
        cur = struct.pack('<%dI' % (OXT_HI - OXT_LO >> 2), *oxt_disc)[k:k + n]
        st = 'new' if cur == data else 'old' if cur == cl else None
        if st is None:
            errs.append('%s at 0x%08X: neither the clean dead-function bytes nor the table' % (lab, va))
        out.append(('table', lab, 'E', va, cur, cl if rollback else data, st))
    # the rest of the OXT block must be clean (another writer?)
    owned = set()
    for lab, step, va, data in tables(pkgs):
        if step in steps:
            owned.update(range(va - OXT_LO, va - OXT_LO + len(data)))
    raw_cl = struct.pack('<%dI' % (OXT_HI - OXT_LO >> 2), *clean_oxt)
    raw_d = struct.pack('<%dI' % (OXT_HI - OXT_LO >> 2), *oxt_disc)
    bad = [k for k in range(len(raw_d)) if k not in owned and raw_d[k] != raw_cl[k]]
    if bad:
        errs.append('OXT block bytes outside this step set are not clean (first 0x%08X)' % (OXT_LO + bad[0]))
    return img, out, errs


def write(iso, img, out, dry):
    todo = [x for x in out if x[4] != x[5]]
    if dry:
        return todo
    with open(iso, 'r+b') as f:
        for kind, lab, im, va, cur, want, st in todo:
            b = struct.pack('<%dI' % len(want), *want) if kind == 'site' else want
            f.seek(img[im].iso_off(va))
            f.write(b)
        f.flush()
        os.fsync(f.fileno())
    img2 = N.load(iso)
    for kind, lab, im, va, cur, want, st in todo:
        b = struct.pack('<%dI' % len(want), *want) if kind == 'site' else want
        got = img2[im].data[img2[im].off(va):img2[im].off(va) + len(b)]
        if got != b:
            raise SystemExit('read-back failed at %s 0x%08X' % (im, va))
    return todo


def site_ranges(steps, pkgs):
    """code_sites.json ranges: exactly the words that differ from the oracle (R4) per step"""
    out = []
    for lab, step, im, va, old, new, src in sites():
        if step not in steps:
            continue
        runs = []
        for i, (a, b) in enumerate(zip(old, new)):
            if a != b:
                if runs and runs[-1][1] == va + 4 * i:
                    runs[-1][1] += 4
                else:
                    runs.append([va + 4 * i, va + 4 * i + 4])
        for a, b in runs:
            out.append([IMG_NAME[im], '0x%08x' % a, '0x%08x' % b, 'p23_%s' % step, 'p23_lookups.py', lab])
    out.append(['EBOOT', '0x%08x' % OXT_LO, '0x%08x' % OXT_HI, 'p23_oxt', 'p23_lookups.py',
                'P2.3 OXT block (appended last: extraction still files these words under item_code_hooks / '
                'item_battle_effects): header 0x089a8b94, tables, KEY_POOL, helpers FLAGPKG / BGM_FB / OQ_BUILD / '
                'REC_HELP (notes/phase2/P2.3-home.md)'])
    return out


def main():
    a = sys.argv[1:]
    upto = a[a.index('--upto') + 1] if '--upto' in a else 'flags'
    if upto not in STEPS:
        raise SystemExit('--upto must be one of %s' % ', '.join(STEPS))
    steps = upto_steps(upto)
    regs = [a[i + 1] for i, x in enumerate(a) if x == '--registry'] or ['sora']
    pkgs = roster(regs)
    if '--selfcheck' in a:
        errs, used = selfcheck()
        for e in errs:
            print('ERROR', e)
        print('OXT block 0x%08X-0x%08X: tables to 0x%08X, helpers FLAGPKG 0x%08X BGM_FB 0x%08X OQ_BUILD 0x%08X, '
              'used to 0x%08X (%d of %d words free)' % (OXT_LO, OXT_HI, CODE_LO, FLAGPKG, BGM_FB, OQ_BUILD, used,
                                                       (OXT_HI - used) // 4, (OXT_HI - OXT_LO) // 4))
        print('selfcheck: %s' % ('PASS' if not errs else 'FAIL'))
        sys.exit(1 if errs else 0)
    if '--sites' in a:
        print(json.dumps(site_ranges(steps, pkgs), indent=1))
        return
    args = [x for x in a if not x.startswith('--') and x not in regs and x != upto]
    if len(args) != 1:
        raise SystemExit(__doc__)
    iso = guard_disc(args[0]) if '--dry' not in a else os.path.realpath(args[0])
    rollback, dry = '--rollback' in a, '--dry' in a
    img, out, errs = plan(iso, steps, pkgs, rollback)
    for e in errs:
        print('ERROR', e)
    if errs:
        raise SystemExit('refused before any write (%d errors)' % len(errs))
    todo = write(iso, img, out, dry)
    for kind, lab, im, va, cur, want, st in out:
        print('  %-5s %-62s %s 0x%08X %s' % (kind, lab[:62], im, va, 'already' if cur == want else
                                             ('would write' if dry else 'written')))
    print('%s: %s (%d of %d items %s; steps %s; roster %s)' % (
        os.path.basename(iso), 'dry run' if dry else 'done', len(todo), len(out),
        'to change' if dry else 'changed', '+'.join(steps), ', '.join(p['package'] for p in pkgs)) if todo else
        '%s: already (%s, nothing to do)' % (os.path.basename(iso), '+'.join(steps)))


if __name__ == '__main__':
    main()
