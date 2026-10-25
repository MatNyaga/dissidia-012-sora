"""P2.8 step E6 / P2.9 (notes/phase2/P2.9-build.md): the VISIBILITY GATE on the two unlock walkers.

In plain words: the game builds its "which fighters can I pick" lists from the unlock table (EBOOT 0x089D7BE0, one
20-byte row per fighter: owner, unlock flag, ...). A package fighter (owner 33 or 34) has a row there because the
installer wrote one. If the engine module (DATA/MODULE/EXTRA.PRX) or the registry file (DATA/EXTRA.REG) is missing or
refused on a player's console, that row would still list the fighter, and picking it would run vanilla code on a
fighter the vanilla game does not know (a "half fighter": wrong names, missing files, possible crash on hardware).
The gate makes listing a registry question: an owner >= 33 is listed only when the registry has a row for exactly
that owner (REG_ROW(owner) != 0 and row byte 0 == owner). Vanilla owners (< 33) are never touched. With no module or
no registry REG_COUNT is 0, REG_ROW returns 0, and the lists are exactly vanilla.

Engine-base code (no owner number, no fighter): two 2-word hooks + 32 words in the dead jump table (EBOOT
0x089D1FB4-0x089D2034; the last 20 of its 52 words stay clean). List builders only (not per frame).
  FUN_088D5AC8 (list builder: QB / select grids, Customization, assist pickers ...)
    0x088D5C14  beq a1,zero,0x088D5C40 / nop   ->  jal GATE_A / nop     (a0 = owner, a1 = 1 when unlocked)
  FUN_088D5CE8 (unlocked-owner bit mask)
    0x088D5DD8  beq t0,zero,0x088D5DEC / nop   ->  jal GATE_B / nop     (a2 = owner, t0 = 1 when unlocked, a0 = 1)
  GATE_A / GATE_B: not unlocked -> skip (as vanilla); owner < 33 -> listed (as vanilla); else REG_ROW (EBOOT
  0x089A8B60: a0 = owner -> v0 = row or 0; clobbers at, v0 only) and the row's owner byte must equal the owner.
  Registers: only at, v0 and one dead temporary (t0 in A, t3 in B) change; GATE_B puts the loop constant a0 = 1 back.
  No stack use (asm leaf + a leaf asm call): the 16-byte stack rule does not apply.
The second branch of both walkers (link-play lists from FUN_08900C90) is not gated (not tested in this project).

  python3 -I tools/pkg/engine/patches/p29_gate.py --print [--clean ISO]      the edits (old = clean words)
  python3 -I tools/pkg/engine/patches/p29_gate.py --json OUT [--clean ISO]    the patch document (engine package format)
Read only on every disc. The words are checked against the clean dump before anything is returned.
"""
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
sys.dont_write_bytecode = True
for _p in (os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/pkg')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from mips_asm import asm  # noqa: E402

SITE_ID = 'visibility_gate'
REG_ROW = 0x089A8B60                    # XSTB REG_ROW (p24_stubs.reg_row_words): a0 owner -> v0 row / 0
SITE_A, SKIP_A = 0x088D5C14, 0x088D5C40
SITE_B, SKIP_B = 0x088D5DD8, 0x088D5DEC
CLEAN_A = (0x10A0000A, 0x00000000)      # vanilla: skip the row (on to 0x088D5C40) when a1 is 0
CLEAN_B = (0x11000004, 0x00000000)      # vanilla: skip (on to 0x088D5DEC) when t0 is 0
CAVE_LO, CAVE_HI = 0x089D1FB4, 0x089D2084   # the dead jump table (52 words); p24_stubs FREE_RANGES 'SCALE_JT'
GATE_A = CAVE_LO
FIRST_PKG = -33                         # owner - 33: < 0 = vanilla owner (same constant as REG_ROW)


def gate_a():
    return ['beq a1,zero,A_SKIP', 'addiu at,a0,%d' % FIRST_PKG,
            'bltz at,A_BACK', 'move t0,ra',
            'jal 0x%08x' % REG_ROW, 'nop',
            'move ra,t0',
            'beq v0,zero,A_SKIP', 'nop',
            'lbu v0,0(v0)',
            'bne v0,a0,A_SKIP', 'nop',
            'A_BACK:', 'jr ra', 'nop',
            'A_SKIP:', 'j 0x%08x' % SKIP_A, 'nop']


def gate_b():
    return ['beq t0,zero,B_SKIP', 'addiu at,a2,%d' % FIRST_PKG,
            'bltz at,B_BACK', 'move t3,ra',
            'jal 0x%08x' % REG_ROW, 'move a0,a2',
            'move ra,t3',
            'beq v0,zero,B_SKIP', 'ori a0,zero,1',
            'lbu v0,0(v0)',
            'bne v0,a2,B_SKIP', 'nop',
            'B_BACK:', 'jr ra', 'nop',
            'B_SKIP:', 'j 0x%08x' % SKIP_B, 'nop']


def cave_words(a=None, b=None):
    wa = asm(a or gate_a(), GATE_A)
    gb = GATE_A + 4 * len(wa)
    wb = asm(b or gate_b(), gb)
    return wa + wb, gb


def site_words(gb):
    return {SITE_A: tuple(asm(['jal 0x%08x' % GATE_A, 'nop'], SITE_A)),
            SITE_B: tuple(asm(['jal 0x%08x' % gb, 'nop'], SITE_B))}


def clean_eboot(clean_path=None):
    sys.path.insert(0, os.path.join(ROOT, 'tools/pkg'))
    import p28_plan as PL
    imgs, _ = PL.images(clean_path or os.path.join(ROOT, 'dumps/ULUS10566.iso'))
    return imgs['EBOOT']


def edits(eboot=None, a=None, b=None):
    """-> list of {image, va, old, new} (old = clean words), checked against the clean EBOOT (bytes, base)"""
    data, base = eboot or clean_eboot()

    def w(va):
        return struct.unpack_from('<I', data, va - base)[0]
    cave, gb = cave_words(a, b)
    if CAVE_LO + 4 * len(cave) > CAVE_HI:
        raise SystemExit('gate code %d words > the dead jump table' % len(cave))
    for va, want in ((SITE_A, CLEAN_A), (SITE_B, CLEAN_B)):
        got = (w(va), w(va + 4))
        if got != want:
            raise SystemExit('0x%08X: %08x %08x is not the clean walker branch (%08x %08x)' % (va, got[0], got[1], *want))
    out = []
    for va, words in sorted(site_words(gb).items()):
        for i, nw in enumerate(words):
            out.append((va + 4 * i, w(va + 4 * i), nw))
    for i, nw in enumerate(cave):
        out.append((CAVE_LO + 4 * i, w(CAVE_LO + 4 * i), nw))
    return [{'image': 'EBOOT', 'va': '0x%08x' % va, 'old': '0x%08x' % old, 'new': '0x%08x' % new}
            for va, old, new in out if old != new]


def doc(eboot=None):
    return {'format_version': '1.1', 'site': SITE_ID, 'set': 'engine', 'layouts': ['C'],
            'note': ('E6 visibility gate (tools/pkg/engine/patches/p29_gate.py): the unlock walkers FUN_088D5AC8 / '
                     'FUN_088D5CE8 list an owner >= 33 only with a registry row of that owner; old = clean words'),
            'edits': sorted(edits(eboot), key=lambda e: int(e['va'], 16))}


def main():
    a = sys.argv[1:]
    clean = a[a.index('--clean') + 1] if '--clean' in a else None
    if '--print' in a:
        for e in edits(clean_eboot(clean)):
            print('%s %s %s -> %s' % (e['image'], e['va'], e['old'], e['new']))
        return 0
    if '--json' in a:
        import pkgformat as P
        out = a[a.index('--json') + 1]
        with open(out, 'wb') as f:
            f.write(P.canon_bytes(doc(clean_eboot(clean))))
        print('wrote %s' % out)
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
