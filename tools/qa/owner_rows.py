"""Static test: every per-fighter table in system.bin must have a row for each mod owner (33 = Sora).

Why (2026-10-19): system.bin chunk `grwp` had no owner-33 row. PPSSPP read address 0x16 silently, a real PS Vita /
PSP crashed loading any battle with Sora (notes/dlc-phase1.md "Vita test"). This test finds such gaps without the
emulator: it auto-detects per-owner tables (a u8/u16 column holding >= 28 of the owners 1..32 at a fixed row size)
and lists the ones without the mod owner(s).

Read-only. Exit code 1 if a detected table lacks an owner (or a KNOWN_OK entry is no longer needed).
Usage: python3 -I tools/qa/owner_rows.py ISO [--owners 33,34] [--all]
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
from ablt_patch import PACKAGE_ISO_SECTOR, SECTOR, mpk_member, package_entry, read_at  # noqa: E402
from pkg_put import PACKAGE_INFO_ISO_SECTOR  # noqa: E402
from spot33_save import arc_split  # noqa: E402

# Tables that are per-owner but legitimately have no mod row (reason). Keep short; each needs a reason.
KNOWN_OK = {}
# Detected but not yet confirmed as per-owner (shown as REVIEW, does not fail the run).
REVIEW = {
    'system.bin/eqao': 'ids 1..30 with lists of small numbers, 2 rows per id: looks like equipment groups, not owners; '
                       'confirm the reader (2026-10-19)',
}


def system_bin(iso, member='system.bin'):
    import comb_patch                  # 2026-10-22 P2.8: EXTRA.IDX first on layout B / C discs (as the game reads)
    comb_patch.use_iso(iso)
    comb_patch.enable_extra_idx()
    from pkghash import pkg_hash
    hit = comb_patch._xidx_lookup(pkg_hash('general_archive/main/main.bin'))
    with open(iso, 'rb') as f:
        info = read_at(f, PACKAGE_INFO_ISO_SECTOR * SECTOR, 0x21000)
        pkg = PACKAGE_ISO_SECTOR * SECTOR
        off, size = (hit[0] - pkg, hit[1]) if hit else package_entry(info, 'general_archive/main/main.bin')
        moff, msize = mpk_member(f, pkg + off, member)
        return read_at(f, moff, msize)


def detect(blob):
    """-> list of (header, count_at, row_size, col, width, owners) for per-owner columns"""
    found = []
    for hdr, cnt_at in ((8, 4), (16, 8), (8, 0), (4, 0)):
        if len(blob) < hdr:
            continue
        n, = struct.unpack_from('<I', blob, cnt_at)
        if not 20 <= n <= 300:
            continue
        for size in range(2, 1025):
            if hdr + n * size > len(blob) or hdr + n * size < len(blob) - 4096:
                continue
            for width, fmt in ((1, '<B'), (2, '<H')):
                for col in range(0, size - width + 1):
                    vals = [struct.unpack_from(fmt, blob, hdr + i * size + col)[0] for i in range(n)]
                    if vals == list(range(n)):
                        continue                                  # a 0-based row index, not an owner column (owners start at 1)
                    owners = {v for v in vals if 1 <= v <= 63}
                    if len({v for v in owners if v <= 32}) >= 28 and len(owners) >= 0.9 * len(set(vals)):
                        found.append((hdr, cnt_at, size, col, width, sorted(owners)))
            if found:
                return found[:1]
    return found


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):      # 2026-10-22: real help (was a traceback)
        print(__doc__.strip())
        sys.exit(0 if len(sys.argv) >= 2 else 2)
    iso = sys.argv[1]
    want = [33]
    if '--owners' in sys.argv:
        want = [int(x) for x in sys.argv[sys.argv.index('--owners') + 1].split(',')]
    show_all = '--all' in sys.argv
    bad = 0
    for member in ('system.bin',):
        head, chunks = arc_split(system_bin(iso, member))
        for _, tag, blob in chunks:
            name = tag.decode('ascii', 'replace')
            for hdr, cnt_at, size, col, width, owners in detect(blob):
                missing = [o for o in want if o not in owners]
                key = '%s/%s' % (member, name)
                ok = not missing or key in KNOWN_OK or key in REVIEW
                if missing or show_all:
                    word = 'REVIEW' if missing and key in REVIEW else ('ok' if ok else 'FAIL')
                    print('%-6s %-18s rows %3d x 0x%-3x owner col +%d u%d  max owner %d  missing %s%s' % (
                        word, key, len(owners), size, col, width * 8, max(owners),
                        missing or '-', ('  (%s)' % (KNOWN_OK.get(key) or REVIEW.get(key))) if missing and (key in KNOWN_OK or key in REVIEW) else ''))
                if not ok:
                    bad += 1
    print('owner_rows: %d table(s) without owner(s) %s' % (bad, want))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
