"""P2.14 (notes/phase2/P2.14-picture-pool.md): the BIGGER MENU PICTURE POOL, EBOOT side (engine package 2.7.0).

In plain words: every menu screen draws its pictures through small "picture objects" (20 bytes each). The game keeps
exactly 270 of them in one ring (a list that wraps around) inside its menu manager. With Sora installed Quick Battle
needs 268 of them; a second fighter with its own pictures ran out and the game crashed (P2.9). Engine 2.7.0's module
(EXTRA.PRX, tools/pkg/engine/extra/pool/) makes 256 more objects at boot and leaves their address in two spare words
of the engine's REG block (POOL_HEAD 0x089A8B4C, POOL_LAST 0x089A8B50; 0 on the disc). These EBOOT words, at the end
of the menu-manager set-up FUN_088CE968 (boot only, after the module has started), splice the extra objects into the
ring right after the 270th one. Without the module (or with an older one) POOL_HEAD is 0 and the ring is exactly the
game's own: vanilla behaviour, 270 objects.

The ring (FUN_088CE968, menu manager s0 = 0x08B87E7C): 270 nodes {u32 object, u32 next} at +0xEBD4, objects at
+0xF444, free head +0x1095C, tail +0x10960, node 270's next at +0xF440 (= s4 = node 1: a closed ring). Allocation
(FUN_088D01E4 / FUN_088D2980 / FUN_088DAE0C): object = head->object, head->object = 0, head = head->next. Free
(FUN_088D0370 / FUN_088D0A1C / FUN_088D0B2C / FUN_088D01E4 / FUN_088D2980 / FUN_088DAE0C): tail->object = object,
tail = tail->next. No site counts, indexes or bounds-checks the nodes, so a longer ring needs no other change.

Edit (in place, 18 words 0x088CEC3C-0x088CEC83 of FUN_088CE968; old = clean, read from the player's clean EBOOT and
checked by sha256): the game's 18 words compute the manager + 0x10000 address again before each of its six stores; our
words compute it once, keep the same six stores, add the 7-word splice and end with 4 nops (our code, mips_asm source in
site_asm()):
    a0 = manager + 0x10000
    head = tail = node 1                           (same stores as the game)
    the three hook pointers = 0                    (same stores as the game)
    a2 = POOL_HEAD, a3 = POOL_LAST                 module chain (0 = none)
    if a2: chain's last next = node 1, s4 = chain
    node 270's next = s4                           (the game stores node 1 there)
Registers: a0-a3 and s4 only (s4 is restored by the epilogue and not read again; a1-a3 are reloaded before use).
No stack, no call, no new cave.

  python3 -I tools/pkg/engine/patches/p214_pool.py --print [--clean ISO]      the edits (old = clean words)
  python3 -I tools/pkg/engine/patches/p214_pool.py --json OUT [--clean ISO]    the patch document (engine package format)
Read only on every disc. The words are checked against the clean dump before anything is returned.
"""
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

SITE_ID = 'picture_pool_splice'   # owner_tables.json code-site id (the capacity entry is menu_picture_pool)
SITE_LO, SITE_HI = 0x088CEC3C, 0x088CEC84          # FUN_088CE968: the ring-pointer stores (18 words)
POOL_HEAD, POOL_LAST = 0x089A8B4C, 0x089A8B50      # XSTB + 0x28 / + 0x2C (REG block reserved words, 0 on disc)
CLEAN_SHA256 = '59b4f113c986fb22d28e465cad15afef5f38c463f501798b5054cfe3314034a9'   # the 18 clean words (F9: not stored;
#                                                   read from the clean EBOOT and checked, gamewords.digest)
MODULE_CHECK = (0x088CEC58, 0x3C05089B, 0x8CA68B4C)  # the 2 words engine 2.7.0's module looks for (v2_pool.c)


def lo(va):
    return (va & 0xFFFF) - 0x10000 if va & 0x8000 else va & 0xFFFF


def site_asm():
    assert POOL_HEAD >> 16 == POOL_LAST >> 16 == 0x089A and POOL_HEAD & 0x8000
    return ['lui a0,0x1', 'addu a0,s0,a0',
            'sw s4,%d(a0)' % 0x95C, 'sw s4,%d(a0)' % 0x960,
            'sw zero,%d(a0)' % 0x964, 'sw zero,%d(a0)' % 0x968, 'sw zero,%d(a0)' % 0x96C,
            'lui a1,0x%x' % ((POOL_HEAD + 0x8000) >> 16), 'lw a2,%d(a1)' % lo(POOL_HEAD),
            'beq a2,zero,L', 'lw a3,%d(a1)' % lo(POOL_LAST),
            'sw s4,4(a3)',
            'or s4,a2,zero',
            'L:', 'sw s4,%d(a0)' % (0xF440 - 0x10000),
            'nop', 'nop', 'nop', 'nop']


def site_words(lines=None):
    w = asm(lines or site_asm(), SITE_LO)
    if len(w) != (SITE_HI - SITE_LO) // 4:
        raise SystemExit('picture-pool words: %d, the site has %d' % (len(w), (SITE_HI - SITE_LO) // 4))
    return w


def clean_eboot(clean_path=None):
    import p28_plan as PL
    imgs, _ = PL.images(clean_path or os.path.join(ROOT, 'dumps/ULUS10566.iso'))
    return imgs['EBOOT']


def clean_words(eboot=None):
    """the 18 clean words of the site, read from the clean EBOOT (bytes, base) and checked by sha256"""
    import gamewords as GW
    data, base = eboot or clean_eboot()
    got = tuple(struct.unpack_from('<I', data, va - base)[0] for va in range(SITE_LO, SITE_HI, 4))
    if GW.digest(got) != CLEAN_SHA256:
        raise SystemExit('0x%08X: not the clean FUN_088CE968 ring stores' % SITE_LO)
    return got


def __getattr__(name):                    # CLEAN: the old module-level tuple (tests), read from the clean dump on use
    if name == 'CLEAN':
        return clean_words()
    raise AttributeError(name)


def edits(eboot=None, lines=None):
    """-> list of {image, va, old, new} (old = clean words), checked against the clean EBOOT (bytes, base)"""
    got = clean_words(eboot)
    new = site_words(lines)
    a, w0, w1 = MODULE_CHECK
    if (new[(a - SITE_LO) // 4], new[(a - SITE_LO) // 4 + 1]) != (w0, w1) and lines is None:
        raise SystemExit('the module check words (v2_pool.c POOL_SITE_W0/W1) are not where the module looks')
    return [{'image': 'EBOOT', 'va': '0x%08x' % (SITE_LO + 4 * i), 'old': '0x%08x' % o, 'new': '0x%08x' % n}
            for i, (o, n) in enumerate(zip(got, new)) if o != n]


def doc(eboot=None):
    return {'format_version': '1.1', 'site': SITE_ID, 'set': 'engine', 'layouts': ['C'],
            'note': ('P2.14 bigger menu picture pool (tools/pkg/engine/patches/p214_pool.py): FUN_088CE968 splices the '
                     'module\'s extra picture objects (POOL_HEAD 0x089A8B4C / POOL_LAST 0x089A8B50, engine 2.7.0) into '
                     'the menu manager ring after its 270th node; POOL_HEAD 0 = the vanilla ring; old = clean words'),
            'edits': edits(eboot)}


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
