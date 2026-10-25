/*
 * EXTRA.PRX engine v2 — Phase 2, P2.4. Included by extra.c when ENGINE_V2 is defined (Makefile.v2); one translation
 * unit with the v1 code. Step 0 (EXRUN pilot, XSTB v1): notes/phase2/P2.4-exrun-pilot.md; its module is frozen in
 * extra/pilot/. Step 1 (XSTB v2: TRI + EE_HIT + temporary EE_GUARD/EE_PROJ/TRI_HPROW stubs 29-31):
 * notes/phase2/P2.4-tri.md; that module (2.1.1) is frozen in extra/tri2/. Step 2 (this code, XSTB v2 with the
 * STUBS_V2R list: + Reflect C1/C2/C3/C7 and HELM, stubs 6 and 8-12; C4 = fallback only; 29-31 gone):
 * notes/phase2/P2.4-reflect.md; that module (2.2.0) is frozen in extra/reflect/. Step 3 (this code, STUBS_V2S: + SHIELD
 * stub 20, Save the King): notes/phase2/P2.4-shield.md. Design: notes/phase2/P2.4-behaviour.md, docs/ENGINE.md §"Registry + stubs v2".
 *
 * 1. EXTRA.REG (disc0:/PSP_GAME/USRDIR/DATA/EXTRA.REG, docs/ENGINE.md §6 v1): whole file read into a temporary
 *    block, every load rule checked (magic/version/sizes, sections inside the file, 32-bit sum, min engine version,
 *    rows ascending 33..63 + valid bit + known feat bits + burst_ctl + key offset, item_fx <= 32 rows, item_owner <=
 *    256 ids, aux records "behaviours-v1 aux" inside the aux section and owned by a row). Rows are copied into a DENSE
 *    array (slot = owner - 33, 64 B, empty slots all zero = owner 0, feat 0); item effects and the aux TRI / EE records
 *    into module tables; feature owner masks are built. Any failure -> nothing published. Independent of EXTRA.IDX.
 * 2. XSTB stub table: header at the fixed address 0x089A8B24 (magic, u16 version | u16 count << 16, fnptr_base,
 *    stub_base, fallback_lo, fallback_hi); REG block at header + 0x18 (REG_PTR, REG_COUNT, 6 more words, 0 on disc).
 *    Version 2 (this module; version 1 = the step-0 pilot -> stub_state -2): count 32, abi_hash at fnptr_base - 4 must
 *    be STUB_ABI_HASH (extra/stub_abi.h, generated from tools/pkg/engine/p24_stubs.py STUBS_V2S) else -5. The module
 *    trusts only what the header says (plus fallback_lo <= FN_PTR[n] < fallback_hi; FN_PTR[n] == 0 = stub n not on
 *    this disc, skipped); it never verifies or writes instruction words there (only data words).
 * 3. Generic stub writer: STUB_DEFS = {n, owner mask, wrapper}; a stub is installed only when some row uses it.
 *    All needed FN_PTRs are checked first (any outside the fallback area -> -3, nothing written), then REG_PTR,
 *    REG_COUNT (last of the registry), then per stub vanilla[n] = old FN_PTR[n], FN_PTR[n] = &wrapper (stubs last).
 * 4. Wrappers (asm): CALLSITE_WRAP (hook replaced a jal: saves a0-a3, t0-t3, f12-f19, ra; C decides; then return /
 *    tail-jump to vanilla[n]) and hand-written mid-code wrappers for C1 / C7 / HELM (every register the game may
 *    still need survives; frames are multiples of 16, docs/ENGINE.md §10). Each counts its calls in
 *    g_extra.stub_calls[n]. EXRUN and HELM keep an asm fast path (owner mask test before any C).
 */
#include "stub_abi.h"

#define MAGIC_XSTB  0x42545358u        /* bytes "XSTB" */
#define MAGIC_REG   0x47455258u        /* bytes "XREG" */
#define MAGIC_TAIL2 0x32525458u        /* bytes "XTR2" */
#define REG_PATH    "disc0:/PSP_GAME/USRDIR/DATA/EXTRA.REG"
#define REG_MAX_FILE 0x10000u          /* 64 KB: far above any real roster (Sora = 256 B) */
#define REG_ROW     64u
#define REG_FIRST   33u
#define REG_LAST    63u
#define REG_MAX_SLOTS 31u
#define FEAT_KNOWN  0x3FFu             /* feature ids 1..10 (ENGINE.md §5) */
#define FEAT_BIT(id) (1u << ((id) - 1))
#define FEAT_EX_RUN 1u
#define FEAT_REFLECT_GUARD 2u
#define FEAT_ITEM_EFFECTS 5u
#define FEAT_BURST_MODULE 7u
#define FX_EX_DRAIN_MAX 0x40800000u    /* 4.0f: an EX_DRAIN factor must be 0 < v <= 4 */
#define FX_REFLECT_POWER_MAX 3.0f       /* a REFLECT_POWER factor must be 0 < v <= 3 (spot33_exitems SHIELD_MULT range) */
#define XSTB_VA     0x089A8B24u        /* fixed forever: the first word EXRUN freed */
#define REG_BLOCK_WORDS 8u             /* header + 0x18 .. + 0x37 */
#define EBOOT_LO    0x08804000u        /* every header address must point into the EBOOT image */
#define EBOOT_HI    0x089DD3C0u
#define MAX_STUBS   32u
#define ITEM_MAX    256u
#define AUX_TRI     1u
#define AUX_EE      2u

typedef char abi_count_ok[XSTB_V2_COUNT == MAX_STUBS ? 1 : -1];
/* the asm wrappers below use literal stub numbers: keep them equal to the generated list */
typedef char stub_numbers_ok[(STUB_TRI_DISPATCH == 0 && STUB_TRI_BAR_VOICE == 1 && STUB_TRI_PROMPT == 2 &&
			      STUB_TRI_EXIT == 3 && STUB_TRI_VT5C == 4 && STUB_EE_HIT == 5 && STUB_CROWN_DRAIN == 6 &&
			      STUB_EXRUN == 7 && STUB_REFLECT_C1 == 8 && STUB_REFLECT_C2 == 9 && STUB_REFLECT_C3 == 10 &&
			      STUB_REFLECT_C4 == 11 && STUB_REFLECT_C7 == 12 && STUB_ITEM_SHIELD == 20) ? 1 : -1];

/* g_extra.reg_state */
enum { REG_LIVE = 2, REG_NONE = -1, REG_BAD_HEADER = -2, REG_ALLOC = -3, REG_SHORT = -4, REG_BAD_ROW = -5,
       REG_BAD_SUM = -6, REG_TOO_NEW = -7, REG_BAD_SECTION = -8 };
/* g_extra.stub_state */
enum { STB_WRITTEN = 2, STB_NOTHING = 1, STB_NO_TABLE = -1, STB_BAD_HEADER = -2, STB_OUTSIDE = -3, STB_REG_TAKEN = -4,
       STB_BAD_ABI = -5 };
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
#ifndef HOST_TEST                       /* (host: 8-byte pointers; layout checked on the PSP build) */
typedef char status_v2_size[sizeof(struct extra_status) == 0x160 ? 1 : -1];
typedef char stub_calls_at_c0[__builtin_offsetof(struct extra_status, stub_calls) == 0xC0 ? 1 : -1];
typedef char abi_at_140[__builtin_offsetof(struct extra_status, abi_disc) == 0x140 ? 1 : -1];
#endif

/* row fields the engine reads (ENGINE.md §4) */
#define ROW_OWNER(r)    ((r)[0])
#define ROW_FLAGS(r)    ((r)[1])
#define ROW_FEAT(r)     (*(const unsigned short *)((r) + 0x02))
#define ROW_BURST(r)    ((r)[0x26])
#define ROW_EXRUN(r)    (*(const float *)((r) + 0x28))
#define ROW_KEYOFF(r)   (*(const unsigned int *)((r) + 0x2C))
#define ROW_VOICE_BAR(r) ((r)[0x38])     /* params behaviours-v1: u16 items[4], u8 voice_bar, ... */

unsigned char *g_reg_dense;             /* slots * 64 B */
unsigned int g_reg_slots;
unsigned int g_feat_owners[11];         /* [id] bit (owner - 33) = that owner's row has feature id */
unsigned int g_exrun_owners;            /* EX_RUN rows with a usable multiplier (read by wrap_exrun) */
unsigned int g_vanilla[MAX_STUBS];      /* FN_PTR values found on disc (= fallbacks) */

#ifdef HOST_TEST
extern volatile unsigned int host_eboot[128];          /* stands for VA 0x089A8B00..0x089A8D00 */
extern volatile unsigned int host_tri[0x240];          /* stands for VA 0x089C1C80..0x089C2580 */
static volatile unsigned int *eboot_word(unsigned int va)
{
	if (va & 3)
		return 0;
	if (va >= 0x089A8B00u && va < 0x089A8D00u)
		return &host_eboot[(va - 0x089A8B00u) >> 2];
	if (va >= 0x089C1C80u && va < 0x089C2580u)
		return &host_tri[(va - 0x089C1C80u) >> 2];
	return 0;
}
#define PTR32(p) ((unsigned int)(unsigned long)(p))
#else
static volatile unsigned int *eboot_word(unsigned int va) { return (volatile unsigned int *)va; }
#define PTR32(p) ((unsigned int)(p))
#endif

#include "beh.c"

#ifdef HOST_TEST
void wrap_exrun(void);
void wrap_tri_dispatch(void);
void wrap_tri_bar(void);
void wrap_tri_prompt(void);
void wrap_tri_exit(void);
void wrap_tri_vt5c(void);
void wrap_ee_hit(void);
void wrap_helm(void);
void wrap_c1(void);
void wrap_c2(void);
void wrap_c3(void);
void wrap_c7(void);
void wrap_shield(void);
#else
/* ---- asm wrappers. Entered from STUB_n (`jr at`); $at is dead, ra = the hook's return address. ---- */
#define WRAP_CNT(n, r1, r2) \
	"  lui   $" r1 ", %hi(g_extra + 0xC0 + 4 * " n ")\n" \
	"  lw    $" r2 ", %lo(g_extra + 0xC0 + 4 * " n ")($" r1 ")\n" \
	"  addiu $" r2 ", $" r2 ", 1\n" \
	"  sw    $" r2 ", %lo(g_extra + 0xC0 + 4 * " n ")($" r1 ")\n"
#define WRAP_VANILLA(n) \
	"  lui   $t9, %hi(g_vanilla + 4 * " n ")\n" \
	"  lw    $t9, %lo(g_vanilla + 4 * " n ")($t9)\n" \
	"  jr    $t9\n" \
	"  nop\n"
/* call-site wrapper: SETUP may move caller callee-saved registers (s0, s1, fp) into argument registers for CFN;
 * after the call every saved register is restored (v0 = CFN's result) and AFTER decides. */
#define CALLSITE_WRAP(name, n, cfn, setup, after) \
	".globl " name "\n" name ":\n" \
	WRAP_CNT(n, "t9", "t8") \
	"  addiu $sp, $sp, -0x50\n" \
	"  sw    $a0, 0x00($sp)\n  sw    $a1, 0x04($sp)\n  sw    $a2, 0x08($sp)\n  sw    $a3, 0x0c($sp)\n" \
	"  sw    $t0, 0x10($sp)\n  sw    $t1, 0x14($sp)\n  sw    $t2, 0x18($sp)\n  sw    $t3, 0x1c($sp)\n" \
	"  sw    $ra, 0x20($sp)\n" \
	"  swc1  $f12, 0x24($sp)\n  swc1  $f13, 0x28($sp)\n  swc1  $f14, 0x2c($sp)\n  swc1  $f15, 0x30($sp)\n" \
	"  swc1  $f16, 0x34($sp)\n  swc1  $f17, 0x38($sp)\n  swc1  $f18, 0x3c($sp)\n  swc1  $f19, 0x40($sp)\n" \
	setup \
	"  jal   " cfn "\n" \
	"  nop\n" \
	"  lw    $a0, 0x00($sp)\n  lw    $a1, 0x04($sp)\n  lw    $a2, 0x08($sp)\n  lw    $a3, 0x0c($sp)\n" \
	"  lw    $t0, 0x10($sp)\n  lw    $t1, 0x14($sp)\n  lw    $t2, 0x18($sp)\n  lw    $t3, 0x1c($sp)\n" \
	"  lw    $ra, 0x20($sp)\n" \
	"  lwc1  $f12, 0x24($sp)\n  lwc1  $f13, 0x28($sp)\n  lwc1  $f14, 0x2c($sp)\n  lwc1  $f15, 0x30($sp)\n" \
	"  lwc1  $f16, 0x34($sp)\n  lwc1  $f17, 0x38($sp)\n  lwc1  $f18, 0x3c($sp)\n  lwc1  $f19, 0x40($sp)\n" \
	"  addiu $sp, $sp, 0x50\n" \
	after
#define AFTER_HANDLED_RET(n)   "  bnez  $v0, 1f\n  nop\n" WRAP_VANILLA(n) "1:\n  jr    $ra\n  nop\n"
#define AFTER_VANILLA(n)       WRAP_VANILLA(n)
#define AFTER_A1_VANILLA(n)    "  move  $a1, $v0\n" WRAP_VANILLA(n)
#define AFTER_RET              "  jr    $ra\n  nop\n"
/* save / restore of the integer registers a mid-code wrapper keeps (a0-a3, v0, v1, t0-t9, ra: 19 words, frame
 * 0x50 = a multiple of 16, docs/ENGINE.md §10) */
#define MID_SAVE \
	"  addiu $sp, $sp, -0x50\n" \
	"  sw    $a0, 0x00($sp)\n  sw    $a1, 0x04($sp)\n  sw    $a2, 0x08($sp)\n  sw    $a3, 0x0c($sp)\n" \
	"  sw    $v0, 0x10($sp)\n  sw    $v1, 0x14($sp)\n  sw    $t0, 0x18($sp)\n  sw    $t1, 0x1c($sp)\n" \
	"  sw    $t2, 0x20($sp)\n  sw    $t3, 0x24($sp)\n  sw    $t4, 0x28($sp)\n  sw    $t5, 0x2c($sp)\n" \
	"  sw    $t6, 0x30($sp)\n  sw    $t7, 0x34($sp)\n  sw    $t8, 0x38($sp)\n  sw    $t9, 0x3c($sp)\n" \
	"  sw    $ra, 0x40($sp)\n"
#define MID_RESTORE \
	"  lw    $a0, 0x00($sp)\n  lw    $a1, 0x04($sp)\n  lw    $a2, 0x08($sp)\n  lw    $a3, 0x0c($sp)\n" \
	"  lw    $v0, 0x10($sp)\n  lw    $v1, 0x14($sp)\n  lw    $t0, 0x18($sp)\n  lw    $t1, 0x1c($sp)\n" \
	"  lw    $t2, 0x20($sp)\n  lw    $t3, 0x24($sp)\n  lw    $t4, 0x28($sp)\n  lw    $t5, 0x2c($sp)\n" \
	"  lw    $t6, 0x30($sp)\n  lw    $t7, 0x34($sp)\n  lw    $t8, 0x38($sp)\n  lw    $t9, 0x3c($sp)\n" \
	"  lw    $ra, 0x40($sp)\n" \
	"  addiu $sp, $sp, 0x50\n"

__asm__(
	".set push\n.set noreorder\n.set noat\n"
	/* S0 TRI_DISPATCH: a0 = controller; 1 -> TRI ran (return), 0 -> fallback (Garland / Cloud v0) */
	CALLSITE_WRAP("wrap_tri_dispatch", "0", "beh_tri_dispatch", "", AFTER_HANDLED_RET("0"))
	/* S1 TRI_BAR_VOICE: a0 = bar element, f12 = fill, s0 = controller -> beh_tri_bar(bar, ctrl, fill) */
	CALLSITE_WRAP("wrap_tri_bar", "1", "beh_tri_bar", "  move  $a1, $s0\n", AFTER_HANDLED_RET("1"))
	/* S2 TRI_PROMPT: a1 = text, s0 = controller -> a1 = beh_tri_prompt(ctrl, text), then FUN_08a3dbd0 */
	CALLSITE_WRAP("wrap_tri_prompt", "2", "beh_tri_prompt", "  move  $a0, $s0\n", AFTER_A1_VANILLA("2"))
	/* S3 TRI_EXIT: a0 = fighter, a2 = 0, s0 = burst manager; 1 -> return to 0x08A3FCE0 (skip 8600 + queued 101) */
	CALLSITE_WRAP("wrap_tri_exit", "3", "beh_tri_exit", "  move  $a1, $s0\n",
		      "  beqz  $v0, 2f\n  nop\n  lui   $ra, 0x08a4\n  addiu $ra, $ra, -0x320\n  jr    $ra\n  nop\n2:\n"
		      WRAP_VANILLA("3"))
	/* S4 TRI_VT5C (vtable): a0 = controller; 1 -> v0 = -1 (no early banner), 0 -> the vanilla function */
	CALLSITE_WRAP("wrap_tri_vt5c", "4", "beh_tri_vt5c", "",
		      "  beqz  $v0, 2f\n  nop\n  jr    $ra\n  addiu $v0, $zero, -1\n2:\n" WRAP_VANILLA("4"))
	/* S5 EE_HIT: a0 = participant, a1 = 0x10, a2 = &damage, s1 = battle state; always continues to FUN_08afd170 */
	CALLSITE_WRAP("wrap_ee_hit", "5", "beh_ee_hit", "  move  $a3, $s1\n", AFTER_VANILLA("5"))
	/* 9 REFLECT_C2 (EBOOT 0x0880A408 jal FUN_0884a53c): a0 = s7, a1 = fp, a2 = s3 = outcome, defender = the
	 * caller's sp+0x200 (= 0x250 below this frame); beh_c2(defender, fp, s7, s3), then always FUN_0884a53c */
	CALLSITE_WRAP("wrap_c2", "9", "beh_c2",
		      "  lw    $a0, 0x250($sp)\n  move  $a1, $fp\n  move  $a2, $s7\n  move  $a3, $s3\n", AFTER_VANILLA("9"))
	/* 10 REFLECT_C3 (battle 0x08ADA22C jal FUN_08adb330): a0 = projectile kind, a1 = touched kind, s0 = projectile;
	 * beh_c3(s0, a1) >= 0 -> return it (outcome 7), else the vanilla table */
	CALLSITE_WRAP("wrap_c3", "10", "beh_c3", "  move  $a0, $s0\n",
		      "  bltz  $v0, 2f\n  nop\n  jr    $ra\n  nop\n2:\n" WRAP_VANILLA("10"))
	/* 20 ITEM_SHIELD (EBOOT 0x088079AC, the call of FUN_089a3890; a0 = s0 is set in its delay slot): a0 = the hit being built;
	 * beh_shield(a0) may scale its power +0x2a, then always FUN_089a3890 (zeroes hit +0..+0xF, returns a0) with every
	 * argument register restored (R4's SHIELD left a1 = 680 / t3-t7 changed on reflected hits; FUN_089a3890 reads a0
	 * only) */
	CALLSITE_WRAP("wrap_shield", "20", "beh_shield", "", AFTER_VANILLA("20"))
	/* 8 REFLECT_C1 (EBOOT 0x0880A384, entered by j: mid-code in the clash resolver): s0 = defender hit kind, s3 =
	 * defender. Kind 4 and beh_c1(s3) -> s0 = 12. Every register but s0 survives; then vanilla[8] =
	 * `j 0x0880A38C / move a0,s1` (R4's C1 exit) */
	".globl wrap_c1\n"
	"wrap_c1:\n"
	WRAP_CNT("8", "t0", "t2")
	"  addiu $t2, $zero, 4\n"
	"  bne   $s0, $t2, 9f\n"
	"  nop\n"
	MID_SAVE
	"  jal   beh_c1\n"
	"  move  $a0, $s3\n"
	"  beqz  $v0, 1f\n"
	"  nop\n"
	"  addiu $s0, $zero, 0xc\n"
	"1:\n"
	MID_RESTORE
	"9:\n"
	WRAP_VANILLA("8")
	/* 12 REFLECT_C7 (FUN_08adaa68's outcome switch, case 7, entered by jr in its frame): s0 = projectile, a0 =
	 * guarder; s1 = guarder like R4's C7 (FUN_08adaa68's epilogue restores s1). beh_c7 1 -> v0 = 1, epilogue
	 * 0x08ADAD38; 0 -> vanilla[12] (`j 0x08ADAD34` = return 3) */
	".globl wrap_c7\n"
	"wrap_c7:\n"
	WRAP_CNT("12", "t9", "t8")
	"  move  $s1, $a0\n"
	"  addiu $sp, $sp, -0x20\n"
	"  sw    $ra, 0x10($sp)\n"
	"  move  $a1, $a0\n"
	"  jal   beh_c7\n"
	"  move  $a0, $s0\n"
	"  lw    $ra, 0x10($sp)\n"
	"  beqz  $v0, 2f\n"
	"  addiu $sp, $sp, 0x20\n"
	"  lui   $t9, 0x08ae\n"
	"  addiu $t9, $t9, -0x52c8\n"                 /* 0x08ADAD38 */
	"  jr    $t9\n"
	"  addiu $v0, $zero, 1\n"
	"2:\n"
	WRAP_VANILLA("12")
	/* 6 CROWN_DRAIN = HELM (battle 0x08AEC160 call, f24 already loaded in the delay slot; ra = 0x08AEC168):
	 * f12 = f12 * f13 first (the replaced mul.s), owner test in asm (every frame of every fighter in EX Mode),
	 * then for g_helm_owners: v0 = beh_helm(fighter = *(s0+8)) = factor bits -> f13 = factor, f12 *= f13 (R4's HELM
	 * also left f13 = factor). Clobbers only what R4's HELM clobbered on the fast path (a1, t0-t2) and keeps every
	 * other caller-saved int / float register around the C call (frame 0x80). */
	".globl wrap_helm\n"
	"wrap_helm:\n"
	"  mul.s $f12, $f12, $f13\n"
	WRAP_CNT("6", "t0", "t1")
	"  lw    $t0, 8($s0)\n"
	"  beqz  $t0, 9f\n"
	"  nop\n"
	"  lw    $t1, 0x2f8($t0)\n"
	"  beqz  $t1, 9f\n"
	"  nop\n"
	"  lbu   $t1, 6($t1)\n"
	"  lui   $t2, %hi(g_helm_owners)\n"
	"  lw    $t2, %lo(g_helm_owners)($t2)\n"
	"  addiu $t1, $t1, -33\n"
	"  sltiu $a1, $t1, 31\n"
	"  beqz  $a1, 9f\n"
	"  srlv  $t2, $t2, $t1\n"
	"  andi  $t2, $t2, 1\n"
	"  beqz  $t2, 9f\n"
	"  nop\n"
	"  addiu $sp, $sp, -0x80\n"
	"  sw    $a2, 0x00($sp)\n  sw    $a3, 0x04($sp)\n  sw    $v1, 0x08($sp)\n  sw    $t3, 0x0c($sp)\n"
	"  sw    $t4, 0x10($sp)\n  sw    $t5, 0x14($sp)\n  sw    $t6, 0x18($sp)\n  sw    $t7, 0x1c($sp)\n"
	"  sw    $t8, 0x20($sp)\n  sw    $t9, 0x24($sp)\n  sw    $ra, 0x28($sp)\n  sw    $a0, 0x2c($sp)\n"
	"  swc1  $f0, 0x30($sp)\n  swc1  $f1, 0x34($sp)\n  swc1  $f2, 0x38($sp)\n  swc1  $f3, 0x3c($sp)\n"
	"  swc1  $f4, 0x40($sp)\n  swc1  $f5, 0x44($sp)\n  swc1  $f6, 0x48($sp)\n  swc1  $f7, 0x4c($sp)\n"
	"  swc1  $f8, 0x50($sp)\n  swc1  $f9, 0x54($sp)\n  swc1  $f10, 0x58($sp)\n  swc1  $f11, 0x5c($sp)\n"
	"  swc1  $f12, 0x60($sp)\n  swc1  $f14, 0x64($sp)\n  swc1  $f15, 0x68($sp)\n  swc1  $f16, 0x6c($sp)\n"
	"  swc1  $f17, 0x70($sp)\n  swc1  $f18, 0x74($sp)\n  swc1  $f19, 0x78($sp)\n"
	"  jal   beh_helm\n"
	"  move  $a0, $t0\n"
	"  lw    $a2, 0x00($sp)\n  lw    $a3, 0x04($sp)\n  lw    $v1, 0x08($sp)\n  lw    $t3, 0x0c($sp)\n"
	"  lw    $t4, 0x10($sp)\n  lw    $t5, 0x14($sp)\n  lw    $t6, 0x18($sp)\n  lw    $t7, 0x1c($sp)\n"
	"  lw    $t8, 0x20($sp)\n  lw    $t9, 0x24($sp)\n  lw    $ra, 0x28($sp)\n  lw    $a0, 0x2c($sp)\n"
	"  lwc1  $f0, 0x30($sp)\n  lwc1  $f1, 0x34($sp)\n  lwc1  $f2, 0x38($sp)\n  lwc1  $f3, 0x3c($sp)\n"
	"  lwc1  $f4, 0x40($sp)\n  lwc1  $f5, 0x44($sp)\n  lwc1  $f6, 0x48($sp)\n  lwc1  $f7, 0x4c($sp)\n"
	"  lwc1  $f8, 0x50($sp)\n  lwc1  $f9, 0x54($sp)\n  lwc1  $f10, 0x58($sp)\n  lwc1  $f11, 0x5c($sp)\n"
	"  lwc1  $f12, 0x60($sp)\n  lwc1  $f14, 0x64($sp)\n  lwc1  $f15, 0x68($sp)\n  lwc1  $f16, 0x6c($sp)\n"
	"  lwc1  $f17, 0x70($sp)\n  lwc1  $f18, 0x74($sp)\n  lwc1  $f19, 0x78($sp)\n"
	"  beqz  $v0, 9f\n"
	"  addiu $sp, $sp, 0x80\n"
	"  mtc1  $v0, $f13\n"
	"  nop\n"
	"  mul.s $f12, $f12, $f13\n"
	"9:\n"
	"  jr    $ra\n"
	"  nop\n"
	/* 7 EXRUN (pilot wrapper, now stub 7): ra = 0x08B2D388, s0 = fighter; owner test in asm (every fighter, every
	 * frame), beh_exrun(s0) for EX_RUN owners, always ends in vanilla[7] (`j 0x088374B0 / move a0,s0`) */
	".globl wrap_exrun\n"
	"wrap_exrun:\n"
	WRAP_CNT("7", "t0", "t1")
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
	WRAP_VANILLA("7")
	".set pop\n");
extern void wrap_exrun(void), wrap_tri_dispatch(void), wrap_tri_bar(void), wrap_tri_prompt(void), wrap_tri_exit(void),
	wrap_tri_vt5c(void), wrap_ee_hit(void), wrap_helm(void), wrap_c1(void), wrap_c2(void), wrap_c3(void),
	wrap_c7(void), wrap_shield(void);
#endif

/* EXRUN behaviour (feature 1 EX_RUN): only called for owners whose row has EX_RUN (wrap_exrun checked). */
void beh_exrun(unsigned char *f)
{
	unsigned char *rec = P32(f, 0x2F8);
	unsigned int o = (unsigned int)rec[6] - REG_FIRST;
	const unsigned char *r;
	float m;
	if (o >= g_reg_slots)
		return;
	r = g_reg_dense + o * REG_ROW;
	m = ROW_EXRUN(r);
	if (!(ROW_FEAT(r) & FEAT_BIT(FEAT_EX_RUN)) || !(m > 0.0f && m <= 4.0f))
		return;
	if (*(unsigned short *)(f + 0x180) != 2)         /* free run (grounded) only */
		return;
	if (!G_IS_EX(f))                                /* also false during an EX Burst */
		return;
	*(float *)(f + 0xBC) *= m;                      /* fresh value every call: never compounds */
}

/* the stub list this module implements: {n, owners that need it, wrapper} (n = docs/ENGINE.md / p24_stubs.py) */
struct stub_def { unsigned int n; const unsigned int *owners; void (*wrap)(void); };
static const struct stub_def STUB_DEFS[] = {
	{STUB_TRI_DISPATCH, &g_tri_owners, wrap_tri_dispatch},
	{STUB_TRI_BAR_VOICE, &g_tri_owners, wrap_tri_bar},
	{STUB_TRI_PROMPT, &g_tri_owners, wrap_tri_prompt},
	{STUB_TRI_EXIT, &g_tri_owners, wrap_tri_exit},
	{STUB_TRI_VT5C, &g_tri_owners, wrap_tri_vt5c},
	{STUB_EE_HIT, &g_eehit_owners, wrap_ee_hit},
	{STUB_CROWN_DRAIN, &g_helm_owners, wrap_helm},
	{STUB_EXRUN, &g_exrun_owners, wrap_exrun},
	{STUB_REFLECT_C1, &g_reflect_owners, wrap_c1},
	{STUB_REFLECT_C2, &g_c2_owners, wrap_c2},
	{STUB_REFLECT_C3, &g_reflect_owners, wrap_c3},
	{STUB_REFLECT_C7, &g_reflect_owners, wrap_c7},
	{STUB_ITEM_SHIELD, &g_shield_owners, wrap_shield},
	/* STUB_REFLECT_C4 (11): no wrapper on purpose, its EBOOT fallback IS the behaviour (the 0x4000 mark only C2 sets) */
};
#define N_STUB_DEFS (sizeof STUB_DEFS / sizeof STUB_DEFS[0])

/* XAPI feature(id): bit (owner - 33) set = that registry row uses feature id (0 = off for everyone) */
int extra_feature(unsigned int id)
{
	return id >= 1 && id <= 10 ? (int)g_feat_owners[id] : 0;
}

static int sec_ok(unsigned int off, unsigned int len, unsigned int hdr, unsigned int size)
{
	return off >= hdr && len <= size && off <= size - len;
}

/* aux records (behaviours-v1 aux): u8 owner, u8 kind, u16 size; kind 1 TRI, kind 2 EE; unknown kinds skipped */
static int aux_load(const unsigned char *a, unsigned int n, const RegHdr *h)
{
	unsigned int k = 0;
	while (k < n) {
		unsigned int own, kind, size, o;
		const unsigned char *r = a + k;
		if (n - k < 4)
			return 0;
		own = r[0];
		kind = r[1];
		size = r[2] | (unsigned int)r[3] << 8;
		o = own - REG_FIRST;
		if (size < 4 || (size & 3) || size > n - k || o >= g_reg_slots || ROW_OWNER(g_reg_dense + o * REG_ROW) != own)
			return 0;
		if (kind == AUX_TRI) {
			struct tri_cfg *t = &g_tri[o];
			unsigned int bank;
			if (size < 20)
				return 0;
			bank = r[4] | (unsigned int)r[5] << 8 | (unsigned int)r[6] << 16 | (unsigned int)r[7] << 24;
			t->voice = bank ? (int)(bank * 100u + ROW_VOICE_BAR(g_reg_dense + o * REG_ROW)) : 0;
			t->full = (unsigned short)(r[8] | r[9] << 8);
			t->inc = (unsigned short)(r[10] | r[11] << 8);
			t->follow = (unsigned short)(r[12] | r[13] << 8);
			t->banner_full = (signed char)r[14];
			t->banner_name = (signed char)r[15];
			t->prompt = r[16];
			if (t->full && t->inc)
				g_tri_owners |= 1u << o;
		} else if (kind == AUX_EE) {
			struct ee_cfg *e = &g_ee[o];
			if (size < 16)
				return 0;
			e->cap = r[4] | r[5] << 8;
			e->gap = r[6] | r[7] << 8;
			e->hpref = r[8] | r[9] << 8;
			e->dup = r[10] | r[11] << 8;
			e->in_ex = r[12];
			g_eeguard_owners |= 1u << o;
		}
		k += size;
	}
	(void)h;
	return 1;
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
	    (h->rows_off & 3) || (h->fx_off & 3) || h->fx_count > FX_MAX || h->item_count > ITEM_MAX)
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
		unsigned int *d, tri_rows = 0, ee_rows = 0;
		dblk = sceKernelAllocPartitionMemory(2, "xtra_reg", PSP_SMEM_High, slots * REG_ROW, 0);
		if (dblk < 0)
			REG_FAIL(REG_ALLOC);
		g_reg_dense = sceKernelGetBlockHeadAddr(dblk);
		d = (unsigned int *)g_reg_dense;
		for (i = 0; i < slots * REG_ROW / 4; i++)
			d[i] = 0;
		for (i = 0; i < h->row_count; i++) {
			const unsigned int *s = (const unsigned int *)(b + h->rows_off + i * h->row_size);
			unsigned int k, o = ((const unsigned char *)s)[0] - REG_FIRST;
			unsigned int *t = (unsigned int *)(g_reg_dense + o * REG_ROW);
			for (k = 0; k < REG_ROW / 4; k++)
				t[k] = s[k];
		}
		g_reg_slots = slots;    /* aux_load needs the slot range */
		/* item effects: item, effect, owner of the item (item_owner section), integer value */
		for (i = 0; i < h->fx_count; i++) {
			const unsigned char *x = b + h->fx_off + 8 * i;
			unsigned int it = x[0] | (unsigned int)x[1] << 8, io = it - h->item_lo;
			float v = *(const float *)(x + 4);
			g_fx[i].item = (unsigned short)it;
			g_fx[i].effect = x[2];
			g_fx[i].owner = io < h->item_count ? b[h->io_off + io] : 0;
			g_fx[i].ivalue = v > 0.0f && v < 100000.0f ? (int)v : 0;
			g_fx[i].fbits = *(const unsigned int *)(x + 4);
			if (!(v > 0.0f) || g_fx[i].fbits > FX_EX_DRAIN_MAX)
				g_fx[i].fbits = 0;      /* (positive floats order like their bits) */
			/* REFLECT_POWER as R4's /128 fixed point: q7 = round(v * 128) (1.5 -> 192); 0 = unusable */
			g_fx[i].q7 = v > 0.0f && v <= FX_REFLECT_POWER_MAX ? (int)(v * 128.0f + 0.5f) : 0;
		}
		g_fx_count = h->fx_count;
		if (!aux_load(b + h->aux_off, h->aux_size, h)) {
			g_reg_slots = 0;
			g_tri_owners = g_eeguard_owners = 0;
			g_fx_count = 0;
			g_extra.first_bad = 0xA0000u;
			sceKernelFreePartitionMemory(dblk);
			g_reg_dense = 0;
			REG_FAIL(REG_BAD_SECTION);
		}
		for (i = 0; i < slots; i++) {
			const unsigned char *t = g_reg_dense + i * REG_ROW;
			unsigned int k, f = ROW_FEAT(t), any_hit = 0;
			float m;
			if (!ROW_OWNER(t))
				continue;
			g_extra.feat_live |= f;
			for (k = 1; k <= 10; k++)
				if (f >> (k - 1) & 1)
					g_feat_owners[k] |= 1u << i;
			m = ROW_EXRUN(t);
			if ((f & FEAT_BIT(FEAT_EX_RUN)) && m > 0.0f && m <= 4.0f)
				g_exrun_owners |= 1u << i;
			if (!(f & FEAT_BIT(FEAT_BURST_MODULE)) || ROW_BURST(t) != 0x80)
				g_tri_owners &= ~(1u << i);             /* TRI = feature + burst_ctl 0x80 + aux TRI */
			if (!(f & (FEAT_BIT(FEAT_ITEM_EFFECTS) | FEAT_BIT(FEAT_REFLECT_GUARD))))
				g_eeguard_owners &= ~(1u << i);
			if (f & FEAT_BIT(FEAT_REFLECT_GUARD))
				g_reflect_owners |= 1u << i;
			for (k = 0; k < g_fx_count; k++) {
				if (g_fx[k].effect == FX_EX_HIT_GAIN && g_fx[k].owner == ROW_OWNER(t))
					any_hit = 1;
				if (g_fx[k].effect == FX_EX_DRAIN && g_fx[k].owner == ROW_OWNER(t) && g_fx[k].fbits &&
				    (f & FEAT_BIT(FEAT_ITEM_EFFECTS)))
					g_helm_owners |= 1u << i;       /* HELM: ITEM_EFFECTS row owning an EX_DRAIN item */
				if (g_fx[k].effect == FX_REFLECT_POWER && g_fx[k].owner == ROW_OWNER(t) && g_fx[k].q7 &&
				    (f & FEAT_BIT(FEAT_ITEM_EFFECTS)))
					g_shield_owners |= 1u << i;     /* SHIELD: ITEM_EFFECTS row owning a REFLECT_POWER item */
			}
			if ((f & FEAT_BIT(FEAT_ITEM_EFFECTS)) && any_hit && (g_eeguard_owners >> i & 1))
				g_eehit_owners |= 1u << i;
			tri_rows += g_tri_owners >> i & 1;
			ee_rows += g_eeguard_owners >> i & 1;
		}
		g_extra.aux_rows = tri_rows | ee_rows << 8;
		g_c2_owners = g_reflect_owners | g_eeguard_owners;   /* C2 runs EE_GUARD (items) and the reflect */
	}
	sceKernelFreePartitionMemory(blk);
#undef REG_FAIL
	g_reg_slots = slots;            /* the module's own readers (beh_*) use this from here on */
	g_extra.reg_addr = PTR32(g_reg_dense);
	g_extra.owners_tri = g_tri_owners;
	g_extra.owners_ee = g_eehit_owners | g_eeguard_owners << 16;
	g_extra.owners_reflect = g_reflect_owners | g_c2_owners << 16;
	g_extra.owners_helm = g_helm_owners;
	g_extra.owners_shield = g_shield_owners;
	g_api.registry = g_reg_dense;
	g_api.registry_count = slots;
	return REG_LIVE;
}

static int addr_ok(unsigned int va, unsigned int len)
{
	return !(va & 3) && va >= EBOOT_LO && va < EBOOT_HI && len <= EBOOT_HI - va;
}

static unsigned int g_fn_base;          /* fnptr_base of the live header (v2_stop) */

static int stubs_install(void)
{
	volatile unsigned int *hd = eboot_word(XSTB_VA), *abi, *fnp, *regb;
	unsigned int ver, count, fn_base, st_base, fb_lo, fb_hi, i, need = 0;

	g_extra.abi_module = STUB_ABI_HASH;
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
	if (ver != XSTB_V2_VERSION || count != XSTB_V2_COUNT || !addr_ok(fn_base - 4, 4 + 4 * count) ||
	    !addr_ok(st_base, 16 * count) || !addr_ok(fb_lo, 4) || fb_hi <= fb_lo || fb_hi > EBOOT_HI)
		return STB_BAD_HEADER;
	abi = eboot_word(fn_base - 4);
	g_extra.abi_disc = abi ? *abi : 0;
	if (!abi || *abi != STUB_ABI_HASH)
		return STB_BAD_ABI;             /* another stub list: never install wrappers with the wrong contract */
	g_extra.v2_step = 5;
	if (g_extra.reg_state != REG_LIVE || !g_reg_slots)
		return STB_NOTHING;             /* no registry: every stub stays on its fallback (vanilla) */
	regb = eboot_word(XSTB_VA + 0x18);
	for (i = 0; i < REG_BLOCK_WORDS; i++)
		if (!regb || !eboot_word(XSTB_VA + 0x18 + 4 * i) || *eboot_word(XSTB_VA + 0x18 + 4 * i)) {
			g_extra.warn |= W_REG_TAKEN;
			return STB_REG_TAKEN;
		}
	/* check every needed FN_PTR before writing anything */
	for (i = 0; i < N_STUB_DEFS; i++) {
		const struct stub_def *d = &STUB_DEFS[i];
		unsigned int old;
		if (!*d->owners || d->n >= count)
			continue;
		fnp = eboot_word(fn_base + 4 * d->n);
		old = fnp ? *fnp : 0xFFFFFFFFu;
		if (!old)
			continue;               /* stub not on this disc */
		if (!fnp || old < fb_lo || old >= fb_hi) {
			g_extra.first_bad = 0x100u | d->n;
			return STB_OUTSIDE;
		}
		need |= 1u << d->n;
	}
	/* 1. registry pointers (REG_PTR first, REG_COUNT last) */
	*eboot_word(XSTB_VA + 0x18) = PTR32(g_reg_dense);
	*eboot_word(XSTB_VA + 0x1C) = g_reg_slots;
	g_extra.reg_slots = *eboot_word(XSTB_VA + 0x1C);
	/* 2. stub pointers (vanilla[n] first, then the pointer) */
	g_fn_base = fn_base;
	for (i = 0; i < N_STUB_DEFS; i++) {
		const struct stub_def *d = &STUB_DEFS[i];
		if (!(need >> d->n & 1))
			continue;
		fnp = eboot_word(fn_base + 4 * d->n);
		g_vanilla[d->n] = *fnp;
		*fnp = PTR32(d->wrap);
		if (*fnp == PTR32(d->wrap))
			g_extra.stub_written |= 1u << d->n;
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
	unsigned int i;
	for (i = 0; i < N_STUB_DEFS; i++) {
		const struct stub_def *d = &STUB_DEFS[i];
		volatile unsigned int *fnp;
		if (!(g_extra.stub_written >> d->n & 1))
			continue;
		fnp = eboot_word(g_fn_base + 4 * d->n);
		if (fnp && *fnp == PTR32(d->wrap))
			*fnp = g_vanilla[d->n];
	}
	if (g_extra.reg_slots) {
		*eboot_word(XSTB_VA + 0x1C) = 0;
		*eboot_word(XSTB_VA + 0x18) = 0;
	}
}
