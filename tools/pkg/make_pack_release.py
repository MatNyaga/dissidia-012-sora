"""Pack release (P2.11, release.json format 3): ONE player app with a fighter-pack checklist. Design and proof:
notes/phase2/P2.11-delivery.md. Policy: docs/RELEASE-POLICY.md.

  python3 -I tools/pkg/make_pack_release.py CLEAN.iso OUT_DIR --engine packages/engine --pack packages/sora-C
        [--pack DIR ...] [--version 1.1] [--older VER=SHA256[=NAMES] ...] [--sets all|KEY[,KEY...]]
        [--disc KEY=ISO ...] [--work-dir DIR] [--local-test] [--no-verify] [--dry]

What the player's app does with it (tools/installer/core, format 3):
  1 V = the player's clean disc with its EBOOT.BIN decrypted in memory (as release 1.0, format 2 "source");
  2 it rebuilds, in memory, the PACK DATA of the engine (packs/engine.vcdiff against V) and of every ticked fighter p
    (packs/<p>.vcdiff against V ++ engine pack data); size + SHA-256 of each = release.json "blob";
  3 sets/<KEY>.vcdiff (KEY = sorted pack ids joined by '+') turns  V ++ engine data ++ data of each ticked p (owner
    order)  into the finished disc; its SHA-256 and its roster id (EXTRA.REG +0x40 = EXTRA.IDX +0x20, engine >= 2.6.0)
    must match release.json before the rename.
Pack data of a pack = the 2048-byte sectors of its one-fighter disc that hold bytes the source does not have:
  engine: sectors with ADD bytes of  V            -> D(engine)          (install.py --layout C, engine only)
  p:      sectors with ADD bytes of  V ++ engine  -> D(engine + p)      (engine bytes are not repeated in each pack)
  shipped packs/<id>.vcdiff = xdelta3 encode of that pack data against the same source, so only the pack's own bytes
  are stored (the vanilla bytes around them in those sectors are COPYs from the player's disc);
  set patch = xdelta3 -e -9 -S none -B 2147483648 -s (V ++ engine data ++ data of S) D(engine + S).
Whole sectors (not only the ADD bytes) because xdelta3 finds long sector runs in a 1.8 GB source but misses most of
the short ADD pieces (measured: ADD-bytes-only pack data left 2.44 MB of Sora's bytes as ADD again in the set patch).
So a pack's own bytes are shipped once, however many sets use it; a set patch is the small glue (merged containers,
generated roster tables, EXTRA.REG / EXTRA.IDX, directory records). Every disc D is made by tools/pkg/install.py
--layout C from CLEAN (or given with --disc KEY=ISO, KEY = 'engine' or a set key; the roster id is still checked).

Rules (refused, exit 2): the test fighter (package id 'testfighter' or a manifest note 'NEVER RELEASE') unless
--local-test (then release.json says "local_test": true, every file name says LOCAL TEST and the app build refuses
it unless SORAPATCH_ALLOW_LOCAL_TEST=1); OUT_DIR must be new or hold only our release files; the work dir must not be
on the small root disk. CLEAN is only read (sha256 checked). No ISO, game file or package folder is ever written into
OUT_DIR: only release.json, README.txt, packs/*.vcdiff, sets/*.vcdiff.

Vanilla check (same four rules and thresholds as tools/pkg/make_release.py, release 1.0), applied to EVERY shipped
byte: each pack file (its bytes are ADD bytes of a known target range) and each set patch's ADD data:
  (a) ADD bytes in target sectors unchanged from V, (b) ADD-holding target sectors whose exact content exists on V
  (< 32 ADD bytes = incidental), (c) ADD bytes in vanilla PACKAGE_INFO rows, (d) ADD bytes inside any 32-byte window of
  the plain vanilla ELF (windows with < 5 distinct bytes skipped). Any non-zero (a)-(d) = FAIL. A pack delta's ADD
  ranges (pack-data coordinates) are mapped back to the disc sectors they came from before the check.
Verify (unless --no-verify): for every set, xdelta3 -d with the chained source and tools/installer sorapatch-cli
(from CLEAN, which decrypts the EBOOT itself) rebuild D(engine + S) byte for byte; sorapatch-cli on each D says
already_has; with --older, nothing else. Exit 0 = release written (or --dry plan) and verified; 1 = a check failed;
2 = usage / input problem.
"""
import argparse
import hashlib
import itertools
import json
import os
import shutil
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
for _p in (HERE, os.path.join(HERE, 'engine'), os.path.join(ROOT, 'tools/dlc')):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import make_release as MR  # noqa: E402  (release 1.0 tool: constants, VCDIFF walk, target regions; read only)
from equiv import Disc  # noqa: E402

FORMAT = 3
SECTOR = MR.SECTOR
REG_PATH = 'PSP_GAME/USRDIR/DATA/EXTRA.REG'
IDX_PATH = 'PSP_GAME/USRDIR/DATA/EXTRA.IDX'
INSTALL = os.path.join(HERE, 'install.py')
OLDER_1_0 = ('1.0', '36b6bc40d014fe6296c7061b4a2538bd26e8384a0ef6f478e6e133b4a05a0cdd', 'Sora')  # release 1.0 output
BLURBS = {  # what the checklist says under a fighter's name (plain words, no trademarks beyond the source game)
    'sora': 'Fan-ported from Kingdom Hearts II: own moves, EX Mode, EX Burst and Reflect.',
    'testfighter': 'Engine test copy. Never shared.',
}
MAX_PACKS = 8  # 2^8 - 1 = 255 sets; past that the delivery needs the on-device installer (P2.11 note §6)


def die(msg, code=2):
    print('ERROR: ' + msg)
    sys.exit(code)


def load_pkg(d):
    with open(os.path.join(d, 'manifest.json'), encoding='utf-8') as f:
        m = json.load(f)
    return {'dir': os.path.abspath(d), 'man': m, 'id': m['id']}


def is_test_pack(m):
    return m['id'] == 'testfighter' or 'NEVER RELEASE' in m.get('notes', '').upper()


def version_tuple(v):
    return tuple(int(x) for x in v.split('.'))


def satisfies(have, spec):
    if spec.startswith('>='):
        return version_tuple(have) >= version_tuple(spec[2:])
    if spec.startswith('=='):
        return version_tuple(have) == version_tuple(spec[2:])
    return False


def roster_id(pkgs):
    import registry as REG
    return REG.roster_id([(p['man']['id'], p['man']['package_sha256']) for p in pkgs])


def set_key(ids):
    return '+'.join(sorted(ids))


def out_name(version, names, local):
    if local:
        return 'Dissidia 012 + %s (LOCAL TEST %s, do not share).iso' % (' + '.join(names), version)
    return 'Dissidia 012 + %s (fan patch %s).iso' % (' + '.join(names), version)


def disc_roster(path):
    """(EXTRA.REG roster id or None, EXTRA.IDX roster id or None) read from a finished disc"""
    d = Disc(path)
    out = []
    for p, magic, need, at in ((REG_PATH, b'XREG', 0x48, 0x40), (IDX_PATH, b'XIDX', 0x24, 0x20)):
        if p not in d.files:
            out.append(None)
            continue
        b = d.file_bytes(p)
        hsz = struct.unpack_from('<H', b, 6)[0]
        out.append(struct.unpack_from('<I', b, at)[0] if b[:4] == magic and hsz >= need else None)
    d.f.close()
    return tuple(out)


def sha256_file(path):
    return MR.sha256_file(path)


def run(cmd, **kw):
    print('  $ ' + ' '.join(cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def encode(src, tgt, out):
    t0 = time.time()
    run(['nice', 'xdelta3', '-e', '-9', '-S', 'none', '-B', str(MR.SOURCE_WINDOW), '-f', '-s', src, tgt, out])
    print('    %.0f s, %d B' % (time.time() - t0, os.path.getsize(out)), flush=True)


def chain(work, vsrc, blobs, name):
    """write V ++ blobs to work/name (the encoder needs one source file); -> path, total size"""
    path = os.path.join(work, name)
    shutil.copyfile(vsrc, path)
    with open(path, 'ab') as f:
        for b in blobs:
            f.write(b)
    size = os.path.getsize(path)
    if size > MR.SOURCE_WINDOW:
        die('chained source %d B > xdelta3 source window %d B (too much pack data in one set)' % (size, MR.SOURCE_WINDOW), 1)
    return path, size


class Vanilla:
    """release 1.0's vanilla check (tools/pkg/make_release.py sector_checks + vanilla_code_check), with the clean-sector
    and ELF-window indexes built once for all shipped streams"""

    def __init__(self, vsrc, csize):
        self.vsrc, self.csize = vsrc, csize
        print('  indexing every clean sector (%d) and every %d-byte window of the plain ELF ...' %
              (csize // SECTOR, MR.WINDOW), flush=True)
        self.clean = set()
        with open(vsrc, 'rb') as f:
            while True:
                b = f.read(SECTOR * 4096)
                if not b:
                    break
                for o in range(0, len(b), SECTOR):
                    s = b[o:o + SECTOR]
                    if not MR.uniform(s):
                        self.clean.add(hashlib.blake2b(s, digest_size=8).digest())
            f.seek(MR.EBOOT_OFFSET)
            self.plain = f.read(MR.ELF_SIZE)
        self.win = {hash(self.plain[o:o + MR.WINDOW]) for o in range(len(self.plain) - MR.WINDOW + 1)}

    def check(self, label, target, ranges):
        add_secs = {}
        for s, e, k in ranges:
            if k != 'A':
                continue
            for sec in range(s // SECTOR, (e - 1) // SECTOR + 1):
                lo, hi = max(s, sec * SECTOR), min(e, (sec + 1) * SECTOR)
                add_secs[sec] = add_secs.get(sec, 0) + hi - lo
        unchanged = found = incidental = 0
        with open(target, 'rb') as tf, open(self.vsrc, 'rb') as cf:
            for sec in sorted(add_secs):
                tf.seek(sec * SECTOR)
                t = tf.read(SECTOR)
                if sec * SECTOR + SECTOR <= self.csize:
                    cf.seek(sec * SECTOR)
                    if cf.read(SECTOR) == t:
                        unchanged += add_secs[sec]
                if MR.uniform(t):
                    continue
                if hashlib.blake2b(t, digest_size=8).digest() in self.clean:
                    if add_secs[sec] < MR.INCIDENTAL:
                        incidental += add_secs[sec]
                    else:
                        found += add_secs[sec]
        covered = 0
        with open(target, 'rb') as tf:
            for s, e, k in ranges:
                if k != 'A':
                    continue
                tf.seek(s)
                b = tf.read(e - s)
                mark = bytearray(len(b))
                for o in range(len(b) - MR.WINDOW + 1):
                    w = b[o:o + MR.WINDOW]
                    if hash(w) in self.win and len(set(w)) >= 5 and w in self.plain:
                        mark[o:o + MR.WINDOW] = b'\1' * MR.WINDOW
                covered += mark.count(1)
        T = Disc(target)
        per_label, per_group = MR.map_ranges(ranges, MR.target_regions(T), self.csize)
        T.f.close()
        vpkg = per_group.get('VANILLA PACKAGE_INFO row', {'A': 0})['A']
        add = sum(e - s for s, e, k in ranges if k == 'A')
        r = dict(stream=label, add_bytes=add, add_sectors=len(add_secs), a_unchanged_sectors=unchanged,
                 b_sectors_found_on_clean=found, incidental=incidental, c_vanilla_package_rows=vpkg,
                 d_vanilla_elf_windows=covered,
                 by_group={g: d['A'] for g, d in sorted(per_group.items(), key=lambda x: -x[1]['A']) if d['A']})
        r['ok'] = unchanged == 0 and found == 0 and vpkg == 0 and covered == 0
        print('  vanilla %-28s ADD %10d B in %6d sectors: (a) %d (b) %d [incidental %d] (c) %d (d) %d  %s' %
              (label, add, len(add_secs), unchanged, found, incidental, vpkg, covered, 'PASS' if r['ok'] else 'FAIL'),
              flush=True)
        return r


README = """{title} - fan patch {version}{local_line}
No Dissidia files are included. Sora's model and sounds are fan-ported from Kingdom Hearts II.
Fan-made, not affiliated with Square Enix or Disney.
Built by Mat with help from AI tools (Claude, Codex).

What is in this folder
  release.json   the checksums the patch app uses to recognise your file and the fighter list.
  packs/         one file per pack (engine + each fighter): only our changes, never the game.
  sets/          one small patch per mix of fighters you can tick in the app.
  README.txt     this text.

What you need
  Your own copy of the US version of Dissidia 012 as an ISO file (disc code {disc_id}).
  It must be unmodified: size {isize:,} bytes, SHA-256 {isha}.
  About 2 GB of free space for the new file.

How to use it
  Use the patch app. Tick the fighters you want (all are ticked at the start), then drop
  your game file into the window. The app checks your file, unlocks the game's program
  file (EBOOT.BIN) from YOUR copy while it works, and builds a new file.
  (Command line, same steps: sorapatch-cli <this folder> "your US ISO" --packs {all_keys})
  Plain xdelta tools can't apply these files. Your original file is never changed.

Fighters in this version
{pack_lines}
  Each extra fighter uses one Friend Card space in your save (Sora's progress uses the
  space of Friend Card 25, so with Sora you can keep 24 Friend Cards).

Before your first start: back up your save
  Copy your save folder somewhere safe (PPSSPP: memstick/PSP/SAVEDATA/ULUS10566...,
  PSP: PSP/SAVEDATA/ULUS10566... on the memory stick).
  If your save already holds the most Friend Cards, the oldest card that is not locked
  is removed to make room (the same way the game makes room for a new card). Lock any
  card you want to keep. Going back to the original game with a save used with this
  patch is not supported: restore your backup instead.
  Changing the mix of fighters later: back up your save first. A fighter you take out
  keeps its progress only until the game next saves the Friend Card list.

Updating from an older version
  Build the new version from your ORIGINAL game file, not from an older patched file
  (the app tells you if you pick an older one). Your save keeps working.

Good to know
  Friend Cards, ghosts and ad-hoc play with players of the unmodded game are not
  supported. Both players need this same version and the same fighters.

How to play
  Tested on PPSSPP (PC) and on a PS Vita (Adrenaline). Real PSP: not tested yet.
  PPSSPP: open the new file.
  PS Vita (Adrenaline) / PSP (custom firmware): copy it into the ISO folder of the memory
  stick. If the game does not start, turn off game plugins (Adrenaline: Recovery menu).

Results (each mix of fighters gives exactly one file)
{set_lines}
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('clean')
    ap.add_argument('out_dir')
    ap.add_argument('--engine', required=True, help='engine package folder (kind engine, >= 2.6.0 for the roster id)')
    ap.add_argument('--pack', action='append', default=[], help='fighter package folder (format 1.1, layout C)')
    ap.add_argument('--version', default='1.1')
    ap.add_argument('--title', default='Sora for Dissidia 012')
    ap.add_argument('--older', action='append', default=[], metavar='VER=SHA256[=NAMES]',
                    help='output of an older release (default: release 1.0 = %s...)' % OLDER_1_0[1][:12])
    ap.add_argument('--no-default-older', action='store_true', help='do not list release 1.0 in older_outputs')
    ap.add_argument('--sets', default='all', help="'all' (every non-empty mix) or KEY[,KEY...] (KEY = ids joined by +)")
    ap.add_argument('--disc', action='append', default=[], metavar='KEY=ISO',
                    help="reuse a disc made by install.py --layout C (KEY 'engine' or a set key); default: build it")
    ap.add_argument('--work-dir', default=None)
    ap.add_argument('--local-test', action='store_true', help='allow the test fighter; marks the release LOCAL TEST')
    ap.add_argument('--no-verify', action='store_true')
    ap.add_argument('--dry', action='store_true', help='print the plan (packs, sets, names, roster ids); write nothing')
    a = ap.parse_args()

    clean, out = os.path.abspath(a.clean), os.path.abspath(a.out_dir)
    work = os.path.abspath(a.work_dir or os.path.join(os.path.dirname(out), '.pack-release-work'))
    home = os.path.realpath(os.path.expanduser('~'))
    for d in (out, work):
        rd = os.path.realpath(d)
        if rd.startswith('/tmp') or rd == home or rd.startswith(home + os.sep):
            die('%s is on the small root disk (/tmp or ~); use a folder on /data' % d)
    if not os.path.isfile(clean):
        die('missing ' + clean)

    # ---------------------------------------------------------------- packages and sets
    eng = load_pkg(a.engine)
    if eng['man']['kind'] != 'engine' or 'C' not in eng['man'].get('layouts', []):
        die('%s is not a layout-C engine package' % a.engine)
    if version_tuple(eng['man']['version']) < (2, 6, 0):
        die('engine %s < 2.6.0: no roster id in EXTRA.REG / EXTRA.IDX (P2.9b); a pack release needs it' %
            eng['man']['version'])
    packs = [load_pkg(d) for d in a.pack]
    if not packs:
        die('give at least one --pack')
    if len(packs) > MAX_PACKS:
        die('%d packs: more than %d gives > %d sets (see the P2.11 note §6)' % (len(packs), MAX_PACKS, 2 ** MAX_PACKS - 1))
    ids = [p['id'] for p in packs]
    if len(set(ids)) != len(ids) or 'engine' in ids:
        die('pack ids must be unique and not "engine": %s' % ids)
    owners = [p['man'].get('owner') for p in packs]
    if len(set(owners)) != len(owners):
        die('two packs share an owner: %s' % owners)
    for p in packs:
        m = p['man']
        if m['kind'] != 'fighter' or m.get('format_version') != '1.1' or 'C' not in m.get('layouts', []):
            die('%s: a pack must be a format 1.1 layout-C fighter' % p['id'])
        if is_test_pack(m) and not a.local_test:
            die('%s is the TEST FIGHTER (never released). Only with --local-test, and never shared.' % p['id'])
        for r in m.get('requires', []):
            if r['id'] == 'engine':
                if not satisfies(eng['man']['version'], r['version']):
                    die('%s needs engine %s, have %s' % (p['id'], r['version'], eng['man']['version']))
            elif r['id'] not in ids:
                die('%s requires %s (not given)' % (p['id'], r['id']))
    packs.sort(key=lambda p: p['man']['owner'])
    by_id = {p['id']: p for p in packs}
    local = a.local_test and any(is_test_pack(p['man']) for p in packs)

    def valid(sel):
        for i in sel:
            m = by_id[i]['man']
            if any(r['id'] != 'engine' and r['id'] not in sel for r in m.get('requires', [])):
                return False
            if any(c in sel for c in m.get('conflicts', [])):
                return False
        return True

    if a.sets == 'all':
        sets = [list(c) for n in range(1, len(packs) + 1) for c in itertools.combinations([p['id'] for p in packs], n)]
    else:
        sets = []
        for k in a.sets.split(','):
            sel = k.split('+')
            if any(i not in by_id for i in sel) or len(set(sel)) != len(sel):
                die('set %r names an unknown pack' % k)
            sets.append(sorted(sel, key=lambda i: by_id[i]['man']['owner']))
    sets = [s for s in sets if valid(s)]
    if not sets:
        die('no valid fighter set')
    older = []
    if not a.no_default_older:
        older.append({'version': OLDER_1_0[0], 'sha256': OLDER_1_0[1], 'names': OLDER_1_0[2]})
    for o in a.older:
        parts = o.split('=')
        if len(parts) not in (2, 3) or len(parts[1]) != 64:
            die('--older wants VER=SHA256[=NAMES]')
        older.append({'version': parts[0], 'sha256': parts[1].lower(), 'names': parts[2] if len(parts) == 3 else ''})
    discs_given = {}
    for d in a.disc:
        k, _, pth = d.partition('=')
        discs_given[k] = os.path.abspath(pth)

    def name_of(p):
        return p['man']['display_names']['EN']

    plan = []
    for s in sets:
        sel = [by_id[i] for i in s]
        plan.append({'key': set_key(s), 'packs': s, 'source_packs': ['engine'] + s,
                     'names': [name_of(p) for p in sel],
                     'file_name': out_name(a.version, [name_of(p) for p in sel], local),
                     'roster_id': '%08x' % roster_id([eng] + sel)})
    print('[1/8] plan  (release format %d, version %s%s)' % (FORMAT, a.version, ', LOCAL TEST' if local else ''))
    print('  engine %s %s (%s...)' % (eng['id'], eng['man']['version'], eng['man']['package_sha256'][:12]))
    for p in packs:
        print('  pack   %-12s %-8s owner %s  %s  (%s...)%s' % (p['id'], p['man']['version'], p['man']['owner'],
                                                             name_of(p), p['man']['package_sha256'][:12],
                                                             '  TEST FIGHTER, local only' if is_test_pack(p['man']) else ''))
    for s in plan:
        print('  set    %-24s roster id %s  -> %s' % (s['key'], s['roster_id'], s['file_name']))
    for o in older:
        print('  older  %s %s... %s' % (o['version'], o['sha256'][:12], o['names']))
    n_discs = 1 + len({k for s in plan for k in [s['key']] + s['packs']})
    print('  discs to have: %d (engine, every single-pack disc, every set); work dir %s' % (n_discs, work))
    if a.dry:
        print('DRY RUN: nothing written')
        return 0

    # ---------------------------------------------------------------- folders
    if os.path.isdir(out):
        left = set()
        for r, ds, fs in os.walk(out):
            for f in fs:
                left.add(os.path.relpath(os.path.join(r, f), out))
        bad = {x for x in left if not (x in ('release.json', 'README.txt') or x.startswith('packs' + os.sep)
                                       or x.startswith('sets' + os.sep))}
        if bad:
            die('OUT_DIR holds other files %s' % sorted(bad))
        if left:
            die('OUT_DIR %s is not empty; give a new folder' % out)
    if os.path.exists(work):
        die('work dir %s exists (left over?); remove it first' % work)
    if shutil.which('xdelta3') is None:
        die('xdelta3 not found')
    t_start = time.time()
    print('[2/8] clean disc')
    csize = os.path.getsize(clean)
    csha = sha256_file(clean)
    if csha != MR.CLEAN_SHA256 or csize != MR.CLEAN_SIZE:
        die('CLEAN is not the known clean US disc (sha256 %s, size %d)' % (csha, csize))
    print('  %s %d B' % (csha, csize))
    os.makedirs(work)
    ok = True
    results = {'checks': [], 'sets': {}}
    try:
        print('[3/8] V = clean disc + its EBOOT decrypted by the app core')
        MR.build_cli()
        vsrc = os.path.join(work, 'V.src')
        source = MR.make_virtual_source(clean, vsrc, csize)
        print('  ok (only the EBOOT bytes differ from CLEAN)')

        print('[4/8] discs (install.py --layout C from CLEAN, or --disc)')
        disc = {}

        def need(key, sel):
            if key in disc:
                return
            if key in discs_given:
                disc[key] = discs_given[key]
                print('  %-24s reused %s' % (key, disc[key]))
            else:
                path = os.path.join(work, 'D-%s.iso' % key)
                run(['nice', sys.executable, '-I', INSTALL, clean, path, eng['dir']] + [by_id[i]['dir'] for i in sel] +
                    ['--layout', 'C'], stdout=subprocess.DEVNULL)
                disc[key] = path
            want = None if key == 'engine' else int(roster_id([eng] + [by_id[i] for i in sel]))
            got = disc_roster(disc[key])
            if key == 'engine':
                print('  %-24s roster ids %s (engine only: no fighter, no EXTRA.REG)' % (key, got))
            elif got != (want, want):
                die('%s: roster ids on the disc %s != expected %08x for the ticked set' % (key, got, want), 1)
            else:
                print('  %-24s roster id %08x in EXTRA.REG and EXTRA.IDX = registry.roster_id(engine + set)' % (key, want))

        need('engine', [])
        for p in packs:
            if any(p['id'] in s['packs'] for s in plan):
                need(p['id'], [p['id']])
        for s in plan:
            need(s['key'], s['packs'])

        print('[5/8] pack data + pack deltas')
        van = Vanilla(vsrc, csize)
        blobs, deltas = {}, {}
        os.makedirs(os.path.join(out, 'packs'), exist_ok=True)
        os.makedirs(os.path.join(out, 'sets'), exist_ok=True)

        def pack_step(pid, dpath, prev):
            src = vsrc if not prev else chain(work, vsrc, [blobs[k] for k in prev], 'P-%s.src' % pid)[0]
            full = os.path.join(work, 'full-%s.vcdiff' % pid)
            encode(src, dpath, full)
            _, rng = MR.walk_vcdiff(full)
            os.remove(full)
            secs = sorted({sec for s0, e0, k in rng if k == 'A' for sec in range(s0 // SECTOR, (e0 - 1) // SECTOR + 1)})
            with open(dpath, 'rb') as f:
                blob = b''.join((f.seek(sec * SECTOR), f.read(SECTOR))[1] for sec in secs)
            bpath = os.path.join(work, 'blob-%s.tmp' % pid)
            with open(bpath, 'wb') as f:
                f.write(blob)
            dpatch = os.path.join(out, 'packs', '%s.vcdiff' % pid)
            encode(src, bpath, dpatch)
            st, prng = MR.walk_vcdiff(dpatch)
            if st['target'] != len(blob):
                die('pack delta %s decodes %d B, pack data is %d B' % (pid, st['target'], len(blob)), 1)
            drng = []                              # pack-data coordinates -> disc coordinates (sector by sector)
            for s0, e0, k in prng:
                pos = s0
                while pos < e0:
                    i, o = divmod(pos, SECTOR)
                    n = min(e0 - pos, SECTOR - o)
                    drng.append([secs[i] * SECTOR + o, secs[i] * SECTOR + o + n, k])
                    pos += n
            results['checks'].append(van.check('packs/%s.vcdiff' % pid, dpath, drng))
            os.remove(bpath)
            if src != vsrc:
                os.remove(src)
            blobs[pid] = blob
            deltas[pid] = {'file': 'packs/%s.vcdiff' % pid, 'size': os.path.getsize(dpatch), 'sha256': sha256_file(dpatch),
                           'add': st['add'], 'sectors': len(secs)}
            print('    pack %-12s data %d B (%d sectors), delta %d B (ADD %d)' %
                  (pid, len(blob), len(secs), deltas[pid]['size'], st['add']), flush=True)

        pack_step('engine', disc['engine'], [])
        for p in packs:
            if any(p['id'] in s['packs'] for s in plan):
                pack_step(p['id'], disc[p['id']], ['engine'])

        print('[6/8] set patches')
        for s in plan:
            src, ssize = chain(work, vsrc, [blobs[k] for k in s['source_packs']], 'S-%s.src' % s['key'])
            patch = os.path.join(out, 'sets', s['key'] + '.vcdiff')
            encode(src, disc[s['key']], patch)
            st, rng = MR.walk_vcdiff(patch)
            if st['target'] != os.path.getsize(disc[s['key']]):
                die('set %s patch decodes %d B' % (s['key'], st['target']), 1)
            results['checks'].append(van.check('sets/%s.vcdiff' % s['key'], disc[s['key']], rng))
            s['stats'] = {k: st[k] for k in ('add', 'run', 'copy_src', 'copy_tgt', 'n_add', 'n_copy', 'windows')}
            s['source_size'] = ssize
            s['size'] = os.path.getsize(disc[s['key']])
            s['sha256'] = sha256_file(disc[s['key']])
            s['patch'] = {'file': 'sets/%s.vcdiff' % s['key'], 'size': os.path.getsize(patch),
                          'sha256': sha256_file(patch)}
            print('    set %-24s patch %d B (ADD %d, COPY from V+packs %d)  -> %s' %
                  (s['key'], s['patch']['size'], st['add'], st['copy_src'], s['sha256']))
            if a.no_verify:
                os.remove(src)
            else:
                s['_src'] = src
        ok = all(c['ok'] for c in results['checks'])

        print('[7/8] release.json + README')
        def data_of(pid):
            return {k: deltas[pid][k] for k in ('file', 'size', 'sha256')}

        def blob_of(pid):
            return {'size': len(blobs[pid]), 'sha256': hashlib.sha256(blobs[pid]).hexdigest()}

        pack_rows = [{'id': 'engine', 'kind': 'engine', 'name': name_of(eng), 'always': True,
                      'version': eng['man']['version'], 'package_sha256': eng['man']['package_sha256'],
                      'data': data_of('engine'), 'blob': blob_of('engine')}]
        for p in packs:
            if p['id'] not in blobs:
                continue
            row = {'id': p['id'], 'kind': 'fighter', 'name': name_of(p), 'blurb': BLURBS.get(p['id'], ''),
                   'owner': p['man']['owner'], 'version': p['man']['version'],
                   'package_sha256': p['man']['package_sha256'],
                   'data': data_of(p['id']), 'blob': blob_of(p['id']), 'blob_source': ['engine']}
            if is_test_pack(p['man']):
                row['test'] = True
            pack_rows.append(row)
        manifest = {
            'format': FORMAT, 'title': a.title, 'version': a.version,
            'input': {'disc_id': MR.DISC_ID, 'size': csize, 'sha256': csha},
            'source': source,
            'packs': pack_rows,
            'sets': [{'packs': s['packs'], 'source_packs': s['source_packs'], 'file_name': s['file_name'],
                      'size': s['size'], 'sha256': s['sha256'], 'roster_id': s['roster_id'], 'patch': s['patch']}
                     for s in plan],
            'older_outputs': older,
            'other_regions': MR.OTHER_REGIONS,
        }
        if local:
            manifest['local_test'] = True
        with open(os.path.join(out, 'release.json'), 'w') as f:
            json.dump(manifest, f, indent=2)
            f.write('\n')
        with open(os.path.join(out, 'README.txt'), 'w') as f:
            f.write(README.format(
                title=a.title, version=a.version, disc_id=MR.DISC_ID, isize=csize, isha=csha,
                local_line='\nLOCAL TEST BUILD: holds the engine test fighter. Never share this folder.' if local else '',
                all_keys=','.join(p['id'] for p in packs if p['id'] in blobs),
                pack_lines='\n'.join('  %-12s %s' % (r['name'], r.get('blurb', '')) for r in pack_rows[1:]),
                set_lines='\n'.join('  %s\n    %d bytes, SHA-256 %s' % (s['file_name'], s['size'], s['sha256'])
                                    for s in plan)))
        pa = sum(d['add'] for d in deltas.values())
        sa = sum(s['stats']['add'] for s in plan)
        files = sum(d['size'] for d in deltas.values()) + sum(s['patch']['size'] for s in plan)
        print('  shipped ADD bytes: pack deltas %d + set patches %d = %d B; release files %d B '
              '(release 1.0 rc3: ADD 13,367,470 B, patch 14,708,841 B)' % (pa, sa, pa + sa, files))
        results['totals'] = {'pack_delta_add': pa, 'set_patch_add': sa, 'files': files}

        if not a.no_verify:
            print('[8/8] verify')
            cli = MR.CLI
            for s in plan:
                tmp = os.path.join(work, 'xd-%s.tmp' % s['key'])
                run(['nice', 'xdelta3', '-d', '-f', '-s', s['_src'], os.path.join(out, s['patch']['file']), tmp])
                r1 = sha256_file(tmp) == s['sha256']
                os.remove(tmp)
                os.remove(s['_src'])
                rd = os.path.join(work, 'cli-%s' % s['key'])
                os.makedirs(rd)
                t0 = time.time()
                p = subprocess.run([cli, out, clean, '--out-dir', rd, '--packs', ','.join(s['packs'])],
                                   capture_output=True, text=True)
                built = os.listdir(rd)
                s2 = sha256_file(os.path.join(rd, built[0])) if len(built) == 1 else None
                r2 = p.returncode == 0 and built == [s['file_name']] and s2 == s['sha256']
                shutil.rmtree(rd)
                os.makedirs(rd)
                p3 = subprocess.run([cli, out, disc[s['key']], '--out-dir', rd], capture_output=True, text=True)
                r3 = p3.returncode == 1 and 'PROBLEM already_has' in p3.stdout and os.listdir(rd) == []
                shutil.rmtree(rd)
                print('  set %-24s xdelta3 -d %s | sorapatch-cli from CLEAN %s (%s, %.0f s) | on the result: %s' %
                      (s['key'], 'MATCH' if r1 else 'MISMATCH', 'MATCH' if r2 else 'MISMATCH', s2, time.time() - t0,
                       'already_has' if r3 else 'WRONG ' + p3.stdout.strip()[:120]), flush=True)
                if not r2:
                    print(p.stdout[-1500:], p.stderr[-1500:])
                results['sets'][s['key']] = dict(xdelta3=r1, cli=r2, already_has=r3, sha256=s['sha256'])
                ok = ok and r1 and r2 and r3
        with open(os.path.join(os.path.dirname(out), 'pack-release-%s-checks.json' % a.version), 'w') as f:
            json.dump({'checks': results['checks'], 'sets': results['sets'], 'totals': results.get('totals'), 'packs': deltas,
                       'plan': [{k: v for k, v in s.items() if not k.startswith('_')} for s in plan]}, f, indent=1)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print('%s  (%.0f s)' % ('RELEASE OK' if ok else 'RELEASE CHECK FAILED', time.time() - t_start))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
