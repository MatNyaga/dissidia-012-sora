"""Tiny Allegrex (MIPS32 + single-float) interpreter for the P2.4 host tests: runs R4's hand-written behaviour asm
(TRI, EE_A, EE_B from tools/scripts/spot33_reflect.py) on a fake game memory and records every call into game code,
so tools/pkg/engine/test/run_host_test_v2.py can compare it call by call with the C port in EXTRA.PRX v2.

Only the instructions those routines use (plus a few neighbours). Memory: sparse dict of 4-KB pages, little-endian.
Control flow out of the loaded code ranges:
  jal / jalr to game code      -> hook(target, cpu, 'call') returns v0, execution continues after the delay slot
  j / jr (not ra) to game code -> hook(target, cpu, 'tail') = tail call: returns to the current ra
  jr ra to SENTINEL            -> normal end of the run; jr ra elsewhere outside code -> end, cpu.ret_to = that address
Branches in delay slots are refused (none in our asm).
"""
import struct

REGS = ('zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 '
        's0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra').split()
RN = {n: i for i, n in enumerate(REGS)}
SENTINEL = 0x0BADF00C


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def u2f(u):
    return struct.unpack('<f', struct.pack('<I', u & 0xFFFFFFFF))[0]


def s16(x):
    return x - 0x10000 if x & 0x8000 else x


def s32(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


class Mem:
    def __init__(self):
        self.pages = {}

    def _page(self, a):
        p = self.pages.get(a >> 12)
        if p is None:
            p = self.pages[a >> 12] = bytearray(4096)
        return p

    def read(self, a, n):
        return bytes(self._page(a + i)[(a + i) & 0xFFF] for i in range(n))

    def write(self, a, b):
        for i, x in enumerate(b):
            self._page(a + i)[(a + i) & 0xFFF] = x

    def u32(self, a):
        assert a % 4 == 0, 'unaligned word 0x%08x' % a
        return struct.unpack('<I', self.read(a, 4))[0]

    def w32(self, a, v):
        assert a % 4 == 0, 'unaligned word 0x%08x' % a
        self.write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def u16(self, a):
        return struct.unpack('<H', self.read(a, 2))[0]

    def u8(self, a):
        return self.read(a, 1)[0]


class CPU:
    def __init__(self, mem, code_ranges, hook):
        self.m, self.code, self.hook = mem, code_ranges, hook
        self.r = [0] * 32
        self.f = [0] * 32               # raw f32 bits
        self.hi = self.lo = 0
        self.steps = 0
        self.ret_to = None

    def is_code(self, a):
        return any(lo <= a < hi for lo, hi in self.code)

    def __getitem__(self, n):
        return self.r[RN[n]]

    def __setitem__(self, n, v):
        if RN[n]:
            self.r[RN[n]] = v & 0xFFFFFFFF

    def call(self, pc, max_steps=500000):
        """run the routine at pc with the current registers (ra := SENTINEL); returns v0"""
        self['ra'] = SENTINEL
        self.ret_to = None
        while True:
            self.steps += 1
            if self.steps > max_steps:
                raise RuntimeError('too many steps at 0x%08x' % pc)
            br = self.exec(pc)
            if br is None:
                pc += 4
                continue
            target, link, via_ra = br[:3]
            if target is None and len(br) > 3:  # branch-likely not taken: the delay slot is skipped
                pc += 8
                continue
            if link is not None and target is not None:
                self.r[link] = pc + 8
            if self.exec(pc + 4) is not None:
                raise RuntimeError('branch in a delay slot at 0x%08x' % (pc + 4))
            if target is None:                  # branch not taken
                pc += 8
                continue
            if target == SENTINEL:
                return self.r[2]
            if self.is_code(target):
                pc = target
                continue
            if link is not None:                # call into game code
                self.r[2] = (self.hook(target, self, 'call') or 0) & 0xFFFFFFFF
                pc += 8
                continue
            if via_ra:                          # return to a game address (non-local return)
                self.ret_to = target
                return self.r[2]
            self.r[2] = (self.hook(target, self, 'tail') or 0) & 0xFFFFFFFF   # tail call: back to ra
            pc = self.r[31]
            if pc == SENTINEL:
                return self.r[2]
            if not self.is_code(pc):
                self.ret_to = pc
                return self.r[2]

    def exec(self, pc):
        """execute one instruction; -> None, or (target or None if not taken, link register or None, via_ra)"""
        r, m = self.r, self.m
        w = m.u32(pc)
        op, rs, rt, rd = w >> 26, (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31
        sh, fn, imm = (w >> 6) & 31, w & 63, w & 0xFFFF
        si = s16(imm)

        def wr(n, v):
            if n:
                r[n] = v & 0xFFFFFFFF

        def br(cond):
            return (pc + 4 + (si << 2) if cond else None, None, False)
        if op == 0:
            if fn == 0x00:
                wr(rd, r[rt] << sh)
            elif fn == 0x02:
                wr(rd, r[rt] >> sh)
            elif fn == 0x03:
                wr(rd, s32(r[rt]) >> sh)
            elif fn == 0x04:
                wr(rd, r[rt] << (r[rs] & 31))
            elif fn == 0x06:
                wr(rd, r[rt] >> (r[rs] & 31))
            elif fn == 0x08:
                return (r[rs], None, rs == 31)
            elif fn == 0x09:
                return (r[rs], rd, False)
            elif fn == 0x0A:
                if r[rt] == 0:
                    wr(rd, r[rs])
            elif fn == 0x0B:
                if r[rt] != 0:
                    wr(rd, r[rs])
            elif fn == 0x0D:
                raise RuntimeError('break at 0x%08x' % pc)
            elif fn == 0x10:
                wr(rd, self.hi)
            elif fn == 0x12:
                wr(rd, self.lo)
            elif fn == 0x18:
                p = s32(r[rs]) * s32(r[rt])
                self.lo, self.hi = p & 0xFFFFFFFF, (p >> 32) & 0xFFFFFFFF
            elif fn == 0x19:
                p = r[rs] * r[rt]
                self.lo, self.hi = p & 0xFFFFFFFF, (p >> 32) & 0xFFFFFFFF
            elif fn == 0x1A:
                a, b = s32(r[rs]), s32(r[rt])
                if b:
                    q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
                    self.lo, self.hi = q & 0xFFFFFFFF, (a - q * b) & 0xFFFFFFFF
            elif fn == 0x1B:
                if r[rt]:
                    self.lo, self.hi = r[rs] // r[rt], r[rs] % r[rt]
            elif fn == 0x21:
                wr(rd, r[rs] + r[rt])
            elif fn == 0x23:
                wr(rd, r[rs] - r[rt])
            elif fn == 0x24:
                wr(rd, r[rs] & r[rt])
            elif fn == 0x25:
                wr(rd, r[rs] | r[rt])
            elif fn == 0x26:
                wr(rd, r[rs] ^ r[rt])
            elif fn == 0x27:
                wr(rd, ~(r[rs] | r[rt]))
            elif fn == 0x2A:
                wr(rd, int(s32(r[rs]) < s32(r[rt])))
            elif fn == 0x2B:
                wr(rd, int(r[rs] < r[rt]))
            else:
                raise RuntimeError('SPECIAL fn 0x%x at 0x%08x' % (fn, pc))
        elif op == 1:
            if rt == 0:
                return br(s32(r[rs]) < 0)
            if rt == 1:
                return br(s32(r[rs]) >= 0)
            raise RuntimeError('REGIMM rt %d at 0x%08x' % (rt, pc))
        elif op in (2, 3):
            return ((pc & 0xF0000000) | ((w & 0x3FFFFFF) << 2), 31 if op == 3 else None, False)
        elif op == 4:
            return br(r[rs] == r[rt])
        elif op == 5:
            return br(r[rs] != r[rt])
        elif op == 6:
            return br(s32(r[rs]) <= 0)
        elif op == 7:
            return br(s32(r[rs]) > 0)
        elif op in (0x14, 0x15, 0x16, 0x17):   # P2.14: branch-likely (beql / bnel / blezl / bgtzl): the delay slot
            c = (r[rs] == r[rt], r[rs] != r[rt], s32(r[rs]) <= 0, s32(r[rs]) > 0)[op - 0x14]   # runs only if taken
            return br(c) + ('likely',)
        elif op == 9:
            wr(rt, r[rs] + si)
        elif op == 10:
            wr(rt, int(s32(r[rs]) < si))
        elif op == 11:
            wr(rt, int(r[rs] < (si & 0xFFFFFFFF)))
        elif op == 12:
            wr(rt, r[rs] & imm)
        elif op == 13:
            wr(rt, r[rs] | imm)
        elif op == 14:
            wr(rt, r[rs] ^ imm)
        elif op == 15:
            wr(rt, imm << 16)
        elif op in (32, 33, 35, 36, 37):
            a = (r[rs] + si) & 0xFFFFFFFF
            v = {32: lambda: m.u8(a) - (256 if m.u8(a) & 0x80 else 0), 33: lambda: s16(m.u16(a)),
                 35: lambda: m.u32(a), 36: lambda: m.u8(a), 37: lambda: m.u16(a)}[op]()
            wr(rt, v)
        elif op in (40, 41, 43):
            a = (r[rs] + si) & 0xFFFFFFFF
            if op == 40:
                m.write(a, bytes([r[rt] & 0xFF]))
            elif op == 41:
                m.write(a, struct.pack('<H', r[rt] & 0xFFFF))
            else:
                m.w32(a, r[rt])
        elif op == 49:
            self.f[rt] = m.u32((r[rs] + si) & 0xFFFFFFFF)
        elif op == 57:
            m.w32((r[rs] + si) & 0xFFFFFFFF, self.f[rt])
        elif op == 17:
            if rs == 4:
                self.f[rd] = r[rt]
            elif rs == 0:
                wr(rt, self.f[rd])
            elif rs == 16:
                ft, fs, fd = rt, rd, sh
                a, b = u2f(self.f[fs]), u2f(self.f[ft])
                if fn == 0:
                    self.f[fd] = f2u(a + b)
                elif fn == 1:
                    self.f[fd] = f2u(a - b)
                elif fn == 2:
                    self.f[fd] = f2u(a * b)
                elif fn == 6:
                    self.f[fd] = self.f[fs]
                else:
                    raise RuntimeError('COP1.s fn %d at 0x%08x' % (fn, pc))
            else:
                raise RuntimeError('COP1 fmt %d at 0x%08x' % (rs, pc))
        else:
            raise RuntimeError('opcode %d (word %08x) at 0x%08x' % (op, w, pc))
        return None
