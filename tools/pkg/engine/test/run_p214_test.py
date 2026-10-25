"""P2.14 host test (notes/phase2/P2.14-picture-pool.md): the bigger menu picture pool = the frozen engine 2.7.0 module
(tools/pkg/engine/extra/pool/) + the FUN_088CE968 words (tools/pkg/engine/patches/p214_pool.py), no emulator, no ISO
written.

  python3 -I tools/pkg/engine/test/run_p214_test.py [ISO]    (ISO default = the frozen oracle, READ ONLY: only its
                                                             PACKAGE_INFO.BIN rows / PACKAGE.BIN size, for EXTRA.IDX)
Part 1, module (C, x86-64, host_test_v2.c; extra/pool/ copied under the build names): pool_state / pool_extra /
pool_nodes / pool_bytes, the published POOL_HEAD / POOL_LAST words and the chain block itself, per case: live (the
disc carries the 2.7.0 words), no hook (clean FUN_088CE968 words: nothing allocated), no XSTB (R4 words), REG word
taken, no memory, registry missing / refused (the pool does not depend on the registry), two rows.
Part 2, game code (mips_emu on the clean EBOOT + the patch words; the REAL menu-manager code): FUN_088CE968 (boot set-
up, its heap / memset / task calls mocked), FUN_088DAE0C + FUN_088D01E4 (picture loads: take from the ring),
FUN_088D0A1C + FUN_088D0370 (release one / a whole group: back into the ring), FUN_088DE1A8 / FUN_088DE1E8 (refcount
and group test). The chain block from part 1's live case is loaded at its own 32-bit address.
  * POOL_HEAD 0: the patched set-up leaves the manager's memory byte-identical to the clean code (vanilla ring, 270).
  * 2.7.0 chain: one closed ring of 270 + 256 nodes, the game's 270 objects first, every object distinct and zero.
  * every load / release sequence (fill to empty and past it, release all, random mixes, group unloads, a failed
    texture load that puts its object back) gives exactly the objects a Python model of the ring predicts; vanilla
    stays 270 (the 271st FUN_088D01E4 load writes through a NULL object = the P2.9 crash), 2.7.0 holds 526.
Planted bugs (each must be caught): module: objects not zeroed, POOL_LAST not published, chain one node short, the
hook-word check dropped, POOL_HEAD at the wrong word; EBOOT words: the chain's last next not written, branch
inverted, head = chain instead of node 1, a hook pointer not cleared. Exit 0 = all PASS. Writes only its temp dir.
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
import install_engine as ie  # noqa: E402
import isolib as iso  # noqa: E402
import mips_emu as E  # noqa: E402
import p214_pool as PP  # noqa: E402
import registry  # noqa: E402
import run_host_test_v2 as hv2  # noqa: E402
import xidx  # noqa: E402

FROZEN = 'pool'
N_EXTRA, N_GAME, OBJ = 256, 270, 20
MGR = 0x08B87E7C                         # *(u32)0x089D7830 (static menu manager)
P_MGR = 0x089D7830
HEAD, TAIL, HOOK_A, HOOK_F, HOOK_X = MGR + 0x1095C, MGR + 0x10960, MGR + 0x10968, MGR + 0x1096C, MGR + 0x10964
NODE1, OBJ1, LASTNEXT = MGR + 0x3AF5 * 4, MGR + 0x3D11 * 4, MGR + 0x3D10 * 4
TLIST, TTAIL, TCOUNT = MGR + 0xEBC8, MGR + 0xEBCC, MGR + 0xEBD0
POOL_HEAD, POOL_LAST = PP.POOL_HEAD, PP.POOL_LAST
FUNCS = {'init': (0x088CE968, 0x088CED34), 'load': (0x088DAE0C, 0x088DAFC8), 'load2': (0x088D01E4, 0x088D0370),
         'rel': (0x088D0A1C, 0x088D0B2C), 'unload': (0x088D0370, 0x088D0608), 'dec': (0x088DE1A8, 0x088DE1E8),
         'grp': (0x088DE1E8, 0x088DE224)}
HOLDER, STACK = 0x09500000, 0x09F00000
F_MEMSET, F_TEX = 0x08935828, 0x088DE0E8
RET = {0x08882118: 0x09100000, 0x0885C40C: 0x09200000, 0x0885C6CC: 0x09300000, 0x08882274: 0x09400000,
       0x088823C4: 0, 0x088DB10C: 0, 0x08870B10: 0, 0x088DE050: 0, 0x0887D60C: 0}
OK = []


def check(name, ok, detail=''):
    print('  %-74s %s%s' % (name, 'PASS' if ok else 'FAIL', '' if ok or not detail else '  (%s)' % detail))
    OK.append(bool(ok))
    return ok


# ---------------------------------------------------------------- part 1: the module (C on the host)
C_PLANTS = [('objects not zeroed', 'v2.c', '\t\tobjs[i] = 0;                    /* the game zeroes its own 270 objects in FUN_088CE968 */\n',
             '\t\t;\n', 'live'),
            ('POOL_LAST not published', 'v2.c', '\t*pl = PTR32(&nodes[2 * (POOL_EXTRA - 1)]);\n', '', 'live'),
            ('chain one node short', 'v2.c', '\t\tnodes[2 * i + 1] = i + 1 < POOL_EXTRA ? PTR32(&nodes[2 * i + 2]) : 0;',
             '\t\tnodes[2 * i + 1] = i + 2 < POOL_EXTRA ? PTR32(&nodes[2 * i + 2]) : 0;', 'live'),
            ('hook-word check dropped', 'v2.c', '\tif (!w0 || !w1 || *w0 != POOL_SITE_W0 || *w1 != POOL_SITE_W1)\n',
             '\tif (!w0 || !w1)\n', 'no_hook'),
            ('POOL_HEAD at the wrong word', 'v2.c', '#define POOL_HEAD_VA (XSTB_VA + 0x28)',
             '#define POOL_HEAD_VA (XSTB_VA + 0x30)', 'live')]


def compile_tree(tmp, tag, plant=None):
    ex, te = hv2.frozen_tree(os.path.join(tmp, tag), FROZEN)
    if plant:
        p = os.path.join(ex, plant[1])
        s = open(p).read()
        if s.count(plant[2]) != 1:
            raise SystemExit('plant %s: text not found once in %s' % (plant[0], plant[1]))
        open(p, 'w').write(s.replace(plant[2], plant[3]))
    exe = os.path.join(tmp, tag, 'host_test_v2')
    cmd = ['gcc', '-O1', '-w' if plant else '-Wall', '-DHOST_TEST', '-DENGINE_V2', '-I', ex, '-o', exe,
           os.path.join(te, 'host_test_v2.c')]
    if not plant:
        cmd.insert(3, '-Wextra')
    subprocess.run(cmd, check=True)
    return exe


def run_case(exe, d, site, eb_words, reg, idx, disc, env=None):
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(d)
    w, t = hv2.windows()
    if eb_words is not None:
        w = eb_words(list(w))
    open(os.path.join(d, 'eboot.bin'), 'wb').write(struct.pack('<128I', *w))
    open(os.path.join(d, 'tri.bin'), 'wb').write(struct.pack('<576I', *t))
    open(os.path.join(d, 'poolsite.bin'), 'wb').write(struct.pack('<18I', *site))
    if reg is not None:
        open(os.path.join(d, 'EXTRA.REG'), 'wb').write(reg)
    if idx is not None:
        open(os.path.join(d, 'EXTRA.IDX'), 'wb').write(idx)
        open(os.path.join(d, 'PACKAGE_INFO.BIN'), 'wb').write(disc['info'])
        open(os.path.join(d, 'PACKAGE.BIN.size'), 'w').write(str(disc['pkg_size']))
    out = subprocess.run([exe], env=dict(os.environ, XDIR=d, **(env or {})), capture_output=True, text=True,
                         check=True).stdout.splitlines()
    kv = dict(p.split('=', 1) for p in out[0].split())
    pl = [ln for ln in out if ln.startswith('pool ')]
    kv.update(dict(p.split('=', 1) for p in pl[0].split()[1:]) if pl else {'state': None})
    mem = [ln for ln in out if ln.startswith('poolmem')][0].split()[1:]
    kv['mem'] = [int(x, 16) for x in mem]
    return kv


def chain_ok(kv):
    """the published chain: nodes[i] = {objs + 20 i, next node} (last next 0), objects zero"""
    if kv.get('state') != '2':
        return False, 'state %s' % kv.get('state')
    nodes, mem = int(kv['nodes'], 16), kv['mem']
    if int(kv['bytes']) != N_EXTRA * 28 or len(mem) != N_EXTRA * 7 or int(kv['extra']) != N_EXTRA:
        return False, 'size'
    if int(kv['head'], 16) != nodes or int(kv['last'], 16) != nodes + 8 * (N_EXTRA - 1):
        return False, 'head %s last %s' % (kv['head'], kv['last'])
    objs = nodes + 8 * N_EXTRA
    for i in range(N_EXTRA):
        if mem[2 * i] != objs + OBJ * i:
            return False, 'node %d object' % i
        if mem[2 * i + 1] != (nodes + 8 * (i + 1) if i + 1 < N_EXTRA else 0):
            return False, 'node %d next' % i
    if any(mem[2 * N_EXTRA:]):
        return False, 'objects not zero'
    return True, ''


def part1(tmp, disc):
    print('part 1: engine 2.7.0 module (host C, frozen extra/pool/)')
    rows = ie.rows_from_file(os.path.join(HERE, 'p14_rows.json'), disc['rows'])
    good = [dict(hash=r['hash'], sector=r['sector'], size=r['size'], override=r['override'], path=r['path']) for r in rows]
    sora = registry.load_source(os.path.join(ROOT, 'tools/dlc/registry/sora.json'))
    tf = registry.load_source(os.path.join(ROOT, 'tools/dlc/registry/testfighter.json'))
    abi = 0x2F2EAE84
    reg_a, idx_a = registry.build([sora], roster=(0x5EC0FFEE, abi)), xidx.build(good, 0x5EC0FFEE)
    patched = PP.site_words()
    clean = list(PP.CLEAN)
    r4 = hv2.windows('r4')[0]

    def taken(w):
        w[(POOL_HEAD - 0x089A8B00) // 4] = 0x12345678
        return w
    cases = [  # name, site words, eboot window edit, reg, idx, env, expected pool state
        ('live', patched, None, reg_a, idx_a, None, '2'),
        ('no_hook', clean, None, reg_a, idx_a, None, '-2'),
        ('no_xstb', patched, lambda w: list(r4), reg_a, idx_a, None, '-1'),
        ('taken', patched, taken, reg_a, idx_a, None, '-3'),
        ('no_memory', patched, None, reg_a, idx_a, {'NOMEM': 'xtra_pool'}, '-4'),
        ('registry_missing', patched, None, None, idx_a, None, '2'),
        ('registry_refused', patched, None, reg_a, xidx.build(good, 0x0BADF00D), None, '2'),
        ('two_rows', patched, None, registry.build([sora, tf], roster=(7, abi)), xidx.build(good, 7), None, '2'),
    ]
    exe = compile_tree(tmp, 'on')
    res = {}
    for name, site, ebw, reg, idx, env, want in cases:
        kv = run_case(exe, os.path.join(tmp, 'case', name), site, ebw, reg, idx, disc, env)
        res[name] = kv
        if want == '2':
            ok, why = chain_ok(kv)
        else:
            w0 = ebw(list(hv2.windows()[0])) if ebw else hv2.windows()[0]   # the disc words stay as they were
            ok = kv.get('state') == want and kv['bytes'] == '0' and \
                (int(kv['head'], 16), int(kv['last'], 16)) == (w0[(POOL_HEAD - 0x089A8B00) // 4],
                                                               w0[(POOL_LAST - 0x089A8B00) // 4])
            why = 'state %s bytes %s head %s' % (kv.get('state'), kv['bytes'], kv['head'])
        if name == 'registry_refused':
            ok = ok and kv['reg_state'] == '-9'
        if name == 'live':
            ok = ok and kv['reg_state'] == '2' and kv['stub_state'] == '2' and \
                kv['size'] in ('0x190', '0x1a0') and kv['v2_step'] == '6'
        check('module %-18s pool_state %-3s (want %s) reg %s stubs %s' % (
            name, kv.get('state'), want, kv['reg_state'], kv['stub_state']), ok, why)
    plants = []
    for k, pl in enumerate(C_PLANTS):
        name, _, _, _, case = pl
        exe_p = compile_tree(tmp, 'plant%d' % k, pl)
        c = [x for x in cases if x[0] == case][0]
        kv = run_case(exe_p, os.path.join(tmp, 'case', 'plant%d' % k), c[1], c[2], c[3], c[4], disc, c[5])
        plants.append((name, case, kv))
    return res, plants


# ---------------------------------------------------------------- part 2: the real game code in mips_emu
def eboot_image(site_lines=None):
    clean, base = PP.clean_eboot()
    data = bytearray(clean)
    for i, w in enumerate(PP.site_words(site_lines) if site_lines != 'clean' else PP.CLEAN):
        struct.pack_into('<I', data, PP.SITE_LO + 4 * i - base, w)
    return bytes(data), base


class Game:
    def __init__(self, img, chain=None):
        data, base = img
        self.m = E.Mem()
        self.m.write(MGR, b'\xEE' * 0x10970)     # stale words (as if a scene had run): the set-up must write all it owns
        for lo, hi in FUNCS.values():
            self.m.write(lo, data[lo - base:hi - base])
        self.code = list(FUNCS.values())
        self.m.w32(P_MGR, MGR)
        self.fail_tex = set()       # FUN_088DE0E8 calls (by count) that fail
        self.ntex = 0
        self.null_write = False
        if chain:
            nodes, words = chain
            for i, w in enumerate(words):
                self.m.w32(nodes + 4 * i, w)
            self.m.w32(POOL_HEAD, nodes)
            self.m.w32(POOL_LAST, nodes + 8 * (N_EXTRA - 1))

    def hook(self, t, cpu, kind):
        if t == F_MEMSET:
            a, v, n = cpu['a0'], cpu['a1'] & 0xFF, cpu['a2']
            self.m.write(a, bytes([v]) * n)
            return a
        if t == F_TEX:              # FUN_088DE0E8(obj, data, size, param4, id, group): the texture copy
            obj = cpu['a0']
            if obj == 0:
                self.null_write = True     # the real function writes *obj first: the P2.9 crash
                raise RuntimeError('NULL picture object')
            self.ntex += 1
            if self.ntex in self.fail_tex:
                return 0
            self.m.write(obj + 4, struct.pack('<HHH', 1, cpu['a3'] & 0xFFFF, cpu['t0'] & 0xFFFF))
            self.m.write(obj + 10, bytes([cpu['t1'] & 0xFF]))
            self.m.w32(obj, 0x0A000000 + self.ntex)     # texture handle
            return 1
        if t in RET:
            return RET[t]
        raise RuntimeError('unexpected game call 0x%08x' % t)

    def call(self, fn, **regs):
        cpu = E.CPU(self.m, self.code, self.hook)
        cpu['sp'] = STACK
        saved = {}
        for i, r in enumerate(('s0', 's1', 's2', 's3', 's4', 's5', 's6', 's7', 'fp')):
            cpu[r] = 0x5A5A0000 + i
            saved[r] = cpu[r]
        for k, v in regs.items():
            cpu[k] = v
        v0 = cpu.call(FUNCS[fn][0], max_steps=5000000)
        if not (all(cpu[r] == saved[r] for r in saved) and cpu['sp'] == STACK):
            raise RuntimeError('%s: callee-saved registers / sp not restored' % fn)
        return v0

    def init(self):
        return self.call('init', a0=MGR)

    def load(self, ident, group):
        """FUN_088DAE0C(holder, data, size, param4, id): -> object or 0"""
        self.m.w32(HOLDER + 0x10, 0)
        ok = self.call('load', a0=HOLDER, a1=0x09600000, a2=0x100, a3=0xFFFF, t0=ident)
        return self.m.u32(HOLDER + 0x10) if ok else 0

    def load2(self, ident, group):
        """FUN_088D01E4(manager, group, data, size, id): -> object (list tail) or 0 when the load failed"""
        before = self.m.u32(TTAIL)
        n = self.m.u32(TCOUNT)
        self.call('load2', a0=MGR, a1=group, a2=0x09600000, a3=0x100, t0=ident)
        if self.m.u32(TCOUNT) == n:
            return 0
        t = self.m.u32(TTAIL)
        assert t != before
        return t

    def release(self, obj):
        self.call('rel', a0=MGR, a1=obj)

    def unload(self, group):
        self.call('unload', a0=MGR, a1=group, a2=0)

    def ring(self):
        """walk the ring from head: -> (node addresses in order, objects) until it returns to head"""
        h = self.m.u32(HEAD)
        nodes, objs, n = [], [], h
        while True:
            nodes.append(n)
            objs.append(self.m.u32(n))
            n = self.m.u32(n + 4)
            if n == h or n == 0 or len(nodes) > 5000:
                break
        return nodes, objs, n == h


class Model:
    """the ring as the game uses it: FIFO over fixed nodes; alloc reads head (0 when empty) and always advances"""
    def __init__(self, objs):
        self.slot = list(objs)
        self.h = self.t = 0

    def alloc(self):
        o = self.slot[self.h]
        self.slot[self.h] = 0
        self.h = (self.h + 1) % len(self.slot)
        return o

    def free(self, o):
        self.slot[self.t] = o
        self.t = (self.t + 1) % len(self.slot)


def game_cases(chain, label, site_lines=None, quiet=False):
    """-> list of failed sub-checks (a game-code run that stops on an unexpected call / bad state counts as one)"""
    bad = []
    try:
        return game_cases_(chain, label, site_lines, quiet, bad)
    except (RuntimeError, AssertionError) as ex:
        bad.append('run stopped: %s' % ex)
        if not quiet:
            check('%sgame code runs to the end' % label, False, str(ex))
        return bad


def game_cases_(chain, label, site_lines, quiet, bad):

    def chk(name, ok, detail=''):
        if not ok:
            bad.append(name)
        if not quiet:
            check('%s%s' % (label, name), ok, detail)
    n_total = N_GAME + (N_EXTRA if chain else 0)
    # A. set-up: vanilla equivalence (POOL_HEAD 0) or the spliced ring
    g = Game(eboot_image(site_lines), chain)
    try:
        v0 = g.init()
    except RuntimeError as ex:
        chk('set-up FUN_088CE968 runs', False, str(ex))
        return bad
    if not chain:
        ref = Game(eboot_image('clean'))
        ref.init()
        same = g.m.read(MGR, 0x10970) == ref.m.read(MGR, 0x10970)
        chk('POOL_HEAD 0: manager memory byte-identical to the clean set-up', same and v0 == 1)
    nodes, objs, closed = g.ring()
    want_objs = [OBJ1 + OBJ * i for i in range(N_GAME)]
    if chain:
        cn, cw = chain
        want_objs += [cn + 8 * N_EXTRA + OBJ * i for i in range(N_EXTRA)]
    chk('ring: %d nodes, closed, head = tail = node 1' % n_total,
        closed and len(nodes) == n_total and g.m.u32(HEAD) == g.m.u32(TAIL) == NODE1,
        'closed %s nodes %d head %08x tail %08x' % (closed, len(nodes), g.m.u32(HEAD), g.m.u32(TAIL)))
    chk('ring: the game\'s 270 objects first, then the extra ones, all distinct', objs == want_objs and
        len(set(objs)) == n_total)
    chk('objects zero, hook pointers 0', all(g.m.read(o, OBJ) == bytes(OBJ) for o in objs) and
        g.m.u32(HOOK_A) == g.m.u32(HOOK_F) == g.m.u32(HOOK_X) == 0)
    # B. fill until empty and one past it (FUN_088DAE0C refuses a NULL object), then release all
    M = Model(objs)
    got = [g.load(i, 0x1D) for i in range(n_total + 1)]
    want = [M.alloc() for _ in range(n_total + 1)]
    chk('load %d pictures: %d objects then 0 (= the model)' % (n_total + 1, n_total),
        got == want and got[-1] == 0 and all(got[:-1]) and g.m.u32(TCOUNT) == n_total)
    live = [o for o in got if o]
    order = list(live)
    random.Random(214).shuffle(order)
    for o in order:
        g.release(o)
        M.free(o)
    nodes2, objs2, closed2 = g.ring()
    chk('release all (random order): every object back, ring = the model', closed2 and
        sorted(o for o in objs2 if o) == sorted(want_objs) and objs2 == [M.slot[(M.h + i) % n_total]
                                                                        for i in range(n_total)] and
        g.m.u32(TCOUNT) == 0)
    # C. random mix of loads / releases / group unloads / failed loads, step by step against the model
    rnd = random.Random(2140 + n_total)
    g2 = Game(eboot_image(site_lines), chain)
    g2.init()
    nodes, objs, _ = g2.ring()
    M2 = Model(objs)
    out = []                        # (object, group) in list order
    mism = 0
    for step in range(900):
        k = rnd.random()
        if k < 0.55 and len(out) < n_total - 2:
            grp = rnd.choice((0x1D, 0x1A, 5))
            if rnd.random() < 0.1:      # a failed texture copy: the object goes straight back (FUN_088D01E4 path)
                g2.fail_tex.add(g2.ntex + 1)
                o = g2.load2(step, grp)
                e = M2.alloc()
                M2.free(e)
                mism += o != 0
                continue
            o = g2.load2(step, grp) if rnd.random() < 0.5 else g2.load(step, grp)
            e = M2.alloc()
            if o != e:
                mism += 1
            if o:
                g2.m.write(o + 10, bytes([grp]))
                out.append((o, grp))
        elif k < 0.9 and out:
            o, grp = out.pop(rnd.randrange(len(out)))
            g2.release(o)
            M2.free(o)
        elif out:
            grp = rnd.choice((0x1D, 0x1A, 5))
            g2.unload(grp)
            for o, gg in [x for x in out if x[1] == grp]:
                M2.free(o)
            out = [x for x in out if x[1] != grp]
    _, objs3, closed3 = g2.ring()
    chk('900 random steps (loads, failed loads, releases, group unloads) = the model',
        mism == 0 and closed3 and objs3 == [M2.slot[(M2.h + i) % n_total] for i in range(n_total)] and
        g2.m.u32(TCOUNT) == len(out), 'mismatches %d' % mism)
    # D. the P2.9 crash: FUN_088D01E4 (no NULL check) after the ring is empty
    g3 = Game(eboot_image(site_lines), chain)
    g3.init()
    crashed = None
    for i in range(N_GAME + 6):     # Quick Battle with Sora + a second fighter's own pictures: 268 + 5 + 3 > 270
        try:
            g3.load2(i, 0x1D)
        except RuntimeError:
            crashed = i
            break
    if chain:
        chk('276 FUN_088D01E4 loads: no NULL object (no crash)', crashed is None and g3.m.u32(TCOUNT) == N_GAME + 6)
    else:
        chk('vanilla: load 271 through FUN_088D01E4 = NULL object (the P2.9 crash)', crashed == N_GAME and g3.null_write)
    return bad


ASM_PLANTS = [('chain last next not written', 'sw s4,4(a3)', None, True),
              ('branch inverted', 'beq a2,zero,L', 'bne a2,zero,L', False),
              ('head = chain, not node 1', 'sw s4,%d(a0)' % 0x95C, 'sw a2,%d(a0)' % 0x95C, True),
              ('a hook pointer not cleared', 'sw zero,%d(a0)' % 0x968, 'nop', False)]


def plant_lines(old, new):
    lines = PP.site_asm()
    i = lines.index(old)
    lines[i] = 'nop' if new is None else new
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('iso', nargs='?', default=os.path.join(ROOT, 'dumps/ULUS10566-P2-oracle-R4.iso'),
                    help='disc read for PACKAGE_INFO.BIN rows / PACKAGE.BIN size only (default: the frozen oracle R4)')
    src = os.path.abspath(ap.parse_args().iso)
    with open(src, 'rb') as f:
        info_off, info_size = iso.find_file(f, ie.DATA_DIR, b'PACKAGE_INFO.BIN')
        disc = dict(info=iso.read_at(f, info_off * iso.SECTOR, info_size),
                    pkg_size=iso.find_file(f, ie.DATA_DIR, b'PACKAGE.BIN')[1], rows=ie.info_rows(f))
    tmp = tempfile.mkdtemp(prefix='xtra_p214_')
    try:
        res, plants = part1(tmp, disc)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    live = res['live']
    chain = (int(live['nodes'], 16), live['mem'])
    print('part 2: the real menu-manager code (mips_emu): vanilla words / POOL_HEAD 0, then the 2.7.0 chain')
    game_cases(None, 'vanilla (POOL_HEAD 0): ')
    game_cases(chain, '2.7.0 chain: ')
    print('planted bugs')
    for name, case, kv in plants:
        if case == 'live':
            ok, _ = chain_ok(kv)
            caught = not ok
            if not caught and kv.get('state') == '2':      # a chain the module check passes: run the game on it
                caught = bool(game_cases((int(kv['nodes'], 16), kv['mem']), '', quiet=True))
        else:
            caught = kv.get('state') != '-2' or kv['bytes'] != '0'
        check('plant (module) %-36s caught' % name, caught)
    for name, old, new, with_chain in ASM_PLANTS:
        bad = game_cases(chain if with_chain else None, '', plant_lines(old, new), quiet=True)
        check('plant (EBOOT words) %-31s caught' % name, bool(bad), '' if bad else 'all game cases still pass')
    print('P2.14 host test: %d/%d PASS' % (sum(OK), len(OK)))
    return 0 if all(OK) else 1


if __name__ == '__main__':
    sys.exit(main())
