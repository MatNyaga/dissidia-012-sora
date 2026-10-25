"""Host unit test of EXTRA.PRX engine v2 (P2.4 steps 0-2): extra.c + v2.c + beh.c compiled for x86-64 with
-DENGINE_V2 -DHOST_TEST (PSP calls and game functions mocked in host_test_v2.c). No emulator, no ISO written.

  python3 -I tools/pkg/engine/test/run_host_test_v2.py [ISO]   (ISO default = the frozen oracle, READ ONLY: R4's
                                                               EBOOT words for the asm reference, PACKAGE_INFO.BIN +
                                                               PACKAGE.BIN size for the IDX case)
Part 1, status cases (EBOOT windows 0x089A8B00.. and 0x089C1C80.. = clean EBOOT + tools/pkg/engine/p24_stubs.py v2
layout; EXTRA.REG from tools/dlc/registry.py build): v2 disc (10 stubs written, REG published, vanilla[n] =
fallbacks), registry missing, features off, multiplier 0, bad sum, engine too old, bad row, bad section, bad aux
record, no memory, no XSTB (R4 words), pilot disc (XSTB v1), version 3, wrong abi_hash, FN_PTR outside the fallbacks,
FN_PTR 0 (stub not on disc), REG block not empty, no aux TRI record, two rows (Sora + owner-34 placeholder), EXTRA.IDX
+ registry. EXRUN fighter checks per case as in step 0 (stub 7 now). module_stop puts the FN_PTRs and REG block back.
Part 2, behaviour equivalence: every scenario runs (a) through the C behaviours (host_test_v2 beh) and (b) through
R4's ORIGINAL asm (TRI + EE_A + EE_B words read from the ISO) in tools/pkg/engine/test/mips_emu.py, on the same fake
game memory with the same game-function mocks. Every game call (address + arguments), every stub result and the final
memory + EE state must be IDENTICAL. Scenarios: full charge (19 taps), incomplete charge + grounded exit, full grade on
the 180 timer, prompt / vt5c / Garland / Cloud controls, EE_HIT combo cap/gap/EX/assist/no-item, EE_GUARD HP reflect
dedup / Belt / kinds, EE_PROJ, TRI_HPROW table walks.
Step 2 (notes/phase2/P2.4-reflect.md): EBOOT windows = the v2r layout (STUBS_V2R); R4's battle-overlay cave (IS_SORA_EX,
C1, C2, C3, C4, C7, HELM; 128 words read from the oracle's OVL_BATTLE_APP.ELF) runs in the emulator next to the C
wrappers' logic: C1 kinds / EX / owners, C2 every gate + HP-row reflect + Protect Belt / HP refill, C3 kinds, C7 aim
vector + EE_PROJ, HELM with / without the Crown Pendant; + C4: R4's cave words vs the disc's fallback F11 words (both
asm, emulator only). C-only expectations (no R4 equivalent): overlay not resident -> C1/C2 do nothing; a vanilla
fighter forced to wear item 681 -> R4 x0.769 (no owner test), module x1.0 (registry: 681 is owner 33's). Status case
tri2_disc: the step-1 table (abi 0x39415849) -> stub_state -5.
Step 3 (notes/phase2/P2.4-shield.md): EBOOT windows = the v2s layout (STUBS_V2S); R4's SHIELD (EXITEMS 0x089A8D24, 23
words) + EE_B's EE_HAS (both read from the oracle's EBOOT) run in the emulator next to beh_shield: reflected hits with
and without Save the King, normal hits, missing source / owner, powers 100 / 37 / -37 / -100 / 0x7FFF / -0x8000 (R4's
lh / mult 192 / mflo / sra 7 / sh, incl. the 16-bit wrap), the item in each slot, vanilla sources, no record. C-only:
Cloud forced to wear item 680 -> module x1.0 (R4 had no owner test). Planted bugs (mutated copies of the module C,
built and run on the SHIELD scenario, each must DIFFER): normal hits scaled, unsigned power, no loadout check, factor
in 127ths, owner instead of source. Status cases: reflect_disc (step-2 table abi 0x3B25613D -> -5), no_shield_fx.
Step 4 (notes/phase2/P2.4-items.md): EBOOT windows = the v2i layout (STUBS_V2I); R4's EXITEMS 0x089A8B94-0x089A8DE4
(ENSURE, NEWGAME_GIVE, ELIG_MASK, ROWMASK, MENU_FIX, PICID0/3, PANEL_LIT) and the dead jump table 0x089D1FB4-0x089D2084
(STASH, SCALE, SCR, TAB), read from the oracle's EBOOT, run in the emulator next to the C (op X): old / new / full /
short / foreign inventories, new-game inventories, equip masks for Sora / WoL / Cloud / owner 34, list-search row masks,
menu masks, EX-page and Customization header pictures, the square panel, level scaling at 11 levels for the 4 items +
a vanilla item. C-only: menu overlay not resident (vanilla mask, guard counter), a start item outside the last 4
inventory entries, SCALE without a stashed record / at level 0 and 200. Planted bugs (each must DIFFER on its item
scenario): WoL keeps Sora's items, duplicated ENSURE item, NEWGAME without flags, SCALE in 16ths, PICID face / name
swapped, PANEL_LIT reads the wrong row field, MENU_FIX reads the wrong character pointer, ROWMASK loses vanilla masks.
Status cases: shield_disc (step-3 table abi 0x3BC585AE -> -5), no_item_owner, no_ex_page, no_scale, no_start,
bad_item_owner (bit 6 -> -8).
P2.9b (E7): XTRA_FROZEN=<folder> (e.g. roster) runs the same suite on a FROZEN module folder tools/pkg/engine/extra/
<folder>/ (extra_<f>.c, v2_<f>.c, beh_<f>.c, stub_abi_<f>.h copied under their build names into the temp dir, with
host_test_v2.c + host_mock.h; plants mutate those copies). Without it: the working sources in extra/, as before.
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENG = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(ENG, '../../..'))
sys.path.insert(0, HERE)
sys.path.insert(0, ENG)
sys.path.insert(0, os.path.join(ROOT, 'tools/dlc'))
import install_engine as ie  # noqa: E402
import isolib as iso  # noqa: E402
import mips_emu as emu  # noqa: E402
import p24_stubs as p24  # noqa: E402
import registry  # noqa: E402
import xidx  # noqa: E402

WIN, TWIN = 0x089A8B00, 0x089C1C80
FIGHTERS = ['33:2:1:1.0', '13:2:1:1.0', '33:1:1:1.0', '33:2:0:1.0', '999:2:1:1.0', '34:2:1:1.0', '0:2:1:1.0',
            '33:2:1:0.5']
MULT = struct.unpack('<f', struct.pack('<f', 1.4))[0]       # sora.json ex_run_mult (f32 0x3FB33333)
BOOST = {'33:2:1:1.0': MULT, '33:2:1:0.5': 0.5 * MULT}
V2_WRITTEN = sum(1 << n for n in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 20,      # 11 (C4) = fallback only, never written
                                   13, 14, 15, 16, 17, 18, 19, 21, 22, 24))       # step 4: item ownership + menus
ITEM_BITS = sum(1 << n for n in (13, 14, 15, 16, 17, 24))                         # ITEM_OWNER stubs (13/14 = start-owned)
PICID_BITS, SCALE_BITS, START_BITS = 1 << 18 | 1 << 19, 1 << 21 | 1 << 22, 1 << 13 | 1 << 14
STUBS = p24.MODULE_STUBS
SRC_EXTRA = os.path.join(ENG, 'extra')     # module sources (P2.9b: XTRA_FROZEN switches to a frozen folder's copy)
SRC_TEST = HERE


def frozen_tree(tmp, name):
    """copy tools/pkg/engine/extra/<name>/ under the build names into tmp/src/{extra,test}; -> (extra dir, test dir)"""
    fd = os.path.join(ENG, 'extra', name)
    ex, te = os.path.join(tmp, 'src', 'extra'), os.path.join(tmp, 'src', 'test')
    os.makedirs(ex)
    os.makedirs(te)
    for build, frozen in (('extra.c', 'extra_%s.c'), ('v2.c', 'v2_%s.c'), ('beh.c', 'beh_%s.c'),
                          ('stub_abi.h', 'stub_abi_%s.h')):
        shutil.copy(os.path.join(fd, frozen % name), os.path.join(ex, build))
    for f in ('host_test_v2.c', 'host_mock.h'):
        shutil.copy(os.path.join(HERE, f), os.path.join(te, f))
    return ex, te


def windows(layout='v2i'):
    """-> (128 words at 0x089A8B00, 0x240 words at 0x089C1C80) for 'v2i' (step 4), 'v2s' (step 3), 'v2r' (step 2),
    'v2' (step 1), 'pilot' or 'r4'"""
    eb = open(p24.CLEAN_EBOOT, 'rb').read()
    w = list(struct.unpack('<128I', eb[p24.elf_off(WIN):p24.elf_off(WIN) + 512]))
    t = list(struct.unpack('<576I', eb[p24.elf_off(TWIN):p24.elf_off(TWIN) + 0x900]))
    head, rng = p24.clean_parts()
    thead, tclean = p24.clean_tri_parts()
    spare, = struct.unpack_from('<I', rng, p24.SPARE - p24.LO)
    if layout in ('v2', 'v2r', 'v2s', 'v2i'):
        st = p24.LAYOUT_STUBS[layout]
        xw, tb = p24.v2_xstb_words(spare, st), p24.v2_table_bytes(tclean, st)
    elif layout == 'pilot':
        xw, tb = p24.pilot_words(spare), p24.r4_tri_bytes(tclean)
    else:
        xw, tb = p24.exrun_words(rng, 1.40), p24.r4_tri_bytes(tclean)
    w[(p24.LO - WIN) // 4:(p24.HI - WIN) // 4] = xw
    t[(p24.T_LO - TWIN) // 4:(p24.T_HI - TWIN) // 4] = struct.unpack('<539I', tb)
    return w, t


def sora(**row):
    s = registry.load_source(os.path.join(ROOT, 'tools/dlc/registry/sora.json'))
    s['row'].update(row)
    return s


def resum(b):
    b = bytearray(b)
    body = b[0x40:]
    struct.pack_into('<I', b, 0x38, sum(struct.unpack('<%dI' % (len(body) // 4), body)) & 0xFFFFFFFF)
    return bytes(b)


def run_beh(exe, sp, d):
    """host_test_v2 beh SCENARIO; rc 4 = its fixed fake-memory mmap (0x40000000 / 0x089D0000, MAP_FIXED_NOREPLACE)
    collided with a randomly placed host mapping (the rare harness flake of P2.4-tri §8.3): run it again, up to 4 times"""
    for _ in range(4):
        r = subprocess.run([exe, 'beh', sp], env=dict(os.environ, XDIR=d), capture_output=True, text=True)
        if r.returncode != 4:
            return r
    return r


def run(exe, d, env=None):
    e = dict(os.environ, XDIR=d, **(env or {}))
    out = subprocess.run([exe] + FIGHTERS, env=e, capture_output=True, text=True, check=True).stdout
    lines = out.splitlines()
    kv = dict(p.split('=', 1) for p in lines[0].split())
    get = lambda tag: [ln for ln in lines if ln.startswith(tag + ' ') or ln == tag][0].split()[1:]  # noqa: E731
    kv['eboot'] = get('eboot')
    kv['fnptr'] = get('fnptr')
    kv['wraps'] = dict(x.split(':') for x in get('wraps'))
    kv['vanilla'] = get('vanilla')
    kv['dense'] = [ln for ln in lines if ln.startswith('dense=')][0].split('=')[1]
    fr = [ln for ln in lines if ln.startswith('franges=')][0].split()
    kv['franges_at'], kv['franges'] = fr[0].split('=')[1], [tuple(int(v) for v in x.split(':')) for x in fr[2:]]
    kv['fighters'] = {ln.split()[1]: float(ln.split()[-1]) for ln in lines if ln.startswith('fighter ')}
    kv['calls7'] = int([ln for ln in lines if ln.startswith('calls7=')][0].split('=')[1])
    kv['after'] = get('after_stop')
    kv['after_fnptr'] = get('after_fnptr')
    return kv


# ------------------------------------------------------------------ part 2: behaviour scenarios
A = dict(REC_S=0x40000100, REC_G=0x40000140, REC_C=0x40000180, X=0x40000200, EFF=0x40000300, F_S=0x40001000,
         LOAD_S=0x40002000, F_G=0x40003000, F_C=0x40004000, CTRL=0x40005000, S=0x40005100, CTRL_G=0x40005400,
         S_G=0x40005500, V=0x40006000, ICON=0x40007000, BAR=0x40007100, ELEM=0x40007200, BANNER=0x40008000,
         PARTS=0x40009000, P0=0x40009100, P1=0x40009200, BS=0x4000A000, MGR=0x4000B000, HIT=0x4000C000,
         TAB=0x4000D000, DMG=0x4000E000, PROJ=0x4000F000, LOAD_C=0x40010000, HIT_B=0x40011000, ROW_G=0x40011100,
         SP=0x40018000, LIS=0x40012000, PROJ2=0x40013000, HIT2=0x40013200, F_L=0x40014000, REC_L=0x40000240,
         LOAD_L=0x40015000, HIT3=0x40016000)
G_BANNER, G_DT, G_PARTS = 0x089D4DC8, 0x089D5EAC, 0x089D69F8
ENTRY = {0: 0x089C1C9C, 1: 0x089C2164, 2: 0x089C2074, 3: 0x089C20A8, 4: 0x089C2024, 5: 0x089C2280,
         29: 0x089C2364, 30: 0x089C2488, 31: 0x089C21F0,                # (harness ids of EE_GUARD / EE_PROJ / HPROW)
         6: 0x08B63140, 8: 0x08B62F9C, 9: 0x08B62FC4, 10: 0x08B63088, 12: 0x08B630DC,   # R4 cave (HELM, C1, C2, C3, C7)
         20: 0x089A8D24,                                                # R4 EXITEMS SHIELD (EBOOT)
         13: 0x089A8B94, 14: 0x089A8C0C, 15: 0x089A8C54, 16: 0x089A8C9C, 17: 0x089A8CC4,   # R4 EXITEMS (step 4)
         18: 0x089A8D88, 19: 0x089A8D80, 24: 0x089A8DC4, 21: 0x089D1FB4, 22: 0x089D1FC4}   # PICID3/0, PANEL, STASH/SCALE
OVL_HDR = (0x089DD4A8, 0x089DD4B0)                              # resident overlay p_vaddr / p_filesz (module guard)
# game addresses the cave jumps BACK to (mid-code exits, ra not restored): a jump there ends the emulated run
EXITS = {0x0880A38C, 0x0884A53C, 0x08ADB330, 0x08ADAD34, 0x08ADAD38, 0x08AEC168, 0x089A3890}   # (+ SHIELD's tail)


class CaveExit(Exception):
    pass
FMT = {0x08B326C4: 'p', 0x088D9F5C: 'pxx', 0x088A6A78: 'p', 0x088A9DE8: 'pxpxx', 0x088A6C70: 'p', 0x088DA060: 'p',
       0x08834DF4: 'pf', 0x08856D48: 'ppxx', 0x08856A58: 'p', 0x0882FA10: 'pxxff', 0x0882FB90: 'pxff',
       0x0884EA08: 'pxx', 0x08834C10: 'pxx', 0x088359A8: 'p[x', 0x08AFD170: 'px*', 0x08B34378: 'p',
       0x08A3A638: 'p', 0x08A3A0B8: 'p', 0x08A3DBD0: 'px',
       # step 2: '[' = the 4 words a pointer argument points to, '-' = argument not printed, 'S' = s0, 'V' = v0,
       # 'q' = "same" / "diff" (a0 == a1); tails of the cave: C1 0x0880A38C, C2 0x0884A53C, C3 0x08ADB330, C7
       # 0x08ADAD34 / 0x08ADAD38, HELM 0x08AEC168 (f12, f13)
       0x08836DAC: 'pp', 0x08808468: 'pxp[x', 0x089A38E0: '-[[', 0x089A3BC8: 'q-[', 0x08ADA2F8: 'pp[-xxx',
       0x0880A38C: 'pS', 0x0884A53C: 'ppx', 0x08ADB330: 'xx', 0x08ADAD34: '', 0x08ADAD38: 'V', 0x08AEC168: 'ff',
       0x08807860: 'pppxx', 0x089A3890: 'p',
       # step 4: ENSURE tail (a0, a2 = count), ELIG / MENU_FIX callees (mocks), STASH / SCALE tails
       0x088B8FD8: 'p-x', 0x088C1998: 'px', 0x08AF8E14: 'pp', 0x088BE644: 'p', 0x088BDB2C: 'pxxpx'}


def mock_mask(a0, a1):
    """the vanilla callee of ELIG (FUN_088c1998) / MENU_FIX (FUN_08af8e14) in the tests (same rule in host_test_v2.c)"""
    return 0x5A000000 | (a0 & 0xFFFF) << 8 | (a1 & 0xFF)


class Scn:
    """one scenario: memory chunks + ops, written for the C harness and replayed in the emulator"""
    def __init__(self, name):
        self.name, self.lines, self.mem = name, [], {}

    def w(self, a, v, fmt='<I'):
        b = struct.pack(fmt, v)
        self.lines.append('M %08x %s' % (a, b.hex()))

    def f(self, a, v):
        self.w(a, v, '<f')

    def op(self, s):
        self.lines.append(s)

    def call(self, n, a0=0, a1=0, a2=0, a3=0, s0=0, s1=0, fp=0, f12=0, s3=0, s7=0, sp=0):
        self.op('C %x %x %x %x %x %x %x %x %x %x %x %x' % (n, a0, a1, a2, a3, s0, s1, fp, f12, s3, s7, sp))

    def xcall(self, n, a0=0, a1=0, a2=0, a3=0, s0=0, s1=0, s2=0, s3=0, s4=0, t0=0, sp=0x40028000):
        """step-4 item / menu stub call (registers s2, s4, t0 too)"""
        self.op('X %x %x %x %x %x %x %x %x %x %x %x %x' % (n, a0 & 0xFFFFFFFF, a1 & 0xFFFFFFFF, a2, a3, s0 & 0xFFFFFFFF,
                                                          s1, s2 & 0xFFFFFFFF, s3 & 0xFFFFFFFF, s4 & 0xFFFFFFFF, t0, sp))

    def text(self):
        return '\n'.join(self.lines) + '\n'


def base(s, ex=False, variant=1, kk=True, pb=True):
    """Sora / Garland / Cloud fighters, controller, state block, globals, participants"""
    s.w(A['REC_S'] + 4, 33 << 16)                   # owner byte at rec+6
    s.w(A['REC_G'] + 4, 2 << 16)
    s.w(A['REC_C'] + 4, 13 << 16)
    for f, rec in ((A['F_S'], A['REC_S']), (A['F_G'], A['REC_G']), (A['F_C'], A['REC_C'])):
        s.w(f + 0x2F8, rec)
        s.w(f + 0x390, A['X'])
    s.w(A['X'] + 0x5C, A['EFF'])
    s.w(A['F_S'] + 0x5B0, (4 if ex else 0) << 16)   # EX flag byte +0x5B2 (mock predicate)
    s.w(A['F_S'] + 0x30C, A['LOAD_S'])
    s.w(A['LOAD_S'] + 0x770, 1 << 24)               # live set index 1 (byte +0x773)
    slots = [0, 0, 0, 0]
    if kk:
        slots[1] = 678
    if pb:
        slots[3] = 679
    # live set 1: slots at +0xC6 + 0xAA = +0x170 (4 x u16)
    s.w(A['LOAD_S'] + 0x170, slots[0] | slots[1] << 16)
    s.w(A['LOAD_S'] + 0x174, slots[2] | slots[3] << 16)
    s.w(A['F_C'] + 0x30C, A['LOAD_C'])
    s.w(A['LOAD_C'] + 0x170, 678 | 679 << 16)       # Cloud "wears" Sora's items: still no gain (owner 13)
    for c, S, f in ((A['CTRL'], A['S'], A['F_S']), (A['CTRL_G'], A['S_G'], A['F_G'])):
        s.w(c, f)
        s.w(c + 4, A['V'])
        s.w(c + 8, variant)
        s.w(c + 0x14, S)
        for i in range(5):
            s.w(S + 0x44 + 4 * i, A['ICON'] + 0x10 * i)
        s.w(S + 0x58, A['BAR'])
        s.w(S + 0x5C, A['ELEM'])
    s.w(G_BANNER, A['BANNER'])
    s.f(G_DT, 1.0)
    s.w(G_PARTS, A['PARTS'])
    s.w(A['PARTS'], A['P0'])
    s.w(A['PARTS'] + 4, A['P1'])
    s.w(A['P0'], A['F_S'])
    s.w(A['P1'], A['F_C'])
    s.w(A['BS'] + 0x10, A['F_S'])
    s.w(A['MGR'] + 0x26C, A['F_S'])
    for i, v in enumerate((1.0, 2.5, 3.0, 1.0)):
        s.f(A['F_S'] + 0x80 + 4 * i, v)


def dumps(s):
    for a, n in ((A['S'], 0x1A), (A['S_G'], 0x1A), (A['ELEM'], 1), (A['CTRL'], 6), (A['DMG'], 1)):
        s.op('D %08x %x' % (a, n))
    s.op('E')


def scenarios():
    out = []
    s = Scn('tri_full')                     # 19 taps -> grade effects, LIMIT BREAK, voice once, 8500, banners
    base(s)
    s.op('Q ' + ' '.join(['1'] * 40))
    for _ in range(85):
        s.op('F %08x 0' % A['CTRL'])
    dumps(s)
    out.append(s)
    s = Scn('tri_incomplete')               # 7 taps, timer 180 -> grade 1 -> 8501 once; grounded exit; controls
    base(s)
    s.f(G_DT, 4.0)
    s.op('Q ' + ' '.join(['1'] * 7 + ['0'] * 80))
    for _ in range(60):
        s.op('F %08x 0' % A['CTRL'])
    s.w(A['MGR'] + 0x1E4, 8501)
    s.call(3, a0=A['F_S'], a1=0x12, a2=0, s0=A['MGR'])                # owner TRI + 8501 -> grounded exit
    s.w(A['MGR'] + 0x1E4, 8500)
    s.call(3, a0=A['F_S'], a1=0x12, a2=0, s0=A['MGR'])                # full route keeps 8600
    s.w(A['MGR'] + 0x1E4, 8501)
    s.call(3, a0=A['F_G'], a1=0x12, a2=0, s0=A['MGR'])                # Garland: vanilla
    s.op('D %08x 4' % (A['F_S'] + 0x80))
    dumps(s)
    out.append(s)
    s = Scn('tri_timer_full')               # 19 taps but the bar stays at 50: grade 4 on the 180 timer, voice via T_F1
    base(s)
    s.f(G_DT, 4.0)
    s.op('Q ' + ' '.join(['1'] * 19 + ['0'] * 80))
    for _ in range(70):
        s.op('F %08x 1' % A['CTRL'])
    dumps(s)
    out.append(s)
    for taps in (0, 5, 10, 15, 18):          # every incomplete grade 0..3 (+ 18 taps = still grade 3) on the timer
        s = Scn('tri_grade_%d' % taps)
        base(s)
        s.f(G_DT, 4.0)
        s.op('Q ' + ' '.join(['1'] * taps + ['0'] * 80))
        for _ in range(55):
            s.op('F %08x 0' % A['CTRL'])
        dumps(s)
        out.append(s)
    s = Scn('tri_controls')                 # Garland burst frames, prompt texts, vt5c variants, NULL fighter
    base(s)
    s.op('Q ' + ' '.join(['1'] * 30))
    for _ in range(12):
        s.op('F %08x 0' % A['CTRL_G'])
    s.call(2, a0=0x40000400, a1=1, s0=A['CTRL'])
    s.call(2, a0=0x40000400, a1=1, s0=A['CTRL_G'])
    for v in (0, 1, 2, 3):
        s.w(A['CTRL'] + 8, v)
        s.call(4, a0=A['CTRL'])
        s.w(A['CTRL_G'] + 8, v)
        s.call(4, a0=A['CTRL_G'])
    s.w(A['CTRL_G'], 0)
    s.call(0, a0=A['CTRL_G'])
    s.call(4, a0=A['CTRL_G'])
    s.call(1, a0=A['ELEM'], s0=A['CTRL_G'], f12=emu.f2u(42.0))
    dumps(s)
    out.append(s)
    s = Scn('ee_hit')                       # Kingdom Key: +100 per hit, 300 per combo (gap 60), not in EX
    base(s)
    s.w(A['DMG'], 50)
    for fr in (100, 110, 120, 130, 191, 300, 301, 361, 362, 500):
        s.w(A['F_S'] + 0x324, fr)
        s.call(5, a0=A['P0'], a1=0x10, a2=A['DMG'], s1=A['BS'])
        s.op('E')
    s.w(A['DMG'], 0)
    s.call(5, a0=A['P0'], a1=0x10, a2=A['DMG'], s1=A['BS'])           # no damage
    s.w(A['DMG'], -5 & 0xFFFFFFFF)
    s.call(5, a0=A['P0'], a1=0x10, a2=A['DMG'], s1=A['BS'])
    s.w(A['DMG'], 50)
    s.w(A['BS'] + 0x10, A['F_C'])
    s.call(5, a0=A['P0'], a1=0x10, a2=A['DMG'], s1=A['BS'])           # assist / not his hit
    s.w(A['BS'] + 0x10, A['F_C'])
    s.call(5, a0=A['P1'], a1=0x10, a2=A['DMG'], s1=A['BS'])           # Cloud (owner 13) with the items
    s.w(A['BS'] + 0x10, A['F_S'])
    s.w(A['F_S'] + 0x5B0, 4 << 16)
    s.w(A['F_S'] + 0x324, 900)
    s.call(5, a0=A['P0'], a1=0x10, a2=A['DMG'], s1=A['BS'])           # EX Mode: no gain
    s.w(A['F_S'] + 0x5B0, 0)
    s.w(A['LOAD_S'] + 0x170, 0)
    s.call(5, a0=A['P0'], a1=0x10, a2=A['DMG'], s1=A['BS'])           # Kingdom Key not equipped
    s.w(A['P0'], 0)
    s.call(5, a0=A['P0'], a1=0x10, a2=A['DMG'], s1=A['BS'])           # empty participant
    dumps(s)
    out.append(s)
    s = Scn('ee_guard')                     # HP Reflect refill + dedup, Protect Belt, kinds, not EX, controls
    base(s, ex=True)
    rows = A['TAB'] + 8
    s.w(A['TAB'] + 4, 8)                                # 8 rows of 0x44 B
    kinds = [(0x365, 2, 0), (0x366, 4, 0), (0x367, 2, 2), (0x368, 3, 0), (0x369, 2, 0), (0x36A, 1, 0),
             (0x36B, 2, 0), (0x36C, 2, 0)]
    for i, (rid, kind, fl) in enumerate(kinds):
        s.w(rows + 0x44 * i, rid)
        s.w(rows + 0x44 * i + 4, kind)
        s.w(rows + 0x44 * i + 8, fl)
    s.w(A['F_C'] + 0x49C, A['TAB'])
    s.w(A['HIT'] + 0x18, A['F_C'])

    def guard(row, fr, motion=0x100, tm=0x3F800000, b=A['F_S'], a=A['F_C']):
        s.w(A['HIT'] + 0x34, rows + 0x44 * row)
        s.w(b + 0x324, fr)
        s.w(a + 0x180, motion)
        s.w(a + 0x1A8, tm)
        s.call(29, a0=b, a1=a, fp=A['HIT'])
        s.op('E')
    guard(2, 100)                       # kind 2 + HP flag -> full
    guard(2, 110)                       # same attack -> dedup -> Belt
    guard(2, 120, tm=0x3F000000)        # motion time went back -> full
    guard(2, 400, tm=0x3F000000)        # past the 180-frame window -> full
    guard(0, 410, motion=0x101)         # kind-2 Bravery row, HP row 2 later -> full (HPROW)
    guard(6, 420, motion=0x102)         # kind 2 without any HP row after it -> Belt
    guard(1, 430)                       # kind 4 -> Belt
    guard(3, 440, motion=0x103)         # kind 3 HP magic -> full
    s.w(A['F_S'] + 0x5B0, 0)
    guard(2, 900, motion=0x104)         # not EX -> Belt
    s.w(A['LOAD_S'] + 0x174, 0)
    guard(2, 910, motion=0x105)         # no Protect Belt, not EX -> nothing
    guard(2, 920, b=A['F_C'], a=A['F_S'])   # Cloud guarding: nothing
    s.w(A['PROJ'] + 0x100, A['HIT'])
    s.w(A['F_S'] + 0x5B0, 4 << 16)
    s.w(A['HIT'] + 0x34, rows + 0x44 * 2)
    s.w(A['F_S'] + 0x324, 2000)
    s.call(30, a0=A['F_S'], a1=A['F_S'], s0=A['PROJ'])               # own projectile: nothing
    s.call(30, a0=A['F_S'], a1=A['F_C'], s0=A['PROJ'])               # deflect: guard rules with the projectile's hit
    s.op('E')
    dumps(s)
    out.append(s)
    s = Scn('hprow')                        # TRI_HPROW walks
    base(s)
    rows = A['TAB'] + 8
    s.w(A['TAB'] + 4, 30)
    for i in range(30):
        s.w(rows + 0x44 * i, 0x400 + i)
        s.w(rows + 0x44 * i + 4, 2)
        s.w(rows + 0x44 * i + 8, 2 if i in (3, 28) else 0)
    s.w(A['F_C'] + 0x49C, A['TAB'])
    s.w(A['HIT'] + 0x18, A['F_C'])
    for r, a1 in ((0, 0x365), (2, 0x365), (3, 0x365), (4, 0x365), (5, -1), (27, 0x365)):
        s.w(A['HIT'] + 0x34, rows + 0x44 * r)
        s.call(31, a1=a1 & 0xFFFFFFFF, fp=A['HIT'])
    s.w(A['TAB'] + 4, 3)
    s.w(A['HIT'] + 0x34, rows)
    s.call(31, a1=0x365, fp=A['HIT'])                               # HP row past the table's count
    s.w(A['HIT'] + 0x34, A['TAB'])
    s.call(31, a1=0x365, fp=A['HIT'])                               # row before the table: not ours
    s.w(A['TAB'] + 4, 30)
    s.w(rows + 4, 3)
    s.w(A['HIT'] + 0x34, rows)
    s.call(31, a1=0x365, fp=A['HIT'])                               # kind 3
    s.w(A['F_C'] + 0x49C, 0)
    s.w(rows + 4, 2)
    s.call(31, a1=0x365, fp=A['HIT'])                               # no table
    dumps(s)
    out.append(s)
    out += reflect_scenarios()
    return out


def resident(s, filesz=0x185AB0):
    """the resident overlay's ELF header copy (the module's battle_resident() guard); R4's cave ignores it"""
    s.w(OVL_HDR[0], 0x089DD4C0)
    s.w(OVL_HDR[1], filesz)


def atk_rows(s):
    """Cloud's atkp table (attacker): rows 0x365.. kinds as in the ee_guard scenario; A's hit HIT -> row 0"""
    rows = A['TAB'] + 8
    s.w(A['TAB'] + 4, 8)
    for i, (rid, kind, fl) in enumerate([(0x365, 2, 0), (0x366, 4, 0), (0x367, 2, 2), (0x368, 3, 0), (0x369, 2, 0),
                                         (0x36A, 1, 0), (0x36B, 2, 0), (0x36C, 2, 0)]):
        s.w(rows + 0x44 * i, rid)
        s.w(rows + 0x44 * i + 4, kind)
        s.w(rows + 0x44 * i + 8, fl)
    s.w(A['F_C'] + 0x49C, A['TAB'])
    s.w(A['F_S'] + 0x49C, A['TAB'])
    return rows


def reflect_scenarios():
    out = []
    s = Scn('c1')                           # guard kind 4 -> 12 for a Reflect owner in EX Mode (EBOOT hook C1)
    base(s, ex=True)
    resident(s)
    for kind in (4, 0, 12, 3, 2):
        s.call(8, s0=kind, s1=0x1234, s3=A['F_S'])
    s.call(8, s0=4, s1=0x55, s3=A['F_C'])                           # Cloud guarding: stays 4
    s.call(8, s0=4, s1=0x56, s3=A['F_G'])                           # Garland
    s.w(A['F_S'] + 0x5B0, 0)
    s.call(8, s0=4, s1=0x66, s3=A['F_S'])                           # Sora not in EX Mode
    s.w(A['F_S'] + 0x5B0, 4 << 16)
    s.w(A['F_S'] + 0x2F8, 0)
    s.call(8, s0=4, s1=0x77, s3=A['F_S'])                           # no owner record
    out.append(s)

    s = Scn('c2')                           # guarded melee hit -> EE_GUARD + fresh direct hit back (EBOOT hook C2)
    base(s, ex=True)
    resident(s)
    rows = atk_rows(s)
    s.w(A['ROW_G'] + 4, 4)                                          # B's touched hit = GUARD (kind 4)

    def clash(outcome=3, row=0, cls=1, a=A['F_C'], a20=None, b=A['F_S'], gkind=4, a542=0, b384=0, fr=100, motion=0x100,
              tm=0x3F800000):
        s.w(A['HIT'] + 0x2C, cls)
        s.w(A['HIT'] + 0x18, a)
        s.w(A['HIT'] + 0x20, a if a20 is None else a20)
        s.w(A['HIT'] + 0x24, 0x300 + row)
        s.w(A['HIT'] + 0x34, rows + 0x44 * row)
        s.w(A['HIT_B'] + 0x34, A['ROW_G'])
        s.w(A['ROW_G'] + 4, gkind)
        s.w(A['SP'] + 0x200, b)
        if a:
            s.w(a + 0x540, a542 << 16)
            s.w(a + 0x180, motion)
            s.w(a + 0x1A8, tm)
        s.w(b + 0x384, b384)
        s.w(b + 0x324, fr)
        s.call(9, a0=A['HIT_B'], a1=A['HIT'], a2=outcome, fp=A['HIT'], s3=outcome, s7=A['HIT_B'], sp=A['SP'])
        s.op('E')
    clash(row=0, fr=100)                    # Bravery part of an HP attack (HP row 2 after it): refill + HP row back
    clash(row=0, fr=110)                    # same attack: dedup -> Belt; reflect again
    clash(row=1, fr=120, motion=0x101)      # kind 4 row: Belt; id itself
    clash(row=2, fr=130, motion=0x102)      # HP row itself
    clash(row=3, fr=140, motion=0x103)      # kind 3: refill
    clash(row=6, fr=150, motion=0x104)      # Bravery row, no HP row later
    clash(outcome=4, fr=160)                # guard crushed: nothing
    clash(outcome=1, fr=161)
    clash(cls=0, fr=170)                    # projectile hit class
    clash(cls=0x10001, fr=171)              # (lh reads 1: the upper half is another field)
    clash(gkind=0, fr=180)                  # touched hit is not a guard
    clash(gkind=12, fr=181)
    clash(a=0, fr=190)                      # no attacker
    clash(a20=A['F_G'], fr=200)             # owner != atkp source
    clash(a542=1, fr=210)                   # attacker not a main fighter
    clash(b384=0x20, fr=220)                # defender already clashed this frame
    clash(b384=0x10, fr=221)
    s.w(A['F_S'] + 0x5B0, 0)
    clash(row=0, fr=600, motion=0x105)      # not EX: Belt only, no reflect
    s.w(A['F_S'] + 0x5B0, 4 << 16)
    s.w(A['LOAD_S'] + 0x174, 0)
    clash(row=6, fr=700, motion=0x106)      # EX, no Belt, Bravery row: reflect only
    clash(row=0, fr=710, motion=0x107, a=A['F_S'], b=A['F_C'])      # Cloud guards Sora: nothing
    dumps(s)
    out.append(s)

    s = Scn('c3')                           # projectile vs Sora's guard -> outcome 7 (battle hook C3)
    base(s, ex=True)
    s.w(A['PROJ2'] + 0x100, A['HIT2'])
    s.w(A['HIT2'] + 0x1C, A['F_S'])
    for kind in (4, 12, 0, 2, 3, 7, 11):
        s.call(10, a0=7, a1=kind, s0=A['PROJ2'], sp=A['SP'])
    s.w(A['F_S'] + 0x5B0, 0)
    s.call(10, a0=3, a1=4, s0=A['PROJ2'], sp=A['SP'])               # not EX
    s.w(A['F_S'] + 0x5B0, 4 << 16)
    s.w(A['HIT2'] + 0x1C, A['F_C'])
    s.call(10, a0=8, a1=4, s0=A['PROJ2'], sp=A['SP'])               # Cloud's guard
    s.w(A['HIT2'] + 0x1C, 0)
    s.call(10, a0=8, a1=4, s0=A['PROJ2'], sp=A['SP'])               # no fighter
    s.w(A['PROJ2'] + 0x100, 0)
    s.call(10, a0=8, a1=12, s0=A['PROJ2'], sp=A['SP'])              # no hit
    out.append(s)

    s = Scn('c7')                           # aimed deflect at the caster + EE_PROJ (switch case 7)
    base(s, ex=True)
    rows = atk_rows(s)
    for i, v in enumerate((5.0, 0.0, -3.0, 1.0)):
        s.f(A['F_C'] + 0x80 + 4 * i, v)
    s.w(A['PROJ'] + 0x100, A['HIT'])
    for row, cst, fr in ((3, A['F_C'], 100), (3, A['F_C'], 110), (0, A['F_C'], 500), (6, A['F_C'], 510),
                         (2, A['F_S'], 520), (2, 0, 530)):
        s.w(A['HIT'] + 0x34, rows + 0x44 * row)
        s.w(A['HIT'] + 0x18, A['F_C'])
        s.w(A['PROJ'] + 0x68, cst)
        s.w(A['F_S'] + 0x324, fr)
        s.w(A['F_C'] + 0x180, 0x200 + row)
        s.call(12, a0=A['F_S'], s0=A['PROJ'], sp=A['SP'])
        s.op('E')                           # (R4 also leaves the aim vector in FUN_08adaa68's dead scratch sp+0x10;
        #                                     the module keeps it in aligned .bss: not compared, epilogue never reads it)
    s.w(A['F_S'] + 0x5B0, 0)
    s.w(A['HIT'] + 0x34, rows + 0x44 * 3)
    s.w(A['PROJ'] + 0x68, A['F_C'])
    s.call(12, a0=A['F_S'], s0=A['PROJ'], sp=A['SP'])               # not EX (C7 itself does not check)
    s.op('E')
    out.append(s)

    s = Scn('helm')                         # Crown Pendant: EX drain x 1/1.3 (battle hook HELM, every EX frame)
    base(s, ex=True)
    s.w(A['LOAD_S'] + 0x174, 681 | 679 << 16)                       # slot 2 = Crown Pendant, slot 3 = Belt
    for f, f12, f13 in ((A['F_S'], 33.333, 1.0), (A['F_S'], 100.0, 0.5), (A['F_S'], 0.3333, 2.0), (A['F_C'], 33.3, 1.0),
                        (A['F_G'], 50.0, 1.0), (0, 10.0, 1.0)):
        s.w(A['LIS'] + 8, f)
        s.call(6, a3=emu.f2u(f13), s0=A['LIS'], f12=emu.f2u(f12), sp=A['SP'])
    s.w(A['LOAD_S'] + 0x174, 0)
    s.w(A['LIS'] + 8, A['F_S'])
    s.call(6, a3=emu.f2u(1.0), s0=A['LIS'], f12=emu.f2u(33.333), sp=A['SP'])   # no Crown
    for k in range(4):                                              # Crown in each slot
        s.w(A['LOAD_S'] + 0x170, 0)
        s.w(A['LOAD_S'] + 0x174, 0)
        s.w(A['LOAD_S'] + 0x170 + 2 * k, 681, '<H')
        s.call(6, a3=emu.f2u(1.0), s0=A['LIS'], f12=emu.f2u(20.0 + k), sp=A['SP'])
    out.append(s)
    out.append(shield_scenario())
    out += item_scenarios()
    return out


# ------------------------------------------------------------------ step 4: item ownership + menus
I = dict(SAVE=0x40010000, INV=0x40010000 + 0xF6E0, INV2=0x40000400, REF=0x40000100, ROWS=0x40020E00, CTX=0x40002000,
         CHAR=0x40002200, PANEL=0x40003000, REC=0x40004000, ROWSC=0x40005000, ITEMS=(678, 679, 680, 681))
G_SAVE = 0x089D712C


def inv_set(s, inv, ids, cf=0):
    """inventory: u32 count at +0x15F4, entries (s16 id, u16 count|flags << 8) from +0"""
    for k, i in enumerate(ids):
        s.w(inv + 4 * k, (i & 0xFFFF) | cf << 16)
    s.w(inv + 0x15F4, len(ids))


def inv_dump(s, inv, n):
    s.op('D %08x 1' % (inv + 0x15F4))
    s.op('D %08x %x' % (inv + 4 * max(0, n - 4), min(n, 4) + 6))


def item_scenarios():
    out = []
    s = Scn('items_ensure')                 # ENSURE: old saves get the start-owned items once (R4 EXITEMS ENSURE)
    s.w(G_SAVE, I['SAVE'])
    resident(s, 0x17BD98)
    inv_set(s, I['INV'], [5, 100, 677], 0x0B01)
    for _ in range(2):                                              # once, then nothing more
        s.xcall(13, a0=I['INV'], a1=678)
        inv_dump(s, I['INV'], 7)
    inv_set(s, I['INV'], [1, 2, 3, 678, 679], 0x0B01)               # a save from the 2-item builds (test310-323)
    s.xcall(13, a0=I['INV'], a1=5)
    inv_dump(s, I['INV'], 7)
    inv_set(s, I['INV'], [1, 2, 678, 679, 680, 681], 0x0B01)        # already complete
    s.xcall(13, a0=I['INV'], a1=5)
    inv_dump(s, I['INV'], 6)
    inv_set(s, I['INV'], [7, 681], 0x0B01)                          # last id 681 already (680 missing: R4 adds none)
    s.xcall(13, a0=I['INV'], a1=5)
    inv_dump(s, I['INV'], 2)
    inv_set(s, I['INV'], [], 0)                                     # empty
    s.xcall(13, a0=I['INV'], a1=5)
    inv_dump(s, I['INV'], 0)
    inv_set(s, I['INV'], [9, -1], 0x0B01)                           # last id negative
    s.xcall(13, a0=I['INV'], a1=5)
    inv_dump(s, I['INV'], 2)
    for n in (679, 680):                                            # room: count <= 683 - 4
        s.w(I['INV'] + 4 * (n - 1), 10 | 0x0B01 << 16)
        s.w(I['INV'] + 0x15F4, n)
        s.xcall(13, a0=I['INV'], a1=5)
        inv_dump(s, I['INV'], n + 4)
    inv_set(s, I['INV2'], [5, 100, 677], 0x0B01)                    # another inventory (not the save's)
    s.xcall(13, a0=I['INV2'], a1=5)
    inv_dump(s, I['INV2'], 7)
    s.w(G_SAVE, 0)                                                  # no save
    inv_set(s, I['INV'], [5, 677], 0x0B01)
    s.xcall(13, a0=I['INV'], a1=5)
    inv_dump(s, I['INV'], 6)
    out.append(s)
    s = Scn('items_newgame')                # NEWGAME: a fresh inventory lists the items with count 0 -> count 1
    inv_set(s, I['INV2'], [0, 1, 2, 3, 4, 5, 678, 679, 680, 681])
    s.xcall(14, a0=I['INV2'])
    inv_dump(s, I['INV2'], 10)
    inv_set(s, I['INV2'], [0, 1, 2, 3, 4, 5, 6, 7, 678, 679])        # only two of them
    s.xcall(14, a0=I['INV2'])
    inv_dump(s, I['INV2'], 10)
    inv_set(s, I['INV2'], list(range(0, 678)) + [678, 679, 680, 681])    # the real shape: every item listed
    s.xcall(14, a0=I['INV2'])
    inv_dump(s, I['INV2'], 682)
    inv_set(s, I['INV2'], [])
    s.xcall(14, a0=I['INV2'])
    inv_dump(s, I['INV2'], 0)
    inv_set(s, I['INV2'], [681, 3])                                 # count 2: only the last 2 entries are looked at
    s.xcall(14, a0=I['INV2'])
    inv_dump(s, I['INV2'], 2)
    out.append(s)
    # equip masks: item refs -> rows (s16 id at +0, u32 mask at +0x18)
    ids = [678, 679, 680, 681, 0, 677, 682, -1, 100]
    s = Scn('items_elig')                   # ELIG (FUN_088c1ae8): may character s0 keep / equip the item
    for k, i in enumerate(ids):
        row = I['ROWS'] + 0x68 * k
        s.w(row, i & 0xFFFF, '<H')
        s.w(row + 0x18, 0x1 if i >= 678 else 0x7FFFFFFF)
        s.w(I['REF'] + 8 * k, row)
    s.w(I['REF'] + 8 * len(ids), 0)                                 # an item ref with no row
    for k in range(len(ids) + 1):
        for ch in (33, 1, 13, 34, 0):
            s.xcall(15, a0=I['REF'] + 8 * k, a1=ch, s0=ch)
    out.append(s)
    s = Scn('items_rowmask')                # ROWMASK (FUN_088c1234 list search): the row's mask, Sora-only for his items
    for k, i in enumerate(ids):
        row = I['ROWS'] + 0x68 * k
        s.w(row, i & 0xFFFF, '<H')
        s.w(row + 0x18, 0x1 if i >= 678 else 0x00F0F0F1)
        for ch in (33, 1, 13, 34, 2):
            s.xcall(16, a0=0, a2=0x55, s0=row, s2=ch)
    out.append(s)
    s = Scn('items_menufix')                # MENU_FIX (menu overlay): the effective mask on the Customization screens
    resident(s, 0x17BD98)
    for k, i in enumerate(ids):
        row = I['ROWS'] + 0x68 * k
        s.w(row, i & 0xFFFF, '<H')
        s.w(I['REF'] + 8 * k, row)
    s.w(I['REF'] + 8 * len(ids), 0)
    s.w(I['CTX'] + 0x140, I['CHAR'])
    for ch in (33, 1, 13, 34):
        s.w(I['CHAR'], ch)
        for k in range(len(ids) + 1):
            s.xcall(17, a0=I['CTX'], a1=I['REF'] + 8 * k)
    s.w(I['CTX'] + 0x140, 0)                                        # no character
    for k in (0, 4):
        s.xcall(17, a0=I['CTX'], a1=I['REF'] + 8 * k)
    out.append(s)
    s = Scn('items_picid')                  # PICID3 / PICID0 (EBOOT FUN_088d5638): header picture ids
    for base in (15395, 15363, 3114, 3081, 0, 15394, 0xFFFF):
        for own in (33, 1, 13, 32, 34, 0, 35):
            s.xcall(18, a1=base, s3=own, t0=0x1234)
            s.xcall(19, a1=base, s0=own, t0=0x1234)
    out.append(s)
    s = Scn('items_panel')                  # PANEL_LIT (menu FUN_08aff218): the square "Can be equipped by" panel
    resident(s, 0x17BD98)
    for i in (678, 679, 680, 681, 0, 677, 682, 100):
        s.w(I['PANEL'], i)
        for sprite in (32, 31, 0, 33, 1):
            for bit, mask in ((1, 1), (1 << 12, 1), (1, 0x7FFFFFFF), (1 << 12, 0x1000), (0, 0)):
                s.xcall(24, a0=bit, a1=7, a3=9, s1=I['PANEL'], s2=mask, s4=sprite)
    out.append(s)
    s = Scn('items_scale')                  # STASH + SCALE (FUN_088be63c): level-scaled item stats
    for lvl in (1, 2, 32, 33, 38, 60, 64, 65, 97, 99, 100, 128):
        s.w(I['REC'], lvl << 8 | 0x21)
        s.xcall(21, a0=0x40006000, a1=1, a2=2, a3=I['REC'], t0=0x777)
        for i in (678, 679, 680, 681, 0, 682):
            s.w(I['ROWSC'], i & 0xFFFF, '<H')
            for k in range(4):
                s.w(I['ROWSC'] + 0x3C + 2 * k, 0x1111 + k, '<H')
            s.xcall(22, a0=0x40006000, a1=3, a2=0x40028000, a3=I['ROWSC'] + 0x1C, t0=0x777)
            s.op('D %08x 2' % (I['ROWSC'] + 0x3C))
    out.append(s)
    return out


def shield_hit(s, src, own, power, a1=0x2A8):
    """one SHIELD call on hit HIT3 (as built by FUN_08807860: +0x18 source, +0x20 owner, +0x2a s16 power) + a dump of
    +0x20..+0x2B (+0x28 = another 16-bit field that must survive)"""
    h = A['HIT3']
    s.w(h + 0x18, src)
    s.w(h + 0x20, own)
    s.w(h + 0x28, (power & 0xFFFF) << 16 | 0x1234)
    s.call(20, a0=h, a1=a1, a2=0x77, a3=0x99, s0=h, sp=A['SP'])
    s.op('D %08x 3' % (h + 0x20))


def shield_scenario():
    s = Scn('shield')                       # Save the King: reflected-hit power x 1.5 (EBOOT hook SHIELD, step 3)
    base(s, ex=True)
    s.w(A['LOAD_S'] + 0x174, 680 | 679 << 16)                       # slot 2 = Save the King, slot 3 = Belt
    for p in (100, 37, -37, -100, 0x7FFF, -0x8000, 0, 1, -1, 85):  # reflected (Sora sends Cloud's hit back)
        shield_hit(s, A['F_S'], A['F_C'], p)
    shield_hit(s, A['F_S'], A['F_S'], 100)                          # Sora's own hit: unchanged
    shield_hit(s, A['F_C'], A['F_C'], 100)
    shield_hit(s, A['F_S'], 0, 100)                                 # no owner
    shield_hit(s, 0, A['F_C'], 100)                                 # no source
    shield_hit(s, A['F_C'], A['F_S'], 100)                          # Cloud reflects (no Save the King)
    shield_hit(s, A['F_G'], A['F_S'], 100)                          # Garland (no loadout record)
    s.w(A['F_S'] + 0x5B0, 0)
    shield_hit(s, A['F_S'], A['F_C'], 100)                          # not in EX Mode: SHIELD does not ask
    s.w(A['F_S'] + 0x5B0, 4 << 16)
    for k in range(4):                                              # Save the King in each slot
        s.w(A['LOAD_S'] + 0x170, 0)
        s.w(A['LOAD_S'] + 0x174, 0)
        s.w(A['LOAD_S'] + 0x170 + 2 * k, 680, '<H')
        shield_hit(s, A['F_S'], A['F_C'], 100 + k)
    s.w(A['LOAD_S'] + 0x170, 678)
    s.w(A['LOAD_S'] + 0x174, 681 << 16)
    shield_hit(s, A['F_S'], A['F_C'], 100)                          # Kingdom Key + Crown, no Save the King
    s.w(A['LOAD_S'] + 0x770, 0)                                     # live set 0 (empty slots)
    shield_hit(s, A['F_S'], A['F_C'], 100)
    s.w(A['LOAD_S'] + 0x770, 1 << 24)
    s.w(A['F_S'] + 0x30C, 0)
    shield_hit(s, A['F_S'], A['F_C'], 100)                          # no loadout record
    return s


def c_only_checks(exe, d):
    """expectations with no R4 equivalent (C side only): overlay guard; registry-owned item 681"""
    res = []
    s = Scn('c_only_resident')
    base(s, ex=True)
    rows = atk_rows(s)
    s.w(A['ROW_G'] + 4, 4)
    s.w(A['HIT'] + 0x2C, 1)
    s.w(A['HIT'] + 0x18, A['F_C'])
    s.w(A['HIT'] + 0x20, A['F_C'])
    s.w(A['HIT'] + 0x24, 0x300)
    s.w(A['HIT'] + 0x34, rows)
    s.w(A['HIT_B'] + 0x34, A['ROW_G'])
    s.w(A['SP'] + 0x200, A['F_S'])
    for filesz in (0x185AB0, 0x185CB0, 0x17BD98, 0x5EF8, 0x185CB4):
        resident(s, filesz)
        s.call(8, s0=4, s1=0x11, s3=A['F_S'])
        s.call(9, a0=A['HIT_B'], a1=A['HIT'], a2=3, fp=A['HIT'], s3=3, s7=A['HIT_B'], sp=A['SP'])
    resident(s)
    s.w(A['LOAD_C'] + 0x174, 681)                                   # Cloud forced to wear the Crown Pendant
    s.w(A['LIS'] + 8, A['F_C'])
    s.call(6, a3=emu.f2u(1.0), s0=A['LIS'], f12=emu.f2u(33.333))
    s.w(A['LOAD_C'] + 0x174, 680)                                   # Cloud forced to wear Save the King
    shield_hit(s, A['F_C'], A['F_S'], 100)
    sp = os.path.join(d, s.name + '.scn')
    open(sp, 'w').write(s.text())
    r = run_beh(exe, sp, d)
    lines = r.stdout.splitlines()[1:]
    blocks, cur = [], []
    for ln in lines:
        if ln.startswith('C '):
            cur = [ln]
            blocks.append(cur)
        elif cur:
            cur.append(ln)
    # per filesz: C1 block, C2 block
    want_c1 = ['G 0880a38c 00000011 c', 'G 0880a38c 00000011 c', 'G 0880a38c 00000011 4', 'G 0880a38c 00000011 4',
               'G 0880a38c 00000011 4']
    ok_res = r.returncode == 0 and len(blocks) == 12
    for i in range(5):
        c1, c2 = blocks[2 * i], blocks[2 * i + 1]
        ok_res &= c1[-1] == want_c1[i]
        reflected = any(x.startswith('G 08808468') for x in c2)
        ok_res &= reflected == (i < 2) and (i < 2 or len(c2) == 2)  # not resident: only the FUN_0884a53c tail
    print('c-only overlay guard   %s  battle header filesz 0x185AB0 / 0x185CB0 -> C1 kind 12 + C2 reflect; menu '
          '0x17BD98 / extra 0x5EF8 / 0x185CB4 -> C1 kind 4, C2 tail only' % ('PASS' if ok_res else 'FAIL %r' % blocks))
    res.append(ok_res)
    x = struct.unpack('<f', struct.pack('<f', 33.333))[0]
    want = 'G 08aec168 f%08x f%08x' % (emu.f2u(x * 1.0), emu.f2u(1.0))
    ok_h = blocks[-2][-1] == want if len(blocks) > 1 else False
    print('c-only Crown on Cloud  %s  module x1.0 (%s); R4 had no owner test (x0.769), item 681 is owner 33\'s in '
          'the registry' % ('PASS' if ok_h else 'FAIL %r' % (blocks[-2:-1],), want))
    res.append(ok_h)
    want_s = ['G 089a3890 %08x' % A['HIT3'], 'D %08x %08x %08x %08x' % (A['HIT3'] + 0x20, A['F_S'], 0, 100 << 16 | 0x1234)]
    ok_s = want_s[0] in blocks[-1] if blocks else False
    dl = [ln for ln in lines if ln.startswith('D %08x' % (A['HIT3'] + 0x20))]
    ok_s = ok_s and dl[-1:] == want_s[1:]
    print('c-only Save the King on Cloud %s  power stays 100 (module: 680 is owner 33\'s); R4 had no owner test (150)' % (
        'PASS' if ok_s else 'FAIL %r %r' % (blocks[-1:], dl[-1:])))
    res.append(ok_s)
    return res


def c_only_items(exe, d):
    """step-4 expectations with no R4 equivalent (C side only)"""
    s = Scn('c_only_items')
    resident(s, 0x185AB0)                                           # battle overlay resident (menu guard refuses)
    row = I['ROWS']
    s.w(row, 678, '<H')
    s.w(I['REF'], row)
    s.w(I['CTX'] + 0x140, I['CHAR'])
    s.w(I['CHAR'], 1)                                               # WoL
    s.xcall(17, a0=I['CTX'], a1=I['REF'])
    s.w(I['PANEL'], 678)
    s.xcall(24, a0=1, s1=I['PANEL'], s2=1, s4=0)                    # WoL's portrait, mask bit 0
    s.op('S')
    resident(s, 0x17BD98)
    s.xcall(17, a0=I['CTX'], a1=I['REF'])
    s.xcall(24, a0=1, s1=I['PANEL'], s2=1, s4=0)
    inv_set(s, I['INV2'], [680, 1, 2, 3, 4])                        # a start item outside the last 4 entries
    s.xcall(14, a0=I['INV2'])
    s.op('D %08x 1' % I['INV2'])
    s.w(I['ROWSC'], 678, '<H')                                      # SCALE with no stashed record (fresh module)
    s.w(I['ROWSC'] + 0x3C, 0x1111, '<H')
    s.xcall(22, a3=I['ROWSC'] + 0x1C, t0=5)
    s.op('D %08x 1' % (I['ROWSC'] + 0x3C))
    for lvl in (0, 200):
        s.w(I['REC'], lvl << 8)
        s.xcall(21, a3=I['REC'])
        s.xcall(22, a3=I['ROWSC'] + 0x1C, t0=5)
        s.op('D %08x 1' % (I['ROWSC'] + 0x3C))
    sp = os.path.join(d, s.name + '.scn')
    open(sp, 'w').write(s.text())
    r = run_beh(exe, sp, d)
    L = r.stdout.splitlines()[1:]
    res = [ln for ln in L if ln.startswith(('R ', 'D ', 'S '))]
    kk = (4, 40, 58, 63, 106)
    want = ['R v0 %x' % mock_mask(I['CTX'], I['REF']), 'R a0 1', 'S menu_guard=2 items=10001 pics_scale=10001 info=40404',
            'R v0 0', 'R a0 0',
            'D %08x %08x' % (I['INV2'], 680 | 0x0B01 << 16),
            'D %08x %08x' % (I['ROWSC'] + 0x3C, 0x1111),
            'D %08x %08x' % (I['ROWSC'] + 0x3C, kk[0]),
            'D %08x %08x' % (I['ROWSC'] + 0x3C, kk[3] + ((kk[4] - kk[3]) * 31 >> 5))]
    ok = r.returncode == 0 and res == want
    print('c-only items          %s  battle overlay resident -> MENU_FIX / PANEL_LIT vanilla (guard 2), menu -> '
          'WoL 0 / unlit; NEWGAME start item outside the last 4 set; SCALE no record -> unchanged, Lv0 -> Lv1 value, '
          'Lv200 -> Lv128 value%s' % ('PASS' if ok else 'FAIL', '' if ok else '\n    got  %s\n    want %s' % (res, want)))
    return [ok]


# planted bugs: (name, file under extra/, old text, new text[, scenario name]); each mutated module must make its
# scenario (default SHIELD) DIFFER from R4
PLANTS = [('normal hits scaled', 'beh.c', 'if (src == own || !own || !src)', 'if (!own || !src)'),
          ('unsigned power', 'beh.c', 'int p = (int)(short)U16(hit, 0x2A) * g_fx[i].q7;',
           'int p = (int)U16(hit, 0x2A) * g_fx[i].q7;'),
          ('no loadout check', 'beh.c', 'g_fx[i].q7 &&\n\t\t    loadout_has(src, g_fx[i].item)) {', 'g_fx[i].q7) {'),
          ('factor in 127ths', 'v2.c', '(int)(v * 128.0f + 0.5f)', '(int)(v * 127.0f + 0.5f)'),
          ('owner instead of source', 'beh.c', 'o = slot_in(src, g_shield_owners);', 'o = slot_in(own, g_shield_owners);'),
          # step 4
          ('WoL keeps Sora items', 'beh.c', 'return ch == o ? 0xFFFFFFFFu : 0u;', 'return ch == o ? 0xFFFFFFFFu : v;',
           'items_elig'),
          ('ENSURE duplicates last', 'beh.c', 'if ((int)g_start_ids[i] <= last)', 'if ((int)g_start_ids[i] < last)',
           'items_ensure'),
          ('NEWGAME without flags', 'beh.c', 'U16(inv, 4 * i + 2) = INV_OWNED_ONE;', 'U16(inv, 4 * i + 2) = 1;',
           'items_newgame'),
          ('SCALE in 16ths', 'beh.c', '* (int)(d & 31u)) >> 5)', '* (int)(d & 31u)) >> 4)', 'items_scale'),
          ('PICID face/name swapped', 'beh.c', 'return g_expage[o].face;', 'return g_expage[o].name;', 'items_picid'),
          ('PANEL wrong row field', 'beh.c', '* REG_ROW, 0x0A) ? 1u : 0u;', '* REG_ROW, 0x0C) ? 1u : 0u;', 'items_panel'),
          ('MENU_FIX wrong character', 'beh.c', 'c = P32(ctx, 0x140);', 'c = P32(ctx, 0x144);', 'items_menufix'),
          ('ROWMASK loses vanilla mask', 'beh.c', '\t\treturn U32(row, 0x18);', '\t\treturn 0;', 'items_rowmask')]


def plant_checks(tmp, d, r4):
    """build mutated copies of the module C (never the real files) and run the SHIELD scenario on each"""
    res = []
    by_name = {x.name: x for x in scenarios()}
    outs = {}
    for k, pl in enumerate(PLANTS):
        name, fn, old, new = pl[:4]
        scn = by_name[pl[4]] if len(pl) > 4 else shield_scenario()
        sp = os.path.join(d, 'plant_%s.scn' % scn.name)
        open(sp, 'w').write(scn.text())
        if scn.name not in outs:
            outs[scn.name] = run_asm(scn, r4)
        a_out = outs[scn.name]
        pd = os.path.join(tmp, 'plant%d' % k)
        os.makedirs(os.path.join(pd, 'extra'))
        os.makedirs(os.path.join(pd, 'test'))
        for f in ('extra.c', 'v2.c', 'beh.c', 'stub_abi.h'):
            shutil.copy(os.path.join(SRC_EXTRA, f), os.path.join(pd, 'extra', f))
        for f in ('host_test_v2.c', 'host_mock.h'):
            shutil.copy(os.path.join(HERE, f), os.path.join(pd, 'test', f))
        path = os.path.join(pd, 'extra', fn)
        src = open(path).read()
        if src.count(old) != 1:
            print('plant %-24s FAIL  mutation text not found once in %s' % (name, fn))
            res.append(False)
            continue
        open(path, 'w').write(src.replace(old, new))
        exe = os.path.join(pd, 'host_test_v2')
        subprocess.run(['gcc', '-O1', '-w', '-DHOST_TEST', '-DENGINE_V2', '-I', os.path.join(pd, 'extra'), '-o', exe,
                        os.path.join(pd, 'test', 'host_test_v2.c')], check=True)
        r = run_beh(exe, sp, d)
        c_out = r.stdout.splitlines()[1:]
        caught = r.returncode == 0 and c_out != a_out
        print('plant %-27s %s' % (name, 'caught (%s trace differs from R4)' % scn.name if caught else 'MISSED'))
        res.append(caught)
    return res


def c4_check(r4):
    """C4 (fallback only): R4's cave words vs the disc's F11 words, both in the emulator; identical tail calls"""
    fb, where, _ = p24.v2_fallbacks(STUBS)
    f11 = where[11]
    words = fb[(f11 - p24.V2_FB) // 4:(f11 - p24.V2_FB) // 4 + 4]
    outs = []
    for lo, code in ((0x08B63078, r4['cave'][0x08B63078 - 0x08B62F70:0x08B63078 - 0x08B62F70 + 16]),
                     (f11, struct.pack('<4I', *words))):
        m = emu.Mem()
        m.write(lo, code)
        o = []

        def hook(t, c, kind):
            o.append('G %08x %08x %08x %08x %x %x %s' % (t, c['a0'], c['a1'], c['a2'], c['a3'], c['t0'], kind))
            return 0
        cpu = emu.CPU(m, [(lo, lo + 16)], hook)
        for a3 in (0x365, 0x4365, 0x4000, 0xFFFF, 0x7FFF, 0xC365, 0, 0x3FFF):
            cpu.r = [0] * 32
            for k, v in (('a0', 0x40001111), ('a1', 0x40002222), ('a2', 0x40003333), ('a3', a3), ('t0', 0xFFFFFFFF),
                         ('s2', 0x40004444), ('sp', 0x0FFF0000)):
                cpu[k] = v
            cpu.call(lo)
        outs.append(o)
    ok = outs[0] == outs[1] and code == struct.pack('<4I', *words)
    print('c4 fallback            %s  R4 cave C4 vs F11 0x%08x: %d identical tail calls (FUN_08807860 a1 = victim, '
          'a3 bit 0x4000 cleared)' % ('PASS' if ok else 'FAIL', f11, len(outs[0])))
    return ok


def run_asm(scn, r4_eboot):
    """replay a scenario on R4's asm; -> output lines in the C harness format"""
    m = emu.Mem()
    m.write(p24.T_LO, r4_eboot['tri'])
    m.write(0x089A8DE4, r4_eboot['eeb'])
    m.write(0x08B62F70, r4_eboot['cave'])
    m.write(0x089A8D24, r4_eboot['shield'])
    m.write(0x089A8B94, r4_eboot['exitems'])                        # step 4: R4's whole EXITEMS + the dead jump table
    m.write(0x089D1FB4, r4_eboot['jt'])
    code = [(p24.T_LO, 0x089C24C8), (0x089A8DE4, 0x089A8EA8), (0x08B62F70, 0x08B63170), (0x089A8D24, 0x089A8D80),
            (0x089A8B94, 0x089A8D24), (0x089A8D80, 0x089A8DE4), (0x089D1FB4, 0x089D2040)]
    taps, effn, out = [], [0], []
    tail = [False]

    def fmt(t, c):
        args = []
        fregs = iter(['f12', 'f13'])
        regs = iter(['a0', 'a1', 'a2', 'a3', 't0', 't1', 't2'])
        for k in FMT[t]:
            if k == 'f':
                args.append('f%08x' % c.f[int(next(fregs)[1:])])
                continue
            if k in 'SVq':
                args.append('%x' % c['s0'] if k == 'S' else '%x' % c['v0'] if k == 'V' else
                            ('same' if c['a0'] == c['a1'] else 'diff'))
                continue
            v = c[next(regs)]
            if k == '-':
                continue
            if k == 'p':
                args.append('%08x' % v)
            elif k == 'x':
                args.append('%x' % v)
            elif k == '*':
                args.append('*%x' % m.u32(v))
            elif k == '[':
                args.append('[%s]' % ' '.join('%08x' % m.u32(v + 4 * i) for i in range(4)))
        return ('G %08x %s' % (t, ' '.join(args))).rstrip()

    def hook(t, c, kind):
        if t not in FMT:
            raise RuntimeError('%s: no mock for 0x%08x' % (scn.name, t))
        out.append(fmt(t, c))
        if t == 0x08B326C4:
            return taps.pop(0) if taps else 0
        if t == 0x088A9DE8:
            effn[0] += 1
            return 0x7000 + effn[0] - 1
        if t == 0x08B34378:
            return 1 if m.u8(c['a0'] + 0x5B2) & 4 else 0
        if t in (0x088C1998, 0x08AF8E14):
            return mock_mask(c['a0'], c['a1'])
        if kind == 'tail':
            tail[0] = True
            if t in EXITS:
                raise CaveExit()
        if t == 0x08836DAC:                 # hit direction b -> a: fixed pattern into a2
            for i, v in enumerate((c['a0'], c['a1'], 0x3F800000, 0)):
                m.w32(c['a2'] + 4 * i, v)
        elif t == 0x089A38E0:               # o = x - y (word-wise in the mock)
            r = [(m.u32(c['a1'] + 4 * i) - m.u32(c['a2'] + 4 * i)) & 0xFFFFFFFF for i in range(4)]
            for i in range(4):
                m.w32(c['a0'] + 4 * i, r[i])
        elif t == 0x089A3BC8:               # o = x ^ 0x5A5A5A5A (mock "normalize")
            r = [m.u32(c['a1'] + 4 * i) ^ 0x5A5A5A5A for i in range(4)]
            for i in range(4):
                m.w32(c['a0'] + 4 * i, r[i])
        return 0

    cpu = emu.CPU(m, code, hook)

    def call(n, a0, a1, a2, a3, s0, s1, fp, f12, s3=0, s7=0, sp=0):
        out.append('C %d' % n)
        cpu.r = [0] * 32
        cpu.f = [0] * 32
        for k, v in (('a0', a0), ('a1', a1), ('a2', a2), ('a3', a3), ('s0', s0), ('s1', s1), ('fp', fp),
                     ('s3', s3), ('s7', s7), ('sp', sp or 0x0FFF0000)):
            cpu[k] = v
        cpu.f[12] = f12
        if n == 6:
            cpu.f[13] = a3                  # (harness: HELM's f13 travels in the a3 slot)
        tail[0] = False
        try:
            v0 = cpu.call(ENTRY[n])
        except CaveExit:
            v0 = cpu['v0']
        if n == 4:
            out.append('R v0 %d' % emu.s32(v0))
        elif n == 31:
            out.append('R a1 %x' % cpu['a1'])
        elif n == 3 and cpu.ret_to == 0x08A3FCE0:
            out.append('R to 08a3fce0')
        elif n == 10 and not tail[0]:
            out.append('R v0 %d' % emu.s32(v0))
    def xcall(n, a0, a1, a2, a3, s0, s1, s2, s3, s4, t0, sp):
        out.append('X %d' % n)
        cpu.r = [0] * 32
        cpu.f = [0] * 32
        for k, v in (('a0', a0), ('a1', a1), ('a2', a2), ('a3', a3), ('s0', s0), ('s1', s1), ('s2', s2),
                     ('s3', s3), ('s4', s4), ('t0', t0), ('sp', sp)):
            cpu[k] = v
        v0 = cpu.call(ENTRY[n])
        if n in (15, 17):
            out.append('R v0 %x' % v0)
        elif n == 16:
            out.append('R a1 %x' % cpu['a1'])
        elif n in (18, 19, 24):
            out.append('R a0 %x' % cpu['a0'])
    for ln in scn.lines:
        p = ln.split()
        if p[0] == 'X':
            xcall(*[int(x, 16) for x in p[1:]])
            continue
        if p[0] == 'M':
            m.write(int(p[1], 16), bytes.fromhex(p[2]))
        elif p[0] == 'Q':
            taps += [int(x) for x in p[1:]]
        elif p[0] == 'P':
            m.w32(int(p[1], 16), int(p[2], 16))
        elif p[0] == 'C':
            call(*[int(x, 16) for x in p[1:]])
        elif p[0] == 'F':
            c = int(p[1], 16)
            out.append('F')
            call(0, c, 0, 0, 0, 0, 0, 0, 0)
            S = m.u32(c + 0x14)
            if m.u32(S) == 1:
                taps_now = m.u32(S + 4)
                v = 50.0 if p[2] == '1' else (100.0 if taps_now >= 19 else taps_now * 4.0)
                m.w32(S + 0x14, emu.f2u(v))
            e = m.u32(S + 0x5C)
            if e:
                call(1, e, 0, 0, 0, c, 0, 0, m.u32(S + 0x14))
        elif p[0] == 'D':
            a, n = int(p[1], 16), int(p[2], 16)
            out.append('D %08x %s' % (a, ' '.join('%08x' % m.u32(a + 4 * i) for i in range(n))))
        elif p[0] == 'E':
            out.append('E %s' % ' '.join('%08x' % m.u32(0x089A8EDC + 4 * i) for i in range(12)))
    return out


def r4_words(src):
    """R4's TRI range + EE_B range + SHIELD bytes (plain EBOOT inside the ISO) + the battle cave (OVL_BATTLE_APP.ELF),
    read only"""
    with open(src, 'rb') as f:
        def rd(lo, hi):
            return iso.read_at(f, 560 * iso.SECTOR + p24.elf_off(lo), hi - lo)
        sec, size = iso.find_file(f, ['PSP_GAME', 'USRDIR', 'DATA'], b'OVL_BATTLE_APP.ELF')
        cave = iso.read_at(f, sec * iso.SECTOR + p24.CAVE_OFF, p24.CAVE_LEN) if size == p24.OVL_R4_SIZE else b''
        if hashlib.sha256(cave).hexdigest() != p24.R4_CAVE_SHA:
            sys.exit('%s: no R4 battle cave (size %d) - the reference ISO must be the oracle / an R4 copy' % (src, size))
        out = dict(tri=rd(p24.T_LO, p24.T_HI), eeb=rd(0x089A8DE4, 0x089A8F0C), cave=cave, shield=rd(0x089A8D24, 0x089A8D80),
                   exitems=rd(0x089A8B94, 0x089A8DE4), jt=rd(0x089D1FB4, 0x089D2084))
        if hashlib.sha256(out['shield']).hexdigest() != p24.FREE_RANGES[0][3]:
            sys.exit('%s: no R4 SHIELD at 0x089A8D24' % src)
        for lo, hi, name, sha in p24.FREE_RANGES[2:]:                   # step 4: EXITEMS rest + jump table = R4
            b = out['exitems'][lo - 0x089A8B94:hi - 0x089A8B94] if name != 'SCALE_JT' else out['jt']
            if hashlib.sha256(b).hexdigest() != sha:
                sys.exit('%s: no R4 %s at 0x%08x' % (src, name, lo))
        return out


def main():
    src = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso'))
    global SRC_EXTRA, SRC_TEST
    tmp = tempfile.mkdtemp(prefix='xtra_host_v2_')
    try:
        if os.environ.get('XTRA_FROZEN'):
            SRC_EXTRA, SRC_TEST = frozen_tree(tmp, os.environ['XTRA_FROZEN'])
            print('module sources: frozen folder extra/%s/ (copies in %s)' % (os.environ['XTRA_FROZEN'], SRC_EXTRA))
        exe = os.path.join(tmp, 'host_test_v2')
        subprocess.run(['gcc', '-O1', '-Wall', '-Wextra', '-DHOST_TEST', '-DENGINE_V2', '-I', SRC_EXTRA,
                        '-o', exe, os.path.join(SRC_TEST, 'host_test_v2.c')], check=True)
        with open(src, 'rb') as f:
            info_off, info_size = iso.find_file(f, ie.DATA_DIR, b'PACKAGE_INFO.BIN')
            info = iso.read_at(f, info_off * iso.SECTOR, info_size)
            pkg_size = iso.find_file(f, ie.DATA_DIR, b'PACKAGE.BIN')[1]
            disc_info = ie.info_rows(f)
        reg_sora = registry.build([sora()])
        t34 = registry.load_source(os.path.join(ROOT, 'tools/dlc/registry/test34.json'))
        ok = []
        _, _, fb_hi = p24.v2_fallbacks(STUBS)
        fb_where = p24.v2_fallbacks(STUBS)[1]

        def case(name, reg, win=None, idx=None, env=None, boosted=True, after_clean=True, **expect):
            d = os.path.join(tmp, name)
            os.mkdir(d)
            w, t = win if win is not None else windows()
            open(os.path.join(d, 'eboot.bin'), 'wb').write(struct.pack('<128I', *w))
            open(os.path.join(d, 'tri.bin'), 'wb').write(struct.pack('<576I', *t))
            if reg is not None:
                open(os.path.join(d, 'EXTRA.REG'), 'wb').write(reg)
            if idx is not None:
                open(os.path.join(d, 'EXTRA.IDX'), 'wb').write(idx)
                open(os.path.join(d, 'PACKAGE_INFO.BIN'), 'wb').write(info)
                open(os.path.join(d, 'PACKAGE.BIN.size'), 'w').write(str(pkg_size))
            kv = run(exe, d, env)
            bad = {k: (kv.get(k), str(v)) for k, v in expect.items() if kv.get(k) != str(v)}
            base_ok = kv['magic'] == '41525458' and kv['self_ok'] == '1' and kv['step'] == '8' and kv['layout'] == '2' \
                and kv['size'] in ('0x170', '0x180', '0x190', '0x1a0') and kv['tail'] == 'beadaba7' and kv['tail2'] == '32525458' \
                and kv['v2_step'] == '6' and kv['abi_module'] == '%08x' % p24.abi_hash(STUBS) \
                and kv['fnptr'][11] == '%08x' % t[(p24.V2_FNPTR - TWIN) // 4 + 11]   # C4: never replaced
            if not base_ok:
                bad['base'] = {k: kv[k] for k in ('magic', 'self_ok', 'step', 'layout', 'size', 'tail', 'tail2', 'v2_step',
                                                  'abi_module')}
            want = {f: (BOOST.get(f, float(f.split(':')[3])) if boosted else float(f.split(':')[3])) for f in FIGHTERS}
            fb = {f: (kv['fighters'][f], want[f]) for f in FIGHTERS if abs(kv['fighters'][f] - want[f]) > 1e-6}
            if fb:
                bad['fighters'] = fb
            written = int(kv['stub_written'], 16)
            if written >> 7 & 1 and kv['calls7'] != len(FIGHTERS):
                bad['calls7'] = kv['calls7']
            for n in range(32):                 # written stubs point at their wrapper, vanilla[n] = disc fallback
                if written >> n & 1 and (kv['fnptr'][n] != kv['wraps'].get(str(n)) or
                                         kv['vanilla'][n] != '%08x' % fb_where[n]):
                    bad['stub%d' % n] = (kv['fnptr'][n], kv['wraps'].get(str(n)), kv['vanilla'][n])
            if after_clean:     # module_stop: FN_PTRs + REG block back to the disc words
                orig = ['%08x' % x for x in w[(0x24 // 4):(0x60 // 4)]]
                origf = ['%08x' % x for x in t[(0x089C1CA0 - TWIN) // 4:(0x089C1CA0 - TWIN) // 4 + 32]]
                if kv['after'] != orig or kv['after_fnptr'] != origf:
                    bad['after_stop'] = (kv['after'], orig)
            r = not bad
            print('%-15s %s  state=%s reg=%s stub=%s written=%s slots=%s tri=%s ee=%s aux=%s%s' % (
                name, 'PASS' if r else 'FAIL', kv['state'], kv['reg_state'], kv['stub_state'], kv['stub_written'],
                kv['reg_slots'], kv['owners_tri'], kv['owners_ee'], kv['aux_rows'], ('  ' + str(bad)) if bad else ''))
            ok.append(r)
            return kv

        kv = case('v2', reg_sora, state=-1, reg_state=2, reg_rows=1, reg_slots=1, stub_state=2, stub_hdr='089a8b24',
                  stub_count=32, stub_written='%08x' % V2_WRITTEN, exrun_owners=1, feature1=1, feature7=1,
                  api_registry_ok=1, api_count=1, item_count=4, fx_count=4, flag_ranges='a0003', warn=0,
                  abi_disc='%08x' % p24.abi_hash(STUBS), owners_tri=1, owners_ee='10001', aux_rows='101',
                  owners_reflect='10001', owners_helm=1, owners_shield=1, owners_items='10001',
                  owners_pics_scale='10001', item_info='40404', menu_guard=0)
        ok.append(kv['eboot'][6] == kv['dense'] and kv['eboot'][7] == '00000001' and kv['eboot'][8] == kv['franges_at']
                  and kv['eboot'][9] == '00000003' and kv['eboot'][10:] == ['00000000'] * 5 and
                  kv['franges'] == [(888, 1), (925, 1), (1263, 8)])
        print('v2 words        %s  REG_PTR=%s REG_COUNT=%s FLAG_PTR=%s FLAG_N=%s (%s) REG block+0x10..=%s fallbacks '
              '0x%08x-0x%08x' % ('PASS' if ok[-1] else 'FAIL', kv['eboot'][6], kv['eboot'][7], kv['eboot'][8],
                                 kv['eboot'][9], kv['franges'], ' '.join(kv['eboot'][10:]), p24.V2_FB, fb_hi))
        case('no_reg', None, boosted=False, state=-1, reg_state=-1, stub_state=1, stub_written='00000000', reg_slots=0,
             exrun_owners=0, feature1=0)
        kv = case('feat_off', registry.build([sora(features=['ITEM_OWNER', 'PKG_FLAGS'], burst_ctl=0xFF)]),
                  boosted=False, reg_state=2, stub_state=2, stub_written='%08x' % (ITEM_BITS | PICID_BITS), reg_slots=1,
                  exrun_owners=0, feature1=0, feature7=0, owners_tri=0, owners_ee=0, owners_pics_scale=1)  # only items
        ok.append(kv['eboot'][7] == '00000001' and kv['fnptr'][0] == '%08x' % fb_where[0])   # REG published, stubs not
        case('mult_zero', registry.build([sora(ex_run_mult=0.0)]), boosted=False, reg_state=2, stub_state=2,
             stub_written='%08x' % (V2_WRITTEN & ~(1 << 7)), exrun_owners=0, feature1=1)
        b = bytearray(reg_sora)
        b[0x50] ^= 1
        case('bad_sum', bytes(b), boosted=False, reg_state=-6, stub_state=1, stub_written='00000000', reg_slots=0)
        b = bytearray(reg_sora)
        struct.pack_into('<I', b, 0x3C, 0x00030000)
        case('too_new', bytes(b), boosted=False, reg_state=-7, stub_state=1)
        b = bytearray(reg_sora)
        b[0x40] = 32
        case('bad_row', resum(b), boosted=False, reg_state=-5, first_bad='20', stub_state=1)
        b = bytearray(reg_sora)
        struct.pack_into('<I', b, 0x0C, 0x7FFFFFF0)
        case('bad_section', bytes(b), boosted=False, reg_state=-8, stub_state=1)
        b = bytearray(reg_sora)
        aux_off = struct.unpack_from('<I', b, 0x28)[0]
        b[aux_off] = 40                         # aux record of an owner without a row
        case('bad_aux', resum(b), boosted=False, reg_state=-8, first_bad='a0000', stub_state=1, owners_tri=0)
        case('no_memory', reg_sora, env=dict(NOMEM='xtra_reg'), boosted=False, reg_state=-3, stub_state=1)
        case('no_xstb', reg_sora, win=windows('r4'), boosted=False, reg_state=2, stub_state=-1,
             stub_written='00000000', reg_slots=0)
        case('pilot_disc', reg_sora, win=windows('pilot'), boosted=False, reg_state=2, stub_state=-2,
             stub_written='00000000', reg_slots=0)
        w, t = windows()
        w[0x28 // 4] = 3 | 32 << 16
        case('xstb_v3', reg_sora, win=(w, t), boosted=False, reg_state=2, stub_state=-2, stub_written='00000000')
        w, t = windows()
        t[(p24.V2_ABI - TWIN) // 4] ^= 1
        case('abi_wrong', reg_sora, win=(w, t), boosted=False, reg_state=2, stub_state=-5, stub_written='00000000',
             reg_slots=0, abi_disc='%08x' % (p24.abi_hash(STUBS) ^ 1))
        case('tri2_disc', reg_sora, win=windows('v2'), boosted=False, reg_state=2, stub_state=-5,
             stub_written='00000000', reg_slots=0, abi_disc='%08x' % p24.abi_hash(p24.STUBS_V2))   # step-1 table
        w, t = windows()
        t[(p24.V2_FNPTR - TWIN) // 4 + 5] = fb_hi
        case('fnptr_outside', reg_sora, win=(w, t), boosted=False, reg_state=2, stub_state=-3, stub_written='00000000',
             first_bad='105', reg_slots=0)
        w, t = windows()
        t[(p24.V2_FNPTR - TWIN) // 4 + 0] = 0
        case('fnptr_zero', reg_sora, win=(w, t), reg_state=2, stub_state=2, stub_written='%08x' % (V2_WRITTEN & ~1))
        w, t = windows()
        w[(0x24 + 0x18 + 0x10) // 4] = 5
        case('reg_taken', reg_sora, win=(w, t), boosted=False, reg_state=2, stub_state=-4, warn=16,
             stub_written='00000000', reg_slots=0)
        s_noaux = sora()
        s_noaux['behaviours'] = {}
        case('no_aux_tri', registry.build([s_noaux]), reg_state=2, stub_state=2,   # no aux: EXRUN + HELM + reflect
             stub_written='%08x' % (sum(1 << n for n in (6, 7, 8, 9, 10, 12, 20)) | ITEM_BITS | SCALE_BITS),
             owners_tri=0, owners_ee=0, aux_rows=0, owners_reflect='10001', owners_helm=1, owners_shield=1)
        s_nodrain = sora()
        s_nodrain['fx'] = [x for x in s_nodrain['fx'] if x['effect'] != 'EX_DRAIN']
        case('no_crown_fx', registry.build([s_nodrain]), reg_state=2, stub_state=2, fx_count=3, owners_helm=0,
             stub_written='%08x' % (V2_WRITTEN & ~(1 << 6)), owners_shield=1)
        s_noshield = sora()
        s_noshield['fx'] = [x for x in s_noshield['fx'] if x['effect'] != 'REFLECT_POWER']
        case('no_shield_fx', registry.build([s_noshield]), reg_state=2, stub_state=2, fx_count=3, owners_helm=1,
             owners_shield=0, stub_written='%08x' % (V2_WRITTEN & ~(1 << 20)))
        case('reflect_disc', reg_sora, win=windows('v2r'), boosted=False, reg_state=2, stub_state=-5,
             stub_written='00000000', reg_slots=0, abi_disc='%08x' % p24.abi_hash(p24.STUBS_V2R))   # step-2 table
        case('no_reflect_feat', registry.build([sora(features=[f for f in sora()['row']['features']
                                                               if f != 'REFLECT_GUARD'])]),
             reg_state=2, stub_state=2, owners_reflect='10000',            # C2 still runs for EE_GUARD (Belt)
             stub_written='%08x' % (V2_WRITTEN & ~(1 << 8 | 1 << 10 | 1 << 12)))
        case('shield_disc', reg_sora, win=windows('v2s'), boosted=False, reg_state=2, stub_state=-5,
             stub_written='00000000', reg_slots=0, abi_disc='%08x' % p24.abi_hash(p24.STUBS_V2S))   # step-3 table
        case('no_item_owner', registry.build([sora(features=[f for f in sora()['row']['features'] if f != 'ITEM_OWNER'])]),
             reg_state=2, stub_state=2, stub_written='%08x' % (V2_WRITTEN & ~ITEM_BITS), owners_items=0)
        s_x = sora()
        del s_x['behaviours']['ex_page']
        case('no_ex_page', registry.build([s_x]), reg_state=2, stub_state=2, owners_pics_scale='10000',
             stub_written='%08x' % (V2_WRITTEN & ~PICID_BITS))
        s_x = sora()
        s_x['scale'] = []
        case('no_scale', registry.build([s_x]), reg_state=2, stub_state=2, owners_pics_scale=1, item_info='40004',
             stub_written='%08x' % (V2_WRITTEN & ~SCALE_BITS))
        s_x = sora()
        s_x['start'] = []
        case('no_start', registry.build([s_x]), reg_state=2, stub_state=2, owners_items=1, item_info='40400',
             stub_written='%08x' % (V2_WRITTEN & ~START_BITS))
        b = bytearray(reg_sora)
        b[struct.unpack_from('<I', b, 0x10)[0] + 1] |= 0x40         # item_owner byte of 679: bit 6
        case('bad_item_owner', resum(b), boosted=False, reg_state=-8, first_bad='b0001', stub_state=1)
        kv = case('two_rows', registry.build([sora(), t34]), reg_state=2, reg_rows=2, reg_slots=2, stub_state=2,
                  stub_written='%08x' % V2_WRITTEN, exrun_owners=1, feature1=1, api_count=2, owners_tri=1,
                  flag_ranges='c0004')            # test34's gate flags 889 (Encounter Voice pool) and 3200
        ok.append(kv['franges'] == [(888, 2), (925, 1), (1263, 8), (3200, 1)] and kv['eboot'][9] == '00000004')
        print('two_rows ranges %s  %s' % ('PASS' if ok[-1] else 'FAIL', kv['franges']))
        # P2.3 flag-range list (engine 2.5.0): bad lists are a bad section (first_bad 0xC0000 | index), nothing published
        fr_off = struct.unpack_from('<I', reg_sora, 0x20)[0]
        for lab, k, word, fb in (('fr_overlap', 1, 888 | 2 << 16, 'c0001'), ('fr_unsorted', 1, 800 | 1 << 16, 'c0001'),
                                 ('fr_empty', 0, 888, 'c0000'), ('fr_past', 2, 5119 | 2 << 16, 'c0002')):
            b = bytearray(reg_sora)
            if lab == 'fr_overlap':
                struct.pack_into('<I', b, fr_off, 888 | 40 << 16)          # 888..927 overlaps 925
            else:
                struct.pack_into('<I', b, fr_off + 4 * k, word)
            case(lab, resum(b), boosted=False, reg_state=-8, first_bad=fb, stub_state=1, reg_slots=0)
        b = bytearray(reg_sora)
        struct.pack_into('<H', b, 0x26, 383)                        # a 2.4.x file's flag_bits field
        case('fr_old_header', resum(b), boosted=False, reg_state=-8, stub_state=1, reg_slots=0)
        b = bytearray(reg_sora)
        struct.pack_into('<I', b, 0x3C, 0x00020400)                  # an old (2.4.0) min engine: still loads
        case('fr_min_240', resum(b), reg_state=2, stub_state=2, stub_written='%08x' % V2_WRITTEN)
        s_nf = sora()
        s_nf['flags'] = [dict(f, gate=False) for f in s_nf['flags']]
        kv = case('no_gate_flags', registry.build([s_nf]), reg_state=2, stub_state=2, stub_written='%08x' % V2_WRITTEN,
                  flag_ranges=0)
        ok.append(kv['eboot'][8] == '00000000' and kv['eboot'][9] == '00000000')
        print('no_gate_flags   %s  FLAG_PTR=%s FLAG_N=%s (not published)' % ('PASS' if ok[-1] else 'FAIL',
                                                                             kv['eboot'][8], kv['eboot'][9]))
        rows = ie.rows_from_file(os.path.join(HERE, 'p14_rows.json'), disc_info)
        good = [dict(hash=r['hash'], sector=r['sector'], size=r['size'], override=r['override'], path=r['path'])
                for r in rows]
        case('idx_and_reg', reg_sora, idx=xidx.build(good), state=2, reg_state=2, stub_state=2,
             stub_written='%08x' % V2_WRITTEN)
        case('idx_no_reg', None, idx=xidx.build(good), boosted=False, state=2, reg_state=-1, stub_state=1)

        # ---- part 2: C behaviours vs R4 asm
        r4 = r4_words(src)
        ok.append(c4_check(r4))
        d = os.path.join(tmp, 'beh')
        os.mkdir(d)
        w, t = windows()
        open(os.path.join(d, 'eboot.bin'), 'wb').write(struct.pack('<128I', *w))
        open(os.path.join(d, 'tri.bin'), 'wb').write(struct.pack('<576I', *t))
        open(os.path.join(d, 'EXTRA.REG'), 'wb').write(reg_sora)
        for scn in scenarios():
            sp = os.path.join(d, scn.name + '.scn')
            open(sp, 'w').write(scn.text())
            res = run_beh(exe, sp, d)
            c_out = res.stdout.splitlines()
            head = c_out[0] if c_out else ''
            c_out = c_out[1:]
            try:
                a_out = run_asm(scn, r4)
            except Exception as e:  # noqa: BLE001
                a_out = ['EMULATOR ERROR %s' % e]
            same = res.returncode == 0 and c_out == a_out
            ncall = sum(1 for x in a_out if x.startswith('G '))
            first = next((i for i, (x, y) in enumerate(zip(c_out, a_out)) if x != y), min(len(c_out), len(a_out)))
            print('beh %-12s %s  %d game calls, %d lines%s' % (
                scn.name, 'IDENTICAL' if same else 'DIFFER', ncall, len(a_out),
                '' if same else '  (rc %d %s) first diff line %d:\n    C:   %s\n    asm: %s' % (
                    res.returncode, head, first, c_out[first] if first < len(c_out) else '<end>',
                    a_out[first] if first < len(a_out) else '<end>')))
            ok.append(same)
            if not same and os.environ.get('KEEP'):
                open(os.path.join(ROOT, 'dumps', 'hosttest-%s.c.txt' % scn.name), 'w').write('\n'.join(c_out) + '\n')
                open(os.path.join(ROOT, 'dumps', 'hosttest-%s.asm.txt' % scn.name), 'w').write('\n'.join(a_out) + '\n')
            if os.environ.get('SHOW') == scn.name:
                print('\n'.join(a_out))
        ok += c_only_checks(exe, d)
        ok += c_only_items(exe, d)
        ok += plant_checks(tmp, d, r4)
        print('host test v2: %d/%d PASS' % (sum(ok), len(ok)))
        sys.exit(0 if all(ok) else 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
