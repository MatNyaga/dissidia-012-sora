"""Read-only static release checks on one candidate ISO (QA category B). Never writes the ISO.

  python3 -I tools/qa/static_checks.py ISO [--json OUT.json]

Each check prints PASS / FAIL / INFO with evidence. Case IDs refer to tools/qa/20261016-release-qa.
Run it inside a read-only sandbox if you like (bwrap --ro-bind / / ...); it only opens files 'rb'.
Exit (2026-10-22): 0 = no FAIL case, 1 = at least one FAIL case (it used to exit 0 even then), 2 = usage.
"""
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
from comb_patch import pkg_offset, read_at, use_iso  # noqa: E402
from mpk import entries  # noqa: E402
from ability_text import decode as text_decode  # noqa: E402
import fep_edit as E  # noqa: E402

if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):      # 2026-10-22: real help (was a traceback)
    print(__doc__.strip())
    sys.exit(0 if len(sys.argv) >= 2 else 2)
ISO = sys.argv[1]
use_iso(ISO)
import comb_patch  # noqa: E402
comb_patch.enable_extra_idx()      # 2026-10-22 P2.8: layout B / C discs list Sora's files in EXTRA.IDX
RES = []


def rec(case, status, what, evidence):
    RES.append({'case': case, 'status': status, 'check': what, 'evidence': evidence})
    print('%-10s %-5s %s :: %s' % (case, status, what, evidence))


def get(path):
    try:
        st, sz = pkg_offset(path)
    except SystemExit:
        return None
    with open(ISO, 'rb') as f:
        return read_at(f, st, sz)


def arc(d):
    n = struct.unpack_from('<I', d, 4)[0]
    return {t: d[o:o + z] for _, t, o, z in [struct.unpack_from('<I4sII', d, 16 + i * 16) for i in range(n)]}


def members(d):
    return {nm: d[o:o + n] for nm, o, n in entries(d)}


main = members(get('general_archive/main/main.bin'))
system = arc(main['system.bin'])
lang = members(get('general_archive/main/EN/main_lang.bin'))
objx = get('obj/p_sev120.objx')
oc = {(t, tag): objx[o:o + z] for t, tag, o, z in E.arc_entries(objx)}
och = {tag: d for (t, tag), d in oc.items()}

# ---------------------------------------------------------------- chrp owner 33 (X07, Trinity variant)
cr = system[b'chrp']
nr = struct.unpack_from('<I', cr, 4)[0]
rows = {cr[8 + i * 144]: cr[8 + i * 144:8 + (i + 1) * 144] for i in range(nr)}
r33 = rows.get(33)
v0c = struct.unpack_from('<H', r33, 0x0C)[0]
rec('X07', 'PASS' if v0c == 0xC03 else 'FAIL', 'chrp 33 +0x0C EX-damage flag = 0xC03', '0x%X' % v0c)
rec('X01', 'PASS' if r33[7] == 1 else 'FAIL', 'chrp 33 +7 burst variant = 1 (Sora TRI controller)', str(r33[7]))
rec('O01', 'INFO', 'chrp owner rows', '%d rows, owners %s' % (nr, sorted(rows)))

# ---------------------------------------------------------------- ablt (cap, Sora rows, references) C01/F01
ab = system[b'ablt']
na = struct.unpack_from('<I', ab, 8)[0]
rec('F01', 'PASS' if na <= 832 else 'FAIL', 'ablt rows <= patched cap 832', '%d rows' % na)
sora = []
for i in range(na):
    r = ab[16 + i * 40:16 + (i + 1) * 40]
    if r[1] == 33:
        aid, nid, did = struct.unpack_from('<3H', r)
        sora.append((aid, nid, did, struct.unpack_from('<H', r, 12)[0], r[22], r[23]))
names = text_decode(next(v for k, v in lang.items() if k == 'ability.bin'))
comb = och[b'comb']
nc = struct.unpack_from('<H', comb, 2)[0]
acts = {}
for o in struct.unpack_from('<%dI' % nc, comb, 4):
    aid, n, alt, parent = struct.unpack_from('<HHhh', comb, o)
    acts[aid] = [struct.unpack_from('<HHhBB', comb, o + 8 + k * 8) for k in range(n)]
missing = [hex(a[0]) for a in sora if a[3] != 65535 and a[3] not in acts]
rec('C01', 'PASS' if not missing else 'FAIL', 'every Sora ablt row -> existing comb action',
    '%d Sora abilities, %d comb actions, unresolved %s' % (len(sora), len(acts), missing or 'none'))

# plya pieces
pl = och[b'plya']
npl = struct.unpack_from('<I', pl, 4)[0]
pieces = {}
for i in range(npl):
    r = pl[8 + i * 116:8 + (i + 1) * 116]
    pieces[struct.unpack_from('<H', r, 0)[0]] = r
bad = sorted({hex(s[0]) for a in acts.values() for s in a if s[0] not in pieces})
rec('C01', 'PASS' if not bad else 'FAIL', 'every comb step piece exists in plya', '%d pieces; missing %s' % (npl, bad or 'none'))

# p_se motion table + blocks + atkp hit ids
t7, t8 = oc[(7, b'p_se')], oc[(8, b'p_se')]
m7 = struct.unpack_from('<I', t7, 4)[0]
mot = {}
for k in range(m7):
    mid, blk, var = struct.unpack_from('<HHH', t7, 8 + 8 * k)
    mot.setdefault(mid, []).append((blk, var))
nblk = struct.unpack_from('<I', t8, 4)[0]


def blocks(t8):
    out = {}
    for b in range(nblk):
        o, = struct.unpack_from('<I', t8, 8 + 4 * b)
        e1, = struct.unpack_from('<H', t8, o + 4)
        k, mains, ones = o + 8, [], []
        for _ in range(t8[o + 2]):
            c = t8[k + 5]
            mains.append(struct.unpack_from('<HH', t8, k) + (t8[k + 4], t8[k + 6], bytes(t8[k + 7:k + 12]),
                                                             struct.unpack_from('<%dI' % c, t8, k + 12)))
            k += 12 + 4 * c
        k = o + e1
        for _ in range(t8[o + 3]):
            c = t8[k + 3]
            ones.append((struct.unpack_from('<H', t8, k)[0], t8[k + 2], bytes(t8[k + 4:k + 8]),
                         struct.unpack_from('<%dI' % c, t8, k + 8)))
            k += 8 + 4 * c
        out[b] = (mains, ones)
    return out


BL = blocks(t8)
used = {s[0] for a in acts.values() for s in a}
nomot = sorted(hex(p) for p in used if struct.unpack_from('<H', pieces[p], 0x1c)[0] not in mot) if not bad else []
rec('C01', 'PASS' if not nomot else 'FAIL', 'every used piece motion (+0x1c) has a p_se script row',
    '%d used pieces, %d motion rows, %d blocks; without script %s' % (len(used), m7, nblk, nomot or 'none'))
badblk = sorted({b for v in mot.values() for b, _ in v if b >= nblk})
rec('C01', 'PASS' if not badblk else 'FAIL', 'every p_se motion row points at an existing block', 'bad %s' % (badblk or 'none'))
at = och[b'atkp']
nat = struct.unpack_from('<I', at, 4)[0]
hits = [struct.unpack_from('<I', at, 8 + i * 68)[0] for i in range(nat)]
rec('C01', 'PASS' if hits == sorted(hits) and len(set(hits)) == len(hits) else 'FAIL', 'atkp hit ids sorted + unique (binary search)',
    '%d hits' % nat)
hs = set(hits)
dang = set()
for b, (mains, ones) in BL.items():
    for f0, f1, op, var, cond, p in mains:
        if op == 0x00 and p and p[0] not in hs:
            dang.add((b, hex(p[0])))
rec('C01', 'PASS' if not dang else 'FAIL', 'every hitbox event (op 0x00) param0 -> existing atkp hit',
    'dangling %s' % (sorted(dang)[:12] or 'none'))
stuck = sorted(hex(p) for p in used if pieces[p][5] == 2 and struct.unpack_from('<H', pieces[p], 0x1e)[0] == 101)
rec('T02/C07', 'PASS' if not stuck else 'FAIL', 'no ground-only used piece ends in fall motion 101 (stuck-fall rule)',
    'offenders %s' % (stuck or 'none'))

# ---------------------------------------------------------------- Trinity timing (X02 / X01)
def motion_block(mid):
    return mot.get(mid, [(None, None)])[0][0]


want_brv = [(136, 151), (155, 159), (171, 178), (184, 193), (205, 210), (219, 231), (237, 246), (249, 259), (273, 286)]
for mid in (8500, 8501):
    b = motion_block(mid)
    if b is None:
        rec('X02', 'FAIL', 'motion %d has a script block' % mid, 'missing')
        continue
    mains, ones = BL[b]
    hb = [(f0, f1, op, p[0] if p else None) for f0, f1, op, var, cond, p in mains if op in (0x00, 0x43)]
    snd = [(fr, p) for fr, op, cond, p in ones if op == 3]
    rec('X02', 'INFO', 'motion %d block %d hit windows' % (mid, b),
        '; '.join('%d-%d op%02x hit %s' % (a, c, o, hex(h) if h is not None else '-') for a, c, o, h in hb) +
        ' | sound one-shots ' + ', '.join('%d:%s' % (fr, [x % 1000 for x in p][:2]) for fr, p in snd))
    if mid == 8500:
        win = [(a, c) for a, c, o, h in hb]
        brv_ok = all(w in win for w in want_brv)
        hp = [(a, c) for a, c, o, h in hb if (a, c) == (333, 343)]
        cue = [fr for fr, p in snd if fr == 333 and any(x % 1000 == 96 or x % 100 == 96 for x in p)]
        rec('X02', 'PASS' if brv_ok and hp and cue else 'FAIL', 'motion 8500 = approved BRV windows + HP 333-343 + cue 96 @333',
            'BRV %s, HP %s, cue96@333 %s' % ('all 9 present' if brv_ok else 'MISMATCH', bool(hp), bool(cue)))

# ---------------------------------------------------------------- items / equipment (E01)
it = system[b'item']
n, sets = struct.unpack_from('<II', it, 8)
ids = [struct.unpack_from('<H', it, 16 + i * 104)[0] for i in range(n)]
ok = ids == sorted(ids) and len(set(ids)) == len(ids) and n <= 683 and ids[-4:] == [678, 679, 680, 681]
rec('E01', 'PASS' if ok else 'FAIL', 'item table sorted/unique, <= 683 loader rows, 678..681 last', '%d rows, last %s, gap 673 %s' % (n, ids[-3:], 673 not in ids))
import spot33_exitems as X  # noqa: E402
from spot33_desc import decode as d16  # noqa: E402
K = X.text_key()
tn, th = d16(lang['item.bin']), X.u8_decode(lang['item_help.bin'], K)
for iid in (678, 679, 680, 681):
    if iid not in ids:
        rec('E01/U04', 'FAIL', 'item %d present' % iid, 'missing from item table')
        continue
    r = it[16 + ids.index(iid) * 104:16 + (ids.index(iid) + 1) * 104]
    nid, hid = struct.unpack_from('<HH', r, 2)
    mask = struct.unpack_from('<I', r, 0x18)[0]
    nm = tn[nid].decode('utf-16-le', 'replace').rstrip('\0') if nid < len(tn) else '?'
    hp = th[hid].decode('utf-8', 'replace').rstrip('\0') if hid < len(th) else '?'
    rec('E01/U04', 'PASS' if nm and hp and nm != '?' and hp != '?' else 'FAIL', 'item %d name/help text present' % iid,
        'name[%d]=%r help[%d]=%r mask 0x%x' % (nid, nm, hid, hp[:120], mask))
eq = system.get(b'eqpm')
rec('E01/F01', 'PASS' if eq is not None and len(eq) == 16136 else 'FAIL', 'eqpm chunk exactly 16136 B', '%s B' % (len(eq) if eq else None))

# ---------------------------------------------------------------- objentry (F01 / U01 / U02)
ob = main['objentry.bin']
head, n = struct.unpack_from('<II', ob, 0)
rows_ = [ob[8 + i * 68:8 + (i + 1) * 68] for i in range(n)]
oids = [struct.unpack_from('<H', r, 0)[0] for r in rows_]
s33 = [(struct.unpack_from('<H', r, 0)[0], r[7], r[8], r[0x24:0x34].split(b'\0')[0].decode('latin1')) for r in rows_ if r[6] == 33]
import collections  # noqa: E402
dups = sorted(k for k, v in collections.Counter(oids).items() if v > 1)
rec('F01', 'PASS' if n <= 1194 and len(ob) <= 0x13d30 and oids == sorted(oids) and dups == [5, 188] else 'FAIL',
    'objentry rows <= 1194 (0x13d30 buffer), sorted, no new duplicate ids (vanilla already repeats 5 and 188)',
    '%d rows (vanilla 1170), %d B, duplicate ids %s' % (n, len(ob), dups))
rec('U01/T08', 'PASS' if {k for _, k, kind, _ in s33 if kind == 0} >= {1, 2, 3, 4, 5, 6} else 'FAIL',
    'owner-33 objentry costume rows 1..6 (kind 0)', '; '.join('%d:c%d/k%d %s' % x for x in s33))

# ---------------------------------------------------------------- package files / model budget (F01, U01)
GMO_CEIL = 2506640
gm = {}
for k in range(1, 7):
    d = get('obj/P_SEV120_%dP.gmo' % k)
    gm[k] = d
sizes = {k: (len(d) if d else None) for k, d in gm.items()}
rec('F01/U01', 'PASS' if all(s and s <= GMO_CEIL for s in sizes.values()) else 'FAIL', 'P_SEV120_1P..6P.gmo present and <= %d B' % GMO_CEIL, str(sizes))
one = gm[1]
for k in range(2, 7):
    d = gm[k]
    if d and len(d) == len(one):
        diff = [i for i in range(0, len(d), 4) if d[i:i + 4] != one[i:i + 4]]
        lo, hi = (diff[0], diff[-1]) if diff else (None, None)
        tex0 = one.find(b'MIG.')
        rec('U01/X04', 'PASS' if diff and lo >= tex0 else 'FAIL', 'costume %d GMO differs from 1P only inside texture data' % k,
            '%d differing words, range 0x%x-0x%x, textures start 0x%x (motions/bones/meshes identical)' % (len(diff), lo or 0, hi or 0, tex0))
    else:
        rec('U01/X04', 'INFO', 'costume %d GMO vs 1P' % k, 'size differs %s vs %s' % (len(d) if d else None, len(one)))
for p in ('obj/P_SEV120_1P_A.gmo', 'obj/P_SEV120_2P_A.gmo', 'obj/P_SEV120_3P_A.gmo', 'obj/p_sev120_a.objx',
          'voice/EN/battle/voice_P_SEV120_00.scd', 'voice/EN/battle/voice_P_SEV120_a_00.scd'):
    d = get(p)
    rec('F01', 'INFO', 'size ' + p, '%s B' % (len(d) if d else 'MISSING'))
for k in range(1, 7):
    for ext in ('cosx', 'exex'):
        d = get('obj/P_SEV120_%dP.%s' % (k, ext))
        if k == 1:
            base = {ext: d}
        rec('T10/U01', 'INFO' if d else 'FAIL', 'obj/P_SEV120_%dP.%s present%s' % (k, ext, '' if k == 1 else ' (= 1P)'),
            '%s B %s' % (len(d) if d else 'MISSING', '' if k == 1 or not d else ('same as 1P' if d == get('obj/P_SEV120_1P.%s' % ext) else 'DIFFERS from 1P')))

# objx chunk sizes (effects / sound budgets)
rec('F01/T01', 'PASS' if len(och[b'effe']) == 848640 else 'FAIL', 'effe chunk exactly 848640 B', '%d B' % len(och[b'effe']))
rec('F01/U06', 'PASS' if len(och[b'snd_']) <= 540 * 1024 else 'FAIL', 'Sora snd_ bank within ~540 KB working budget', '%d B' % len(och[b'snd_']))
rec('F01', 'INFO', 'objx size', '%d B, sha %s' % (len(objx), hashlib.sha256(objx).hexdigest()[:16]))

# PACKAGE_INFO entries (room)
with open(ISO, 'rb') as f:
    f.seek(26000 * 2048 + 8)
    cnt, = struct.unpack('<I', f.read(4))
rec('F01', 'INFO', 'PACKAGE_INFO entries', '%d (clean 11043 per notes; "~120 more" room note in HANDOFF §7)' % cnt)

# ---------------------------------------------------------------- texts (U05, U03)
cust = get('text/EN/mess_pk_customize_ability_0.bin')
ng, = struct.unpack_from('<H', cust, 10)
g0o, g0s = struct.unpack_from('<II', cust, 0x10)
g0 = cust[g0o:g0o + g0s]
gn, = struct.unpack_from('<H', g0, 0)
offs = struct.unpack_from('<%dH' % (gn + 1), g0, 0)
from voice_text import KEY  # noqa: E402


def entry(lid):
    p = offs[lid] * 2
    ln, = struct.unpack_from('<H', g0, p)
    return bytes(c ^ KEY[(2 * lid + 18 + j) % 32] for j, c in enumerate(g0[p + 2:p + 2 + ln])).decode('utf-16-le', 'replace').rstrip('\0')


stale = []
for aid, nid, did, act, typ, ga in sora:
    t = entry(did + 1) if did + 1 <= gn else '?'
    nm = names[nid + 1].rstrip('\0') if nid + 1 < len(names) else '?'
    if 'fireball' in t.lower():
        stale.append('%s (desc %d): %r' % (nm, did, t))
rec('U05', 'FAIL' if stale else 'PASS', 'no Sora ability help still says "fireball" (Fire is now a ring/flame)', '; '.join(stale) or 'none')
rec('U04', 'INFO', 'Sora abilities (name / desc)', ' | '.join('%04x %s' % (a[0], names[a[1] + 1].rstrip('\0') if a[1] + 1 < len(names) else '?') for a in sora))

if '--json' in sys.argv:
    open(sys.argv[sys.argv.index('--json') + 1], 'w').write(json.dumps(RES, indent=1) + '\n')

N_FAIL = sum(1 for r in RES if r['status'] == 'FAIL')
if N_FAIL:
    print('static_checks: %d FAIL case(s)' % N_FAIL)
sys.exit(1 if N_FAIL else 0)
