/* Host unit test of EXTRA.PRX engine v2 (extra.c + v2.c + beh.c, -DENGINE_V2 -DHOST_TEST). Disc files from $XDIR
 * like host_test.c (EXTRA.IDX, EXTRA.REG, PACKAGE_INFO.BIN, PACKAGE.BIN.size); the EBOOT windows 0x089A8B00..0x089A8D00
 * and 0x089C1C80..0x089C2580 come from $XDIR/eboot.bin and $XDIR/tri.bin (raw words, little-endian) when present.
 *
 * Mode 1 (status): `host_test_v2 FIGHTER...` runs module_start, the EXRUN path (owner test of wrap_exrun +
 *   beh_exrun) on fake fighters "owner:motion:ex:speed", prints the status block, the live XSTB / REG words and the
 *   stub table pointers, then module_stop.
 * Mode 2 (behaviour): `host_test_v2 beh SCENARIO` runs module_start, then the scenario (tools/pkg/engine/test/
 *   run_host_test_v2.py writes it): memory chunks mapped at their real 32-bit addresses (arena 0x40000000, game
 *   globals page 0x089D0000), then calls through the C behaviours exactly as the asm wrappers would (incl. the vanilla
 *   tail of each stub), printing every game call. The same scenario runs R4's original asm in mips_emu.py; the two
 *   traces must be identical. (Step 3: + stub 20 SHIELD vs R4's EXITEMS SHIELD 0x089A8D24 + EE_B EE_HAS.)
 *   (Step 4: op X = an item / menu stub call with s2, s4, t0: ENSURE, NEWGAME, ELIG, ROWMASK, MENU_FIX, PICID3/0,
 *   STASH, SCALE, PANEL_LIT vs R4's EXITEMS 0x089A8B94.. + dead jump table 0x089D1FB4.. Vanilla callees of the
 *   call-then-post stubs are mocks: FUN_088c1998 / FUN_08af8e14 return mock_mask(a0, a1).) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#pragma GCC diagnostic ignored "-Wpointer-to-int-cast"
#pragma GCC diagnostic ignored "-Wint-to-pointer-cast"
#include "../extra/extra.c"

volatile unsigned int host_code[32];
volatile unsigned int host_eboot[128];
volatile unsigned int host_tri[0x240];
#ifdef POOL_SITE_VA                     /* engine 2.7.0 (P2.14 picture pool; extra/pool/): FUN_088CE968 words 0x088CEC3C.. */
volatile unsigned int host_pool_site[18];
#endif
#ifdef OTP2_VA                          /* engine 2.8.10: the OTP2 directory words 0x0886FAC0..0x0886FB40 */
volatile unsigned int host_otp2[32];
#endif
void xidx_tramp(void) {}
void wrap_exrun(void) {}
void wrap_tri_dispatch(void) {}
void wrap_tri_bar(void) {}
void wrap_tri_prompt(void) {}
void wrap_tri_exit(void) {}
void wrap_tri_vt5c(void) {}
void wrap_ee_hit(void) {}
void wrap_helm(void) {}
void wrap_c1(void) {}
void wrap_c2(void) {}
void wrap_c3(void) {}
void wrap_c7(void) {}
void wrap_shield(void) {}
void wrap_ensure(void) {}
void wrap_newgame(void) {}
void wrap_elig(void) {}
void wrap_rowmask(void) {}
void wrap_menufix(void) {}
void wrap_picid3(void) {}
void wrap_picid0(void) {}
void wrap_stash(void) {}
void wrap_scale(void) {}
void wrap_panel_lit(void) {}
/* harness ids of the module-internal step-1 helpers (stubs 29-31 until step 1; no stubs since step 2) */
#define HT_EE_GUARD 29u
#define HT_EE_PROJ 30u
#define HT_HPROW 31u
static FILE *fds[8];
static void *blks[16];
static int nblk, freed;
static const char *dir(void) { const char *d = getenv("XDIR"); return d ? d : "."; }
static void map(const char *path, char *out) { const char *b = strrchr(path, '/'); sprintf(out, "%s/%s", dir(), b + 1); }
SceUID sceIoOpen(const char *path, int flags, int mode)
{
	char p[512]; (void)flags; (void)mode; map(path, p);
	for (int i = 1; i < 8; i++) if (!fds[i]) { fds[i] = fopen(p, "rb"); return fds[i] ? i : (int)0x80010002u; }
	return -1;
}
int sceIoRead(SceUID fd, void *buf, SceSize n) { return (int)fread(buf, 1, n, fds[fd]); }
int sceIoClose(SceUID fd) { fclose(fds[fd]); fds[fd] = 0; return 0; }
int sceIoLseek32(SceUID fd, int off, int whence)
{
	fseek(fds[fd], off, whence == PSP_SEEK_END ? SEEK_END : SEEK_SET); return (int)ftell(fds[fd]);
}
int sceIoGetstat(const char *path, SceIoStat *st)
{
	char p[512]; map(path, p); strcat(p, ".size");
	FILE *f = fopen(p, "r"); if (!f) return (int)0x80010002u;
	if (fscanf(f, "%lld", &st->st_size) != 1) st->st_size = 0;
	fclose(f); return 0;
}
SceUID sceKernelAllocPartitionMemory(SceUID part, const char *name, int type, SceSize size, void *addr)
{
	(void)part; (void)type; (void)addr;
	if (getenv("NOMEM") && (!strcmp(getenv("NOMEM"), "all") || !strcmp(getenv("NOMEM"), name))) return (int)0x800200D9u;
	/* below 4 GB, like the PSP: the registry rows hold no pointers, but keep the habit */
	blks[++nblk] = mmap(0, size + 16, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
	memset(blks[nblk], 0xA5, size); return nblk;     /* not zeroed, like the PSP */
}
int sceKernelFreePartitionMemory(SceUID blk) { blks[blk] = 0; freed++; return 0; }
void *sceKernelGetBlockHeadAddr(SceUID blk) { return blks[blk]; }
SceSize sceKernelMaxFreeMemSize(void) { return 247040; }
SceSize sceKernelTotalFreeMemSize(void) { return 445440; }
void sceKernelDcacheWritebackInvalidateRange(const void *p, unsigned int n) { (void)p; (void)n; }
void sceKernelIcacheInvalidateRange(const void *p, unsigned int n) { (void)p; (void)n; }

/* ---------------------------------------------------------------- game function mocks (same rules as the Python
 * side in run_host_test_v2.py): O-tap queue, effect handles 0x7000 + n, EX = fighter byte +0x5B2 bit 2, the bar
 * setter stores f12, everything else returns 0. Every call prints one "G" line (pointer args to stack/static
 * buffers printed as the words they point to). */
static unsigned int u2(float f) { unsigned int u; memcpy(&u, &f, 4); return u; }
static int taps[512], ntaps, tapi, effn;
static int m_tapped(void *f) { printf("G 08b326c4 %08x\n", PTR32(f)); return tapi < ntaps ? taps[tapi++] : 0; }
static void m_flash(void *e, int a, int b) { printf("G 088d9f5c %08x %x %x\n", PTR32(e), a, b); }
static void m_kill(void *h) { printf("G 088a6a78 %08x\n", PTR32(h)); }
static unsigned int m_spawn(void *m, int id, void *p, int z, int x)
{
	printf("G 088a9de8 %08x %x %08x %x %x\n", PTR32(m), id, PTR32(p), z, x); return 0x7000u + (unsigned int)effn++;
}
static void m_stop(void *h) { printf("G 088a6c70 %08x\n", PTR32(h)); }
static void m_free(void *e) { printf("G 088da060 %08x\n", PTR32(e)); }
static void m_show(void *v, float x) { printf("G 08834df4 %08x f%08x\n", PTR32(v), u2(x)); }
static void m_banner(void *m, void *f, int t, int k) { printf("G 08856d48 %08x %08x %x %x\n", PTR32(m), PTR32(f), t, k); }
static void m_bclr(void *m) { printf("G 08856a58 %08x\n", PTR32(m)); }
static void m_motion(void *m, int id, int z, float a, float b)
{
	printf("G 0882fa10 %08x %x %x f%08x f%08x\n", PTR32(m), id, z, u2(a), u2(b));
}
static void m_queue(void *m, int id, int z, float a, float b)
{
	(void)z; printf("G 0882fb90 %08x %x f%08x f%08x\n", PTR32(m), id, u2(a), u2(b));
}
static void m_voice(void *m, int id, int k) { printf("G 0884ea08 %08x %x %x\n", PTR32(m), id, k); }
static void m_action(void *f, int a, int b) { printf("G 08834c10 %08x %x %x\n", PTR32(f), a, b); }
static void m_setpos(void *f, void *p, int k)
{
	unsigned int *w = p; printf("G 088359a8 %08x [%08x %08x %08x %08x] %x\n", PTR32(f), w[0], w[1], w[2], w[3], k);
}
static void m_event(void *p, int ev, void *arg) { printf("G 08afd170 %08x %x *%x\n", PTR32(p), ev, *(int *)arg); }
static int m_isex(void *f) { int v = (((unsigned char *)f)[0x5b2] & 4) != 0; printf("G 08b34378 %08x\n", PTR32(f)); return v; }
/* step 2 (Reflect): pointer arguments to vectors are printed as the 4 words they point to (the module's aligned .bss
 * vectors and R4's stack vectors have different addresses); output vectors get fixed patterns (same as the Python mocks) */
static void pvec(const char *pre, void *p)
{
	unsigned int *w = p; printf("%s[%08x %08x %08x %08x]", pre, w[0], w[1], w[2], w[3]);
}
static void m_hitdir(void *b, void *a, void *d)
{
	unsigned int *w = d; printf("G 08836dac %08x %08x\n", PTR32(b), PTR32(a));
	w[0] = PTR32(b); w[1] = PTR32(a); w[2] = 0x3F800000u; w[3] = 0;
}
static void m_direct(void *b, int id, void *a, void *d, int k)
{
	printf("G 08808468 %08x %x %08x", PTR32(b), (unsigned int)id, PTR32(a)); pvec(" ", d); printf(" %x\n", k);
}
static void m_vsub(void *o, void *x, void *y)
{
	unsigned int *O = o, *X = x, *Y = y, r[4];
	printf("G 089a38e0"); pvec(" ", x); pvec(" ", y); printf("\n");
	for (int i = 0; i < 4; i++) r[i] = X[i] - Y[i];
	for (int i = 0; i < 4; i++) O[i] = r[i];
}
static void m_vnorm(void *o, void *x)
{
	unsigned int *O = o, *X = x, r[4];
	printf("G 089a3bc8 %s", o == x ? "same" : "diff"); pvec(" ", x); printf("\n");
	for (int i = 0; i < 4; i++) r[i] = X[i] ^ 0x5A5A5A5Au;
	for (int i = 0; i < 4; i++) O[i] = r[i];
}
static void m_deflect(void *p, void *g, void *d, int a3, int sp, int t1, int t2)
{
	(void)a3; printf("G 08ada2f8 %08x %08x", PTR32(p), PTR32(g)); pvec(" ", d); printf(" %x %x %x\n", sp, t1, t2);
}
#ifdef HK_MAGIC_V
/* ---------------------------------------------------------------- 2.8.2 (P3.5) grid page 2: `host_test_v2 grid` runs the
 * module's grid wrappers (p35_init / p35_frame_a / p35_random / p35_mark) on a fake grid after module_start (the
 * module has published GRID / UNLOCK / HOOKS from the case's EXTRA.REG). The game functions behind the hook table are
 * mocks that print one "H" line each; the mock builder lays out the cells of rows [PG_START, PG_END) like
 * FUN_08A84FD4 (owner in the list, Chaos only in modes 1 / 3). $XDIR/menu.bin = the installed menu words
 * 0x08A85000..0x08A87000 (hook table, mode table, the unmark animation id). run_p33_test.py part 4b checks the lines. */
#define SB 0x42000000u                  /* P3.8 save mode: fake save memory (R2PTR mock = SB + 0x400 x (owner - 34)) */
#define GA 0x40000000u                  /* arena: grid 0x40000000, scene list +0x1000, state +0x2000, flags +0x8000 */
static unsigned int g_held;             /* mock pad: menu-mask bits held now */
static unsigned char *G_(unsigned int a) { return (unsigned char *)(unsigned long)a; }
static int mock_shown(int o, int mode) { return o != 23 || mode == 1 || mode == 3; }
static int mock_inlist(unsigned char *grid, int o)
{
	unsigned char *l = P32(grid, 0x20);
	for (int i = 0; i < S32(grid, 0x14); i++) if (S32(l, 8 * i) == o) return 1;
	return 0;
}
static void mock_build(unsigned char *grid)
{
	unsigned char *st = P32(grid, 0x28), *rows = G_(host_tri[(OTP_VA - 0x089C1C80u) / 4 + 2 + OTP_SLOT_GRID]);
	unsigned int lo = g_hooks[HK_PG_START], hi = g_hooks[HK_PG_END], n = 0;
	for (int i = 0; i < 40; i++) { U16(st, 0x678 + 8 * i) = 0; U16(st, 0x67A + 8 * i) = 0xFFFF; U16(st, 0x67C + 8 * i) = 0xFFFF; }
	printf("H build pg=%u,%u cells", lo, hi);
	for (unsigned int r = lo; r < hi && n < 33; r++) {
		int o = S32(rows, 12 * r + 8);
		if (o > 0 && mock_shown(o, S32(st, 0)) && mock_inlist(grid, o)) {
			unsigned int c = 2 + n;      /* row 0 from column 2 (the layout does not matter to the module) */
			U16(st, 0x678 + 8 * c) = 1; U16(st, 0x67A + 8 * c) = (unsigned short)n; U16(st, 0x67C + 8 * c) = (unsigned short)r;
			*(short *)(st + 0x628 + 2 * n) = (short)r;
			printf(" %u:%d", r, o);
			n++;
		}
	}
	S32(st, 0x610) = (int)n;
	printf("\n");
}
unsigned int host_gcall(unsigned int fn, unsigned int a, unsigned int b, unsigned int c, unsigned int d)
{
	unsigned char *grid = G_(a);
	(void)d;
	if (fn >= 0x0F000000u && fn < 0x0F000100u) return (g_held & c) != 0;          /* pad vtable entries */
	if (fn == 0x08A81BB8u) {
		printf("H init list=%s n=%d\n", P32(grid, 0x20) == G_(GA + 0x1000) ? "scene" : "module", S32(grid, 0x14));
		mock_build(grid); return 0;
	}
	if (fn == 0x08A84FD4u) { printf("H rebuild mode=%u\n", b); mock_build(grid); return 0; }
	if (fn == 0x08A8255Cu) { printf("H frameA\n"); return 0; }
	if (fn == 0x08A83304u) { printf("H frameB\n"); return 0; }
	if (fn == 0x08A812FCu) { printf("H home\n"); return 0; }
	if (fn == 0x08A81240u) {
		unsigned char *st = P32(grid, 0x28), *rows = G_(host_tri[(OTP_VA - 0x089C1C80u) / 4 + 2 + OTP_SLOT_GRID]);
		for (int i = 0; i < 40; i++)
			if ((U16(st, 0x678 + 8 * i) & 1) && *(short *)(st + 0x67C + 8 * i) >= 0 &&
			    S32(rows, 12 * *(short *)(st + 0x67C + 8 * i) + 8) == (int)b) {
				S32(st, 0x608) = i % 10; S32(st, 0x60C) = i / 10;
				printf("H cursor_owner %u found\n", b); return 1;
			}
		printf("H cursor_owner %u missing\n", b); return 0;
	}
	if (fn == 0x08A8067Cu) { printf("H random_vanilla\n"); return 0; }
#ifdef OTP_SLOT_PANELTEX
	if (fn == 0x08AFF218u) { printf("P open_game %08x\n", b); return 0; }
	if (fn == 0x08AF9880u) { printf("P placer\n"); return 0; }
	if (fn == 0x08AF4224u) { printf("P mask\n"); return getenv("FERAL") ? 0xFFFFFFFFu : 0x7FFFFFFFu; }
#endif
#ifdef OTP_SLOT_SAVEFN
	if (fn == SAV_PKG_REC) {
		const char *nr = getenv("NOREC");
		char key[8];
		sprintf(key, ",%u,", a);
		printf("S pkgrec %u\n", a);
		return nr && strstr(nr, key) ? 0 : 0x42100000u + a;
	}
	if (fn == SAV_R2PTR) { printf("S r2 %u %u\n", a, b); return SB + 0x400u * (a - 34u); }
	if (fn == SAV_ROW1) { printf("S row1 %08x\n", a); return 0; }
	if (fn == SAV_ROW2) { printf("S row2 %08x\n", a); return 0; }
	if (fn == SAV_BLK3) { printf("S blk3 %08x\n", a); return 0; }
	if (fn == SAV_TNORM) { printf("S tnorm %08x\n", a); return 0; }
	if (fn == SAV_TADD) { printf("S tadd %08x %08x\n", a, b); return 0; }
#endif
	if (fn == ((unsigned int *)G_(g_hook_van))[HK_MARK]) { printf("H mark_orig %u %u\n", b, c); return 1; }
	printf("H unknown %08x\n", fn);
	return 0;
}
#ifdef OTP_SLOT_SAVEFN
/* ---------------------------------------------------------------- 2.8.5 (P3.8) packed-save statistics: `host_test_v2 save`
 * calls p38_stats for every case of $SAVECASES ("owner,base,k,kind" hex, space separated) after module_start
 * published it (OTP1 entry SAVEFN). Mocks: PKG_REC (0 for the owners in $NOREC ",o,"), R2PTR = SB + 0x400 x (owner -
 * 34), the start-value / totals functions print one "S" line. The fake blocks hold S3 words 0x1000 x owner + k.
 * run_p33_test.py part 5 checks the lines. */
static int save_mode(void)
{
	const char *cs = getenv("SAVECASES") ? getenv("SAVECASES") : "";
	unsigned int o, k;
	volatile unsigned int *dir = &host_tri[(OTP_VA - 0x089C1C80u) / 4];
	if (mmap((void *)(unsigned long)SB, 0x10000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE,
		 -1, 0) != (void *)(unsigned long)SB) {
		printf("mmap %08x failed\n", SB); return 4;
	}
	for (o = 35; o <= 63; o++)
		for (k = 0; k < 3; k++)
			*(unsigned int *)(unsigned long)(SB + 0x400u * (o - 34u) + 248 + 4 * k) = 0x1000u * o + k;
	printf("save state=%d entry=%08x fn=%d scratch=%08x view=%08x\n", g_extra.save_state, dir[2 + OTP_SLOT_SAVEFN],
	       dir[2 + OTP_SLOT_SAVEFN] == PTR32(p38_stats), PTR32(g_scratch), PTR32(g_view));
	while (*cs) {
		unsigned int a[4];
		int n = 0;
		if (sscanf(cs, "%x,%x,%x,%x%n", &a[0], &a[1], &a[2], &a[3], &n) != 4 || !n) return 3;
		cs += n;
		while (*cs == ' ') cs++;
		printf("case %d %08x %d %08x\n", (int)a[0], a[1], (int)a[2], a[3]);
		unsigned int v = p38_stats((int)a[0], a[1], (int)a[2], a[3]);
		printf("R %08x", v);
		if (a[3] == K_REC3 && v == PTR32(g_view))
			printf(" view %08x %08x %08x", U32(g_view, 0), U32(g_view, 0x8C), U32(g_view, 0x118));
		if (v >= PTR32(g_scratch) && v < PTR32(g_scratch) + SAV_BYTES)
			printf(" scratch+%u w %08x %08x %08x", v - PTR32(g_scratch), U32(g_scratch, 248), U32(g_scratch, 252),
			       U32(g_scratch, 256));
		if (a[3] == K_INIT && (int)a[0] >= 35 && (int)a[0] <= 61) {
			unsigned int b = SB + 0x400u * (a[0] - 34u);
			printf(" block w %08x %08x %08x", *(unsigned int *)(unsigned long)(b + 248),
			       *(unsigned int *)(unsigned long)(b + 252), *(unsigned int *)(unsigned long)(b + 256));
		}
		printf("\n");
	}
	printf("calls=%u scratchn=%u info=%08x\n", g_extra.save_calls, g_extra.save_scratch, g_extra.save_info);
	v2_stop();
	printf("after entry=%08x\n", dir[2 + OTP_SLOT_SAVEFN]);
	return 0;
}
#endif
static unsigned int m_newflag(int o) { (void)o; return 1; }
static unsigned int m_costumes(int o) { (void)o; return 0xE; }
static void m_hide(void *e) { printf("G hide %08x\n", PTR32(e)); }
static void cursor(unsigned char *grid)
{
	unsigned char *st = P32(grid, 0x28);
	int i = 10 * S32(st, 0x60C) + S32(st, 0x608);
	printf("cursor col=%d row=%d cellrow=%d\n", S32(st, 0x608), S32(st, 0x60C), *(short *)(st + 0x67C + 8 * i));
}
static void frame(unsigned char *grid, unsigned int held, const char *what)
{
	g_held = held;
	printf("step %s\n", what);
	p35_frame_a(grid);
	printf("flips=%u pg=%u,%u\n", g_extra.grid_flips, g_hooks[HK_PG_START], g_hooks[HK_PG_END]);
}
static int grid_mode(void)
{
	static const unsigned int maps[][2] = {{0x089D6000u, 0x3000}, {0x08A85000u, 0x2000}, {0x09B6C000u, 0x1000},
					       {GA, 0x10000}};
	char p[512];
	FILE *e;
	for (unsigned int i = 0; i < 4; i++)
		if (mmap((void *)(unsigned long)maps[i][0], maps[i][1], PROT_READ | PROT_WRITE,
			 MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) != (void *)(unsigned long)maps[i][0]) {
			printf("mmap %08x failed\n", maps[i][0]); return 4;
		}
	sprintf(p, "%s/menu.bin", dir());
	if (!(e = fopen(p, "rb")) || fread(G_(0x08A85000u), 1, 0x2000, e) != 0x2000) { printf("no menu.bin\n"); return 4; }
	fclose(e);
	printf("grid_state=%d hooks=%s\n", g_extra.grid_state,
	       host_tri[(OTP_VA - 0x089C1C80u) / 4 + 2 + OTP_SLOT_HOOKS] == PTR32(g_hooks) ? "module" : "disc");
	if (g_extra.grid_state != GRD_LIVE) return 5;
	*(unsigned int *)G_(G_FLAGS_VA) = GA + 0x8000; memset(G_(GA + 0x8000), 0xFF, 0x280);   /* everyone unlocked */
	*(unsigned int *)G_(G_NET_VA) = GA + 0x9000;
	*(unsigned int *)G_(G_PAD_VA) = GA + 0xA000;
	U32(G_(GA + 0xA0C0), 0x34) = GA + 0xA800;                                          /* menu pad object vtable */
	for (unsigned int k = 0x08; k <= 0x20; k += 8) { U16(G_(GA + 0xA800), k) = 0; U32(G_(GA + 0xA800), k + 4) = 0x0F000000u + k; }
	/* the scene's list = the first 35 UNLOCK rows (the walk) */
	unsigned char *ul = G_(host_tri[(OTP_VA - 0x089C1C80u) / 4 + 2 + OTP_SLOT_UNLOCK]), *grid = G_(GA), *st = G_(GA + 0x2000);
	int n = 0;
	for (int i = 0; i < 35 && S32(ul, 20 * i) != -1; i++, n++) { S32(G_(GA + 0x1000), 8 * n) = S32(ul, 20 * i); U32(G_(GA + 0x1000), 8 * n + 4) = 0x000E0000u; }
	const char *seq = getenv("GRIDSEQ") ? getenv("GRIDSEQ") : "main";
	S32(grid, 0x04) = getenv("VARIANT") ? atoi(getenv("VARIANT")) : 2;                   /* QB player: mode 0 */
	S32(grid, 0x14) = n; U32(grid, 0x20) = GA + 0x1000; U32(grid, 0x28) = GA + 0x2000;
	S32(grid, 0x18) = !strcmp(seq, "start2") ? 36 : 1;
	if (!strcmp(seq, "link")) U32(G_(GA + 0x9000), 0x1C) = 1;
	if (!strcmp(seq, "locked36")) {                  /* owner 36 (UNLOCK row 35) still locked: not added */
		int fl = S32(ul, 20 * 35 + 4);
		if (fl >= 0) G_(GA + 0x8000)[fl >> 3] &= (unsigned char)~(1u << (fl & 7));
	}
	S32(st, 0) = (int)*(short *)(G_(M_MODES_VA) + 0x14 * S32(grid, 4));                  /* (the game's init sets it) */
	S32(st, 0x608) = 2; S32(st, 0x60C) = 0;
	printf("step init\n");
	p35_init(grid);
	printf("after_init n=%d list=%s pg=%u,%u info=%08x\n", S32(grid, 0x14), P32(grid, 0x20) == G_(GA + 0x1000) ? "scene" : "module",
	       g_hooks[HK_PG_START], g_hooks[HK_PG_END], g_extra.grid_info);
	if (strcmp(seq, "main")) return 0;
	frame(grid, 0, "idle");
	frame(grid, 0x10000, "L");                      /* fresh L: page 2 */
	cursor(grid);
	frame(grid, 0x10000, "L held");                 /* no second flip */
	frame(grid, 0, "release");
	frame(grid, 0x20000, "R");                      /* back to page 1, cursor on the remembered owner */
	cursor(grid);
	frame(grid, 0, "release");
	S32(st, 0x620) = 1;
	frame(grid, 0x10000, "L busy");                 /* the grid takes no input: no flip */
	S32(st, 0x620) = 0;
	frame(grid, 0, "release");
	for (int c = 9; c >= 0; c--) if (U16(st, 0x678 + 8 * c) & 1) { S32(st, 0x608) = c; break; }    /* row 0, last cell */
	frame(grid, 0x80, "Right at the row end");     /* edge: page 2, cursor on the row's last cell */
	cursor(grid);
	frame(grid, 0, "release");
	int out = -2, ex[1];
	for (int i = 0; i < 40; i++)                    /* exclude owner 35's row */
		if ((U16(st, 0x678 + 8 * i) & 1) && *(short *)(st + 0x67C + 8 * i) >= 34) { ex[0] = *(short *)(st + 0x67C + 8 * i); break; }
	printf("H mark -> %u\n", p35_mark(grid, 1, 36));
	*(unsigned int *)G_(G_RNG_VA) = 12345;
	printf("random excl=%d:", ex[0]);
	for (int k = 0; k < 64; k++) { p35_random(grid, 1, ex, &out); printf(" %d", out); }
	printf("\n");
	unsigned char *l = P32(grid, 0x20);
	for (int i = 0; i < S32(grid, 0x14); i++) if (S32(l, 8 * i) == 36) printf("list36 flags=%x\n", U16(l, 8 * i + 4));
	return 0;
}
#endif
#ifdef OTP_SLOT_PANELTEX
/* ---------------------------------------------------------------- 2.8.3 (P3.6) Characters panel page: `host_test_v2 panel`.
 * A fake panel (Customization pictures 3146 + owner, group 5) with 32 face sprites; the game's open / placer / unlock
 * mask are mocks ("P" lines); pictures are fake objects (+8 u16 id, +10 u8 group) found by G_PIC_FIND. */
#define PA 0x40000000u
static unsigned int m_picfind(unsigned int mgr, int g, int id)
{
	(void)mgr;
	printf("P find %d %d\n", g, id);
	if (id <= 0) return 0;
	unsigned char *pic = G_(PA + 0x6000 + 16 * (unsigned int)(id - 3000));
	U16(pic, 8) = (unsigned short)id; U8(pic, 10) = (unsigned char)g;
	return PTR32(pic);
}
static void m_picrel(void *n) { printf("P release %d\n", U16(P32(n, 0x10), 8)); }
unsigned int host_gcall(unsigned int fn, unsigned int a, unsigned int b, unsigned int c, unsigned int d);
static int panel_mode(void)
{
	static const unsigned int maps[][2] = {{0x089D6000u, 0x3000}, {0x08A85000u, 0x2000}, {0x09B6C000u, 0x1000},
					       {PA, 0x10000}, {0x08B01000u, 0x1000}};
	char p[512];
	FILE *e;
	for (unsigned int i = 0; i < 5; i++)
		if (mmap((void *)(unsigned long)maps[i][0], maps[i][1], PROT_READ | PROT_WRITE,
			 MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) != (void *)(unsigned long)maps[i][0]) return 4;
	for (unsigned int i = 0; i < 31; i++) U16(G_(0x08B0121Cu), 2 * i) = (unsigned short)(100 + i);   /* panel cells */
	sprintf(p, "%s/menu.bin", dir());
	if (!(e = fopen(p, "rb")) || fread(G_(0x08A85000u), 1, 0x2000, e) != 0x2000) return 4;
	fclose(e);
	if (g_extra.grid_state != GRD_LIVE) { printf("grid_state=%d\n", g_extra.grid_state); return 5; }
	*(unsigned int *)G_(G_FLAGS_VA) = PA + 0x8000; memset(G_(PA + 0x8000), 0xFF, 0x280);
	if (getenv("LOCK")) {                                                   /* that owner's unlock flag cleared */
		unsigned char *ul = G_(host_tri[(OTP_VA - 0x089C1C80u) / 4 + 2 + OTP_SLOT_UNLOCK]);
		for (int i = 0; S32(ul, 20 * i) != -1; i++)
			if (S32(ul, 20 * i) == atoi(getenv("LOCK")) && S32(ul, 20 * i + 4) >= 0)
				G_(PA + 0x8000)[S32(ul, 20 * i + 4) >> 3] &= (unsigned char)~(1u << (S32(ul, 20 * i + 4) & 7));
	}
	*(unsigned int *)G_(G_NET_VA) = PA + 0x9000;
	*(unsigned int *)G_(G_PAD_VA) = PA + 0xA000;
	U32(G_(PA + 0xA0C0), 0x34) = PA + 0xA800;
	for (unsigned int k = 0x08; k <= 0x20; k += 8) { U16(G_(PA + 0xA800), k) = 0; U32(G_(PA + 0xA800), k + 4) = 0x0F000000u + k; }
	*(unsigned int *)G_(0x089D7830u) = PA + 0xC000;                        /* picture manager */
	unsigned char *panel = G_(PA + 0x1000), *arr = G_(PA + 0x2000);
	U32(panel, 0) = (unsigned int)atoi(getenv("ITEM") ? getenv("ITEM") : "100");
	U32(panel, 4) = PA + 0x2000; U32(panel, 0x14) = 0x81; U32(panel, 0xFC) = (unsigned int)strtoul(getenv("MASK") ? getenv("MASK") : "0", 0, 16);
	for (unsigned int k = 1; k <= 32; k++) {                                /* face k: element, draw node, own picture */
		unsigned char *el = G_(PA + 0x3000 + 0x40 * k), *nd = G_(PA + 0x5000 + 0x40 * k);
		U32(arr, 4 * (0x81 + k + 1)) = PTR32(el);
		U32(el, 0x24) = PTR32(nd);
		U32(nd, 0x10) = m_picfind(0, 5, 3146 + (int)(k == 32 ? 33 : k));   /* face 32 shows Sora (1.0) */
	}
	printf("step open\n"); fflush(stdout);
	p36_panel_open(0x1234, panel);
	g_held = 0; p36_panel_frame(0x1234, panel);
	printf("step R\n"); fflush(stdout);
	g_held = 0x20000; p36_panel_frame(0x1234, panel);
	printf("count=%d faces", S32(panel, 0xF0));
	for (unsigned int k = 1; k <= 6; k++) printf(" %d", U16(P32(P32(G_(PA + 0x3000 + 0x40 * k), 0x24), 0x10), 8));
	printf("\nstep R held\n");
	p36_panel_frame(0x1234, panel);
	printf("step release\n");
	g_held = 0; p36_panel_frame(0x1234, panel);
	printf("step L\n");
	g_held = 0x10000; p36_panel_frame(0x1234, panel);
	printf("faces");
	for (unsigned int k = 1; k <= 6; k++) printf(" %d", U16(P32(P32(G_(PA + 0x3000 + 0x40 * k), 0x24), 0x10), 8));
	printf("\nflips=%u\n", g_extra.grid_flips);
	return 0;
}
#endif
void *host_fn(unsigned int a)
{
	switch (a) {
	case 0x08B326C4: return (void *)m_tapped;
	case 0x088D9F5C: return (void *)m_flash;
	case 0x088A6A78: return (void *)m_kill;
	case 0x088A9DE8: return (void *)m_spawn;
	case 0x088A6C70: return (void *)m_stop;
	case 0x088DA060: return (void *)m_free;
	case 0x08834DF4: return (void *)m_show;
	case 0x08856D48: return (void *)m_banner;
	case 0x08856A58: return (void *)m_bclr;
	case 0x0882FA10: return (void *)m_motion;
	case 0x0882FB90: return (void *)m_queue;
	case 0x0884EA08: return (void *)m_voice;
	case 0x08834C10: return (void *)m_action;
	case 0x088359A8: return (void *)m_setpos;
	case 0x08AFD170: return (void *)m_event;
	case 0x08B34378: return (void *)m_isex;
	case 0x08836DAC: return (void *)m_hitdir;
	case 0x08808468: return (void *)m_direct;
	case 0x089A38E0: return (void *)m_vsub;
	case 0x089A3BC8: return (void *)m_vnorm;
	case 0x08ADA2F8: return (void *)m_deflect;
#ifdef HK_MAGIC_V
	case 0x088D60E4: return (void *)m_newflag;
	case 0x088D5E0C: return (void *)m_costumes;
	case 0x088D9CFC: return (void *)m_hide;
#endif
#ifdef OTP_SLOT_PANELTEX
	case 0x088D0684: return (void *)m_picfind;
	case 0x088DB10C: return (void *)m_picrel;
#endif
	}
	fprintf(stderr, "no mock for game function 0x%08x\n", a);
	exit(3);
}
void *host_mem(unsigned int a) { return (void *)(unsigned long)a; }

/* the asm owner test of wrap_exrun, in C */
static void exrun_path(unsigned char *f)
{
	unsigned char *rec = P32(f, 0x2F8);
	unsigned int o;
	g_extra.stub_calls[STUB_EXRUN]++;
	if (!rec)
		return;
	o = (unsigned int)rec[6] - 33u;
	if (o < 31 && (g_exrun_owners >> o & 1))
		beh_exrun(f);
}

/* ---------------------------------------------------------------- behaviour scenario (mode 2) */
static unsigned int rd32(unsigned int a) { return *(unsigned int *)(unsigned long)a; }
static void wr32(unsigned int a, unsigned int v) { *(unsigned int *)(unsigned long)a = v; }
static float rdf(unsigned int a) { float f; memcpy(&f, (void *)(unsigned long)a, 4); return f; }
static void fill_rule(unsigned int c, int mode)
{
	unsigned int S = rd32(c + 0x14);
	float v;
	if (rd32(S) != 1)
		return;
	v = mode ? 50.0f : (rd32(S + 4) >= 19 ? 100.0f : (float)rd32(S + 4) * 4.0f);
	memcpy((void *)(unsigned long)(S + 0x14), &v, 4);
}
/* one stub call the way its wrapper does it, + the vanilla tail of the fallback */
static void stub_call(unsigned int n, unsigned int a0, unsigned int a1, unsigned int a2, unsigned int a3,
		      unsigned int s0, unsigned int s1, unsigned int fp, unsigned int f12, unsigned int s3, unsigned int s7,
		      unsigned int sp)
{
	float fl;
	memcpy(&fl, &f12, 4);
	printf("C %u\n", n);
	switch (n) {
	case STUB_TRI_DISPATCH:
		if (!beh_tri_dispatch((unsigned char *)(unsigned long)a0)) {
			unsigned int f = rd32(a0), rec = f ? rd32(f + 0x2F8) : 0;
			printf("G %08x %08x\n", rec && *(unsigned char *)(unsigned long)(rec + 6) >= 33 ? 0x08A3A0B8u : 0x08A3A638u, a0);
		}
		break;
	case STUB_TRI_BAR_VOICE:
		if (!beh_tri_bar((float *)(unsigned long)a0, (unsigned char *)(unsigned long)s0, fl))
			wr32(a0, f12);                  /* fallback j 0x088D9AEC = *(a0) = f12 */
		break;
	case STUB_TRI_PROMPT:
		printf("G 08a3dbd0 %08x %x\n", a0, beh_tri_prompt((unsigned char *)(unsigned long)s0, (int)a1));
		break;
	case STUB_TRI_EXIT:
		if (beh_tri_exit((unsigned char *)(unsigned long)a0, (unsigned char *)(unsigned long)s0, (int)a2))
			printf("R to 08a3fce0\n");
		else
			printf("G 08834c10 %08x %x %x\n", a0, a1, a2);
		break;
	case STUB_TRI_VT5C:
		if (beh_tri_vt5c((unsigned char *)(unsigned long)a0))
			printf("R v0 -1\n");
		else {
			unsigned int v = rd32(a0 + 8);
			printf("R v0 %d\n", v == 0 || v == 2 ? -1 : 0);  /* the vanilla function 0x08A3A084 */
		}
		break;
	case STUB_EE_HIT:
		beh_ee_hit((unsigned char *)(unsigned long)a0, (int)a1, (int *)(unsigned long)a2, (unsigned char *)(unsigned long)s1);
		printf("G 08afd170 %08x %x *%x\n", a0, a1, rd32(a2));
		break;
	case HT_EE_GUARD:
		beh_ee_guard((unsigned char *)(unsigned long)a0, (unsigned char *)(unsigned long)a1, (unsigned char *)(unsigned long)fp);
		break;
	case HT_EE_PROJ:
		beh_ee_proj((unsigned char *)(unsigned long)a0, (unsigned char *)(unsigned long)a1,
			    (unsigned char *)(unsigned long)rd32(s0 + 0x100));
		break;
	case HT_HPROW:
		printf("R a1 %x\n", beh_hprow((unsigned char *)(unsigned long)fp, (int)a1));
		break;
	case STUB_CROWN_DRAIN: {                /* wrap_helm: f12 *= f13 (a3 = f13 bits), asm owner test, beh_helm */
		float x, y;
		unsigned int f = rd32(s0 + 8), rec = f ? rd32(f + 0x2F8) : 0, o, v, b12, b13 = a3;
		memcpy(&x, &f12, 4); memcpy(&y, &a3, 4);
		x = x * y;
		o = rec ? *(unsigned char *)(unsigned long)(rec + 6) - 33u : 99u;
		if (rec && o < 31 && (g_helm_owners >> o & 1)) {
			v = beh_helm((unsigned char *)(unsigned long)f);
			if (v) {
				b13 = v; memcpy(&y, &v, 4); x = x * y;
			}
		}
		memcpy(&b12, &x, 4);
		printf("G 08aec168 f%08x f%08x\n", b12, b13);
		break;
	}
	case STUB_REFLECT_C1:                   /* wrap_c1: s0 = kind, s3 = defender; exit j 0x0880A38C / move a0,s1 */
		if (s0 == 4 && beh_c1((unsigned char *)(unsigned long)s3))
			s0 = 0xC;
		printf("G 0880a38c %08x %x\n", s1, s0);
		break;
	case STUB_REFLECT_C2:                   /* wrap_c2: beh_c2(*(sp+0x200), fp, s7, s3), then FUN_0884a53c(a0,a1,a2) */
		beh_c2((unsigned char *)(unsigned long)rd32(sp + 0x200), (unsigned char *)(unsigned long)fp,
		       (unsigned char *)(unsigned long)s7, (int)s3);
		printf("G 0884a53c %08x %08x %x\n", a0, a1, a2);
		break;
	case STUB_REFLECT_C3: {                 /* wrap_c3: beh_c3(s0, a1) >= 0 -> v0, else FUN_08adb330(a0, a1) */
		int r = beh_c3((unsigned char *)(unsigned long)s0, (int)a1);
		if (r >= 0)
			printf("R v0 %d\n", r);
		else
			printf("G 08adb330 %x %x\n", a0, a1);
		break;
	}
	case STUB_REFLECT_C7:                   /* wrap_c7: s1 = a0; beh_c7(s0, a0): 1 -> v0 = 1 + 0x08ADAD38, 0 -> 0x08ADAD34 */
		if (beh_c7((unsigned char *)(unsigned long)s0, (unsigned char *)(unsigned long)a0))
			printf("G 08adad38 1\n");
		else
			printf("G 08adad34\n");
		break;
	case STUB_ITEM_SHIELD:                  /* wrap_shield: beh_shield(a0 = hit), then FUN_089a3890(a0) */
		beh_shield((unsigned char *)(unsigned long)a0);
		printf("G 089a3890 %08x\n", a0);
		break;
	}
	(void)a3;
}
/* step 4: the vanilla callee of ELIG (FUN_088c1998) / MENU_FIX (FUN_08af8e14), same rule as the Python mock */
static unsigned int mock_mask(unsigned int a0, unsigned int a1) { return 0x5A000000u | (a0 & 0xFFFFu) << 8 | (a1 & 0xFFu); }
/* one item / menu stub call (op X) the way its wrapper does it (step 4). The asm fast paths of 13 / 16 / 22 / 24 only
 * skip calls whose C would change nothing, so the harness calls the C directly. */
static void stub_call_item(unsigned int n, unsigned int a0, unsigned int a1, unsigned int a2, unsigned int a3,
			   unsigned int s0, unsigned int s1, unsigned int s2, unsigned int s3, unsigned int s4,
			   unsigned int t0, unsigned int sp)
{
	unsigned char *P;
	(void)sp;
	printf("X %u\n", n);
	switch (n) {
	case STUB_ITEM_ENSURE:                  /* wrap_ensure: C, then vanilla[13] = lw a2,0x15f4(a0) / j 0x088B8FD8 */
		beh_item_ensure((unsigned char *)(unsigned long)a0);
		printf("G 088b8fd8 %08x %x\n", a0, rd32(a0 + 0x15F4));
		break;
	case STUB_ITEM_NEWGAME:                 /* wrap_newgame: C, then the empty FUN_088b87ac (jr ra: not printed) */
		beh_item_newgame((unsigned char *)(unsigned long)a0);
		break;
	case STUB_ITEM_ELIG: {                  /* wrap_elig: v = FUN_088c1998(a0, a1); v0 = beh_item_elig(v, a0, s0) */
		unsigned int v = mock_mask(a0, a1);
		printf("G 088c1998 %08x %x\n", a0, a1);
		printf("R v0 %x\n", beh_item_elig(v, (unsigned char *)(unsigned long)a0, s0));
		break;
	}
	case STUB_ITEM_ROWMASK:                 /* wrap_rowmask: a1 = beh_item_rowmask(s0, s2) */
		printf("R a1 %x\n", beh_item_rowmask((unsigned char *)(unsigned long)s0, s2));
		break;
	case STUB_ITEM_MENU: {                  /* wrap_menufix: v = FUN_08af8e14(a0, a1); v0 = beh_item_menufix(v, a0, a1) */
		unsigned int v = mock_mask(a0, a1);
		printf("G 08af8e14 %08x %08x\n", a0, a1);
		printf("R v0 %x\n", beh_item_menufix(v, (unsigned char *)(unsigned long)a0, (unsigned char *)(unsigned long)a1));
		break;
	}
	case STUB_ITEM_PICID3:                  /* wrap_picid3: a0 = beh_picid(a1, s3) (base + owner - 1 for the rest) */
		printf("R a0 %x\n", beh_picid(a1, s3));
		break;
	case STUB_ITEM_PICID0:
		printf("R a0 %x\n", beh_picid(a1, s0));
		break;
	case STUB_ITEM_STASH:                   /* wrap_stash: remember a3, then vanilla[21] (j 0x088BE644) */
		g_scale_rec = a3;
		printf("G 088be644 %08x\n", a0);
		break;
	case STUB_ITEM_SCALE:                   /* wrap_scale: beh_item_scale(a3), then FUN_088bdb2c(a0..a3, t0) */
		beh_item_scale((unsigned char *)(unsigned long)a3);
		printf("G 088bdb2c %08x %x %x %08x %x\n", a0, a1, a2, a3, t0);
		break;
	case STUB_PANEL_LIT:                    /* wrap_panel_lit: a0 = beh_panel_lit(a0, s2, s1, s4) */
		P = (unsigned char *)(unsigned long)s1;
		printf("R a0 %x\n", beh_panel_lit(a0, s2, P, s4));
		break;
	}
	(void)s0; (void)s3;
}
static int beh_mode(const char *path)
{
	char line[8192];
	FILE *sc = fopen(path, "r");
	if (!sc)
		return 2;
	if (mmap((void *)0x40000000ul, 0x30000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) !=
	    (void *)0x40000000ul ||
	    mmap((void *)0x089D0000ul, 0x10000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0) !=
	    (void *)0x089D0000ul) {
		fprintf(stderr, "cannot map the fake game memory\n");
		return 4;
	}
	while (fgets(line, sizeof line, sc)) {
		unsigned int a, b, v[9];
		char *p = line;
		if (line[0] == 'M') {                   /* M addr hexbytes */
			unsigned char *d;
			if (sscanf(line + 2, "%x", &a) != 1) return 5;
			d = (unsigned char *)(unsigned long)a;
			p = strchr(line + 2, ' ') + 1;
			while (p[0] && p[1] && p[0] != '\n') { sscanf(p, "%2x", &b); *d++ = (unsigned char)b; p += 2; }
		} else if (line[0] == 'Q') {            /* Q v... : O-tap queue (appended) */
			int x, k;
			p = line + 1;
			while (sscanf(p, "%d%n", &x, &k) == 1) { taps[ntaps++] = x; p += k; }
		} else if (line[0] == 'P') {            /* P addr value */
			if (sscanf(line + 2, "%x %x", &a, &b) != 2) return 5;
			wr32(a, b);
		} else if (line[0] == 'F') {            /* F ctrl fillmode : one burst frame (S0, fill rule, S1) */
			if (sscanf(line + 2, "%x %x", &a, &b) != 2) return 5;
			printf("F\n");
			stub_call(STUB_TRI_DISPATCH, a, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
			fill_rule(a, (int)b);
			{
				unsigned int S = rd32(a + 0x14), e = rd32(S + 0x5C);
				if (e) {
					float f = rdf(S + 0x14);
					unsigned int fb; memcpy(&fb, &f, 4);
					stub_call(STUB_TRI_BAR_VOICE, e, 0, 0, 0, a, 0, 0, fb, 0, 0, 0);
				}
			}
		} else if (line[0] == 'C') {            /* C n a0 a1 a2 a3 s0 s1 fp f12 [s3 s7 sp] */
			unsigned int w[3] = {0, 0, 0};
			int k = sscanf(line + 2, "%x %x %x %x %x %x %x %x %x %x %x %x", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5],
				       &v[6], &v[7], &v[8], &w[0], &w[1], &w[2]);
			if (k != 9 && k != 12) return 5;
			stub_call(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], w[0], w[1], w[2]);
		} else if (line[0] == 'X') {            /* X n a0 a1 a2 a3 s0 s1 s2 s3 s4 t0 sp (step 4) */
			unsigned int x[12];
			if (sscanf(line + 2, "%x %x %x %x %x %x %x %x %x %x %x %x", &x[0], &x[1], &x[2], &x[3], &x[4], &x[5],
				   &x[6], &x[7], &x[8], &x[9], &x[10], &x[11]) != 12) return 5;
			stub_call_item(x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7], x[8], x[9], x[10], x[11]);
		} else if (line[0] == 'S') {            /* S : step-4 status counters (C-only checks) */
			printf("S menu_guard=%u items=%x pics_scale=%x info=%x\n", g_extra.menu_guard, g_extra.owners_items,
			       g_extra.owners_pics_scale, g_extra.item_info);
		} else if (line[0] == 'D') {            /* D addr words : dump */
			if (sscanf(line + 2, "%x %x", &a, &b) != 2) return 5;
			printf("D %08x", a);
			for (unsigned int i = 0; i < b; i++) printf(" %08x", rd32(a + 4 * i));
			printf("\n");
		} else if (line[0] == 'E') {            /* E : EE state (module .bss; asm: EBOOT 0x089A8EDC) */
			printf("E");
			for (int i = 0; i < 12; i++) printf(" %08x", ((unsigned int *)g_ee_state)[i]);
			printf("\n");
		}
	}
	fclose(sc);
	return 0;
}

int main(int argc, char **argv)
{
	char p[512];
	FILE *e;
	host_code[5] = 0x34060050u; host_code[8] = 0x0E21C4A2u; host_code[9] = 0x02202025u;
	sprintf(p, "%s/eboot.bin", dir());
	if ((e = fopen(p, "rb"))) { if (fread((void *)host_eboot, 4, 128, e)) {} fclose(e); }
	sprintf(p, "%s/tri.bin", dir());
	if ((e = fopen(p, "rb"))) { if (fread((void *)host_tri, 4, 0x240, e)) {} fclose(e); }
#ifdef POOL_SITE_VA
	sprintf(p, "%s/poolsite.bin", dir());
	if ((e = fopen(p, "rb"))) { if (fread((void *)host_pool_site, 4, 18, e)) {} fclose(e); }
#endif
#ifdef OTP2_VA
	sprintf(p, "%s/otp2.bin", dir());
	if ((e = fopen(p, "rb"))) { if (fread((void *)host_otp2, 4, 32, e)) {} fclose(e); }
#endif
	module_start(0, 0);
#ifdef HK_MAGIC_V
#ifdef OTP_SLOT_PANELTEX
	if (argc == 2 && !strcmp(argv[1], "panel")) {
		int r = panel_mode();
		fflush(stdout);
		return r;
	}
#endif
#ifdef OTP_SLOT_SAVEFN
	if (argc == 2 && !strcmp(argv[1], "save")) {
		int r = save_mode();
		fflush(stdout);
		return r;
	}
#endif
	if (argc == 2 && !strcmp(argv[1], "grid")) {
		int r = grid_mode();
		fflush(stdout);
		return r;
	}
#endif
	if (argc == 3 && !strcmp(argv[1], "beh")) {
		int r;
		printf("stub_state=%d written=%08x tri=%x ee=%x\n", g_extra.stub_state, g_extra.stub_written, g_tri_owners,
		       g_extra.owners_ee);
		r = beh_mode(argv[2]);
		fflush(stdout);
		return r;
	}
	struct extra_status *s = &g_extra;
	printf("magic=%08x layout=%u size=0x%x self_ok=%d state=%d step=%u tail=%08x tail2=%08x reg_state=%d "
	       "reg_rows=%u reg_slots=%u stub_state=%d stub_hdr=%08x stub_count=%u stub_written=%08x feat_live=%u "
	       "item_count=%u fx_count=%u flag_ranges=%x first_bad=%x v2_step=%u warn=%u exrun_owners=%x feature1=%x "
	       "feature7=%x api_registry_ok=%d api_count=%u blocks=%d freed=%d abi_disc=%08x abi_module=%08x "
	       "owners_tri=%x owners_ee=%x aux_rows=%x owners_reflect=%x owners_helm=%x owners_shield=%x "
	       "owners_items=%x owners_pics_scale=%x item_info=%x menu_guard=%u\n",
	       s->magic, s->layout, s->size, s->self == (unsigned int)s, s->state, s->step, s->tail, s->tail2,
	       s->reg_state, s->reg_rows, s->reg_slots, s->stub_state, s->stub_hdr, s->stub_count, s->stub_written,
	       s->feat_live, s->item_count, s->fx_count, s->flag_ranges, s->first_bad, s->v2_step, s->warn,
	       g_exrun_owners, extra_feature(1), extra_feature(7), g_api.registry == (void *)g_reg_dense,
	       g_api.registry_count, nblk, freed, s->abi_disc, s->abi_module, s->owners_tri, s->owners_ee, s->aux_rows,
	       s->owners_reflect, s->owners_helm, s->owners_shield, s->owners_items, s->owners_pics_scale, s->item_info,
	       s->menu_guard);
#ifdef RI_IDX_SEEN                     /* engine 2.6.0 (P2.9b, E7 roster id; extra/roster/): status +0x170..+0x17C */
	printf("roster reg=%08x idx=%08x info=%x abi=%08x\n", s->roster_reg, s->roster_idx, s->roster_info, s->reg_abi);
#endif
#ifdef POOL_SITE_VA                     /* engine 2.7.0 (P2.14): status +0x180..+0x18C and the chain block itself */
	printf("pool state=%d extra=%u nodes=%08x bytes=%u head=%08x last=%08x\n", s->pool_state, s->pool_extra,
	       s->pool_nodes, s->pool_bytes, host_eboot[0x4C >> 2], host_eboot[0x50 >> 2]);
	printf("poolmem");
	for (unsigned int i = 0; i < s->pool_bytes; i += 4) printf(" %08x", *(unsigned int *)(unsigned long)(s->pool_nodes + i));
	printf("\n");
#endif
#ifdef OTP_VA                           /* engine 2.8.0 (P3.3): status +0x190..+0x19C, the slot directory, the copies */
	printf("otab state=%d slots=%08x bytes=%u addr=%08x\n", s->otab_state, s->otab_slots, s->otab_bytes, s->otab_addr);
	printf("otpdir");
	for (int i = 0; i < 36; i++) printf(" %08x", host_tri[(OTP_VA - 0x089C1C80u) / 4 + i]);
#ifdef OTP2_VA
	printf("\notp2dir");
	for (int i = 0; i < 32; i++) printf(" %08x", host_otp2[i]);
#endif
	printf("\notabmem");
	for (unsigned int i = 0; i < s->otab_bytes; i += 4) printf(" %08x", *(unsigned int *)(unsigned long)(s->otab_addr + i));
	printf("\n");
#endif
	printf("eboot");
	for (int i = 0x24; i <= 0x5C; i += 4) printf(" %08x", host_eboot[i >> 2]);
	printf("\nfnptr");
	for (int i = 0; i < 32; i++) printf(" %08x", host_tri[(0x089C1CA0 - 0x089C1C80) / 4 + i]);
	printf("\nwraps");
	for (unsigned int i = 0; i < N_STUB_DEFS; i++) printf(" %u:%08x", STUB_DEFS[i].n, PTR32(STUB_DEFS[i].wrap));
	printf("\nvanilla");
	for (int i = 0; i < 32; i++) printf(" %08x", g_vanilla[i]);
	printf("\ndense=%08x\n", (unsigned int)(unsigned long)g_reg_dense);
	printf("franges=%08x n=%u", (unsigned int)(unsigned long)g_franges, g_fr_n);   /* P2.3 published list */
	for (unsigned int i = 0; i < g_fr_n; i++) printf(" %u:%u", g_franges[i] & 0xFFFFu, g_franges[i] >> 16);
	printf("\n");
	for (int i = 1; i < argc; i++) {
		static unsigned char *f, *rec;      /* below 4 GB: game structs hold 32-bit pointers */
		unsigned int owner, motion, ex;
		float sp;
		if (!f) {
			f = mmap(0, 0x1000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
			rec = f + 0x800;
		}
		if (sscanf(argv[i], "%u:%u:%u:%f", &owner, &motion, &ex, &sp) != 4) return 2;
		memset(f, 0, 0x1000);
		rec[6] = (unsigned char)owner;
		*(unsigned int *)(f + 0x2F8) = owner == 999 ? 0 : (unsigned int)(unsigned long)rec;
		*(unsigned short *)(f + 0x180) = (unsigned short)motion;
		f[0x5b2] = ex ? 4 : 0;
		*(float *)(f + 0xBC) = sp;
		if (s->stub_written >> STUB_EXRUN & 1)
			exrun_path(f);
		printf("fighter %s -> %.7f\n", argv[i], *(float *)(f + 0xBC));
	}
	printf("calls7=%u\n", s->stub_calls[STUB_EXRUN]);
	v2_stop();
	printf("after_stop");
	for (int i = 0x24; i <= 0x5C; i += 4) printf(" %08x", host_eboot[i >> 2]);
	printf("\nafter_fnptr");
	for (int i = 0; i < 32; i++) printf(" %08x", host_tri[(0x089C1CA0 - 0x089C1C80) / 4 + i]);
	printf("\n");
#ifdef OTP_VA
	printf("after_otpdir");
	for (int i = 0; i < 36; i++) printf(" %08x", host_tri[(OTP_VA - 0x089C1C80u) / 4 + i]);
	printf("\n");
#endif
#ifdef OTP2_VA
	printf("after_otp2dir");
	for (int i = 0; i < 32; i++) printf(" %08x", host_otp2[i]);
	printf("\n");
#endif
	return 0;
}
