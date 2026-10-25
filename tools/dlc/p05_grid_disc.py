"""P0.5 runtime probe disc: make the character-select grid show an 8th cell in the bottom row (slot 33).

Phase-0 throwaway test disc only (never a release base). One overlay word, nothing else:
  menu overlay FUN_08a84fd4 (grid builder), mode-0 branch
  0x08A85184: the branch to 0x08A8522C (taken when a0 != a1)  ->  nop (00000000)
  = "add the -3 cell (icon_delete) even when obj+0xC != 1". In every mode-0 grid (Quick Battle player side,
  main-menu character select variants 1/3, ...) the list then holds 32 fighters + random(-2) + (-3) = 34 entries
  -> bottom row = slots 26..33 = 8 cells, the 8th at locator (316, 230) (column 9). The delay-slot word
  (the s7 update at 0x08A85188) still runs, so the list bookkeeping is unchanged.
What it proves at runtime: the 34th cell sprite draws at column 9, the cursor reaches it (and wraps), nothing else in
the screen moves. Do NOT press X on the new cell (a -3 entry in a mode-0 grid is not a fighter; hover only).

  python3 -I tools/dlc/p05_grid_disc.py [--dry] [SRC] [OUT]
     SRC default dumps/ULUS10566-test338-voicesloud.iso, OUT default dumps/ULUS10566-p05-grid.iso
Guards: refuses OUT == SRC, OUT == dumps/ULUS10566.iso, or an OUT that exists and is not already a p05 disc;
copies SRC -> OUT (cp --reflink=auto) only when OUT is missing; checks the original word (or the patched word on
re-run) and the surrounding words by sha256 before writing (the game's words are not in this file); --dry writes nothing. Re-runnable.
"""
import hashlib
import os
import struct
import subprocess
import sys

SECTOR = 0x800
MENU_SECTOR, MENU_VA, MENU_OFF = 185056, 0x089DD4C0, 0x54
SITE = 0x08A85184
NEW = 0x00000000                     # our word: nop
CONTEXT_VAS = (0x08A85180, 0x08A85188, 0x08A8518C, 0x08A85190)   # unchanged neighbours (0x08A85188 = delay slot)
# the game's own words are checked by sha256 (little-endian u32 in address order), not published
OLD_SHA256 = 'b455553fa255cc58e5d7e5ff52b17c5a9acaac89de548235db14b05e4483f172'       # the site word
CONTEXT_SHA256 = '480015b78d2c0455848829a0696eefe58d5caf16f7b9b8a2240764ded4561a4c'   # CONTEXT_VAS words
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../..'))


def iso_off(va):
    return MENU_SECTOR * SECTOR + va - MENU_VA + MENU_OFF


def word(f, va):
    f.seek(iso_off(va))
    return struct.unpack('<I', f.read(4))[0]


def sha_words(ws):
    """sha256 of u32 words (little-endian, in the given order): how the game's own words are checked here."""
    return hashlib.sha256(struct.pack('<%dI' % len(ws), *ws)).hexdigest()


def is_old(w):
    return sha_words([w]) == OLD_SHA256


def ctx_ok(f):
    return sha_words([word(f, va) for va in CONTEXT_VAS]) == CONTEXT_SHA256


def main():
    args = [a for a in sys.argv[1:] if a != '--dry']
    dry = '--dry' in sys.argv
    src = os.path.abspath(args[0] if args else os.path.join(ROOT, 'dumps/ULUS10566-test338-voicesloud.iso'))
    out = os.path.abspath(args[1] if len(args) > 1 else os.path.join(ROOT, 'dumps/ULUS10566-p05-grid.iso'))
    clean = os.path.join(ROOT, 'dumps/ULUS10566.iso')
    if out in (src, clean) or not os.path.basename(out).startswith('ULUS10566-p05'):
        sys.exit('refusing to write %s (must be a new ULUS10566-p05*.iso, not the source or the clean dump)' % out)
    with open(src, 'rb') as f:
        w = word(f, SITE)
        ok = ctx_ok(f)
    if not is_old(w) or not ok:
        sys.exit('source %s: site word / context words are not the expected original (sha256 check)' % src)
    old = w
    if os.path.exists(out):
        with open(out, 'rb') as f:
            w2 = word(f, SITE)
            ok2 = ctx_ok(f)
        if not ok2 or not (is_old(w2) or w2 == NEW):
            sys.exit('%s exists and is not a p05 grid disc (word %08X); not touching it' % (out, w2))
        if w2 == NEW:
            print('%s: already patched (0x%08X = %08X)' % (out, SITE, NEW))
            return
    elif dry:
        print('[dry] would copy %s -> %s' % (src, out))
    else:
        subprocess.run(['cp', '--reflink=auto', src, out], check=True)
        print('copied %s -> %s' % (src, out))
    if dry:
        print('[dry] would write 0x%08X: %08X -> %08X at ISO offset 0x%X' % (SITE, old, NEW, iso_off(SITE)))
        return
    with open(out, 'r+b') as f:
        assert is_old(word(f, SITE))
        f.seek(iso_off(SITE))
        f.write(struct.pack('<I', NEW))
    with open(out, 'rb') as f:
        assert word(f, SITE) == NEW
    print('%s: 0x%08X %08X -> %08X (grid builder always adds the -3 cell in mode 0)' % (out, SITE, old, NEW))


if __name__ == '__main__':
    main()
