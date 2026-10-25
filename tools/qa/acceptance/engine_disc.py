"""P2.10 acceptance item A14: the engine install state of a disc, READ-ONLY (never writes the ISO).

  python3 -I tools/qa/acceptance/engine_disc.py DISC.iso [--module FILE.prx] [--reg FILE] [--layout v2i]
                                                        [--owners 33,34] [--out DIR] [--json OUT.json]
  python3 -I tools/qa/acceptance/engine_disc.py --selftest

Checks (each PASS / FAIL / N/A, with evidence):
  E1 module    DATA/MODULE/EXTRA.PRX on the disc: sha256, which known module it is (every *.prx under
               tools/pkg/engine/extra/, i.e. the current build and the frozen step recipes), = --module FILE if given.
  E2 registry  DATA/EXTRA.REG: sha256, = --reg FILE if given; decodes with tools/dlc/registry.py decode (exit 0);
               its rows' owners = --owners if given. Copies EXTRA.PRX / EXTRA.REG / the decode into --out DIR.
  E3 XSTB      the stub-table header at EBOOT 0x089A8B24 ("XSTB", version 2): every FN_PTR word ON DISC is 0 or
               inside [fallback_lo, fallback_hi) (= with no module the game runs the vanilla fallbacks: the static half
               of the module-missing control), every used STUB[n] is `lui at / lw at,FN_PTR_n(at) / jr at / nop` for
               its own FN_PTR, the REG block (header + 0x18, 8 words) is 0 on disc (registry-missing = vanilla), and the
               abi_hash word (fnptr_base - 4) = `tools/pkg/engine/p24_stubs.py --list --layout L` for --layout L.
A disc without EXTRA.PRX / EXTRA.REG / XSTB gives N/A for that part (e.g. the oracle R4 = layout R).
Exit 0 = no FAIL, 1 = a FAIL, 2 = cannot read the disc.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../..'))
sys.path.insert(0, os.path.join(ROOT, 'tools/pkg/engine'))
import isolib  # noqa: E402

XSTB_VA = 0x089A8B24
XSTB_MAGIC = b'XSTB'
NOP, JR_AT = 0x00000000, 0x00200008


def read_file(f, path, name):
    try:
        ext = isolib.find_file(f, path, name)
    except ValueError:
        return None
    return isolib.read_at(f, ext[0] * isolib.SECTOR, ext[1]) if ext else None


class Elf:
    def __init__(self, b):
        self.b = b
        phoff, = struct.unpack_from('<I', b, 0x1C)
        phnum, = struct.unpack_from('<H', b, 0x2C)
        self.segs = []
        for k in range(phnum):
            ty, off, va, _, filesz, _, _, _ = struct.unpack_from('<8I', b, phoff + 32 * k)
            if ty == 1:
                self.segs.append((va, off, filesz))

    def u32(self, va):
        for sva, off, size in self.segs:
            if sva <= va < sva + size - 3:
                return struct.unpack_from('<I', self.b, off + va - sva)[0]
        raise KeyError('VA 0x%08x not in a load segment' % va)


def known_modules():
    out = {}
    for p in sorted(glob.glob(os.path.join(ROOT, 'tools/pkg/engine/extra/**/*.prx'), recursive=True)):
        out.setdefault(hashlib.sha256(open(p, 'rb').read()).hexdigest(), []).append(os.path.relpath(p, ROOT))
    return out


def expected_abi(layout):
    r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'tools/pkg/engine/p24_stubs.py'), '--list',
                        '--layout', layout], capture_output=True, text=True, timeout=120)
    m = re.search(r'abi_hash 0x([0-9a-f]{8})', r.stdout)
    return int(m.group(1), 16) if m else None


def stub_words(fnptr_va):
    hi, lo = ((fnptr_va + 0x8000) >> 16) & 0xFFFF, fnptr_va & 0xFFFF
    return (0x3C010000 | hi, 0x8C210000 | lo, JR_AT, NOP)


def check_xstb(elf, want_abi=None):
    """-> dict(verdict, ...) for the XSTB table of an EBOOT (Elf)"""
    try:
        magic = struct.pack('<I', elf.u32(XSTB_VA))
    except KeyError as e:
        return dict(verdict='N/A', reason=str(e))
    if magic != XSTB_MAGIC:
        return dict(verdict='N/A', reason='no XSTB header at 0x%08x (word %s): not an engine-v2 stub disc' %
                    (XSTB_VA, magic.hex()))
    vc = elf.u32(XSTB_VA + 4)
    ver, count = vc & 0xFFFF, vc >> 16
    fnb, stb, flo, fhi = (elf.u32(XSTB_VA + 8 + 4 * i) for i in range(4))
    r = dict(version=ver, count=count, fnptr_base='0x%08x' % fnb, stub_base='0x%08x' % stb,
             fallback_lo='0x%08x' % flo, fallback_hi='0x%08x' % fhi, problems=[], stubs_on_disc=[])
    if ver != 2:
        r['problems'].append('XSTB version %d (this check knows version 2; the pilot = 1)' % ver)
    if not (0 < count <= 64 and flo < fhi):
        r['problems'].append('implausible header: count %d, fallbacks 0x%08x-0x%08x' % (count, flo, fhi))
        r['verdict'] = 'FAIL'
        return r
    for n in range(count):
        fp = elf.u32(fnb + 4 * n)
        if fp == 0:
            continue
        r['stubs_on_disc'].append(n)
        if not flo <= fp < fhi:
            r['problems'].append('FN_PTR[%d] = 0x%08x outside the fallbacks 0x%08x-0x%08x (no-module run would jump '
                                 'there)' % (n, fp, flo, fhi))
        got = tuple(elf.u32(stb + 16 * n + 4 * k) for k in range(4))
        if got != stub_words(fnb + 4 * n):
            r['problems'].append('STUB[%d] at 0x%08x = %s, not lui/lw/jr/nop of FN_PTR[%d]' % (
                n, stb + 16 * n, ' '.join('%08x' % w for w in got), n))
    reg = [elf.u32(XSTB_VA + 0x18 + 4 * k) for k in range(8)]
    r['reg_block'] = ['%08x' % w for w in reg]
    if any(reg):
        r['problems'].append('REG block (header + 0x18) not 0 on disc: %s' % ' '.join(r['reg_block']))
    abi = elf.u32(fnb - 4)
    r['abi_hash'] = '0x%08x' % abi
    if want_abi is not None:
        r['abi_expected'] = '0x%08x' % want_abi
        if abi != want_abi:
            r['problems'].append('abi_hash 0x%08x != layout 0x%08x' % (abi, want_abi))
    r['verdict'] = 'FAIL' if r['problems'] else 'PASS'
    return r


def run(disc, module=None, reg=None, layout=None, owners=None, out=None):
    res = {}
    with open(disc, 'rb') as f:
        prx = read_file(f, ['PSP_GAME', 'USRDIR', 'DATA', 'MODULE'], b'EXTRA.PRX')
        regb = read_file(f, ['PSP_GAME', 'USRDIR', 'DATA'], b'EXTRA.REG')
        eboot = read_file(f, ['PSP_GAME', 'SYSDIR'], b'EBOOT.BIN')
    if out:
        os.makedirs(out, exist_ok=True)
    # E1 module
    if prx is None:
        res['E1'] = dict(verdict='FAIL' if module else 'N/A', evidence='no DATA/MODULE/EXTRA.PRX on the disc')
    else:
        sha = hashlib.sha256(prx).hexdigest()
        names = known_modules().get(sha, [])
        e = dict(sha256=sha, size=len(prx), known_as=names or ['UNKNOWN (no tools/pkg/engine/extra/**/*.prx has it)'])
        if module:
            want = hashlib.sha256(open(module, 'rb').read()).hexdigest()
            e['expected'] = '%s (%s)' % (want, os.path.relpath(module, ROOT))
            e['verdict'] = 'PASS' if sha == want else 'FAIL'
        else:
            e['verdict'] = 'PASS' if names else 'FAIL'
        if out:
            open(os.path.join(out, 'EXTRA.PRX'), 'wb').write(prx)
        res['E1'] = e
    # E2 registry
    if regb is None:
        res['E2'] = dict(verdict='FAIL' if reg else 'N/A', evidence='no DATA/EXTRA.REG on the disc')
    else:
        sha = hashlib.sha256(regb).hexdigest()
        e = dict(sha256=sha, size=len(regb), problems=[])
        if reg:
            want = hashlib.sha256(open(reg, 'rb').read()).hexdigest()
            e['expected'] = '%s (%s)' % (want, os.path.relpath(reg, ROOT))
            if sha != want:
                e['problems'].append('EXTRA.REG sha %s… != expected %s…' % (sha[:8], want[:8]))
        tmpdir = out or tempfile.mkdtemp(prefix='p210_reg_')
        rp = os.path.join(tmpdir, 'EXTRA.REG')
        open(rp, 'wb').write(regb)
        dp = os.path.join(tmpdir, 'EXTRA.REG.decoded.json')
        d = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'tools/dlc/registry.py'), 'decode', rp, '-o', dp],
                           capture_output=True, text=True, timeout=120)
        e['decode_rc'] = d.returncode
        if d.returncode:
            e['problems'].append('registry.py decode exit %d: %s' % (d.returncode, (d.stdout + d.stderr)[-300:]))
        else:
            dec = json.load(open(dp))
            e['min_engine'] = '0x%08x' % dec['header'].get('min_engine_version', 0)
            e['owners'] = [row['owner'] for row in dec.get('rows', [])]
            if owners and sorted(e['owners']) != sorted(owners):
                e['problems'].append('registry rows owners %s != package owners %s' % (e['owners'], owners))
        if not out:
            shutil.rmtree(tmpdir, ignore_errors=True)
        else:
            e['files'] = [os.path.relpath(rp, ROOT), os.path.relpath(dp, ROOT)]
        e['verdict'] = 'FAIL' if e['problems'] else 'PASS'
        res['E2'] = e
    # E3 XSTB
    if eboot is None or eboot[:4] != b'\x7fELF':
        res['E3'] = dict(verdict='N/A', reason='EBOOT is not a plain ELF (clean / encrypted disc)')
    else:
        res['E3'] = check_xstb(Elf(eboot), expected_abi(layout) if layout else None)
    fails = [k for k, v in res.items() if v['verdict'] == 'FAIL']
    res['verdict'] = 'FAIL' if fails else 'PASS'
    return res


def selftest():
    ok = []

    def t(name, cond):
        ok.append(cond)
        print('%-56s %s' % (name, 'ok' if cond else 'FAILED'))
    # synthetic EBOOT: one PT_LOAD at 0x08804000 covering the header + a small table
    base, size = 0x089A8000, 0x2000
    fnb, stb, flo, fhi = 0x089A8C00, 0x089A8D00, 0x089A8E00, 0x089A8E40

    def mk(fn=None, regw=0, magic=XSTB_MAGIC, abi=0x2F2EAE84, stubs=None):
        body = bytearray(size)
        o = XSTB_VA - base
        body[o:o + 4] = magic
        struct.pack_into('<5I', body, o + 4, 2 | 3 << 16, fnb, stb, flo, fhi)
        struct.pack_into('<I', body, o + 0x18, regw)
        struct.pack_into('<I', body, fnb - 4 - base, abi)
        fn = fn if fn is not None else [flo, flo + 8, 0]
        for n, p in enumerate(fn):
            struct.pack_into('<I', body, fnb - base + 4 * n, p)
            if p:
                struct.pack_into('<4I', body, stb - base + 16 * n, *(stubs or {}).get(n, stub_words(fnb + 4 * n)))
        ph = struct.pack('<8I', 1, 0x100, base, base, size, size, 5, 16)
        hdr = bytearray(0x100)
        hdr[:4] = b'\x7fELF'
        struct.pack_into('<I', hdr, 0x1C, 0x34)
        struct.pack_into('<H', hdr, 0x2C, 1)
        hdr[0x34:0x54] = ph
        return Elf(bytes(hdr) + bytes(body))
    t('good table passes', check_xstb(mk(), 0x2F2EAE84)['verdict'] == 'PASS')
    t('FN_PTR outside the fallbacks fails', check_xstb(mk(fn=[flo, 0x09000000, 0]))['verdict'] == 'FAIL')
    t('REG block written on disc fails', check_xstb(mk(regw=0x09A00000))['verdict'] == 'FAIL')
    t('wrong abi_hash fails', check_xstb(mk(), 0x3BC585AE)['verdict'] == 'FAIL')
    t('broken STUB words fail', check_xstb(mk(stubs={1: (0, 0, 0, 0)}))['verdict'] == 'FAIL')
    t('no XSTB magic = N/A', check_xstb(mk(magic=b'\0\0\0\0'))['verdict'] == 'N/A')
    t('stub words encode %hi/%lo with carry', stub_words(0x089C8000)[:2] == (0x3C01089D, 0x8C218000))
    print('engine_disc selftest:', 'PASS' if all(ok) else 'FAIL')
    return all(ok)


def main():
    a = sys.argv[1:]
    if '--selftest' in a:
        sys.exit(0 if selftest() else 1)
    if not a or a[0].startswith('-'):
        sys.exit(__doc__)
    opt = lambda k: a[a.index(k) + 1] if k in a else None  # noqa: E731
    owners = [int(x) for x in opt('--owners').split(',')] if opt('--owners') else None
    try:
        res = run(a[0], opt('--module'), opt('--reg'), opt('--layout'), owners, opt('--out'))
    except (OSError, ValueError) as e:
        print('engine_disc: cannot read %s: %s' % (a[0], e))
        sys.exit(2)
    for k in ('E1', 'E2', 'E3'):
        v = res[k]
        print('%s %-4s %s' % (k, v['verdict'], json.dumps({x: y for x, y in v.items() if x != 'verdict'})[:900]))
    print('RESULT', res['verdict'])
    if opt('--json'):
        json.dump(res, open(opt('--json'), 'w'), indent=1)
    sys.exit(1 if res['verdict'] == 'FAIL' else 0)


if __name__ == '__main__':
    main()
