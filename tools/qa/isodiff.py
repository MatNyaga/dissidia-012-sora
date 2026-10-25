"""Read-only diff of two Dissidia 012 ISOs: which ISO files and which PACKAGE.BIN entries differ.

  python3 -I tools/qa/isodiff.py A.iso B.iso [--json OUT.json]

Opens both ISOs 'rb' only (never writes). ISO file extents come from `isoinfo -l` (each ISO's own directory
records, so grown files such as OVL_BATTLE_APP.ELF are sized correctly). PACKAGE entries are compared by name hash
(PACKAGE_INFO at sector 26000); names are resolved from path strings found in tools/scripts/*.py.
"""
import glob
import hashlib
import json
import os
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
from pkghash import pkg_hash  # noqa: E402

SECTOR = 2048
PKG_SECTOR = 186624
INFO_SECTOR = 26000


def iso_files(iso):
    out = subprocess.run(['isoinfo', '-i', iso, '-l'], capture_output=True, text=True).stdout
    files, cur = {}, '/'
    for line in out.splitlines():
        m = re.match(r'Directory listing of (.*)', line)
        if m:
            cur = m.group(1)
            continue
        m = re.match(r'-\S+\s+\d+\s+\d+\s+\d+\s+(\d+) .*\[\s*(\d+) \d+\]\s+(\S+)', line)
        if m:
            size, sec, name = int(m.group(1)), int(m.group(2)), m.group(3)
            files[cur + name.split(';')[0]] = (sec, size)
    return files


def names():
    cand = set()
    for p in glob.glob(os.path.join(ROOT, 'tools/scripts/*.py')) + glob.glob(os.path.join(ROOT, 'tools/scripts/*.sh')):
        txt = open(p, errors='replace').read()
        for s in re.findall(r"[A-Za-z0-9_./%-]+\.(?:objx|gmo|cosx|exex|gim|scd|bin|pak|mpk|arc|txt|at3|pmf|png)", txt):
            cand.add(s)
    for base in list(cand):
        for k in range(1, 13):
            cand.add(base.replace('1P', '%dP' % k).replace('1p', '%dp' % k))
    return {pkg_hash(n): n for n in cand}


def pkg_rows(f):
    f.seek(INFO_SECTOR * SECTOR + 8)
    n, = struct.unpack('<I', f.read(4))
    f.seek(INFO_SECTOR * SECTOR + 16)
    raw = f.read(n * 12)
    return [struct.unpack_from('<III', raw, i * 12) for i in range(n)]


def sha(f, off, n):
    h = hashlib.sha256()
    f.seek(off)
    left = n
    while left:
        b = f.read(min(left, 1 << 20))
        if not b:
            break
        h.update(b)
        left -= len(b)
    return h.hexdigest()


def main():
    a, b = sys.argv[1:3]
    fa, fb = iso_files(a), iso_files(b)
    nm = names()
    res = {'a': a, 'b': b, 'iso_files': [], 'package': []}
    with open(a, 'rb') as A, open(b, 'rb') as B:
        for path in sorted(set(fa) | set(fb)):
            if path.endswith('PACKAGE.BIN'):
                continue
            ea, eb = fa.get(path), fb.get(path)
            if not ea or not eb:
                res['iso_files'].append({'path': path, 'change': 'only in ' + ('b' if eb else 'a')})
                continue
            ha, hb = sha(A, ea[0] * SECTOR, ea[1]), sha(B, eb[0] * SECTOR, eb[1])
            if ha != hb or ea[1] != eb[1]:
                res['iso_files'].append({'path': path, 'size_a': ea[1], 'size_b': eb[1], 'sha_a': ha[:16], 'sha_b': hb[:16]})
        ra = {h: (i, s, z & 0x0FFFFFFF) for i, (h, s, z) in enumerate(pkg_rows(A))}
        rb = {h: (i, s, z & 0x0FFFFFFF) for i, (h, s, z) in enumerate(pkg_rows(B))}
        for h in sorted(set(ra) | set(rb), key=lambda h: rb.get(h, ra.get(h))[0]):
            x, y = ra.get(h), rb.get(h)
            name = nm.get(h, '?')
            if not x or not y:
                res['package'].append({'hash': '%08x' % h, 'name': name, 'change': 'only in ' + ('b' if y else 'a'),
                                       'index': (y or x)[0], 'size': (y or x)[2]})
                continue
            if x[2] != y[2] or sha(A, PKG_SECTOR * SECTOR + x[1] * SECTOR, x[2]) != sha(B, PKG_SECTOR * SECTOR + y[1] * SECTOR, y[2]):
                res['package'].append({'hash': '%08x' % h, 'name': name, 'index': y[0], 'size_a': x[2], 'size_b': y[2]})
        res['package_entries'] = {'a': len(ra), 'b': len(rb)}
    if '--json' in sys.argv:
        open(sys.argv[sys.argv.index('--json') + 1], 'w').write(json.dumps(res, indent=1) + '\n')
    print('ISO files differing: %d' % len(res['iso_files']))
    for r in res['iso_files']:
        print('  ', r)
    print('PACKAGE entries a=%d b=%d, differing: %d' % (res['package_entries']['a'], res['package_entries']['b'], len(res['package'])))
    for r in res['package']:
        print('  ', r)


if __name__ == '__main__':
    main()
