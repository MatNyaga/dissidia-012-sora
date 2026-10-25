"""P2.10 static acceptance runner: every static (A-section) item of the package acceptance list on ONE disc, PASS/FAIL
report with evidence paths. READ-ONLY for every disc: the existing check tools are called as they are (subprocess,
`python3 -I`), each tool's output is kept as evidence; the runner itself only opens discs 'rb'.

  python3 -I tools/qa/acceptance/run_static.py --disc DISC.iso --profile NAME|FILE.json [--ref REF.iso]
          [--out DIR] [--only A5,A6] [--skip A15] [--fast] [--with-verify] [--controls] [--label TEXT]
          [--owners 33,34] [--registry sora,test34]      (override the profile's package owners / registry sources)
  python3 -I tools/qa/acceptance/run_static.py --list-profiles
  python3 -I tools/qa/acceptance/run_static.py --selftest

--profile   what the disc is supposed to be: tools/qa/acceptance/profiles/<NAME>.json (owners, registry sources,
            equiv allow-sites / shrink, xori budget, freed ranges, frozen module + EXTRA.REG, reference sha ...).
            A new package / disc kind = a new profile file; the runner has no Sora default.
--ref       reference disc for equiv (default: the profile's "ref", normally the frozen oracle R4).
--out       report folder (default dumps/acceptance/<disc stem>-<sha8>-<profile>/): report.md, report.json, logs/.
--fast      skip the slow items: A5 equiv (≈ 7 min), A15 tree tests; A2 verify is off unless --with-verify (≈ 15+ min).
--controls  A16: re-run equiv once per profile "controls" entry with that allow-site left out; it must be DIFFERENT
            (proves the allow-site is needed). Slow: one more equiv per entry.
Items (ids = the proposed list in notes/phase2/P2.10-kit-built.md §4):
  A0  disc identity: sha256 before and after the run (unchanged), = profile disc_sha256 (old A10), not open in
      another process (info), not the clean dump
  A1  tools/qa/owner_rows.py            A2  tools/pkg/validate.py --strict (+ pkgapply.py verify with --with-verify)
  A3  tools/dlc/registry.py validate --disc (also the A4 flag / id rules until allocate.py exists)
  A5  tools/pkg/equiv.py REF DISC with the profile's --expect-engine / --allow-site / --allow-shrink; the number of
      allowed words must equal the profile's (an allow-site id only grows, so the count keeps old discs tight)
  A6  tools/pkg/owner_scan.py --disc   xori-0x21 list = the profile's, other owner / package immediates <= budget
  A7  tools/qa/owner_names.py          A8  tools/qa/objentry_resolve.py --owner N      A9 tools/qa/static_checks.py
  A11 tools/pkg/rowgen.py check --disc A12 tools/pkg/engine/p24_refscan.py: no live user of a freed range
  A13 tools/qa/acceptance/stack_rule.py (16-byte stack rule of the module)
  A14 tools/qa/acceptance/engine_disc.py (module / EXTRA.REG = frozen recipe files, XSTB fallbacks + REG block =
      the static half of the module-missing / registry-missing controls) + p24_stubs.py --dry, p23_names.py --dry,
      p23_lookups.py --dry "already" checks
  A15 tree tests (not about the disc): engine host tests v1 / v2, P2.3 host test, tool selftests
  A16 equiv controls (--controls)
Exit: 0 = PASS (known limits allowed, listed), 1 = FAIL, 2 = bad input.
"""
import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../..'))
PROFILES = os.path.join(HERE, 'profiles')
PY = sys.executable
CLEAN = os.path.join(ROOT, 'dumps/ULUS10566.iso')
CLEAN_SHA = 'df94177d3e194e82800a574b50b61ee3c7be6caa877c8e82242a41af75d1ab6e'
ORDER = ['A0', 'A1', 'A2', 'A3', 'A6', 'A7', 'A8', 'A9', 'A11', 'A12', 'A13', 'A14', 'A5', 'A16', 'A15', 'A0b']
TITLES = {
    'A0': 'disc identity (sha256, reference sha, not in use)', 'A0b': 'disc unchanged after the run',
    'A1': 'every per-owner system.bin table has a row for each package owner',
    'A2': 'package valid (and reproduces its reference build)',
    'A3': 'registry sources valid against the disc (incl. flag / id rules = A4)',
    'A5': 'only the expected differences vs the reference (equiv)',
    'A6': 'no owner / package constant left in code (owner_scan --disc)',
    'A7': 'every owner -> name map has each package owner',
    'A8': 'objentry owner lookup (event-only companions, ids)',
    'A9': 'Sora-specific release checks (owner 33 only)',
    'A11': 'installer rows on the disc = rows generated from the registry (rowgen)',
    'A12': 'freed code ranges have no live user (p24_refscan)',
    'A13': 'module calls game code only with a 16-byte aligned stack; no vectors on its stack',
    'A14': 'engine install state: module / EXTRA.REG / XSTB fallbacks / stub + patch layouts',
    'A15': 'tree tests: engine host tests, P2.3 host test, tool selftests',
    'A16': 'equiv controls: leaving an allow-site out must make equiv DIFFERENT',
}


# ---------------------------------------------------------------- helpers
def rel(p):
    p = os.path.abspath(p)
    return os.path.relpath(p, ROOT) if p.startswith(ROOT + os.sep) else p


def absp(p):
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def sha256_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                return h.hexdigest()
            h.update(b)


def open_by_others(path):
    """PIDs (other than ours) that hold PATH open (/proc/*/fd, same-user processes only)."""
    real, me, out = os.path.realpath(path), os.getpid(), []
    for pid in os.listdir('/proc'):
        if not pid.isdigit() or int(pid) == me:
            continue
        try:
            for fd in os.listdir('/proc/%s/fd' % pid):
                if os.path.realpath('/proc/%s/fd/%s' % (pid, fd)) == real:
                    comm = open('/proc/%s/comm' % pid).read().strip()
                    out.append('%s (%s)' % (pid, comm))
                    break
        except OSError:
            continue
    return out


def load_profile(name):
    path = name if name.endswith('.json') else os.path.join(PROFILES, name + '.json')
    p = json.load(open(absp(path)))
    p['_path'] = rel(absp(path))
    return p


def item(status, summary, evidence=(), cmds=(), reasons=()):
    return dict(status=status, summary=summary, evidence=list(evidence), cmds=list(cmds), reasons=list(reasons))


class Ctx:
    def __init__(self, disc, prof, ref, out):
        self.disc, self.prof, self.ref, self.out = disc, prof, ref, out
        self.logs = os.path.join(out, 'logs')
        os.makedirs(self.logs, exist_ok=True)

    def run(self, tag, argv, timeout=3600):
        """run `python3 -I argv...` from ROOT; stdout+stderr -> logs/<tag>.txt; -> (rc, text, cmd, logpath)"""
        cmd = [PY, '-I'] + argv
        shown = 'python3 -I ' + ' '.join(shlex.quote(rel(a) if os.path.exists(a) else a) for a in argv)
        t0 = time.time()
        try:
            r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
            rc, text = r.returncode, r.stdout + (('\n[stderr]\n' + r.stderr) if r.stderr.strip() else '')
        except subprocess.TimeoutExpired as e:
            rc, text = -9, 'TIMEOUT after %ds\n%s' % (timeout, e.stdout or '')
        log = os.path.join(self.logs, tag + '.txt')
        with open(log, 'w') as f:
            f.write('$ %s\n# rc=%d, %.1f s, %s UTC\n%s' % (shown, rc, time.time() - t0,
                                                        datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), text))
        return rc, text, shown, rel(log)

    def ev(self, name):
        return os.path.join(self.out, name)


# ---------------------------------------------------------------- judges (pure, selftested)
def judge_equiv(rc, text, want_words=None):
    m = re.search(r'^VERDICT: (\w+)(.*)$', text, re.M)
    if not m:
        return 'FAIL', 'no VERDICT line (rc %d)' % rc, [text.strip().splitlines()[-1] if text.strip() else 'no output']
    verdict, rest = m.group(1), m.group(2)
    reasons = [ln.strip() for ln in text.splitlines() if ln.startswith('DIFF')][:12]
    words = re.search(r'(\d+) allowed site word', rest)
    nwords = int(words.group(1)) if words else 0
    shrinks = [ln.split(':', 1)[0].strip() + ': ' + ln.split('(', 1)[0].split(':', 1)[1].strip()
               for ln in text.splitlines() if ln.startswith('SHRINK')]
    summ = 'equiv %s%s' % (verdict, rest)
    if verdict != 'IDENTICAL' or rc != 0:
        return 'FAIL', summ, reasons or ['equiv exit %d' % rc]
    if want_words is not None and nwords != want_words:
        return 'FAIL', summ, ['%d allowed site words, the profile expects exactly %d (something changed inside an '
                              'allowed range, or the profile is out of date)' % (nwords, want_words)]
    return 'PASS', summ + ('; ' + '; '.join(shrinks) if shrinks else ''), []


def judge_owner_scan(d, spec):
    xo = ['%s:%s' % (x['image'], x['va']) for x in d.get('xori', [])]
    hits = d.get('hits', [])
    reasons = []
    xmax = spec.get('xori_max', 0)
    if len(xo) > xmax:
        reasons.append('xori 0x21 count %d > budget %d' % (len(xo), xmax))
    want = spec.get('xori_expected')
    if want is not None:
        extra = [x for x in xo if x not in want]
        gone = [x for x in want if x not in xo]
        if extra:
            reasons.append('unexpected xori 0x21: ' + ', '.join(
                '%s (%s)' % (x, next(y['site'] for y in d['xori'] if '%s:%s' % (y['image'], y['va']) == x))
                for x in extra))
        if gone:
            reasons.append('NOTE expected xori gone (profile out of date?): ' + ', '.join(gone))
    hmax = spec.get('hits_max')
    if hmax is not None and len(hits) > hmax:
        reasons.append('other owner/package immediates %d > budget %d: %s' % (
            len(hits), hmax, ', '.join('%s %s %s' % (h['image'][:5], h['va'], h['meaning']) for h in hits[:8])))
    fails = [r for r in reasons if not r.startswith('NOTE')]
    summ = 'xori-0x21 %d (budget %d), other immediates %d%s, allowed %d' % (
        len(xo), xmax, len(hits), ' (budget %d)' % hmax if hmax is not None else '', len(d.get('allowed', [])))
    return ('FAIL' if fails else 'PASS'), summ, reasons


def judge_refscan(d, dead):
    """d = p24_refscan json; dead = [(image_suffix, lo, hi)] areas whose references do not count (dead code)"""
    live = []
    for h in d.get('hits', []):
        if h.get('self'):
            continue
        at = int(h['at'], 16)
        if any(h['image'].endswith(img) and lo <= at < hi for img, lo, hi in dead):
            continue
        live.append(h)
    summ = '%d reference(s) into %d freed range(s); %d from dead code / inside; %d LIVE' % (
        len(d.get('hits', [])), len(d.get('ranges', [])), len(d.get('hits', [])) - len(live), len(live))
    return ('FAIL' if live else 'PASS'), summ, ['live user %s %s %s %s -> %s' % (
        h['image'].rsplit('/', 1)[-1], h['at'], h['word'], h['kind'], h['value']) for h in live[:12]]


def judge_static_checks(res):
    fails = [r for r in res if r.get('status') == 'FAIL']
    n = {}
    for r in res:
        n[r.get('status')] = n.get(r.get('status'), 0) + 1
    return ('FAIL' if fails else 'PASS'), 'static_checks %s' % ', '.join('%s %d' % kv for kv in sorted(n.items())), \
        ['%s %s :: %s' % (r['case'], r['check'], r['evidence']) for r in fails[:12]]


def equiv_args(prof, ref, disc, drop=None, json_out=None):
    e = prof.get('equiv') or {}
    a = [os.path.join(ROOT, 'tools/pkg/equiv.py'), ref, disc]
    if e.get('expect_engine'):
        a.append('--expect-engine')
    for s in e.get('allow_site', []):
        if s != drop:
            a += ['--allow-site', s]
    for s in e.get('allow_shrink', []):
        if s != drop:
            a += ['--allow-shrink', s]
    if json_out:
        a += ['--json', json_out]
    return a


# ---------------------------------------------------------------- items
def a0(c):
    st = os.stat(c.disc)
    sha = sha256_file(c.disc)
    c.sha_before = sha
    want = c.prof.get('disc_sha256')
    users = open_by_others(c.disc)
    reasons, status = [], 'PASS'
    if sha == CLEAN_SHA or os.path.realpath(c.disc) == os.path.realpath(CLEAN):
        status, reasons = 'FAIL', ['this is the clean dump, not a candidate']
    if want and sha != want:
        status = 'FAIL'
        reasons.append('sha256 %s… is not the profile\'s reference build %s… (old A10: the disc is not what the '
                       'build recipe / release.json says)' % (sha[:12], want[:12]))
    if users:
        reasons.append('NOTE open in another process: %s (reads are fine; a release candidate must not be in use)'
                       % ', '.join(users))
    summ = 'sha256 %s, %d B, mode %o%s' % (sha, st.st_size, st.st_mode & 0o777,
                                          ('; = profile %s…' % want[:8]) if want and sha == want else
                                          ('' if want else '; profile has no reference sha (INFO)'))
    open(c.ev('disc.sha256'), 'w').write('%s  %s\n' % (sha, rel(c.disc)))
    return item(status if (want or status == 'FAIL') else 'INFO', summ, [rel(c.ev('disc.sha256'))], [], reasons)


def a0b(c):
    sha = sha256_file(c.disc)
    ok = sha == getattr(c, 'sha_before', None)
    return item('PASS' if ok else 'FAIL', 'sha256 after the run %s (%s)' % (sha[:16] + '…', 'unchanged' if ok else
                                                                          'CHANGED'), [], [],
                [] if ok else ['the disc changed during the run (before %s)' % getattr(c, 'sha_before', '?')])


def a1(c):
    owners = ','.join(str(o) for o in c.prof['owners'])
    rc, text, cmd, log = c.run('A1-owner_rows', [os.path.join(ROOT, 'tools/qa/owner_rows.py'), c.disc,
                                                 '--owners', owners])
    last = [ln for ln in text.splitlines() if ln.startswith('owner_rows:')]
    review = [ln.split()[1] for ln in text.splitlines() if ln.startswith('REVIEW')]
    fails = [ln for ln in text.splitlines() if ln.startswith('FAIL')]
    return item('PASS' if rc == 0 else 'FAIL', (last[0] if last else 'rc %d' % rc) +
                ('; REVIEW (not a failure): %s' % ', '.join(review) if review else ''), [log], [cmd], fails[:12])


def a2(c, verify):
    pk = c.prof.get('package')
    if not pk:
        return item('N/A', c.prof.get('package_na', 'no package for this disc kind'), [], [], [])
    dirs = [absp(d) for d in pk['dirs']]
    rc, text, cmd, log = c.run('A2-validate', [os.path.join(ROOT, 'tools/pkg/validate.py')] + dirs + ['--strict'])
    reasons = [ln for ln in text.splitlines() if 'ERROR' in ln or 'WARN' in ln][:12]
    st, summ, ev, cmds = ('PASS' if rc == 0 else 'FAIL'), 'validate --strict rc %d' % rc, [log], [cmd]
    if verify:
        rc2, text2, cmd2, log2 = c.run('A2-pkgapply-verify', [os.path.join(ROOT, 'tools/pkg/pkgapply.py'), 'verify',
                                                             absp(pk.get('clean', CLEAN)), absp(pk['reference'])] + dirs,
                                       timeout=7200)
        tail = [ln for ln in text2.splitlines() if 'REPRODUCES' in ln or 'UNMATCHED' in ln][-2:]
        summ += '; pkgapply verify rc %d %s' % (rc2, ' '.join(tail))
        ev.append(log2)
        cmds.append(cmd2)
        if rc2:
            st = 'FAIL'
            reasons += [ln for ln in text2.splitlines() if 'DIFF' in ln or 'MISSING' in ln or 'UNMATCHED' in ln][:8]
    else:
        summ += '; pkgapply verify not run (--with-verify, ≈ 15+ min)'
    return item(st, summ, ev, cmds, reasons)


def a3(c):
    srcs = [absp('tools/dlc/registry/%s.json' % s) if not s.endswith('.json') else absp(s) for s in c.prof['registry']]
    rc, text, cmd, log = c.run('A3-registry-validate', [os.path.join(ROOT, 'tools/dlc/registry.py'), 'validate'] +
                               srcs + ['--disc', c.disc])
    errs = [ln.strip() for ln in text.splitlines() if ln.strip().startswith('ERROR')]
    warns = [ln.strip() for ln in text.splitlines() if ln.strip().startswith('WARN')]
    m = re.findall(r'(\d+) error\(s\), (\d+) warning\(s\)', text)
    return item('PASS' if rc == 0 and not errs else 'FAIL',
                'registry validate %s: %s' % (','.join(c.prof['registry']),
                                              '; '.join('%s error(s), %s warning(s)' % x for x in m) or 'rc %d' % rc),
                [log], [cmd], errs[:12] + ['NOTE ' + w for w in warns[:6]])


def a5(c):
    js = c.ev('equiv.json')
    rc, text, cmd, log = c.run('A5-equiv', equiv_args(c.prof, c.ref, c.disc, json_out=js), timeout=5400)
    st, summ, reasons = judge_equiv(rc, text, (c.prof.get('equiv') or {}).get('allowed_words'))
    return item(st, summ, [log, rel(js)], [cmd], reasons)


def a6(c):
    js = c.ev('owner_scan.json')
    rc, text, cmd, log = c.run('A6-owner_scan', [os.path.join(ROOT, 'tools/pkg/owner_scan.py'), '--disc', c.disc,
                                                 '--json', js])
    if rc or not os.path.exists(js):
        return item('FAIL', 'owner_scan rc %d' % rc, [log], [cmd], [text.strip()[-300:]])
    st, summ, reasons = judge_owner_scan(json.load(open(js)), c.prof.get('owner_scan') or {})
    return item(st, summ, [log, rel(js)], [cmd], reasons)


def a7(c):
    owners = ','.join(str(o) for o in c.prof['owners'])
    rc, text, cmd, log = c.run('A7-owner_names', [os.path.join(ROOT, 'tools/qa/owner_names.py'), c.disc,
                                                  '--owners', owners])
    res = re.findall(r'^RESULT (\w+)', text, re.M)
    fails = [ln.strip() for ln in text.splitlines() if ln.startswith('owner') and 'FAIL' in ln]
    bycode = [ln.strip() for ln in text.splitlines() if ln.startswith('owner') and 'BY-CODE' in ln]
    st = 'PASS' if rc == 0 and res == ['PASS'] else 'FAIL'
    reasons = fails[:12]
    if bycode and (c.prof.get('owner_names') or {}).get('no_by_code'):
        st = 'FAIL'
        reasons.append('BY-CODE lines on a disc that should use the generic name code: ' + '; '.join(bycode))
    return item(st, 'owner_names %s: RESULT %s%s' % (owners, '/'.join(res) or '?', ('; %d BY-CODE (transitional hook)'
                                                                                   % len(bycode)) if bycode else ''),
                [log], [cmd], reasons)


def a8(c):
    out = []
    for o in c.prof.get('objentry_owners', []):
        rc, text, cmd, log = c.run('A8-objentry_resolve-%d' % o, [os.path.join(ROOT, 'tools/qa/objentry_resolve.py'),
                                                                 c.disc, '--owner', str(o)])
        res = re.findall(r'^RESULT (\w+)', text, re.M)
        out.append((o, rc, res, cmd, log, [ln for ln in text.splitlines() if 'FAIL' in ln]))
    if not out:
        return item('N/A', 'no objentry owners in the profile')
    ok = all(rc == 0 and res == ['PASS'] for _, rc, res, _, _, _ in out)
    return item('PASS' if ok else 'FAIL', '; '.join('owner %d RESULT %s' % (o, '/'.join(r) or 'rc %d' % rc)
                                                    for o, rc, r, _, _, _ in out),
                [x[4] for x in out], [x[3] for x in out], [ln for x in out for ln in x[5]][:12])


def a9(c):
    if not c.prof.get('sora_checks'):
        return item('N/A', 'not a Sora (owner 33) disc kind; a new package needs its own case list')
    js = c.ev('static_checks.json')
    rc, text, cmd, log = c.run('A9-static_checks', [os.path.join(ROOT, 'tools/qa/static_checks.py'), c.disc,
                                                    '--json', js])
    # 2026-10-22: static_checks.py now exits 1 when a case FAILs (it used to exit 0); rc 1 with its json = judge the
    # rows as before (same reasons in the report); any other rc, or rc / rows disagreeing, = FAIL
    if rc not in (0, 1) or not os.path.exists(js):
        return item('FAIL', 'static_checks rc %d' % rc, [log], [cmd], [text.strip()[-300:]])
    st, summ, reasons = judge_static_checks(json.load(open(js)))
    if (rc == 1) != (st == 'FAIL'):
        return item('FAIL', 'static_checks rc %d but rows say %s' % (rc, st), [log, rel(js)], [cmd], reasons)
    return item(st, summ, [log, rel(js)], [cmd], reasons)


def a11(c):
    if not c.prof.get('rowgen', True):
        return item('N/A', 'profile: no rowgen tables for this disc kind')
    js = c.ev('rowgen.json')
    a = [os.path.join(ROOT, 'tools/pkg/rowgen.py'), 'check', '--disc', c.disc]
    for s in c.prof['registry']:
        a += ['--registry', s]
    rc, text, cmd, log = c.run('A11-rowgen-check', a + ['--json', js])
    v = re.findall(r'^VERDICT: (.*)$', text, re.M)
    diffs = [ln.strip() for ln in text.splitlines() if re.search(r'\bDIFF\b', ln)]
    return item('PASS' if rc == 0 else 'FAIL', 'rowgen check: %s' % (v[0] if v else 'rc %d' % rc),
                [log, rel(js)] if os.path.exists(js) else [log], [cmd], diffs[:12])


def a12(c):
    fr = c.prof.get('freed')
    if not fr:
        return item('N/A', c.prof.get('freed_na', 'profile names no freed code ranges'))
    js = c.ev('refscan.json')
    a = [os.path.join(ROOT, 'tools/pkg/engine/p24_refscan.py'), c.disc]
    for lo, hi in fr['ranges']:
        a += [lo, hi]
    rc, text, cmd, log = c.run('A12-refscan', a + ['--json', js])
    if rc or not os.path.exists(js):
        return item('FAIL', 'p24_refscan rc %d' % rc, [log], [cmd], [text.strip()[-300:]])
    dead = [(img, int(lo, 16), int(hi, 16)) for img, lo, hi in fr.get('dead_code', [])]
    st, summ, reasons = judge_refscan(json.load(open(js)), dead)
    return item(st, summ, [log, rel(js)], [cmd], reasons)


def a13(c):
    js = c.ev('stack_rule.json')
    rc, text, cmd, log = c.run('A13-stack_rule', [os.path.join(HERE, 'stack_rule.py'), c.disc, '--json', js])
    res = [ln[7:] for ln in text.splitlines() if ln.startswith('RESULT ')]
    summ = res[0] if res else 'rc %d' % rc
    viol = [ln.strip() for ln in text.splitlines() if ln.strip().startswith(('VIOLATION', 'VQ-ON-SP'))]
    st = 'N/A' if summ.startswith('N/A') else ('PASS' if rc == 0 else 'FAIL')
    if st == 'N/A' and (c.prof.get('engine') or {}).get('module'):
        st, viol = 'FAIL', ['the profile expects a module, the disc has none']
    return item(st, summ, [log] + ([rel(js)] if os.path.exists(js) else []), [cmd], viol[:16])


def a14(c):
    eng = c.prof.get('engine')
    if not eng:
        js = c.ev('engine_disc.json')
        rc, text, cmd, log = c.run('A14-engine_disc', [os.path.join(HERE, 'engine_disc.py'), c.disc, '--json', js])
        d = json.load(open(js)) if os.path.exists(js) else {}
        present = [k for k in ('E1', 'E2', 'E3') if (d.get(k) or {}).get('verdict') != 'N/A']
        return item('FAIL' if present else 'N/A', 'profile: no engine on this disc kind; on disc: %s' %
                    (', '.join(present) or 'no module, no EXTRA.REG, no XSTB (as expected)'), [log], [cmd],
                    ['unexpected engine part on the disc: %s' % k for k in present])
    js = c.ev('engine_disc.json')
    a = [os.path.join(HERE, 'engine_disc.py'), c.disc, '--out', c.ev('engine_files'), '--json', js]
    if eng.get('module'):
        a += ['--module', absp(eng['module'])]
    if eng.get('reg'):
        a += ['--reg', absp(eng['reg'])]
    if eng.get('layout'):
        a += ['--layout', eng['layout']]
    a += ['--owners', ','.join(str(o) for o in c.prof['owners'])]
    rc, text, cmd, log = c.run('A14-engine_disc', a)
    reasons, ev, cmds = [], [log, rel(js)], [cmd]
    d = json.load(open(js)) if os.path.exists(js) else {}
    for k in ('E1', 'E2', 'E3'):
        v = d.get(k, {})
        if v.get('verdict') == 'FAIL':
            if k == 'E1':
                reasons.append('E1 module %s… is %s, expected %s' % (v.get('sha256', '?')[:8],
                                                                    ', '.join(v.get('known_as', [])),
                                                                    v.get('expected', 'a known module')[:20] + '…'))
            else:
                reasons += ['%s %s' % (k, p) for p in v.get('problems', [v.get('evidence', '?')])]
    parts = ['E1 %s' % d.get('E1', {}).get('verdict', '?'), 'E2 %s' % d.get('E2', {}).get('verdict', '?'),
             'E3 %s (%s stubs on disc, abi %s)' % (d.get('E3', {}).get('verdict', '?'),
                                                   len(d.get('E3', {}).get('stubs_on_disc', [])),
                                                   d.get('E3', {}).get('abi_hash', '-'))]
    st = 'FAIL' if rc else 'PASS'
    checks = []
    if eng.get('layout'):
        checks.append(('A14-p24_stubs-dry', [os.path.join(ROOT, 'tools/pkg/engine/p24_stubs.py'), c.disc, '--layout',
                                             eng['layout'], '--dry'], 'already: no change'))
    if eng.get('names'):
        checks.append(('A14-p23_names-dry', [os.path.join(ROOT, 'tools/pkg/engine/patches/p23_names.py'), c.disc,
                                             '--dry'], 'already'))
    if eng.get('p23_upto'):
        # 2026-10-22 P2.9: the OXT tables are per roster -> pass the profile's registry sources (p23_lookups' own
        # default is [sora], which is every profile before p29-test34, so their command lines stay the same)
        regs = [x for s_ in c.prof.get('registry', []) if s_ != 'sora' or len(c.prof.get('registry', [])) > 1
                for x in ('--registry', s_)]
        checks.append(('A14-p23_lookups-dry', [os.path.join(ROOT, 'tools/pkg/engine/patches/p23_lookups.py'), c.disc,
                                               '--upto', eng['p23_upto'], '--dry'] + regs,
                       # 2026-10-22: p23_lookups ends with "<DISC NAME>: already (...)", not "already ..." (first real
                       # run of a p23_upto profile, p23-flags / p25-saves)
                       re.compile(r'^\S+: already \(')))
    for tag, argv, want in checks:
        if '--dry' not in argv:                      # the writers are only ever called in their read-only mode
            raise SystemExit('internal: %s without --dry' % tag)
        rc2, text2, cmd2, log2 = c.run(tag, argv)
        last = text2.strip().splitlines()[-1] if text2.strip() else ''
        good = rc2 == 0 and (want.search(last) is not None if hasattr(want, 'search') else last.startswith(want))
        parts.append('%s: %s' % (tag.split('-', 1)[1], 'already' if good else 'NOT already'))
        ev.append(log2)
        cmds.append(cmd2)
        if not good:
            st = 'FAIL'
            reasons.append('%s: rc %d, "%s"' % (tag, rc2, last[:200]))
    return item(st, '; '.join(parts), ev, cmds, reasons)


TREE = {
    'host_v1': ['tools/pkg/engine/test/run_host_test.py'],
    'host_v2': ['tools/pkg/engine/test/run_host_test_v2.py'],
    'host_p23': ['tools/pkg/engine/test/run_p23_test.py'],
    'host_p25': ['tools/pkg/engine/test/run_p25_test.py'],          # 2026-10-22 (profile p25-saves)
    'host_p27': ['tools/pkg/engine/test/run_p27_test.py'],          # 2026-10-22 (profile p28-sorac)
    'host_p29': ['tools/pkg/engine/test/run_p29_test.py'],          # 2026-10-22 P2.9 / E6 gate (profiles p29-*)
    'host_p29b': ['tools/pkg/engine/test/run_p29b_test.py'],        # 2026-10-22 P2.9b / E7 roster id (p29-roster)
    'sel_rostergen': ['tools/pkg/rostergen.py', 'selftest'],         # 2026-10-22 P2.8 build (profile p28-sorac)
    'sel_pkg11': ['tools/pkg/pkg11.py', 'selftest'],
    'sel_p28_plan': ['tools/pkg/p28_plan.py', 'selftest'],
    'sel_rowgen': ['tools/pkg/rowgen.py', 'selftest'],
    'sel_registry': ['tools/dlc/registry.py', 'selftest'],
    'sel_equiv': ['tools/pkg/equiv.py', '--selftest-allow'],
    'sel_p24_stubs': ['tools/pkg/engine/p24_stubs.py', '--selftest'],
    'sel_find_status': ['tools/pkg/engine/find_status.py', '--selftest'],
    'sel_stack_rule': ['tools/qa/acceptance/stack_rule.py', '--selftest'],
    'sel_engine_disc': ['tools/qa/acceptance/engine_disc.py', '--selftest'],
}


def a15(c):
    names = c.prof.get('tree_checks', list(TREE))
    names = [n for x in names for n in ([k for k in TREE if k.startswith('sel_')] if x == 'selftests' else [x])]
    res, ev, cmds, reasons = [], [], [], []
    for n in names:
        argv = [os.path.join(ROOT, TREE[n][0])] + TREE[n][1:]
        rc, text, cmd, log = c.run('A15-%s' % n, argv, timeout=1800)
        last = [ln for ln in text.strip().splitlines() if ln.strip()][-1:] or ['']
        res.append('%s %s' % (n, 'ok' if rc == 0 else 'FAIL'))
        ev.append(log)
        cmds.append(cmd)
        if rc:
            reasons.append('%s rc %d: %s' % (n, rc, last[0][:200]))
        elif n.startswith('host'):
            res[-1] = '%s (%s)' % (n, last[0].strip()[:60])
    return item('FAIL' if reasons else 'PASS', 'tree (source files today, not the disc): ' + ', '.join(res), ev, cmds,
                reasons)


def a16(c):
    ctl = (c.prof.get('equiv') or {}).get('controls', [])
    if not ctl:
        return item('N/A', 'profile has no equiv controls')
    out, ev, cmds, reasons = [], [], [], []
    for drop in ctl:
        safe = re.sub(r'[^A-Za-z0-9_.-]', '_', drop)
        rc, text, cmd, log = c.run('A16-equiv-without-%s' % safe, equiv_args(c.prof, c.ref, c.disc, drop=drop),
                                   timeout=5400)
        m = re.search(r'^VERDICT: (\w+)', text, re.M)
        v = m.group(1) if m else '?'
        out.append('without %s: %s' % (drop, v))
        ev.append(log)
        cmds.append(cmd)
        if v != 'DIFFERENT':
            reasons.append('equiv without %s is %s: the allow-site is not needed (or equiv cannot see it)' % (drop, v))
    return item('FAIL' if reasons else 'PASS', '; '.join(out), ev, cmds, reasons)


# ---------------------------------------------------------------- report
def write_report(c, results, args, t0):
    known = c.prof.get('known', {})
    lines, unknown_fail, known_fail = [], [], []
    for k in ORDER:
        if k not in results:
            continue
        r = results[k]
        if r['status'] == 'FAIL' and k in known:
            r['status'] = 'FAIL (known: %s)' % known[k]
            known_fail.append(k)
        elif r['status'] == 'FAIL':
            unknown_fail.append(k)
    verdict = 'FAIL' if unknown_fail else 'PASS'
    head = dict(tool='tools/qa/acceptance/run_static.py', when=datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
                disc=rel(c.disc), disc_sha256=getattr(c, 'sha_before', None), profile=c.prof['_path'],
                profile_name=c.prof.get('name'), ref=rel(c.ref), label=args.get('label'), verdict=verdict,
                failed=unknown_fail, known=known_fail, seconds=round(time.time() - t0),
                skipped=[k for k in ORDER if k not in results])
    json.dump(dict(head, items=results), open(c.ev('report.json'), 'w'), indent=1)
    lines.append('# Static acceptance report — %s' % os.path.basename(c.disc))
    lines.append('')
    lines.append('- disc: `%s` sha256 `%s`' % (rel(c.disc), head['disc_sha256']))
    lines.append('- profile: `%s` (%s); reference: `%s`' % (c.prof['_path'], c.prof.get('what', ''), rel(c.ref)))
    lines.append('- run: %s UTC, %d s, `tools/qa/acceptance/run_static.py`%s' % (
        head['when'], head['seconds'], (' — ' + args['label']) if args.get('label') else ''))
    lines.append('- **VERDICT: %s**%s%s' % (verdict, ('; failed: ' + ', '.join(unknown_fail)) if unknown_fail else '',
                                          ('; known limits: ' + ', '.join(known_fail)) if known_fail else ''))
    if head['skipped']:
        lines.append('- not run: %s' % ', '.join(head['skipped']))
    lines.append('')
    lines.append('| item | check | result | summary | evidence |')
    lines.append('|---|---|---|---|---|')
    for k in ORDER:
        if k in results:
            r = results[k]
            lines.append('| %s | %s | **%s** | %s | %s |' % (k, TITLES[k], r['status'], r['summary'].replace('|', '/'),
                                                          '<br>'.join('`%s`' % e for e in r['evidence'])))
    lines.append('')
    for k in ORDER:
        r = results.get(k)
        if r and r['reasons']:
            lines.append('### %s %s' % (k, r['status']))
            lines += ['- %s' % x for x in r['reasons']]
            lines.append('')
    lines.append('### Commands')
    for k in ORDER:
        for cmd in (results.get(k) or {}).get('cmds', []):
            lines.append('- %s: `%s`' % (k, cmd))
    open(c.ev('report.md'), 'w').write('\n'.join(lines) + '\n')
    return verdict, unknown_fail, known_fail


def run(args):
    disc = os.path.abspath(args['disc'])
    if not os.path.isfile(disc):
        sys.exit('no disc %s' % disc)
    prof = load_profile(args['profile'])
    if args.get('owners'):                         # overrides for a quick check of another roster on the same disc kind
        prof['owners'] = [int(x) for x in args['owners'].split(',')]
    if args.get('registry'):
        prof['registry'] = args['registry'].split(',')
    ref = absp(args.get('ref') or prof['ref'])
    sha8 = sha256_file(disc)[:8] if not args.get('out') else ''
    out = absp(args.get('out') or 'dumps/acceptance/%s-%s-%s' % (os.path.splitext(os.path.basename(disc))[0], sha8,
                                                                prof.get('name', 'profile')))
    if os.path.realpath(out).startswith(os.path.realpath(os.path.join(ROOT, 'packages')) + os.sep):
        sys.exit('refusing to write a report under packages/')
    c = Ctx(disc, prof, ref, out)
    only = set(args['only'].split(',')) if args.get('only') else None
    skip = set(args['skip'].split(',')) if args.get('skip') else set()
    if args.get('fast'):
        skip |= {'A5', 'A15'}
    if not args.get('controls'):
        skip.add('A16')
    fns = dict(A0=a0, A1=a1, A2=lambda c: a2(c, args.get('with_verify')), A3=a3, A5=a5, A6=a6, A7=a7, A8=a8, A9=a9,
               A11=a11, A12=a12, A13=a13, A14=a14, A15=a15, A16=a16, A0b=a0b)
    results, t0 = {}, time.time()
    print('static acceptance: %s  profile %s  ref %s  -> %s' % (rel(disc), prof['_path'], rel(ref), rel(out)))
    for k in ORDER:
        if (only and k not in only and k not in ('A0', 'A0b')) or k in skip:
            continue
        t1 = time.time()
        try:
            results[k] = fns[k](c)
        except Exception as e:                     # a tool crash is a FAIL of that item, never a silent PASS
            results[k] = item('FAIL', 'runner error %s: %s' % (type(e).__name__, e))
        r = results[k]
        print('  %-4s %-22s %5.0f s  %s' % (k, r['status'], time.time() - t1, r['summary'][:150]))
        for x in r['reasons'][:4]:
            print('         - %s' % x[:200])
    verdict, fails, known = write_report(c, results, args, t0)
    print('VERDICT %s%s%s  report %s' % (verdict, (' failed ' + ','.join(fails)) if fails else '',
                                        (' known ' + ','.join(known)) if known else '', rel(c.ev('report.md'))))
    return 0 if verdict == 'PASS' else 1


# ---------------------------------------------------------------- selftest
def selftest():
    ok = []

    def t(name, cond):
        ok.append(bool(cond))
        print('%-64s %s' % (name, 'ok' if cond else 'FAILED'))
    ident = 'x\nALLOWED  code EBOOT: 5 word(s)\nVERDICT: IDENTICAL (content, 3 expected engine item(s), 860 allowed site ' \
            'word(s), allowed shrink OVL_BATTLE_APP -512 B)\n'
    t('equiv IDENTICAL + right word count = PASS', judge_equiv(0, ident, 860)[0] == 'PASS')
    t('equiv IDENTICAL + wrong word count = FAIL', judge_equiv(0, ident, 585)[0] == 'FAIL')
    diff = 'DIFF code    PSP_GAME/USRDIR/DATA/OVL_BATTLE_APP.ELF: 2 word(s)/size differ\nVERDICT: DIFFERENT (1 content ' \
           'difference)\n'
    r = judge_equiv(1, diff)
    t('equiv DIFFERENT = FAIL with the DIFF line as reason', r[0] == 'FAIL' and 'OVL_BATTLE_APP' in r[2][0])
    t('equiv without VERDICT = FAIL', judge_equiv(2, 'Traceback ...')[0] == 'FAIL')
    t('equiv oracle-self (0 allowed words) = PASS', judge_equiv(0, 'VERDICT: IDENTICAL (content)\n', 0)[0] == 'PASS')
    scan = dict(xori=[dict(image='EBOOT', va='0x0888b668', site='bgm'), dict(image='OVL_MENU_APP', va='0x08b2c520',
                                                                             site='pics')],
                hits=[dict(image='EBOOT', va='0x088cb180', meaning='owner==33')] * 3, allowed=[])
    spec = dict(xori_max=2, xori_expected=['EBOOT:0x0888b668', 'OVL_MENU_APP:0x08b2c520'], hits_max=3)
    t('owner_scan within budget + expected sites = PASS', judge_owner_scan(scan, spec)[0] == 'PASS')
    t('owner_scan over the immediate budget = FAIL', judge_owner_scan(scan, dict(spec, hits_max=2))[0] == 'FAIL')
    s2 = dict(scan, xori=scan['xori'] + [dict(image='EBOOT', va='0x089a8c88', site='item_code_hooks')])
    r = judge_owner_scan(s2, dict(spec, xori_max=3))
    t('owner_scan unexpected xori site = FAIL naming the site', r[0] == 'FAIL' and 'item_code_hooks' in ' '.join(r[2]))
    t('owner_scan finished package: budget 0', judge_owner_scan(dict(xori=[], hits=[], allowed=[]),
                                                                dict(xori_max=0, hits_max=0))[0] == 'PASS')
    rs = dict(ranges=['0x089a8b94-0x089a8f0c'], hits=[
        dict(image='PSP_GAME/SYSDIR/EBOOT.BIN', at='0x089a8ba0', word='0', kind='branch', value='0x089a8c1c', self=True),
        dict(image='PSP_GAME/SYSDIR/EBOOT.BIN', at='0x089d1fb4', word='0', kind='data', value='0x089a8c40', self=False)])
    dead = [('EBOOT.BIN', 0x089a8b14, 0x089a8f0c), ('EBOOT.BIN', 0x089d1fb4, 0x089d2084)]
    t('refscan: self + dead jump table only = PASS', judge_refscan(rs, dead)[0] == 'PASS')
    rs['hits'].append(dict(image='PSP_GAME/USRDIR/DATA/MODULE/EXTRA.PRX', at='0x00000100', word='0', kind='lui pair',
                           value='0x089a8c00', self=False))
    r = judge_refscan(rs, dead)
    t('refscan: a module pointer into a freed range = FAIL', r[0] == 'FAIL' and 'EXTRA.PRX' in r[2][0])
    t('static_checks FAIL rows counted (exit code alone hides them)',
      judge_static_checks([dict(case='X01', status='FAIL', check='c', evidence='e'),
                           dict(case='X02', status='PASS', check='c', evidence='e')])[0] == 'FAIL')
    pf = dict(equiv=dict(expect_engine=True, allow_site=['stub_table', 'stub_hooks'],
                         allow_shrink=['OVL_BATTLE_APP:0x08b62f70-0x08b63170']))
    a = equiv_args(pf, 'R.iso', 'D.iso', drop='stub_hooks')
    t('equiv argv from the profile (+ control drop)', a[1:] == ['R.iso', 'D.iso', '--expect-engine', '--allow-site',
                                                                 'stub_table', '--allow-shrink',
                                                                 'OVL_BATTLE_APP:0x08b62f70-0x08b63170'])
    names = sorted(f[:-5] for f in os.listdir(PROFILES) if f.endswith('.json'))
    for n in names:
        p = load_profile(n)
        miss = [x for x in [p.get('ref')] + [(p.get('engine') or {}).get(k) for k in ('module', 'reg')] +
                ((p.get('package') or {}).get('dirs') or []) +
                ['tools/dlc/registry/%s.json' % s for s in p.get('registry', [])] if x and not os.path.exists(absp(x))]
        ids = set(r[3] for r in json.load(open(os.path.join(ROOT, 'tools/pkg/code_sites.json')))['ranges'])
        bad_ids = [s for s in (p.get('equiv') or {}).get('allow_site', []) if ':' not in s and s not in ids]
        t('profile %s: files exist, allow-site ids known' % n, not miss and not bad_ids and p.get('owners'))
    import importlib.util
    for mod in ('stack_rule', 'engine_disc'):
        spec_ = importlib.util.spec_from_file_location('p210_' + mod, os.path.join(HERE, mod + '.py'))
        m = importlib.util.module_from_spec(spec_)
        spec_.loader.exec_module(m)
        t('%s.selftest()' % mod, m.selftest())
    with tempfile.TemporaryDirectory(prefix='p210_selftest_') as d:
        c = Ctx(os.path.join(HERE, 'run_static.py'), dict(_path='x', name='t', owners=[33]), 'R.iso', d)
        c.sha_before = 'f' * 64
        res = {'A1': item('PASS', 's'), 'A6': item('FAIL', 's', reasons=['r'])}
        v = write_report(c, res, {}, time.time())
        c.prof['known'] = {'A6': 'P2.5 save hooks'}
        res = {'A1': item('PASS', 's'), 'A6': item('FAIL', 's', reasons=['r'])}
        v2 = write_report(c, res, {}, time.time())
        t('report: unknown FAIL -> FAIL; known FAIL -> PASS with known limit',
          v[0] == 'FAIL' and v2[0] == 'PASS' and v2[2] == ['A6'] and os.path.exists(os.path.join(d, 'report.md')))
    print('run_static selftest:', 'PASS' if all(ok) else 'FAIL', '(%d/%d)' % (sum(ok), len(ok)))
    return all(ok)


def main():
    a = sys.argv[1:]
    if '-h' in a or '--help' in a:          # 2026-10-22: was "unknown argument --help"
        print(__doc__)
        return
    if '--selftest' in a:
        sys.exit(0 if selftest() else 1)
    if '--list-profiles' in a:
        for f in sorted(os.listdir(PROFILES)):
            if f.endswith('.json'):
                p = json.load(open(os.path.join(PROFILES, f)))
                print('%-14s %s' % (f[:-5], p.get('what', '')))
        return
    args = {}
    flags = {'--fast': 'fast', '--with-verify': 'with_verify', '--controls': 'controls'}
    vals = {'--disc': 'disc', '--profile': 'profile', '--ref': 'ref', '--out': 'out', '--only': 'only',
            '--skip': 'skip', '--label': 'label', '--owners': 'owners', '--registry': 'registry'}
    i = 0
    while i < len(a):
        if a[i] in flags:
            args[flags[a[i]]] = True
        elif a[i] in vals and i + 1 < len(a):
            args[vals[a[i]]] = a[i + 1]
            i += 1
        else:
            print('unknown argument %s' % a[i])
            sys.exit(2)
        i += 1
    if 'disc' not in args or 'profile' not in args:
        print(__doc__)
        sys.exit(2)
    sys.exit(run(args))


if __name__ == '__main__':
    main()
