/*
 * EXTRA.PRX engine v2 — Phase 2, P2.4 step 0 (infrastructure + EXRUN pilot). Included by extra.c when ENGINE_V2 is
 * defined (Makefile.v2); one translation unit with the v1 code. Design: notes/phase2/P2.4-behaviour.md §6, built and
 * tested in notes/phase2/P2.4-exrun-pilot.md.
 *
 * 1. EXTRA.REG (disc0:/PSP_GAME/USRDIR/DATA/EXTRA.REG, docs/ENGINE.md §6 v1): whole file read into a temporary
 *    block, every load rule checked (magic/version/sizes, sections inside the file, 32-bit sum, min engine version,
 *    rows ascending 33..63 + valid bit + known feat bits + burst_ctl + key offset). Rows are copied into a DENSE
 *    array (slot = owner - 33, 64 B, empty slots all zero = owner 0, feat 0). Any failure -> nothing published.
 *    Independent of EXTRA.IDX (a layout-R disc has a registry but no index).
 * 2. XSTB stub table: header at the fixed address 0x089A8B24 (6 words: magic, u16 version | u16 count << 16,
 *    fnptr_base, stub_base, fallback_lo, fallback_hi). Version 1 = pilot layout: REG block (REG_PTR, REG_COUNT) at
 *    header + 0x18 / + 0x1C, stub 0 = EXRUN. The module trusts only what the header says (plus the fallback-range
 *    check on every FN_PTR); it never verifies or writes instruction words here (only data words).
 * 3. Publish order: REG_PTR, then REG_COUNT (a reader that sees REG_COUNT != 0 also sees REG_PTR), then the stub
 *    pointers: vanilla[n] = old FN_PTR[n] first, FN_PTR[n] = &wrapper last.
 * 4. EXRUN (stub 0, battle overlay site 0x08B2D380 `jal STUB_0 / swc1 f12,0xbc(s0)`, ra = 0x08B2D388, s0 = fighter):
 *    wrap_exrun counts the call, does the owner test in asm (fast path for every vanilla fighter, every frame), and
 *    for an owner whose row has EX_RUN calls beh_exrun(f): free-run motion 2 + native EX predicate FUN_08B34378 ->
 *    f+0xBC *= row.ex_run_mult. Always ends in vanilla[0] (= the disc fallback `j 0x088374B0 / move a0,s0`) with
 *    the original ra.
 */
#define MAGIC_XSTB  0x42545358u        /* bytes "XSTB" */
#define MAGIC_REG   0x47455258u        /* bytes "XREG" */
#define MAGIC_TAIL2 0x32525458u        /* bytes "XTR2" */
#define REG_PATH    "disc0:/PSP_GAME/USRDIR/DATA/EXTRA.REG"
#define REG_MAX_FILE 0x10000u          /* 64 KB: far above any real roster (Sora = 220 B) */
#define REG_ROW     64u
#define REG_FIRST   33u
#define REG_LAST    63u
#define REG_MAX_SLOTS 31u
#define FEAT_KNOWN  0x3FFu             /* feature ids 1..10 (ENGINE.md §5) */
#define FEAT_EX_RUN 1u
#define XSTB_VA     0x089A8B24u        /* fixed forever: the first word EXRUN freed */
#define XSTB_VERSION 1u                /* pilot layout: REG block at +0x18/+0x1C, stub 0 = EXRUN */
#define EBOOT_LO    0x08804000u        /* every header address must point into the EBOOT image */
#define EBOOT_HI    0x089DD3C0u
#define STUB_EXRUN  0u
#define MAX_STUBS   32u

/* g_extra.reg_state */
enum { REG_LIVE = 2, REG_NONE = -1, REG_BAD_HEADER = -2, REG_ALLOC = -3, REG_SHORT = -4, REG_BAD_ROW = -5,
       REG_BAD_SUM = -6, REG_TOO_NEW = -7, REG_BAD_SECTION = -8 };
/* g_extra.stub_state */
enum { STB_WRITTEN = 2, STB_NOTHING = 1, STB_NO_TABLE = -1, STB_BAD_HEADER = -2, STB_OUTSIDE = -3, STB_REG_TAKEN = -4 };
#define W_REG_TAKEN 0x10u               /* warn bit: REG block on disc was not 0 -> nothing published */

typedef struct {
	unsigned int magic;
	unsigned short version, hdr, row_size, row_count;
	unsigned int rows_off, io_off;
	unsigned short item_lo, item_count;
	unsigned int fx_off, fx_count, fm_off;
	unsigned short flag_lo, flag_bits;
	unsigned int aux_off, aux_size, st_off, st_size, sum, min_engine;
} RegHdr;
typedef char reg_hdr_is_64[sizeof(RegHdr) == 0x40 ? 1 : -1];
#ifndef HOST_TEST                       /* (host: 8-byte pointers, 0x150 B; layout checked on the PSP build) */
typedef char status_v2_size[sizeof(struct extra_status) == 0x140 ? 1 : -1];
typedef char stub_calls_at_c0[__builtin_offsetof(struct extra_status, stub_calls) == 0xC0 ? 1 : -1];
#endif

/* row fields the engine reads (ENGINE.md §4) */
#define ROW_OWNER(r)    ((r)[0])
#define ROW_FLAGS(r)    ((r)[1])
#define ROW_FEAT(r)     (*(const unsigned short *)((r) + 0x02))
#define ROW_BURST(r)    ((r)[0x26])
#define ROW_EXRUN(r)    (*(const float *)((r) + 0x28))
#define ROW_KEYOFF(r)   (*(const unsigned int *)((r) + 0x2C))

unsigned char *g_reg_dense;             /* slots * 64 B */
unsigned int g_reg_slots;
unsigned int g_feat_owners[11];         /* [id] bit (owner - 33) = that owner's row has feature id */
unsigned int g_exrun_owners;            /* EX_RUN rows with a usable multiplier (read by wrap_exrun) */
unsigned int g_vanilla[MAX_STUBS];      /* FN_PTR values found on disc (= fallbacks) */

#ifdef HOST_TEST
extern volatile unsigned int host_eboot[128];          /* stands for VA 0x089A8B00..0x089A8D00 */
static volatile unsigned int *eboot_word(unsigned int va)
{
	return (va >= 0x089A8B00u && va < 0x089A8D00u && !(va & 3)) ? &host_eboot[(va - 0x089A8B00u) >> 2] : 0;
}
int host_is_ex(void *f);
#define IS_EX(f) host_is_ex(f)
void wrap_exrun(void);
#define PTR32(p) ((unsigned int)(unsigned long)(p))
#else
static volatile unsigned int *eboot_word(unsigned int va) { return (volatile unsigned int *)va; }
#define IS_EX(f) (((int (*)(void *))0x08B34378)(f))     /* native EX Mode predicate (battle overlay) */
#define PTR32(p) ((unsigned int)(p))

/* Stub 0 wrapper. Entered from STUB_0 (`jr at`) with ra = 0x08B2D388 (hook site + 8), s0 = fighter; caller-saved
 * registers are free (the hook replaced a jal). Owner test first, in asm: *(*(s0+0x2F8)+6) - 33 < 31 and bit set in
 * g_exrun_owners -> beh_exrun(s0). Every path ends in vanilla[0] with the original ra. */
__asm__(
	".set push\n.set noreorder\n.set noat\n"
	".globl wrap_exrun\n"
	"wrap_exrun:\n"
	"  lui   $t0, %hi(g_extra + 0xC0)\n"
	"  lw    $t1, %lo(g_extra + 0xC0)($t0)\n"
	"  addiu $t1, $t1, 1\n"
	"  sw    $t1, %lo(g_extra + 0xC0)($t0)\n"       /* stub_calls[0]++ */
	"  lw    $t0, 0x2f8($s0)\n"
	"  beqz  $t0, 9f\n"
	"  nop\n"
	"  lbu   $t0, 6($t0)\n"                         /* owner byte */
	"  lui   $t1, %hi(g_exrun_owners)\n"
	"  lw    $t1, %lo(g_exrun_owners)($t1)\n"
	"  addiu $t0, $t0, -33\n"
	"  sltiu $t2, $t0, 31\n"
	"  beqz  $t2, 9f\n"
	"  srlv  $t1, $t1, $t0\n"
	"  andi  $t1, $t1, 1\n"
	"  beqz  $t1, 9f\n"
	"  nop\n"
	"  addiu $sp, $sp, -16\n"
	"  sw    $ra, 0($sp)\n"
	"  jal   beh_exrun\n"
	"  move  $a0, $s0\n"
	"  lw    $ra, 0($sp)\n"
	"  addiu $sp, $sp, 16\n"
	"9:\n"
	"  lui   $t9, %hi(g_vanilla)\n"
	"  lw    $t9, %lo(g_vanilla)($t9)\n"
	"  jr    $t9\n"                                 /* fallback: j 0x088374B0 / move a0,s0 */
	"  nop\n"
	".set pop\n");
extern void wrap_exrun(void);
#endif

/* EXRUN behaviour (feature 1 EX_RUN): only called for owners whose row has EX_RUN (wrap_exrun checked). */
void beh_exrun(unsigned char *f)
{
	unsigned char *rec = *(unsigned char **)(f + 0x2F8);
	unsigned int o = (unsigned int)rec[6] - REG_FIRST;
	const unsigned char *r;
	float m;
	if (o >= g_reg_slots)
		return;
	r = g_reg_dense + o * REG_ROW;
	m = ROW_EXRUN(r);
	if (!(ROW_FEAT(r) & (1u << (FEAT_EX_RUN - 1))) || !(m > 0.0f && m <= 4.0f))
		return;
	if (*(unsigned short *)(f + 0x180) != 2)         /* free run (grounded) only */
		return;
	if (!IS_EX(f))                                  /* also false during an EX Burst */
		return;
	*(float *)(f + 0xBC) *= m;                      /* fresh value every call: never compounds */
}

/* XAPI feature(id): bit (owner - 33) set = that registry row uses feature id (0 = off for everyone) */
int extra_feature(unsigned int id)
{
	return id >= 1 && id <= 10 ? (int)g_feat_owners[id] : 0;
}

static int sec_ok(unsigned int off, unsigned int len, unsigned int hdr, unsigned int size)
{
	return off >= hdr && len <= size && off <= size - len;
}

static int reg_load(void)
{
	SceUID fd, blk, dblk;
	int size;
	unsigned int i, sum = 0, last = 0, slots;
	unsigned char *b;
	const RegHdr *h;

	fd = sceIoOpen(REG_PATH, PSP_O_RDONLY, 0);
	if (fd < 0)
		return REG_NONE;
	g_extra.v2_step = 2;
	size = sceIoLseek32(fd, 0, PSP_SEEK_END);
	if (size < (int)sizeof(RegHdr) || (unsigned int)size > REG_MAX_FILE || (size & 3) ||
	    sceIoLseek32(fd, 0, PSP_SEEK_SET) != 0) {
		sceIoClose(fd);
		return REG_BAD_HEADER;
	}
	g_extra.reg_file_size = (unsigned int)size;
	blk = sceKernelAllocPartitionMemory(2, "xtra_regf", PSP_SMEM_Low, (unsigned int)size, 0);
	if (blk < 0) {
		sceIoClose(fd);
		return REG_ALLOC;
	}
	b = sceKernelGetBlockHeadAddr(blk);
	if (!read_full(fd, b, (unsigned int)size)) {
		sceIoClose(fd);
		sceKernelFreePartitionMemory(blk);
		return REG_SHORT;
	}
	sceIoClose(fd);
	h = (const RegHdr *)b;
#define REG_FAIL(code) do { sceKernelFreePartitionMemory(blk); return (code); } while (0)
	if (h->magic != MAGIC_REG || h->version != 1 || h->hdr < sizeof(RegHdr) || (h->hdr & 3) ||
	    h->hdr > (unsigned int)size || h->row_size < REG_ROW || (h->row_size & 3) || h->row_count > REG_MAX_SLOTS)
		REG_FAIL(REG_BAD_HEADER);
	if (!sec_ok(h->rows_off, (unsigned int)h->row_size * h->row_count, h->hdr, size) ||
	    !sec_ok(h->io_off, h->item_count, h->hdr, size) ||
	    h->fx_count > (unsigned int)size / 8 || !sec_ok(h->fx_off, h->fx_count * 8, h->hdr, size) ||
	    !sec_ok(h->fm_off, ((unsigned int)h->flag_bits + 7) >> 3, h->hdr, size) ||
	    !sec_ok(h->aux_off, h->aux_size, h->hdr, size) || !sec_ok(h->st_off, h->st_size, h->hdr, size) ||
	    (h->rows_off & 3))
		REG_FAIL(REG_BAD_SECTION);
	for (i = h->hdr; i < (unsigned int)size; i += 4)
		sum += *(const unsigned int *)(b + i);
	if (sum != h->sum)
		REG_FAIL(REG_BAD_SUM);
	if (h->min_engine > ENGINE_VERSION)
		REG_FAIL(REG_TOO_NEW);
	g_extra.v2_step = 3;
	for (i = 0; i < h->row_count; i++) {
		const unsigned char *r = b + h->rows_off + i * h->row_size;
		unsigned int own = ROW_OWNER(r);
		if (own < REG_FIRST || own > REG_LAST || own <= last || !(ROW_FLAGS(r) & 1) || (ROW_FEAT(r) & ~FEAT_KNOWN) ||
		    (ROW_BURST(r) != 0xFF && ROW_BURST(r) != 0x80) || ROW_KEYOFF(r) >= h->st_size) {
			g_extra.first_bad = own | i << 8;
			REG_FAIL(REG_BAD_ROW);
		}
		last = own;
	}
	slots = h->row_count ? last - (REG_FIRST - 1) : 0;
	g_extra.reg_rows = h->row_count;
	g_extra.item_count = h->item_count;
	g_extra.fx_count = h->fx_count;
	g_extra.flag_bits = h->flag_bits;
	if (slots) {
		unsigned int *d;
		dblk = sceKernelAllocPartitionMemory(2, "xtra_reg", PSP_SMEM_High, slots * REG_ROW, 0);
		if (dblk < 0)
			REG_FAIL(REG_ALLOC);
		g_reg_dense = sceKernelGetBlockHeadAddr(dblk);
		d = (unsigned int *)g_reg_dense;
		for (i = 0; i < slots * REG_ROW / 4; i++)
			d[i] = 0;
		for (i = 0; i < h->row_count; i++) {
			const unsigned int *s = (const unsigned int *)(b + h->rows_off + i * h->row_size);
			unsigned int k, o = ((const unsigned char *)s)[0] - REG_FIRST, f;
			unsigned int *t = (unsigned int *)(g_reg_dense + o * REG_ROW);
			float m;
			for (k = 0; k < REG_ROW / 4; k++)
				t[k] = s[k];
			f = ROW_FEAT((const unsigned char *)t);
			g_extra.feat_live |= f;
			for (k = 1; k <= 10; k++)
				if (f >> (k - 1) & 1)
					g_feat_owners[k] |= 1u << o;
			m = ROW_EXRUN((const unsigned char *)t);
			if ((f & (1u << (FEAT_EX_RUN - 1))) && m > 0.0f && m <= 4.0f)
				g_exrun_owners |= 1u << o;
		}
	}
	sceKernelFreePartitionMemory(blk);
#undef REG_FAIL
	g_reg_slots = slots;            /* the module's own readers (beh_*) use this from here on */
	g_extra.reg_addr = PTR32(g_reg_dense);
	g_api.registry = g_reg_dense;
	g_api.registry_count = slots;
	return REG_LIVE;
}

static int addr_ok(unsigned int va, unsigned int len)
{
	return !(va & 3) && va >= EBOOT_LO && va < EBOOT_HI && len <= EBOOT_HI - va;
}

static int stubs_install(void)
{
	volatile unsigned int *hd = eboot_word(XSTB_VA), *fnp, *regp, *regc;
	unsigned int ver, count, fn_base, st_base, fb_lo, fb_hi, old;

	if (!hd || hd[0] != MAGIC_XSTB)
		return STB_NO_TABLE;
	g_extra.stub_hdr = XSTB_VA;
	ver = hd[1] & 0xFFFFu;
	count = hd[1] >> 16;
	fn_base = hd[2];
	st_base = hd[3];
	fb_lo = hd[4];
	fb_hi = hd[5];
	g_extra.stub_count = count;
	if (ver != XSTB_VERSION || !count || count > MAX_STUBS || !addr_ok(fn_base, 4 * count) ||
	    !addr_ok(st_base, 16 * count) || !addr_ok(fb_lo, 4) || fb_hi <= fb_lo || fb_hi > EBOOT_HI)
		return STB_BAD_HEADER;
	g_extra.v2_step = 5;
	if (g_extra.reg_state != REG_LIVE || !g_reg_slots)
		return STB_NOTHING;     /* no registry: every stub stays on its fallback (vanilla) */
	regp = eboot_word(XSTB_VA + 0x18);
	regc = eboot_word(XSTB_VA + 0x1C);
	if (!regp || !regc || *regp || *regc) {
		g_extra.warn |= W_REG_TAKEN;
		return STB_REG_TAKEN;
	}
	/* 1. registry pointers (REG_PTR first, REG_COUNT last) */
	*regp = PTR32(g_reg_dense);
	*regc = g_reg_slots;
	g_extra.reg_slots = *regc;
	/* 2. stub pointers, only for stubs this module implements and some row uses */
	if (g_exrun_owners && STUB_EXRUN < count) {
		fnp = eboot_word(fn_base + 4 * STUB_EXRUN);
		old = fnp ? *fnp : 0;
		if (!fnp || old < fb_lo || old >= fb_hi) {
			g_extra.first_bad = 0x100u | STUB_EXRUN;
			return STB_OUTSIDE;
		}
		g_vanilla[STUB_EXRUN] = old;
		*fnp = PTR32(wrap_exrun);
		if (*fnp == PTR32(wrap_exrun))
			g_extra.stub_written |= 1u << STUB_EXRUN;
	}
	return g_extra.stub_written ? STB_WRITTEN : STB_NOTHING;
}

static void v2_start(void)
{
	g_extra.tail2 = MAGIC_TAIL2;
	g_extra.v2_step = 1;
	g_extra.reg_state = reg_load();
	g_extra.v2_step = 4;
	g_extra.stub_state = stubs_install();
	g_extra.v2_step = 6;
}

static void v2_stop(void)
{
	volatile unsigned int *hd = eboot_word(XSTB_VA);
	if (g_extra.stub_written & (1u << STUB_EXRUN)) {
		volatile unsigned int *fnp = eboot_word(hd[2] + 4 * STUB_EXRUN);
		if (fnp && *fnp == PTR32(wrap_exrun))
			*fnp = g_vanilla[STUB_EXRUN];
	}
	if (g_extra.reg_slots) {
		*eboot_word(XSTB_VA + 0x1C) = 0;
		*eboot_word(XSTB_VA + 0x18) = 0;
	}
}
