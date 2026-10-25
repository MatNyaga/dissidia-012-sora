"""P2.5 (notes/phase2/P2.5-saves.md; design notes/phase2/P2.5-P2.7-saves-capacity.md §A.2/§A.3): the saved fighter
records of package fighters become generic. R4 (spot33_save + spot33_savefix + spot33_oqrecord) had "owner 33" in
five immediates (GET_RECORD 0x088CB180, SORA_REC 0x088CB304 / 0x088CB348 / 0x088CB35C, OQ has-record 0x089293E4).
Now every package owner with a record slot is handled by one rule and installer-written per-owner data:

  record slot index = 57 - owner (Sora 33 -> 24 = the 25th friend card's bytes, owner 34 -> 23 = the 24th card's)
  rec(owner)        = save base + 0x1FECC (card list) + slot * 0x10A8 + 0x10C
  friend-card cap   = the lowest installed slot index (rowgen D14 rule; both cap words + REC_CAP, same value)
  migration         = count > cap -> count = cap, then EVERY card in cap .. min(count, 25) - 1 that is not already a
                      valid record of its slot's owner is re-received by the game's own FUN_088f526c (the oldest
                      unlocked card of 0 .. cap-1 is replaced; locked cards never), then that slot's owner byte := 0
                      ("needs set-up"). Runs ONCE for all package slots together, before any record is set up.
  per owner         = rec[0] != owner -> FUN_088cbbb4(rec, owner); rec[0x777] != MARK -> FUN_088cbd24(rec, 1, level)
                      once, rec[0x777] = MARK (R4's SORA_REC steps 2 + 3, MARK per package)
  valid_record(i)   = rec[0] == 57 - i && 1 <= rec[1] <= 100 && (rec[0x777] != 0 || LEGACY[57 - i])

The data lives in the "SRC1" block in the tail of the TRI range (EBOOT 0x089C2340-0x089C2508, after the XSTB v2
fallbacks; P2.3-home §2 / P2.3-flags §6 "312 words after the fallbacks"); no module needed at run time, vanilla cost
(table loads only; no syscalls; the migration loop runs only while count > cap):
  P25_LO + 0x00  u32 "SRC1"
  P25_LO + 0x04  u8 REC_CAP (friend-card cap = lowest installed slot index; 25 = no package record), u8 36 entries,
                 u8 1 = version, u8 0
  P25_LO + 0x08  u8 REC_MARK[36]   catch-up marker of owner o; 0 = owner o has no package record (vanilla / absent)
  P25_LO + 0x2C  u8 REC_FLAGS[36]  bit 0 LEGACY: a record with marker 0 counts as valid during the migration (saves
                                   made before the marker existed: Sora's test20..test343 era; registry
                                   install.record_legacy, grandfathered packages only)
  P25_LO + 0x50  PKG_REC(a0 = owner) -> v0 = &record or 0 (frame 0x20, keeps s0..s7, sp 16-aligned)

Code sites (all in place; "before" = the R4 words of the frozen oracle, P2.4 left the TRI tail clean):
  GET_RECORD FUN_088CB164 (34 words): R4 structure kept, the owner-33 branch -> `jal PKG_REC` (0 -> vanilla blank)
  FUN_088CB2C0 (54 words, R4 SORA_REC) -> the clean words of the dead function again (nothing calls it any more)
  OQ has-record FUN_089293DC (21 words): owner 1..34 (vanilla bound) and REC_MARK[owner] != 0 -> 1, else vanilla
  friend-card caps 0x088F523C / 0x088F52A0 (card-count bound 0x18 on R4) = REC_CAP (equal for Sora only: no change vs R4)
LOOKUP FUN_088CB3B4 (R4's loop + blank-record tail) stays as R4 wrote it (no owner constant).

  python3 -I tools/pkg/engine/patches/p25_saves.py DISC [--registry NAME ...] [--dry] [--rollback]
  python3 -I tools/pkg/engine/patches/p25_saves.py --sites            code_sites.json ranges (id p25_saves, json)
  python3 -I tools/pkg/engine/patches/p25_saves.py --selfcheck        re-assemble + layout + cross checks
  --registry default: sora (sources tools/dlc/registry/NAME.json; the roster's RECORD_SLOT packages)
Guards as p23_lookups.py (protected discs, hard links, read-only, open in another process); every word is checked
before the first write; the disc must already hold the P2.4 XSTB v2 layout (p24_stubs.py --layout v2i).
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
sys.path.insert(0, os.path.join(ROOT, 'tools/dlc'))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
from mips_asm import asm  # noqa: E402
import p23_names as N     # noqa: E402  (ISO helpers)
import p23_lookups as L   # noqa: E402  (protected-disc list, clean-image reader)

DUMPS = os.path.join(ROOT, 'dumps')
PROTECTED = L.PROTECTED + ['ULUS10566-P23-pictures.iso', 'ULUS10566-P23-museum.iso', 'ULUS10566-P23-oqface.iso',
                           'ULUS10566-P23-flags.iso']      # finished P25-saves: chmod 444 (guard: read-only)
PROTECTED_GLOBS = L.PROTECTED_GLOBS

# ------------------------------------------------------------------ fixed addresses
P25_LO, P25_HI = 0x089C2340, 0x089C2508           # SRC1 block, tail of the TRI range (p24_stubs.py P25_BLOCK)
P25_MAGIC = 0x31435253                             # "SRC1"
NOWN = 36                                          # owners 0..35 (35 = hard owner limit; 34 = last package owner)
REC_CAP = P25_LO + 0x04
REC_MARK = P25_LO + 0x08
REC_FLAGS = P25_LO + 0x2C
PKG_REC = P25_LO + 0x50
GET_VA, LOOKUP_VA = 0x088CB164, 0x088CB3B4
CAVE_VA, CAVE_N = 0x088CB2C0, 54                   # R4 SORA_REC (54 of the dead function's 61 words)
OQ_VA = 0x089293DC                                 # FUN_089293dc, 21 words
CAP_SITES = {0x088F523C: 0x2A440000, 0x088F52A0: 0x28860000}   # the two vanilla "count < CAP" compares (clean CAP 25)
CARD_LIST, CARD_COUNT, CARD_SIZE, REC_OFF, CARDS = 0x1FECC, 0x39F34, 0x10A8, 0x10C, 25
SLOT_BASE = 57                                     # slot = 57 - owner (DECIDED 2026-10-20)
OWNER_MAX = 34                                     # save stats blocks hold owners 0..34 (35 = the totals row)
F_RECEIVE, F_RESET, F_LEARN, F_HAS = 0x088F526C, 0x088CBBB4, 0x088CBD24, 0x088CB1EC
OQ_CALLERS = 2                                     # FUN_089293dc: 2 OVL_MENU_APP jal sites (spot33_oqrecord)
LEGACY = 1                                         # REC_FLAGS bit 0


def hi(a):
    return ((a + 0x8000) >> 16) & 0xFFFF


def lo(a):
    v = a & 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def W(s):
    return [int(x, 16) for x in s.split()]


# ------------------------------------------------------------------ R4 words (the oracle = "before")
def r4_get():
    import spot33_savefix as SF
    return asm(SF.lines(SF.NEW_GET), GET_VA)


def r4_cave():
    import spot33_savefix as SF
    return asm(SF.lines(SF.SORA_REC), CAVE_VA)


def r4_oq():
    import spot33_oqrecord as OQ
    return asm(OQ.SRC.strip().split('\n'), OQ_VA)


# ------------------------------------------------------------------ new code
def get_record():
    """FUN_088CB164, 34 words. R4's frame / LOOKUP / multiply / blank paths unchanged; owner not in the vanilla list
    -> PKG_REC(owner) (a0 = owner: LOOKUP keeps a0 / a1); 0 -> the vanilla blank record."""
    return """
    addiu sp,sp,-0x10
    sw s0,0x0(sp)
    move s0,a0
    sw ra,0x4(sp)
    jal 0x088cb3b4
    _move a0,a1
    bgez v0,MUL
    _nop
    jal 0x%08x
    _nop
    beq v0,zero,BLANK
    _nop
    b END
    _nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
    nop
MUL:
    li t0,0x778
    mult v0,t0
    mflo t0
    addu v0,s0,t0
END:
    lw s0,0x0(sp)
    lw ra,0x4(sp)
    jr ra
    _addiu sp,sp,0x10
BLANK:
    lui a1,0x9af
    lw a0,-0x508(a1)
    j 0x088cb3e4
    _li t0,0x1
""" % PKG_REC


def pkg_rec(nown=None, rec_mark=None, rec_flags=None, r2=None):
    """PKG_REC(a0 = owner) -> v0 = the owner's record (set up + caught up) or 0 (no package record for that owner).
    Clobbers at? no; t0-t3, a0-a3, v0/v1 (caller-saved, like any game call); keeps s0-s7, ra via the frame.
    2026-10-23 (Phase 3 P3.3, tools/pkg/engine/patches/p33_tables.py): nown / rec_mark / rec_flags = the 64-owner
    arrays of engine 2.8.0 (defaults = the P2.5 block: the output is byte-identical without arguments)."""
    nown = NOWN if nown is None else nown
    rec_mark = REC_MARK if rec_mark is None else rec_mark
    rec_flags = REC_FLAGS if rec_flags is None else rec_flags
    if r2:                                       # Phase 3 P3.8 (engine 2.8.5): the packed save
        return _pkg_rec_r2(nown, rec_mark, rec_flags, *r2)
    return """
    sltiu t0,a0,%(nown)d
    beq t0,zero,NONE
    _lui t1,0x%(hm)x
    addu t1,t1,a0
    lbu t1,%(lm)d(t1)
    beq t1,zero,NONE
    _nop
    addiu sp,sp,-0x20
    sw ra,0x0(sp)
    sw s1,0x4(sp)
    sw s2,0x8(sp)
    sw s3,0xc(sp)
    sw s4,0x10(sp)
    sw s5,0x14(sp)
    move s1,a0
    lui t0,0x89d
    lw t0,0x712c(t0)
    lui t2,0x2
    addiu t2,t2,-0x134
    addu s2,t0,t2
    lui t2,0x2
    addiu t2,t2,-0x5f98
    addu t2,s2,t2
    lw s5,0x0(t2)
    lui t3,0x%(hc)x
    lbu s3,%(lc)d(t3)
    slt t3,s3,s5
    beq t3,zero,REC
    _slti t3,s5,0x1a
    bne t3,zero,CUT
    _nop
    li s5,0x19
CUT:
    sw s3,0x0(t2)
LOOP:
    li t0,0x10a8
    mult s3,t0
    mflo t0
    addu s4,s2,t0
    li t1,%(sb)d
    subu t1,t1,s3
    lb t2,0x10c(s4)
    bne t2,t1,EVICT
    _lbu t2,0x10d(s4)
    addiu t2,t2,-0x1
    sltiu t2,t2,0x64
    beq t2,zero,EVICT
    _lbu t2,0x883(s4)
    bne t2,zero,NEXT
    _lui t3,0x%(hf)x
    addu t3,t3,t1
    lbu t3,%(lf)d(t3)
    andi t3,t3,0x1
    bne t3,zero,NEXT
    _nop
EVICT:
    move a0,s2
    jal 0x%(recv)08x
    _move a1,s4
    sb zero,0x10c(s4)
NEXT:
    addiu s3,s3,0x1
    slt t0,s3,s5
    bne t0,zero,LOOP
    _nop
REC:
    li t0,%(sb)d
    subu t0,t0,s1
    li t1,0x10a8
    mult t0,t1
    mflo t0
    addu s3,s2,t0
    addiu s3,s3,0x10c
    lb t0,0x0(s3)
    beq t0,s1,HAVE
    _move a0,s3
    jal 0x%(reset)08x
    _move a1,s1
HAVE:
    lui t1,0x%(hm)x
    addu t1,t1,s1
    lbu s4,%(lm)d(t1)
    lbu t0,0x777(s3)
    beq t0,s4,DONE
    _move a0,s3
    li a1,0x1
    jal 0x%(learn)08x
    _lbu a2,0x1(s3)
    sb s4,0x777(s3)
DONE:
    move v0,s3
    lw ra,0x0(sp)
    lw s1,0x4(sp)
    lw s2,0x8(sp)
    lw s3,0xc(sp)
    lw s4,0x10(sp)
    lw s5,0x14(sp)
    jr ra
    _addiu sp,sp,0x20
NONE:
    jr ra
    _move v0,zero
""" % dict(nown=nown, hm=hi(rec_mark), lm=lo(rec_mark), hc=hi(REC_CAP), lc=lo(REC_CAP), hf=hi(rec_flags),
           lf=lo(rec_flags), sb=SLOT_BASE, recv=F_RECEIVE, reset=F_RESET, learn=F_LEARN)


def _pkg_rec_r2(nown, rec_mark, rec_flags, r2ptr, reset2):
    """P3.8 (notes/phase3/P3.8-save-v2.md): PKG_REC for the packed save. Differences to pkg_rec: (1) the migration
    keeps a slot as a record only for slots 23 / 24 (owners 34 / 33): every lower slot in [cap, count) is packed data
    and its friend card is re-received; (2) the record address comes from R2PTR(owner, 0) (57 - owner rule for 33 / 34,
    the packed layout for 35..61); (3) a record set-up goes through RESET2 (zeroes the owner's packed statistics, then
    the game's reset)."""
    src = pkg_rec(nown, rec_mark, rec_flags)
    old_keep = """    lb t2,0x10c(s4)
    bne t2,t1,EVICT
    _lbu t2,0x10d(s4)"""
    new_keep = """    slti t2,s3,0x17
    bne t2,zero,EVICT
    _lb t2,0x10c(s4)
    bne t2,t1,EVICT
    _lbu t2,0x10d(s4)"""
    assert src.count(old_keep) == 1
    src = src.replace(old_keep, new_keep)
    old_rec = """REC:
    li t0,%(sb)d
    subu t0,t0,s1
    li t1,0x10a8
    mult t0,t1
    mflo t0
    addu s3,s2,t0
    addiu s3,s3,0x10c
    lb t0,0x0(s3)
    beq t0,s1,HAVE
    _move a0,s3
    jal 0x%(reset)08x
    _move a1,s1""" % dict(sb=SLOT_BASE, reset=F_RESET)
    new_rec = """REC:
    move a0,s1
    jal 0x%(r2)08x
    _li a1,0x0
    move s3,v0
    lb t0,0x0(s3)
    beq t0,s1,HAVE
    _move a0,s3
    jal 0x%(reset2)08x
    _move a1,s1""" % dict(r2=r2ptr, reset2=reset2)
    assert src.count(old_rec) == 1
    return src.replace(old_rec, new_rec)


def oq_has_record(rec_mark=None):
    """FUN_089293DC, 21 words: owner 1..34 (vanilla bound owner < 0x23) and a package record (REC_MARK != 0) -> 1;
    else exactly the vanilla test FUN_088cb1ec(records, owner) != 0. rec_mark: P3.3 (engine 2.8.0) array address."""
    rec_mark = REC_MARK if rec_mark is None else rec_mark
    return """
    addiu sp,sp,-0x10
    sw ra,0x0(sp)
    blez a0,RET
    _or v0,zero,zero
    slti a1,a0,0x23
    beq a1,zero,RET
    _lui a1,0x%(hm)x
    addu a1,a1,a0
    lbu a1,%(lm)d(a1)
    bne a1,zero,RET
    _ori v0,zero,0x1
    lui a1,0x89d
    lw a2,0x712c(a1)
    or a1,a0,zero
    jal 0x%(has)08x
    _addiu a0,a2,0xf58
    sltu v0,zero,v0
RET:
    lw ra,0x0(sp)
    jr ra
    _addiu sp,sp,0x10
    nop
""" % dict(hm=hi(rec_mark), lm=lo(rec_mark), has=F_HAS)


def lines(src):
    return [x for x in src.strip().split('\n') if x.strip()]


# ------------------------------------------------------------------ registry -> data
def roster(names):
    import registry as R
    out = [R.load_source(os.path.join(ROOT, 'tools/dlc/registry/%s.json' % n)) for n in names]
    out.sort(key=lambda s: s['row']['owner'])
    own = [s['row']['owner'] for s in out]
    if len(set(own)) != len(own):
        raise SystemExit('roster owners %s: not unique' % own)
    return out


def record_data(pkgs):
    """-> (cap, mark[36], flags[36], owners) from the RECORD_SLOT packages of the roster (refuses a bad source)"""
    mark, flags, slots, owners = [0] * NOWN, [0] * NOWN, [], []
    for p in pkgs:
        r, ins, n = p['row'], p['install'], p['package']
        if 'RECORD_SLOT' not in r['features']:
            continue
        o = r['owner']
        if not 33 <= o <= OWNER_MAX:
            raise SystemExit('%s: owner %d has no record slot (package owners 33..%d: the save stats blocks end at 34)'
                             % (n, o, OWNER_MAX))
        if r['record_slot'] != SLOT_BASE - o:
            raise SystemExit('%s: record_slot %d != 57 - owner = %d' % (n, r['record_slot'], SLOT_BASE - o))
        m = ins.get('record_mark')
        if not (isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 255):
            raise SystemExit('%s: RECORD_SLOT needs install.record_mark (u8 1..255), got %r' % (n, m))
        leg = ins.get('record_legacy', False)
        if not isinstance(leg, bool):
            raise SystemExit('%s: install.record_legacy must be true / false' % n)
        mark[o], flags[o] = m, LEGACY if leg else 0
        slots.append(SLOT_BASE - o)
        owners.append(o)
    cap = min(slots) if slots else CARDS
    return cap, mark, flags, owners


def block_bytes(cap, mark, flags):
    code = asm(lines(pkg_rec()), PKG_REC)
    b = struct.pack('<IBBBB', P25_MAGIC, cap, NOWN, 1, 0) + bytes(mark) + bytes(flags)
    assert len(b) == PKG_REC - P25_LO, len(b)
    return b + struct.pack('<%dI' % len(code), *code)


def clean_words(va, n):
    return list(L.cu('E', '<%dI' % n, va))


def clean_bytes(lo_, hi_):
    return bytes(L.cu('E', '%ds' % (hi_ - lo_), lo_)[0])


def chrl_rows(img, owners):
    """owner -> (ids at Lv2.., ids incl. Lv1) from the disc's system.bin chrl; refuses tables the one catch-up call
    cannot handle (bonus bytes above Lv1 would be added again; > 80 ids = FUN_088b6f48's limit). Missing -> None."""
    import spot33_savefix as SF
    from ablt_patch import PACKAGE_ISO_SECTOR, SECTOR, mpk_member, package_entry, read_at
    from pkg_put import PACKAGE_INFO_ISO_SECTOR
    out = {}
    with open(img['path'], 'rb') as f:
        info = read_at(f, PACKAGE_INFO_ISO_SECTOR * SECTOR, 0x21000)
        pkg = PACKAGE_ISO_SECTOR * SECTOR
        off, size = package_entry(info, 'general_archive/main/main.bin')
        main = read_at(f, pkg + off, size)
        so, ss = mpk_member(f, pkg + off, 'system.bin')
        so -= pkg + off
        chrl = [c[2] for c in SF.arc_split(main[so:so + ss])[1] if c[1] == b'chrl'][0]
    count, = struct.unpack_from('<I', chrl, 8)
    tabs = {}
    for i in range(count):
        own, n, at, _ = struct.unpack_from('<IIII', chrl, 16 + i * 16)
        tabs[own] = [struct.unpack_from('<bb3H', chrl, at + r * 8) for r in range(n)]
    for o in owners:
        rows = tabs.get(o)
        if rows is None:
            out[o] = None
            continue
        lv = [r[0] for r in rows]
        if lv != sorted(lv):
            raise SystemExit('owner %d chrl rows not in level order: %s' % (o, lv))
        bonus = [(r[0], r[1]) for r in rows if r[0] >= 2 and r[1]]
        if bonus:
            raise SystemExit('owner %d chrl rows above Lv1 carry a bonus byte %s (catch-up would add it again)' % (o, bonus))
        ids = [x for r in rows if r[0] >= 2 for x in r[2:] if x != 0xFFFF]
        ids_all = [x for r in rows for x in r[2:] if x != 0xFFFF]
        if len(ids_all) > 80:
            raise SystemExit('owner %d chrl has %d ids (> 80 per FUN_088b6f48 call)' % (o, len(ids_all)))
        out[o] = (len(ids), len(ids_all))
    return out


# ------------------------------------------------------------------ the plan
def sites(cap):
    """[(label, va, old words (R4), new words)]"""
    capw_new = [w | cap for w in CAP_SITES.values()]
    capw_r4 = [w | 24 for w in CAP_SITES.values()]
    return [('GET_RECORD FUN_088cb164 -> PKG_REC', GET_VA, r4_get(), asm(lines(get_record()), GET_VA)),
            ('FUN_088cb2c0 (R4 SORA_REC) back to clean', CAVE_VA, r4_cave(), clean_words(CAVE_VA, CAVE_N)),
            ('OQ has-record FUN_089293dc -> REC_MARK', OQ_VA, r4_oq(), asm(lines(oq_has_record()), OQ_VA)),
            ('friend-card cap 0x088f523c (init loop)', 0x088F523C, capw_r4[:1], capw_new[:1]),
            ('friend-card cap 0x088f52a0 (receive)', 0x088F52A0, capw_r4[1:], capw_new[1:])]


def guard_disc(path):
    N.PROTECTED[:] = PROTECTED
    N.PROTECTED_GLOBS[:] = PROTECTED_GLOBS
    return N.guard_disc(path)


def context_errors(img):
    """the code around the sites must be what the new words assume"""
    E = img['E']
    errs = []
    import spot33_save as SS
    if E.words(LOOKUP_VA, 21) != asm(SS.LOOKUP.strip().split('\n'), LOOKUP_VA):
        errs.append('FUN_088cb3b4 is not spot33_save\'s LOOKUP (keeps a0/a1, blank tail at 0x088cb3e4)')
    if E.words(0x089A8B24, 1) != [0x42545358]:
        errs.append('no XSTB header at 0x089A8B24 (P2.4 layout v2i first: p24_stubs.py --layout v2i)')
    for name, (a, b) in {'FUN_088cbd24 learn levels': (0x088CBD24, 0x088CBDDC),
                         'FUN_088cbbb4 reset record': (0x088CBBB4, 0x088CBCB4),
                         'FUN_088b6f48 collect chrl ids': (0x088B6F48, 0x088B7060),
                         'FUN_088f56ec find card': (0x088F56EC, 0x088F5790),
                         'FUN_088cb1ec has record': (0x088CB1EC, 0x088CB210),
                         'FUN_088f520c card init loop': (0x088F520C, 0x088F526C),
                         'FUN_088f526c receive card': (0x088F526C, 0x088F53F4)}.items():
        n = (b - a) // 4
        cur, cl = E.words(a, n), clean_words(a, n)
        diff = [a + 4 * i for i in range(n) if cur[i] != cl[i] and a + 4 * i not in CAP_SITES]
        if diff:
            errs.append('%s differs from the clean EBOOT at %s' % (name, ', '.join('0x%08x' % x for x in diff[:4])))
    if E.words(0x089CBC98 & ~3, 8) != clean_words(0x089CBC98 & ~3, 8):
        errs.append('vanilla record owner list 0x089CBC98 is not clean')
    # nobody may call into the dead function 0x088cb2c0 except R4's own GET_RECORD (which we replace)
    lo_, hi_ = CAVE_VA >> 2 & 0x3FFFFFF, (CAVE_VA + 61 * 4) >> 2 & 0x3FFFFFF
    seg_off, base = N.EBOOT_SEG
    d = E.data
    n_words = len(d) // 4
    for i in range(n_words):
        w, = struct.unpack_from('<I', d, 4 * i)
        if w >> 26 in (2, 3) and lo_ <= (w & 0x3FFFFFF) < hi_:
            va = base + 4 * i - seg_off
            if va != GET_VA + 15 * 4:
                errs.append('0x%08x jumps into the dead function 0x%08x' % (va, CAVE_VA))
    # FUN_089293dc callers: exactly the two OQ editor sites (menu overlay)
    jal = 0x0C000000 | (OQ_VA >> 2) & 0x3FFFFFF
    m = img['M'].data
    calls = [k for k in range(0, len(m) - 3, 4) if struct.unpack_from('<I', m, k)[0] == jal]
    ecalls = [k for k in range(0, n_words * 4, 4) if struct.unpack_from('<I', d, k)[0] == jal]
    if len(calls) != OQ_CALLERS or ecalls:
        errs.append('FUN_089293dc callers: %d menu + %d EBOOT (expected %d + 0)' % (len(calls), len(ecalls), OQ_CALLERS))
    return errs


def plan(iso, pkgs, rollback):
    img = N.load(iso)
    img['path'] = iso
    cap, mark, flags, owners = record_data(pkgs)
    errs = context_errors(img)
    out = []
    for lab, va, old, new in sites(cap):
        cur = img['E'].words(va, len(old))
        st = 'new' if cur == new else 'old' if cur == old else None
        if st is None and va in CAP_SITES and (cur[0] & 0xFFFF0000) == CAP_SITES[va] and 1 <= cur[0] & 0xFFFF <= 25:
            st = 'other cap'                         # another roster's cap: rewritten to this roster's value
        if st is None:
            errs.append('%s 0x%08X: neither R4 nor P2.5 words: %s' % (lab, va, ' '.join('%08x' % x for x in cur)))
        out.append(('site', lab, va, cur, old if rollback else new, st))
    blk_new = block_bytes(cap, mark, flags)
    blk_cl = clean_bytes(P25_LO, P25_LO + len(blk_new))
    raw = img['E'].data[img['E'].off(P25_LO):img['E'].off(P25_HI)]
    cur = raw[:len(blk_new)]
    st = 'new' if cur == blk_new else 'old' if cur == blk_cl else \
        'other roster' if struct.unpack_from('<I', cur, 0)[0] == P25_MAGIC and cur[0x50:] == blk_new[0x50:] else None
    if st is None:
        errs.append('SRC1 block 0x%08X: neither the clean dead-function bytes nor ours' % P25_LO)
    if raw[len(blk_new):] != clean_bytes(P25_LO + len(blk_new), P25_HI):
        errs.append('SRC1 block tail 0x%08X-0x%08X is not clean' % (P25_LO + len(blk_new), P25_HI))
    out.append(('block', 'SRC1 block (REC_CAP %d, REC_MARK %s, PKG_REC)' % (
        cap, ' '.join('%d:0x%02x%s' % (o, mark[o], '+L' if flags[o] else '') for o in owners) or 'none'),
        P25_LO, cur, blk_cl if rollback else blk_new, st))
    if not rollback:
        try:
            ch = chrl_rows(img, owners)
        except SystemExit as ex:
            errs.append(str(ex))
            ch = {}
        for o in owners:
            if o in ch and ch[o] is None:
                print('  note: owner %d has no chrl table on this disc: FUN_088cbbb4 sets the record up without '
                      'learned abilities, the catch-up learns nothing' % o)
            elif o in ch:
                print('  owner %d chrl: %d ids at Lv2..100 (%d incl. Lv1): one catch-up call learns all' % (o, *ch[o]))
    return img, out, errs, cap


def write(iso, img, out, dry, rollback):
    todo = [x for x in out if x[3] != x[4]]
    if dry:
        return todo
    # forward: block first (nothing refers to it yet), then GET_RECORD, then the cave, OQ, caps.
    # rollback: the cave (SORA_REC) first, then GET_RECORD (refers to it again), OQ, caps, the block last.
    order = {GET_VA: 1, CAVE_VA: 2, OQ_VA: 3, 0x088F523C: 4, 0x088F52A0: 5, P25_LO: 0}
    if rollback:
        order = {CAVE_VA: 0, GET_VA: 1, OQ_VA: 2, 0x088F523C: 3, 0x088F52A0: 4, P25_LO: 5}
    with open(iso, 'r+b') as f:
        for kind, lab, va, cur, want, st in sorted(todo, key=lambda x: order[x[2]]):
            b = want if kind == 'block' else struct.pack('<%dI' % len(want), *want)
            f.seek(img['E'].iso_off(va))
            f.write(b)
        f.flush()
        os.fsync(f.fileno())
    img2 = N.load(iso)
    for kind, lab, va, cur, want, st in todo:
        b = want if kind == 'block' else struct.pack('<%dI' % len(want), *want)
        if img2['E'].data[img2['E'].off(va):img2['E'].off(va) + len(b)] != b:
            raise SystemExit('read-back failed at 0x%08X' % va)
    return todo


# ------------------------------------------------------------------ code_sites + checks
def site_ranges():
    """code_sites.json ranges for id p25_saves: exactly the words that differ from the oracle (R4) for the Sora
    roster, plus the whole SRC1 block (the friend-card cap words are R4's for Sora; they change only with a 2nd
    record owner and keep their save_record_hooks ranges)"""
    out = []
    for lab, va, old, new in sites(24)[:3]:
        runs = []
        for i, (a, b) in enumerate(zip(old, new)):
            if a != b:
                if runs and runs[-1][1] == va + 4 * i:
                    runs[-1][1] += 4
                else:
                    runs.append([va + 4 * i, va + 4 * i + 4])
        for a, b in runs:
            out.append(['EBOOT', '0x%08x' % a, '0x%08x' % b, 'p25_saves', 'p25_saves.py', 'P2.5: ' + lab])
    out.append(['EBOOT', '0x%08x' % P25_LO, '0x%08x' % P25_HI, 'p25_saves', 'p25_saves.py',
                'P2.5 SRC1 block (TRI-range tail after the XSTB v2 fallbacks; also inside stub_table\'s TRI range): '
                'header + REC_CAP, REC_MARK u8[36], REC_FLAGS u8[36], PKG_REC (notes/phase2/P2.5-saves.md)'])
    return out


def selfcheck():
    errs = []
    code = asm(lines(pkg_rec()), PKG_REC)
    end = PKG_REC + 4 * len(code)
    if end > P25_HI:
        errs.append('PKG_REC overruns the TRI range: ends 0x%08X > 0x%08X' % (end, P25_HI))
    if P25_LO < 0x089C2028 or P25_LO % 16:
        errs.append('P25_LO 0x%08X must be 16-aligned and after the XSTB v2 fallbacks (0x089C2028)' % P25_LO)
    if len(asm(lines(get_record()), GET_VA)) != 34:
        errs.append('GET_RECORD is not 34 words')
    if len(asm(lines(oq_has_record()), OQ_VA)) != 21:
        errs.append('OQ has-record is not 21 words')
    if r4_get()[7] != 0x340A0021 or r4_cave()[17] != 0x340A0021 or r4_oq()[2] != 0x34050021:
        errs.append('R4 reference words moved (0x088CB180 / 0x088CB304 / 0x089293E4 owner-33 immediates)')
    new = asm(lines(get_record()), GET_VA) + code + asm(lines(oq_has_record()), OQ_VA)
    for w in new:                                # no owner immediate in the new code
        op, imm = w >> 26, w & 0xFFFF
        if op in (9, 10, 11, 12, 13, 14) and imm in (0x21, 0x22, 0xFFDF, 0xFFDE):
            errs.append('owner-like immediate in the new code: %08x' % w)
    import p24_stubs as P
    if getattr(P, 'P25_BLOCK', None) != (P25_LO, P25_HI, P25_MAGIC):
        errs.append('p24_stubs.py P25_BLOCK != (0x%08X, 0x%08X, SRC1)' % (P25_LO, P25_HI))
    # rowgen D14 computes the same cap for both test rosters
    for names in (['sora'], ['sora', 'test34']):
        pk = roster(names)
        cap = record_data(pk)[0]
        slots = [p['row']['record_slot'] for p in pk if 'RECORD_SLOT' in p['row']['features']]
        if cap != (min(slots) if slots else 25):
            errs.append('cap %d != rowgen D14 rule for %s' % (cap, names))
    return errs, end


def main():
    a = sys.argv[1:]
    regs = [a[i + 1] for i, x in enumerate(a) if x == '--registry'] or ['sora']
    if '--selfcheck' in a:
        errs, end = selfcheck()
        for e in errs:
            print('ERROR', e)
        print('SRC1 block 0x%08X-0x%08X: tables to 0x%08X, PKG_REC 0x%08X-0x%08X (%d words), %d words spare in the '
              'TRI tail before it (0x089C2028-0x%08X)' % (P25_LO, P25_HI, PKG_REC, PKG_REC, end,
                                                          (end - PKG_REC) // 4, (P25_LO - 0x089C2028) // 4, P25_LO))
        print('selfcheck: %s' % ('PASS' if not errs else 'FAIL'))
        sys.exit(1 if errs else 0)
    if '--sites' in a:
        print(json.dumps(site_ranges(), indent=1))
        return
    args = [x for x in a if not x.startswith('--') and x not in regs]
    if len(args) != 1:
        raise SystemExit(__doc__)
    dry, rollback = '--dry' in a, '--rollback' in a
    iso = guard_disc(args[0]) if not dry else os.path.realpath(args[0])
    pkgs = roster(regs)
    img, out, errs, cap = plan(iso, pkgs, rollback)
    for e in errs:
        print('ERROR', e)
    if errs:
        raise SystemExit('refused before any write (%d errors)' % len(errs))
    todo = write(iso, img, out, dry, rollback)
    for kind, lab, va, cur, want, st in out:
        print('  %-5s %-66s 0x%08X %s' % (kind, lab[:66], va, 'already' if cur == want else
                                         ('would write' if dry else 'written') + ' (was %s)' % st))
    print('%s: %s (%d of %d items %s; roster %s; cap %d)' % (
        os.path.basename(iso), 'dry run' if dry else 'done', len(todo), len(out), 'to change' if dry else 'changed',
        ', '.join(p['package'] for p in pkgs), cap) if todo else
        '%s: already (roster %s, cap %d, nothing to do)' % (os.path.basename(iso), ', '.join(p['package'] for p in pkgs), cap))


if __name__ == '__main__':
    main()
