"""P2.10 B2 generic flag reader (READ ONLY): reads the save flag array of a running PPSSPP (disposable profile) and
prints every flag the registry sources of the roster name, plus extra flags, as set / clear. Replaces the owner-33-only
snapshot tool flagw.py (port 41336 fixed) for the acceptance list item B2.

  python3 -I tools/qa/acceptance/flags_rt.py PORT --registry sora,testfighter [--flag 1372 --flag 3201 ...]
          [--json OUT.json]
  python3 -I tools/qa/acceptance/flags_rt.py --diff BEFORE.json AFTER.json      flags that changed (no emulator)

Flag maths: word = *(u32)0x089D726C + (flag >> 5) * 4, bit = 1 << (flag & 31) (notes/phase2/P2.10-testkit.md §2.5).
Writes no game memory (setting a flag for a test = tools/qa/runtime/p25/p25rt.py flag, an ASSISTED step).
Refuses port 41335 (Mat's own profile). Exit 0 = read, 2 = usage / connection error.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../..'))
sys.path.insert(0, os.path.join(ROOT, 'tools/qa/runtime/p24'))
FLAG_PTR = 0x089D726C
ARRAY_WORDS = 0x80 + 0x20       # flags 0-4095 + block 2 (new-game init clears both, notes/dlc-phase2.md §P2.6)


def registry_flags(names):
    out = []
    for n in names:
        path = n if n.endswith('.json') else os.path.join(ROOT, 'tools/dlc/registry/%s.json' % n)
        reg = json.load(open(path))
        for f in reg.get('flags') or []:
            num = f['flag'] if isinstance(f, dict) else f
            out.append((num, reg.get('package', os.path.basename(path)), (f.get('use', '') if isinstance(f, dict)
                                                                          else '')))
    return out


def read_flags(port, wanted):
    import p24rt
    ws = p24rt.connect(port)
    try:
        base = p24rt.u32(ws, FLAG_PTR)
        if not 0x08800000 <= base < 0x0A000000:
            raise SystemExit('flag array pointer 0x%08X is not in user RAM (no save loaded yet?)' % base)
        words = struct.unpack('<%dI' % ARRAY_WORDS, p24rt.read(ws, base, ARRAY_WORDS * 4))
    finally:
        ws.close()
    rows = []
    for num, pkg, use in wanted:
        w = words[num >> 5] if (num >> 5) < ARRAY_WORDS else None
        rows.append({'flag': num, 'package': pkg, 'use': use, 'word_off': (num >> 5) * 4,
                     'bit': 1 << (num & 31), 'set': None if w is None else bool(w & (1 << (num & 31)))})
    return base, rows


def main():
    a = sys.argv[1:]
    if not a or '--help' in a or '-h' in a:
        print(__doc__)
        return 0
    if a[0] == '--diff':
        if len(a) != 3:
            print(__doc__)
            return 2
        A, B = (json.load(open(x)) for x in a[1:])
        sa = {r['flag']: r['set'] for r in A['flags']}
        n = 0
        for r in B['flags']:
            if sa.get(r['flag']) != r['set']:
                n += 1
                print('flag %d (%s, %s): %s -> %s' % (r['flag'], r['package'], r['use'], sa.get(r['flag']), r['set']))
        print('%d flag(s) changed' % n)
        return 0
    port = a[0]
    if port == '41335':
        print('refusing port 41335 (Mat\'s own PPSSPP profile)')
        return 2
    opt = lambda k: [a[i + 1] for i, x in enumerate(a) if x == k and i + 1 < len(a)]  # noqa: E731
    wanted = registry_flags([n for v in opt('--registry') for n in v.split(',') if n])
    wanted += [(int(x, 0), 'extra', '') for x in opt('--flag')]
    if not wanted:
        print('nothing to read: give --registry and/or --flag')
        return 2
    try:
        base, rows = read_flags(port, wanted)
    except (OSError, ConnectionError) as e:
        print('debugger connection failed: %s' % e)
        return 2
    print('flag array at 0x%08X' % base)
    for r in rows:
        print('flag %5d  +0x%03X bit 0x%08X  %-5s  %s: %s' % (r['flag'], r['word_off'], r['bit'],
                                                            {True: 'SET', False: 'clear', None: '?'}[r['set']],
                                                            r['package'], r['use']))
    for out in opt('--json'):
        json.dump({'port': port, 'array': base, 'flags': rows}, open(out, 'w'), indent=1)
        print('wrote', out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
