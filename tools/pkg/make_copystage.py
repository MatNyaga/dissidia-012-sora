"""S2 (notes/stages/S2-design.md): make a COPY-STAGE test package (manifest kind "stage") from the player's clean disc.

In plain words: a new Quick Battle stage slot that loads an existing arena. The package holds no game bytes: its one
row tells the installer to copy the base stage's mapentry.bin row from the clean disc at install time and give the
copy a new map id. The installer (engine >= 2.8.7) then adds the stage to the Quick Battle stage list (next stage
bit, cell = bit + 1), the Original Quest editor list and the mapentry load buffer.

  python3 -I tools/pkg/make_copystage.py --base-map 37 --map-id 215 --out packages/stage-copy-orgs [--dry]
    --base-map   vanilla Quick Battle map id whose arena, name frame, preview and OQ picture the copy uses
                 (37 = Order's Sanctuary, normal version; see notes/stages/S0-research.md §2)
    --map-id     the new map id (215..254, unique among the installed stage packages)
    --unlock-flag  -1 = always listed (default) or a save flag
Never writes under dumps/ or into an existing folder; reads the clean dump only.
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../..'))
sys.dont_write_bytecode = True
for _p in (HERE, os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import containers as K  # noqa: E402
import pkgformat as P  # noqa: E402

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
CLEAN_SHA = 'df94177d3e194e82800a574b50b61ee3c7be6caa877c8e82242a41af75d1ab6e'
NS = 'pkg:general_archive/main/main.bin!mapentry.bin'
ROW, HDR = 92, 8
MAP_LO, MAP_HI = 215, 254
# stage names: the same 75-entry group sits in 8 text packs (2026-10-24 runtime: the Original Quest editor reads
# creation_room #2, so a name written only to md_list / dungeon showed as an empty line there)
NAME_NS = tuple('pkg:text/EN/mess_pk_%s_0.bin#%d' % t for t in (
    ('chara_select', 1), ('creation_room', 2), ('dungeon', 1), ('loading', 3), ('md_list', 3), ('story_mode', 11),
    ('update_list', 1), ('worldmap', 6)))
NAME_ID0 = 75                                         # S2.1: map 215 -> text id 75, 216 -> 76 ... (unique per map id)
QB_MAPS = (21, 22, 24, 26, 27, 28, 29, 30, 31, 32, 37, 36, 33, 34, 35, 140, 139, 137, 138, 4, 5, 7, 9, 10, 11, 12,
           13, 14, 15, 20, 19, 16, 17, 18)              # the 34 Quick Battle maps (cells 1..34, map table variant 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--base-map', type=int, default=37)
    ap.add_argument('--map-id', type=int, required=True)
    ap.add_argument('--unlock-flag', type=int, default=-1)
    ap.add_argument('--out', required=True)
    ap.add_argument('--id', help='package id (default: the --out folder name)')
    ap.add_argument('--name', help='display name (default "Copy of <base stage key>")')
    ap.add_argument('--name-text', help='S2.1: the stage\'s own name (English; shown where the game reads mapentry '
                    '+0x4A: Original Quest editor, battle); default = the base stage\'s name')
    ap.add_argument('--code', help='S3: the stage\'s own code (3..5 lowercase letters / digits, like org50): its own files (copies of the '
                    'base stage\'s, renamed), music bit and code value (engine >= 2.8.9)')
    ap.add_argument('--version', default='0.1.0')
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    out = os.path.realpath(a.out)
    if 'dumps' in out.split(os.sep) or os.path.commonpath([out, os.path.join(ROOT, 'packages')]) != \
            os.path.join(ROOT, 'packages'):
        raise SystemExit('--out must be a new folder under packages/')
    if os.path.lexists(out):
        raise SystemExit('%s exists' % out)
    if not MAP_LO <= a.map_id <= MAP_HI:
        raise SystemExit('--map-id %d: %d..%d' % (a.map_id, MAP_LO, MAP_HI))
    if a.base_map not in QB_MAPS:
        raise SystemExit('--base-map %d is not one of the 34 Quick Battle maps %s' % (a.base_map, QB_MAPS))
    import pkg11
    N = pkg11.Nodes(os.path.realpath(a.clean))
    data = N.get(NS)
    n = struct.unpack_from('<I', data, 4)[0]
    ids = [struct.unpack_from('<I', data, HDR + ROW * i)[0] for i in range(n)]
    if a.map_id in ids:
        raise SystemExit('map id %d is a vanilla mapentry row' % a.map_id)
    i = ids.index(a.base_map)
    off = HDR + ROW * i
    raw = data[off:off + ROW]
    key = raw[0x0C:0x20].split(b'\0')[0].decode('ascii')
    code = raw[0x20:0x2A].split(b'\0')[0].decode('ascii')
    pid = a.id or os.path.basename(out)
    name = a.name or 'Copy of %s' % key
    row = {'codec': 'grid-id.v1', 'ns': NS, 'op': 'add', 'key': {'at': a.map_id},
           'raw_from': {'ns': NS, 'off': off, 'len': ROW, 'sha256': K._sha(raw)},
           'set': [[0, struct.pack('<I', a.map_id).hex()]],
           'fields': {'id': a.map_id, 'base_map': a.base_map, 'key': key, 'code': code},
           'note': 'copy of the clean mapentry row of map %d (%s, stage code %s) with map id %d, taken from the clean '
                   'disc at install time' % (a.base_map, key, code, a.map_id)}
    rows = {'mapentry': [row]}
    text_id = None
    if a.name_text:                                    # S2.1: own name = a new text id in the two stage-name groups
        text_id = NAME_ID0 + (a.map_id - MAP_LO)
        raw_t = (a.name_text + '\0').encode('utf-16-le')
        for tns in NAME_NS:
            lay, ents = K.text_decode(N.get(tns))
            if text_id < len(ents):
                raise SystemExit('%s: text id %d is a vanilla entry (%d)' % (tns, text_id, len(ents)))
        rows['stage_names'] = [{'codec': 'text.v1', 'ns': tns, 'op': 'add', 'key': {'at': text_id}, 'raw': raw_t.hex(),
                                'fields': {'id': text_id, 'text': a.name_text},
                                'note': 'S2.1 stage name of map %d (mapentry +0x4A)' % a.map_id} for tns in NAME_NS]
        row['set'].append([0x4A, struct.pack('<h', text_id).hex()])
        row['fields']['name_text'] = text_id
    files = []
    stage = {'map_id': a.map_id, 'base_map': a.base_map, 'unlock_flag': a.unlock_flag}
    if text_id is not None:
        stage['name_text'] = text_id
    if a.code:                                         # S3: own code = the base's files under the new code
        import re
        import equiv
        from pkghash import pkg_hash
        c = a.code
        if not re.match(r'^[a-z][a-z0-9]{2,4}$', c):         # 3..5 chars: '<code>_route' must fit the row's 12 bytes
            raise SystemExit('--code %r: 3..5 lowercase letters / digits, a letter first (like the vanilla codes)' % c)
        vanilla = {r[0x20:0x2A].split(b'\0')[0].decode('ascii').lower() for r in
                   (data[HDR + ROW * i:HDR + ROW * (i + 1)] for i in range(n))}
        if c in vanilla:
            raise SystemExit('--code %s is a vanilla stage code' % c)
        D = equiv.Disc(os.path.realpath(a.clean))
        base_c = code.lower()
        for kind, src, dst in (('clean_copy', 'map/%s.gmo' % base_c, 'map/%s.gmo' % c),
                               ('clean_copy', 'map/%s.id' % base_c, 'map/%s.id' % c),
                               ('stage_rename', 'map/maparc_%s_1.mpk' % base_c, 'map/maparc_%s_1.mpk' % c),
                               ('stage_rename', 'map/maparc_%s_2.mpk' % base_c, 'map/maparc_%s_2.mpk' % c),
                               ('stage_rename', 'map/maparc_%s_3.mpk' % base_c, 'map/maparc_%s_3.mpk' % c)):
            if pkg_hash(src) not in D.prows:
                raise SystemExit('base stage file %s is not on the clean disc' % src)
            if pkg_hash(dst) in D.prows:
                raise SystemExit('%s already exists on the clean disc (name hash)' % dst)
            ent = {'action': 'add', 'from': src, 'origin': 'derived', 'path': dst, 'produce': kind, 'table': 'stage_files',
                   'target': 'package', 'note': '%s of the clean disc file %s, made at install time' % (
                       'copy' if kind == 'clean_copy' else 'stage-code rename (%s -> %s)' % (base_c, c), src)}
            if kind == 'stage_rename':
                ent['rename'] = [base_c, c]
            import pkgapply
            b = pkgapply.produce(kind, D, dst, ent)
            ent['sha256'], ent['size'] = P.sha256_bytes(b) if hasattr(P, 'sha256_bytes') else __import__('hashlib').sha256(b).hexdigest(), len(b)
            files.append(ent)
        for off, ln in ((0x20, 10), (0x2A, 14), (0x38, 12), (0x4C, 16)):     # code, <code>_fobj, <code>_route, .arr stem
            f0 = raw[off:off + ln].split(b'\0')[0].decode('ascii')
            nf = f0.replace(base_c, c).replace(base_c.upper(), c)
            if len(nf) >= ln:
                raise SystemExit('mapentry field +0x%X: %r too long for %d bytes' % (off, nf, ln))
            row['set'].append([off, nf.encode('ascii').ljust(ln, b'\0').hex()])
        row['fields']['code'] = c
        stage['code'], stage['base_code'] = c, base_c
    K.resolve_from([row], N.get)                       # (the guard: the clean bytes are what the row names)
    man = {'format': P.FORMAT, 'format_version': '1.1', 'id': pid, 'version': a.version, 'kind': 'stage',
           'display_names': {'EN': name}, 'distribution': 'never-publish-raw',
           'base': {'serial': 'ULUS10566', 'clean_iso_sha256': CLEAN_SHA},
           'requires': [{'id': 'engine', 'version': '>=2.8.9' if a.code else '>=2.8.7'}], 'layouts': ['C'],
           'stage': stage,
           'allocations': dict({'map_id': [{'ids': [a.map_id], 'note': 'mapentry row %d (stage packages 215..254)' %
                                            a.map_id}]}, **({'stage_name_text': [{'ids': [text_id], 'note': 'stage name '
                                            'text id (75 + map id - 215)'}]} if text_id is not None else {})),
           'files': sorted(files, key=lambda f: (f['target'], f['path'])), 'rows': sorted(rows), 'patches': [], 'features': {},
           'provenance': {'clean_iso_sha256': CLEAN_SHA, 'tool': 'tools/pkg/make_copystage.py',
                          'tool_sha256': P.sha256_file(os.path.abspath(__file__))},
           'notes': ('S2 COPY-STAGE test package: map %d = a copy of map %d (%s, code %s): the same arena, name frame, '
                     'preview picture and Original Quest picture; stage bit / cell are given at install time. '
                     'NEVER RELEASE as is: test package.' % (a.map_id, a.base_map, key, code)),
           'inventory': {}, 'package_sha256': ''}
    print('stage: map %d = copy of map %d (%s, code %s), unlock flag %d, id %s%s' % (
        a.map_id, a.base_map, key, code, a.unlock_flag, pid, ', name text %d %r' % (text_id, a.name_text) if text_id else ''))
    if a.dry:
        print('--dry: nothing written')
        return 0
    tmp = out + '.tmp'
    os.makedirs(os.path.join(tmp, 'rows'))
    for t, rs in rows.items():
        rs.sort(key=lambda r: (r['ns'], P.key_tuple(r['key'], ['at'])))
        with open(os.path.join(tmp, 'rows', t + '.json'), 'wb') as f:
            f.write(P.canon_bytes({'format_version': '1.1', 'table': t, 'key_fields': ['at'], 'rows': rs}))
    with open(os.path.join(tmp, 'manifest.json'), 'wb') as f:
        f.write(P.canon_bytes(man))
    P.seal(tmp)
    os.rename(tmp, out)
    man = json.load(open(os.path.join(out, 'manifest.json'), encoding='utf-8'))
    print('wrote %s (package_sha256 %s)' % (os.path.relpath(out, ROOT), man['package_sha256']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
