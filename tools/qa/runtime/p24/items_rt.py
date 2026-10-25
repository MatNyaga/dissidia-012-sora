"""P2.4 step 4 runtime helper (PPSSPP remote debugger, disposable profile only; notes/phase2/P2.4-items.md §6).
Item ownership + the menu hooks: the save inventory, the RAM item table rows (level-scaled stats), the stashed record.

  python3 -I tools/qa/runtime/p24/items_rt.py inv PORT          save inventory: count, the package items 678..682 with
                                                                count / flags, the last 6 entries
  python3 -I tools/qa/runtime/p24/items_rt.py strip PORT        RAM WRITE (assisted "old save"): drop the trailing package
                                                                items from the save inventory count (entries kept) so the
                                                                next inventory lookup (ENSURE) has to add them again
  python3 -I tools/qa/runtime/p24/items_rt.py rows PORT         RAM item table: rows 678..681 + their donors 0 / 101 / 57 /
                                                                81 (id, equip mask +0x18, the 4 stat u16 +0x3c..+0x42)
  python3 -I tools/qa/runtime/p24/items_rt.py rec PORT          the record the last item stat build used (R4: SCR word
                                                                0x089D2040; engine 2.4: g_scale_rec) + its level byte
  python3 -I tools/qa/runtime/p24/items_rt.py all PORT          inv + rows + rec (one connection, <= 3 reads per poll)
Refuses port 41335 (Mat's own profile). Only `strip` writes game memory.
"""
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p24rt  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../..'))
SAVE_PTR, INV_OFF, INV_COUNT = 0x089D712C, 0xF6E0, 0x15F4
ITEM_TAB_HDR, ITEM_TAB_ROWS, ROW = 0x089D7408, 0x089D740C, 0x68
PKG = (678, 679, 680, 681, 682)
DONOR = {678: 0, 679: 101, 680: 57, 681: 81}
R4_SCR = 0x089D2040                     # R4's STASH word in the dead jump table (oracle only)


def rd(ws, a, n):
    b = p24rt.read(ws, a, n)
    time.sleep(0.05)                    # <= 3 reads per poll + a pause (P2.4-reflect §5)
    return b


def u32(ws, a):
    return struct.unpack('<I', rd(ws, a, 4))[0]


def inv(ws):
    base = u32(ws, SAVE_PTR)
    iv = base + INV_OFF
    n = u32(ws, iv + INV_COUNT)
    if not (0 <= n <= 690):
        print('inventory: save 0x%08X count %d (not a loaded save?)' % (base, n))
        return None
    ent = rd(ws, iv, 4 * n) if n else b''
    rows = [struct.unpack_from('<hBB', ent, 4 * k) for k in range(n)]
    pk = [(k, i, c, fl) for k, (i, c, fl) in enumerate(rows) if i in PKG]
    print('inventory: save 0x%08X, inv 0x%08X, count %d; package items %s; last 6 %s' % (
        base, iv, n, ', '.join('[%d] %d x%d flags 0x%02x' % x for x in pk) or 'none',
        ' '.join('%d:%d/%02x' % r for r in rows[-6:])))
    return dict(base=base, inv=iv, count=n, pkg=pk, last=rows[-6:])


def strip(ws):
    d = inv(ws)
    if not d:
        return
    k = 0
    for i, c, fl in reversed(d['last']):
        if i in PKG:
            k += 1
        else:
            break
    if not k:
        print('strip: no trailing package item, nothing written')
        return
    p24rt.call(ws, 'memory.write', address=d['inv'] + INV_COUNT,
               base64=__import__('base64').b64encode(struct.pack('<I', d['count'] - k)).decode())
    print('strip: RAM WRITE count %d -> %d (the %d trailing package items dropped; entries kept)' % (
        d['count'], d['count'] - k, k))
    inv(ws)


def rows(ws):
    hdr = u32(ws, ITEM_TAB_HDR)
    base = u32(ws, ITEM_TAB_ROWS)
    n = u32(ws, hdr + 8)
    tail = rd(ws, base + ROW * (n - 6), ROW * 6)
    out = {}
    for k in range(6):
        r = tail[ROW * k:ROW * (k + 1)]
        i, = struct.unpack_from('<h', r, 0)
        out[i] = (struct.unpack_from('<I', r, 0x18)[0], struct.unpack_from('<4H', r, 0x3C))
    for d in sorted(set(DONOR.values())):
        r = rd(ws, base + ROW * d, ROW)
        i, = struct.unpack_from('<h', r, 0)
        out[i] = (struct.unpack_from('<I', r, 0x18)[0], struct.unpack_from('<4H', r, 0x3C))
    print('item table: rows 0x%08X count %d' % (base, n))
    for i in sorted(out):
        m, st = out[i]
        print('  item %4d mask 0x%08X stats ATK %d DEF %d HP %d BRV %d' % ((i, m) + st))
    return out


def rec(ws, status=None):
    st = status or os.environ.get('STATUS')
    if st:                              # engine 2.4: g_scale_rec from engine_v2.json + &module_start in the status block
        st = int(st, 16)
        man = json.load(open(os.path.join(ROOT, 'tools/pkg/engine/engine_v2.json')))
        syms = man['symbols_from_module_base']
        mstart = u32(ws, st + 0x0C)
        if 'g_scale_rec' not in syms:
            print('rec: engine_v2.json has no g_scale_rec')
            return None
        a = mstart - int(syms['module_start'], 16) + int(syms['g_scale_rec'], 16)
        where = 'g_scale_rec 0x%08X' % a
    else:
        a, where = R4_SCR, 'R4 SCR 0x%08X' % R4_SCR
    r = u32(ws, a)
    lvl = rd(ws, r + 1, 1)[0] if 0x08800000 <= r < 0x0A000000 else None
    print('stashed record (%s) = 0x%08X, level byte +1 = %s' % (where, r, lvl))
    return r, lvl


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, port = sys.argv[1], sys.argv[2]
    ws = p24rt.connect(port)
    try:
        if cmd in ('inv', 'all'):
            inv(ws)
        if cmd == 'strip':
            strip(ws)
        if cmd in ('rows', 'all'):
            rows(ws)
        if cmd in ('rec', 'all'):
            rec(ws)
    finally:
        ws.close()


if __name__ == '__main__':
    main()
