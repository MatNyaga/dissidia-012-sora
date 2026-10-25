"""Validate fighter packages (P1.1, docs/PACKAGE-FORMAT.md). READ-ONLY: never writes anything, never opens an ISO.

  python3 -I tools/pkg/validate.py PKG_DIR [PKG_DIR ...] [--owner-tables FILE] [--pkginfo PACKAGE_INFO.BIN] [--strict]

Per package:
  1 schema       manifest.json, rows/*.json, patches/*.json, order.json against tools/pkg/schema/*.schema.json
                 (built-in JSON-Schema subset; no third-party module needed)
  2 canonical    every JSON file = sorted keys, 2-space indent, UTF-8, LF, final newline (pkgformat.canon_bytes)
  3 hashes       inventory lists every file (except manifest.json) with the right sha256 + size; nothing extra or
                 missing; package_sha256 matches; files[] sha256/size agree with the inventory
  4 table ids    every rows/<id>.json, patches/<id>.json, files[].table, allocation table, features[].table and
                 transitional patch id is an id in tools/dlc/owner_tables.json (kind sanity = warning)
  5 contents     row keys sorted + unique, op fields, raw length = row_size; patch edits aligned, sorted, no overlap;
                 allocations: known space, ids sorted/non-overlapping, limits, owner >= 34 -> objentry ids < 1338;
                 package paths unique by lower case and by PACKAGE hash; order.json keys exist
Across packages (all given dirs): unique id / owner / key, global allocation overlaps, same file or same row touched
twice, overlapping code edits, PACKAGE-hash clashes, requires/conflicts.
Optional --pkginfo (a PACKAGE_INFO.BIN you extracted yourself; read-only): 'add' paths must be new, 'replace' must exist.
Format 1.1 (P2.8, docs/PACKAGE-FORMAT.md §16; 1.0 packages are checked exactly as before):
  registry      a 1.1 fighter names "registry": "registry.json" (top-level file, in the inventory); its row owner /
                package = the manifest owner / id; layout C fighters require the engine package
  codecs        a 1.1 row may carry "codec" (odir.v1, acab.v1, text.v1, grid-id.v1, positional.v1, append.v1,
                pak-fill.v1, bytes.v1; tools/pkg/containers.py); key {"at": identity}: an integer, or "owner:k" for
                append.v1. A 1.1 row without a codec may not 'add' grid rows by final index, and byte-offset rows
                (bytes leaves) must say codec bytes.v1 (one editor per ns)
  across        a bytes.v1 ns edited by two packages = error; a layout pin on a container another package also edits
                = warning (the installer re-encodes it canonically, Mat Q-P28-M2)
  string tables (P2.18, docs/PACKAGE-FORMAT.md §16.5) strtab.v1 (ability / item / item_help / bgm_name /
                battle_voice_name; key = text id, replace needs old_sha256), manual.v1 (manual_param; key = row id),
                cmdlist.v1 (command_list_param; key = ability id), acas.v1 (system.bin acas; "owner:N" / "main:N")
  shared tables (P2.15, docs/PACKAGE-FORMAT.md §16.4) seco.v1 (brai seco; key "owner:N" / "set:ID" / "group:ID" /
                "0xc0:ID" ...), assist.v1 (assist.bin; key = owner, fields.actions), catalog.v1 (update_list_param;
                key = purchase flag, add needs fields.tab): each only on its own node; they may share the node with ONE
                package's bytes.v1 rows (bytes first, then the identity rows)
Exit 0 = valid (warnings allowed unless --strict), 1 = errors.
"""
import argparse
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pkgformat as P  # noqa: E402

# format 1.1 identity codecs (docs/PACKAGE-FORMAT.md §16; tools/pkg/containers.py CODECS_11)
CODECS_11 = ('odir.v1', 'acab.v1', 'text.v1', 'grid-id.v1', 'positional.v1', 'append.v1', 'pak-fill.v1', 'bytes.v1',
             'seco.v1', 'assist.v1', 'catalog.v1',
             'strtab.v1', 'manual.v1', 'cmdlist.v1', 'acas.v1')          # P2.18 (F5)
# P2.15 shared-table codecs: the one node each applies to (tools/pkg/containers.py LAYERED_11)
SHARED_NS = {'seco.v1': r'^pkg:battle_non_residing\.bin!brai\.0$', 'assist.v1': r'main\.bin!assist\.bin$',
             'catalog.v1': r'^pkg:update_list_param\.bin$'}
# P2.18 (F5, notes/phase2/P2.18-string-codecs.md): string tables, Battle Tips topics, command charts, CPU random assist
F5_NS = {'strtab.v1': r'(main_lang\.bin!(ability|item|item_help|bgm_name)\.bin|field_lang\.bin!battle_voice_name\.bin)$',
         'manual.v1': r'main\.bin!manual_param\.bin$', 'cmdlist.v1': r'^pkg:command_list_param\.bin$',
         'acas.v1': r'main\.bin!system\.bin!acas$'}

SCHEMA_DIR = os.path.join(HERE, 'schema')
ROOT = os.path.dirname(os.path.dirname(HERE))
OWNER_TABLES = os.path.join(ROOT, 'tools', 'dlc', 'owner_tables.json')
ROW_KINDS = {'data', 'text', 'menu-pack', 'save'}


# ---------------------------------------------------------------- JSON-Schema subset
PYTYPES = {'string': str, 'object': dict, 'array': list, 'boolean': bool}


def _type_ok(v, t):
    if t == 'integer':
        return isinstance(v, int) and not isinstance(v, bool)
    if t == 'number':
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == 'null':
        return v is None
    return isinstance(v, PYTYPES[t])


def schema_check(v, s, root, path='$'):
    """Return a list of error strings. Supports the keywords listed in manifest.schema.json 'description'."""
    errs = []
    if '$ref' in s:
        ref = s['$ref']
        if not ref.startswith('#/$defs/'):
            return ['%s: unsupported $ref %s' % (path, ref)]
        return schema_check(v, root['$defs'][ref[8:]], root, path)
    if 'type' in s:
        ts = s['type'] if isinstance(s['type'], list) else [s['type']]
        if not any(_type_ok(v, t) for t in ts):
            return ['%s: expected %s, got %s' % (path, '|'.join(ts), type(v).__name__)]
    if 'const' in s and v != s['const']:
        errs.append('%s: must be %r' % (path, s['const']))
    if 'enum' in s and v not in s['enum']:
        errs.append('%s: %r not in %s' % (path, v, s['enum']))
    if isinstance(v, str):
        if 'pattern' in s and not re.search(s['pattern'], v):
            errs.append('%s: %r does not match %s' % (path, v, s['pattern']))
        if len(v) < s.get('minLength', 0):
            errs.append('%s: shorter than %d' % (path, s['minLength']))
        if 'maxLength' in s and len(v) > s['maxLength']:
            errs.append('%s: longer than %d' % (path, s['maxLength']))
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if 'minimum' in s and v < s['minimum']:
            errs.append('%s: %r < %r' % (path, v, s['minimum']))
        if 'maximum' in s and v > s['maximum']:
            errs.append('%s: %r > %r' % (path, v, s['maximum']))
    if isinstance(v, list):
        if len(v) < s.get('minItems', 0):
            errs.append('%s: fewer than %d items' % (path, s['minItems']))
        if 'maxItems' in s and len(v) > s['maxItems']:
            errs.append('%s: more than %d items' % (path, s['maxItems']))
        if s.get('uniqueItems'):
            seen = [json.dumps(x, sort_keys=True) for x in v]
            if len(seen) != len(set(seen)):
                errs.append('%s: items not unique' % path)
        if 'items' in s:
            for i, x in enumerate(v):
                errs += schema_check(x, s['items'], root, '%s[%d]' % (path, i))
    if isinstance(v, dict):
        if len(v) < s.get('minProperties', 0):
            errs.append('%s: fewer than %d properties' % (path, s['minProperties']))
        for k in s.get('required', []):
            if k not in v:
                errs.append('%s: missing %r' % (path, k))
        props = s.get('properties', {})
        pprops = s.get('patternProperties', {})
        for k, x in v.items():
            sub = '%s.%s' % (path, k)
            if 'propertyNames' in s:
                errs += schema_check(k, s['propertyNames'], root, sub + '(name)')
            if k in props:
                errs += schema_check(x, props[k], root, sub)
                continue
            hit = False
            for pat, ps in pprops.items():
                if re.search(pat, k):
                    hit = True
                    errs += schema_check(x, ps, root, sub)
            if hit:
                continue
            ap = s.get('additionalProperties', True)
            if ap is False:
                errs.append('%s: unknown property' % sub)
            elif isinstance(ap, dict):
                errs += schema_check(x, ap, root, sub)
    for sub in s.get('allOf', []):
        errs += schema_check(v, sub, root, path)
    if 'anyOf' in s and not any(not schema_check(v, sub, root, path) for sub in s['anyOf']):
        errs.append('%s: matches none of anyOf' % path)
    if 'oneOf' in s:
        n = sum(1 for sub in s['oneOf'] if not schema_check(v, sub, root, path))
        if n != 1:
            errs.append('%s: matches %d of oneOf (need exactly 1)' % (path, n))
    return errs


def ns_file(ns):
    """Row namespace -> (target, file path) of the container it edits, or None (img:/save:)."""
    if ns.startswith('pkg:'):
        return ('package', ns[4:].split('!')[0].split('#')[0].lower())
    if ns.startswith('iso:'):
        return ('iso', ns[4:])
    return None


# ---------------------------------------------------------------- per package
class Pkg:
    def __init__(self, d):
        self.dir = d
        self.errs = []
        self.warns = []
        self.man = None
        self.rows = {}      # table id -> parsed rows file
        self.patches = {}   # site id -> parsed patches file
        self.order = None

    def e(self, msg):
        self.errs.append(msg)

    def w(self, msg):
        self.warns.append(msg)

    @property
    def name(self):
        return (self.man or {}).get('id') or self.dir


def load_json(pkg, rel, schema=None, schema_name=''):
    p = os.path.join(pkg.dir, rel)
    try:
        with open(p, 'rb') as f:
            raw = f.read()
        obj = json.loads(raw.decode('utf-8'))
    except (OSError, ValueError) as ex:
        pkg.e('%s: cannot read JSON (%s)' % (rel, ex))
        return None
    if raw != P.canon_bytes(obj):
        pkg.e('%s: not canonical JSON (sorted keys, indent 2, LF, final newline; run pkgformat.py seal)' % rel)
    if schema is not None:
        for m in schema_check(obj, schema, schema)[:40]:
            pkg.e('%s [%s]: %s' % (rel, schema_name, m))
    return obj


def version_ok(pkg, rel, fv):
    try:
        major, minor = (int(x) for x in fv.split('.'))
    except (ValueError, AttributeError):
        return
    if major != P.FORMAT_MAJOR:
        pkg.e('%s: format major %d unsupported (validator %d.%d)' % (rel, major, P.FORMAT_MAJOR, P.FORMAT_MINOR))
    elif minor > P.FORMAT_MINOR:
        pkg.e('%s: format %s newer than validator %d.%d - update tools/pkg' % (rel, fv, P.FORMAT_MAJOR, P.FORMAT_MINOR))


def _minor(fv):
    try:
        return int(str(fv).split('.')[1])
    except (IndexError, ValueError):
        return 0


def check_11(pkg, man, tables):
    """format 1.1 rules (only for 1.1 manifests / files)"""
    if man.get('kind') == 'fighter':
        if man.get('registry') != 'registry.json':
            pkg.e('manifest: a format 1.1 fighter needs "registry": "registry.json"')
        elif 'registry.json' not in (man.get('inventory') or {}):
            pkg.e('registry.json: missing from the inventory')
        else:
            try:
                sys.path.insert(0, os.path.join(ROOT, 'tools', 'dlc'))
                import registry as REG
                reg = REG.load_source(os.path.join(pkg.dir, 'registry.json'))
                row = reg.get('row', {})
                if row.get('owner') != man.get('owner'):
                    pkg.e('registry.json: row.owner %r != manifest owner %r' % (row.get('owner'), man.get('owner')))
                if reg.get('package') != man.get('id'):
                    pkg.e('registry.json: package %r != manifest id %r' % (reg.get('package'), man.get('id')))
            except (OSError, ValueError, KeyError, TypeError) as ex:
                pkg.e('registry.json: cannot read (%s)' % ex)
        if 'C' in man.get('layouts', []) and not any(r.get('id') == 'engine' for r in man.get('requires', [])):
            pkg.e('manifest: layout C needs requires engine')
        if man.get('features'):
            pkg.w('manifest: features in a 1.1 fighter (the registry source is the one source)')
    elif man.get('kind') == 'engine':
        if man.get('registry'):
            pkg.e('manifest: the engine package has no registry source')
        for t, doc in pkg.patches.items():
            if doc.get('set') != 'engine':
                pkg.e('patches/%s.json: set %r in the engine package (must be engine)' % (t, doc.get('set')))
    try:
        import containers as K
    except ImportError:
        K = None
    for t, doc in pkg.rows.items():
        if _minor(doc.get('format_version')) < 1:
            continue
        rel = 'rows/%s.json' % t
        if doc.get('codec') is not None:
            pkg.e('%s: format 1.1 puts the codec on each row, not on the file' % rel)
        for i, row in enumerate(doc.get('rows', [])):
            w = '%s rows[%d]' % (rel, i)
            c, at = row.get('codec'), (row.get('key') or {}).get('at')
            ns = row.get('ns', '')
            spec = K.leaf_codec(ns) if K else None
            if c is not None and c not in CODECS_11:
                pkg.e('%s: unknown codec %r' % (w, c))
            elif c == 'append.v1':
                if not (isinstance(at, str) and re.match(r'^[0-9]+:[0-9]+$', at)):
                    pkg.e('%s: append.v1 key at must be "owner:k"' % w)
            elif c in SHARED_NS:                                  # P2.15
                if not re.search(SHARED_NS[c], ns.lower()):
                    pkg.e('%s: %s applies only to %s' % (w, c, SHARED_NS[c]))
                if c == 'seco.v1':
                    if not (isinstance(at, str) and re.match(r'^(owner|set|group|0x(b4|c0|cc|f0)):-?[0-9]+$', at)):
                        pkg.e('%s: seco.v1 key at must be "owner:N", "set:ID", "group:ID" or "0xc0:ID" (0xb4 0xcc 0xf0)' % w)
                    if row.get('op') != 'add':
                        pkg.e('%s: seco.v1 rows are adds' % w)
                elif not isinstance(at, int) or isinstance(at, bool):
                    pkg.e('%s: %s key at must be an integer identity (%s)' % (
                        w, c, 'owner' if c == 'assist.v1' else 'purchase flag'))
                f = row.get('fields') or {}
                if c == 'assist.v1' and not isinstance(f.get('actions'), list):
                    pkg.e('%s: assist.v1 needs fields.actions (the action ids of its records)' % w)
                if c == 'catalog.v1' and row.get('op') == 'add' and not isinstance(f.get('tab'), int):
                    pkg.e('%s: catalog.v1 add needs fields.tab (0..4) and optional fields.after' % w)
                if row.get('op') not in ('add', 'replace'):
                    pkg.e('%s: %s op must be add or replace' % (w, c))
            elif c in F5_NS:                                      # P2.18
                if not re.search(F5_NS[c], ns.lower()):
                    pkg.e('%s: %s applies only to %s' % (w, c, F5_NS[c]))
                if c == 'acas.v1':
                    if not (isinstance(at, str) and re.match(r'^(owner|main):[0-9]+$', at)):
                        pkg.e('%s: acas.v1 key at must be "owner:N" or "main:N"' % w)
                elif not isinstance(at, int) or isinstance(at, bool):
                    pkg.e('%s: %s key at must be an integer identity (%s)' % (
                        w, c, {'strtab.v1': 'entry index = text id', 'manual.v1': 'row id',
                               'cmdlist.v1': 'ability id'}[c]))
                if c == 'strtab.v1' and row.get('op') == 'replace' and not row.get('old_sha256'):
                    pkg.e('%s: strtab.v1 replace needs old_sha256 (sha256 of the clean plain entry)' % w)
                if row.get('op') not in ('add', 'replace'):
                    pkg.e('%s: %s op must be add or replace' % (w, c))
            elif c in ('odir.v1', 'acab.v1', 'text.v1', 'grid-id.v1', 'positional.v1', 'pak-fill.v1'):
                if not isinstance(at, int) or isinstance(at, bool):
                    pkg.e('%s: %s key at must be an integer identity' % (w, c))
                if c == 'text.v1' and row.get('op') in ('replace', 'delete') and not row.get('old_sha256'):
                    pkg.e('%s: text.v1 %s needs old_sha256' % (w, row.get('op')))
            elif c is None:
                tail = K is not None and any(re.search(rx, ns.lower()) for rx in getattr(K, 'GRID_TAIL_APPEND', ()))
                if tail and row.get('op') == 'add':
                    # Phase 3 P3.4 (2026-10-23): owner-sorted grids (chrp) take a package row of owner o as an add at
                    # o - 1 past the clean end; the final index is derived (appended in owner order), so the key is
                    # the owner identity, not a final index (containers.GRID_TAIL_APPEND)
                    o = man.get('owner')
                    if not isinstance(at, int) or isinstance(at, bool) or not isinstance(o, int) or at != o - 1:
                        pkg.e('%s: an add to %s must be keyed at owner - 1 (%r)' % (
                            w, ns.rsplit('!', 1)[-1], None if not isinstance(o, int) else o - 1))
                elif spec and spec[0] in ('grid', 'grid-sec') and row.get('op') == 'add':
                    pkg.e('%s: grid add by final index in format 1.1 (use positional.v1 / grid-id.v1 / append.v1)' % w)
                if spec and spec[0] == 'bytes':
                    pkg.e('%s: byte-offset row in format 1.1 needs codec bytes.v1 (or an identity codec)' % w)


def check_package(pkg, S, tables, spaces):
    man = load_json(pkg, 'manifest.json', S['manifest'], 'manifest')
    if not isinstance(man, dict):
        return
    pkg.man = man
    version_ok(pkg, 'manifest.json', man.get('format_version'))
    tid = lambda t, where: t in tables or pkg.e('%s: %r is not an owner_tables.json id' % (where, t))  # noqa: E731

    # kind / owner / key consistency
    if man.get('kind') == 'fighter':
        if not isinstance(man.get('owner'), int) or not man.get('key'):
            pkg.e('manifest: a fighter package needs owner and key')
    elif man.get('owner') is not None:
        pkg.w('manifest: owner set on a non-fighter package')
    owner = man.get('owner') if isinstance(man.get('owner'), int) else None

    # ---- inventory / hashes
    inv = man.get('inventory') or {}
    disk = [r for r in P.walk_files(pkg.dir) if r != 'manifest.json']
    v11 = _minor(man.get('format_version')) >= 1
    for r in disk:
        top = r.split('/')[0]
        if r in P.TOP_FILES_11 and v11 and man.get('registry') == r:
            pass
        elif top not in P.TOP_DIRS and r != 'order.json':
            pkg.e('%s: file outside files/ rows/ patches/ (not allowed)' % r)
        if r not in inv:
            pkg.e('%s: on disk but not in manifest inventory' % r)
    for r in sorted(inv):
        p = os.path.join(pkg.dir, r)
        if not os.path.isfile(p):
            pkg.e('%s: in inventory but missing on disk' % r)
            continue
        size = os.path.getsize(p)
        if size != inv[r].get('size'):
            pkg.e('%s: size %d != inventory %s' % (r, size, inv[r].get('size')))
        if P.sha256_file(p) != inv[r].get('sha256'):
            pkg.e('%s: sha256 mismatch with inventory' % r)
    if man.get('package_sha256') and man['package_sha256'] != P.package_sha256(man):
        pkg.e('manifest: package_sha256 mismatch (manifest edited after sealing?)')

    # ---- files
    seen_lc, seen_hash = {}, {}
    for i, f in enumerate(man.get('files', [])):
        where = 'files[%d] %s' % (i, f.get('path'))
        tid(f.get('table'), where)
        rel = 'files/%s/%s' % (f.get('target'), f.get('path'))
        if f.get('produce'):
            if rel in inv:
                pkg.e('%s: produce=%s but bytes are shipped in %s' % (where, f['produce'], rel))
            if f['produce'] in ('clean_copy', 'stage_rename'):   # P2.9: a copy of another clean-disc file (S3: a
                if not f.get('from'):                              # map pack with its stage code renamed)
                    pkg.e('%s: produce %s needs "from" (the clean-disc file to copy)' % (where, f['produce']))
                if f['produce'] == 'stage_rename' and not (isinstance(f.get('rename'), list) and len(f['rename']) == 2):
                    pkg.e('%s: produce stage_rename needs "rename": [old code, new code]' % where)
                if 'C' not in man.get('layouts', []) or set(man.get('layouts', [])) - {'C'}:
                    pkg.e('%s: produce clean_copy is layout C only' % where)
                if f.get('action') != 'add':
                    pkg.e('%s: produce clean_copy adds a new file (action add)' % where)
        elif rel not in inv:
            pkg.e('%s: %s missing from inventory' % (where, rel))
        else:
            if inv[rel].get('sha256') != f.get('sha256') or inv[rel].get('size') != f.get('size'):
                pkg.e('%s: sha256/size differ from inventory' % where)
        if f.get('from') and f.get('produce') not in ('clean_copy', 'stage_rename'):
            pkg.e('%s: "from" only with produce clean_copy / stage_rename' % where)
        if f.get('target') == 'iso':
            if not str(f.get('path', '')).startswith('PSP_GAME/'):
                pkg.e('%s: iso path must start with PSP_GAME/' % where)
            if 'tier' in f:
                pkg.e('%s: tier only applies to target package' % where)
        else:
            if f.get('path', '').startswith('PSP_GAME/'):
                pkg.e('%s: package path looks like an ISO path' % where)
            lc = f.get('path', '').lower()
            if lc in seen_lc:
                pkg.e('%s: same package path (case-insensitive) as %s' % (where, seen_lc[lc]))
            seen_lc[lc] = f.get('path')
            h = P.pkg_hash(lc)
            if h in seen_hash and seen_hash[h] != lc:
                pkg.e('%s: PACKAGE hash %08x clashes with %s' % (where, h, seen_hash[h]))
            seen_hash[h] = lc
        if f.get('origin') == 'own' and f.get('action') == 'replace':
            pkg.w('%s: origin own but replaces a game file (check origin)' % where)
        if f.get('layouts') and not set(f['layouts']) <= set(man.get('layouts', [])):
            pkg.e('%s: layouts not a subset of manifest layouts' % where)
    paths = [(f.get('target'), f.get('path')) for f in man.get('files', [])]
    if paths != sorted(paths):
        pkg.e('manifest.files: not sorted by (target, path)')
    if len(set(paths)) != len(paths):
        pkg.e('manifest.files: duplicate entries')
    shipped = {'files/%s/%s' % tp for tp in paths}
    for r in inv:
        if r.startswith('files/') and r not in shipped:
            pkg.e('%s: file in files/ not described in manifest.files' % r)

    # ---- rows
    want_rows = set(man.get('rows', []))
    have_rows = {r[5:-5] for r in inv if r.startswith('rows/') and r.endswith('.json') and r.count('/') == 1}
    for r in inv:
        if r.startswith('rows/') and (r.count('/') != 1 or not r.endswith('.json')):
            pkg.e('%s: rows/ holds only <table id>.json files' % r)
    if man.get('rows', []) != sorted(man.get('rows', [])):
        pkg.e('manifest.rows: not sorted')
    for t in sorted(want_rows ^ have_rows):
        pkg.e('rows/%s.json: manifest.rows and rows/ disagree' % t)
    for t in sorted(have_rows):
        rel = 'rows/%s.json' % t
        tid(t, rel)
        if t in tables and tables[t]['kind'] not in ROW_KINDS:
            pkg.w('%s: owner_tables kind is %s (rows expected on data/text/menu-pack/save)' % (rel, tables[t]['kind']))
        doc = load_json(pkg, rel, S['rows'], 'rows')
        if not isinstance(doc, dict):
            continue
        version_ok(pkg, rel, doc.get('format_version'))
        pkg.rows[t] = doc
        if doc.get('table') != t:
            pkg.e('%s: table %r != file name' % (rel, doc.get('table')))
        kf = doc.get('key_fields') or []
        rs = doc.get('row_size')
        prev, keys = None, set()
        for i, row in enumerate(doc.get('rows', [])):
            w = '%s rows[%d]' % (rel, i)
            k = row.get('key') or {}
            if sorted(k) != sorted(kf):
                pkg.e('%s: key fields %s != key_fields %s' % (w, sorted(k), sorted(kf)))
                continue
            sk = (row.get('ns', ''), P.key_tuple(k, kf))
            if prev is not None and sk <= prev:
                pkg.e('%s: rows not sorted by (ns, key) or duplicate key' % w)
            prev = sk
            keys.add((row.get('ns'), json.dumps(k, sort_keys=True)))
            for fld in ('raw', 'old_raw'):
                if fld in row and isinstance(rs, int) and len(row[fld]) != 2 * rs:
                    pkg.e('%s: %s is %d bytes, row_size %d' % (w, fld, len(row[fld]) // 2, rs))
            for fld, dst in (('raw_from', 'raw'), ('old_from', 'old_raw')):     # P2.9: bytes taken from the clean disc
                f = row.get(fld)
                if f is None:
                    continue
                if dst in row:
                    pkg.e('%s: both %s and %s' % (w, fld, dst))
                if isinstance(f, dict) and isinstance(rs, int) and f.get('len') != rs:
                    pkg.e('%s: %s len %s, row_size %d' % (w, fld, f.get('len'), rs))
                if isinstance(f, dict) and not str(f.get('ns', '')).startswith('pkg:'):
                    pkg.e('%s: %s must name a pkg: node of the clean disc' % (w, fld))
            if row.get('set') is not None and not ('raw' in row or 'raw_from' in row):
                pkg.e('%s: set needs raw or raw_from' % w)
            if row.get('op') == 'patch':
                if len(row.get('old', '')) != len(row.get('new', '')) or not row.get('new'):
                    pkg.e('%s: patch old/new must be non-empty and equal length' % w)
                if isinstance(rs, int) and row.get('offset', 0) + len(row.get('new', '')) // 2 > rs:
                    pkg.e('%s: patch runs past row_size' % w)
            if row.get('op') == 'replace' and 'raw' in row and row.get('raw') == row.get('old_raw'):
                pkg.w('%s: replace with identical bytes' % w)
        doc['_keys'] = keys
        own = {(f.get('target'), f.get('path', '').lower() if f.get('target') == 'package' else f.get('path'))
               for f in man.get('files', [])}
        for ns in sorted({k[0] for k in keys}):
            if ns_file(ns) in own:
                pkg.e('%s: ns %s edits a file this package also ships whole (pick one)' % (rel, ns))

    # ---- patches
    want_p = set(man.get('patches', []))
    have_p = {r[8:-5] for r in inv if r.startswith('patches/') and r.endswith('.json') and r.count('/') == 1}
    if man.get('patches', []) != sorted(man.get('patches', [])):
        pkg.e('manifest.patches: not sorted')
    for t in sorted(want_p ^ have_p):
        pkg.e('patches/%s.json: manifest.patches and patches/ disagree' % t)
    spans = []
    for t in sorted(have_p):
        rel = 'patches/%s.json' % t
        tid(t, rel)
        if t in tables and tables[t]['kind'] not in ('code-site', 'iso-file'):
            pkg.w('%s: owner_tables kind is %s (patches expected on code-site/iso-file ids)' % (rel, tables[t]['kind']))
        doc = load_json(pkg, rel, S['patches'], 'patches')
        if not isinstance(doc, dict):
            continue
        version_ok(pkg, rel, doc.get('format_version'))
        pkg.patches[t] = doc
        if doc.get('site') != t:
            pkg.e('%s: site %r != file name' % (rel, doc.get('site')))
        if doc.get('layouts') and not set(doc['layouts']) <= set(man.get('layouts', [])):
            pkg.e('%s: layouts not a subset of manifest layouts' % rel)
        prev = None
        for i, ed in enumerate(doc.get('edits', [])):
            w = '%s edits[%d]' % (rel, i)
            try:
                va = int(ed.get('va', '0x0'), 16)
            except ValueError:
                continue
            if 'old' in ed:
                n = 4
                if va & 3:
                    pkg.e('%s: word edit at unaligned va' % w)
                if ed.get('old') == ed.get('new'):
                    pkg.w('%s: old == new' % w)
            else:
                n = len(ed.get('new_bytes') or '') // 2
                ob = ed.get('old_bytes')
                if ob is None and not ed.get('append'):
                    pkg.e('%s: old_bytes null needs append=true' % w)
                if ob is not None and len(ob) != len(ed.get('new_bytes') or ''):
                    pkg.e('%s: old_bytes/new_bytes length differ' % w)
            if 'append' in ed and 'old' in ed:
                pkg.e('%s: append only for byte edits' % w)
            key = (ed.get('image'), va)
            if prev is not None and key <= prev:
                pkg.e('%s: edits not sorted by (image, va)' % w)
            prev = key
            spans.append((ed.get('image'), va, va + n, t))
    spans.sort()
    for a, b in zip(spans, spans[1:]):
        if a[0] == b[0] and b[1] < a[2]:
            pkg.e('patches: %s %s 0x%08x overlaps %s 0x%08x' % (a[0], a[3], a[1], b[3], b[1]))
    pkg.spans = spans

    # ---- allocations
    pkg.alloc = []   # (space, ns, lo, hi | value, role)
    for space in sorted(man.get('allocations', {})):
        sp = spaces.get(space)
        if sp is None:
            pkg.e('allocations.%s: unknown space (tools/pkg/schema/spaces.json)' % space)
            continue
        ranges_by_ns = {}
        for j, a in enumerate(man['allocations'][space]):
            w = 'allocations.%s[%d]' % (space, j)
            tid(a.get('table', sp['table']), w)
            if sp.get('ns_required') and 'ns' not in a:
                pkg.e('%s: ns required for this space' % w)
            lim = sp.get('limits', {})
            bad = pkg.e if lim.get('level') == 'error' else pkg.w
            ns = a.get('ns', '')
            if sp['kind'] == 'int':
                if 'ids' not in a:
                    pkg.e('%s: int space needs ids' % w)
                    continue
                rs = P.norm_ids(a['ids'])
                for lo, hi in rs:
                    if lo > hi:
                        pkg.e('%s: range [%d, %d] reversed' % (w, lo, hi))
                    if lo < lim.get('min', 0) or ('max' in lim and hi > lim['max']):
                        bad('%s: %d..%d outside %s..%s' % (w, lo, hi, lim.get('min', 0), lim.get('max')))
                    cap = sp.get('owner_min_34_max')
                    if cap is not None and owner is not None and owner >= 34 and hi > cap:
                        pkg.e('%s: owner %d needs ids <= %d (P0.4 Cosmos rule), got %d' % (w, owner, cap, hi))
                if rs != sorted(rs):
                    pkg.e('%s: ids not sorted' % w)
                ranges_by_ns.setdefault(ns, []).extend((lo, hi, w) for lo, hi in rs)
                for lo, hi in rs:
                    pkg.alloc.append((space, ns, lo, hi, a.get('role', '')))
            else:
                if 'values' not in a:
                    pkg.e('%s: string space needs values' % w)
                    continue
                for v in a['values']:
                    if len(v) < lim.get('min_length', 0) or len(v) > lim.get('max_length', 1 << 30):
                        bad('%s: %r length outside limits' % (w, v))
                    pkg.alloc.append((space, ns, v, v, a.get('role', '')))
        for ns, rs in ranges_by_ns.items():
            rs.sort()
            for x, y in zip(rs, rs[1:]):
                if y[0] <= x[1]:
                    pkg.e('allocations.%s: %d..%d (%s) overlaps %d..%d (%s) inside this package'
                          % (space, x[0], x[1], x[2], y[0], y[1], y[2]))

    # ---- features
    for name, ft in sorted(man.get('features', {}).items()):
        tid(ft.get('table'), 'features.%s' % name)
        for s in ft.get('transitional_patches', []):
            if s not in have_p:
                pkg.e('features.%s: transitional patch %s has no patches/%s.json' % (name, s, s))

    # ---- order.json
    if 'order.json' in inv:
        doc = load_json(pkg, 'order.json', S['order'], 'order')
        if isinstance(doc, dict):
            version_ok(pkg, 'order.json', doc.get('format_version'))
            pkg.order = doc
            for i, sq in enumerate(doc.get('sequences', [])):
                w = 'order.json sequences[%d]' % i
                rd = pkg.rows.get(sq.get('table'))
                if rd is None:
                    pkg.e('%s: no rows/%s.json' % (w, sq.get('table')))
                    continue
                listed = [(sq.get('ns'), json.dumps(k, sort_keys=True)) for k in sq.get('keys', [])]
                if len(set(listed)) != len(listed):
                    pkg.e('%s: duplicate keys' % w)
                for k in listed:
                    if k not in rd['_keys']:
                        pkg.e('%s: key %s not in rows/%s.json ns %s' % (w, k[1], sq.get('table'), sq.get('ns')))
                inns = {k for k in rd['_keys'] if k[0] == sq.get('ns')}
                if inns - set(listed):
                    pkg.e('%s: sequence must list every row of ns %s (%d missing)' % (w, sq.get('ns'), len(inns - set(listed))))

    # ---- format 1.1
    if v11:
        check_11(pkg, man, tables)


# ---------------------------------------------------------------- across packages
def cross_check(pkgs, spaces, errs, warns):
    def uniq(field):
        seen = {}
        for p in pkgs:
            v = (p.man or {}).get(field)
            if v is None:
                continue
            if v in seen:
                errs.append('%s %r used by both %s and %s' % (field, v, seen[v], p.name))
            seen[v] = p.name
    for f in ('id', 'owner', 'key'):
        uniq(f)
    ids = {p.name: p for p in pkgs}
    for p in pkgs:
        for r in p.man.get('requires', []):
            if r['id'] not in ids:
                warns.append('%s requires %s %s (not among the checked packages)' % (p.name, r['id'], r['version']))
            else:
                try:
                    have = tuple(int(x) for x in ids[r['id']].man['version'].split('.'))
                    need = tuple(int(x) for x in r['version'][2:].split('.'))
                except (KeyError, ValueError, AttributeError):
                    continue   # malformed version: already a schema error
                ok = have >= need if r['version'].startswith('>=') else have == need
                if not ok:
                    errs.append('%s requires %s %s, found %s' % (p.name, r['id'], r['version'], ids[r['id']].man['version']))
        for c in p.man.get('conflicts', []):
            if c in ids:
                errs.append('%s conflicts with %s' % (p.name, c))
    # allocations
    pool = {}
    for p in pkgs:
        for space, ns, lo, hi, role in p.alloc:
            sp = spaces.get(space, {})
            if sp.get('scope') != 'global':
                continue
            pool.setdefault((space, ns), []).append((lo, hi, p.name, role))
    for (space, ns), items in sorted(pool.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        if spaces[space]['kind'] == 'string':
            for i, a in enumerate(items):
                for b in items[i + 1:]:
                    if a[2] != b[2] and (a[0].startswith(b[0]) or b[0].startswith(a[0])):
                        errs.append('allocation %s: %r (%s) clashes with %r (%s)' % (space, a[0], a[2], b[0], b[2]))
            continue
        items.sort()
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                if b[0] > a[1]:
                    break
                if a[2] != b[2]:
                    fmt = '0x%08x' if space == 'code_cave' else '%d'
                    errs.append(('allocation %s%s: ' + fmt + '..' + fmt + ' (%s) overlaps ' + fmt + '..' + fmt + ' (%s)')
                                % (space, ' ns=' + ns if ns else '', a[0], a[1], a[2], b[0], b[1], b[2]))
    # files, rows, code
    fseen, hseen, rseen = {}, {}, {}
    for p in pkgs:
        for f in p.man.get('files', []):
            k = (f['target'], f['path'].lower() if f['target'] == 'package' else f['path'])
            if k in fseen:
                errs.append('file %s:%s touched by both %s and %s' % (k[0], f['path'], fseen[k], p.name))
            fseen[k] = p.name
            if f['target'] == 'package':
                h = P.pkg_hash(f['path'])
                if h in hseen and hseen[h][0] != f['path'].lower():
                    errs.append('PACKAGE hash %08x: %s (%s) vs %s (%s)' % (h, f['path'], p.name, hseen[h][0], hseen[h][1]))
                hseen[h] = (f['path'].lower(), p.name)
        for t, doc in p.rows.items():
            for k in doc.get('_keys', ()):
                kk = (t,) + k
                if kk in rseen:
                    errs.append('row %s %s %s touched by both %s and %s' % (t, k[0], k[1], rseen[kk], p.name))
                rseen[kk] = p.name
    for p in pkgs:
        for t, doc in p.rows.items():
            for ns in sorted({k[0] for k in doc.get('_keys', ())}):
                tgt = ns_file(ns)
                if tgt in fseen and fseen[tgt] != p.name:
                    errs.append('%s rows/%s.json edits %s, which %s replaces whole' % (p.name, t, ns, fseen[tgt]))
    # format 1.1: exclusive (byte-offset) nodes and layout pins
    excl, editors = {}, {}
    for p in pkgs:
        for t, doc in p.rows.items():
            nss = {k[0] for k in doc.get('_keys', ())}
            for ns in nss:
                root = ns[4:].split('!')[0].split('#')[0].lower() if ns.startswith('pkg:') else ns
                editors.setdefault(root, set()).add(p.name)
            for r in doc.get('rows', []):
                if r.get('codec') == 'bytes.v1':
                    ns = r.get('ns')
                    if ns in excl and excl[ns] != p.name:
                        errs.append('bytes.v1 rows on %s from both %s and %s (byte offsets do not compose; no identity '
                                    'codec yet)' % (ns, excl[ns], p.name))
                    excl[ns] = p.name
    for p in pkgs:
        for t, doc in p.rows.items():
            for ns, k in doc.get('_keys', ()):
                if '"layout"' in k and ns.startswith('pkg:'):
                    root = ns[4:].split('!')[0].split('#')[0].lower()
                    if len(editors.get(root, ())) > 1:
                        warns.append('%s: layout pin on %s, also edited by %s -> canonical re-encode (Q-P28-M2)'
                                     % (p.name, ns, ', '.join(sorted(editors[root] - {p.name}))))
    spans = sorted(s + (p.name,) for p in pkgs for s in getattr(p, 'spans', []))
    for a, b in zip(spans, spans[1:]):
        if a[0] == b[0] and b[1] < a[2] and a[4] != b[4]:
            errs.append('code %s 0x%08x (%s/%s) overlaps 0x%08x (%s/%s)' % (a[0], a[1], a[4], a[3], b[1], b[4], b[3]))


def pkginfo_check(pkgs, path, errs):
    with open(path, 'rb') as f:
        info = f.read()
    n, = struct.unpack_from('<I', info, 8)
    hashes = {struct.unpack_from('<I', info, 16 + i * 12)[0] for i in range(n)}
    for p in pkgs:
        for f in p.man.get('files', []):
            if f['target'] != 'package':
                continue
            present = P.pkg_hash(f['path']) in hashes
            if f['action'] == 'add' and present:
                errs.append('%s: add %s but its hash is already in %s' % (p.name, f['path'], path))
            if f['action'] == 'replace' and not present:
                errs.append('%s: replace %s but it is not in %s' % (p.name, f['path'], path))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('packages', nargs='+')
    ap.add_argument('--owner-tables', default=OWNER_TABLES)
    ap.add_argument('--pkginfo')
    ap.add_argument('--strict', action='store_true', help='warnings count as errors')
    a = ap.parse_args()
    with open(a.owner_tables, encoding='utf-8') as f:
        tables = {t['id']: t for t in json.load(f)['tables']}
    S = {}
    for n in ('manifest', 'rows', 'patches', 'order'):
        with open(os.path.join(SCHEMA_DIR, n + '.schema.json'), encoding='utf-8') as f:
            S[n] = json.load(f)
    with open(os.path.join(SCHEMA_DIR, 'spaces.json'), encoding='utf-8') as f:
        spaces = json.load(f)['spaces']
    for sp in spaces.values():
        if sp['table'] not in tables:
            sys.exit('spaces.json names unknown owner_tables id %s' % sp['table'])

    pkgs, bad = [], 0
    for d in a.packages:
        p = Pkg(d)
        if not os.path.isfile(os.path.join(d, 'manifest.json')):
            p.e('no manifest.json')
        else:
            check_package(p, S, tables, spaces)
        pkgs.append(p)
    gerr, gwarn = [], []
    good = [p for p in pkgs if p.man is not None]
    cross_check(good, spaces, gerr, gwarn)
    if a.pkginfo:
        pkginfo_check(good, a.pkginfo, gerr)
    for p in pkgs:
        ne = len(p.errs) + (len(p.warns) if a.strict else 0)
        bad += ne
        m = p.man or {}
        print('%s %s  (%s %s, owner %s, key %s, %d files, %d row tables, %d patch sites)'
              % ('FAIL' if ne else 'OK  ', p.dir, m.get('id'), m.get('version'), m.get('owner'), m.get('key'),
                 len(m.get('files', [])), len(p.rows), len(p.patches)))
        for x in p.errs:
            print('  ERROR %s' % x)
        for x in p.warns:
            print('  warn  %s' % x)
    if len(pkgs) > 1 or gerr or gwarn:
        for x in gerr:
            print('ERROR (across packages) %s' % x)
        for x in gwarn:
            print('warn  (across packages) %s' % x)
        bad += len(gerr) + (len(gwarn) if a.strict else 0)
    print('VALID' if not bad else 'INVALID (%d problem%s)' % (bad, '' if bad == 1 else 's'))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
