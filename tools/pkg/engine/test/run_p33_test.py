"""Phase 3 P3.3 host test (notes/phase3/P3.3-tables64.md): engine tables for 64 owners = the engine 2.8.0 module
(tools/pkg/engine/extra/p3/) + the code-image words (tools/pkg/engine/patches/p33_tables.py) + the installer data
(rostergen p3 mode, registry.py header 0x50). No emulator, no ISO written.

  python3 -I tools/pkg/engine/test/run_p33_test.py [ISO]    (ISO default = the clean dump, READ ONLY)
Part 1, module (C, x86-64, host_test_v2.c; extra/p3/ copied under the build names): otab_state / slots / the published
directory and the copies, per case: live (Sora + test fighter; Sora + test fighter + test35 + test36 with a strings
record), no section (0x48 file), no OTP1 directory, a bad record, a bad KEYREF, registry refused (roster id), no memory,
a slot that is not its default, module_stop puts the defaults back.
Part 2, game code (mips_emu): every changed site / helper run with the engine 2.7.0 words and with the 2.8.0 words:
  * slots = disc defaults (module missing): the 2.8.0 words give exactly the 2.7.0 result for owners 0..63 (and 64+
    where an owner is an input) - registers, every game call with its arguments, the return value;
  * slots = the module's copies (rows 0..63 from the installer section): the result equals the 2.7.0 code run on the
    same tables made 64 rows long in place (or a Python model where the old code cannot reach owners >= 35).
Part 3, installer data: the section's rows 0..n-1 = the installed image's rows for every table; the patch document's
old words = the clean words; registry.py 0x50 file round trip.
Planted bugs (module and words) must be caught. Exit 0 = all PASS. Writes only its temp dir.
"""
import argparse
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ENG = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(ENG, '../../..'))
sys.dont_write_bytecode = True
for _p in (HERE, ENG, os.path.join(ENG, 'patches'), os.path.join(ROOT, 'tools/dlc'), os.path.join(ROOT, 'tools/pkg'),
           os.path.join(ROOT, 'tools/scripts')):
    sys.path.insert(0, _p)
import mips_emu as E  # noqa: E402
import p33_tables as P  # noqa: E402
import registry  # noqa: E402
import rowgen as RG  # noqa: E402
import rostergen as RGN  # noqa: E402
import run_host_test_v2 as hv2  # noqa: E402
import install_engine as ie  # noqa: E402
import isolib as iso  # noqa: E402
import xidx  # noqa: E402
from mips_asm import asm  # noqa: E402

FROZEN = 'p38'                         # module folder of the selected layout (main(): 2.8.0 p3 .. 2.8.3 p36, 2.8.4 p37, 2.8.5 p38)
OK = []
COPY_BASE = 0x09A00000                   # where part 2 puts the module copies (any free RAM)
SP = 0x09F00000
TRI_LO = 0x089C1C80


def check(name, ok, detail=''):
    print('  %-86s %s%s' % (name, 'PASS' if ok else 'FAIL', '' if ok or not detail else '  (%s)' % str(detail)[:300]))
    OK.append(bool(ok))
    return ok


def src(name):
    d = os.path.join(ROOT, 'tools/dlc/registry/%s.json' % name)
    if name == 'testfighter':
        d = os.path.join(ROOT, 'packages/testfighter/registry.json')
    return registry.load_source(d)


# ------------------------------------------------------------------ installed images (in memory)
class World:
    """the code images of one install: engine words (2.7.0 or 2.8.0) + the roster's installer words"""

    def __init__(self, roster, p3, stages=()):
        clean = RGN.clean_images()
        imgs = P.images270(clean)
        self.base = {k: v[2] for k, v in imgs.items()}
        work = {k: bytearray(v[1]) for k, v in imgs.items()}
        if p3:
            for (img, va), (o, n, c, lab) in P.edits(imgs).items():
                struct.pack_into('<I', work[img], va - self.base[img], n)
        r = RGN.generate(roster, clean, p3=p3, stages=stages) if stages else RGN.generate(roster, clean, p3=p3)
        self.errors = [e for e in r.errors if not e.startswith('rowgen refused') or 'owner 3' not in e]
        for img, cov in r.cover.items():
            for a in cov:
                work[img][a - self.base[img]] = r.work[img][a - self.base[img]]
        self.work = {k: bytes(v) for k, v in work.items()}
        self.otab = r.otab
        self.roster = roster


class FastMem(E.Mem):
    def wbulk(self, a, b):
        i = 0
        while i < len(b):
            p = self._page(a + i)
            o = (a + i) & 0xFFF
            n = min(4096 - o, len(b) - i)
            p[o:o + n] = b[i:i + n]
            i += n

    def clone(self):
        return CowMem(self)

    def lookup(self, k):
        return self.pages.get(k)


class CowMem(FastMem):
    """copy-on-write view of a FastMem (a run's writes stay in the view)"""

    def __init__(self, base):
        super().__init__()
        self.base = base

    def lookup(self, k):
        p = self.pages.get(k)
        return p if p is not None else self.base.lookup(k)

    def _page(self, a):
        p = self.pages.get(a >> 12)
        if p is None:
            b = self.base.lookup(a >> 12)
            p = self.pages[a >> 12] = bytearray(b) if b is not None else bytearray(4096)
        return p

    def read(self, a, n):
        out = bytearray()
        for i in range(n):
            x = a + i
            p = self.lookup(x >> 12)
            out.append(p[x & 0xFFF] if p is not None else 0)
        return bytes(out)


def memory(world, overlay):
    m = FastMem()
    m.wbulk(world.base['EBOOT'], world.work['EBOOT'])
    m.wbulk(world.base[overlay], world.work[overlay])
    return m


def put_copies(m, otab, extend_at_default=False, only=None):
    """module copies at COPY_BASE (slots written), or (extend_at_default) the 64 rows written over the vanilla tables
    in place (the 'old code on a 64-row table' reference). -> {slot: address}"""
    d = P.otab_decode(otab)
    strings = d.get(P.OTB_STR)
    s_addr = COPY_BASE
    pos = COPY_BASE
    if strings:
        m.wbulk(pos, strings['data'])
        pos += (len(strings['data']) + 15) & ~15
    out = {}
    for slot, rec in sorted(d.items()):
        if slot == P.OTB_STR:
            continue
        data = bytearray(rec['data'])
        if rec['flags'] & P.OTB_KEYREF:
            for k in range(0, len(data), 4):
                v = struct.unpack_from('<I', data, k)[0]
                if v & 0xFFFF0000 == 0x80000000:
                    struct.pack_into('<I', data, k, s_addr + (v & 0xFFFF))
        name = P.SLOTS[slot][0]
        if only is not None and name not in only:
            continue
        if extend_at_default:
            m.wbulk(P.slot_default(name), bytes(data))
            out[slot] = P.slot_default(name)
        else:
            m.wbulk(pos, bytes(data))
            m.w32(P.slot_va(name), pos)
            out[slot] = pos
            pos += (len(data) + 15) & ~15
    return out


# ------------------------------------------------------------------ the stepper
class Calls:
    def __init__(self):
        self.log = []

    def hook(self, target, cpu, kind):
        self.log.append((target, cpu['a0'], cpu['a1'], cpu['a2'], cpu['a3']))
        return (0x5000 + len(self.log)) & 0xFFFF


OK_PANEL = []
EXTRA_STOPS = {0x08AE4370: (0x08AE440C,)}           # start -> other end points of the span (the branch target)


def run_span(m, start, stop, regs, code_ranges, max_steps=4000):
    """execute from start until pc == stop (branches / calls inside; calls to code outside code_ranges = game calls,
    logged with a0-a3 and answered with a counter)"""
    calls = Calls()
    cpu = E.CPU(m, code_ranges, calls.hook)
    for k, v in regs.items():
        cpu[k] = v
    pc, steps = start, 0
    extra = EXTRA_STOPS.get(start, ())               # a site whose use sits in a branch delay slot (P3.7 ASSIST)
    while pc != stop and pc not in extra:
        steps += 1
        if steps > max_steps:
            raise RuntimeError('span 0x%08x: too many steps' % start)
        br = cpu.exec(pc)
        if br is None:
            pc += 4
            continue
        target, link, via_ra = br[:3]
        if target is None and len(br) > 3:
            pc += 8
            continue
        if link is not None and target is not None:
            cpu.r[link] = pc + 8
        if cpu.exec(pc + 4) is not None:
            raise RuntimeError('branch in a delay slot at 0x%08x' % (pc + 4))
        if target is None:
            pc += 8
        elif cpu.is_code(target) or target == stop or target in extra:
            pc = target
        elif link is not None:
            cpu.r[2] = calls.hook(target, cpu, 'call')
            pc += 8
        else:
            raise RuntimeError('span 0x%08x: jump out to 0x%08x' % (start, target))
    return cpu, calls.log


def run_fn(m, entry, regs, code_ranges):
    calls = Calls()
    cpu = E.CPU(m, code_ranges, calls.hook)
    for k, v in regs.items():
        cpu[k] = v
    v0 = cpu.call(entry)
    return cpu, calls.log, v0


def regs_random(rnd, owner_regs):
    r = {n: rnd.getrandbits(32) for n in E.REGS[1:] if n not in ('sp', 'ra', 'zero')}
    for k in list(r):
        if k in ('a0', 'a1', 'a2', 'a3', 's0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 'fp', 't0', 't1', 't2', 't3'):
            r[k] = 0x09800000 + (r[k] & 0xFFFC)          # pointers into fake RAM (zero pages)
    r['sp'] = SP
    r.update(owner_regs)
    return r


def diff_regs(a, b, allow):
    return [n for i, n in enumerate(E.REGS) if a.r[i] != b.r[i] and n not in allow]


# ------------------------------------------------------------------ part 1: the module (C on the host)
C_PLANTS = [('KEYREF not relocated', 'v2.c', '\t\t\t\tw[k] = PTR32(sdst + x);\n', '\t\t\t\t;\n', 'live36'),
            ('SELF not relocated', 'v2.c', '\t\t\t\tw[k] = PTR32(d + x);\n', '\t\t\t\t;\n', 'live_self'),
            ('stride x rows check dropped', 'v2.c', (' || !dlen || st * rows != dlen)', '(!dlen || st * rows != dlen)'),
             (' || !dlen)', '(!dlen)'), 'bad_record'),
            ('directory default check dropped', 'v2.c',
             '\t\t\tif (dv < OTB_IMG_LO || dv >= OTB_IMG_HI)\n\t\t\t\treturn OTB_NO_DIR;      /* not a vanilla default: no engine 2.8.0 directory there */\n',
             '', 'slot_not_default'),
            ('defaults not restored at stop', 'v2.c',
             ('\t\t\t\tdir[2 + g_otb_slot[i]] = g_otb_old[i];\n', '\t\t\t\t*e = g_otb_old[i];\n'),
             ('\t\t\t\t;\n', '\t\t\t\t;\n'), 'live')]


def compile_tree(tmp, tag, plant=None):
    ex, te = hv2.frozen_tree(os.path.join(tmp, tag), FROZEN)
    if plant:
        p = os.path.join(ex, plant[1])
        os.chmod(p, 0o644)                      # the frozen folders are read only; the copy may be edited
        s = open(p).read()
        alts = list(zip(plant[2], plant[3])) if isinstance(plant[2], tuple) else [(plant[2], plant[3])]
        for a, b in alts:                       # (a plant may name the text of several module versions)
            if s.count(a) == 1:
                open(p, 'w').write(s.replace(a, b))
                break
        else:
            raise SystemExit('plant %s: text not found once in %s' % (plant[0], plant[1]))
    exe = os.path.join(tmp, tag, 'host_test_v2')
    cmd = ['gcc', '-O1', '-w' if plant else '-Wall', '-DHOST_TEST', '-DENGINE_V2', '-I', ex, '-o', exe,
           os.path.join(te, 'host_test_v2.c')]
    if not plant:
        cmd.insert(3, '-Wextra')
    subprocess.run(cmd, check=True)
    return exe


def tri_window(world, with_dir=True, dir_edit=None):
    """host_tri (0x240 words at 0x089C1C80) = the installed EBOOT words there (2.8.0: XSTB tables + OTP1 directory)"""
    b = world.work['EBOOT']
    o = TRI_LO - world.base['EBOOT']
    t = list(struct.unpack('<576I', b[o:o + 0x900]))
    if not with_dir:
        k = (P.OTP_VA - TRI_LO) // 4
        t[k] = 0
    if dir_edit:
        dir_edit(t)
    return t


def eboot_window(world):
    b = world.work['EBOOT']
    o = 0x089A8B00 - world.base['EBOOT']
    return list(struct.unpack('<128I', b[o:o + 512]))


DISC = {}
RID = 0x33C0FFEE                                    # roster id of every part-1 file pair


def disc_info():
    if not DISC:
        with open(os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso'), 'rb') as f:   # read only (p14_rows)
            off, size = iso.find_file(f, ie.DATA_DIR, b'PACKAGE_INFO.BIN')
            DISC.update(info=iso.read_at(f, off * iso.SECTOR, size),
                        pkg_size=iso.find_file(f, ie.DATA_DIR, b'PACKAGE.BIN')[1], rows=ie.info_rows(f))
        rows = ie.rows_from_file(os.path.join(HERE, 'p14_rows.json'), DISC['rows'])
        DISC['idx'] = xidx.build([dict(hash=r['hash'], sector=r['sector'], size=r['size'], override=r['override'],
                                       path=r['path']) for r in rows], RID)
    return DISC


def otp2_window(world):
    """host_otp2 (32 words at 0x0886FAC0) = the installed EBOOT words there (2.8.10: the OTP2 directory)"""
    b = world.work['EBOOT']
    o = 0x0886FAC0 - world.base['EBOOT']
    return list(struct.unpack('<32I', b[o:o + 128]))


def run_case(exe, d, world, reg, tri=None, env=None, otp2=None):
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    di = disc_info()
    open(os.path.join(d, 'EXTRA.IDX'), 'wb').write(di['idx'])
    open(os.path.join(d, 'PACKAGE_INFO.BIN'), 'wb').write(di['info'])
    open(os.path.join(d, 'PACKAGE.BIN.size'), 'w').write(str(di['pkg_size']))
    open(os.path.join(d, 'eboot.bin'), 'wb').write(struct.pack('<128I', *eboot_window(world)))
    open(os.path.join(d, 'tri.bin'), 'wb').write(struct.pack('<576I', *(tri or tri_window(world))))
    open(os.path.join(d, 'otp2.bin'), 'wb').write(struct.pack('<32I', *(otp2 or otp2_window(world))))
    if reg is not None:
        open(os.path.join(d, 'EXTRA.REG'), 'wb').write(reg)
    out = subprocess.run([exe], env=dict(os.environ, XDIR=d, **(env or {})), capture_output=True, text=True,
                         check=True).stdout.splitlines()
    kv = dict(p.split('=', 1) for p in out[0].split())
    ol = [ln for ln in out if ln.startswith('otab ')][0]
    kv.update({'o_' + k: v for k, v in (p.split('=', 1) for p in ol.split()[1:])})
    kv['dir'] = [int(x, 16) for x in [ln for ln in out if ln.startswith('otpdir')][0].split()[1:]]
    kv['mem'] = [int(x, 16) for x in [ln for ln in out if ln.startswith('otabmem')][0].split()[1:]]
    kv['after'] = [int(x, 16) for x in [ln for ln in out if ln.startswith('after_otpdir')][0].split()[1:]]
    for key, tag in (('dir2', 'otp2dir'), ('after2', 'after_otp2dir')):      # 2.8.10 module only
        ln = [x for x in out if x.startswith(tag + ' ')]
        if ln:
            kv[key] = [int(x, 16) for x in ln[0].split()[1:]]
    return kv


def dir_cmp(a, b, ndir):
    """directory words 0 .. 2 + ndir equal, except entry SAVEFN (2.8.5+: the module's statistics function, published
    independent of the owner tables)"""
    skip = {2 + P.SAVEFN} if 'SAVEFN' in P.SLOT else set()
    return [x for i, x in enumerate(a[:2 + ndir]) if i not in skip] == [x for i, x in enumerate(b[:2 + ndir]) if i not in skip]


def copies_ok(kv, otab, ndir):
    """every slot of the section points at a module copy = the section's rows (KEYREF relocated into the strings)"""
    d = P.otab_decode(otab)
    if kv.get('o_state') != '2':
        return False, 'otab state %s' % kv.get('o_state')
    addr, mem = int(kv['o_addr'], 16), kv['mem']
    raw = struct.pack('<%dI' % len(mem), *mem)
    want_slots = sum(1 << s for s in d if s != P.OTB_STR) & 0xFFFFFFFF   # (the status word keeps slots 0..31)
    if int(kv['o_slots'], 16) != want_slots:
        return False, 'slots %s' % kv['o_slots']
    st = d.get(P.OTB_STR)
    for slot, rec in d.items():
        if slot == P.OTB_STR:
            continue
        p = kv['dir'][2 + slot] if slot < 34 else kv['dir2'][2 + slot - 34]
        if not addr <= p < addr + len(raw):
            return False, 'slot %d -> %08x outside the block' % (slot, p)
        got = raw[p - addr:p - addr + len(rec['data'])]
        want = bytearray(rec['data'])
        if rec['flags'] & getattr(P, 'OTB_SELF', 0):     # 2.8.7: pointers into the record's own copy
            for k in range(0, len(want), 4):
                v = struct.unpack_from('<I', want, k)[0]
                if v & 0xFFFF0000 == 0x40000000:
                    struct.pack_into('<I', want, k, p + (v & 0xFFFF))
        if rec['flags'] & P.OTB_KEYREF:
            for k in range(0, len(want), 4):
                v = struct.unpack_from('<I', want, k)[0]
                if v & 0xFFFF0000 == 0x80000000:
                    sa = struct.unpack_from('<I', got, k)[0]
                    if not st or raw[sa - addr:sa - addr + 8].split(b'\0')[0] != \
                            st['data'][v & 0xFFFF:].split(b'\0')[0]:
                        return False, 'slot %d entry %d: KEYREF not the string' % (slot, k // 4)
                    struct.pack_into('<I', want, k, sa)
        if bytes(got) != bytes(want):
            return False, 'slot %d copy differs' % slot
    if not dir_cmp(kv['after'], kv['dir_disc'], ndir):
        return False, 'module_stop did not restore the defaults'
    if kv.get('dir2_disc') is not None and kv.get('after2') != kv['dir2_disc']:
        return False, 'module_stop did not restore the OTP2 defaults'
    return True, ''


def otab_encode(dd):
    """{slot: dict(stride, rows, flags, data)} -> OTB1 section bytes (records in slot order, strings last)"""
    recs = sorted((k for k in dd if k != P.OTB_STR)) + ([P.OTB_STR] if P.OTB_STR in dd else [])
    hdr = 8 + 16 * len(recs)
    rb, data = b'', b''
    for k in recs:
        r = dd[k]
        b = b'' if r['flags'] & P.OTB_ZERO else r['data']
        rb += struct.pack('<HHHHII', k, r['stride'], r['rows'], r['flags'], hdr + len(data), len(b))
        data += b + bytes(-len(b) % 4)
    return struct.pack('<IHH', P.OTB_MAGIC, len(recs), P.OTB_VERSION) + rb + data


def part1(tmp, w2, w36):
    print('part 1: engine module (host C, extra/%s/)' % FROZEN)
    abi = 0x2F2EAE84
    ros2, ros4 = w2.roster, w36.roster
    reg_live = registry.build(ros2, roster=(RID, abi), otab=w2.otab)
    reg_36 = registry.build(ros4, roster=(RID, abi), otab=w36.otab)
    reg_plain = registry.build(ros2, roster=(RID, abi))
    bad = bytearray(w2.otab)
    struct.pack_into('<H', bad, 8 + 2, 3)                # record 0: stride 4 -> 3 (stride x rows != length)
    reg_bad = registry.build(ros2, roster=(RID, abi), otab=bytes(bad))
    kb = bytearray(w36.otab)                            # a KEYREF that points into the middle of a string
    dd = P.otab_decode(w36.otab)
    for i in range(struct.unpack_from('<H', kb, 4)[0]):
        slot, st_, rows, fl, off, ln = struct.unpack_from('<HHHHII', kb, 8 + 16 * i)
        if fl & P.OTB_KEYREF:
            for k in range(off, off + ln, 4):
                if struct.unpack_from('<I', kb, k)[0] & 0xFFFF0000 == 0x80000000:
                    struct.pack_into('<I', kb, k, 0x80000001)
    reg_badkey = registry.build(ros4, roster=(RID, abi), otab=bytes(kb))
    reg_refused = bytearray(reg_live)
    struct.pack_into('<I', reg_refused, 0x40, 0x0BADF00D)  # roster id differs from... (no IDX: an id needs one)

    def not_default(t):
        t[(P.OTP_VA - TRI_LO) // 4 + 2 + P.SLOT['T12']] = 0x12345678
    reg_self = None
    if 'QBDESC' in P.SLOT:                              # S1 (2.8.7): a QBDESC block with pointers to itself
        dd = P.otab_decode(w36.otab)
        blk = bytearray(0x5F0)
        struct.pack_into('<I', blk, 0, 0x40000000 | 0x2F0)
        for v in range(3):
            struct.pack_into('<I', blk, P.QBD_PTRTAB + 4 * v, 0x40000000 | (0x170 + 0x80 * v))
        struct.pack_into('<I', blk, 8, 0x40001234 & 0xFFFF05FF)   # (another in-block offset)
        dd[P.SLOT['QBDESC']] = dict(stride=4, rows=len(blk) // 4, flags=P.OTB_SELF, data=bytes(blk))
        reg_self = registry.build(ros4, roster=(RID, abi), otab=otab_encode(dd))
        w_self = World.__new__(World)
        w_self.__dict__.update(w36.__dict__)
        w_self.otab = otab_encode(dd)                   # (the copies are checked against this section)
        bs = dict(dd)
        bb = bytearray(blk)
        struct.pack_into('<I', bb, 4, 0x40000600)       # an offset past the block -> the section is refused
        bs[P.SLOT['QBDESC']] = dict(bs[P.SLOT['QBDESC']], data=bytes(bb))
        reg_selfbad = registry.build(ros4, roster=(RID, abi), otab=otab_encode(bs))
    reg_stg = w_stg = None
    if 'QBUNLOCK' in P.SLOT:                            # S2 / S3: a full stage install (every slot that can have a
        stg = [dict(id='stage-copy-orgs', map_id=215, base_map=37, unlock_flag=-1)]   # record + strings: 33 on 2.8.9)
        if P.LAYOUTS[P.LAYOUT].get('stage_codes'):
            stg.append(dict(id='own', map_id=217, base_map=37, unlock_flag=-1, code='dwn01', base_code='org50'))
        w_stg = World(ros4, P.LAYOUT, stages=stg)
        cap = P.LAYOUTS[P.LAYOUT].get('otb_max', P.OTB_MAX_DEFAULT)
        nrec = struct.unpack_from('<H', w_stg.otab, 4)[0] if w_stg.otab else 0
        check('owner tables with stages: %d records, engine cap %d, no installer error' % (nrec, cap),
              not w_stg.errors and 0 < nrec <= cap, w_stg.errors)
        reg_stg = registry.build(ros4, roster=(RID, abi), otab=w_stg.otab)
        big = bytearray(w_stg.otab)
        struct.pack_into('<H', big, 4, cap + 1)          # a record count past the module cap -> refused
        reg_big = registry.build(ros4, roster=(RID, abi), otab=bytes(big))
        keep = P.LAYOUTS[P.LAYOUT].get('otb_max')
        P.LAYOUTS[P.LAYOUT]['otb_max'] = nrec - 1       # the installer refuses a section the module would refuse
        try:
            w_cut = World(ros4, P.LAYOUT, stages=stg)
            check('installer refuses %d records on a cap of %d (clean error)' % (nrec, nrec - 1),
                  any('at most %d per section' % (nrec - 1) in e for e in w_cut.errors), w_cut.errors)
        finally:
            if keep is None:
                del P.LAYOUTS[P.LAYOUT]['otb_max']
            else:
                P.LAYOUTS[P.LAYOUT]['otb_max'] = keep
    otp2_for = {}
    if P.LAYOUTS[P.LAYOUT].get('otp2'):                # 2.8.10: a record for slot 34 lands in the OTP2 directory
        dd = P.otab_decode(w36.otab)
        dd[34] = dict(stride=4, rows=4, flags=0, data=struct.pack('<4I', 0x11111111, 0x22222222, 0x33333333, 0x44444444))
        w_o2 = World.__new__(World)
        w_o2.__dict__.update(w36.__dict__)
        w_o2.otab = otab_encode(dd)
        reg_o2 = registry.build(ros4, roster=(RID, abi), otab=w_o2.otab)
        win = otp2_window(w36)
        assert win[0] == P.OTP2_MAGIC and win[1] & 0xFFFF == P.LAYOUTS[P.LAYOUT]['otp2'], win[:2]
        win_def = list(win)
        win_def[2] = 0x089CAA14                         # a default inside the game images for entry 0 (slot 34)
        otp2_for['otp2_slot34'] = win_def
        win_none = list(win_def)
        win_none[0] = 0                                 # no OTP2 directory on the disc -> the section is refused
        otp2_for['otp2_missing'] = win_none
        otp2_for['otp2_spare'] = list(win)              # entry 0 = 0 (spare, no default) -> refused
    cases = [  # name, world, reg, tri, env, want reg_state, want otab_state
        ('live', w2, reg_live, None, None, '2', '2'),
        ('live36', w36, reg_36, None, None, '2', '2'),
        ('no_section', w2, reg_plain, None, None, '2', '0'),
        ('no_dir', w2, reg_live, tri_window(w2, with_dir=False), None, '-8', '-1'),
        ('bad_record', w2, reg_bad, None, None, '-8', '-2'),
        ('bad_keyref', w36, reg_badkey, None, None, '-8', '-2'),
        ('registry_refused', w2, bytes(reg_refused), None, None, '-9', '0'),
        ('no_memory', w2, reg_live, None, {'NOMEM': 'xtra_otab'}, '-8', '-3'),
        ('slot_not_default', w2, reg_live, tri_window(w2, dir_edit=not_default), None, '-8', '-1'),
    ] + ([('live_self', w_self, reg_self, None, None, '2', '2'),
          ('self_past_end', w36, reg_selfbad, None, None, '-8', '-2')] if reg_self else []) + \
        ([('live_stages', w_stg, reg_stg, None, None, '2', '2'),
          ('records_past_cap', w_stg, reg_big, None, None, '-8', '-2')] if reg_stg else []) + \
        ([('otp2_slot34', w_o2, reg_o2, None, None, '2', '2'),
          ('otp2_missing', w_o2, reg_o2, None, None, '-8', '-2'),
          ('otp2_spare', w_o2, reg_o2, None, None, '-8', '-1')] if otp2_for else [])
    exe = compile_tree(tmp, 'on')
    res = {}
    ndir = len(P.SLOTS)
    for name, w, reg, tri, env, want_r, want_o in cases:
        kv = run_case(exe, os.path.join(tmp, 'case', name), w, reg, tri, env, otp2=otp2_for.get(name))
        t = tri or tri_window(w)
        kv['dir_disc'] = t[(P.OTP_VA - TRI_LO) // 4:(P.OTP_VA - TRI_LO) // 4 + 36]
        if 'dir2' in kv:
            kv['dir2_disc'] = otp2_for.get(name) or otp2_window(w)
        res[name] = kv
        if want_o == '2':
            ok, why = copies_ok(kv, w.otab, ndir)
            ok = ok and kv['reg_state'] == want_r and kv['size'] in ('0x1a0', '0x1b0', '0x1c0', '0x1d0')   # host: 8-B pointers (2.8.2: 0x1c0, 2.8.5: 0x1d0)
        else:
            ok = kv['reg_state'] == want_r and kv['o_state'] == want_o and kv['o_slots'] == '00000000' and \
                dir_cmp(kv['dir'], kv['dir_disc'], ndir) and kv['o_bytes'] == '0'
            why = 'reg %s otab %s slots %s first_bad %s' % (kv['reg_state'], kv['o_state'], kv['o_slots'],
                                                           kv.get('first_bad'))
        check('module %-18s reg_state %-3s otab_state %-3s (want %s / %s)' % (
            name, kv['reg_state'], kv['o_state'], want_r, want_o), ok, why)
    kv = res['live']
    check('module live: gate-flag ranges published (FLAG_N), stubs written', kv['stub_state'] == '2' and
          kv['flag_ranges'] != '0')
    plants = []
    for k, pl in enumerate(C_PLANTS):
        if not [x for x in cases if x[0] == pl[4]]:   # (a case of a later engine layout)
            continue
        exe_p = compile_tree(tmp, 'plant%d' % k, pl)
        c = [x for x in cases if x[0] == pl[4]][0]
        kvp = run_case(exe_p, os.path.join(tmp, 'case', 'plant%d' % k), c[1], c[2], c[3], c[4])
        t = c[3] or tri_window(c[1])
        kvp['dir_disc'] = t[(P.OTP_VA - TRI_LO) // 4:(P.OTP_VA - TRI_LO) // 4 + 36]
        if c[6] == '2':
            caught = not copies_ok(kvp, c[1].otab, ndir)[0]
        else:
            caught = kvp['reg_state'] != c[5] or kvp['o_state'] != c[6]
        plants.append((pl[0], caught))
    return res, plants


# ------------------------------------------------------------------ part 2: the game code
def site_specs():
    """(label, overlay, start, stop, owner-input function owner -> regs, allow-diff regs, slots it reads)"""
    M = 'OVL_MENU_APP'
    S = []
    for va, o in P.REMAPS:
        S.append(('PIC remap 0x%08X' % va, M, va, va + 16, (lambda r: lambda ow: {r: ow})(o), {'t2', 'ra'}, ['PIC']))
    S.append(('PIC party list', M, 0x08B2AB64, 0x08B2AB74, lambda ow: {'a1': ow}, {'t1', 't2', 'ra'}, ['PIC']))
    S.append(('PIC party slots', M, 0x08B2C520, 0x08B2C530, lambda ow: {'s0': ow}, {'t0', 't1', 't2', 'ra'}, ['PIC']))
    S.append(('PIC setup picture (player)', M, 0x08AA4580, 0x08AA4590, lambda ow: {'s4': ow - 1},
              {'t0', 't1', 't2', 'ra'}, ['PIC']))
    S.append(('PIC setup picture (CPU)', M, 0x08AA6278, 0x08AA6288, lambda ow: {'s5': ow - 1},
              {'t0', 't1', 't2', 'ra'}, ['PIC']))
    for a1 in (0, 1):
        S.append(('SETUP frame row (player, a1=%d)' % a1, M, 0x08AA4500, 0x08AA4540,
                  (lambda x: lambda ow: {'s4': ow - 1, 'a1': x, 'a2': 0x08AA8864})(a1), {'v1', 'ra'}, ['SETUP']))
    S.append(('SETUP frame row (CPU)', M, 0x08AA61D8, 0x08AA61FC, lambda ow: {'s5': ow - 1, 's6': 0x08AA8864},
              {'t1'}, ['SETUP']))
    S.append(('PARTY_FRAME party slots', M, 0x08B2C5FC, 0x08B2C62C, lambda ow: {'s0': ow}, {'ra'}, ['PFRAME']))
    S.append(('REC_ICON Records icon', M, 0x08A3F578, 0x08A3F58C, lambda ow: {'a0': ow}, {'a2'}, ['RECI']))
    S.append(('T14F OQ face reader', M, 0x08A54060, 0x08A54070, lambda ow: {'a1': 4 * ow}, {'a3'}, ['T14F']))
    for name, img, va_lui, va_use, what in P.VANILLA_REFS:
        if name not in P.SLOT:                      # not moved in this layout
            continue
        ov = img if img != 'EBOOT' else 'OVL_MENU_APP'
        im = P.images270()
        rd = P.R[(P.word(im, img, va_use) >> 16) & 31]
        rx = P.R[(P.word(im, img, va_lui) >> 16) & 31]
        allow = set()
        if rx != rd:                                # the lui register (T10C: a3) must be dead after the pair
            if not lui_reg_dead(im, img, va_use + 4, (P.word(im, img, va_lui) >> 16) & 31):
                raise SystemExit('%s: %s is read after the site' % (what, rx))
            allow = {rx}
        S.append(('%s %s' % (name, what), ov, va_lui, va_use + 4, lambda ow: {}, allow, [name], rd))
    return S


def lui_reg_dead(im, img, va, r):
    """register r (a caller-saved temporary) is dead after va: on the straight-line code up to the function's `jr ra`
    every read of r comes after a write of r (branches inside that range land inside it: checked by the forward scan
    covering the whole rest of the function; r is not preserved across the return)"""
    if P.R[r] not in ('v0', 'v1', 'a0', 'a1', 'a2', 'a3', 't0', 't1', 't2', 't3', 't4', 't5', 't6', 't7', 't8', 't9'):
        return False
    written = False
    for a in range(va, va + 4 * 400, 4):
        w = P.word(im, img, a)
        op, rs, rt, rd = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31
        if w == 0x03E00008:
            return True
        reads = rs == r or (rt == r and (op == 0 or op in (4, 5, 0x14, 0x15, 0x28, 0x29, 0x2B, 0x39)))
        if reads and not written:
            return False
        if (op == 0 and rd == r and w) or (op not in (0, 1, 2, 3, 4, 5, 6, 7, 0x14, 0x15, 0x16, 0x17, 0x28, 0x29,
                                                      0x2B, 0x39) and rt == r):
            written = True
    return False


def code_ranges(m_lo, m_hi):
    return [(m_lo, m_hi), (P.H_PIC2, P.H_PIC + 20), (P.NAMEH, P.OXT_SPARE_HI), (P.OQ_BUILD, P.OQ_BUILD + 136)]


def part2(w_old, w_new, w_new36, plant=None):
    """-> list of failures (empty = all equal)"""
    fails = []
    rnd = random.Random(33)
    mems = {}
    for ov in ('OVL_MENU_APP', 'OVL_BATTLE_APP'):
        mo, mn = memory(w_old, ov), memory(w_new, ov)
        mc = memory(w_new36, ov)
        if plant:
            plant(mn)
            plant(mc)
        put_copies(mc, w_new36.otab)
        mx = memory(w_old, ov)                      # old code, tables 64 rows long in place (reference)
        mems[ov] = (mo, mn, mc, mx)
    for spec in site_specs():
        label, ov, start, stop, owner_in, allow, slots = spec[:7]
        rd = spec[7] if len(spec) > 7 else None
        mo, mn, mc, mx0 = mems[ov]
        mx = mx0.clone()
        put_copies(mx, w_new36.otab, extend_at_default=True, only=slots)
        rngs = code_ranges(start, stop)
        for ow in (list(range(0, 64)) + [64, 200, 255]) if not rd else [0, 1, 2]:
            regs = regs_random(rnd, owner_in(ow))
            co, lo = run_span(mo.clone(), start, stop, regs, rngs)
            cn, ln = run_span(mn.clone(), start, stop, regs, rngs)
            d = diff_regs(co, cn, allow)
            if d or lo != ln:
                fails.append('%s owner %d (slot default): regs %s calls %s / %s' % (label, ow, d, lo, ln))
                break
            if ow >= 64:
                continue
            cx, lx = run_span(mx.clone(), start, stop, regs, rngs)
            cc, lc = run_span(mc.clone(), start, stop, regs, rngs)
            if rd:                                  # vanilla-table reference: rD = the copy, nothing else changes
                want = mc.u32(P.slot_va(slots[0]))
                d = diff_regs(cx, cc, {rd} | allow)
                if d or cc[rd] != want or lx != lc:
                    fails.append('%s (copy): regs %s rD %08x want %08x' % (label, d, cc[rd], want))
                    break
                continue
            d = diff_regs(cx, cc, allow)
            if d or lx != lc:
                fails.append('%s owner %d (module copy): regs %s calls %s / %s' % (label, ow, d, lx, lc))
                break
    fails += part2_functions(w_old, w_new, w_new36, plant)
    return fails


def part2_functions(w_old, w_new, w_new36, plant=None):
    fails = []
    M = 'OVL_MENU_APP'
    mo, mn, mc = memory(w_old, M), memory(w_new, M), memory(w_new36, M)
    if plant:
        plant(mn)
        plant(mc)
    put_copies(mc, w_new36.otab)
    rng = [(P.NAME_FN, P.NAME_FN + 0x2C), (P.NAMEH, P.OXT_SPARE_HI)]
    t7 = P.otab_decode(w_new36.otab)[P.SLOT['T7']]['data']
    for ow in list(range(0, 70)) + [127, 200, 255, 0x1000]:
        _, lo, vo = run_fn(mo.clone(), P.NAME_FN, {'a0': ow, 'sp': SP}, rng)
        _, ln, vn = run_fn(mn.clone(), P.NAME_FN, {'a0': ow, 'sp': SP}, rng)
        if vo != vn:
            fails.append('name function owner %d (slot default): %x vs %x' % (ow, vo, vn))
            break
        _, _, vc = run_fn(mc.clone(), P.NAME_FN, {'a0': ow, 'sp': SP}, rng)
        o = ow if ow < 64 else 0
        want = struct.unpack_from('<H', t7, 4 * o)[0] if o >= 33 else mc.u32(0x089CC020 + 4 * o)
        if vc != want:
            fails.append('name function owner %d (module copy): %x want %x' % (ow, vc, want))
            break
    # Museum viewer FUN_08A3200C: a0 = object (+0x44 = Museum record)
    rng = [(0x08A3200C, 0x08A32028)]
    view = P.otab_decode(w_new36.otab)[P.SLOT['VIEW']]['data']
    for rec in range(0, 64):
        regs = {'a0': 0x09800000, 'sp': SP}
        for m in (mo, mn, mc):
            m.w32(0x09800044, rec)
        _, _, vo = run_fn(mo, 0x08A3200C, regs, rng)
        _, _, vn = run_fn(mn, 0x08A3200C, regs, rng)
        _, _, vc = run_fn(mc, 0x08A3200C, regs, rng)
        if vo != vn or vc != (struct.unpack_from('<h', view, 2 * rec)[0] & 0xFFFFFFFF):
            fails.append('Museum viewer record %d: old %x new %x copy %x' % (rec, vo, vn, vc))
            break
    # OQ_BUILD (scene vtable): the clean builder and the handle calls are game calls (logged)
    rng = [(P.OQ_BUILD, P.OQ_BUILD + 4 * P.OQ_BUILD_WORDS)]
    _, lo, _ = run_fn(mo.clone(), P.OQ_BUILD, {'a0': 0x09810000, 'sp': SP}, rng)
    m2 = mn.clone()
    _, ln, _ = run_fn(m2, P.OQ_BUILD, {'a0': 0x09810000, 'sp': SP}, rng)
    face = lambda m, base: [m.u32(base + 4 * o) for o in range(64)]   # noqa: E731
    m1 = mo.clone()
    run_fn(m1, P.OQ_BUILD, {'a0': 0x09810000, 'sp': SP}, rng)
    if lo != ln or face(m1, 0x08A54638)[:36] != face(m2, 0x08A54638)[:36]:
        fails.append('OQ_BUILD (slot default): calls %s / %s' % (lo, ln))
    m3 = mc.clone()
    _, lc, _ = run_fn(m3, P.OQ_BUILD, {'a0': 0x09810000, 'sp': SP}, rng)
    pairs = struct.unpack('<32I', P.otab_decode(w_new36.otab)[P.SLOT['OQPAIR']]['data'])
    want_calls = [lc[0][0]]
    fb = m3.u32(P.slot_va('T14F'))
    exp, k = [], 0
    for i, pr in enumerate(pairs):
        if pr == 0:
            break
        if pr != 0xFFFFFFFF:
            exp.append((33 + i, pr))
    got = [(t, a2, a3) for t, a0, a1, a2, a3 in lc if t == 0x088d0700]
    if got != [(0x088d0700, pr & 0xFFFF, pr >> 16) for _, pr in exp] or \
            any(m3.u32(fb + 4 * o) == 0 for o, _ in exp):
        fails.append('OQ_BUILD (module copy): %s vs %s' % (got, exp))
    del want_calls
    return fails


def part2_saves(plant_src=None):
    """PKG_REC / GET_RECORD and OQ has-record: engine 2.7.0 (P2.5 arrays, bound 36) vs 2.8.0 (REC_MARK64 /
    REC_FLAGS64, bound 64) on the run_p25_test fake saves; owners 36..63 with a mark get their record set up"""
    import run_p25_test as T25
    import p25_saves as S25
    fails = []
    sora, tf = src('sora'), src('testfighter')
    pkgs = [sora, tf]
    cap, mark, flags, _ = S25.record_data(pkgs)
    m64, f64 = P.rec64(pkgs)
    lookup = asm(__import__('spot33_save').LOOKUP.strip().split('\n'), S25.LOOKUP_VA)
    ow = {'lookup': lookup}
    side_old = T25.side_new(ow, pkgs)
    psrc = S25.pkg_rec(P.NOWN, P.REC_MARK64, P.REC_FLAGS64)
    if plant_src:
        psrc = plant_src(psrc)
    code = asm(S25.lines(psrc), S25.PKG_REC)
    blk = S25.block_bytes(cap, mark, flags)[:S25.PKG_REC - S25.P25_LO] + struct.pack('<%dI' % len(code), *code)
    side_new = ([(S25.GET_VA, asm(S25.lines(S25.get_record()), S25.GET_VA)), (S25.LOOKUP_VA, lookup),
                 (S25.P25_LO, blk), (P.REC_MARK64, m64), (P.REC_FLAGS64, f64)], cap)
    states = [{}, {24: 'rec_marked', 23: 'rec_unmarked'}, {24: 'card', 23: 'rec_lvl0'}, {24: 'rec_oldmark', 22: 'zero'}]
    for count in (20, 23, 24, 25):
        for st in states:
            mem = T25.make_save(count, st, locked=(3, 22))
            for owner in list(range(-3, 64)) + [200]:
                a = T25.run_get(side_old, mem, owner)
                b = T25.run_get(side_new, mem, owner)
                if a != b:
                    fails.append('GET_RECORD owner %d count %d %s: 2.7.0 %s / 2.8.0 %s' % (owner, count, st, a[:2], b[:2]))
                    break
    oq_old = asm(S25.lines(S25.oq_has_record()), S25.OQ_VA)
    oq_new = asm(S25.lines(S25.oq_has_record(P.REC_MARK64)), S25.OQ_VA)
    mem = T25.make_save(24, {})
    mem.wbulk(S25.REC_MARK, bytes(mark))
    mem.wbulk(P.REC_MARK64, m64)
    for owner in range(-3, 70):
        if T25.run_oq(oq_old, mem, owner) != T25.run_oq(oq_new, mem, owner):
            fails.append('OQ has-record owner %d differs' % owner)
            break
    # an owner >= 36 with a mark: 2.8.0 sets its record up (slot 57 - owner), 2.7.0 could not reach it
    m40 = bytearray(m64)
    m40[40] = 7
    blk40 = [(S25.GET_VA, side_new[0][0][1]), (S25.LOOKUP_VA, lookup), (S25.P25_LO, blk), (P.REC_MARK64, bytes(m40)),
             (P.REC_FLAGS64, f64)]
    mem = T25.make_save(17, {})
    rets, calls, _ = T25.run_get((blk40, 17), mem, 40)
    want = T25.SAVE + S25.CARD_LIST + (57 - 40) * S25.CARD_SIZE + S25.REC_OFF
    if rets[0] != want or not any(c[0] == S25.F_RESET for c in calls):
        fails.append('owner 40 with a mark: record %08x (want %08x), calls %s' % (rets[0], want, calls[:3]))
    return fails



def part2_saves_r2(plant_src=None):
    """P3.8 (engine 2.8.5): PKG_REC for the packed save. (1) the Sora + test-fighter roster: 2.8.5 = 2.8.4 for every
    owner and fake save (caps 23 / 24: the keep rule change never fires); (2) records of owners 35 / 36 / 40: the record
    at registry.r2_rec(owner), set up through RESET2 (the 548-B statistics block zeroed, then the game's reset), the
    cap = r2_card of the highest owner, every slot below 23 in [cap, count) re-received (never kept as a record)"""
    if not P.LAYOUTS[P.LAYOUT].get('save_v2'):
        return []
    import run_p25_test as T25
    import p25_saves as S25
    fails = []
    lookup = asm(__import__('spot33_save').LOOKUP.strip().split('\n'), S25.LOOKUP_VA)
    cw, r2a, rsa = P.save_cave()
    get = asm(S25.lines(S25.get_record()), S25.GET_VA)

    def side(pkgs, extra_mark=None, r2=True, plant=None):
        cap, mark, flags, _ = S25.record_data([p for p in pkgs if p['row']['owner'] <= 34])
        m64, f64 = P.rec64(pkgs)
        if extra_mark:
            m64 = bytearray(m64)
            for o, v in extra_mark.items():
                m64[o] = v
            m64 = bytes(m64)
        if r2:
            cap = min(registry.r2_card(p['row']['owner']) for p in pkgs if 'RECORD_SLOT' in p['row']['features'])
            if extra_mark:
                cap = min([cap] + [registry.r2_card(o) for o in extra_mark])
        psrc = S25.pkg_rec(P.NOWN, P.REC_MARK64, P.REC_FLAGS64, (r2a, rsa) if r2 else None)
        if plant:
            psrc = plant(psrc)
        code = asm(S25.lines(psrc), S25.PKG_REC)
        blk = S25.block_bytes(cap, mark, flags)[:8]
        blk = blk + bytes(S25.PKG_REC - S25.P25_LO - 8) + struct.pack('<%dI' % len(code), *code)
        sd = [(S25.GET_VA, get), (S25.LOOKUP_VA, lookup), (S25.P25_LO, blk), (P.REC_MARK64, m64),
              (P.REC_FLAGS64, f64)]
        if r2:                                  # + ST_VAN / ST_TR / directory entry SAVEFN (RESET2 calls STATS kind 2:
            sd.append((P.SAVE_CAVE, cw))        # without the module a no-op)
            sd += [(P.ST_VAN, asm(P.st_van(), P.ST_VAN)), (P.ST_TR, asm(P.st_tr(), P.ST_TR)),
                   (P.SLOT0 + 4 * P.SAVEFN, [P.ST_VAN])]
        return (sd, cap)
    sora, tf = src('sora'), src('testfighter')
    states = [{}, {24: 'rec_marked', 23: 'rec_unmarked'}, {24: 'card', 23: 'rec_lvl0'}, {24: 'rec_oldmark', 22: 'zero'}]
    a_side, b_side = side([sora, tf], r2=False), side([sora, tf], plant=plant_src)
    for count in (20, 23, 24, 25):
        for st in states:
            mem = T25.make_save(count, st, locked=(3, 22))
            for owner in list(range(-3, 64)) + [200]:
                if T25.run_get(a_side, mem, owner) != T25.run_get(b_side, mem, owner):
                    fails.append('roster sora + tf, owner %d count %d %s: 2.8.4 / 2.8.5 differ' % (owner, count, st))
                    break
    t35, t36 = src('test35'), src('test36')
    for owner, extra in ((35, None), (36, None), (40, {40: 9})):
        sd = side([sora, tf, t35, t36], extra, plant=plant_src)
        for count in (25, 22):
            mem = T25.make_save(count, {22: 'rec_marked', 24: 'rec_marked'}, locked=(3,))
            st0 = T25.SAVE + registry.r2_stats(owner)
            mem.wbulk(st0, b'\xEE' * registry.R2_STATS)
            rets, calls, snaps = T25.run_get(sd, mem, owner)
            want = T25.SAVE + registry.r2_rec(owner)
            resets = [c for c in calls if c[0] == S25.F_RESET]
            recv = [c for c in calls if c[0] == S25.F_RECEIVE]
            so = registry.r2_stats(owner) - S25.CARD_LIST          # snaps = the card list + count (+ 8 B)
            stats_zero = snaps[0][so:so + registry.R2_STATS] == bytes(registry.R2_STATS)
            cap = sd[1]
            if rets[0] != want or rets[1] != want or len(resets) != 1 or resets[0][1:3] != (want, owner) or not stats_zero:
                fails.append('owner %d count %d: record %08x / %08x want %08x, resets %s, stats zeroed %s' % (
                    owner, count, rets[0], rets[1], want, resets, stats_zero))
            if count > cap:
                got = sorted({(c[2] - (T25.SAVE + S25.CARD_LIST)) // S25.CARD_SIZE for c in recv})
                want_r = [i for i in range(cap, min(count, 25)) if i != 24]   # 24 = Sora's marked record (kept)
                if got != want_r:
                    fails.append('owner %d count %d cap %d: re-received slots %s, want %s' % (owner, count, cap, got, want_r))
    return fails

# ------------------------------------------------------------------ P3.8: the statistics sites (engine 2.8.5)
SV = 0x09300000                          # fake save base (*0x089D712C)
ST_ = SV + 0x10CEC                       # stats header (ST)
S3_ = SV + 0x3B7A4                       # S3 words / blocks base
MODEL, SCR, VIEW = 0x0A100000, 0x0A200000, 0x0A300000   # module stand-in (not code), its scratch block / Records view
PAIR, FTR = 0x09400000, 0x09401000       # battle: fighter pair, fighters
CTX, KP = 0x09402000, 0x09403000         # course result: mode context, k record
ENT = 0x09404000                         # Records list entry (0x10C B)
STAT_MARKS = {35: 1, 36: 1, 40: 3, 61: 2}   # owners with a package record in the model (REC_MARK64)


def stat_model(log):
    """p38_stats in Python (the module's rules; host C part 5 checks the C against the same rules)"""
    def fn(cpu):
        o, base, k, kind = E.s32(cpu['a0']), cpu['a1'], E.s32(cpu['a2']), cpu['a3']
        log.append(('stats', o, base, k, kind))
        van = (base + o * (kind & 0xFFFF) + k * (kind >> 16)) & 0xFFFFFFFF
        if kind in (P.K_TOT, P.K_INIT) or o < 35 or kind not in (P.K_S1, P.K_S2, P.K_S3W, P.K_S3B, P.K_REC3):
            return van
        if kind not in (P.K_S3W, P.K_S3B):
            k = 0                               # (k only indexes the S3 areas)
        b = SV + registry.r2_stats(o) if STAT_MARKS.get(o) and o <= 61 and 0 <= k <= 2 else SCR
        k = k if 0 <= k <= 2 else 0
        if kind == P.K_REC3:
            for i in range(3):
                cpu.m.w32(VIEW + 0x8C * i, cpu.m.u32(b + 248 + 4 * i))
            return VIEW
        return b + {P.K_S1: 0, P.K_S2: 200, P.K_S3W: 248 + 4 * k, P.K_S3B: 260 + 96 * k}[kind]
    return fn


GAME_MODELS = {0x088B2B8C: lambda cpu: min((cpu.m.u32(cpu['a0']) + cpu.m.u32(cpu['a0'] + 4)) & 0xFFFFFFFF, 999999999)}


def run_x(m, start, stop, regs, ranges, model=None, max_steps=20000):
    """run from start until pc == stop (stop None: a function, ra = SENTINEL); game calls logged with a0-a3 (and
    answered with a counter), a jump to MODEL answered by the model -> (cpu, call log)"""
    calls = []

    def hook(target, cpu, kind):
        if target == MODEL and model:
            return model(cpu)
        calls.append((target, cpu['a0'], cpu['a1'], cpu['a2'], cpu['a3']))
        if target in GAME_MODELS:
            return GAME_MODELS[target](cpu)
        return (0x5000 + len(calls)) & 0xFFFF
    cpu = E.CPU(m, ranges, hook)
    for k, v in regs.items():
        cpu[k] = v
    if stop is None:
        cpu['ra'] = E.SENTINEL
    pc, steps = start, 0
    while pc != stop:
        steps += 1
        if steps > max_steps:
            raise RuntimeError('run 0x%08x: too many steps' % start)
        br = cpu.exec(pc)
        if br is None:
            pc += 4
            continue
        target, link, via_ra = br[:3]
        if target is None and len(br) > 3:
            pc += 8
            continue
        if link is not None and target is not None:
            cpu.r[link] = pc + 8
        if cpu.exec(pc + 4) is not None:
            raise RuntimeError('branch in a delay slot at 0x%08x' % (pc + 4))
        if target is None:
            pc += 8
        elif target == E.SENTINEL:
            break
        elif cpu.is_code(target) or target == stop:
            pc = target
        elif link is not None:
            cpu.r[2] = hook(target, cpu, 'call') & 0xFFFFFFFF
            pc += 8
        else:
            cpu.r[2] = hook(target, cpu, 'tail') & 0xFFFFFFFF
            pc = cpu.r[31]
            if pc == E.SENTINEL:
                break
    return cpu, calls


def stat_mem(world, ov, model):
    m = memory(world, ov)
    m.w32(0x089D712C, SV)
    if model:
        m.w32(P.SLOT0 + 4 * P.SAVEFN, MODEL)
    rnd = random.Random(38)
    m.wbulk(SV + 0x10000, bytes(rnd.getrandbits(8) for _ in range(0x2E000)))     # stats + the packed blocks
    return m


def stat_ranges(lo, hi):
    return [(lo, hi), (P.ST_VAN, P.ST_VAN + 36), (P.ST_TR, P.ST_TR + 16), (P.SAVE_CAVE, P.SAVE_CAVE + 4 * 61)]


CALLER_SAVED = {'at', 'v0', 'v1', 'a0', 'a1', 'a2', 'a3', 't0', 't1', 't2', 't3', 't4', 't5', 't6', 't7', 't8', 't9'}


def in_place(m, o, b):
    """the reference memory: the 548-B block at b (owner o's packed statistics) copied to where the vanilla formulas
    put row o"""
    m.wbulk(ST_ + 0x4C + 200 * o, m.read(b, 200))
    m.wbulk(ST_ + 0x1C6C + 0x30 * o, m.read(b + 200, 48))
    for i in range(3):
        m.w32(S3_ + 0x8C * i + 4 * o, m.u32(b + 248 + 4 * i))
        m.wbulk(S3_ + 0x1A8 + 0xD20 * i + 0x60 * o, m.read(b + 260 + 96 * i, 96))


def part2_stats(w_old, w_new, plant=None):
    """P3.8 (engine 2.8.5): every statistics site + R2PTR / RESET2. (1) directory entry SAVEFN = ST_VAN (no module):
    the new words give exactly the old result for owners -3..63, 200 (every game call with its arguments, the memory
    the site writes, callee-saved registers); (2) entry = the module (Python model): owners < 35 the same; owners
    35..61 with a record reach their packed block (r2_stats + the area offset), others the scratch block; the Records
    reader on a packed owner = the old reader on that owner's packed rows copied in place"""
    if not P.LAYOUTS[P.LAYOUT].get('save_v2'):
        return []
    fails = []
    B, M, E_ = 'OVL_BATTLE_APP', 'OVL_MENU_APP', 'EBOOT'
    owners = list(range(-3, 64)) + [200]
    mems = {}
    for ov in (B, M):
        mo, mn, mm = stat_mem(w_old, ov, False), stat_mem(w_new, ov, False), stat_mem(w_new, ov, True)
        if plant:
            plant(mn)
            plant(mm)
        mems[ov] = (mo, mn, mm)

    def three(ov, start, stop, regs, rng, setup, out, label, eff=lambda o: o, reference=True):
        mo, mn, mm = mems[ov]
        for o in owners:
            res = []
            for m0, model in ((mo, False), (mn, False), (mm, True)):
                m = m0.clone()
                setup(m, o)
                cpu, calls = run_x(m, start, stop, dict(regs), rng, stat_model([]) if model else None)
                res.append((cpu, calls, out(m, cpu, calls, o)))
            (co, lo, xo), (cn, ln, xn), (cm, lm, xm) = res
            d = [n for n in E.REGS if n not in CALLER_SAVED and n not in ('ra', 'zero') and co[n] != cn[n]]
            if d or xo != xn:                   # (out = what the site makes: the calls' used arguments, memory)
                fails.append('%s owner %d (no module): regs %s calls %s / %s out %s / %s' % (label, o, d, lo[:2], ln[:2],
                                                                                       str(xo)[:80], str(xn)[:80]))
                return
            e = eff(o)
            if e < 35:
                if xm != xo:
                    fails.append('%s owner %d (module): out %s / %s' % (label, o, str(xm)[:80], str(xo)[:80]))
                    return
            elif reference:                     # the old code on the packed (or scratch) rows copied in place
                m = mo.clone()
                setup(m, o)
                in_place(m, e, SV + registry.r2_stats(e) if STAT_MARKS.get(e) and e <= 61 else SCR)
                cpu, calls = run_x(m, start, stop, dict(regs), rng)
                xr = out(m, cpu, calls, o)
                if xm != xr:
                    fails.append('%s owner %d (module, %s): out %s / reference %s' % (
                        label, o, 'packed' if STAT_MARKS.get(e) else 'scratch', str(xm)[:120], str(xr)[:120]))
                    return
    rnd = random.Random(385)
    regs = regs_random(rnd, {})
    # 1 / 2: battle result rows (FUN_08ADCFA0): the row argument of FUN_08ADD3EC / FUN_08ADD1F0

    def bsetup(m, o):
        m.w32(PAIR, FTR)
        m.w32(PAIR + 4, PAIR + 8)
        m.w32(PAIR + 8, FTR + 0x800)
        m.w32(FTR + 0x5A4, FTR + 0x700)
        m.w32(FTR + 0x800 + 0x5A4, FTR + 0x710)
        m.w32(FTR + 0x700, o & 0xFF)
        m.w32(FTR + 0x710, o & 0xFF)

    def bout(want):
        def f(m, cpu, calls, o):
            c = [x for x in calls if x[0] == want]
            if not c:
                return 'no call'
            row = c[0][2]
            u = 0xFF & o
            if row == SCR or (u >= 35 and STAT_MARKS.get(u) and u <= 61 and
                              row == SV + registry.r2_stats(u) + (200 if want == 0x08ADD1F0 else 0)):
                return ('packed-or-scratch', u if row != SCR else -1, c[0][1], c[0][3])
            return c
        return f
    br = dict(regs, s1=PAIR, s3=ST_)
    three(B, 0x08ADCFE4, 0x08ADD020, br, stat_ranges(0x08ADCFA0, 0x08ADD0B4), bsetup, bout(0x08ADD3EC),
          'battle S1 row', eff=lambda o: o & 0xFF, reference=False)
    three(B, 0x08ADD020, 0x08ADD058, br, stat_ranges(0x08ADCFA0, 0x08ADD0B4), bsetup, bout(0x08ADD1F0),
          'battle S2 row', eff=lambda o: o & 0xFF, reference=False)
    # the model answers for packed / unknown owners: check the S1 / S2 rows directly
    for o in (35, 36, 40, 61, 37, 50, 62, 63, 200):
        for start, stop, want, off in ((0x08ADCFE4, 0x08ADD020, 0x08ADD3EC, 0), (0x08ADD020, 0x08ADD058, 0x08ADD1F0, 200)):
            m = mems[B][2].clone()
            bsetup(m, o)
            cpu, calls = run_x(m, start, stop, dict(br), stat_ranges(0x08ADCFA0, 0x08ADD0B4), stat_model([]))
            c = [x for x in calls if x[0] == want]
            exp = SV + registry.r2_stats(o) + off if STAT_MARKS.get(o) and o <= 61 else SCR + off
            if not c or c[0][2] != exp or c[0][3] != br['s2'] or c[0][4] != PAIR:
                fails.append('battle row owner %d -> %s, want row %08x a2 %08x a3 %08x' % (o, c[:1], exp, br['s2'], PAIR))
    # 3: totals re-sum: every game call the same; with the module one STATS(kind 1, base = totals) after the rows
    mo, mn, mm = memory(w_old, E_), memory(w_new, E_), memory(w_new, E_)
    for m in (mo, mn, mm):
        m.w32(0x089D712C, SV)
    mm.w32(P.SLOT0 + 4 * P.SAVEFN, MODEL)
    if plant:
        plant(mn)
        plant(mm)
    rt = stat_ranges(P.TOTALS, P.TOTALS + 104)
    _, lo = run_x(mo.clone(), P.TOTALS, None, dict(regs, a0=ST_ + 0x4C), rt)
    _, ln = run_x(mn.clone(), P.TOTALS, None, dict(regs, a0=ST_ + 0x4C), rt)
    log = []
    _, lm = run_x(mm.clone(), P.TOTALS, None, dict(regs, a0=ST_ + 0x4C), rt, stat_model(log))
    if lo != ln or lm != lo or len(lo) != 71 or [(x[2], x[4]) for x in log] != [(ST_ + 0x4C + 7000, P.K_TOT)]:
        fails.append('totals: calls %d / %d / %d, model %s' % (len(lo), len(ln), len(lm), log))
    # 4 / 5: S3 block accessors (owner a2 / a3): the block argument of FUN_08902A5C / FUN_08902B38
    for fn, tgt, argf in ((P.S3_W, 0x08902A5C, lambda o, k: dict(a0=S3_, a1=k, a2=o & 0xFFFFFFFF, a3=0x09405000)),
                          (P.S3_R, 0x08902B38, lambda o, k: dict(a0=S3_, a1=0x09405000, a2=k, a3=o & 0xFFFFFFFF))):
        rr = stat_ranges(fn, fn + 64)
        for o in owners:
            for k in (0, 1, 2):
                outs = []
                for m0, model in ((mo, False), (mn, False), (mm, True)):
                    _, c = run_x(m0.clone(), fn, None, dict(regs, **argf(o, k)), rr, stat_model([]) if model else None)
                    outs.append([x[:3] for x in c])
                van = [(tgt, (S3_ + 0x1A8 + 0xD20 * k + 0x60 * o) & 0xFFFFFFFF, 0x09405000)]
                exp = van if o < 35 else [(tgt, SV + registry.r2_stats(o) + 260 + 96 * k if STAT_MARKS.get(o)
                                                     and o <= 61 else SCR + 260 + 96 * k, 0x09405000)]
                if outs[0] != van or outs[1] != van or outs[2] != exp:
                    fails.append('S3 %s owner %d k %d: %s / %s / %s want %s' % (hex(fn), o, k, outs[0], outs[1],
                                                                               outs[2], exp))
                    break
    # 6: course result best value (FUN_089E98B0): the S3 word and the flags on the stack

    def csetup(k, val):
        def f(m, o):
            m.w32(KP, KP + 0x100)
            m.w32(KP + 0x100 + 8, (k & 0xFF) << 24)        # lb 11(...) = k
            m.w32(CTX + 12, o & 0xFFFFFFFF)
            m.w32(CTX + 24, val)
            if 0 <= k <= 2:
                m.w32((S3_ + 0x8C * k + 4 * o) & 0xFFFFFFFF, 0x5555)
                m.w32(SCR + 248 + 4 * k, 0x5555)
                if STAT_MARKS.get(o) and 35 <= o <= 61:
                    m.w32(SV + registry.r2_stats(o) + 248 + 4 * k, 0x5555)
        return f

    def cout(m, cpu, calls, o):
        return (m.u32(cpu['s0']), m.u32(SP + 4), m.u32(SP + 8), cpu.lo)
    for k in (0, 1, 2, -1):
        for val in (123, 0x7000):
            three(M, 0x089E9958, 0x089E9A00, dict(regs, s0=KP, s4=CTX, s5=0xFFFFFFFF, sp=SP), stat_ranges(0x089E98B0,
                  0x089E9C00), csetup(k, val), cout, 'course result k %d' % k)
    # 7: Records reader (FUN_08A3F518): the list entry it fills (+0x04..+0x10C) and its game calls

    def rsetup(m, o):
        m.wbulk(ENT, bytes(0x10C))
        m.w32(ENT, o & 0xFFFFFFFF)

    def rout(m, cpu, calls, o):                 # (FUN_088B2B8C = its model: the values it reads are in the entry)
        return (m.read(ENT, 0x10C), [c[:3] if c[0] == 0x088CB164 else c[:1] for c in calls])
    three(M, 0x08A3F518, None, dict(regs, a0=0x09406000, a1=ENT, sp=SP), stat_ranges(0x08A3F518, 0x08A3F80C), rsetup,
          rout, 'Records reader')
    # 8: R2PTR = registry for owners 33..61; 9: RESET2
    m = memory(w_new, E_)
    m.w32(0x089D712C, SV)
    m.w32(P.SLOT0 + 4 * P.SAVEFN, MODEL)
    if plant:
        plant(m)
    rr = stat_ranges(P.SAVE_CAVE, P.SAVE_CAVE + 4 * 61)
    _, r2a, rsa = P.save_cave()
    for o in range(33, 62):
        for a1 in (0, 1):
            cpu, _ = run_x(m.clone(), r2a, None, dict(regs, a0=o, a1=a1), rr)
            want = SV + (registry.r2_rec(o) if a1 == 0 or o < 35 else registry.r2_stats(o))
            if cpu['v0'] != want:
                fails.append('R2PTR(%d, %d) = %08x, want %08x' % (o, a1, cpu['v0'], want))
        log = []
        mx = m.clone()
        cpu, calls = run_x(mx, rsa, None, dict(regs, a0=0x09407000, a1=o, sp=SP), rr, stat_model(log))
        st = registry.r2_stats(o)
        zero = o < 35 or mx.read(SV + st, 548) == bytes(548)
        want_log = [] if o < 35 else [('stats', o, log[0][2] if log else 0, log[0][3] if log else 0, P.K_INIT)]
        if calls != [(P.F_RESET_GAME, 0x09407000, o, calls[0][3] if calls else 0, calls[0][4] if calls else 0)] or \
                log != want_log or not zero or cpu['sp'] != SP:
            fails.append('RESET2 owner %d: calls %s model %s zeroed %s sp %08x' % (o, calls, log, zero, cpu['sp']))
    return fails


STAT_PLANTS = [  # (name, function patching the 2.8.5 memory)
    ('battle S1 kind = S2 stride', lambda m: m.w32(P.B_S1 + 8, asm(['ori a3,zero,0x30'], 0)[0])),
    ('S3 read takes k as owner', lambda m: m.w32(P.S3_R + 16, asm(['or a0,a2,zero'], 0)[0])),
    ('ST_VAN k stride from bits 8..', lambda m: m.w32(P.ST_VAN + 8, asm(['srl t1,a3,8'], 0)[0])),
    ('Records k = 1 load left on a1', lambda m: m.w32(P.REC_S3 + 0x34, asm(['lw a1,140(a1)'], 0)[0])),
    ('RESET2 start values call dropped', lambda m: m.w32(P.save_cave()[2] + 4 * 15, 0)),
    ('totals without the package rows', lambda m: m.w32(P.TOTALS + 4 * 17, 0)),
]


# ------------------------------------------------------------------ P3.4: the unlock-list walker
WALKER = (0x088D5AC8, 0x088D5CE8)
FLAGS_AT = 0x09700000                   # the save flag array (DAT_089d726c points here)
BUF = 0x09710000                        # the caller's 35-entry list buffer (+ a guard area after it)


def part2_walker(w_old, w_new, w_new36, plant=None):
    """FUN_088D5AC8 (the "who can be picked" list builder) with its real helpers (FUN_088D5E0C / FUN_088D60E4, the E6
    gate, REG_ROW): 2.7.0 words vs 2.8.0 words on the same save flags (identical lists, slots at the defaults), and the
    2.8.0 words on the 64-owner copy with owners 35 / 36 in the table: never more than N entries (the optional extra
    entry included), the first rows in table order, nothing written past the caller's buffer"""
    fails = []
    if 'UNLOCK' not in P.SLOT:
        return fails
    rnd = random.Random(34)
    rng = [WALKER, (0x088D5CE8, 0x088D6254), (0x089D1FB4, 0x089D2034), (0x089A8B60, 0x089A8B90)]
    owners = [p['row']['owner'] for p in w_new36.roster]
    mems = []
    for w, copies in ((w_old, False), (w_new, False), (w_new36, True)):
        m = memory(w, 'OVL_MENU_APP')
        if plant and w is not w_old:
            plant(m)
        if copies:
            put_copies(m, w.otab)
        m.w32(0x089D726C, FLAGS_AT)                 # flag array pointer
        m.w32(0x089D8140, 0x09720000)               # link-play state object (+0x1c bit 0 clear = local lists)
        dense = 0x09730000                          # registry rows (REG_ROW): owner byte at +0, owners 33..36
        for o in owners:
            m.wbulk(dense + 64 * (o - 33), bytes([o, 1]))
        m.w32(0x089A8B3C, dense)
        m.w32(0x089A8B40, max(owners) - 32)
        mems.append(m)
    mo, mn, mc = mems
    mx = memory(w_old, 'OVL_MENU_APP')              # reference: the 2.7.0 words on the long table written in place
    for m in (mx,):
        m.w32(0x089D726C, FLAGS_AT)
        m.w32(0x089D8140, 0x09720000)
        dense = 0x09730000
        for o in owners:
            m.wbulk(dense + 64 * (o - 33), bytes([o, 1]))
        m.w32(0x089A8B3C, dense)
        m.w32(0x089A8B40, max(owners) - 32)
    put_copies(mx, w_new36.otab, extend_at_default=True, only=['UNLOCK'])

    class G(Calls):
        def __init__(self, extra):
            super().__init__()
            self.extra = extra

        def hook(self, target, cpu, kind):
            if target == 0x0885C304:
                return self.extra
            return super().hook(target, cpu, kind)

    def run(m, flags, p3, p4, extra):
        mm = m.clone()
        mm.wbulk(FLAGS_AT, flags)
        mm.wbulk(BUF, b'\xA5' * (8 * 40))
        g = G(extra)
        cpu = E.CPU(mm, rng, g.hook)
        cpu['sp'] = SP
        cpu['a0'], cpu['a1'], cpu['a2'], cpu['a3'] = BUF, 35, p3, p4
        n = cpu.call(WALKER[0])
        return n, mm.read(BUF, 8 * 40), g.log
    counts = []
    for case in range(120):
        flags = bytes(rnd.getrandbits(8) if case % 3 else 0xFF for _ in range(1024))
        p3, p4, extra = rnd.randint(0, 1), rnd.randint(0, 1), rnd.randint(0, 1)
        a = run(mo, flags, p3, p4, extra)
        b = run(mn, flags, p3, p4, extra)
        if a[:2] != b[:2]:
            fails.append('walker case %d (slot default): 2.7.0 %d entries, 2.8.0 %d' % (case, a[0], b[0]))
            break
        c = run(mc, flags, p3, p4, extra)
        x = run(mx, flags, p3, p4, extra)
        n, buf = c[0], c[1]
        counts.append(n)
        if c[:2] != x[:2] or n > 35 or buf[8 * 35:] != b'\xA5' * (8 * 5):
            fails.append('walker case %d (64-owner copy): %d entries (2.7.0 words on the long table: %d)' % (
                case, n, x[0]))
            break
    if not fails and max(counts) < 34:
        fails.append('walker: no case reached a full list (max %d entries)' % max(counts))
    return fails


    return fails


def part2_chrp(w_old, w_new, plant=None):
    """FUN_088B70EC (chrp load): 2.7.0 words vs 2.8.1 words. Slot at its default: a 34-row chunk loads exactly as
    before; a 36-row chunk is cut to 34 rows (count and size) and nothing past the static buffer is written. Slot on a
    module buffer: the whole chunk lands there and the chrp object points at it."""
    fails = []
    if 'CHRP' not in P.SLOT:
        return fails
    obj = 0x09740000
    rng = [(P.CHRP_LOADER, P.CHRP_LOADER + 4 * 27), (P.CHRP_DST, P.CHRP_DST + 4 * 13), (0x088B706C, 0x088B7080)]

    class Mc(Calls):
        def hook(self, target, cpu, kind):
            if target == 0x08935524:                # memcpy(dst, src, n)
                cpu.m.wbulk(cpu['a0'], cpu.m.read(cpu['a1'], cpu['a2']))
            return super().hook(target, cpu, kind)

    def run(w, rows, slot_val=None, plant_=None):
        m = memory(w, 'OVL_MENU_APP')
        if plant_:
            plant_(m)
        m.w32(0x089D7368, obj)
        m.w32(obj, 0)
        chunk = struct.pack('<II', 0x70726863, rows) + b''.join(bytes([o]) + bytes(143) for o in range(1, rows + 1))
        m.wbulk(0x09750000, chunk)
        m.wbulk(P.CHRP_STATIC, b'\xA5' * 0x1400)
        if slot_val:
            m.w32(P.slot_va('CHRP'), slot_val)
            m.wbulk(slot_val, bytes(0x2400))
        g = Mc()
        cpu = E.CPU(m, rng, g.hook)
        cpu['sp'], cpu['a0'], cpu['a1'] = SP, 0x09750000, len(chunk)
        cpu.call(P.CHRP_LOADER)
        return m, g.log
    mo, lo = run(w_old, 34)
    mn, ln = run(w_new, 34, plant_=plant)
    if mo.read(P.CHRP_STATIC, 0x1400) != mn.read(P.CHRP_STATIC, 0x1400) or mo.u32(obj) != mn.u32(obj) or lo != ln:
        fails.append('chrp 34 rows (slot default): differs from 2.7.0')
    mn, _ = run(w_new, 36, plant_=plant)
    st = mn.read(P.CHRP_STATIC, 0x1400)
    if mn.u32(P.CHRP_STATIC + 4) != 34 or st[P.CHRP_STATIC_SIZE:] != b'\xA5' * (0x1400 - P.CHRP_STATIC_SIZE) or \
            mn.u32(obj) != P.CHRP_STATIC:
        fails.append('chrp 36 rows (slot default): not cut to 34 rows / written past the static buffer')
    mn, _ = run(w_new, 36, slot_val=0x09A80000, plant_=plant)
    if mn.u32(0x09A80004) != 36 or mn.u8(0x09A80008 + 35 * 144) != 36 or mn.u32(obj) != 0x09A80000 or \
            mn.read(P.CHRP_STATIC, 16) != b'\xA5' * 16:
        fails.append('chrp 36 rows (module buffer): not the whole chunk in the module buffer')
    return fails



def part2_eqpm(w_old, w_new, plant=None):
    """P3.9 (2.8.3): FUN_088BCB2C (eqpm load) 2.7.0 words vs 2.8.3 words, as part2_chrp: 128 rows at the default =
    2.7.0 (buffer + object pointer); 130 rows at the default = cut to 128 rows, nothing past the 16,136-B buffer; on a
    module buffer the whole chunk"""
    fails = []
    if 'EQPM' not in P.SLOT:
        return fails
    obj = 0x09740000
    rng = [(P.EQPM_LOADER, P.EQPM_LOADER + 4 * 26), (0x088BC700, 0x088BC714)]
    size = 8 + 126 * P.EQPM_ROWS

    class Mc(Calls):
        def hook(self, target, cpu, kind):
            if target == 0x08935524:                # memcpy(dst, src, n) -> dst
                cpu.m.wbulk(cpu['a0'], cpu.m.read(cpu['a1'], cpu['a2']))
                super().hook(target, cpu, kind)
                return cpu['a0']
            return super().hook(target, cpu, kind)

    def run(w, rows, slot_val=None, plant_=None):
        m = memory(w, 'OVL_MENU_APP')
        if plant_:
            plant_(m)
        m.w32(0x089D73B0, obj)
        m.w32(obj, 0)
        chunk = struct.pack('<II', 0x6D707165, rows) + b''.join(struct.pack('<H', o) + bytes(124) for o in range(rows))
        m.wbulk(0x09750000, chunk)
        m.wbulk(P.EQPM_STATIC, b'\xA5' * (size + 0x400))
        if slot_val:
            m.w32(P.slot_va('EQPM'), slot_val)
            m.wbulk(slot_val, bytes(20160))
        g = Mc()
        cpu = E.CPU(m, rng, g.hook)
        cpu['sp'], cpu['a0'], cpu['a1'] = SP, 0x09750000, len(chunk)
        cpu.call(P.EQPM_LOADER)
        return m, [x[:3] for x in g.log]
    mo, lo = run(w_old, 128)
    mn, ln = run(w_new, 128, plant_=plant)
    if mo.read(P.EQPM_STATIC, size + 0x400) != mn.read(P.EQPM_STATIC, size + 0x400) or mo.u32(obj) != mn.u32(obj) or \
            lo != ln:
        fails.append('eqpm 128 rows (slot default): differs from 2.7.0 (%s / %s)' % (lo, ln))
    mn, _ = run(w_new, 130, plant_=plant)
    if mn.u32(P.EQPM_STATIC + 4) != 128 or mn.read(P.EQPM_STATIC + size, 0x400) != b'\xA5' * 0x400 or \
            mn.u32(obj) != P.EQPM_STATIC:
        fails.append('eqpm 130 rows (slot default): not cut to 128 rows / written past the static buffer')
    mn, _ = run(w_new, 140, slot_val=0x09A80000, plant_=plant)
    if mn.u32(0x09A80004) != 140 or struct.unpack('<H', mn.read(0x09A80008 + 139 * 126, 2))[0] != 139 or \
            mn.u32(obj) != 0x09A80000 or mn.read(P.EQPM_STATIC, 16) != b'\xA5' * 16:
        fails.append('eqpm 140 rows (module buffer): not the whole chunk in the module buffer')
    return fails


def part2_objentry(w_old, w_new, plant=None):
    """P3.9 (2.8.4): FUN_08847158 (objentry load) 2.7.0 words vs 2.8.4 words: archive path with 1194 rows and disc path
    at the default = 2.7.0; 1200 rows from the archive at the default = cut to 1194 (size + count), nothing past the
    81,200-B buffer; on a module buffer the whole member; entry missing = nothing loaded"""
    fails = []
    if 'OBJENTRY' not in P.SLOT:
        return fails
    obj, ent, src = 0x09740000, 0x09748000, 0x09750000
    rng = [(P.OBJ_LOADER, P.OBJ_LOADER + 4 * P.OBJ_WORDS), (0x08846C24, 0x08846C3C)]
    size = 8 + 68 * P.OBJ_ROWS

    class Mc(Calls):
        def __init__(self, entry_ok):
            super().__init__()
            self.entry_ok = entry_ok

        def hook(self, target, cpu, kind):
            if target == 0x08935524:                # memcpy(dst, src, n) -> dst
                cpu.m.wbulk(cpu['a0'], cpu.m.read(cpu['a1'], cpu['a2']))
                super().hook(target, cpu, kind)
                return cpu['a0']
            if target == 0x08869AB4:                # archive member lookup -> entry (+4 data, +8 size) or 0
                super().hook(target, cpu, kind)
                return ent if self.entry_ok else 0
            if target == 0x08862854:                # disc read (name, dst, size, 1): a fixed pattern
                cpu.m.wbulk(cpu['a1'], bytes([0x5A]) * cpu['a2'])
            return super().hook(target, cpu, kind)

    def run(w, rows, arch=True, slot_val=None, plant_=None, entry_ok=True):
        m = memory(w, 'OVL_MENU_APP')
        if plant_:
            plant_(m)
        m.w32(0x089D4968, obj)
        m.w32(obj, 0)
        m.w32(0x089D496C, 0x08A00000)
        chunk = struct.pack('<II', 0x6F626A65, rows) + b''.join(struct.pack('<h', o) + bytes(66) for o in range(rows))
        m.wbulk(src, chunk)
        m.w32(ent + 4, src)
        m.w32(ent + 8, len(chunk))
        m.wbulk(P.OBJ_STATIC, b'\xA5' * (size + 0x400))
        if slot_val:
            m.w32(P.slot_va('OBJENTRY'), slot_val)
            m.wbulk(slot_val, bytes(108800))
        g = Mc(entry_ok)
        cpu = E.CPU(m, rng, g.hook)
        cpu['sp'], cpu['a0'] = SP, (0x09760000 if arch else 0)
        cpu.call(P.OBJ_LOADER)
        return m, [x[:4] for x in g.log]
    for arch in (True, False):
        mo, lo = run(w_old, 1194, arch)
        mn, ln = run(w_new, 1194, arch, plant_=plant)
        if mo.read(P.OBJ_STATIC, size + 0x400) != mn.read(P.OBJ_STATIC, size + 0x400) or mo.u32(obj) != mn.u32(obj) \
                or lo != ln:
            fails.append('objentry 1194 rows (%s, slot default): differs from 2.7.0 (%s / %s)' % (
                'archive' if arch else 'disc', lo, ln))
    mo, lo = run(w_old, 10, entry_ok=False)
    mn, ln = run(w_new, 10, entry_ok=False, plant_=plant)
    if mn.u32(obj) != 0 or mo.u32(obj) != 0 or lo != ln:
        fails.append('objentry: no member -> not the 2.7.0 result')
    mn, _ = run(w_new, 1200, plant_=plant)
    if mn.read(P.OBJ_STATIC + size, 0x400) != b'\xA5' * 0x400 or mn.u32(P.OBJ_STATIC + 4) != P.OBJ_ROWS or \
            mn.u32(obj) != P.OBJ_STATIC:
        fails.append('objentry 1200 rows (slot default): not cut to 1194 rows / written past the static buffer')
    mn, _ = run(w_new, 1500, slot_val=0x09A80000, plant_=plant)
    if mn.u32(0x09A80004) != 1500 or struct.unpack('<h', mn.read(0x09A80008 + 1499 * 68, 2))[0] != 1499 or \
            mn.u32(obj) != 0x09A80000 or mn.read(P.OBJ_STATIC, 16) != b'\xA5' * 16:
        fails.append('objentry 1500 rows (module buffer): not the whole member in the module buffer')
    return fails

# ------------------------------------------------------------------ part 3: installer data
def part3(w2, w36):
    print('part 3: installer data')
    clean = RGN.clean_images()
    imgs = P.images270(clean)
    d = P.doc(imgs)
    bad = [e for e in d['edits'] if P.word(imgs, e['image'], int(e['va'], 16), 0) != int(e['old'], 16)]
    check('patch document: %d words, every old word = the clean word' % len(d['edits']), not bad, bad[:2])
    if P.LAYOUTS[P.LAYOUT].get('save_v2'):              # P3.8: the installed friend-card cap (SRC1 REC_CAP)
        import p25_saves as S25
        caps = []
        for w in (w2, w36):
            rc = [registry.r2_card(p['row']['owner']) for p in w.roster if 'RECORD_SLOT' in p['row']['features']]
            caps.append((w.work['EBOOT'][S25.REC_CAP - w.base['EBOOT']], min(rc)))
        check('P3.8 installed REC_CAP = r2_card of the lowest packed byte (sora + tf: 23; + test35 / test36: 22)',
              caps == [(23, 23), (22, 22)], caps)
    for w, lab in ((w2, 'sora + test fighter'), (w36, 'sora + test fighter + test35 + test36')):
        dec = P.otab_decode(w.otab)
        bad = []
        for name, dva, img, st, n, srcd in P.SLOTS:
            if dva is None or srcd[0] in ('buffer', 'hooks', 'paneltex', 'stages'):
                continue
            if srcd[0] == 'grid':                   # P3.5: the 34 page-1 rows as installed
                n = P.PAGE_ROWS
            elif srcd[0] == 'listrow':              # P3.7: rows to the list's end marker (EX page -1, assist 0)
                o = dva - w.base[img]
                endm = b'\xff\xff\xff\xff' if name == 'EXPAGE' else b'\0\0'
                n = 0
                while w.work[img][o + st * n:o + st * n + len(endm)] != endm:
                    n += 1
            elif n is None:                         # P3.4 unlock table: rows to the -1 end
                o = dva - w.base[img]
                n = 0
                while struct.unpack_from('<i', w.work[img], o + st * n)[0] != -1:
                    n += 1
            o = dva - w.base[img]
            if dec[P.SLOT[name]]['data'][:st * n] != w.work[img][o:o + st * n]:
                bad.append(name)
        check('section rows 0..n-1 = the installed image rows (%s)' % lab, not bad, bad)
        r = registry.build(w.roster, roster=(1, 2), otab=w.otab)
        dd = registry.decode(r)
        check('EXTRA.REG 0x50 round trip (%s): header 0x50, %d tables, min engine %08x' % (
            lab, len(dd['owner_tables']), dd['header']['min_engine_version']),
            dd['header']['header_size'] == 0x50 and not registry.file_checks(r) and
            r[0x50:].startswith(registry.build(w.roster, roster=(1, 2))[0x48:0x48 + 64]))
    lst = P.oq_list_words(w2.roster)
    check('OQ_LIST default = the P2.3 OQ_PAIR of owners 33, 34 + 0', lst[2] == 0 and
          struct.pack('<2I', *lst[:2]) == w2.work['EBOOT'][0x089A8D70 - w2.base['EBOOT']:0x089A8D78 - w2.base['EBOOT']])


# ------------------------------------------------------------------ part 4: P3.5 grid page 2 (layout 2.8.2)
MENU_ALL = (0x089DD4C0, 0x08B70000)
GRID_OBJ, GRID_STATE, GRID_LIST, MODTAB = 0x09800000, 0x09810000, 0x09820000, 0x09830000


def grid_mem(w, owners, mode, plant=None):
    """the world's menu + EBOOT image, a fake grid object (list = owners, all unlocked, state mode = mode)"""
    m = memory(w, 'OVL_MENU_APP')
    if plant:
        plant(m)
    m.w32(GRID_OBJ + 0x14, len(owners))
    m.w32(GRID_OBJ + 0x20, GRID_LIST)
    m.w32(GRID_OBJ + 0x28, GRID_STATE)
    m.w32(GRID_STATE, mode)
    for i, o in enumerate(owners):
        m.w32(GRID_LIST + 8 * i, o)
        m.w32(GRID_LIST + 8 * i + 4, 0x000E0000)
    for i in range(40):                         # the builder's own clear loop runs before the span; mimic its result
        m.w32(GRID_STATE + 0x678 + 8 * i, 0xFFFFFFFF << 16 & 0xFFFFFFFF)
        m.w32(GRID_STATE + 0x67C + 8 * i, 0x0000FFFF)
        m.write(GRID_STATE + 0x628 + 2 * i, b'\xff\xff')
    return m


def builder_cells(m, getter_rows):
    """run the builder's row loop (0x08A85084 .. 0x08A8510C) -> (cells list, count)"""
    regs = dict(s3=GRID_OBJ, s5=getter_rows, s2=m.u32(GRID_OBJ + 0x14), fp=0, sp=SP)
    cpu, log = run_span(m, 0x08A85084, 0x08A8510C, regs, [MENU_ALL], max_steps=200000)
    lst = [struct.unpack('<h', m.read(GRID_STATE + 0x628 + 2 * i, 2))[0] for i in range(40)]
    return lst[:cpu['s6']], cpu['s6'], log


def module_table(m, pg_start, pg_end):
    """a module hook table at MODTAB (vanilla entries, the given page range) published in the HOOKS slot"""
    t = P.hook_table(m.u32(P.MB_TABLE + 4 * P.HK_PG_END))
    t[P.HK_PG_START], t[P.HK_PG_END] = pg_start, pg_end
    for i, v in enumerate(t):
        m.w32(MODTAB + 4 * i, v)
    m.w32(P.slot_va('HOOKS'), MODTAB)


def part4_grid(w_old, w36, plant=None):
    """-> list of failures"""
    fails = []
    all_o = list(range(1, 37))
    # (a) page 1 = 2.7.0: the builder's cells for every mode and two lists (with / without the package owners)
    for mode in (0, 1, 2, 3, 4, 5):
        for owners in (all_o, [o for o in all_o if o not in (23, 33)]):
            mo, mn = grid_mem(w_old, owners, mode), grid_mem(w36, owners, mode, plant)
            co = builder_cells(mo, 0x089C2148)
            cn = builder_cells(mn, mn.u32(P.slot_va('GRID')))
            if co[:2] != cn[:2] or co[2] != cn[2]:
                fails.append('page 1 mode %d (%d owners): 2.7.0 %s / 2.8.2 %s' % (mode, len(owners), co[:2], cn[:2]))
    # (b) page 2 on the module copies: rows 34.. (Chaos only in modes 1 / 3)
    rows2 = [o for o, _ in P.page2_rows(w36.roster, w36.work)]
    for mode in (0, 1):
        m = grid_mem(w36, all_o, mode, plant)
        put_copies(m, w36.otab, only=['GRID', 'UNLOCK'])
        module_table(m, P.PAGE_ROWS, P.PAGE_ROWS + len(rows2))
        cells, n, _ = builder_cells(m, m.u32(P.slot_va('GRID')))
        want = [P.PAGE_ROWS + i for i, o in enumerate(rows2) if o != 23 or mode in (1, 3)]
        if cells != want:
            fails.append('page 2 mode %d: cells %s, want %s' % (mode, cells, want))
    # (c) trampolines with the disc default table: every one reaches its game function, arguments / ra / sp kept
    rnd = random.Random(35)
    for nm, k in P.TRAMP_K.items():
        if nm not in P.TRAMPS:                      # (2.8.2 has no panel trampolines)
            continue
        m = memory(w36, 'OVL_MENU_APP')
        if plant:
            plant(m)
        regs = regs_random(rnd, {})
        regs['ra'] = 0x08A70004
        want = P.hook_table()[k]
        try:
            cpu, log = run_span(m, P.tramp_va(nm), want, regs, [(P.MB, P.MB_HI)], max_steps=50)
        except RuntimeError as ex:
            fails.append('%s: %s' % (nm, ex))
            continue
        d = [r for r in ('a0', 'a1', 'a2', 'a3', 't0', 't1', 't2', 't3', 's0', 'sp', 'ra') if cpu[r] != regs[r]]
        if d or log:
            fails.append('%s -> 0x%08x: registers changed %s / calls %s' % (nm, want, d, log))
    # (d) the mark function through its entry detour = 2.7.0 (owner found / not found, mark / unmark)
    for owner, on in ((5, 1), (5, 0), (40, 1)):
        res = []
        for w, pl in ((w_old, None), (w36, plant)):
            m = grid_mem(w, all_o, 0, pl)
            for i in range(3):                  # three used cells: rows 4, 5 (owner 5, 6) and the random row 32
                m.w32(GRID_STATE + 0x678 + 8 * i, 1 | (10 + i) << 16)
                m.w32(GRID_STATE + 0x67C + 8 * i, (4, 5, 32)[i] & 0xFFFF)
            regs = regs_random(random.Random(owner * 2 + on), {'a0': GRID_OBJ, 'a1': on, 'a2': owner})
            cpu, log, v0 = run_fn(m, P.G_MARK, regs, [MENU_ALL])
            res.append((v0, log, m.read(GRID_STATE + 0x678, 24), [cpu[r] for r in ('s0', 's1', 's2', 'sp')]))
        if res[0] != res[1]:
            fails.append('mark owner %d on %d: 2.7.0 %s / 2.8.2 %s' % (owner, on, res[0][:2], res[1][:2]))
    return fails


def part4_installer(w36):
    fails = []
    dec = P.otab_decode(w36.otab)
    g = dec[P.SLOT['GRID']]
    o1 = 0x089C2148 - w36.base['EBOOT']
    if g['data'][:12 * P.PAGE_ROWS] != w36.work['EBOOT'][o1:o1 + 12 * P.PAGE_ROWS]:
        fails.append('GRID rows 0..33 != the installed GRD1 rows')
    owners2 = [struct.unpack_from('<i', g['data'], 12 * r + 8)[0] for r in range(P.PAGE_ROWS, g['rows'])]
    if owners2 != [23, 35, 36]:
        fails.append('page-2 owners %s, want [23, 35, 36] (Chaos back, Mat M4)' % owners2)
    u = dec[P.SLOT['UNLOCK']]
    uo = [struct.unpack_from('<i', u['data'], 20 * r)[0] for r in range(u['rows'])]
    if not (23 in uo and 35 in uo and 36 in uo and uo[-1] == -1):
        fails.append('UNLOCK owners %s' % uo)
    mb = P.MB_TABLE + 4 * P.HK_PG_END - w36.base['OVL_MENU_APP']
    pg_end = struct.unpack_from('<I', w36.work['OVL_MENU_APP'], mb)[0]
    nr = [struct.unpack_from('<I', w36.work['OVL_MENU_APP'], va - w36.base['OVL_MENU_APP'])[0] & 0xFFFF
          for va in P.ROW_BOUNDS]
    if pg_end != 34 or nr != [37, 37]:
        fails.append('hook table PG_END %d (want 34), row bounds %s (want 37)' % (pg_end, nr))
    return fails


def grid_run(exe, d, w, reg, seq, env=None):
    """host_test_v2 grid (module wrappers on a fake grid) -> output lines"""
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    di = disc_info()
    open(os.path.join(d, 'EXTRA.IDX'), 'wb').write(di['idx'])
    open(os.path.join(d, 'PACKAGE_INFO.BIN'), 'wb').write(di['info'])
    open(os.path.join(d, 'PACKAGE.BIN.size'), 'w').write(str(di['pkg_size']))
    open(os.path.join(d, 'eboot.bin'), 'wb').write(struct.pack('<128I', *eboot_window(w)))
    open(os.path.join(d, 'tri.bin'), 'wb').write(struct.pack('<576I', *tri_window(w)))
    open(os.path.join(d, 'EXTRA.REG'), 'wb').write(reg)
    o = 0x08A85000 - w.base['OVL_MENU_APP']
    open(os.path.join(d, 'menu.bin'), 'wb').write(w.work['OVL_MENU_APP'][o:o + 0x2000])
    r = subprocess.run([exe, 'grid'], env=dict(os.environ, XDIR=d, GRIDSEQ=seq, **(env or {})), capture_output=True,
                       text=True)
    return r.stdout.splitlines() + ['rc=%d' % r.returncode]


def grid_checks(out, start2, link, locked):
    """-> list of failures for the outputs of the three runs"""
    f = []
    txt = '\n'.join(out)
    def after(step):
        i = out.index('step %s' % step)
        j = next((k for k in range(i + 1, len(out)) if out[k].startswith('step ')), len(out))
        return out[i + 1:j]
    if 'grid_state=2 hooks=module' not in txt:
        return ['hooks not published: %s' % out[:3]]
    a = after('init')
    if not any(x == 'H init list=module n=36' for x in a) or 'pg=0,34 cells' not in ' '.join(a) or \
            not any(x.startswith('after_init n=36 list=module pg=0,34') for x in a):
        f.append('init: %s' % a)
    if [x for x in after('idle') if x.startswith('H ')] != ['H frameA']:
        f.append('idle frame: %s' % after('idle'))
    b = after('L')
    if not any(x.startswith('H build pg=34,37 cells 35:35 36:36') for x in b) or 'flips=1 pg=0,34' not in b or \
            not any(x.startswith('G hide') for x in b) or b[-2:-1] != ['H frameA'] and 'H frameA' not in b:
        f.append('L flip: %s' % b)
    if not any(x.startswith('cursor col=2 row=0 cellrow=35') for x in out):
        f.append('cursor after the flip not on the first page-2 cell')
    if any(x.startswith('H build') for x in after('L held')) or 'flips=1 pg=0,34' not in after('L held'):
        f.append('held L flipped again: %s' % after('L held'))
    r = after('R')
    if not any(x.startswith('H build pg=0,34') for x in r) or 'flips=2 pg=0,34' not in r or \
            not any(x.startswith('H cursor_owner ') and x.endswith(' found') for x in r):
        f.append('R back: %s' % r)
    if any(x.startswith('H build') for x in after('L busy')):
        f.append('flip while the grid takes no input')
    e = after('Right at the row end')
    if not any(x.startswith('H build pg=34,37') for x in e) or not any(x.startswith('cursor col=3 row=0 cellrow=36')
                                                                       for x in e):
        f.append('edge wrap: %s' % e)
    m = [x for x in out if x.startswith('H mark_orig') or x.startswith('H mark ->') or x.startswith('list36')]
    if m != ['H mark_orig 1 36', 'H mark -> 1', 'list36 flags=3']:
        f.append('mark: %s' % m)
    rl = [x for x in out if x.startswith('random excl=')]
    if not rl:
        f.append('no random line')
    else:
        ex = int(rl[0].split(':')[0].split('=')[1])
        picks = [int(v) for v in rl[0].split(':', 1)[1].split()]
        bad = [p for p in picks if p == ex or p in (36, 32) or p < 0]
        if bad or not any(p < 34 for p in picks):
            f.append('random picks %s (excluded row %d, marked owner 36 row 36, random row 32)' % (picks[:12], ex))
    if not any(x.startswith('after_init n=36 list=module pg=0,34') for x in start2) or \
            'pg=34,37 cells 35:35 36:36' not in ' '.join(start2):
        f.append('start on page 2 (initial owner 36): %s' % start2)
    if not any(x.startswith('H init list=scene n=35') for x in link) or \
            not any(x.startswith('after_init n=35 list=scene') for x in link):
        f.append('link play: %s' % link)
    if not any(x.startswith('H init list=module n=35') for x in locked) or \
            not any(x.startswith('after_init n=35 list=module') for x in locked):
        f.append('locked owner 36 added anyway: %s' % locked)
    return f


def part4_module(tmp, w36, plant=None):
    reg = registry.build(w36.roster, roster=(RID, 0x2F2EAE84), otab=w36.otab)
    tag = 'grid' + ('p%d' % [x[0] for x in GRID_C_PLANTS].index(plant[0]) if plant else '')
    exe = compile_tree(tmp, tag, plant)
    outs = [grid_run(exe, os.path.join(tmp, 'g', s), w36, reg, s) for s in ('main', 'start2', 'link', 'locked36')]
    return grid_checks(*outs)


GRID_C_PLANTS = [('fresh press not tracked (held flips)', 'v2.c', '\tfresh = h & ~g->held;\n', '\tfresh = h;\n'),
                 ('page range not restored after the init', 'v2.c',
                  '\tgcall(van[HK_INIT], PTR32(grid), 0, 0, 0);\n\tset_pg(0);\n',
                  '\tgcall(van[HK_INIT], PTR32(grid), 0, 0, 0);\n'),
                 ('a locked row added to the list', 'v2.c',
                  '\t\tif (k < n || (fl >= 0 && !flag_on((unsigned int)fl)))\n', '\t\tif (k < n)\n'),
                 ('random ignores the marked bit', 'v2.c', "\t\t\tif (!e || (U16(e, 4) & 2))\n", '\t\t\tif (!e)\n')]



def part4_panel(tmp, w36, plant=None):
    """P3.6 (2.8.3): the module's panel page (host C, `host_test_v2 panel`) -> failures"""
    if 'PANELTEX' not in P.SLOT:
        return []
    reg = registry.build(w36.roster, roster=(RID, 0x2F2EAE84), otab=w36.otab)
    tag = 'panel' + ('p%d' % [x[0] for x in PANEL_C_PLANTS].index(plant[0]) if plant else '')
    exe = compile_tree(tmp, tag, plant)
    tex = P.paneltex_rows(w36.roster)
    want = [struct.unpack_from('<H', tex, 6 * o)[0] for o in (32, 34, 35, 36)]
    f = []
    for feral, mask in ((True, '80000006'), (False, '00000006')):
        d = os.path.join(tmp, 'pn', tag + str(feral))
        out = grid_run(exe, d, w36, reg, 'main', env=dict(FERAL='1') if feral else {})
        env = dict(os.environ, XDIR=d, MASK=mask, **({'FERAL': '1'} if feral else {'LOCK': '36'}))
        r = subprocess.run([exe, 'panel'], env=env, capture_output=True, text=True)
        o = r.stdout.splitlines()
        txt = '\n'.join(o)
        w = want if feral else want[1:3]            # (no Feral: owner 36 locked -> not shown)
        faces = [ln for ln in o if ln.startswith('count=')]
        exp = 'count=%d faces %s' % (len(w), ' '.join(str(x) for x in (w + [3146 + k for k in range(len(w) + 1, 7)])))
        if not faces or faces[0] != exp:
            f.append('page 2 (feral %s): %s, want %s' % (feral, faces, exp))
        lits = [ln for ln in o if ln.startswith('G 088d9f5c')]
        # lit = anim 0: Feral bit 31 + owner 35 bit 2 (+ owner 36 bit 3? no: mask 6 = bits 1, 2 -> owners 34, 35)
        if 'step R held' not in txt or txt.split('step R held')[1].split('step release')[0].count('P find') or \
                txt.split('step R held')[1].split('step release')[0].count('G hide'):
            f.append('held R flipped again (feral %s)' % feral)
        back = [ln for ln in o if ln.startswith('faces ')]
        if not back or back[0] != 'faces ' + ' '.join(str(3146 + k) for k in range(1, 7)):
            f.append('L back: %s' % back)
        if 'step L' not in txt:
            f.append('panel run stopped before L (rc %d)' % r.returncode)
        elif 'P open_game' not in txt.split('step L')[1]:
            f.append('L back did not run the game\'s panel build')
        nlit = len([x for x in lits if x.endswith(' 0 1')])
        if nlit != (3 if feral else 2):
            f.append('lit faces %d (feral %s, mask %s): %s' % (nlit, feral, mask, lits[:6]))
    return f


# ------------------------------------------------------------------ P3.7: the Records list (engine 2.8.6)
RS = 0x09500000                          # Records scene S (W = S + 4, *(S + 0x2A14) = W)
RW, RDESC, RGUARD = RS + 4, 0x09600000, 0x200
REC_RNG = [(0x08A3CD08, 0x08A3F518), (0x08A3F80C, 0x08A40248)]   # Records code (the stats reader = a game call)


def rec_games(stat, walker_owners=()):
    def memset(cpu):
        cpu.m.wbulk(cpu['a0'], bytes([cpu['a1'] & 0xFF]) * cpu['a2'])
        return cpu['a0']

    def memcpy(cpu):
        cpu.m.wbulk(cpu['a0'], cpu.m.read(cpu['a1'], cpu['a2']))
        return cpu['a0']

    def walker(cpu):                         # FUN_088D5AC8(buf, cap, ...): who is unlocked (i32 owner, u16, u16)
        n = min(len(walker_owners), cpu['a1'])
        for i, o in enumerate(walker_owners[:n]):
            cpu.m.w32(cpu['a0'] + 8 * i, o)
        return n
    return {0x08935524: memcpy, 0x08935828: memset, 0x08A3C210: lambda cpu: RDESC, 0x08A430B8: lambda cpu: 0,
            0x08A3F518: lambda cpu: 0, 0x088D5AC8: walker, 0x088B70C8: lambda cpu: RDESC + 0x100}


def rec_setup(m, new, n, stat, rnd):
    e_, av = (P.REC_E, P.REC_AV) if new else (0x4B8, 0x2838)
    alloc = P.REC_ALLOC if new else 0x2A18
    m.wbulk(RS, bytes(alloc))
    m.wbulk(RS + alloc, b'\xEE' * RGUARD)
    m.w32(RS + 0x2A14, RW)
    m.w32(RW + 0xD0, 0)
    m.wbulk(RW + 0x2970, struct.pack('<H', 7))
    m.wbulk(RDESC, struct.pack('<8xHBB4I', stat, 1, 0, 10, 20, 30, 40))
    m.wbulk(RDESC + 0x100, b'\x00\x00\x00\x01')
    for i in range(n):
        e = RW + e_ + 0x10C * i
        m.w32(e, i + 1)
        m.w32(e + 4, 0x4000 + i)
        m.w32(e + 8, rnd.choice([1, 2]))
        m.wbulk(e + 12, struct.pack('<64I', *[rnd.choice([0, 5, 7, 9, 100, rnd.randrange(1, 1000)]) for _ in range(64)]))
        m.w32(RW + av + 8 * i, i + 1)
    m.w32(RW + 0x2A00, n)
    m.w32(RW + 0x29F4, n)


def rec_sorted(m, new):
    L = P.REC_L if new else 0x2638
    return [struct.unpack('<4i', m.read(RW + L + 16 * i, 16)) for i in range(m.u32(RW + 0x29F8))]


SAVED = ('s0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 'sp')


def part6_records(w_old, w_new, plant=None):
    """P3.7 (engine 2.8.6): the Records list for 64 entries (mips_emu, menu words): (1) sort FUN_08A3F80C (filter,
    quicksort, the lowest-first reverse of stats 0x22-0x24) on 1..32 entries = the old code's list; on 33 / 61 / 64
    entries a sorted list without duplicates, the s-registers / sp kept (the old 32-entry stack buffer would overwrite
    them) and nothing written past the bigger scene; (2) builder FUN_08A3D7FC: walker into the new available list with
    cap 64, the 26 table owners then REC_LIST (vanilla appends, Chaos, packages) as entries at W + 0x2A14; (3) ctor
    memsets inside the scene; (4) REC_LIST from the roster"""
    if not P.LAYOUTS[P.LAYOUT].get('records'):
        return []
    M = 'OVL_MENU_APP'
    fails = []
    mo, mn = memory(w_old, M), memory(w_new, M)
    if plant:
        plant(mn)
    for stat in (5, 9, 0x22, 0x23, 0x24):
        GAME_MODELS.update(rec_games(stat))
        for n in (1, 6, 31, 32, 33, 61, 64):
            res = []
            for m0, new in ((mo, False), (mn, True)):
                if not new and n > 32:
                    res.append(None)
                    continue
                m = m0.clone()
                rec_setup(m, new, n, stat, random.Random(stat * 100 + n))
                regs = regs_random(random.Random(n), dict(a0=RS, sp=SP))
                try:
                    cpu, _ = run_x(m, 0x08A3F80C, None, dict(regs), REC_RNG, max_steps=3000000)
                except (RuntimeError, AssertionError) as ex:
                    fails.append('sort stat %x n %d: %s' % (stat, n, ex))
                    break
                lst = rec_sorted(m, new)
                keep = [cpu[r] for r in SAVED] == [regs[r] for r in SAVED]
                guard = m.read(RS + (P.REC_ALLOC if new else 0x2A18), RGUARD) == b'\xEE' * RGUARD
                res.append((lst, keep, guard))
            if len(res) < 2:
                break
            if res[0] is not None and res[0] != res[1]:
                fails.append('sort stat %x n %d: old %s / new %s' % (stat, n, str(res[0])[:120], str(res[1])[:120]))
                break
            lst, keep, guard = res[1]
            keys = [(-x[3], x[2], x[0]) for x in lst]
            want = sorted(keys)[::-1] if stat in (0x22, 0x23, 0x24) else sorted(keys)
            if keys != want or not keep or not guard or len({x[0] for x in lst}) != len(lst) or not lst:
                fails.append('sort stat %x n %d: sorted %s regs kept %s guard %s %d entries' % (
                    stat, n, keys == want, keep, guard, len(lst)))
                break
    # (2) builder: the table loop (26 owners of 0x08A40880, chrp flag) + REC_LIST
    pkgs = [src('sora'), src('testfighter'), src('test35'), src('test36')]
    lst = P.rec_list(pkgs)
    walk = list(range(1, 64))
    GAME_MODELS.update(rec_games(5, walk))
    m = mn.clone()
    rec_setup(m, True, 0, 5, random.Random(1))
    m.wbulk(P.REC_LIST, lst)
    regs = regs_random(random.Random(2), dict(a0=RS, sp=SP))
    cpu, calls = run_x(m, 0x08A3D7FC, None, dict(regs), REC_RNG, max_steps=200000)
    table = [b if b < 128 else b - 256 for b in m.read(0x08A40880, 26)]
    want = table + [b for b in lst if b][:64 - 26]
    got = [E.s32(m.u32(RW + P.REC_E + 0x10C * i)) for i in range(m.u32(RW + 0x29F4))]
    wk = [c for c in calls if c[0] == 0x088D5AC8]
    av = [m.u32(RW + P.REC_AV + 8 * i) for i in range(m.u32(RW + 0x2A00))]
    flags = [m.u32(RW + P.REC_E + 0x10C * i + 8) for i in range(len(got))]
    if got != want or not wk or wk[0][1:3] != (RW + P.REC_AV, P.REC_CAP) or av != walk or \
            flags != [1] * 26 + [2] * (len(got) - 26) or [cpu[r] for r in SAVED] != [regs[r] for r in SAVED] or \
            m.read(RS + P.REC_ALLOC, RGUARD) != b'\xEE' * RGUARD or E.s32(m.u32(RW + 0x3AC)) != -1:
        fails.append('builder: entries %s (want %s), walker %s, available %d, flags %s' % (got, want, wk[:1], len(av),
                                                                                          flags[24:]))
    if list(lst[:lst.index(0) + 1]) != list(P.REC_VANILLA_APPENDS) + [P.REC_CHAOS, 33, 34, 35, 36, 0]:
        fails.append('REC_LIST for sora + tf + 35 + 36 = %s' % list(lst[:12]))
    # (2b) 2.8.8 (Mat): the rank badge of ranks 33+ hidden (H_BADGE; FUN_088D9D24 runs for real)
    if P.LAYOUTS[P.LAYOUT].get('badge_hide'):
        ELEM = 0x09620000
        for idx in list(range(0, 40)) + [63]:
            for start_flags in (0x0008, 0x4008):          # a reused element: hidden before or not
                m = mn.clone()
                m.wbulk(ELEM, bytes(0x40))
                m.wbulk(ELEM + 0x0C, struct.pack('<h', 1))
                m.wbulk(ELEM + 0x20, struct.pack('<H', start_flags))
                m.wbulk(ELEM + 0x2B, b'\x01')
                regs = regs_random(random.Random(idx), dict(a0=ELEM, a1=0x20 + idx % 32, a2=1, s4=idx, sp=SP))
                if plant:
                    plant(m)
                cpu, calls = run_x(m, P.H_BADGE, None, regs, [(P.H_BADGE, P.H_BADGE + 64), (0x088D9D24, 0x088D9DB0),
                                                                (P.BADGE_RET0, P.BADGE_RET0 + 8)])
                fl = m.u16(ELEM + 0x20)
                anim = [c for c in calls if c[0] == 0x088D9F5C]
                want_hidden = idx >= 32
                ok = bool(fl & 0x4000) == want_hidden and bool(fl & 0x8000) == (not want_hidden) and \
                    (anim == [] if want_hidden else anim == [(0x088D9F5C, ELEM, 0x20 + idx % 32, 1, anim[0][4])]) and \
                    [cpu[r] for r in SAVED] == [regs[r] for r in SAVED]
                if not ok:
                    fails.append('badge rank index %d (flags %04x): flags %04x, anim calls %s' % (idx, start_flags, fl,
                                                                                           anim))
                    break
        if mn.u32(P.BADGE_CALL) != asm(['jal 0x%08x' % P.H_BADGE], P.BADGE_CALL)[0]:
            fails.append('badge call site is not jal H_BADGE')
    # (3) ctor memsets: entries / sort list / totals inside the scene, the entries all 64 cleared
    GAME_MODELS.update(rec_games(5))
    m = mn.clone()
    m.wbulk(RS, b'\x77' * P.REC_ALLOC)
    m.wbulk(RS + P.REC_ALLOC, b'\xEE' * RGUARD)
    m.w32(0x08A457EC, 0x09610000)
    cpu, calls = run_x(m, 0x08A3E0F8, None, dict(regs_random(random.Random(3), dict(a0=RS, sp=SP))), REC_RNG,
                       max_steps=200000)
    ms = [(c[1], c[3]) for c in calls if c[0] == 0x08935828]
    ent = (RW + P.REC_E, P.REC_CAP * 0x10C)
    if ent not in ms or (RW + P.REC_L, P.REC_CAP * 16) not in ms or any(a < RS or a + n > RS + P.REC_ALLOC for a, n in ms) \
            or m.read(RS + P.REC_ALLOC, RGUARD) != b'\xEE' * RGUARD:
        fails.append('ctor memsets %s' % [(hex(a), hex(n)) for a, n in ms])
    return fails


REC_PLANTS = [
    ('badge hidden from rank 32 (index 31)', lambda m: m.w32(P.H_BADGE + 12, asm(['slti a3,s4,31'], 0)[0])
     if P.LAYOUTS[P.LAYOUT].get('badge_hide') else m.w32(0x08A3E1A4, 0x34062180)),
    ('reverse buffer left on the stack', lambda m: (m.w32(0x08A3FA3C, 0x27A60070), m.w32(0x08A3FA9C, 0x03A52821),
                                                    m.w32(0x08A3FAA0, 0x24A50060))),
    ('entries memset size left at 32', lambda m: m.w32(0x08A3E1A4, 0x34062180)),
    ('walker cap left at 35', lambda m: m.w32(0x08A3D80C, 0x34050023)),
    ('REC_LIST loop skips the first owner', lambda m: m.w32(P.REC_LOOP + 8, asm(['lbu a1,1(s1)'], 0)[0])),
    ('sort fill base left at the old entries', lambda m: m.w32(0x08A3F928, 0x26B504B8)),
]


# ------------------------------------------------------------------ item 2b: Battle Tips text bank (engine 2.8.6)
def part7_tips(w_old, w_new, plant=None):
    """FUN_088FD4C4's row copy (0x088FD620..0x088FD754, mips_emu): bank-0 rows (+1 <= 15, as every clean row) = the
    old scene entry byte for byte; bank b rows: title / page ids = byte + 256 b, sub-list = the low nibble, 0xFF page
    bytes still skipped"""
    if not P.LAYOUTS[P.LAYOUT].get('tips_bank'):
        return []
    fails = []
    E_ = 'EBOOT'
    mo, mn = memory(w_old, E_), memory(w_new, E_)
    if plant:
        plant(mn)
    SC, RB, LST = 0x09700000, 0x09701000, 0x09702000
    rnd = random.Random(218)
    rng = [(0x088FD4C4, 0x088FD928)]

    def run(m0, row, count):
        m = m0.clone()
        m.w32(SC + 8, RB)
        m.w32(SC + 0x30, LST)
        m.wbulk(RB + 22 * 3, row)
        m.wbulk(LST, bytes(0x2000))
        m.wbulk(LST + 0x18, struct.pack('<h', count))
        regs = regs_random(rnd, dict(s0=SC, s3=22 * 3, s6=0xFF, a1=LST + 28 * count))
        run_x(m, P.TIPS_VA, 0x088FD754, regs, rng)
        e = LST + 28 * count
        d = P.TIPS_D if (m0 is mn and P.LAYOUTS[P.LAYOUT].get('tips_move')) else 0
        return m.read(e + 0x1A + d, 0x1C)
    for i in range(300):
        bank = 0 if i < 200 else rnd.randrange(1, 16)
        row = bytearray(rnd.getrandbits(8) for _ in range(22))
        row[1] = (bank << 4) | rnd.randrange(0, 16)
        for k in range(9):
            if rnd.random() < 0.3:
                row[13 + k] = 0xFF
        cnt = rnd.randrange(0, 40)
        a, b = run(mo, bytes(row), cnt), run(mn, bytes(row), cnt)
        if bank == 0:
            if a != b:
                fails.append('bank 0 row %s: old %s new %s' % (bytes(row).hex(), a.hex(), b.hex()))
                break
            continue
        pages = [x + 256 * bank for x in row[13:22] if x != 0xFF]
        want = (bytes([a[0], row[1] & 0xF]) + a[2:4] + bytes(row[2:4]) + struct.pack('<h', len(pages)) +
                struct.pack('<H', row[12] + 256 * bank) + struct.pack('<%dH' % len(pages), *pages))
        if b[:len(want)] != want:
            fails.append('bank %d row %s: entry %s want %s' % (bank, bytes(row).hex(), b.hex(), want.hex()))
            break
    return fails


TIPS_PLANTS = [('bank shift 4 -> 3', lambda m: m.w32(P.TIPS_VA + 20, asm(['srl t2,t2,3'], 0)[0])),
               ('page id without the bank', lambda m: m.w32(P.TIPS_PAGE, 0x312500FF))]


# ------------------------------------------------------------------ P3.7: the Jukebox voice-load loop (engine 2.8.6)
def part8_jukebox(w_old, w_new, plant=None):
    """FUN_088A3A94 loop 1 (0x088A3B54..0x088A3BC8, mips_emu): on the vanilla T9 table (slot default) the 64-row loop
    makes exactly the old voice-load calls (it stops at the negative word after the table); on a 64-row copy it loads
    the package rows too (key 0 = skipped), each into entry owner x 12"""
    if not P.LAYOUTS[P.LAYOUT].get('jukebox'):
        return []
    fails = []
    E_ = 'EBOOT'
    mo, mn = memory(w_old, E_), memory(w_new, E_)
    if plant:
        plant(mn)
    rng = [(0x088A3A94, 0x088A3C48)]
    ARR, KEYS = 0x09710000, 0x09720000

    def run(m0, table, hit=True):
        m = m0.clone()
        GAME_MODELS[0x08869AB4] = (lambda cpu: KEYS + 0x800) if hit else (lambda cpu: 0)
        m.wbulk(KEYS + 0x800, bytes(16))
        regs = regs_random(random.Random(8), dict(s3=table, s0=ARR, sp=SP))
        try:
            _, calls = run_x(m, 0x088A3B54, 0x088A3BC8, regs, rng, max_steps=50000)
        finally:
            GAME_MODELS.pop(0x08869AB4, None)
        return [(c[0], c[3]) if c[0] == 0x0893476C else (c[0], c[1]) for c in calls
                if c[0] in (0x0893476C, 0x088A3914)]
    for hit in (True, False):
        a, b = run(mo, 0x089D6CA8, hit), run(mn, 0x089D6CA8, hit)
        if a != b or not a:
            fails.append('vanilla table (hit %s): old %d calls / new %d calls' % (hit, len(a), len(b)))
    mc = mn.clone()
    tbl = list(struct.unpack('<35I', mc.read(0x089D6CA8, 140))) + [0] * 29
    tbl[40], tbl[61] = KEYS + 0x40, KEYS + 0x80
    mc.wbulk(COPY_BASE, struct.pack('<64I', *tbl))
    got = run(mc, COPY_BASE)
    want = []
    for o, k in enumerate(tbl):
        if k:
            want += [(0x0893476C, k), (0x088A3914, ARR + 12 * o)]
    if got != want:
        fails.append('64-row copy: %s... want %s...' % (got[-4:], want[-4:]))
    return fails


JUKE_PLANTS = [('loop 1 bound left at 35', lambda m: m.w32(0x088A3BBC, 0x2A240023)),
               ('no stop at the vanilla table end', lambda m: m.w32(0x088A3B78, 0x00000000))]


# ------------------------------------------------------------------ S1: the stage tables (engine 2.8.7)
def part9_stages(w_old, w_new, plant=None):
    """S1 (notes/stages/S1-design.md), mips_emu: (1) the cell -> map pointer-table reads (slot QBDESC + 0x164) and the
    preview sites = the old code for every cell 0..34 with the slots at their defaults; with a QBDESC block in RAM,
    cells 35..63 read PREV / PREV2 / the block's map tables; (2) the mapentry loader: 168 / 169 rows = the old copy;
    170 rows on the static buffer: old = nothing loaded, new = cut to 169 rows (count field written); module buffer:
    200 rows whole, 300 rows cut to 255"""
    if not P.LAYOUTS[P.LAYOUT].get('stages'):
        return []
    fails = []
    M, E_ = 'OVL_MENU_APP', 'EBOOT'
    mo, mn = memory(w_old, M), memory(w_new, M)
    if plant:
        plant(mn)
    BLK = 0x09730000
    blk = bytearray(0x600)
    for c in range(64):
        struct.pack_into('<H', blk, P.QBD_PREV + 2 * c, 0x7200 + c)
        struct.pack_into('<H', blk, P.QBD_PREV2 + 2 * c, (c % 35) if P.LAYOUTS[P.LAYOUT].get('prev2_off') else 0x7300 + c)
        for v in range(3):
            struct.pack_into('<h', blk, 0x170 + 0x80 * v + 2 * c, 1000 * v + c)
    for v in range(3):
        struct.pack_into('<I', blk, P.QBD_PTRTAB + 4 * v, BLK + 0x170 + 0x80 * v)
    mb = mn.clone()
    mb.wbulk(BLK, bytes(blk))
    mb.w32(P.slot_va('QBDESC'), BLK)
    rnd = random.Random(87)
    rr = [(0x08AA0000, 0x08AB8000), (P.MB, P.MB_HI)]
    # (1a) pointer-table reads: register after the load
    for va_lui, va_use, va_load, what in P.QB_MAPT:
        rl = P.R[(P.word(P.images270(), M, va_load) >> 16) & 31]
        for v in range(3):
            regs = regs_random(rnd, dict(a0=4 * v, a1=v))   # (site 1 scaled the variant before the lui)
            ra_ = P.R[(P.word(P.images270(), M, va_load) >> 21) & 31]
            res = []
            for m in (mo, mn, mb):
                cpu, _ = run_x(m.clone(), va_lui, va_load + 4, dict(regs), rr)
                res.append((cpu[rl], cpu[ra_]))
            # the code between adds 4 x variant to the base register before the load: compare the loaded pointer
            if res[0][0] != res[1][0]:
                fails.append('%s: old loads %08x, new %08x' % (what, res[0][0], res[1][0]))
            if res[2][0] != BLK + 0x170 + 0x80 * v or not res[0][0]:
                fails.append('%s (block) variant %d: loads %08x (old %08x)' % (what, v, res[2][0], res[0][0]))
    # (1b) preview scene 1: a3 after the site (+ the jal)
    for va in P.QB_PREV_SITES:
        for c in list(range(35)) + list(range(35, 64)):
            regs = regs_random(rnd, dict(v0=c, a2=0x708B))
            outs = []
            for m in ((mo, mn) if c < 35 else (mb,)):
                cpu, _ = run_x(m.clone(), va, va + 8, dict(regs), rr)
                outs.append(cpu['a3'])
            want = 0x708B + c if c < 35 else 0x7200 + c
            if any(x != want for x in outs):
                fails.append('preview 0x%08X cell %d: %s want %04x' % (va, c, [hex(x) for x in outs], want))
                break
    # (1c) preview scene 2: a0 at the join 0x08AA93F4
    for c in range(64):
        regs = regs_random(rnd, dict(a0=c, a2=0x7400))
        outs = []
        for m in ((mo, mn) if c < 35 else (mb,)):
            cpu, _ = run_x(m.clone(), P.QB_PREV2_SITE, 0x08AA93F4, dict(regs), rr)
            outs.append(cpu['a0'])
        want = 0x7400 + c if c < 35 else (0x7400 + c % 35 if P.LAYOUTS[P.LAYOUT].get('prev2_off') else 0x7300 + c)
        if any(x != want for x in outs):
            fails.append('preview 2 cell %d: %s want %04x' % (c, [hex(x) for x in outs], want))
            break
    # (2) mapentry loader
    eo, en = memory(w_old, E_), memory(w_new, E_)
    if plant:
        plant(en)
    OBJ, MEM, DESC, MODBUF = 0x09740000, 0x09750000, 0x09748000, 0x0A400000

    def load(m0, rows, slot_val=None):
        m = m0.clone()
        m.w32(0x089D6C10, OBJ)
        m.w32(OBJ, 0)
        m.w32(0x089D6C14, 0x09741000)
        data = struct.pack('<II', 9, rows) + b''.join(struct.pack('<I', i) + bytes(88) for i in range(rows))
        m.wbulk(MEM, data)
        m.w32(DESC + 4, MEM)
        m.w32(DESC + 8, len(data))
        if slot_val is not None:
            m.w32(P.slot_va('MAPENTRY'), slot_val)
        GAME_MODELS[0x08869AB4] = lambda cpu: DESC
        GAME_MODELS[0x08897124] = lambda cpu: (cpu.m.w32(cpu['a0'], cpu['a1']), 0)[1]
        try:
            _, calls = run_x(m, P.MAPE_LOADER, None, regs_random(rnd, dict(a0=0x09742000, sp=SP)),
                             [(0x08897190, 0x0889723C)], max_steps=10000)
        finally:
            GAME_MODELS.pop(0x08869AB4, None)
            GAME_MODELS.pop(0x08897124, None)
        cp = [(c[1], c[2], c[3]) for c in calls if c[0] == 0x08935524]
        return cp, m.u32(OBJ), m.u32(MEM + 4)
    for rows in (168, 169):
        a, b = load(eo, rows), load(en, rows)
        if a != b or not a[0]:
            fails.append('mapentry %d rows: old %s / new %s' % (rows, a, b))
    a, b = load(eo, 170), load(en, 170)
    if a[0] or b[0] != [(P.MAPE_STATIC, MEM, 8 + 92 * 169)] or b[1] != P.MAPE_STATIC or b[2] != 169:
        fails.append('mapentry 170 rows static: old %s / new %s' % (a, b))
    b = load(en, 200, MODBUF)
    if b[0] != [(MODBUF, MEM, 8 + 92 * 200)] or b[1] != MODBUF or b[2] != 200:
        fails.append('mapentry 200 rows module buffer: %s' % (b,))
    b = load(en, 300, MODBUF)
    if b[0] != [(MODBUF, MEM, 8 + 92 * 255)] or b[2] != 255:
        fails.append('mapentry 300 rows module buffer: %s' % (b,))
    return fails


STAGE_PLANTS = [('preview helper cell bound 34', lambda m: m.w32(P.H_PREV, asm(['sltiu t0,v0,34'], 0)[0])),
                ('pointer-table load offset left at 0', lambda m: m.w32(P.QB_MAPT[0][2], 0x8C910000)),
                ('mapentry static cap 170 rows', lambda m: m.w32(P.MAPE_LOADER + 4 * 19, asm(['li t3,170'], 0)[0]))]


# ------------------------------------------------------------------ S2: stage package records (engine 2.8.7+)
def part10_stages(w_new, plant=None):
    """S2 (notes/stages/S2-design.md): the installer's stage records for one copy stage (map 215 = copy of map 37) put
    in RAM like the module does (OTB_SELF relocated): the QB unlock mask gets bit 34 (flag -1), cell 35 -> map 215 in
    all 3 variants, cell 11 -> 37 as before, the preview helper gives cell 35 the base cell's picture (0x708B + 11), the
    OQ table ends with (215, base picture, base text) + the -2 end, the mapentry buffer holds 255 rows"""
    if 'QBUNLOCK' not in P.SLOT:
        return []
    fails = []
    stg = [dict(id='stage-copy-orgs', map_id=215, base_map=37, unlock_flag=-1)]
    tabs = P.stage_tables(stg, w_new.work)
    mm = memory(w_new, 'OVL_MENU_APP')
    if plant:
        plant(mm)
    base = 0x0A500000
    addr = {}
    for name, v in tabs.items():
        st, b, fl = v[:3]
        n = v[3] if len(v) > 3 else len(b) // st
        data = bytearray(bytes(st * n) if fl & P.OTB_ZERO else b)
        if fl & P.OTB_SELF:
            for k in range(0, len(data), 4):
                x = struct.unpack_from('<I', data, k)[0]
                if x & 0xFFFF0000 == P.OTB_SELF_BASE:
                    struct.pack_into('<I', data, k, base + (x & 0xFFFF))
        mm.wbulk(base, bytes(data))
        mm.w32(P.slot_va(name), base)
        addr[name] = base
        base += (len(data) + 0xFFF) & ~0xFFF
    flags = 0x0A600000
    mm.wbulk(flags, bytes(0x1000))
    mm.w32(0x089D726C, flags)
    regs = regs_random(random.Random(10), dict(sp=SP))
    cpu, _ = run_x(mm.clone(), 0x088AD574, None, dict(regs), [(0x088AD574, 0x088AD684), (0x089985B0, 0x08998640)],
                   max_steps=20000)
    if not cpu['v1'] >> 2 & 1:
        fails.append('unlock mask: bit 34 not set (v0 %08x v1 %08x)' % (cpu['v0'], cpu['v1']))
    for cell, v, want in [(35, 0, 215), (35, 1, 215), (35, 2, 215), (11, 0, 37), (12, 1, 74)]:
        cpu, _ = run_x(mm.clone(), 0x08AB15EC, None, dict(regs, a0=cell, a1=v), [(0x08AB15EC, 0x08AB1610)])
        if cpu['v0'] != want:
            fails.append('cell %d variant %d -> map %d, want %d' % (cell, v, cpu['v0'], want))
    cpu, _ = run_x(mm.clone(), P.H_PREV, None, dict(regs, v0=35, a2=P.QB_PREVIEW_BASE + 35), [(P.H_PREV, P.H_PREV + 40)])
    if cpu['a3'] != P.QB_PREVIEW_BASE + 11:
        fails.append('preview cell 35: %04x' % cpu['a3'])
    oq = tabs['OQPIC'][1]
    tail = [struct.unpack_from('<3h', oq, 6 * i) for i in range(len(oq) // 6 - 2, len(oq) // 6)]
    if tail != [(215, 12, 25753), (-2, 36, 25777)]:
        fails.append('OQ tail %s' % tail)
    if tabs['MAPENTRY'][3] * 64 < 8 + 92 * 255:
        fails.append('mapentry buffer %d B' % (tabs['MAPENTRY'][3] * 64))
    try:
        P.stage_tables(stg + [dict(id='x', map_id=215, base_map=21)], w_new.work)
        fails.append('two stages with map 215 not refused')
    except SystemExit:
        pass
    if P.LAYOUTS[P.LAYOUT].get('stage_codes'):        # S3: own-code stages -> the STGCODE list the lookup reads
        own = stg + [dict(id='own-b', map_id=218, base_map=37, code='zz2', base_code='org50'),
                     dict(id='own-a', map_id=217, base_map=37, code='dwn01', base_code='org50')]
        t2 = P.stage_tables(own, w_new.work)
        st_, b, fl = t2['STGCODE']
        data = bytearray(b)
        LST = 0x0A580000
        for k in range(0, len(data), 4):
            x = struct.unpack_from('<I', data, k)[0]
            if x & 0xFFFF0000 == P.OTB_SELF_BASE:
                struct.pack_into('<I', data, k, LST + (x & 0xFFFF))
        me = memory(w_new, 'EBOOT')
        me.wbulk(LST, bytes(data))
        me.w32(P.slot_va('STGCODE'), LST)
        GAME_MODELS[0x0893585C] = lambda cpu: 0 if cpu.m.read(cpu['a0'], 16).split(b'\0')[0].lower() == \
            cpu.m.read(cpu['a1'], 16).split(b'\0')[0].lower() else 1
        try:
            org = P.vanilla_code_index(w_new.work)['org50'] << 8 if P.LAYOUTS[P.LAYOUT].get('stage_alias') else 0
            for name, want in (('dwn01', 19 | org), ('zz2', 20 | org), ('org50', P.vanilla_code_values(w_new.work)['org50']),
                               ('qqq', -1)):
                m = me.clone()
                m.wbulk(0x0A590000, name.encode() + b'\0')
                cpu, _ = run_x(m, P.CODE_LOOKUP, None, dict(regs, a0=0x0A590000), [(0x088967E0, 0x08896854)])
                if E.s32(cpu['v0']) != want:
                    fails.append('STGCODE lookup %s: %d want %d' % (name, E.s32(cpu['v0']), want))
        finally:
            GAME_MODELS.pop(0x0893585C, None)
        if fl != P.OTB_SELF or st_ != 4:
            fails.append('STGCODE record flags %d stride %d' % (fl, st_))
        try:
            P.stage_tables(own + [dict(id='v', map_id=219, base_map=37, code='org00', base_code='org50')], w_new.work)
            fails.append('a vanilla code not refused')
        except SystemExit:
            pass
    return fails


# ------------------------------------------------------------------ 2.8.9: Battle Tips list move + S3 code lookup
class WMem(CowMem):
    """a CowMem that logs every write (address, length)"""
    def __init__(self, base):
        super().__init__(base)
        self.wlog, self.track = [], False

    def write(self, a, b):
        if self.track:
            self.wlog.append((a, len(b)))
        super().write(a, b)


def part11_tipsmove(w_old, w_new, plant=None):
    """the Battle Tips viewer (marks init FUN_088FC5F8, list build FUN_088FD4C4, seen / opened FUN_088FC3C4 / 378, exit
    FUN_088FC6D0) on random manual_param files: up to 50 rows of the category (bank 0) = the old viewer (count, every
    entry, marks, save-flag bitmap); 85..140 rows = exactly TIPS_CAP entries and no write outside the scene"""
    if not P.LAYOUTS[P.LAYOUT].get('tips_move'):
        return []
    fails = []
    C, D = P.TIPS_CAP, P.TIPS_D
    alloc_new = (0x111A + 28 * C + 3) & ~3
    mo0, mn0 = memory(w_old, 'EBOOT'), memory(w_new, 'EBOOT')
    if plant:
        plant(mn0)
    OBJ, SC, HDR, BM = 0x09700000, 0x09710000, 0x09720000, 0x09730000
    rng = [(0x088FB800, 0x088FE438)]
    GAME_MODELS[0x088F4870] = lambda cpu: 0
    rnd = random.Random(2026)

    def rand_row(cat, rid, bank0):
        r = bytearray(rnd.getrandbits(8) for _ in range(22))
        r[0] = cat
        r[1] = rnd.randrange(0, 16) | (0 if bank0 else rnd.randrange(0, 3) << 4)
        struct.pack_into('<h', r, 2, rid)
        for off in (4, 6, 8, 10):
            struct.pack_into('<h', r, off, -1 if rnd.random() < 0.3 else rnd.randrange(0, 4096))
        for k in range(9):
            if rnd.random() < 0.3:
                r[13 + k] = 0xFF
        return bytes(r)
    try:
        for it in range(70):
            big = it >= 50
            n_in = rnd.randrange(C + 5, C + 60) if big else rnd.randrange(0, 51)
            cats = [16] * n_in + [3] * rnd.randrange(0, 20) + [7] * rnd.randrange(0, 20)
            rnd.shuffle(cats)
            rows = [rand_row(c, i, True) for i, c in enumerate(cats)]
            if big:
                rows = [r[:4] + b'\xff\xff' + r[6:] if r[0] == 16 else r for r in rows]
            bm = bytes(rnd.getrandbits(8) for _ in range(512))
            res = []
            for which, m0 in (('old', mo0), ('new', mn0)):
                if which == 'old' and big:
                    res.append(None)
                    continue
                m = WMem(m0)
                nc = 28
                hdr = bytearray(0x18 + 8 * nc)
                hdr[:4] = b'MANU'
                struct.pack_into('<hh', hdr, 0x10, nc, len(rows))
                for c in range(nc):
                    struct.pack_into('<4h', hdr, 0x18 + 8 * c, c, c & 1, 100 + c, -1)
                m.wbulk(HDR, bytes(hdr) + b''.join(rows))
                for o_, v in ((0, HDR), (4, HDR + 0x18), (8, HDR + 0x18 + 8 * nc), (0x30, SC)):
                    m.w32(OBJ + o_, v)
                m.wbulk(SC, bytes(0x2000))
                m.w32(SC + 4, 16)
                m.w32(0x089D726C, BM)
                m.wbulk(BM, bm)
                rg = regs_random(random.Random(it), dict(sp=SP, a0=OBJ))
                run_x(m, 0x088FC5F8, None, dict(rg), rng, max_steps=2000000)
                if which == 'new':                       # marks init covers all TIPS_CAP marks
                    mk0 = [m.read(SC + P.TIPS_MARK + 4 * i, 4) for i in range(C)]
                    if len(set(mk0)) != 1:
                        fails.append('it %d: marks init left %d of %d marks different' % (
                            it, sum(1 for x in mk0 if x != mk0[0]), C))
                        break
                m.track = True
                run_x(m, 0x088FD4C4, None, dict(rg), rng, max_steps=5000000)
                cnt = struct.unpack('<h', m.read(SC + 0x18, 2))[0]
                eb, mbase, nm = (0x1A, 0x592, 50) if which == 'old' else (0x1A + D, P.TIPS_MARK, C)
                ents = [m.read(SC + eb + 28 * i, 28) for i in range(cnt)]
                marks = [m.read(SC + mbase + 4 * i, 4) for i in range(nm)]
                top = SC + (0x1118 if which == 'old' else alloc_new)
                wl = [(a, n) for a, n in m.wlog if not (SC <= a and a + n <= top) and not (0x09E00000 <= a < 0x0A000000)]
                m.track = False
                r2 = random.Random(it)
                for i in range(cnt):
                    if r2.random() < 0.5:
                        run_x(m, 0x088FC3C4, None, dict(rg, a1=i), rng, max_steps=2000000)
                    if r2.random() < 0.3:
                        run_x(m, 0x088FC378, None, dict(rg, a1=i), rng, max_steps=2000000)
                run_x(m, 0x088FC6D0, None, dict(rg), rng, max_steps=5000000)
                res.append(dict(cnt=cnt, ents=ents, marks=marks, wl=wl, bm=m.read(BM, 512), f16=m.read(SC + 0x16, 2)))
            if fails:
                break
            o, n = res

            def unlocked(r):
                f = struct.unpack_from('<h', r, 4)[0]
                return f == -1 or (bm[f >> 3] >> (f & 7)) & 1
            want = min(sum(1 for r in rows if r[0] == 16 and unlocked(r)), C)
            if n['wl'] or n['cnt'] != want:
                fails.append('it %d: count %d want %d, writes outside %s' % (it, n['cnt'], want, n['wl'][:3]))
                break
            if o is not None and (o['cnt'] != n['cnt'] or o['ents'] != n['ents'] or o['f16'] != n['f16'] or
                                  o['marks'] != n['marks'][:50] or o['bm'] != n['bm']):
                fails.append('it %d: old / new differ (count %d / %d)' % (it, o['cnt'], n['cnt']))
                break
    finally:
        GAME_MODELS.pop(0x088F4870, None)
    return fails


def part12_codes(w_old, w_new, plant=None):
    """S3 (2.8.9): FUN_088967E0 = the old lookup for every vanilla code (case-insensitive) and unknown names (-1);
    with a STGCODE list in RAM, package codes give their values; the battle stage-row site = the old row address for
    values 0..18 and skips the write (jumps past FUN_08ADD2A4) for 19..30 and -1"""
    if not P.LAYOUTS[P.LAYOUT].get('stage_codes'):
        return []
    fails = []
    mo, mn = memory(w_old, 'EBOOT'), memory(w_new, 'EBOOT')
    if plant:
        plant(mn)
    STR, LIST = 0x09740000, 0x09750000

    def strcmp_ci(cpu):
        a = cpu.m.read(cpu['a0'], 16).split(b'\0')[0].lower()
        b = cpu.m.read(cpu['a1'], 16).split(b'\0')[0].lower()
        return 0 if a == b else 1
    GAME_MODELS[0x0893585C] = strcmp_ci
    rng = [(0x088967E0, 0x08896854)]
    van = P.vanilla_code_values({k: v for k, v in w_new.work.items()})
    try:
        ml = mn.clone()
        names = [b'dwn01', b'abc12', b'zz9']
        for i, nm in enumerate(names):
            ml.w32(LIST + 8 * i, LIST + 0x100 + 16 * i)
            ml.w32(LIST + 8 * i + 4, 19 + i)
            ml.wbulk(LIST + 0x100 + 16 * i, nm + b'\0')
        ml.w32(LIST + 8 * len(names), 0)
        ml.w32(P.slot_va('STGCODE'), LIST)
        cases = [(c, v) for c, v in van.items()] + [(c.upper(), v) for c, v in list(van.items())[:3]] + \
            [('org90', -1), ('xyz', -1), ('', -1), ('dwn01', -1)]
        for name, want in cases:
            outs = []
            for m0 in (mo, mn):
                m = m0.clone()
                m.wbulk(STR, name.encode() + b'\0')
                cpu, _ = run_x(m, 0x088967E0, None, regs_random(random.Random(1), dict(a0=STR, sp=SP)), rng)
                outs.append(E.s32(cpu['v0']))
            if outs != [want, want]:
                fails.append('lookup %r: old %d new %d want %d' % (name, outs[0], outs[1], want))
        for name, want in [('dwn01', 19), ('DWN01', 19), ('abc12', 20), ('zz9', 21), ('org50', van['org50']), ('nope', -1)]:
            m = ml.clone()
            m.wbulk(STR, name.encode() + b'\0')
            cpu, _ = run_x(m, 0x088967E0, None, regs_random(random.Random(2), dict(a0=STR, sp=SP)), rng)
            if E.s32(cpu['v0']) != want:
                fails.append('lookup with the list %r: %d want %d' % (name, E.s32(cpu['v0']), want))
    finally:
        GAME_MODELS.pop(0x0893585C, None)
    # the battle stage-row guard
    bo, bn = memory(w_old, 'OVL_BATTLE_APP'), memory(w_new, 'OVL_BATTLE_APP')
    if plant:
        plant(bn)
    for v in list(range(0, 19)) + [19, 25, 30, -1]:
        res = []
        for m0 in (bo, bn):
            regs = regs_random(random.Random(v + 7), dict(v0=v & 0xFFFFFFFF, sp=SP))
            cpu, calls = run_x(m0.clone(), P.STAGE_ROW_SITE, 0x08ADD08C, regs, [(0x08ADD060, 0x08ADD090)])
            res.append([c[2] for c in calls if c[0] == 0x08ADD2A4])
        if 0 <= v <= 18:
            if res[0] != res[1] or not res[1]:
                fails.append('stage value %d: old row %s new %s' % (v, res[0], res[1]))
        elif res[1]:
            fails.append('stage value %d: the new site still writes a row (%s)' % (v, res[1]))
    return fails


def part13_alias(w_old, w_new, plant=None):
    """2.8.10 S3 ALIAS: without stage packages (STGCODE default = empty list) the three lookups = the old ones; with a
    STGCODE list a package code is looked up as its base code: stage controller (battle FUN_08AFFBA4), replay
    description index (FUN_088D5258), per-stage reward record (FUN_088B2410)"""
    if not P.LAYOUTS[P.LAYOUT].get('stage_alias'):
        return []
    fails = []
    STR, LIST, ROW, TBL, G = 0x09740000, 0x09750000, 0x09760000, 0x09770000, 0x09780000
    vidx = P.vanilla_code_index({k: v for k, v in w_new.work.items()})

    def strcmp_ci(cpu):
        a = cpu.m.read(cpu['a0'], 16).split(b'\0')[0].lower()
        b = cpu.m.read(cpu['a1'], 16).split(b'\0')[0].lower()
        return 0 if a == b else 1

    def memcpy(cpu):
        cpu.m.wbulk(cpu['a0'], cpu.m.read(cpu['a1'], cpu['a2']))
        return cpu['a0']
    GAME_MODELS[0x0893585C] = strcmp_ci
    GAME_MODELS[0x08935524] = memcpy
    GAME_MODELS[0x08AFE2AC] = lambda cpu: 0             # controller allocation fails: only its size is compared
    AL = [(P.ALIAS_VA, P.ALIAS_VA + 4 * P.ALIAS_WORDS)]

    def with_list(m):
        for i, (nm, base) in enumerate([(b'dwn01', 'org50'), (b'abc12', 'one00'), (b'thx9', 'thn00')]):
            m.w32(LIST + 8 * i, LIST + 0x100 + 16 * i)
            m.w32(LIST + 8 * i + 4, (19 + i) | vidx[base] << 8)
            m.wbulk(LIST + 0x100 + 16 * i, nm + b'\0')
        m.w32(LIST + 24, 0)
        m.w32(P.slot_va('STGCODE'), LIST)

    def row(m, code, b):
        m.wbulk(ROW, bytes(0x60))
        m.wbulk(ROW + 6, struct.pack('<H', b))
        m.wbulk(ROW + 0x20, code + b'\0')
    try:
        for listed in (False, True):
            mo, mn = memory(w_old, 'EBOOT'), memory(w_new, 'EBOOT')
            if plant:
                plant(mn)
            if listed:
                with_list(mn)
            # ALIASCMP itself
            for a, b, want in ([(b'org50', b'org50', 0), (b'ORG50', b'org50', 0), (b'one00', b'two00', 1), (b'', b'', 0)] +
                               ([(b'dwn01', b'org50', 0), (b'org50', b'DWN01', 0), (b'dwn01', b'one00', 1),
                                 (b'abc12', b'one00', 0), (b'thx9', b'thn00', 0), (b'dwn01', b'dwn01', 0)] if listed else
                                [(b'dwn01', b'org50', 1), (b'dwn01', b'dwn01', 0)])):
                m = mn.clone()
                m.wbulk(STR, a + b'\0')
                m.wbulk(STR + 0x40, b + b'\0')
                cpu, _ = run_x(m, P.ALIAS_VA, None, regs_random(random.Random(3), dict(a0=STR, a1=STR + 0x40, sp=SP)), AL)
                if (cpu['v0'] != 0) != bool(want):
                    fails.append('ALIASCMP(%r, %r) listed=%s: %d want %s' % (a, b, listed, cpu['v0'], want))
            # replay description index FUN_088D5258
            for code, b, same_as in [(b'one00', 0, None), (b'org50', 1, None), (b'thn00', 0, None), (b'xyz', 1, None)] + \
                    ([(b'dwn01', 1, b'org50'), (b'thx9', 0, b'thn00')] if listed else [(b'dwn01', 1, b'xyz')]):
                res = []
                for m0, c_ in ((mo, code), (mn, code)) if same_as is None else ((mo, same_as), (mn, code)):
                    m = m0.clone()
                    row(m, c_, b)
                    cpu, _ = run_x(m, 0x088D5258, None, regs_random(random.Random(4), dict(a0=ROW, sp=SP)),
                                   [(0x088D51D0, 0x088D52AC)] + AL)
                    res.append(E.s32(cpu['v0']))
                if res[0] != res[1]:
                    fails.append('replay index %r (b %d) listed=%s: old %d new %d' % (code, b, listed, res[0], res[1]))
            # per-stage reward record FUN_088B2410
            recs = [b'one00', b'org50', b'thn00']
            for code, want in [(b'org50', 1), (b'one00', 0), (b'zzz', None)] + \
                    ([(b'dwn01', 1), (b'thx9', 2)] if listed else [(b'dwn01', None)]):
                for m0 in (mo, mn):
                    m = m0.clone()
                    m.w32(0x089D72A8, G)
                    m.w32(G + 0xC, len(recs))
                    m.w32(0x089D72B4, TBL)
                    for i, r in enumerate(recs):
                        m.wbulk(TBL + 0x18 * i, r + b'\0')
                    m.wbulk(STR, code + b'\0')
                    cpu, _ = run_x(m, 0x088B2410, None, regs_random(random.Random(5), dict(a0=STR, sp=SP)),
                                   [(0x088B2410, 0x088B24B8)] + AL)
                    got = None if cpu['v0'] == 0 else (cpu['v0'] - TBL) // 0x18
                    w_ = want if m0 is mn or code not in (b'dwn01', b'thx9') else None
                    if got != w_:
                        fails.append('reward record %r listed=%s %s: %s want %s' % (code, listed, 'new' if m0 is mn else 'old', got, w_))
            # stage controller FUN_08AFFBA4 (battle): the allocation size of the chosen controller
            bo, bn = memory(w_old, 'OVL_BATTLE_APP'), memory(w_new, 'OVL_BATTLE_APP')
            if plant:
                plant(bn)
            if listed:
                with_list(bn)

            def ctl(m0, code, b):
                m = m0.clone()
                row(m, code, b)
                cpu, calls = run_x(m, 0x08AFFBA4, None, regs_random(random.Random(6), dict(a0=ROW, sp=SP)),
                                   [(0x08AFFBA4, 0x08B00128)] + AL, max_steps=40000)
                return [c[1] for c in calls if c[0] == 0x08AFE2AC]
            for code, b, base in [(b'one00', 1, None), (b'thn00', 1, None), (b'one00', 0, None), (b'org50', 1, None)] + \
                    ([(b'abc12', 1, b'one00'), (b'thx9', 1, b'thn00'), (b'abc12', 0, b'one00')] if listed else [(b'abc12', 1, b'xyz')]):
                old = ctl(bo, base or code, b)
                new = ctl(bn, code, b)
                if (base or code) in (b'one00', b'thn00') and b and not old:
                    fails.append('stage controller %r: no controller allocated (test not meaningful)' % (base or code))
                if old != new:
                    fails.append('stage controller %r (b %d) listed=%s: old %s new %s' % (code, b, listed, old, new))
    finally:
        GAME_MODELS.pop(0x0893585C, None)
        GAME_MODELS.pop(0x08935524, None)
        GAME_MODELS.pop(0x08AFE2AC, None)
    return fails


ALIAS_PLANTS = [('alias reads value byte 0, not the base index', lambda m: m.w32(P.ALIAS_VA + 4 * 28, asm(['lbu v0,-4(s1)'], 0)[0])),
                ('replay site keeps the plain compare', lambda m: m.w32(0x088D5214, 0x0E24D617))]


TIPS_MOVE_PLANTS = [('tips guard bound 79', lambda m: m.w32(P.TIPS_GUARD, asm(['slti a2,a1,%d' % (P.TIPS_CAP - 1)], 0)[0])),
                    ('tips marks bound left at 50', lambda m: m.w32(P.TIPS_MARK_BOUNDS[0],
                                                                  (m.u32(P.TIPS_MARK_BOUNDS[0]) & 0xFFFF0000) | 50))]
CODE_PLANTS = [('code list read but never scanned', lambda m: m.w32(P.CODE_LOOKUP + 4 * 21, 0)),
               ('stage guard lets value 19 write', lambda m: m.w32(P.STAGE_ROW_SITE, asm(['sltiu t1,v0,20'], 0)[0]))]


SAVE_C_PLANTS = [('scratch block without start values', 'v2.c',
                  '\t\tb = PTR32(g_scratch);\n\t\tsav_start_values(g_scratch, b);\n', '\t\tb = PTR32(g_scratch);\n'),
                 ('REC_MARK64 test dropped', 'v2.c', '\tif (!m || !((*m >> (8 * (owner & 3))) & 0xFFu))\n',
                  '\tif (!m)\n'),
                 ('Records view at 4-byte spacing', 'v2.c', '\t\tU32(g_view, 0x8C * i) = ', '\t\tU32(g_view, 4 * i) = '),
                 ('stop keeps the module function', 'v2.c', '\t\t\tdir[2 + OTP_SLOT_SAVEFN] = g_save_van;\n', '\t\t\t;\n')]
HSB = 0x42000000                                     # host_test_v2.c SB


def part5_save(tmp, w36, plant=None):
    """P3.8 (2.8.5): the module's statistics function p38_stats (host C, `host_test_v2 save`) -> failures"""
    if not P.LAYOUTS[P.LAYOUT].get('save_v2'):
        return []
    reg = registry.build(w36.roster, roster=(RID, 0x2F2EAE84), otab=w36.otab)
    tag = 'save' + ('p%d' % [x[0] for x in SAVE_C_PLANTS].index(plant[0]) if plant else '')
    exe = compile_tree(tmp, tag, plant)
    marks = {35: 1, 36: 1, 40: 4, 61: 2}

    def dir_edit(t):
        i0 = (P.REC_MARK64 - TRI_LO) // 4
        b = bytearray(struct.pack('<16I', *t[i0:i0 + 16]))
        for o in range(35, 64):
            b[o] = marks.get(o, 0)
        t[i0:i0 + 16] = struct.unpack('<16I', b)
    d = os.path.join(tmp, 'sv', tag)
    kv = run_case(exe, d, w36, reg, tri=tri_window(w36, dir_edit=dir_edit))
    blk = lambda o: HSB + 0x400 * (o - 34)                       # noqa: E731
    B = 0x09810000
    cases = [(10, B, 1, P.K_S3W), (-3, B, 0, P.K_S1), (34, B, 2, P.K_S3B), (35, B, 0, P.K_S1), (35, B, 7, P.K_S2),
             (36, B, 2, P.K_S3W), (40, B, 1, P.K_S3B), (61, B, 0, P.K_REC3), (37, B, 0, P.K_S1), (40, B, 3, P.K_S3W),
             (62, B, 0, P.K_S2), (36, B, 0, P.K_S1), (35, B, 0, 0x12345), (0, B + 0x1B58, 0, P.K_TOT),
             (40, B, 0, P.K_INIT), (33, B, 0, P.K_INIT)]
    env = dict(os.environ, XDIR=d, NOREC=',36,', SAVECASES=' '.join('%x,%x,%x,%x' % (o & 0xFFFFFFFF, b, k & 0xFFFFFFFF, kd)
                                                                      for o, b, k, kd in cases))
    r = subprocess.run([exe, 'save'], env=env, capture_output=True, text=True)
    out = r.stdout.splitlines()
    f = []
    head = [ln for ln in out if ln.startswith('save state=')]
    if not head or 'state=2 ' not in head[0] or ' fn=1 ' not in head[0] or 'entry=%08x' % P.ST_VAN in head[0]:
        return ['save function not published: %s (rc %d)' % (head, r.returncode)]
    scr = int(head[0].split('scratch=')[1].split()[0], 16)
    view = int(head[0].split('view=')[1].split()[0], 16)
    blocks = []
    cur = None
    for ln in out:
        if ln.startswith('case '):
            cur = [ln, []]
            blocks.append(cur)
        elif cur is not None and (ln.startswith('S ') or ln.startswith('R ')):
            cur[1].append(ln)
    if len(blocks) != len(cases):
        return ['%d of %d cases ran (rc %d): %s' % (len(blocks), len(cases), r.returncode, out[-3:])]
    van = lambda o, b, k, kd: (b + o * (kd & 0xFFFF) + k * (kd >> 16)) & 0xFFFFFFFF    # noqa: E731
    ST3 = 'w ffffffff ffffffff ffffffff'
    for (o, b, k, kd), (hd, lines) in zip(cases, blocks):
        res = [ln for ln in lines if ln.startswith('R ')][0]
        v = int(res.split()[1], 16)
        sl = [ln for ln in lines if ln.startswith('S ')]
        packed = o in marks and o != 36 and 35 <= o <= 61
        if kd == P.K_TOT:
            want = ['S pkgrec %d' % x for x in (35,)] + ['S r2 35 1', 'S tnorm %08x' % blk(35), 'S tadd %08x %08x' % (
                b, blk(35))]
            want += ['S pkgrec 36']
            for x in (40, 61):
                want += ['S pkgrec %d' % x, 'S r2 %d 1' % x, 'S tnorm %08x' % blk(x), 'S tadd %08x %08x' % (b, blk(x))]
            if sl != want or v != van(o, b, k, kd):
                f.append('totals: %s / want %s' % (sl, want))
        elif kd == P.K_INIT:
            if o < 35:
                if sl or v != van(o, b, k, kd):
                    f.append('init owner %d: %s' % (o, lines))
                continue
            x = blk(o)
            want = ['S r2 %d 1' % o, 'S row1 %08x' % x, 'S row2 %08x' % (x + 200)] + [
                'S blk3 %08x' % (x + 260 + 96 * i) for i in range(3)]
            if sl != want or ('block ' + ST3) not in res:
                f.append('init owner %d: %s / want %s' % (o, lines, want))
        elif o < 35 or kd not in (P.K_S1, P.K_S2, P.K_S3W, P.K_S3B, P.K_REC3):
            if v != van(o, b, k, kd) or sl:
                f.append('owner %d kind %x: %s, want the vanilla %08x' % (o, kd, lines, van(o, b, k, kd)))
        else:
            kk = k if kd in (P.K_S3W, P.K_S3B) and 0 <= k <= 2 else 0
            off = {P.K_S1: 0, P.K_S2: 200, P.K_S3W: 248 + 4 * kk, P.K_S3B: 260 + 96 * kk, P.K_REC3: 0}[kd]
            use = packed and (kd not in (P.K_S3W, P.K_S3B) or 0 <= k <= 2)
            if kd == P.K_REC3:
                wv = ' '.join('%08x' % (0x1000 * o + i) for i in range(3)) if use else 'ffffffff ffffffff ffffffff'
                if v != view or ('view ' + wv) not in res:
                    f.append('Records view owner %d: %s, want view %08x %s' % (o, res, view, wv))
            elif use:
                if v != blk(o) + off:
                    f.append('owner %d kind %x k %d: %08x, want packed %08x' % (o, kd, k, v, blk(o) + off))
            elif v != scr + off or ('scratch+%d %s' % (off, ST3)) not in res:
                f.append('owner %d kind %x k %d: %s, want scratch+%d with the start values' % (o, kd, k, res, off))
    tail = [ln for ln in out if ln.startswith('after entry=')]
    if not tail or tail[0] != 'after entry=%08x' % P.ST_VAN:
        f.append('after stop: %s, want the vanilla entry %08x' % (tail, P.ST_VAN))
    return f


PANEL_C_PLANTS = [('borrowed picture not given back', 'v2.c', '\t\tU32(n, 0x10) = g_pp.saved[k];\n', '\t\t;\n'),
                  ('locked package shown (unlock test dropped)', 'v2.c',
                   '\t\tif (pkg_installed(o) && owner_unlocked(o) && panel_tex(o, scene))\n',
                   '\t\tif (pkg_installed(o) && panel_tex(o, scene))\n')]

GRID_PLANTS = [
    ('vanilla PG_START not 0', lambda m: m.w32(P.MB_TABLE + 4 * P.HK_PG_START, 1)),
    ('H_END compares with PG_START', lambda m: m.w32(P.MB_HEND + 8, (m.u32(P.MB_HEND + 8) & 0xFFFF0000) |
                                                     4 * P.HK_PG_START)),
    ('trampoline T_FRAME_A reads the INIT entry', lambda m: m.w32(P.tramp_va('T_FRAME_A') + 8,
                                                                  (m.u32(P.tramp_va('T_FRAME_A') + 8) & 0xFFFF0000) |
                                                                  4 * P.HK_INIT)),
    ('MARK_ORIG returns past the prologue', lambda m: m.w32(P.MB_MARK + 8, asm(['j 0x%08x' % (P.G_MARK + 12)],
                                                                              P.MB_MARK + 8)[0])),
]


ASM_PLANTS = [  # (name, function patching the 2.8.0 memory)
    ('H_PIC loads lhu (unsigned)', lambda m: m.w32(P.H_PIC + 16, (m.u32(P.H_PIC + 16) & 0x03FFFFFF) | 0x25 << 26)),
    ('NAMEH bound 35 dropped for the copy path', lambda m: m.w32(P.NAMEH + 4 * 5, 0)),
    ('PARTY_FRAME reads +2', lambda m: m.w32(0x08B2C628, m.u32(0x08B2C628) | 2)),
    ('slot default of T12 wrong', lambda m: m.w32(P.slot_va('T12'), P.slot_default('T12') + 8)),
    ('OQ_BUILD skips the terminator test', lambda m: m.w32(P.OQ_BUILD + 4 * 12, 0)),
]


def main():
    global FROZEN
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--layout', default=P.LATEST, choices=sorted(P.LAYOUTS),
                    help='engine package layout (2.8.0 = the frozen P3.3 package with module extra/p3/; 2.8.1 = P3.4 '
                         'with module extra/p31/)')
    a = ap.parse_args()
    P.use(a.layout)
    FROZEN = {'2.8.0': 'p3', '2.8.1': 'p31', '2.8.2': 'p32', '2.8.3': 'p36', '2.8.4': 'p37', '2.8.5': 'p38', '2.8.6': 'p39', '2.8.7': 'p40', '2.8.8': 'p41', '2.8.9': 'p42', '2.8.10': 'p43', '2.9.0': 'p44'}[a.layout]
    print('layout %s, module folder extra/%s/' % (a.layout, FROZEN))
    sora, tf, t35, t36 = src('sora'), src('testfighter'), src('test35'), src('test36')
    w_old = World([sora, tf], False)
    w_new = World([sora, tf], a.layout)
    w_36 = World([sora, tf, t35, t36], a.layout)
    check('worlds: no installer errors (owners 33, 34; 35 / 36 = Phase 3 refusals only)', not w_old.errors and
          not w_new.errors, w_old.errors + w_new.errors)
    tmp = tempfile.mkdtemp(prefix='xtra_p33_')
    try:
        res, plants = part1(tmp, w_new, w_36)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('part 2: game code (mips_emu), engine 2.7.0 words vs 2.8.0 words')
    f = part2(w_old, w_new, w_36)
    check('every changed site / helper: slot defaults = 2.7.0 for owners 0..63 (+64, 200, 255); module copies = '
          'the 2.7.0 code on 64-row tables', not f, f[:3])
    f = part2_walker(w_old, w_new, w_36)
    check('P3.4 unlock walker: 2.7.0 lists = 2.8.0 lists (slot default, 120 flag sets); on the copy with owners 35 / '
          '36 = the 2.7.0 walker on the same long table, never more than 35 entries, nothing past the buffer', not f, f[:3])
    f = part2_chrp(w_old, w_new)
    check('P3.4 chrp loader: 34 rows = 2.7.0; 36 rows cut to 34 on the static buffer (nothing past it); the whole '
          'chunk in a module buffer', not f, f[:3])
    if 'OBJENTRY' in P.SLOT:
        f = part2_objentry(w_old, w_new)
        check('P3.9 objentry loader: archive / disc 1194 rows and no member = 2.7.0; 1200 rows cut to 1194 on the static '
              'buffer (nothing past it); 1500 rows whole in a module buffer', not f, f[:3])
    if 'EQPM' in P.SLOT:
        f = part2_eqpm(w_old, w_new)
        check('P3.9 eqpm loader: 128 rows = 2.7.0; 130 rows cut to 128 on the static buffer (nothing past it); the '
              'whole chunk in a module buffer', not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('save_v2'):
        f = part2_saves_r2()
        check('P3.8 packed save PKG_REC: sora + tf = 2.8.4 for every owner / fake save; owners 35 / 36 / 40: record at '
              'r2_rec, statistics zeroed by RESET2, slots [cap, 23] re-received', not f, f[:3])
        f = part2_stats(w_old, w_new)
        check('P3.8 statistics sites (battle rows, totals, S3 blocks, course result, Records) + R2PTR / RESET2: no '
              'module = old result for owners -3..63 / 200; module model: < 35 the same, packed owners = the old code '
              'on their rows copied in place, others the scratch block', not f, f[:3])
    f = part2_saves()
    check('save code: GET_RECORD / PKG_REC and OQ has-record = 2.7.0 on every fake save, owners -3..63; owner 40 '
          'with a mark set up in slot 17', not f, f[:3])
    part3(w_new, w_36)
    if P.GRID_ON:                                   # P3.5 (layout 2.8.2): grid page 2
        print('part 4: grid page 2 (P3.5)')
        f = part4_installer(w_36)
        check('GRID record = GRD1 rows + page 2 (Chaos, 35, 36); UNLOCK + Chaos; PG_END 34; row bounds 37', not f, f)
        f = part4_grid(w_old, w_36)
        check('builder page 1 = 2.7.0 (6 modes x 2 lists); page 2 rows 34.. (Chaos in modes 1 / 3); trampolines reach '
              'their game function with every argument; mark detour = 2.7.0', not f, f[:3])
        tmpg = tempfile.mkdtemp(prefix='xtra_p35_')
        try:
            f = part4_module(tmpg, w_36)
            check('module grid wrappers (host C): init list + page, L / R fresh presses, busy grid, edge wrap, cursor '
                  'memory, start page, link play, random from every page, mark bit', not f, f[:3])
            f = part4_panel(tmpg, w_36)
            if 'PANELTEX' in P.SLOT:
                check('module panel page (host C, P3.6): R -> page 2 = Feral Chaos (when unlocked) + owners 34-36 with '
                      'their faces, lit by the item mask, held R no flip, L back = own pictures + the game\'s build',
                      not f, f[:3])
                for pl in PANEL_C_PLANTS:
                    try:
                        caught = bool(part4_panel(tmpg, w_36, plant=pl))
                    except subprocess.CalledProcessError:
                        caught = True
                    OK_PANEL.append((pl[0], caught))
            gplants = []
            for k, pl in enumerate(GRID_C_PLANTS):
                try:
                    gplants.append((pl[0], bool(part4_module(tmpg, w_36, plant=(pl[0], pl[1], pl[2], pl[3])))))
                except subprocess.CalledProcessError:
                    gplants.append((pl[0], True))
        finally:
            shutil.rmtree(tmpg, ignore_errors=True)
    splants = []
    if P.LAYOUTS[P.LAYOUT].get('save_v2'):          # P3.8 (layout 2.8.5): the module's statistics function
        print('part 5: packed-save statistics (P3.8)')
        tmps = tempfile.mkdtemp(prefix='xtra_p38_')
        try:
            f = part5_save(tmps, w_36)
            check('module statistics function (host C): published in SAVEFN, owners < 35 / unknown kinds = the vanilla '
                  'formula, packed owners = their block, the rest a scratch block with start values, totals add the '
                  'package rows, start values for a new block, Records view, stop puts ST_VAN back', not f, f[:3])
            for pl in SAVE_C_PLANTS:
                try:
                    splants.append((pl[0], bool(part5_save(tmps, w_36, plant=pl))))
                except subprocess.CalledProcessError:
                    splants.append((pl[0], True))
        finally:
            shutil.rmtree(tmps, ignore_errors=True)
    if P.LAYOUTS[P.LAYOUT].get('records'):          # P3.7 (layout 2.8.6): the Records list
        print('part 6: Records list (P3.7)')
        f = part6_records(w_old, w_new)
        check('Records list for 64 (mips_emu): sort = old on 1..32 entries; 33 / 61 / 64 sorted, registers kept, '
              'nothing past the scene; builder = table + REC_LIST, walker cap 64; ctor memsets inside', not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('tips_bank'):        # item 2b (layout 2.8.6): Battle Tips text bank
        f = part7_tips(w_old, w_new)
        check('Battle Tips row copy (mips_emu): bank 0 = old entry for 200 random rows; banks 1-15 = byte + 256 x bank, '
              'sub-list = low nibble, 0xFF pages skipped', not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('jukebox'):          # P3.7 (layout 2.8.6): the Jukebox voice-load array
        f = part8_jukebox(w_old, w_new)
        check('Jukebox voice-load loop (mips_emu): vanilla T9 table = the old calls (stop at its end); 64-row copy '
              'loads owners 40 / 61 into entries 40 / 61', not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('stages'):           # S1 (layout 2.8.7): the stage tables
        f = part9_stages(w_old, w_new)
        check('S1 stage tables (mips_emu): map-table reads + previews = old for cells 0..34; QBDESC block for 35..63; '
              'mapentry loader 168 / 169 rows = old, 170 static cut to 169, module buffer 200 whole / 300 cut to 255',
              not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('stages'):           # S2: the installer's stage records
        f = part10_stages(w_new)
        check('S2 stage records (mips_emu): mask bit 34, cell 35 -> map 215 (3 variants), cell 11 -> 37, preview of '
              'the base cell, OQ row + end, mapentry buffer 255 rows, a map id twice refused', not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('tips_move'):        # 2.8.9: Battle Tips list for TIPS_CAP
        f = part11_tipsmove(w_old, w_new)
        check('Battle Tips list for %d (mips_emu): <= 50 rows = old viewer (entries, marks, save flags); 85..140 rows '
              '= exactly %d entries, nothing written past the scene' % (P.TIPS_CAP, P.TIPS_CAP), not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('stage_codes'):      # S3 (2.8.9)
        f = part12_codes(w_old, w_new)
        check('S3 code lookup (vanilla codes / unknown = old; STGCODE list values) + stage-row guard (0..18 = old, '
              'package codes / -1 skip)', not f, f[:3])
    if P.LAYOUTS[P.LAYOUT].get('stage_alias'):      # 2.8.10
        f = part13_alias(w_old, w_new)
        check('2.8.10 stage-code ALIAS (mips_emu): ALIASCMP, replay index, reward record, stage controller = old without '
              'a list; package codes behave as their base code with a STGCODE list', not f, f[:3])
    print('planted bugs')
    if P.LAYOUTS[P.LAYOUT].get('stage_alias'):
        for name, fn in ALIAS_PLANTS:
            try:
                f = part13_alias(w_old, w_new, plant=fn)
            except (RuntimeError, AssertionError) as ex:
                f = [str(ex)]
            check('plant (alias) %-41s caught' % name, bool(f))
    if P.LAYOUTS[P.LAYOUT].get('tips_move'):
        for name, fn in TIPS_MOVE_PLANTS:
            try:
                f = part11_tipsmove(w_old, w_new, plant=fn)
            except (RuntimeError, AssertionError) as ex:
                f = [str(ex)]
            check('plant (tips move) %-37s caught' % name, bool(f))
    if P.LAYOUTS[P.LAYOUT].get('stage_codes'):
        for name, fn in CODE_PLANTS:
            try:
                f = part12_codes(w_old, w_new, plant=fn)
            except (RuntimeError, AssertionError) as ex:
                f = [str(ex)]
            check('plant (codes) %-41s caught' % name, bool(f))
    if P.LAYOUTS[P.LAYOUT].get('stages'):
        f = part10_stages(w_new, plant=lambda m: m.w32(P.QB_MAPT[1][2], 0x8CA50000))
        check('plant (stages) %-40s caught' % 'map lookup without the 0x164 offset', bool(f))
        for name, fn in STAGE_PLANTS:
            try:
                f = part9_stages(w_old, w_new, plant=fn)
            except (RuntimeError, AssertionError) as ex:
                f = [str(ex)]
            check('plant (stages) %-40s caught' % name, bool(f))
    if P.LAYOUTS[P.LAYOUT].get('jukebox'):
        for name, fn in JUKE_PLANTS:
            try:
                f = part8_jukebox(w_old, w_new, plant=fn)
            except (RuntimeError, AssertionError) as ex:
                f = [str(ex)]
            check('plant (Jukebox) %-39s caught' % name, bool(f))
    if P.LAYOUTS[P.LAYOUT].get('tips_bank'):
        for name, fn in TIPS_PLANTS:
            check('plant (tips) %-42s caught' % name, bool(part7_tips(w_old, w_new, plant=fn)))
    if P.LAYOUTS[P.LAYOUT].get('records'):
        for name, fn in REC_PLANTS:
            try:
                f = part6_records(w_old, w_new, plant=fn)
            except (RuntimeError, AssertionError) as ex:
                f = [str(ex)]
            check('plant (Records) %-39s caught' % name, bool(f))
    for name, caught in splants:
        check('plant (save C) %-40s caught' % name, caught)
    for name, caught in plants:
        check('plant (module) %-40s caught' % name, caught)
    for name, fn in ASM_PLANTS:
        try:
            f = part2(w_old, w_new, w_36, plant=fn)
        except RuntimeError as ex:                  # e.g. a loop that never ends = caught
            f = [str(ex)]
        check('plant (words) %-41s caught' % name, bool(f))
    if 'UNLOCK' in P.SLOT:
        f = part2_walker(w_old, w_new, w_36, plant=lambda m: m.w32(P.slot_va('UNLOCK'), P.slot_default('UNLOCK') + 20))
        check('plant (words) %-41s caught' % 'unlock slot default one row off', bool(f))
    if 'CHRP' in P.SLOT:
        f = part2_chrp(w_old, w_new, plant=lambda m: m.w32(P.CHRP_DST + 4 * 6, asm(['sltiu t4,t3,37'], 0)[0]))
        check('plant (words) %-41s caught' % 'chrp clamp at 36 rows', bool(f))
    if P.LAYOUTS[P.LAYOUT].get('save_v2'):
        f = part2_saves_r2(lambda s: s.replace('slti t2,s3,0x17', 'slti t2,s3,0x1'))
        check('plant (words) %-41s caught' % 'packed save keep rule dropped', bool(f))
    if P.LAYOUTS[P.LAYOUT].get('save_v2'):
        for name, fn in STAT_PLANTS:
            try:
                f = part2_stats(w_old, w_new, plant=fn)
            except (RuntimeError, AssertionError) as ex:
                f = [str(ex)]
            check('plant (words) %-41s caught' % name, bool(f))
    f = part2_saves(lambda s: s.replace('sltiu t0,a0,64', 'sltiu t0,a0,36'))
    check('plant (words) %-41s caught' % 'PKG_REC bound left at 36', bool(f))
    if 'OBJENTRY' in P.SLOT:
        i = [k for k, ln in enumerate(P.objentry_loader()) if ln.startswith('or a2,t1,zero')][-1]   # the clamp
        n_lab = len([ln for ln in P.objentry_loader()[:i] if ln.endswith(':')])
        f = part2_objentry(w_old, w_new, plant=lambda m: m.w32(P.OBJ_LOADER + 4 * (i - n_lab), 0))
        check('plant (words) %-41s caught' % 'objentry size clamp dropped', bool(f))
    if 'EQPM' in P.SLOT:
        f = part2_eqpm(w_old, w_new, plant=lambda m: m.w32(P.EQPM_LOADER + 4 * 14, asm(['sltiu t4,t3,140'], 0)[0]))
        check('plant (words) %-41s caught' % 'eqpm clamp at 139 rows', bool(f))
    for name, caught in OK_PANEL:
        check('plant (panel C) %-39s caught' % name, caught)
    if P.GRID_ON:
        for name, caught in gplants:
            check('plant (grid C) %-40s caught' % name, caught)
        for name, fn in GRID_PLANTS:
            try:
                f = part4_grid(w_old, w_36, plant=fn)
            except RuntimeError as ex:
                f = [str(ex)]
            check('plant (grid) %-42s caught' % name, bool(f))
    print('P3.3 host test: %d/%d PASS' % (sum(OK), len(OK)))
    return 0 if all(OK) else 1


if __name__ == '__main__':
    sys.exit(main())
