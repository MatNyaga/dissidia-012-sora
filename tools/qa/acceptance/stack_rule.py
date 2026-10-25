"""P2.10 acceptance item A13: the 16-byte stack rule of an EXTRA.PRX module, checked statically (READ-ONLY).

  python3 -I tools/qa/acceptance/stack_rule.py DISC.iso|MODULE.prx [--json OUT.json]
  python3 -I tools/qa/acceptance/stack_rule.py --selftest

Why (notes/dlc.md §F 15, notes/phase2/P2.4-tri.md §8): psp-gcc's EABI keeps sp only 8-byte aligned, the game keeps
VFPU vectors / matrices on its stack and stores them with sv.q (needs 16). Module C that called game code with
sp = 8 mod 16 froze PPSSPP's JIT forever on dumps/ULUS10566-P24-tri.iso (and is an address error on hardware).
Rule: every call from module code into game code goes through an aligning thunk (beh.c GFN -> gt_<addr>:
`move v1,sp / addiu sp,-32 / addiu at,zero,-16 / and sp,sp,at / ... jalr at`); vectors never on the module's stack.

What is checked in the module's .text (the PRX from DATA/MODULE/EXTRA.PRX of a disc, or a .prx file):
  G1  every `jalr rX` whose rX was built from a constant (lui + addiu/ori, up to 16 words back) that lies in game space
      0x08800000-0x0A000000 must have `and sp,sp,rY` within the 10 words before it (= the thunk's re-alignment).
      Exception (exact word pattern, not an address): the v1 file-lookup trampoline xidx_tramp
      (`addiu sp,-16 / sw ra,0(sp) / lui t9,0x0887 / ori t9,t9,0x1288 / jalr t9`) - it is entered from the game's own
      hook at 0x08871420 on the game's stack (16-aligned) with a 16-byte frame, never from C.
  G2  every `jal` that has no R_MIPS_26 relocation (= an absolute target) into game space: same rule as G1.
  V1  no VFPU quad load / store (lv.q / sv.q, also lvl/lvr/svl/svr.q) with base register sp in module code.
  INFO: calls through registers loaded from memory (vanilla[n] fallbacks, function pointers) cannot be proven
        statically; they are counted, not judged (asm wrappers keep 16-multiple frames by review + host tests).
Exit 0 = PASS (or no module on the disc: n/a, printed), 1 = FAIL, 2 = cannot read.
"""
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../..'))
GAME_LO, GAME_HI = 0x08800000, 0x0A000000
SP = 29
R_MIPS_26 = 4
SHT_PRXRELOC = 0x700000A0
SHT_REL = 9
# the v1 xidx trampoline head (tools/pkg/engine/extra/extra.c xidx_tramp), up to and including its jalr
XIDX_TRAMP = (0x27BDFFF0, 0xAFBF0000, 0x3C190887, 0x37391288, 0x0320F809)
VFPU_QUAD = {0x36: 'lv.q', 0x3E: 'sv.q', 0x35: 'lvl/lvr.q', 0x3D: 'svl/svr.q'}


def prx_bytes(path):
    """-> (bytes or None, source text). A .prx/.elf file is read as is; anything else is an ISO (EXTRA.PRX)."""
    if not path.lower().endswith('.iso'):
        return open(path, 'rb').read(), path
    sys.path.insert(0, os.path.join(ROOT, 'tools/pkg/engine'))
    import isolib
    with open(path, 'rb') as f:
        try:
            ext = isolib.find_file(f, ['PSP_GAME', 'USRDIR', 'DATA', 'MODULE'], b'EXTRA.PRX')
        except ValueError:
            ext = None
        if not ext:
            return None, '%s: no DATA/MODULE/EXTRA.PRX' % path
        return isolib.read_at(f, ext[0] * isolib.SECTOR, ext[1]), '%s:EXTRA.PRX' % path


def sections(b):
    if b[:4] != b'\x7fELF':
        raise ValueError('not an ELF')
    shoff, = struct.unpack_from('<I', b, 0x20)
    shnum, shstr = struct.unpack_from('<HH', b, 0x30)
    if not shoff or not shnum:
        return {}
    secs = [struct.unpack_from('<10I', b, shoff + 40 * i) for i in range(shnum)]
    so = secs[shstr][4]
    out = {}
    for i, s in enumerate(secs):
        end = b.index(b'\0', so + s[0])
        out[b[so + s[0]:end].decode('latin-1')] = (i,) + s
    return out


def text_and_relocs(b):
    """-> (text base VA, text bytes, set of text offsets carrying an R_MIPS_26 relocation)"""
    secs = sections(b)
    if '.text' in secs:
        idx, _, _, _, addr, off, size = secs['.text'][:7]
        text = b[off:off + size]
        rel26 = set()
        for name, s in secs.items():
            i, _, typ, _, _, roff, rsize, _, info = s[:9]
            if typ in (SHT_PRXRELOC, SHT_REL) and info == idx:
                for k in range(0, rsize - 7, 8):
                    r_off, r_info = struct.unpack_from('<II', b, roff + k)
                    if r_info & 0xFF == R_MIPS_26:
                        rel26.add(r_off - addr)
        return addr, text, rel26
    phoff, = struct.unpack_from('<I', b, 0x1C)       # no section headers: first executable PT_LOAD, no reloc info
    phnum, = struct.unpack_from('<H', b, 0x2C)
    for k in range(phnum):
        ty, off, va, _, filesz, _, flags, _ = struct.unpack_from('<8I', b, phoff + 32 * k)
        if ty == 1 and flags & 1:
            return va, b[off:off + filesz], None
    raise ValueError('no .text / executable segment')


def const_of(words, i, reg, depth=0):
    """value REG holds at index i when it was built from constants in the 32 words before (lui, then addiu / ori,
    possibly through another register or a move), or None (loaded from memory, argument, unknown)"""
    if reg == 0:
        return 0
    for j in range(i - 1, max(-1, i - 33), -1):
        w = words[j]
        op, rs, rt, rd = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31
        if op == 0x0F and rt == reg:
            return (w & 0xFFFF) << 16
        if op in (0x09, 0x0D) and rt == reg:
            if depth > 3:
                return None
            b = const_of(words, j, rs, depth + 1)
            if b is None:
                return None
            imm = w & 0xFFFF
            return ((b + (imm - 0x10000 if imm & 0x8000 else imm)) if op == 0x09 else (b | imm)) & 0xFFFFFFFF
        if op == 0 and rd == reg and (w & 63) in (0x21, 0x25) and rt == 0:     # move reg, rs (addu / or with zero)
            return const_of(words, j, rs, depth + 1) if depth <= 3 else None
        if rt == reg and (0x08 <= op <= 0x0F or 0x20 <= op <= 0x27 or op == 0x30):     # other I-type write of reg
            return None
        if op == 0 and rd == reg and (w & 63) not in (0x08, 0x09):                     # R-type write of reg
            return None
    return None


def load_layout(sha):
    """symbol list [(offset, name)] of a known module (tools/pkg/engine/extra/**/<name>.layout next to its .prx), or None"""
    import glob
    for prx in glob.glob(os.path.join(ROOT, 'tools/pkg/engine/extra/**/*.prx'), recursive=True):
        if hashlib.sha256(open(prx, 'rb').read()).hexdigest() != sha:
            continue
        lay = prx[:-4] + '.layout'
        if os.path.exists(lay):
            syms = []
            for ln in open(lay):
                p = ln.split()
                if len(p) == 3 and p[1] in ('T', 't'):
                    syms.append((int(p[0], 16), p[2]))
            return sorted(syms)
    return None


def func_of(syms, off):
    best = None
    for o, n in syms or ():
        if o <= off:
            best = n
        else:
            break
    return best


ASM_WRAPPER = ('wrap_', 'xidx_tramp', 'gt_')


def aligned_before(words, i):
    for j in range(max(0, i - 10), i):
        w = words[j]
        if w >> 26 == 0 and (w & 63) == 0x24 and ((w >> 11) & 31) == SP and ((w >> 21) & 31) == SP:
            return True
    return False


def is_xidx_tramp(words, i):
    n = len(XIDX_TRAMP)
    return i >= n - 1 and tuple(words[i - n + 1:i + 1]) == XIDX_TRAMP


def check_text(base, text, rel26=None, syms=None):
    words = struct.unpack('<%dI' % (len(text) // 4), text[:len(text) // 4 * 4])
    res = dict(game_calls=0, thunked=0, allowed=[], violations=[], indirect=0, vq_on_sp=[], abs_jal=0, tail_jumps=0,
               text_words=len(words), relocs_known=rel26 is not None, symbols=syms is not None)
    for i, w in enumerate(words):
        op = w >> 26
        at = base + 4 * i
        if op in VFPU_QUAD and ((w >> 21) & 31) == SP:
            res['vq_on_sp'].append(dict(at='0x%x' % at, word='%08x' % w, op=VFPU_QUAD[op]))
        target, tail = None, False
        if op == 0 and (w & 63) in (0x08, 0x09):          # jr / jalr rs
            rs = (w >> 21) & 31
            if rs == 31:
                continue                                  # return
            tail = (w & 63) == 0x08
            target = const_of(words, i, rs)
            if target is None:
                res['indirect'] += 1
                continue
        elif op in (2, 3) and rel26 is not None and 4 * i not in rel26:   # j / jal without relocation = absolute
            target, tail = (w & 0x03FFFFFF) << 2, op == 2
            res['abs_jal'] += 1
        if target is None or not GAME_LO <= target < GAME_HI:
            continue
        fn = func_of(syms, at)
        if tail:
            # a tail jump keeps the CURRENT sp: fine from an asm wrapper entered on the game's stack (it jumps back to
            # the vanilla continuation), not from C (a sibling call from a C frame = the P24-tri G_VOICE case)
            res['tail_jumps'] += 1
            if fn and fn.startswith(ASM_WRAPPER):
                res['allowed'].append(dict(at='0x%x' % at, target='0x%08x' % target,
                                           why='tail jump back to game code from asm wrapper %s (game stack)' % fn))
            else:
                res['violations'].append(dict(at='0x%x' % at, target='0x%08x' % target, word='%08x' % w,
                                              why='tail jump into game code from %s: sp not proven 16-byte aligned' %
                                              (fn or 'code without a symbol (unknown module: no .layout)')))
            continue
        res['game_calls'] += 1
        if aligned_before(words, i):
            res['thunked'] += 1
        elif is_xidx_tramp(words, i):
            res['allowed'].append(dict(at='0x%x' % at, target='0x%08x' % target,
                                       why='xidx_tramp (v1 file-lookup trampoline, game stack, 16-B frame)'))
        else:
            res['violations'].append(dict(at='0x%x' % at, target='0x%08x' % target, word='%08x' % w,
                                          why='game call without a 16-byte sp re-alignment before it%s' %
                                          (' (in %s)' % fn if fn else '')))
    res['verdict'] = 'FAIL' if res['violations'] or res['vq_on_sp'] else 'PASS'
    return res


def check(path):
    b, src = prx_bytes(path)
    if b is None:
        return dict(source=src, verdict='N/A', reason='no module on this disc')
    base, text, rel26 = text_and_relocs(b)
    sha = hashlib.sha256(b).hexdigest()
    r = check_text(base, text, rel26, load_layout(sha))
    r.update(source=src, module_sha256=sha, module_size=len(b))
    return r


def summary(r):
    if r['verdict'] == 'N/A':
        return 'N/A (%s)' % r['reason']
    s = ('%s: module %s… %d text words (%s); game calls %d (thunked %d), tail jumps into game %d, allowed %d, '
         'VIOLATIONS %d; lv/sv.q on sp %d; register calls not judged %d' % (
             r['verdict'], r['module_sha256'][:8], r['text_words'], 'symbols from its .layout' if r['symbols'] else
             'no symbols: unknown module', r['game_calls'], r['thunked'], r['tail_jumps'], len(r['allowed']),
             len(r['violations']), len(r['vq_on_sp']), r['indirect']))
    return s


def _asm_thunk(addr):
    hi, lo = (addr + 0x8000) >> 16 & 0xFFFF, addr & 0xFFFF
    return [0x03A01825, 0x27BDFFE0, 0x2401FFF0, 0x03A1E824, 0xAFA30010, 0xAFBF0014,
            0x3C010000 | hi, 0x24210000 | lo, 0x0020F809, 0, 0x8FBF0014, 0x03E00008, 0x8FBD0010]


def _asm_direct(addr):                       # what psp-gcc made on P24-tri: lui v0 / addiu v0 / jalr v0 in a C frame
    hi, lo = (addr + 0x8000) >> 16 & 0xFFFF, addr & 0xFFFF
    return [0x27BDFFF8, 0xAFBF0004, 0x3C020000 | hi, 0x24420000 | lo, 0x0040F809, 0, 0x8FBF0004, 0x03E00008,
            0x27BD0008]


def selftest():
    ok = []

    def t(name, cond):
        ok.append(cond)
        print('%-52s %s' % (name, 'ok' if cond else 'FAILED'))
    pack = lambda ws: struct.pack('<%dI' % len(ws), *ws)  # noqa: E731
    r = check_text(0, pack(_asm_thunk(0x0884EA08)))
    t('thunked game call passes', r['verdict'] == 'PASS' and r['thunked'] == 1)
    r = check_text(0, pack(_asm_direct(0x0884EA08)))
    t('direct game call from a C frame fails (P24-tri case)', r['verdict'] == 'FAIL' and len(r['violations']) == 1)
    r = check_text(0, pack(list(XIDX_TRAMP) + [0]))
    t('xidx_tramp pattern allowed', r['verdict'] == 'PASS' and len(r['allowed']) == 1)
    r = check_text(0, pack([0x27BDFFF0, 0xAFBF0004, 0x3C190887, 0x37391288, 0x0320F809, 0]))
    t('near-miss of xidx_tramp (sw ra,4) fails', r['verdict'] == 'FAIL')
    r = check_text(0, pack([0x3C020000 | 0x0001, 0x24420010, 0x0040F809, 0]))
    t('call to a module-space constant is not a game call', r['game_calls'] == 0 and r['verdict'] == 'PASS')
    r = check_text(0, pack([0x8E190010, 0x0320F809, 0]))
    t('call through a loaded pointer = counted, not judged', r['indirect'] == 1 and r['verdict'] == 'PASS')
    r = check_text(0, pack([0xF8000000 | SP << 21 | 0x10]))           # sv.q C000, 16(sp)
    t('sv.q on sp fails', r['verdict'] == 'FAIL' and len(r['vq_on_sp']) == 1)
    r = check_text(0, pack([0xF8000000 | 16 << 21 | 0x10]))           # sv.q on s0
    t('sv.q on another base passes', r['verdict'] == 'PASS')
    r = check_text(0, pack([0x0C000000 | (0x0884EA08 >> 2) & 0x03FFFFFF, 0]), rel26=set())
    t('absolute jal into game space without alignment fails', r['verdict'] == 'FAIL')
    r = check_text(0, pack([0x0C000010, 0]), rel26={0})
    t('relocated jal (module function) is not a game call', r['game_calls'] == 0)
    tailw = [0x3C190884, 0x24060001, 0x3739EA08, 0x03200008, 0]          # lui t9 / .. / ori t9 / jr t9 (P24-tri 0x9f0)
    r = check_text(0, pack(tailw))
    t('tail jump into game code, no symbols = FAIL', r['verdict'] == 'FAIL' and r['tail_jumps'] == 1)
    r = check_text(0, pack(tailw), syms=[(0, 'beh_tri_bar')])
    t('tail jump into game code from C = FAIL', r['verdict'] == 'FAIL')
    r = check_text(0, pack(tailw), syms=[(0, 'wrap_c7')])
    t('tail jump back to game from an asm wrapper = allowed', r['verdict'] == 'PASS' and len(r['allowed']) == 1)
    r = check_text(0, pack([0x3C130885, 0x26626A58, 0x0040F809, 0]))
    t('constant through another register (lui s3 / addiu v0,s3) found', r['verdict'] == 'FAIL')
    for p in ('tools/pkg/engine/extra/items/extra_v2_items.prx', 'tools/pkg/engine/extra/tri2/extra_v2_tri2.prx'):
        full = os.path.join(ROOT, p)
        if os.path.exists(full):
            r = check(full)
            t('frozen module %s PASS' % os.path.basename(p), r['verdict'] == 'PASS')
            b = bytearray(open(full, 'rb').read())        # planted bug: the first thunk's `and sp,sp,at` -> nop
            base, text, rel = text_and_relocs(bytes(b))
            off = sections(bytes(b))['.text'][5]
            words = struct.unpack('<%dI' % (len(text) // 4), text)
            k = next(i for i, w in enumerate(words) if w == 0x03A1E824)
            struct.pack_into('<I', b, off + 4 * k, 0)
            base, text, rel = text_and_relocs(bytes(b))
            t('planted: thunk alignment removed -> FAIL (%s)' % os.path.basename(p),
              check_text(base, text, rel)['verdict'] == 'FAIL')
    print('stack_rule selftest:', 'PASS' if all(ok) else 'FAIL')
    return all(ok)


def main():
    a = sys.argv[1:]
    if '--selftest' in a:
        sys.exit(0 if selftest() else 1)
    if not a or a[0].startswith('-'):
        sys.exit(__doc__)
    out = a[a.index('--json') + 1] if '--json' in a else None
    try:
        r = check(a[0])
    except (OSError, ValueError, struct.error) as e:
        print('stack_rule: cannot read %s: %s' % (a[0], e))
        sys.exit(2)
    print('stack_rule', r['source'])
    for v in r.get('violations', []):
        print('  VIOLATION %s -> %s (%s)' % (v['at'], v['target'], v['why']))
    for v in r.get('vq_on_sp', []):
        print('  VQ-ON-SP  %s %s %s' % (v['at'], v['word'], v['op']))
    for v in r.get('allowed', []):
        print('  ALLOWED   %s -> %s (%s)' % (v['at'], v['target'], v['why']))
    print('RESULT', summary(r))
    if out:
        json.dump(r, open(out, 'w'), indent=1)
    sys.exit(1 if r['verdict'] == 'FAIL' else 0)


if __name__ == '__main__':
    main()
