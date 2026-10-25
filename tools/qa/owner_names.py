"""Static test: every owner -> name map in the code images has an entry for each package owner (notes/dlc.md F-11).

Why (2026-10-20): Quick Battle "Opponent Info" is drawn by OVL_BATTLE_APP from its own s32 table 0x08AFB6E8
(8 B per owner: name, manikin name; -1 = no name). Owner 33 was (-1, -1) -> blank name (fixed by spot33_oppinfo).
The registry / installer must fill EVERY copy of the owner -> name map; this lists them for one disc.

  python3 -I tools/qa/owner_names.py ISO [--owners 33,34]

2026-10-20 (P2.3 step 2, notes/phase2/P2.3-names.md): when the disc carries the GENERIC name code of
tools/pkg/engine/patches/p23_names.py (C1 FUN_088D6254, C2 FUN_08A1D7F8), owners 33..34 of eboot_name_index and menu_network_name
resolve through the scenario_names row (status VIA-ROW, PASS when the row's name > 0); BY-CODE is then not used.
Owners 1..32 whose entry equals the clean disc's entry are VANILLA (the validity rule below is for package rows: it
calls WoL's name 0 / Chaos's manikin 0 / Feral Chaos's -1 "no name", which is vanilla, not a gap).

Read-only. Exit 1 if a data entry is missing (-1 / 0 where a name is needed) for an owner, unless that owner's
entry is served by code today (transitional owner-33 hooks; Phase 2 replaces them by registry lookups):
  33: EBOOT 0x089CC020 (FUN_088d6254 remap -> 63), menu 0x08A23ACC (FUN_08a1d7f8 hook -> 63).
Tables (VA, layout, reader):
  E 0x089CC020 u32[owner]            name index (FUN_088d6254, bound < 35)
  E 0x089CF350 (s16, s16)[owner]     scenario / Labyrinth names (FUN_08911d68)
  M 0x08A23ACC u16[owner-1]          network names (FUN_08a1d7f8), owners 1..32 in the table
  M 0x08A544E0 u32[owner]            Original Quest full-name entry (spot33_oqslot)
  B 0x08AFB6E8 (s32, s32)[owner]     Opponent Info / battle-loading name + manikin name, rows 0..34 (spot33_oppinfo)
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '../..'))
sys.path.insert(0, os.path.join(ROOT, 'tools/dlc'))
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
import owner34_scan as o  # noqa: E402

BY_CODE = {33: {'eboot_name_index', 'menu_network_name'}}
VIA_ROW = {'eboot_name_index', 'menu_network_name'}
GENERIC = [('E', 0x088D6254, 0x2C850023), ('E', 0x088D626C, 0x94A5F350), ('E', 0x088D6270, 0x2C840021),
           ('M', 0x08A1D808, 0x0E235895), ('M', 0x08A1D818, 0x0047380B)]   # key words of p23_names.py C1 / C2
CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
TABLES = [
    # id, image, va(owner), fmt, valid(value tuple) -> bool, max owner
    ('eboot_name_index', 'E', lambda w: 0x089CC020 + 4 * w, '<I', lambda v: 0 < v[0] < 0x400, 34),
    ('eboot_scenario_names', 'E', lambda w: 0x089CF350 + 4 * w, '<hh', lambda v: v[0] > 0 and v[1] > 0, 34),
    ('menu_network_name', 'M', lambda w: 0x08A23ACC + 2 * (w - 1), '<H', lambda v: 0 < v[0] < 0x400, 32),
    ('menu_oq_full_name', 'M', lambda w: 0x08A544E0 + 4 * w, '<I', lambda v: 0 < v[0] < 0x400, 34),
    ('battle_opp_info_name', 'B', lambda w: 0x08AFB6E8 + 8 * w, '<ii', lambda v: v[0] >= 0 and v[1] >= 0, 34),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('iso')
    ap.add_argument('--owners', default='33')
    a = ap.parse_args()
    owners = [int(x) for x in a.owners.split(',')]
    eb, menu, bat, src = o.load(a.iso)
    img = {'E': eb, 'M': menu, 'B': bat}
    generic = all(img[im].u('<I', va)[0] == w for im, va, w in GENERIC)
    cimg = None
    if os.path.exists(CLEAN):
        ce, cm, cb, _ = o.load(CLEAN)
        cimg = {'E': ce, 'M': cm, 'B': cb}
    fail = 0
    print('EBOOT from %s' % src)
    print('name code: %s' % ('GENERIC (p23_names.py): owners 33..34 read scenario_names' if generic else
                             'not generic (vanilla or R4 transitional owner-33 hook)'))
    print('control: vanilla owner 13 (Cloud)')
    for tid, im, va, fmt, ok, mx in TABLES:
        print('  %-22s %s 0x%08X = %s' % (tid, im, va(13), img[im].u(fmt, va(13))))
    for w in owners:
        for tid, im, va, fmt, ok, mx in TABLES:
            v = img[im].u(fmt, va(w))
            if generic and tid in VIA_ROW and w in (33, 34):
                row = img['E'].u('<hh', 0x089CF350 + 4 * w)
                v = (row[0],)
                if row[0] > 0:
                    st = 'VIA-ROW PASS (generic name code -> scenario_names[%d].name)' % w
                else:
                    st = 'VIA-ROW FAIL (generic name code, scenario_names[%d] has no name)' % w
                    fail += 1
            elif tid in BY_CODE.get(w, ()) and not generic:
                st = 'BY-CODE (transitional hook; registry lookup in Phase 2)'
            elif w > mx:
                st = 'FAIL (owner past the table: needs a relocated table / registry lookup)'
                fail += 1
            elif ok(v):
                st = 'PASS'
            elif w <= 32 and cimg is not None and cimg[im].u(fmt, va(w)) == v:
                st = 'VANILLA (same as the clean disc)'
            else:
                st = 'FAIL (no name entry)'
                fail += 1
            print('owner %d %-22s %s 0x%08X = %-14s %s' % (w, tid, im, va(w), v, st))
    print('RESULT', 'FAIL' if fail else 'PASS')
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
