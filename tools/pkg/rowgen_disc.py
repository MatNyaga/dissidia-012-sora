"""P2.3 step 1 test-disc writer (NOT the installer): puts the rows of tools/pkg/rowgen.py on a COPY of the oracle.

  python3 -I tools/pkg/rowgen_disc.py strip DISC --registry sora [--dry]   rowgen sites back to the clean bytes
  python3 -I tools/pkg/rowgen_disc.py write DISC --registry sora [--dry]   rowgen rows written over the clean bytes

The proof it serves (notes/phase2/P2.3-rowgen.md): copy the oracle -> `strip` (every rowgen-covered byte goes back to
the clean value; equiv vs the oracle then differs exactly at those sites) -> `write` (the bytes come from rowgen, not
from the stored package rows / spot33 scripts) -> equiv vs the oracle must be IDENTICAL (and the ISO sha256 equal).

What is written, all INSIDE existing extents (the disc never grows):
  img: rows + imm edits -> the plain EBOOT / OVL_*_APP.ELF extents at VA - image base (EBOOT must already be plain);
  grid rows (grwp)      -> general_archive/main/main.bin rebuilt with tools/pkg/containers.py (delete / add the rows)
                           and written over its own PACKAGE.BIN extent (must fit before the next PACKAGE row) + the
                           PACKAGE_INFO size word of that row (tier bits kept). Layout R/A discs only (no live EXTRA.IDX).
Guards: DISC must be a file in dumps/ named ULUS10566-P23-*.iso, not the clean dump / the oracle / a hard link to
either (inode check), writable, and not open in any process (/proc/*/fd, e.g. PPSSPP). Every site is checked
before writing: current bytes == the expected before-state (already the after-state = skipped), else the whole run
is refused before the first write. Every write is read back. --dry plans and checks, writes nothing.
"""
import argparse
import glob
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import containers as K  # noqa: E402
import equiv  # noqa: E402
import rowgen as RG  # noqa: E402
from pkghash import pkg_hash  # noqa: E402

SECTOR = 2048
DUMPS = os.path.join(ROOT, 'dumps')
PROTECTED = [os.path.join(DUMPS, n) for n in ('ULUS10566.iso', 'ULUS10566-P2-oracle-R4.iso', 'ULUS10566-R3.iso',
                                               'ULUS10566-R4-test.iso', 'ULUS10566-p18-installB.iso')]


def guard_disc(path):
    real = os.path.realpath(path)
    if os.path.dirname(real) != os.path.realpath(DUMPS):
        sys.exit('refusing %s: test discs live directly in dumps/' % path)
    if not (os.path.basename(real).startswith('ULUS10566-P23-') and real.endswith('.iso')):
        sys.exit('refusing %s: only dumps/ULUS10566-P23-*.iso test discs are written by this script' % path)
    if not os.path.isfile(real) or not os.access(real, os.W_OK):
        sys.exit('refusing %s: not a writable file (cp the oracle and chmod u+w first)' % path)
    st = os.stat(real)
    for p in PROTECTED + glob.glob(os.path.join(DUMPS, '*release*')):
        if os.path.exists(p):
            ps = os.stat(p)
            if os.path.realpath(p) == real or (ps.st_ino, ps.st_dev) == (st.st_ino, st.st_dev):
                sys.exit('refusing %s: it is (a link to) protected disc %s' % (path, p))
    if st.st_nlink != 1:
        sys.exit('refusing %s: %d hard links' % (path, st.st_nlink))
    for fd in glob.glob('/proc/[0-9]*/fd/*'):
        try:
            if os.path.realpath(fd) == real:
                pid = fd.split('/')[2]
                if int(pid) != os.getpid():
                    sys.exit('refusing %s: open in process %s (%s)' % (path, pid, open('/proc/%s/comm' % pid).read().strip()))
        except (OSError, ValueError):
            continue
    return real


def grid_has(file_bytes, r):
    """True when the grid node of row r (ns pkg:<file>!<member>!<chunk>) holds raw at row index key.at"""
    data = file_bytes
    for part in r['ns'][4:].split('!')[1:]:
        units = dict(K.mpk_split(data) if data[:4] == b'MPK ' else K.arc_split(data))
        data = units[part]
    rows = K.grid_parts(K.leaf_codec(r['ns']), data)[1]
    at = r['key']['at']
    return at < len(rows) and rows[at] == bytes.fromhex(r['raw'])


def plan(mode, disc_path, g):
    """-> list of (label, file offset, before bytes, after bytes) + pinfo edits; raises SystemExit on a guard"""
    D = equiv.Disc(disc_path)
    if D.xactive:
        sys.exit('refusing: %s has a live EXTRA.IDX (layout B); this writer handles layout R/A only' % disc_path)
    ops = []
    eb = D.file_bytes(RG.EBOOT)
    if eb[:4] != b'\x7fELF':
        sys.exit('refusing: the EBOOT on %s is not plain' % disc_path)
    for tid in g.order:
        T = g.tables[tid]
        items = [(r['ns'][4:], r['key']['at'], bytes.fromhex(r['old_raw']), bytes.fromhex(r['raw'])) for r in T['rows']]
        items += [(e['image'], int(e['va'], 16), struct.pack('<I', int(e['old'], 16)), struct.pack('<I', int(e['new'], 16)))
                  for e in T['edits']]
        for img, va, old, new in items:
            path, base = RG.IMAGES[img]
            sec, size = D.files[path]
            o = va - base
            if o < 0 or o + len(old) > size:
                sys.exit('refusing: %s 0x%08x outside the file on disc' % (img, va))
            b, a = (new, old) if mode == 'strip' else (old, new)
            ops.append(('%s %s 0x%08x' % (tid, img, va), sec * SECTOR + o, b, a))
    # container rows, grouped by PACKAGE file
    groups = {}
    for tid in g.order:
        for r in g.tables[tid]['pkg_rows']:
            root = r['ns'][4:].split('!')[0]
            groups.setdefault(root, []).append((tid, r))
    for root, rows in groups.items():
        h = pkg_hash(root)
        if h not in D.prows:
            sys.exit('refusing: %s not in PACKAGE_INFO' % root)
        i, sec, size, tier = D.prows[h]
        cur = D.pkg_read(sec, size)
        adds = [r for _, r in rows]
        # state per row: a grid 'add' has no old bytes, so look at the current rows (present = written)
        present = [grid_has(cur, r) for r in adds]
        if all(present) if mode == 'write' else not any(present):
            print('  skip (already done) %s %s' % (mode, root))
            continue
        if any(present) if mode == 'write' else not all(present):
            sys.exit('refusing: %s holds only some of the rows (%s) - not a state this script made' % (root, present))
        fwd = adds if mode == 'write' else [{'ns': r['ns'], 'op': 'delete', 'key': r['key'], 'old_raw': r['raw']} for r in adds]
        try:
            new = K.apply_file('pkg:' + root, cur, fwd)
        except ValueError as ex:
            sys.exit('refusing: %s rows do not apply: %s' % (root, ex))
        nxt = min((s for (_, s, _, _) in D.prows.values() if s > sec), default=None)
        room = (nxt - sec) * SECTOR if nxt is not None else 0
        if len(new) > room:
            sys.exit('refusing: new %s (%d B) does not fit its extent (%d B before the next PACKAGE row)' % (root, len(new), room))
        before = D.pkg_read(sec, max(len(cur), len(new)))   # a shorter file leaves the old tail bytes in place
        after = new + before[len(new):]
        ops.append(('%s %s (%d -> %d B)' % ('+'.join(sorted({t for t, _ in rows})), root, len(cur), len(new)),
                    (D.pkg[0] + sec) * SECTOR, before, after))
        isec, _ = D.files[RG.DATA + 'PACKAGE_INFO.BIN']
        at = isec * SECTOR + 16 + 12 * i + 8
        w_old = struct.unpack_from('<I', D.pinfo_bytes, 16 + 12 * i + 8)[0]
        w_new = (w_old & 0xF0000000) | len(new)
        if w_new != w_old:
            ops.append(('PACKAGE_INFO row %d size (%s)' % (i, root), at, struct.pack('<I', w_old), struct.pack('<I', w_new)))
    D.f.close()
    return ops


def run(mode, disc, ops, dry):
    todo = []
    with open(disc, 'rb') as f:
        for label, off, before, after in ops:
            f.seek(off)
            cur = f.read(len(before))
            if cur == after and before != after:
                print('  skip (already done) %s' % label)
                continue
            if cur != before:
                sys.exit('refusing before any write: %s at file offset 0x%x is neither the before- nor the after-state' % (label, off))
            todo.append((label, off, before, after))
    print('%s: %d write(s) planned%s' % (mode, len(todo), ' (dry: nothing written)' if dry else ''))
    for label, off, before, after in todo:
        print('  %-58s off 0x%010x %4d B  %s -> %s' % (label, off, len(after), before[:8].hex(), after[:8].hex()))
    if dry or not todo:
        return
    with open(disc, 'r+b') as f:
        end = f.seek(0, 2)
        for label, off, before, after in todo:
            if off + len(after) > end:
                sys.exit('internal: write past the end of the ISO (%s)' % label)
            f.seek(off)
            f.write(after)
        f.flush()
        os.fsync(f.fileno())
        for label, off, before, after in todo:
            f.seek(off)
            if f.read(len(after)) != after:
                sys.exit('READ-BACK FAILED at %s' % label)
    print('written and read back: %d site(s)' % len(todo))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mode', choices=['strip', 'write'])
    ap.add_argument('disc')
    ap.add_argument('--registry', action='append', default=[])
    ap.add_argument('--clean', default=RG.CLEAN_DEFAULT)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    disc = guard_disc(a.disc)
    if not a.registry:
        sys.exit('--registry is required')
    clean = RG.DiscImages(a.clean, need_clean=True)
    g = RG.generate(RG.load_registries(a.registry), clean)
    if g.refusals():
        for tid, o, why in g.refusals():
            print('REFUSED %s owner %s: %s' % (tid, o, why))
        sys.exit('refusing: rowgen refused rows (a disc with missing rows would be incomplete)')
    run(a.mode, disc, plan(a.mode, disc, g), a.dry)


if __name__ == '__main__':
    main()
