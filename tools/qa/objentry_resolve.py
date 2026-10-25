"""Read-only: simulate the game's objentry owner lookups on a disc (P2.9 Cosmos check).

  python3 -I tools/qa/objentry_resolve.py ISO [--owner 34] [--simulate ID:COSTUME[:NAME]] ...

EBOOT FUN_08846ccc(owner, costume, assist): first row in table (id) order with row+6 == owner (owner != 0),
row+7 == costume, ((row+8) & 8 != 0) == assist, name starting 'P_' and not ending '_W'.
The model loader (FUN_08846a3c) loads every model by objentry ID, then re-resolves its companion files with
that lookup: FUN_08843710 -> obj/<name>.cosx and FUN_08843854 -> obj/<name>.exex use
FUN_088470dc(row.owner, row.costume, 0) unless the name starts with 'Z_'. So a model loaded by id (story
talkevent .fobx lists, world-map type-5 objects) takes its .cosx/.exex from whatever row wins (owner, costume).

Checks (exit 1 on FAIL):
  C1 every row of OWNER whose name is not a battle row of the package (default: names starting P_ORG800 = Cosmos)
     resolves its companion to a row with the same 8-char model key  (Cosmos keeps P_ORG800_1P.cosx)
  C2 FUN_08846ccc(OWNER, c, 0) for every costume c of the package rows returns a package row (fighter loads)
  C3 table sorted by id (bsearch FUN_08846c98) and package ids unique
--event-costume N simulates fix F6 (event rows' costume byte -> N, ids and owner unchanged).
--simulate inserts a row in memory (copy of Cloud's P_SEV100_1P with owner OWNER, given id/costume/name) to
predict the result before a disc exists. Never writes.
"""
import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '../..'))
sys.path.insert(0, os.path.join(ROOT, 'tools/dlc'))
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
import owner34_scan as o  # noqa: E402

ROW = 0x44


def rows_of(ob):
    n = struct.unpack_from('<I', ob, 4)[0]
    out = []
    for i in range(n):
        r = bytearray(ob[8 + i * ROW: 8 + (i + 1) * ROW])
        out.append(r)
    return out


def rid(r):
    return struct.unpack_from('<h', r, 0)[0]


def name(r):
    return bytes(r[0x24:0x34]).split(b'\0')[0].decode('latin1')


def ccc(rows, owner, costume, assist):
    """FUN_08846ccc."""
    for r in rows:
        s8 = lambda b: b - 256 if b > 127 else b  # noqa: E731
        if s8(r[6]) != 0 and s8(r[6]) == owner and s8(r[7]) == costume and bool(r[8] & 8) == assist:
            nm = name(r)
            if nm.startswith('P_') and not nm.endswith('_W'):
                return r
    return None


def companion(rows, r):
    """FUN_08843710 / FUN_08843854 name choice (cosx; exex only for P_ non-assist non-_W rows)."""
    nm = name(r)
    if r[6] == 0:
        return None, 'owner 0: no cosx'
    if nm.startswith('Z_'):
        return r, 'own name (Z_)'
    w = ccc(rows, struct.unpack('b', bytes([r[6]]))[0], struct.unpack('b', bytes([r[7]]))[0], False)
    return w, 'owner/costume lookup'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('iso')
    ap.add_argument('--owner', type=int, default=34)
    ap.add_argument('--event-prefix', default='P_ORG800', help='name prefix of the event-only rows that share OWNER')
    ap.add_argument('--simulate', action='append', default=[], help='ID:COSTUME[:NAME] (copy of P_SEV100_1P)')
    ap.add_argument('--event-costume', type=int, help='simulate fix F6: set the costume byte of the event rows to N')
    a = ap.parse_args()
    mb = o.main_bin(a.iso)
    rows = rows_of(mb['objentry.bin'])
    cloud = next(r for r in rows if name(r) == 'P_SEV100_1P')
    sim_ids = set()
    for s in a.simulate:
        p = s.split(':')
        r = bytearray(cloud)
        struct.pack_into('<h', r, 0, int(p[0]))
        r[6] = a.owner & 0xFF
        r[7] = int(p[1]) & 0xFF
        nm = (p[2] if len(p) > 2 else 'P_TST034_%sP' % p[1]).encode()
        r[0x24:0x34] = nm.ljust(16, b'\0')[:16]
        rows.append(r)
        sim_ids.add(int(p[0]))
    if a.event_costume is not None:
        for r in rows:
            if r[6] == (a.owner & 0xFF) and name(r).startswith(a.event_prefix):
                r[7] = a.event_costume & 0xFF
        print('simulated fix F6: %s* rows costume -> %d' % (a.event_prefix, a.event_costume))
    rows.sort(key=rid)
    fail = 0
    pkg = [r for r in rows if r[6] == (a.owner & 0xFF) and not name(r).startswith(a.event_prefix)]
    ev = [r for r in rows if r[6] == (a.owner & 0xFF) and name(r).startswith(a.event_prefix)]
    print('owner %d rows: %d package/other, %d event (%s*)' % (a.owner, len(pkg), len(ev), a.event_prefix))
    for r in rows:
        if r[6] == (a.owner & 0xFF):
            print('  id %5d costume %d flag 0x%02x %-18s%s' % (rid(r), r[7], r[8], name(r),
                                                            '  (simulated)' if rid(r) in sim_ids else ''))
    for r in ev:
        w, why = companion(rows, r)
        ok = w is not None and name(w)[:8] == name(r)[:8]
        fail += not ok
        print('C1 %s id %d companion -> %s (%s): %s' % (name(r), rid(r), name(w) if w else None, why,
                                                       'PASS' if ok else 'FAIL (loads obj/%s.cosx)' % (name(w) if w else '?')))
    for c in sorted({r[7] for r in pkg if not r[8] & 8}):
        w = ccc(rows, a.owner, c, False)
        ok = w is not None and not name(w).startswith(a.event_prefix)
        fail += not ok
        print('C2 lookup(owner %d, costume %d) -> %s id %s: %s' % (a.owner, c, name(w) if w else None,
                                                                rid(w) if w else '-', 'PASS' if ok else 'FAIL'))
    ids = [rid(r) for r in rows]
    unsorted = sum(1 for x, y in zip(ids, ids[1:]) if y < x)
    dup = [i for i in sim_ids | {rid(r) for r in pkg} if ids.count(i) > 1]
    ok = unsorted == 0 and not dup
    fail += not ok
    print('C3 sorted=%s package-id clashes=%s: %s' % (unsorted == 0, dup, 'PASS' if ok else 'FAIL'))
    print('RESULT', 'FAIL' if fail else 'PASS')
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
