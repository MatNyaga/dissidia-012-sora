"""P2.18 / track F5 (notes/phase2/P2.18-string-codecs.md): make packages/testfighter-3 = packages/testfighter-2 (the P2.15
owner-34 TEST FIGHTER, read only here) PLUS rows through the new identity codecs, so it adds entries next to Sora in the
tables that only one package could edit before.

  python3 -I tools/pkg/make_testfighter3.py [--clean CLEAN.iso] [--base packages/testfighter-2]
                                            [--out packages/testfighter-3] [--replace] [--dry]

In plain words: the same never-released Cloud copy on owner 34, now also with its own move names, an item name + help
text, a music name, two battle subtitles, a Battle Tips topic, a command chart and a CPU random-assist row. None of
them is game text: the texts are the package's own short test strings; Cloud's command chart record is named by where
it sits on the player's clean disc (raw_from), and the vanilla placeholders it rewrites are named by the sha256 of
their clean text (old_sha256), never shipped.

Rows added on top of testfighter-2 (codecs: tools/pkg/containers.py, spec docs/PACKAGE-FORMAT.md §16.5):
  ability_text    strtab.v1 replace placeholder names 1083 (fits: written in place) and 1084 (longer: appended)
  ablt_rows       the test fighter's rows 0x2200 / 0x2201 get name ids 1083 / 1084 (so the menus show them)
  item_texts      strtab.v1 add item.bin 766 + item_help.bin 788 (no item uses them: codec proof only)
  bgm_names       strtab.v1 add bgm_name.bin 135 (codec proof only)
  voice_subtitles strtab.v1 add line ids 1190 / 1191 (free slots; no voice line uses them: codec proof only)
  battle_tips     manual.v1 add topic row 202 (Character Info, after Sora's 201) + tips_texts text.v1 186 (title) /
                  187 (page) in mess_pk_customize_common_0 group 2
  cmd_list        cmdlist.v1 add a record for ability 0x2200 = Cloud's 0x0D00 record (raw_from) with the id set
  assist_bin      acas.v1 owner:34 (Cloud's acas row as owner 34, flag 3200 = picked only once the fighter is unlocked,
                  every vanilla main fighter may get it) + main:34 (a CPU Test Fighter may get a random assist)
  eqpm_presets    unchanged from testfighter-2 (Chaos's unreferenced preset 78 rewritten = the start-equipment preset)
NEVER released. OUT is written as OUT.tmp, sealed, validated with packages/engine + packages/sora-C, then renamed.
"""
import argparse
import copy
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
for _p in (HERE, os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import containers as K  # noqa: E402
import pkgformat as P  # noqa: E402

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
BASE = os.path.join(ROOT, 'packages/testfighter-2')
OUT = os.path.join(ROOT, 'packages/testfighter-3')
ENGINE = os.path.join(ROOT, 'packages/engine')
SORA_C = os.path.join(ROOT, 'packages/sora-C')
VERSION = '0.3.0'
LANG = 'pkg:general_archive/main/EN/main_lang.bin!'
NS = {'ability': LANG + 'ability.bin', 'item': LANG + 'item.bin', 'item_help': LANG + 'item_help.bin',
      'bgm': LANG + 'bgm_name.bin', 'voice': 'pkg:general_archive/field/EN/field_lang.bin!battle_voice_name.bin',
      'manual': 'pkg:general_archive/main/main.bin!manual_param.bin', 'cmd': 'pkg:command_list_param.bin',
      'acas': 'pkg:general_archive/main/main.bin!system.bin!acas',
      'tips': 'pkg:text/EN/mess_pk_customize_common_0.bin#2',
      'ablt': 'pkg:general_archive/main/main.bin!system.bin!ablt'}
ABILITY = {1083: (0x2200, 'Test Strike'), 1084: (0x2201, 'Test Fighter Combo')}   # placeholder id -> (ablt row, name)
ITEM, ITEM_HELP = (766, 'Test Item'), (788, 'Test item text (F5 codec test).')
BGM = (135, 'Test Theme')
SUBTITLES = {1190: 'Test line one.', 1191: 'Test line two.'}
TIP_ROW, TIP_TITLE, TIP_PAGE = 202, 186, 187
TIP_TEXTS = {TIP_TITLE: '◇Character Info: TEST FIGHTER',
             TIP_PAGE: 'Test Fighter\nAn engine test copy of Cloud.\nNever released.'}
CMD_SRC, CMD_DST = 0x0D00, 0x2200
ACAS_SRC, OWNER, UNLOCK_FLAG = 13, 34, 3200
VANILLA_MAINS = sum(1 << o for o in range(1, 33) if o != 23)        # owners 1..32 except Chaos (23), as the game's rows


def sha(b):
    return hashlib.sha256(b).hexdigest()


def u16z(s, align=2):
    b = (s + '\0').encode('utf-16-le')
    return b + b'\0' * ((-len(b)) % align)


def u8z(s):
    b = s.encode('utf-8') + b'\0'
    return b + b'\0' * (len(b) % 2)


def frm(N, ns, off, n):
    b = N.get(ns)[off:off + n]
    assert len(b) == n, (ns, off, n)
    return {'ns': ns, 'off': off, 'len': n, 'sha256': sha(b)}, b


def f5_rows(N):
    """{table: [rows]} the rows this package adds through the P2.18 codecs (+ the text.v1 tip texts)"""
    rows = {}

    def add(t, r):
        rows.setdefault(t, []).append(r)
    _, _, _, ab = K.strtab_decode(N.get(NS['ability']))
    for tid, (_, name) in sorted(ABILITY.items()):
        add('ability_text', {'codec': 'strtab.v1', 'key': {'at': tid}, 'ns': NS['ability'], 'op': 'replace',
                             'raw': u16z(name).hex(), 'old_raw': '', 'old_sha256': sha(ab[tid]), 'text': name,
                             'note': 'unreferenced vanilla placeholder name %d (guarded by the sha256 of its clean '
                                     'text, not shipped)' % tid})
    add('item_texts', {'codec': 'strtab.v1', 'key': {'at': ITEM[0]}, 'ns': NS['item'], 'op': 'add',
                       'raw': u16z(ITEM[1]).hex(), 'text': ITEM[1], 'note': 'item name text (no item row uses it)'})
    add('item_texts', {'codec': 'strtab.v1', 'key': {'at': ITEM_HELP[0]}, 'ns': NS['item_help'], 'op': 'add',
                       'raw': u8z(ITEM_HELP[1]).hex(), 'text': ITEM_HELP[1], 'note': 'item help text (UTF-8 table)'})
    add('bgm_names', {'codec': 'strtab.v1', 'key': {'at': BGM[0]}, 'ns': NS['bgm'], 'op': 'add',
                      'raw': u16z(BGM[1]).hex(), 'text': BGM[1], 'note': 'music name (no bgm row uses it)'})
    for lid, s in sorted(SUBTITLES.items()):
        add('voice_subtitles', {'codec': 'strtab.v1', 'key': {'at': lid}, 'ns': NS['voice'], 'op': 'add',
                                'raw': u16z(s, 4).hex(), 'text': s, 'note': 'battle subtitle line %d (free slot)' % lid})
    row = struct.pack('<bBhhhhh', 16, 1, TIP_ROW, -1, -1, -1, -1) + bytes([TIP_TITLE, TIP_PAGE]) + b'\xff' * 8
    add('battle_tips', {'codec': 'manual.v1', 'key': {'at': TIP_ROW}, 'ns': NS['manual'], 'op': 'add', 'raw': row.hex(),
                        'fields': {'category': 16, 'sub_list': 1, 'title_text': TIP_TITLE, 'page_texts': [TIP_PAGE]},
                        'note': 'Battle Tips -> Character Info topic (after Sora\'s 201 when Sora is installed)'})
    for tid, s in sorted(TIP_TEXTS.items()):
        add('tips_texts', {'codec': 'text.v1', 'key': {'at': tid}, 'ns': NS['tips'], 'op': 'add',
                           'raw': u16z(s).hex(), 'text': s})
    _, recs, _ = K.cmdlist_decode(N.get(NS['cmd']))
    ids = [struct.unpack_from('<H', r)[0] for r in recs]
    i = ids.index(CMD_SRC)
    f, _ = frm(N, NS['cmd'], K.CMD_HEAD + K.CMD_SMALL * struct.unpack_from('<h', N.get(NS['cmd']), 0x10)[0]
               + K.CMD_REC * i, K.CMD_REC)
    add('cmd_list', {'codec': 'cmdlist.v1', 'key': {'at': CMD_DST}, 'ns': NS['cmd'], 'op': 'add', 'raw_from': f,
                     'set': [[0, struct.pack('<H', CMD_DST).hex()]],
                     'note': "Cloud's command chart record for ability 0x%04X (clean disc, its texts are Cloud's) as "
                             "the test fighter's ability 0x%04X" % (CMD_SRC, CMD_DST)})
    _, arws, _ = K.acas_decode(N.get(NS['acas']))
    aown = [struct.unpack_from('<h', r)[0] for r in arws]
    i = aown.index(ACAS_SRC)
    f, _ = frm(N, NS['acas'], 16 + K.ACAS_ROW * i, K.ACAS_ROW)
    add('assist_bin', {'codec': 'acas.v1', 'key': {'at': 'owner:%d' % OWNER}, 'ns': NS['acas'], 'op': 'add',
                       'raw_from': f, 'set': [[0, struct.pack('<hh', OWNER, UNLOCK_FLAG).hex()],
                                              [8, struct.pack('<Q', VANILLA_MAINS).hex()]],
                       'fields': {'owner': OWNER, 'flag': UNLOCK_FLAG, 'like': ACAS_SRC},
                       'note': "CPU random assist: Cloud's acas row as owner 34; offered only once flag %d (the "
                               "unlock) is set; every vanilla main fighter (1-32 except 23) may get it" % UNLOCK_FLAG})
    add('assist_bin', {'codec': 'acas.v1', 'key': {'at': 'main:%d' % OWNER}, 'ns': NS['acas'], 'op': 'add', 'raw': '',
                       'note': 'a CPU Test Fighter (main fighter 34) may get a random assist from every row'})
    return rows


def ablt_names(base_rows):
    """the test fighter's ablt rows 0x2200 / 0x2201 -> the new name ids (one more 'set' entry each)"""
    out = copy.deepcopy(base_rows)
    want = {row: tid for tid, (row, _) in ABILITY.items()}
    hit = set()
    for r in out:
        if r.get('codec') == 'grid-id.v1' and r['key']['at'] in want:
            tid = want[r['key']['at']]
            r['set'] = (r.get('set') or []) + [[2, struct.pack('<H', tid).hex()]]
            r['note'] = (r.get('note', '') + ' P2.18: name text id %d (strtab.v1 row in ability_text).' % tid).strip()
            hit.add(r['key']['at'])
    assert hit == set(want), 'ablt rows %s not in the base package' % sorted(set(want) - hit)
    return out


def build(a):
    import pkg11
    out = os.path.realpath(a.out)
    if os.path.commonpath([out, os.path.join(ROOT, 'packages')]) != os.path.join(ROOT, 'packages') or \
            not os.path.basename(out).startswith('testfighter-') or out == os.path.realpath(a.base):
        raise SystemExit('--out must be a new packages/testfighter-N folder')
    if os.path.lexists(out) and not a.replace:
        raise SystemExit('%s exists (--replace rebuilds it)' % out)
    N = pkg11.Nodes(os.path.realpath(a.clean))
    base = os.path.realpath(a.base)
    man = json.load(open(os.path.join(base, 'manifest.json'), encoding='utf-8'))
    reg = json.load(open(os.path.join(base, 'registry.json'), encoding='utf-8'))
    rows = {t: json.load(open(os.path.join(base, 'rows', t + '.json'), encoding='utf-8'))['rows'] for t in man['rows']}
    rows['ablt_rows'] = ablt_names(rows['ablt_rows'])
    new = f5_rows(N)
    for t, rs in new.items():
        rows.setdefault(t, []).extend(rs)
    for t, rs in rows.items():                       # every raw_from / old_from resolves on this disc
        K.resolve_from(rs, N.get)
    for t in sorted(new):
        print('rows/%s.json: +%d rows (%s)' % (t, len(new[t]), ', '.join(sorted({r['codec'] for r in new[t]}))))
    if a.dry:
        print('--dry: nothing written')
        return 0
    tmp = out + '.tmp'
    if os.path.lexists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(os.path.join(tmp, 'rows'))
    for t, rs in rows.items():
        rs.sort(key=lambda r: (r['ns'], P.key_tuple(r['key'], ['at'])))
        with open(os.path.join(tmp, 'rows', t + '.json'), 'wb') as f:
            f.write(P.canon_bytes({'format_version': '1.1', 'table': t, 'key_fields': ['at'], 'rows': rs}))
    reg['note'] = ('P2.18 / F5 test fighter variant (notes/phase2/P2.18-string-codecs.md; packages/testfighter-3, made '
                   'by tools/pkg/make_testfighter3.py from packages/testfighter-2): the P2.15 Test Fighter (owner 34, '
                   'NEVER released) plus rows through strtab.v1 / manual.v1 / cmdlist.v1 / acas.v1. ' + reg.get('note', ''))
    with open(os.path.join(tmp, 'registry.json'), 'wb') as f:
        f.write(P.canon_bytes(reg))
    for k in ('inventory', 'package_sha256'):
        man.pop(k, None)
    man['version'] = VERSION
    man['rows'] = sorted(rows)
    al = man.setdefault('allocations', {})
    lang = 'general_archive/main/EN/main_lang.bin!'
    al['text_index'] = [
        {'ids': sorted(ABILITY), 'ns': lang + 'ability.bin', 'table': 'ability_text', 'role': 'reused_rows',
         'note': 'unreferenced vanilla placeholder names rewritten (strtab.v1 replace)'},
        {'ids': [ITEM[0]], 'ns': lang + 'item.bin', 'table': 'item_texts', 'note': 'strtab.v1 add'},
        {'ids': [ITEM_HELP[0]], 'ns': lang + 'item_help.bin', 'table': 'item_texts', 'note': 'strtab.v1 add'},
        {'ids': [BGM[0]], 'ns': lang + 'bgm_name.bin', 'table': 'bgm_names', 'note': 'strtab.v1 add'},
        {'ids': [TIP_TITLE, TIP_PAGE], 'ns': 'text/EN/mess_pk_customize_common_0.bin#2', 'table': 'tips_texts',
         'note': 'Battle Tips title + page (text.v1 add)'}]
    al['subtitle'] = [{'ids': sorted(SUBTITLES), 'note': 'battle_voice_name.bin free slots (strtab.v1 add)'}]
    al['battle_tips_row'] = [{'ids': [TIP_ROW], 'note': 'manual_param.bin topic row id (manual.v1 add)'}]
    al['cmd_record'] = [{'ids': [CMD_DST], 'note': 'command_list_param.bin record = ability id (cmdlist.v1 add)'}]
    man['provenance'] = {'clean_iso_sha256': man['base']['clean_iso_sha256'], 'tool': 'tools/pkg/make_testfighter3.py',
                         'tool_sha256': sha(open(os.path.abspath(__file__), 'rb').read())}
    bsha = json.load(open(os.path.join(base, 'manifest.json'), encoding='utf-8'))['package_sha256']
    man['notes'] = ('P2.18 / F5 owner-34 TEST FIGHTER 3 (Cloud copy, key tst034) = %s (package_sha256 %s) + rows '
                    'through the new ' % (os.path.relpath(base, ROOT), bsha) + 
                    'identity codecs (move names, item name + help, music name, 2 subtitles, a Battle Tips topic, a '
                    'command chart, a CPU random-assist row). NEVER RELEASE: every Cloud byte is copied from the '
                    'player\'s clean disc at install time. notes/phase2/P2.18-string-codecs.md')
    with open(os.path.join(tmp, 'manifest.json'), 'wb') as f:
        f.write(P.canon_bytes(man))
    P.seal(tmp)
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'validate.py'), ENGINE, SORA_C, tmp],
                       capture_output=True, text=True)
    print(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-400:])
    if r.returncode != 0:
        print(r.stdout[-3000:])
        raise SystemExit('validate failed; %s left for inspection' % tmp)
    if os.path.lexists(out):
        shutil.rmtree(out)
    os.rename(tmp, out)
    man = json.load(open(os.path.join(out, 'manifest.json'), encoding='utf-8'))
    print('wrote %s, package_sha256 %s' % (os.path.relpath(out, ROOT), man['package_sha256']))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--base', default=BASE)
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--replace', action='store_true')
    ap.add_argument('--dry', action='store_true')
    sys.exit(build(ap.parse_args()))


if __name__ == '__main__':
    main()
