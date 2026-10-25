"""P2.5 host test (notes/phase2/P2.5-saves.md): R4's save-record code (GET_RECORD + LOOKUP + SORA_REC, OQ has-record;
the words of the frozen oracle disc) against the P2.5 code (tools/pkg/engine/patches/p25_saves.py: GET_RECORD +
LOOKUP + the SRC1 block, OQ has-record) in mips_emu, on a fake save with 25 friend cards.

  python3 -I tools/pkg/engine/test/run_p25_test.py [ORACLE.iso] [--no-planted]   (default the frozen oracle, read-only)

Part A (roster sora = R4's world): every owner x card count x slot-24 state x locked pattern, GET_RECORD called twice
(the second call must change nothing = "migrates once"): return value, every call into game code with a0-a2 and the
whole card list + count + the blank record must be identical between R4 and P2.5. OQ has-record for owners -3..40.
Part B (roster sora + test34, cap 23; and test34 alone): P2.5 against a Python reference of the design (notes/phase2/
P2.5-P2.7-saves-capacity.md §A.2: cut first, re-receive every non-record card in cap .. min(count, 25) - 1, set up
lazily per owner, catch-up once) incl. the §A.3 pack-change situations; invariants: count <= cap afterwards, locked
cards never replaced, a second call changes nothing.
Game functions are Python models (the same for both sides): FUN_088f526c receive (dedupe by id, append below the cap,
else replace the oldest unlocked card), FUN_088cbbb4 reset (owner, Lv1, rest of +0x002..+0x775 = 0), FUN_088cbd24
learn (adds the level to a counter at +0x3EE), FUN_088cb9e8 blank init, FUN_088cb1ec has-record (vanilla owner list).
Planted bugs in the P2.5 words must be caught. Exit 0 = PASS.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools/pkg/engine/patches'))
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
import mips_emu as E          # noqa: E402
import p25_saves as P         # noqa: E402
import p23_names as N         # noqa: E402
from mips_asm import asm      # noqa: E402

SAVE = 0x08BAED38                       # save base (Mat's 100 % save in RAM; any value works)
SAVE_PTR = 0x089D712C
LIST = SAVE + P.CARD_LIST
COUNT = LIST + 0x1A068
OWNER_LIST = 0x089CBC98                 # vanilla record owners (31 u8)
BLANK_FLAG, BLANK_REC = 0x09AEFAF8, 0x09AEFAFC
SP = 0x09F00000
VANILLA_OWNERS = list(range(1, 23)) + list(range(24, 33))
FAILS = []


def u32(m, a):
    return m.u32(a)


class FastMem(E.Mem):
    def wbulk(self, a, b):
        i = 0
        while i < len(b):
            p = self._page(a + i)
            o = (a + i) & 0xFFF
            n = min(4096 - o, len(b) - i)
            p[o:o + n] = b[i:i + n]
            i += n

    def rbulk(self, a, n):
        out = bytearray()
        i = 0
        while i < n:
            p = self._page(a + i)
            o = (a + i) & 0xFFF
            k = min(4096 - o, n - i)
            out += p[o:o + k]
            i += k
        return bytes(out)

    def clone(self):
        c = FastMem()
        c.pages = {k: bytearray(v) for k, v in self.pages.items()}
        return c


# ------------------------------------------------------------------ the fake save
def card_bytes(i, ghost_owner, level, marker, locked, tm):
    b = bytearray((i * 37 + k * 11) & 0xFF for k in range(P.CARD_SIZE))
    struct.pack_into('<I', b, 0x0C, 0x1000 + i)          # card id (unique)
    struct.pack_into('<I', b, 0x1C, tm)                   # receive time
    b[0x27] = (b[0x27] & ~1) | (1 if locked else 0)
    b[P.REC_OFF] = ghost_owner & 0xFF
    b[P.REC_OFF + 1] = level & 0xFF
    b[P.REC_OFF + 0x777] = marker
    return bytes(b)


def record_state(kind, owner):
    """(ghost owner byte, level, marker) of a slot state"""
    return {'card': (5, 20, 0x5A), 'card0': (7, 31, 0), 'rec_marked': (owner, 42, 0xC1 if owner == 33 else 1),
            'rec_unmarked': (owner, 42, 0), 'rec_lvl0': (owner, 0, 0xC1), 'rec_lvl101': (owner, 101, 0xC1),
            'rec_oldmark': (owner, 17, 0x77), 'zero': (0, 0, 0)}[kind]


def make_save(count, slot_states, locked=(), times=None):
    m = FastMem()
    m.w32(SAVE_PTR, SAVE)
    m.wbulk(OWNER_LIST, bytes(VANILLA_OWNERS))
    for i in range(P.CARDS):
        st = slot_states.get(i, 'card')
        go, lv, mk = record_state(st, P.SLOT_BASE - i)
        tm = times[i] if times else 1000 + ((i * 7919) % 97)
        m.wbulk(LIST + i * P.CARD_SIZE, card_bytes(i, go, lv, mk, i in locked, tm))
    m.w32(COUNT, count & 0xFFFFFFFF)
    m.w32(BLANK_FLAG, 0)
    return m


# ------------------------------------------------------------------ game-function models
class Game:
    def __init__(self, cap):
        self.cap, self.calls = cap, []

    def hook(self, target, cpu, kind):
        a0, a1, a2 = cpu['a0'], cpu['a1'], cpu['a2']
        self.calls.append((target, a0, a1, a2 if target == P.F_LEARN else None))
        m = cpu.m
        if target == P.F_RECEIVE:
            return self.receive(m, a0, a1)
        if target == P.F_RESET:
            m.wbulk(a0, bytes([a1 & 0xFF, 1]) + bytes(0x774))
            return a0
        if target == P.F_LEARN:
            k = m.u16(a0 + 0x3EE)
            m.wbulk(a0 + 0x3EE, struct.pack('<H', (k + 0x100 + a2) & 0xFFFF))
            return 0
        if target == 0x088CB9E8:
            m.wbulk(a0, b'\xBB' * 4)
            return 0
        if target == P.F_HAS:
            return 1 if (a1 & 0xFF) in VANILLA_OWNERS and a1 < 0x80 else 0
        raise RuntimeError('unexpected game call 0x%08x' % target)

    def receive(self, m, lst, src):
        cnt = E.s32(m.u32(lst + 0x1A068))
        card = m.rbulk(src, P.CARD_SIZE)
        cid = struct.unpack_from('<I', card, 0x0C)[0]
        for j in range(max(0, min(cnt, P.CARDS))):
            if m.u32(lst + j * P.CARD_SIZE + 0x0C) == cid and lst + j * P.CARD_SIZE != src:
                m.wbulk(lst + j * P.CARD_SIZE, card)
                return 1
        if cnt < self.cap:
            m.wbulk(lst + cnt * P.CARD_SIZE, card)
            m.w32(lst + 0x1A068, cnt + 1)
            return 1
        best = None
        for j in range(max(0, min(cnt, P.CARDS))):
            c = lst + j * P.CARD_SIZE
            if m.u8(c + 0x27) & 1:
                continue
            t = m.u32(c + 0x1C)
            if best is None or t < best[0]:
                best = (t, j)
        if best is None:
            return 0
        m.wbulk(lst + best[1] * P.CARD_SIZE, card)
        return 1


# ------------------------------------------------------------------ code images
def oracle_words(iso):
    img = N.load(iso)
    E_ = img['E']
    return {'get': E_.words(P.GET_VA, 34), 'lookup': E_.words(P.LOOKUP_VA, 21), 'cave': E_.words(P.CAVE_VA, P.CAVE_N),
            'oq': E_.words(P.OQ_VA, 21)}


def side_r4(ow):
    return [(P.GET_VA, ow['get']), (P.LOOKUP_VA, ow['lookup']), (P.CAVE_VA, ow['cave'])], 24


def side_new(ow, pkgs, mutate=None):
    cap, mark, flags, owners = P.record_data(pkgs)
    src = P.pkg_rec()
    if mutate:
        src = mutate(src)
    code = asm(P.lines(src), P.PKG_REC)
    blk = P.block_bytes(cap, mark, flags)[:P.PKG_REC - P.P25_LO] + struct.pack('<%dI' % len(code), *code)
    return [(P.GET_VA, asm(P.lines(P.get_record()), P.GET_VA)), (P.LOOKUP_VA, ow['lookup']),
            (P.P25_LO, blk)], cap


def run_get(side, mem, owner, calls=2):
    code, cap = side
    m = mem.clone()
    ranges = []
    for va, w in code:
        b = w if isinstance(w, (bytes, bytearray)) else struct.pack('<%dI' % len(w), *w)
        m.wbulk(va, b)
        ranges.append((va, va + len(b) if va != P.P25_LO else P.PKG_REC + 4 * 200))
    g = Game(cap)
    rets, snaps = [], []
    for k in range(calls):
        cpu = E.CPU(m, ranges, g.hook)
        cpu['sp'] = SP
        for i, r in enumerate(('s0', 's1', 's2', 's3', 's4', 's5', 's6', 's7')):
            cpu[r] = 0x5A5A0000 + i
        cpu['a0'], cpu['a1'] = SAVE + 0xF58, owner & 0xFFFFFFFF
        v = cpu.call(P.GET_VA)
        saved = [cpu[r] for r in ('s0', 's1', 's2', 's3', 's4', 's5', 's6', 's7')]
        if saved != [0x5A5A0000 + i for i in range(8)] or cpu['sp'] != SP:
            FAILS.append('owner %d: s-registers / sp not kept' % owner)
        rets.append(v)
        snaps.append(m.rbulk(LIST, 0x1A06C) + m.rbulk(BLANK_FLAG, 8))
    return rets, g.calls, snaps


def run_oq(code_words, mem, owner, pkgs_mark=None):
    m = mem.clone()
    m.wbulk(P.OQ_VA, struct.pack('<21I', *code_words))
    if pkgs_mark is not None:
        m.wbulk(P.REC_MARK, bytes(pkgs_mark))
    g = Game(24)
    cpu = E.CPU(m, [(P.OQ_VA, P.OQ_VA + 84)], g.hook)
    cpu['sp'] = SP
    cpu['a0'] = owner & 0xFFFFFFFF
    return cpu.call(P.OQ_VA), g.calls


# ------------------------------------------------------------------ reference model (design §A.2)
def ref_get(pkgs, mem, owner, calls=2):
    cap, mark, flags, owners = P.record_data(pkgs)
    m = mem.clone()
    g = Game(cap)
    rets, snaps = [], []
    for k in range(calls):
        o = owner
        if 0 <= o < P.NOWN and o in VANILLA_OWNERS:
            v = SAVE + 0xF58 + VANILLA_OWNERS.index(o) * 0x778
        elif 0 <= o < P.NOWN and mark[o]:
            old = E.s32(m.u32(COUNT))
            if cap < old:
                old = min(old, P.CARDS)
                m.w32(COUNT, cap)
                for i in range(cap, old):
                    c = LIST + i * P.CARD_SIZE
                    r = c + P.REC_OFF
                    so = P.SLOT_BASE - i
                    ob = m.u8(r)
                    ob = ob - 256 if ob & 0x80 else ob
                    valid = ob == so and 1 <= m.u8(r + 1) <= 100 and (m.u8(r + 0x777) != 0 or (so < P.NOWN and flags[so] & 1))
                    if not valid:
                        g.calls.append((P.F_RECEIVE, LIST, c, None))
                        g.receive(m, LIST, c)
                        m.wbulk(r, b'\0')
            rec = LIST + (P.SLOT_BASE - o) * P.CARD_SIZE + P.REC_OFF
            ob = m.u8(rec)
            if (ob - 256 if ob & 0x80 else ob) != o:
                g.calls.append((P.F_RESET, rec, o, None))
                m.wbulk(rec, bytes([o, 1]) + bytes(0x774))
            if m.u8(rec + 0x777) != mark[o]:
                lv = m.u8(rec + 1)
                g.calls.append((P.F_LEARN, rec, 1, lv))
                kk = m.u16(rec + 0x3EE)
                m.wbulk(rec + 0x3EE, struct.pack('<H', (kk + 0x100 + lv) & 0xFFFF))
                m.wbulk(rec + 0x777, bytes([mark[o]]))
            v = rec
        else:
            if m.u32(BLANK_FLAG) == 0:
                m.w32(BLANK_FLAG, 1)
                g.calls.append((0x088CB9E8, BLANK_REC, None, None))
                m.wbulk(BLANK_REC, b'\xBB' * 4)
            v = BLANK_REC
        rets.append(v)
        snaps.append(m.rbulk(LIST, 0x1A06C) + m.rbulk(BLANK_FLAG, 8))
    return rets, g.calls, snaps


def norm_calls(calls):
    """the blank-record init call: R4 / P2.5 pass a1 too (don't care) -> compare target + a0"""
    return [(t, a0, None, None) if t == 0x088CB9E8 else (t, a0, a1, a2) for t, a0, a1, a2 in calls]


# ------------------------------------------------------------------ cases
OWNERS_A = [-1, 0, 1, 5, 22, 23, 24, 32, 33, 34, 35, 36, 63, 200]
COUNTS_A = [0, 5, 23, 24, 25, 26, 40, -1]
SLOT24_A = ['card', 'card0', 'rec_marked', 'rec_unmarked', 'rec_lvl0', 'rec_lvl101', 'rec_oldmark', 'zero']
LOCKS = [(), (0, 3, 7), tuple(range(24))]


def part_a(ow, sora, new_side=None, quiet=False):
    r4, new = side_r4(ow), new_side or side_new(ow, sora)
    n = bad = 0
    for owner in OWNERS_A:
        for cnt in COUNTS_A:
            for s24 in SLOT24_A:
                for lk in (LOCKS if owner == 33 and cnt >= 25 else LOCKS[:1]):
                    mem = make_save(cnt, {24: s24}, locked=lk)
                    a = run_get(r4, mem, owner)
                    b = run_get(new, mem, owner)
                    n += 1
                    if (a[0], norm_calls(a[1]), a[2]) != (b[0], norm_calls(b[1]), b[2]):
                        bad += 1
                        if not quiet and bad <= 5:
                            FAILS.append('A owner %d count %d slot24 %s locked %s: R4 %s / P2.5 %s' % (
                                owner, cnt, s24, lk, ([hex(x) for x in a[0]], a[1][:3]), ([hex(x) for x in b[0]], b[1][:3])))
                    elif a[2][0] != a[2][1] and not quiet:
                        FAILS.append('A owner %d count %d: the second call changed the save' % (owner, cnt))
    return n, bad


def part_oq(ow, new_words=None, quiet=False):
    mem = make_save(24, {})
    bad = 0
    nw = new_words or asm(P.lines(P.oq_has_record()), P.OQ_VA)
    cap, mark, flags, owners = P.record_data(P.roster(['sora']))
    for owner in range(-3, 41):
        a = run_oq(ow['oq'], mem, owner)
        b = run_oq(nw, mem, owner, mark)
        if a != b:
            bad += 1
            if not quiet:
                FAILS.append('OQ owner %d: R4 %s / P2.5 %s' % (owner, a, b))
    return 44, bad


def part_oq_b(new_words=None, quiet=False):
    """roster sora + test34: has-record = vanilla list or a package record (33, 34)"""
    mem = make_save(24, {})
    nw = new_words or asm(P.lines(P.oq_has_record()), P.OQ_VA)
    cap, mark, flags, owners = P.record_data(P.roster(['sora', 'test34']))
    bad = 0
    for owner in range(-3, 41):
        b, _ = run_oq(nw, mem, owner, mark)
        want = 1 if 1 <= owner <= 34 and (owner in VANILLA_OWNERS or owner in owners) else 0
        if b != want:
            bad += 1
            if not quiet:
                FAILS.append('OQ(sora+test34) owner %d: %d, want %d' % (owner, b, want))
    return 44, bad


SLOTS_B = [('card', 'card'), ('rec_marked', 'card'), ('card', 'rec_marked'), ('rec_marked', 'rec_marked'),
           ('rec_unmarked', 'rec_unmarked'), ('rec_marked', 'rec_unmarked'), ('zero', 'rec_marked'),
           ('rec_lvl0', 'card0'), ('rec_oldmark', 'rec_oldmark')]


def part_b(ow, names, new_side=None, quiet=False):
    pkgs = P.roster(names)
    new = new_side or side_new(ow, pkgs)
    cap = new[1]
    n = bad = 0
    for owner in [33, 34, 1, 23, 35, -1]:
        for cnt in [0, 22, 23, 24, 25, 30]:
            for s23, s24 in SLOTS_B:
                for lk in (LOCKS[:2] if cnt >= 24 else LOCKS[:1]):
                    mem = make_save(cnt, {23: s23, 24: s24}, locked=lk)
                    a = ref_get(pkgs, mem, owner)
                    b = run_get(new, mem, owner)
                    n += 1
                    ok = (a[0], norm_calls(a[1]), a[2]) == (b[0], norm_calls(b[1]), b[2])
                    after = E.s32(struct.unpack_from('<I', b[2][1], 0x1A068)[0])
                    rec_owner = 0 <= owner < P.NOWN and P.record_data(pkgs)[1][owner]
                    if rec_owner and cnt > cap and after > cap:
                        ok = False
                    for j in lk:                         # locked cards never replaced
                        if b[2][1][j * P.CARD_SIZE:(j + 1) * P.CARD_SIZE] != mem.rbulk(LIST + j * P.CARD_SIZE, P.CARD_SIZE):
                            ok = False
                    if b[2][0] != b[2][1]:
                        ok = False
                    if not ok:
                        bad += 1
                        if not quiet and bad <= 5:
                            FAILS.append('B %s owner %d count %d slots %s/%s locked %s: ref %s / P2.5 %s' % (
                                '+'.join(names), owner, cnt, s23, s24, lk, ([hex(x) for x in a[0]], a[1][:4]),
                                ([hex(x) for x in b[0]], b[1][:4])))
    return n, bad


def pack_change(ow):
    """§A.3 scenarios end to end (sequences of rosters on one save): -> list of (name, PASS/FAIL, detail)"""
    out = []
    sora, both, only34 = P.roster(['sora']), P.roster(['sora', 'test34']), P.roster(['test34'])
    # 1) 1.0 save (24 cards, Sora record marked) on a Sora-only disc: nothing changes but the catch-up state
    mem = make_save(24, {24: 'rec_marked'})
    r = run_get(side_new(ow, sora), mem, 33)
    out.append(('1.0 save, Sora only', r[2][1] == mem.rbulk(LIST, 0x1A06C) + mem.rbulk(BLANK_FLAG, 8) and not r[1],
                'no game call, save unchanged'))
    # 2) <= 23 cards, add pack 34: no card lost, 34's record set up at first use
    mem = make_save(20, {24: 'rec_marked', 23: 'card'})
    r = run_get(side_new(ow, both), mem, 34)
    cnt = struct.unpack_from('<I', r[2][1], 0x1A068)[0]
    out.append(('<=23 cards + pack 34', cnt == 20 and [c[0] for c in r[1]] == [P.F_RESET, P.F_LEARN],
                'count %d, calls %s' % (cnt, [hex(c[0]) for c in r[1]])))
    # 3) 24 cards (1.0 maximum) + pack 34: card 23 re-received over the oldest unlocked card, count 23
    mem = make_save(24, {24: 'rec_marked', 23: 'card'}, locked=(0, 1))
    r = run_get(side_new(ow, both), mem, 33)
    cnt = struct.unpack_from('<I', r[2][1], 0x1A068)[0]
    rc = [c for c in r[1] if c[0] == P.F_RECEIVE]
    out.append(('24 cards + pack 34 (via Sora)', cnt == 23 and len(rc) == 1 and rc[0][2] == LIST + 23 * P.CARD_SIZE,
                'count %d, re-received %s' % (cnt, [hex(c[2]) for c in rc])))
    # 4) vanilla 25-card save, Sora + 34: 2 re-receives, both records fresh when used
    mem = make_save(25, {24: 'card', 23: 'card'})
    r = run_get(side_new(ow, both), mem, 34)
    cnt = struct.unpack_from('<I', r[2][1], 0x1A068)[0]
    rc = [c for c in r[1] if c[0] == P.F_RECEIVE]
    out.append(('25 cards, Sora + 34', cnt == 23 and len(rc) == 2, 'count %d, %d re-receives' % (cnt, len(rc))))
    # 5) remove pack 34 (cap 24 again): slot 23 is a normal card slot; Sora unchanged
    mem2 = FastMem()
    mem2.pages = {k: bytearray(v) for k, v in mem.pages.items()}
    mem2.wbulk(LIST, r[2][1][:0x1A06C])
    r5 = run_get(side_new(ow, sora), mem2, 33)
    cnt = struct.unpack_from('<I', r5[2][1], 0x1A068)[0]
    out.append(('remove pack 34', cnt == 23 and not [c for c in r5[1] if c[0] == P.F_RECEIVE],
                'count %d, no re-receive' % cnt))
    # 6) re-add pack 34 while slot 23 still holds 34's record (count <= 23): kept
    rec34 = mem2.clone()
    rec34.wbulk(LIST, r5[2][1][:0x1A06C])
    run_get(side_new(ow, both), rec34, 34)                           # set up 34's record
    r6 = run_get(side_new(ow, both), rec34, 34)
    out.append(('re-add pack 34, record kept', not r6[1], 'calls %s' % [hex(c[0]) for c in r6[1]]))
    # 7) remove Sora, keep 34: Sora's record (slot 24) untouched, cap 23; owner 33 -> blank record
    mem = make_save(23, {24: 'rec_marked', 23: 'card'})
    r = run_get(side_new(ow, only34), mem, 33)
    out.append(('34 only: owner 33 -> blank', r[0][0] == BLANK_REC and r[2][1][24 * P.CARD_SIZE:25 * P.CARD_SIZE] ==
                mem.rbulk(LIST + 24 * P.CARD_SIZE, P.CARD_SIZE), 'v0 0x%08x' % r[0][0]))
    # 8) 34 only, vanilla 25-card save whose slot 24 holds Sora's marked record: kept (valid), slot 23 re-received
    mem = make_save(25, {24: 'rec_marked', 23: 'card'})
    r = run_get(side_new(ow, only34), mem, 34)
    rc = [c for c in r[1] if c[0] == P.F_RECEIVE]
    out.append(('34 only, 25 cards, Sora record in 24', len(rc) == 1 and rc[0][2] == LIST + 23 * P.CARD_SIZE and
                r[2][1][24 * P.CARD_SIZE:25 * P.CARD_SIZE] == mem.rbulk(LIST + 24 * P.CARD_SIZE, P.CARD_SIZE),
                '%d re-receive(s)' % len(rc)))
    # 9) reorder the roster sources: same bytes
    a = P.block_bytes(*P.record_data(P.roster(['test34', 'sora']))[:3])
    b = P.block_bytes(*P.record_data(both)[:3])
    out.append(('roster order', a == b, 'SRC1 block bytes equal'))
    return out


def planted(ow):
    sora = P.roster(['sora'])
    both = P.roster(['sora', 'test34'])
    bugs = [('no owner-byte clear after a re-receive', lambda s: s.replace('    sb zero,0x10c(s4)\n', '    nop\n')),
            ('legacy bit ignored', lambda s: s.replace('andi t3,t3,0x1', 'andi t3,t3,0x0')),
            ('cut after the loop', lambda s: s.replace('CUT:\n    sw s3,0x0(t2)\nLOOP:', 'CUT:\n    nop\nLOOP:')),
            ('one slot only (per-owner migration)', lambda s: s.replace('    slt t0,s3,s5\n', '    slt t0,s3,s3\n')),
            ('no clamp to 25 cards', lambda s: s.replace('    li s5,0x19\n', '    nop\n')),
            ('catch-up marker from REC_FLAGS', lambda s: s.replace(
                'HAVE:\n    lui t1,0x%x\n    addu t1,t1,s1\n    lbu s4,%d(t1)' % (P.hi(P.REC_MARK), P.lo(P.REC_MARK)),
                'HAVE:\n    lui t1,0x%x\n    addu t1,t1,s1\n    lbu s4,%d(t1)' % (P.hi(P.REC_FLAGS), P.lo(P.REC_FLAGS)))),
            ('owner byte test unsigned/level only', lambda s: s.replace('    bne t2,t1,EVICT\n', '    nop\n')),
            ('slot = 58 - owner', lambda s: s.replace('    li t0,%d\n    subu t0,t0,s1' % P.SLOT_BASE,
                                                     '    li t0,%d\n    subu t0,t0,s1' % (P.SLOT_BASE + 1)))]
    caught = 0
    for name, mut in bugs:
        src = mut(P.pkg_rec())
        assert src != P.pkg_rec(), name
        ns_a, ns_b = side_new(ow, sora, mut), side_new(ow, both, mut)
        _, ba = part_a(ow, sora, ns_a, quiet=True)
        _, bb = part_b(ow, ['sora', 'test34'], ns_b, quiet=True)
        got = ba + bb > 0
        caught += got
        print('planted bug %-42s %s (A %d, B %d)' % (name, 'caught' if got else 'NOT CAUGHT', ba, bb))
        if not got:
            FAILS.append('planted %s not caught' % name)
    # OQ: every owner <= 34 -> 1
    oq = P.oq_has_record().replace('    bne a1,zero,RET\n', '    beq zero,zero,RET\n')
    _, b1 = part_oq(ow, asm(P.lines(oq), P.OQ_VA), quiet=True)
    _, b2 = part_oq_b(asm(P.lines(oq), P.OQ_VA), quiet=True)
    got = b1 + b2 > 0
    caught += got
    print('planted bug %-42s %s' % ('OQ: any owner 1..34 has a record', 'caught' if got else 'NOT CAUGHT'))
    if not got:
        FAILS.append('planted OQ not caught')
    return caught, len(bugs) + 1


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    iso = args[0] if args else os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso')
    ow = oracle_words(iso)
    if ow['get'] != P.r4_get() or ow['cave'] != P.r4_cave() or ow['oq'] != P.r4_oq():
        sys.exit('the disc\'s save words are not R4\'s (p25_saves.r4_*): use the oracle')
    sora = P.roster(['sora'])
    n, bad = part_a(ow, sora)
    print('A  R4 vs P2.5 (roster sora): %d cases (owner x count x slot 24 x locks, 2 calls each), %d differ' % (n, bad))
    n, bad = part_oq(ow)
    print('A  OQ has-record R4 vs P2.5: owners -3..40, %d differ' % bad)
    for names in (['sora', 'test34'], ['test34']):
        n, bad = part_b(ow, names)
        print('B  P2.5 vs reference (roster %s): %d cases, %d differ' % ('+'.join(names), n, bad))
    n, bad = part_oq_b()
    print('B  OQ has-record (roster sora+test34): %d differ' % bad)
    for name, ok, det in pack_change(ow):
        print('C  %-40s %s  %s' % (name, 'PASS' if ok else 'FAIL', det))
        if not ok:
            FAILS.append('pack change %s: %s' % (name, det))
    if '--no-planted' not in sys.argv:
        c, t = planted(ow)
        print('planted bugs caught %d / %d' % (c, t))
    for f in FAILS:
        print('FAIL', f)
    print('P2.5 host test: %s' % ('PASS' if not FAILS else 'FAIL (%d)' % len(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
