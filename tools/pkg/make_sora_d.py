"""F4 (docs/FUTURE-PLAN.md, notes/phase2/P2.17-sora-d.md): make packages/sora-D = packages/sora-C with Sora's CPU AI,
assist and PP Catalog rows written in the P2.15 identity codecs (seco.v1 / assist.v1 / catalog.v1,
docs/PACKAGE-FORMAT.md §16.4) instead of bytes.v1. Mat said yes (P2.15 Q1). sora-C is only read.

  python3 -I tools/pkg/make_sora_d.py build [--src packages/sora-C] [--out packages/sora-D] [--clean ISO] [--version 1.1.0] [--dry]
  python3 -I tools/pkg/make_sora_d.py verify [--src packages/sora-C] [--pkg packages/sora-D] [--clean ISO]

build: the three rows files rows/brai_seco.json, rows/assist_bin.json, rows/pp_catalog.json are re-expressed by
  tools/pkg/p215_shared.py (seco_rows_from / assist_rows_from / catalog_rows_from); every other file is copied byte
  for byte; manifest: version bumped (default 1.1.0), provenance.tool / tool_sha256 = this tool, notes; then sealed
  (pkgformat.seal: inventory + package_sha256). PROOF before anything is written, from the clean bytes:
    1 per node: clean + the identity rows = clean + sora-C's bytes.v1 rows (byte for byte);
    2 per PACKAGE file those nodes live in (battle_non_residing.bin, general_archive/main/main.bin,
      update_list_param.bin): every sora-C row of that file applied with the old rows vs with the new rows = same.
  OUT must not exist; written as OUT.tmp and renamed at the end. Refuses frozen folders and anything under dumps/.
verify: builds again into a scratch folder (outside the repo) and compares every file with PKG byte for byte
  (reproducible build check); prints the package_sha256 of both. Writes nothing in the repo.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
for _p in (HERE, os.path.join(ROOT, 'tools/scripts'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import containers as K  # noqa: E402
import pkgformat as P  # noqa: E402
import p215_shared as S  # noqa: E402

CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
SRC = os.path.join(ROOT, 'packages/sora-C')
OUT = os.path.join(ROOT, 'packages/sora-D')
VERSION = '1.1.0'
TABLES = ('brai_seco', 'assist_bin', 'pp_catalog')          # rows file = owner_tables id
FROZEN = ('sora', 'sora-C', 'sora-R0', 'sora-R1', 'sora-R2', 'sora-R4', 'testfighter', 'testfighter-2',
          'engine', 'engine-2.5.0', 'engine-2.5.1', 'engine-2.6.0', 'engine-2.7.0')


def tool_sha():
    with open(os.path.abspath(__file__), 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def root_path(ns):
    p = ns[4:]
    for c in '!#':
        p = p.split(c)[0]
    return p


def all_rows(pkg):
    out = []
    for t in load(os.path.join(pkg, 'manifest.json'))['rows']:
        for r in load(os.path.join(pkg, 'rows', t + '.json'))['rows']:
            out.append(dict(r, _table=t))
    return out


def plan(src, clean):
    """-> ({table: new rows doc}, report lines); raises SystemExit when a proof fails"""
    import pkg11
    N = pkg11.Nodes(os.path.realpath(clean))
    docs, rep, new_by_table = {}, [], {}
    for t in TABLES:
        ns = S.NODES[t]
        doc = load(os.path.join(src, 'rows', t + '.json'))
        old = doc['rows']
        if {r['ns'] for r in old} != {ns} or {r.get('codec') for r in old} != {'bytes.v1'}:
            raise SystemExit('%s: expected only bytes.v1 rows on %s in the source package' % (t, ns))
        clean_node = N.get(ns)
        want = K.apply_bytes(clean_node, old)
        rows = S.FROM[t](clean_node, want, ns)
        got = S.apply(ns, clean_node, rows)
        ok = got == want
        rep.append('%s proof 1 %s: %d bytes.v1 rows -> %d %s rows; clean %d B -> %d B (identity) vs %d B (bytes.v1)' % (
            'PASS' if ok else 'FAIL', t, len(old), len(rows), S.CODEC[t], len(clean_node), len(got), len(want)))
        if not ok:
            raise SystemExit('\n'.join(rep) + '\nrefused: the identity rows do not give sora-C\'s bytes')
        rows = sorted(rows, key=lambda r: (r['ns'], P.key_tuple(r['key'], ['at'])))
        nd = {k: v for k, v in doc.items() if k != 'rows'}
        nd['rows'] = rows
        nd['note'] = ('format 1.1 (docs/PACKAGE-FORMAT.md §16, §16.4): key at = identity per row codec '
                      '(tools/pkg/containers.py); %s rows re-expressed from sora-C bytes.v1 by tools/pkg/make_sora_d.py'
                      % S.CODEC[t])
        docs[t] = nd
        new_by_table[t] = rows
    # proof 2: whole PACKAGE files, every sora-C row of the file (other tables too)
    src_rows = all_rows(src)
    for path in sorted({root_path(S.NODES[t]) for t in TABLES}):
        a = [r for r in src_rows if r['ns'].startswith('pkg:') and root_path(r['ns']).lower() == path.lower()]
        b = [r for r in a if r['_table'] not in TABLES] + [dict(r, _table=t) for t in TABLES
                                                           for r in new_by_table[t]
                                                           if root_path(r['ns']).lower() == path.lower()]
        a = [{k: v for k, v in r.items() if k != '_table'} for r in a]
        b = [{k: v for k, v in r.items() if k != '_table'} for r in b]
        clean_file = N.file(path)
        x = K.apply_file('pkg:' + path, clean_file, a)
        y = K.apply_file('pkg:' + path, clean_file, b)
        rep.append('%s proof 2 %s: %d rows (sora-C) vs %d rows (sora-D) -> %d B vs %d B, sha %s / %s' % (
            'PASS' if x == y else 'FAIL', path, len(a), len(b), len(x), len(y), hashlib.sha256(x).hexdigest()[:16],
            hashlib.sha256(y).hexdigest()[:16]))
        if x != y:
            raise SystemExit('\n'.join(rep) + '\nrefused: a PACKAGE file differs')
    return docs, rep


def write(src, out, docs, version):
    src_man = load(os.path.join(src, 'manifest.json'))
    tmp = out + '.tmp'
    shutil.copytree(src, tmp, copy_function=shutil.copyfile)
    for d, dirs, files in os.walk(tmp):                    # source may be read only: the copy must be writable
        os.chmod(d, 0o775)
        for fn in files:
            os.chmod(os.path.join(d, fn), 0o664)
    for t, doc in docs.items():
        with open(os.path.join(tmp, 'rows', t + '.json'), 'wb') as f:
            f.write(P.canon_bytes(doc))
    man = {k: v for k, v in src_man.items() if k not in ('inventory', 'package_sha256')}
    man['version'] = version
    man['provenance'] = dict(src_man.get('provenance', {}), tool='tools/pkg/make_sora_d.py', tool_sha256=tool_sha())
    man['notes'] = ('Sora %s = %s %s (package_sha256 %s) with the CPU AI, assist and PP Catalog rows re-expressed in '
                    'seco.v1 / assist.v1 / catalog.v1 by tools/pkg/make_sora_d.py (P2.15 Q1, F4); every other file '
                    'is a byte copy; installed game bytes identical. Format 1.1, layout C only. Never publish raw '
                    '(derived game data).' % (version, os.path.basename(os.path.normpath(src)), src_man['version'],
                                              src_man['package_sha256'][:16]))
    with open(os.path.join(tmp, 'manifest.json'), 'wb') as f:
        f.write(P.canon_bytes(man))
    P.seal(tmp)
    os.rename(tmp, out)
    return load(os.path.join(out, 'manifest.json'))['package_sha256']


def check_out(out):
    out = os.path.realpath(out)
    if 'dumps' in out.split(os.sep):
        raise SystemExit('refusing to write under dumps/: %s' % out)
    if os.path.basename(out) in FROZEN and os.path.dirname(out) == os.path.join(ROOT, 'packages'):
        raise SystemExit('refusing: %s is a frozen package folder' % out)
    if os.path.lexists(out) or os.path.lexists(out + '.tmp'):
        raise SystemExit('%s exists: refusing (sora-D is a NEW folder)' % out)
    return out


def tree_diff(a, b):
    fa, fb = set(P.walk_files(a)), set(P.walk_files(b))
    diff = sorted(fa ^ fb)
    for rel in sorted(fa & fb):
        with open(os.path.join(a, rel), 'rb') as x, open(os.path.join(b, rel), 'rb') as y:
            if x.read() != y.read():
                diff.append(rel)
    return sorted(diff)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('build', 'verify'))
    ap.add_argument('--src', default=SRC)
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--pkg', default=OUT)
    ap.add_argument('--clean', default=CLEAN)
    ap.add_argument('--version', default=VERSION)
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    src = os.path.realpath(a.src)
    if a.cmd == 'build':
        out = check_out(a.out)
        docs, rep = plan(src, a.clean)
        print('\n'.join(rep))
        if a.dry:
            print('dry: nothing written')
            return 0
        print('package_sha256 %s' % write(src, out, docs, a.version))
        print('wrote %s; files changed vs source: %s' % (os.path.relpath(out, ROOT), ', '.join(tree_diff(src, out))))
        return 0
    pkg = os.path.realpath(a.pkg)
    have = load(os.path.join(pkg, 'manifest.json'))
    docs, rep = plan(src, a.clean)
    print('\n'.join(rep))
    with tempfile.TemporaryDirectory(prefix='sorad-verify-') as td:
        out = os.path.join(td, os.path.basename(pkg))
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            sha = write(src, out, docs, have['version'])
        d = tree_diff(pkg, out)
    print('rebuilt package_sha256 %s; %s package_sha256 %s' % (sha, os.path.relpath(pkg, ROOT), have['package_sha256']))
    print('VERIFY %s' % ('PASS: every file byte-identical' if not d and sha == have['package_sha256']
                         else 'FAIL: differ %s' % ', '.join(d)))
    return 0 if not d and sha == have['package_sha256'] else 1


if __name__ == '__main__':
    sys.exit(main())
