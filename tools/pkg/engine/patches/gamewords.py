"""Game words by address + sha256 (F9 export follow-up; notes/phase2/P2.16-export.md §5-§6 decision D1).

In plain words: a few engine tools must know some of the game's own words: to check that a disc is the one they expect
before they write, to write the game's words back on a rollback, or to list what an engine changed. They used to carry
those words in their source. Now they carry only WHERE the words are, how many, and a sha256 of them, and read the
words from the player's own clean disc when they run. A different disc gives a clear refusal instead of a silent
mismatch. Nothing the tools produce changes (the same words come back, checked).

Two sources:
  clean   the clean dump (dumps/ULUS10566.iso by default; its EBOOT is decrypted in memory by tools/pkg/rowgen.py)
  r4      the frozen P2.3 oracle disc dumps/ULUS10566-P2-oracle-R4.iso (only the P2.3 history tools need it: they
          patch discs made from it)

  digest(words)                        sha256 hex of the words (little-endian u32, in order)
  digest_u16(values)                   sha256 hex of u16 values (little-endian, in order)
  clean(img, va, n, sha, path=None)    n words of the clean image at va, checked
  clean_u16(img, va, n, sha, path)     n u16 values of the clean image at va, checked
  r4(img, va, n, sha, path=None)       n words of the oracle image at va, checked
  loader_doc(path=None, clean_path=None)     tools/pkg/engine/patches/engine-loader.json with its game words filled in
  extra_prx_doc(path=None, clean_path=None)  tools/pkg/engine/patches/extra_prx.json with its old words filled in
  fill_loader(doc) / fill_extra_prx(doc)     the same for a document in memory (a full document comes back as is)
  stored_loader(doc) / stored_extra_prx(doc) full document -> the stored form (make_manifest.py writes these)
img: 'E' / 'EBOOT', 'M' / 'OVL_MENU_APP', 'B' / 'OVL_BATTLE_APP'.
Self-test (no disc): python3 -I tools/pkg/engine/patches/gamewords.py
"""
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../../..'))
CLEAN_ISO = os.path.join(ROOT, 'dumps/ULUS10566.iso')
R4_ISO = os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso')
LOADER_JSON = os.path.join(HERE, 'engine-loader.json')
EXTRA_PRX_JSON = os.path.join(HERE, 'extra_prx.json')
NAMES = {'E': 'EBOOT', 'M': 'OVL_MENU_APP', 'B': 'OVL_BATTLE_APP',
         'EBOOT': 'EBOOT', 'OVL_MENU_APP': 'OVL_MENU_APP', 'OVL_BATTLE_APP': 'OVL_BATTLE_APP'}
SHORT = {'EBOOT': 'E', 'OVL_MENU_APP': 'M', 'OVL_BATTLE_APP': 'B'}


class WordsMismatch(SystemExit):
    pass


def digest(words):
    return hashlib.sha256(struct.pack('<%dI' % len(words), *[w & 0xFFFFFFFF for w in words])).hexdigest()


def digest_u16(vals):
    return hashlib.sha256(struct.pack('<%dH' % len(vals), *[v & 0xFFFF for v in vals])).hexdigest()


def _check(words, sha, what):
    if digest(words) != sha:
        raise WordsMismatch('%s: the words read are not the expected ones (sha256 mismatch) - wrong disc?' % what)
    return list(words)


def _add_path(p):
    if p not in sys.path:
        sys.path.append(p)                # appended, never in front: the callers' own import order stays


def clean_image(img, path=None):
    """(bytes, base) of a clean image (rostergen's cached rowgen.DiscImages of the clean dump)"""
    _add_path(os.path.join(ROOT, 'tools/pkg'))
    import rostergen as RG
    name = NAMES[img]
    imgs = RG.clean_images(path or CLEAN_ISO)
    return bytes(imgs.img[name]), RG.RG.IMAGES[name][1]


def clean(img, va, n, sha, path=None):
    data, base = clean_image(img, path)
    return _check(struct.unpack_from('<%dI' % n, data, va - base), sha,
                  'clean %s 0x%08X (%d words)' % (NAMES[img], va, n))


def clean_u16(img, va, n, sha, path=None):
    data, base = clean_image(img, path)
    vals = list(struct.unpack_from('<%dH' % n, data, va - base))
    if digest_u16(vals) != sha:
        raise WordsMismatch('clean %s 0x%08X (%d u16): sha256 mismatch - wrong disc?' % (NAMES[img], va, n))
    return vals


_R4 = {}


def _names_module():
    """tools/pkg/engine/patches/p23_names.py (its ISO reader), never the tools/pkg/p23_names.py wrapper"""
    m = sys.modules.get('p23_names')
    if m is not None and os.path.dirname(os.path.abspath(getattr(m, '__file__', '') or '')) == HERE:
        return m
    import importlib.util
    spec = importlib.util.spec_from_file_location('_gw_p23_names', os.path.join(HERE, 'p23_names.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def r4(img, va, n, sha, path=None):
    p = os.path.realpath(path or R4_ISO)
    if p not in _R4:
        if not os.path.isfile(p):
            raise WordsMismatch('the P2.3 oracle disc %s is needed for these words (P2.3 history tools only)' % p)
        _R4[p] = _names_module().load(p)
    short = SHORT.get(NAMES[img])
    if short not in _R4[p]:
        raise WordsMismatch('oracle image %s is not read by p23_names.load' % NAMES[img])
    return _check(_R4[p][short].words(va, n), sha, 'oracle %s 0x%08X (%d words)' % (NAMES[img], va, n))


# ------------------------------------------------------------------ the module-loader patch files
def _eboot_words(vas, clean_path):
    data, base = clean_image('EBOOT', clean_path)
    return [struct.unpack_from('<I', data, va - base)[0] for va in vas]


def fill_loader(d, clean_path=None):
    """engine-loader.json document -> its full shape (words: va / old / new, context: va / value). The stored file
    keeps only the addresses, our new words and sha256 values of the game's words; those come from the clean dump."""
    if 'old_sha256' not in d:
        return d                          # a full document (older engines): nothing to fill in
    vas = [int(w['va'], 16) for w in d['words']]
    old = _check(_eboot_words(vas, clean_path), d['old_sha256'], 'engine-loader.json old words')
    cvas = [int(c['va'], 16) for c in d['context']]
    ctx = _check(_eboot_words(cvas, clean_path), d['context_sha256'], 'engine-loader.json context words')
    out = {k: v for k, v in d.items() if k not in ('old_sha256', 'context_sha256', 'game_words')}
    out['words'] = [dict(va=w['va'], old='0x%08X' % o, new='0x%08X' % o if w.get('same') else w['new'])
                    for w, o in zip(d['words'], old)]
    out['context'] = [dict(va=c['va'], value='0x%08X' % v) for c, v in zip(d['context'], ctx)]
    return out


def fill_extra_prx(d, clean_path=None):
    """extra_prx.json document (package patch shape) -> with the old words filled in from the clean dump"""
    if 'old_sha256' not in d:
        return d
    vas = [int(e['va'], 16) for e in d['edits']]
    old = _check(_eboot_words(vas, clean_path), d['old_sha256'], 'extra_prx.json old words')
    out = {k: v for k, v in d.items() if k not in ('old_sha256', 'game_words')}
    out['edits'] = [dict(image=e['image'], new=e['new'], old='0x%08x' % o, va=e['va']) for e, o in zip(d['edits'], old)]
    return out


def loader_doc(path=None, clean_path=None):
    with open(path or LOADER_JSON, encoding='utf-8') as f:
        return fill_loader(json.load(f), clean_path)


def extra_prx_doc(path=None, clean_path=None):
    with open(path or EXTRA_PRX_JSON, encoding='utf-8') as f:
        return fill_extra_prx(json.load(f), clean_path)


GAME_WORDS_NOTE = ("the game's own words are not stored here, only their addresses and sha256 values; "
                   'tools/pkg/engine/patches/gamewords.py reads them from the clean dump and checks them')


def stored_loader(full):
    """full engine-loader document -> the stored form: addresses, our new words ('same': the game's word stays),
    sha256 of the game's words (old + context)"""
    out = dict(full)
    out['words'] = [dict(va=w['va'], same=True) if w['old'] == w['new'] else dict(va=w['va'], new=w['new'])
                    for w in full['words']]
    out['context'] = [dict(va=c['va']) for c in full['context']]
    out['old_sha256'] = digest([int(w['old'], 16) for w in full['words']])
    out['context_sha256'] = digest([int(c['value'], 16) for c in full['context']])
    out['game_words'] = GAME_WORDS_NOTE
    return out


def stored_extra_prx(full):
    """full extra_prx document -> the stored form: edits without the old words + their sha256"""
    out = dict(full)
    out['edits'] = [dict(image=e['image'], va=e['va'], new=e['new']) for e in full['edits']]
    out['old_sha256'] = digest([int(e['old'], 16) for e in full['edits']])
    out['game_words'] = GAME_WORDS_NOTE
    return out


def selftest():
    w = [0x12345678, 0, 0xFFFFFFFF]
    assert digest(w) == hashlib.sha256(bytes.fromhex('7856341200000000ffffffff')).hexdigest()
    assert digest_u16([0x1234, 0xFFFF]) == hashlib.sha256(bytes.fromhex('3412ffff')).hexdigest()
    try:
        _check(w, '0' * 64, 'x')
        raise AssertionError('mismatch not refused')
    except WordsMismatch:
        pass
    print('gamewords selftest: PASS')


if __name__ == '__main__':
    selftest()
