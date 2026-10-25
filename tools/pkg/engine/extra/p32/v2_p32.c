/*
 * EXTRA.PRX engine v2 — Phase 2, P2.4. Included by extra.c when ENGINE_V2 is defined (Makefile.v2); one translation
 * unit with the v1 code. Step 0 (EXRUN pilot, XSTB v1): notes/phase2/P2.4-exrun-pilot.md; its module is frozen in
 * extra/pilot/. Step 1 (XSTB v2: TRI + EE_HIT + temporary EE_GUARD/EE_PROJ/TRI_HPROW stubs 29-31):
 * notes/phase2/P2.4-tri.md; that module (2.1.1) is frozen in extra/tri2/. Step 2 (this code, XSTB v2 with the
 * STUBS_V2R list: + Reflect C1/C2/C3/C7 and HELM, stubs 6 and 8-12; C4 = fallback only; 29-31 gone):
 * notes/phase2/P2.4-reflect.md; that module (2.2.0) is frozen in extra/reflect/. Step 3 (STUBS_V2S: + SHIELD stub 20,
 * Save the King): notes/phase2/P2.4-shield.md; that module (2.3.0) is frozen in extra/shield/. Step 4 (this code,
 * STUBS_V2I: + item ownership and the menu hooks, stubs 13-19, 21, 22, 24): notes/phase2/P2.4-items.md.
 * 2.6.0 (P2.9b, E7 roster id; this copy = extra/flags/ 2.5.0 + the roster check, frozen in extra/roster/):
 * notes/phase2/P2.9b-roster.md. EXTRA.REG header >= 0x48 = u32 roster_id at +0x40 + u32 stub_abi_hash at +0x44;
 * EXTRA.IDX header >= 0x24 = u32 roster_id at +0x20 (extra.c load_index keeps it). reg_load compares them before it
 * builds anything: both files carry an id and the ids differ -> REG_ROSTER (-9), nothing published (stubs stay on their
 * fallbacks, REG_COUNT stays 0, so the EBOOT gate hides every package owner). A registry with an id but no usable
 * EXTRA.IDX -> REG_ROSTER too (never an installer output: the package files would be missing). A file WITHOUT an id
 * (old header 0x40 / 0x20, the 1.0 / 2.5.x discs) = "no id": accepted while ROSTER_ACCEPT_OLD is 1 (Q3 transition).
 * 2.7.0 (P2.14 bigger menu picture pool; this copy = extra/roster/ 2.6.0 + pool_start, frozen in extra/pool/):
 * notes/phase2/P2.14-picture-pool.md. The menu manager (EBOOT 0x08B87E7C) keeps its 270 picture objects (20 B) in a
 * ring of {object, next} nodes (free head +0x1095C, tail +0x10960). pool_start allocates POOL_EXTRA more nodes +
 * objects, chains them (the last next is left for the EBOOT) and publishes POOL_HEAD / POOL_LAST in two reserved
 * REG-block words (XSTB + 0x28 / + 0x2C, 0 on disc). The engine package's EBOOT words in the menu manager init
 * FUN_088CE968 (patches/picture_pool_splice.json, tools/pkg/engine/patches/p214_pool.py) splice the chain in after the
 * 270th node when POOL_HEAD != 0. Only when the disc carries those words (else POOL_NO_HOOK, nothing allocated).
 * Independent of the registry: menu packs hold the pictures whether or not EXTRA.REG is accepted.
 * 2.8.0 (Phase 3 P3.3 engine tables for 64 owners; this copy = extra/pool/ 2.7.0 + otab_prepare / otab_publish +
 * FRANGE_MAX 64, folder extra/p3/): notes/phase3/P3.3-tables64.md. The EXTRA.REG owner-tables section (OTB1) is
 * copied into module memory and published through the EBOOT pointer-slot directory OTP1 (block below reg_load).
 * 2.8.1 (Phase 3 P3.4, folder extra/p31/): a slot default may also point into the game's static RAM (< 0x09C00000:
 * the chrp load buffer), so a record can stand for a bigger load buffer (its data = zeros).
 * Design: notes/phase2/P2.4-behaviour.md, docs/ENGINE.md §"Registry + stubs v2".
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
#define FEAT_ITEM_OWNER 4u
#define FEAT_ITEM_EFFECTS 5u
#define FEAT_ITEM_SCALING 6u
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
#define AUX_EXPAGE  3u                 /* P2.4 step 4: u16 face_pic, u16 name_pic (EX Mode page header) */
#define AUX_SCALE   4u                 /* P2.4 step 4: n x (u16 item, u8 slot, u8 0, u16 points[5]) */
#define FRANGE_MAX 64u                 /* P2.3: gate-flag ranges (registry.py FRANGE_MAX); 2.8.0 (P3.3): 64 (was 16:
                                         * one range per package flag block ran out at owner 46) */
#define FLAG_LIMIT 5120u               /* save flags 0..5119 */
#define ITEM_START_BIT 0x80u           /* item_owner byte: bit 7 = start-owned, bits 0-5 = owner, bit 6 = 0 */

typedef char abi_count_ok[XSTB_V2_COUNT == MAX_STUBS ? 1 : -1];
/* the asm wrappers below use literal stub numbers: keep them equal to the generated list */
typedef char stub_numbers_ok[(STUB_TRI_DISPATCH == 0 && STUB_TRI_BAR_VOICE == 1 && STUB_TRI_PROMPT == 2 &&
			      STUB_TRI_EXIT == 3 && STUB_TRI_VT5C == 4 && STUB_EE_HIT == 5 && STUB_CROWN_DRAIN == 6 &&
			      STUB_EXRUN == 7 && STUB_REFLECT_C1 == 8 && STUB_REFLECT_C2 == 9 && STUB_REFLECT_C3 == 10 &&
			      STUB_REFLECT_C4 == 11 && STUB_REFLECT_C7 == 12 && STUB_ITEM_SHIELD == 20 &&
			      STUB_ITEM_ENSURE == 13 && STUB_ITEM_NEWGAME == 14 && STUB_ITEM_ELIG == 15 &&
			      STUB_ITEM_ROWMASK == 16 && STUB_ITEM_MENU == 17 && STUB_ITEM_PICID3 == 18 &&
			      STUB_ITEM_PICID0 == 19 && STUB_ITEM_STASH == 21 && STUB_ITEM_SCALE == 22 && STUB_PANEL_LIT == 24)
			     ? 1 : -1];

/* g_extra.reg_state */
enum { REG_LIVE = 2, REG_NONE = -1, REG_BAD_HEADER = -2, REG_ALLOC = -3, REG_SHORT = -4, REG_BAD_ROW = -5,
       REG_BAD_SUM = -6, REG_TOO_NEW = -7, REG_BAD_SECTION = -8, REG_ROSTER = -9 };
/* Q3 TRANSITION SWITCH (P2.9b, coordinator default 2026-10-22, Mat may flip it): 1 = an EXTRA.REG or EXTRA.IDX
 * WITHOUT a roster id (old header 0x40 / 0x20: release 1.0 and engine 2.5.x discs) is accepted as "no id"; 0 = such a
 * file is refused like a mismatch (REG_ROSTER). Turn the transition off by changing this one line (or building with
 * -DROSTER_ACCEPT_OLD=0); the installer always writes both ids for engine >= 2.6.0. */
#ifndef ROSTER_ACCEPT_OLD
#define ROSTER_ACCEPT_OLD 1
#endif
#define REG_HDR_ROSTER 0x48u           /* EXTRA.REG header >= 0x48: +0x40 roster_id, +0x44 stub_abi_hash */
/* g_extra.stub_state */
enum { STB_WRITTEN = 2, STB_NOTHING = 1, STB_NO_TABLE = -1, STB_BAD_HEADER = -2, STB_OUTSIDE = -3, STB_REG_TAKEN = -4,
       STB_BAD_ABI = -5 };
#define W_REG_TAKEN 0x10u               /* warn bit: REG block on disc was not 0 -> nothing published */

typedef struct {
	unsigned int magic;
	unsigned short version, hdr, row_size, row_count;
	unsigned int rows_off, io_off;
	unsigned short item_lo, item_count;
	unsigned int fx_off, fx_count, fr_off;  /* P2.3 (2.5.0): gate-flag RANGE list (was a one-range bitmap) */
	unsigned short fr_count, fr_zero;       /* entries u32 lo | count << 16; +0x26 must be 0 */
	unsigned int aux_off, aux_size, st_off, st_size, sum, min_engine;
} RegHdr;
typedef char reg_hdr_is_64[sizeof(RegHdr) == 0x40 ? 1 : -1];
#ifndef HOST_TEST                       /* (host: 8-byte pointers; layout checked on the PSP build) */
typedef char status_v2_size[sizeof(struct extra_status) == 0x1B0 ? 1 : -1];   /* 2.8.2: + grid fields */
typedef char otab_at_190[__builtin_offsetof(struct extra_status, otab_state) == 0x190 ? 1 : -1];
typedef char pool_at_180[__builtin_offsetof(struct extra_status, pool_state) == 0x180 ? 1 : -1];
typedef char roster_at_170[__builtin_offsetof(struct extra_status, roster_reg) == 0x170 ? 1 : -1];
typedef char items_at_160[__builtin_offsetof(struct extra_status, owners_items) == 0x160 ? 1 : -1];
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
unsigned int g_franges[FRANGE_MAX] __attribute__((aligned(16)));   /* P2.3 gate-flag ranges lo | count << 16 */
unsigned int g_fr_n;                    /* ranges in g_franges (published as FLAG_N) */

#ifdef HOST_TEST
extern volatile unsigned int host_eboot[128];          /* stands for VA 0x089A8B00..0x089A8D00 */
extern volatile unsigned int host_tri[0x240];          /* stands for VA 0x089C1C80..0x089C2580 */
extern volatile unsigned int host_pool_site[18];      /* stands for VA 0x088CEC3C..0x088CEC84 (P2.14) */
static volatile unsigned int *eboot_word(unsigned int va)
{
	if (va & 3)
		return 0;
	if (va >= 0x089A8B00u && va < 0x089A8D00u)
		return &host_eboot[(va - 0x089A8B00u) >> 2];
	if (va >= 0x089C1C80u && va < 0x089C2580u)
		return &host_tri[(va - 0x089C1C80u) >> 2];
	if (va >= 0x088CEC3Cu && va < 0x088CEC84u)          /* P2.14: the picture-pool words in FUN_088CE968 */
		return &host_pool_site[(va - 0x088CEC3Cu) >> 2];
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
void wrap_ensure(void);
void wrap_newgame(void);
void wrap_elig(void);
void wrap_rowmask(void);
void wrap_menufix(void);
void wrap_picid3(void);
void wrap_picid0(void);
void wrap_stash(void);
void wrap_scale(void);
void wrap_panel_lit(void);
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
	/* ---- P2.4 step 4: item ownership + menus (R4: EXITEMS 0x089A8B94.. and the dead jump table 0x089D1FB4..) ----
	 * 13 ITEM_ENSURE (EBOOT 0x088B8FD0, `j` at the entry of FUN_088b8fd0 = every inventory lookup; the 16-byte stack frame was
	 * done in the delay slot; a0 = inventory, a1 = item, ra = the caller's). Asm fast path (hot: the item list search
	 * calls it per row): only the save inventory whose count is 1..g_ens_lim and whose last id is below the largest
	 * start-owned id reaches beh_item_ensure; then always vanilla[13] (`lw a2,0x15f4(a0) / j 0x088B8FD8`). Clobbers
	 * t7-t9 (R4's ENSURE clobbered t0-t6; FUN_088b8fd0 itself calls FUN_088b715c); frame 0x20 below the entry sp. */
	".globl wrap_ensure\n"
	"wrap_ensure:\n"
	WRAP_CNT("13", "t8", "t9")
	"  lui   $t9, 0x089d\n"
	"  lw    $t9, 0x712c($t9)\n"
	"  ori   $t8, $zero, 0xf6e0\n"
	"  addu  $t9, $t9, $t8\n"
	"  bne   $t9, $a0, 9f\n"
	"  lw    $t8, 0x15f4($a0)\n"
	"  lui   $t9, %hi(g_ens_lim)\n"
	"  lw    $t9, %lo(g_ens_lim)($t9)\n"
	"  addiu $t7, $t8, -1\n"
	"  sltu  $t7, $t7, $t9\n"
	"  beqz  $t7, 9f\n"
	"  sll   $t8, $t8, 2\n"
	"  addu  $t8, $t8, $a0\n"
	"  lh    $t8, -4($t8)\n"
	"  lui   $t9, %hi(g_ens_max)\n"
	"  lw    $t9, %lo(g_ens_max)($t9)\n"
	"  slt   $t7, $t8, $t9\n"
	"  beqz  $t7, 9f\n"
	"  nop\n"
	"  addiu $sp, $sp, -0x20\n"
	"  sw    $a0, 0x00($sp)\n  sw    $a1, 0x04($sp)\n  sw    $a2, 0x08($sp)\n  sw    $a3, 0x0c($sp)\n"
	"  sw    $ra, 0x10($sp)\n"
	"  jal   beh_item_ensure\n"
	"  nop\n"
	"  lw    $a0, 0x00($sp)\n  lw    $a1, 0x04($sp)\n  lw    $a2, 0x08($sp)\n  lw    $a3, 0x0c($sp)\n"
	"  lw    $ra, 0x10($sp)\n"
	"  addiu $sp, $sp, 0x20\n"
	"9:\n"
	WRAP_VANILLA("13")
	/* 21 ITEM_STASH (EBOOT 0x088BE63C, `j` at the entry of FUN_088be63c, its 0x230-byte stack frame set up in the delay slot;
	 * a0-a3 + t0 = its 5 arguments, a3 = the record): remember a3 for SCALE, then vanilla[21] (`sw s5,0x214(sp) /
	 * j 0x088BE644`). Clobbers t8 / t9 only (R4's STASH: t9). */
	".globl wrap_stash\n"
	"wrap_stash:\n"
	WRAP_CNT("21", "t8", "t9")
	"  lui   $t9, %hi(g_scale_rec)\n"
	"  sw    $a3, %lo(g_scale_rec)($t9)\n"
	WRAP_VANILLA("21")
	/* 22 ITEM_SCALE (EBOOT 0x088BE96C, the call of FUN_088bdb2c; t0 = s6 is set in its delay slot = its 5th argument; a3 = item
	 * row + 0x1c): ids outside the item_owner range go straight to vanilla[22]; else beh_item_scale(a3) with a0-a3 /
	 * t0-t3 / ra kept (t0 must reach FUN_088bdb2c), then vanilla[22] (`j 0x088BDB2C`). Frame 0x30. */
	".globl wrap_scale\n"
	"wrap_scale:\n"
	WRAP_CNT("22", "t8", "t9")
	"  lh    $t8, -0x1c($a3)\n"
	"  lui   $t9, %hi(g_item_lo)\n"
	"  lw    $t9, %lo(g_item_lo)($t9)\n"
	"  subu  $t8, $t8, $t9\n"
	"  lui   $t9, %hi(g_item_n)\n"
	"  lw    $t9, %lo(g_item_n)($t9)\n"
	"  sltu  $t9, $t8, $t9\n"
	"  beqz  $t9, 9f\n"
	"  nop\n"
	"  addiu $sp, $sp, -0x30\n"
	"  sw    $a0, 0x00($sp)\n  sw    $a1, 0x04($sp)\n  sw    $a2, 0x08($sp)\n  sw    $a3, 0x0c($sp)\n"
	"  sw    $t0, 0x10($sp)\n  sw    $t1, 0x14($sp)\n  sw    $t2, 0x18($sp)\n  sw    $t3, 0x1c($sp)\n"
	"  sw    $ra, 0x20($sp)\n"
	"  jal   beh_item_scale\n"
	"  move  $a0, $a3\n"
	"  lw    $a0, 0x00($sp)\n  lw    $a1, 0x04($sp)\n  lw    $a2, 0x08($sp)\n  lw    $a3, 0x0c($sp)\n"
	"  lw    $t0, 0x10($sp)\n  lw    $t1, 0x14($sp)\n  lw    $t2, 0x18($sp)\n  lw    $t3, 0x1c($sp)\n"
	"  lw    $ra, 0x20($sp)\n"
	"  addiu $sp, $sp, 0x30\n"
	"9:\n"
	WRAP_VANILLA("22")
	/* 16 ITEM_ROWMASK (EBOOT 0x088C132C / 0x088C1364 in FUN_088c1234, mid-code `jal` replacing the load of a1 from row +0x18;
	 * a2 = s2 - 1 was set in the delay slot; s0 = item row, s2 = character; out a1). Fast path (per row of every item
	 * list search): an id outside the item_owner range -> `jr ra / lw a1,0x18(s0)` (= vanilla[16]). Else MID_SAVE,
	 * a1 = beh_item_rowmask(s0, s2), every other register restored. Clobbers t8 / t9 (as R4's ROWMASK). */
	".globl wrap_rowmask\n"
	"wrap_rowmask:\n"
	WRAP_CNT("16", "t8", "t9")
	"  lh    $t8, 0($s0)\n"
	"  lui   $t9, %hi(g_item_lo)\n"
	"  lw    $t9, %lo(g_item_lo)($t9)\n"
	"  subu  $t8, $t8, $t9\n"
	"  lui   $t9, %hi(g_item_n)\n"
	"  lw    $t9, %lo(g_item_n)($t9)\n"
	"  sltu  $t9, $t8, $t9\n"
	"  bnez  $t9, 1f\n"
	"  nop\n"
	"  jr    $ra\n"
	"  lw    $a1, 0x18($s0)\n"
	"1:\n"
	MID_SAVE
	"  move  $a0, $s0\n"
	"  jal   beh_item_rowmask\n"
	"  move  $a1, $s2\n"
	"  sw    $v0, 0x04($sp)\n"                       /* result -> the a1 slot */
	MID_RESTORE
	"  jr    $ra\n"
	"  nop\n"
	/* 18 ITEM_PICID3 / 19 ITEM_PICID0 (EBOOT FUN_088d5638, mid-code `jal` replacing the two words that compute a0 = a1 + sX - 1,
	 * nop in the delay slot; a1 = picture base, s3 (18) / s0 (19) = owner, t0 = the next call's live 5th argument;
	 * out a0). a0 = base + owner - 1 first; only owners in g_expage_owners reach beh_picid (MID_SAVE, every other
	 * register restored). Clobbers t8 / t9 (as R4's PICID). */
	".globl wrap_picid3\n"
	"wrap_picid3:\n"
	WRAP_CNT("18", "t8", "t9")
	"  addu  $a0, $a1, $s3\n"
	"  addiu $a0, $a0, -1\n"
	"  addiu $t8, $s3, -33\n"
	"  sltiu $t9, $t8, 31\n"
	"  beqz  $t9, 9f\n"
	"  lui   $t9, %hi(g_expage_owners)\n"
	"  lw    $t9, %lo(g_expage_owners)($t9)\n"
	"  srlv  $t9, $t9, $t8\n"
	"  andi  $t9, $t9, 1\n"
	"  beqz  $t9, 9f\n"
	"  nop\n"
	MID_SAVE
	"  move  $a0, $a1\n"
	"  jal   beh_picid\n"
	"  move  $a1, $s3\n"
	"  sw    $v0, 0x00($sp)\n"                       /* result -> the a0 slot */
	MID_RESTORE
	"9:\n"
	"  jr    $ra\n"
	"  nop\n"
	".globl wrap_picid0\n"
	"wrap_picid0:\n"
	WRAP_CNT("19", "t8", "t9")
	"  addu  $a0, $a1, $s0\n"
	"  addiu $a0, $a0, -1\n"
	"  addiu $t8, $s0, -33\n"
	"  sltiu $t9, $t8, 31\n"
	"  beqz  $t9, 9f\n"
	"  lui   $t9, %hi(g_expage_owners)\n"
	"  lw    $t9, %lo(g_expage_owners)($t9)\n"
	"  srlv  $t9, $t9, $t8\n"
	"  andi  $t9, $t9, 1\n"
	"  beqz  $t9, 9f\n"
	"  nop\n"
	MID_SAVE
	"  move  $a0, $a1\n"
	"  jal   beh_picid\n"
	"  move  $a1, $s0\n"
	"  sw    $v0, 0x00($sp)\n"
	MID_RESTORE
	"9:\n"
	"  jr    $ra\n"
	"  nop\n"
	/* 24 PANEL_LIT (menu overlay 0x08AFF32C in FUN_08aff218, mid-code `jal` replacing a0 = s2 & a0; a2 = a1 << 2
	 * ran in the delay slot; a0 = character bit, s2 = mask, s1 = panel (*s1 = item id), s4 = sprite cell; a1 / a2 /
	 * a3 live; out a0). Fast path: an id outside the item_owner range -> `jr ra / and a0,s2,a0`. Else MID_SAVE,
	 * a0 = beh_panel_lit(a0, s2, s1, s4). Clobbers t7 / t8 (as R4's PANEL_LIT). */
	".globl wrap_panel_lit\n"
	"wrap_panel_lit:\n"
	WRAP_CNT("24", "t7", "t8")
	"  lw    $t7, 0($s1)\n"
	"  lui   $t8, %hi(g_item_lo)\n"
	"  lw    $t8, %lo(g_item_lo)($t8)\n"
	"  subu  $t7, $t7, $t8\n"
	"  lui   $t8, %hi(g_item_n)\n"
	"  lw    $t8, %lo(g_item_n)($t8)\n"
	"  sltu  $t8, $t7, $t8\n"
	"  bnez  $t8, 1f\n"
	"  nop\n"
	"  jr    $ra\n"
	"  and   $a0, $s2, $a0\n"
	"1:\n"
	MID_SAVE
	"  move  $a1, $s2\n"
	"  move  $a2, $s1\n"
	"  jal   beh_panel_lit\n"
	"  move  $a3, $s4\n"
	"  sw    $v0, 0x00($sp)\n"
	MID_RESTORE
	"  jr    $ra\n"
	"  nop\n"
	".set pop\n");
/* call-then-post wrapper (ELIG 15, MENU_FIX 17): the hook replaced a jal; call vanilla[n] (= the original callee via
 * its fallback `j`) with every argument register as the game set it, then v0 = CFN(v0, POST) where POST sets the
 * other C arguments from the saved registers; a0-a3 / t0-t3 / ra restored. Frame 0x30 (a multiple of 16: the game
 * callee runs on it). */
#define CALLPOST_WRAP(name, n, cfn, post) \
	".globl " name "\n" name ":\n" \
	WRAP_CNT(n, "t8", "t9") \
	"  addiu $sp, $sp, -0x30\n" \
	"  sw    $a0, 0x00($sp)\n  sw    $a1, 0x04($sp)\n  sw    $a2, 0x08($sp)\n  sw    $a3, 0x0c($sp)\n" \
	"  sw    $t0, 0x10($sp)\n  sw    $t1, 0x14($sp)\n  sw    $t2, 0x18($sp)\n  sw    $t3, 0x1c($sp)\n" \
	"  sw    $ra, 0x20($sp)\n" \
	"  lui   $t9, %hi(g_vanilla + 4 * " n ")\n" \
	"  lw    $t9, %lo(g_vanilla + 4 * " n ")($t9)\n" \
	"  jalr  $t9\n" \
	"  nop\n" \
	"  move  $a0, $v0\n" \
	post \
	"  jal   " cfn "\n" \
	"  nop\n" \
	"  lw    $a0, 0x00($sp)\n  lw    $a1, 0x04($sp)\n  lw    $a2, 0x08($sp)\n  lw    $a3, 0x0c($sp)\n" \
	"  lw    $t0, 0x10($sp)\n  lw    $t1, 0x14($sp)\n  lw    $t2, 0x18($sp)\n  lw    $t3, 0x1c($sp)\n" \
	"  lw    $ra, 0x20($sp)\n" \
	"  jr    $ra\n" \
	"  addiu $sp, $sp, 0x30\n"
__asm__(
	".set push\n.set noreorder\n.set noat\n"
	/* 14 ITEM_NEWGAME (EBOOT 0x088B8778, the call of the empty FUN_088b87ac; a0 = s0 is set in its delay slot): a0 = the
	 * fresh inventory; beh_item_newgame(a0), then always vanilla[14] (`j 0x088B87AC` = jr ra) */
	CALLSITE_WRAP("wrap_newgame", "14", "beh_item_newgame", "", AFTER_VANILLA("14"))
	/* 15 ITEM_ELIG (EBOOT 0x088C1AFC in FUN_088c1ae8, jal FUN_088c1998; a0 = item ref, s0 = a1 = character):
	 * v0 = beh_item_elig(FUN_088c1998(a0, a1), a0, s0) */
	CALLPOST_WRAP("wrap_elig", "15", "beh_item_elig", "  lw    $a1, 0x00($sp)\n  move  $a2, $s0\n")
	/* 17 ITEM_MENU = MENU_FIX (menu overlay 0x08AF9004 / 0x08AF8ED8, jal FUN_08af8e14; a0 = menu ctx, a1 = item ref):
	 * v0 = FUN_08af8e14(a0, a1) via vanilla[17]; then an asm fast path (hot: entering the Shop / Buy list calls it
	 * ~29,600 times in one frame): no row or an id outside the item_owner range -> return that v0 (= what
	 * beh_item_menufix would return); else v0 = beh_item_menufix(v0, a0, a1). Keeps a0 / a1 / ra like R4's MENU_FIX
	 * (frame 0x10, a multiple of 16: the game callee runs on it); t8 / t9 / a2 / a3 / t0-t3 are free after a jal. */
	".globl wrap_menufix\n"
	"wrap_menufix:\n"
	WRAP_CNT("17", "t8", "t9")
	"  addiu $sp, $sp, -0x10\n"
	"  sw    $a0, 0x00($sp)\n"
	"  sw    $a1, 0x04($sp)\n"
	"  sw    $ra, 0x08($sp)\n"
	"  lui   $t9, %hi(g_vanilla + 4 * 17)\n"
	"  lw    $t9, %lo(g_vanilla + 4 * 17)($t9)\n"
	"  jalr  $t9\n"
	"  nop\n"
	"  lw    $a2, 0x04($sp)\n"
	"  lw    $t8, 0($a2)\n"                        /* item row */
	"  beqz  $t8, 9f\n"
	"  lui   $t9, %hi(g_item_lo)\n"
	"  lh    $t8, 0($t8)\n"                        /* item id (s16, as R4) */
	"  lw    $t9, %lo(g_item_lo)($t9)\n"
	"  subu  $t8, $t8, $t9\n"
	"  lui   $t9, %hi(g_item_n)\n"
	"  lw    $t9, %lo(g_item_n)($t9)\n"
	"  sltu  $t9, $t8, $t9\n"
	"  beqz  $t9, 9f\n"
	"  nop\n"
	"  lw    $a1, 0x00($sp)\n"
	"  jal   beh_item_menufix\n"
	"  move  $a0, $v0\n"
	"9:\n"
	"  lw    $a0, 0x00($sp)\n"
	"  lw    $a1, 0x04($sp)\n"
	"  lw    $ra, 0x08($sp)\n"
	"  jr    $ra\n"
	"  addiu $sp, $sp, 0x10\n"
	".set pop\n");
extern void wrap_exrun(void), wrap_tri_dispatch(void), wrap_tri_bar(void), wrap_tri_prompt(void), wrap_tri_exit(void),
	wrap_tri_vt5c(void), wrap_ee_hit(void), wrap_helm(void), wrap_c1(void), wrap_c2(void), wrap_c3(void),
	wrap_c7(void), wrap_shield(void), wrap_ensure(void), wrap_newgame(void), wrap_elig(void), wrap_rowmask(void),
	wrap_menufix(void), wrap_picid3(void), wrap_picid0(void), wrap_stash(void), wrap_scale(void),
	wrap_panel_lit(void);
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
	/* P2.4 step 4 (STASH before SCALE: SCALE without a stashed record does nothing) */
	{STUB_ITEM_ENSURE, &g_start_owners, wrap_ensure},
	{STUB_ITEM_NEWGAME, &g_start_owners, wrap_newgame},
	{STUB_ITEM_ELIG, &g_itemown_owners, wrap_elig},
	{STUB_ITEM_ROWMASK, &g_itemown_owners, wrap_rowmask},
	{STUB_ITEM_MENU, &g_itemown_owners, wrap_menufix},
	{STUB_ITEM_PICID3, &g_expage_owners, wrap_picid3},
	{STUB_ITEM_PICID0, &g_expage_owners, wrap_picid0},
	{STUB_ITEM_STASH, &g_scale_owners, wrap_stash},
	{STUB_ITEM_SCALE, &g_scale_owners, wrap_scale},
	{STUB_PANEL_LIT, &g_itemown_owners, wrap_panel_lit},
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
		} else if (kind == AUX_EXPAGE) {        /* P2.4 step 4 */
			if (size < 8)
				return 0;
			g_expage[o].face = (unsigned short)(r[4] | r[5] << 8);
			g_expage[o].name = (unsigned short)(r[6] | r[7] << 8);
			if (g_expage[o].face || g_expage[o].name)
				g_expage_owners |= 1u << o;
		} else if (kind == AUX_SCALE) {         /* P2.4 step 4: 14-B entries after the head */
			unsigned int j, n = (size - 4) / 14;
			if (!n)
				return 0;
			for (j = 0; j < n; j++) {
				const unsigned char *x = r + 4 + 14 * j;
				struct scale_row *sr;
				unsigned int q;
				if (x[2] > 3 || x[3] || g_scale_n >= SCALE_MAX)
					return 0;
				sr = &g_scale[g_scale_n++];
				sr->item = (unsigned short)(x[0] | x[1] << 8);
				sr->slot = x[2];
				sr->owner = (unsigned char)own;  /* checked against the item's owner + ITEM_SCALING below */
				for (q = 0; q < 5; q++)
					sr->pts[q] = (unsigned short)(x[4 + 2 * q] | x[5 + 2 * q] << 8);
			}
		}
		k += size;
	}
	(void)h;
	return 1;
}

/* 2.6.0 (E7): 1 = the registry may go live, 0 = REG_ROSTER. Only ids are compared (no game call, no stack use). */
static int roster_ok(void)
{
	unsigned int ri = g_extra.roster_info;
	if ((ri & RI_REG_ID) && (ri & RI_IDX_ID))
		return g_extra.roster_reg == g_extra.roster_idx;
	if ((ri & RI_REG_ID) && !(ri & RI_IDX_SEEN))
		return 0;
	return ROSTER_ACCEPT_OLD;
}

/* ---- 2.8.0 (Phase 3 P3.3, notes/phase3/P3.3-tables64.md): owner tables for 64 owners -------------------------
 * The EBOOT holds a pointer-slot directory "OTP1" at OTP_VA (u32 magic, u16 count | u16 version 1 << 16, count u32
 * slots). Every slot holds, on the disc, the address of a vanilla per-owner table (or of an engine table); the game
 * code (engine package 2.8.0 words) reads the table address from the slot. EXTRA.REG (header >= 0x50) carries the
 * section "OTB1" (+0x48 offset, +0x4C size): u32 magic, u16 count, u16 version 1, count x {u16 slot, u16 stride,
 * u16 rows, u16 flags, u32 data offset (from the section start), u32 data length}, then the data. otab_prepare (in
 * reg_load, before anything is published) checks the whole section and copies every table into one module block;
 * flags bit 0 (KEYREF, stride 4): an entry 0x8000xxxx = byte xxxx of the strings record (slot 0xFFFF) -> relocated
 * to the copy's address. otab_publish (after the registry is live) writes each copy's address into its slot (only
 * slots that still hold an address inside the game images = their disc default). Any bad section -> the whole
 * registry is refused (REG_BAD_SECTION: the E6 gate hides every package fighter, the game is vanilla); no section /
 * an old file -> nothing published (the vanilla tables, as engine 2.7.0). module_stop writes the defaults back. */
#define OTP_VA       0x089C2028u
#define MAGIC_OTP1   0x3150544Fu       /* bytes "OTP1" */
#define MAGIC_OTB1   0x3142544Fu       /* bytes "OTB1" */
#define OTB_MAX      32u               /* records per section */
#define OTB_SLOTS    32u               /* directory entries (otab_slots is a bitmask) */
#define OTB_ROWS     256u
#define OTB_STRIDE   64u
#define OTB_KEYREF   1u
#define OTB_STR      0xFFFFu
#define OTB_IMG_LO   0x08804000u       /* a slot default must point into the game images (EBOOT .. menu / battle end) */
#define OTB_IMG_HI   0x09C00000u       /* 2.8.1: + game static RAM (chrp load buffer 0x09B4D4A0); the module's
                                        * own blocks (PSP_SMEM_High) lie far above (>= 0x09E00000 on every run) */
#define REG_HDR_OTAB 0x50u             /* EXTRA.REG header >= 0x50: +0x48 otab_off, +0x4C otab_size */
enum { OTB_LIVE = 2, OTB_READY = 1, OTB_NONE = 0, OTB_NO_DIR = -1, OTB_BAD = -2, OTB_ALLOC = -3, OTB_TAKEN = -4 };
static SceUID g_otb_blk = -1;
static unsigned int g_otb_n;
static unsigned int g_otb_slot[OTB_MAX], g_otb_ptr[OTB_MAX], g_otb_old[OTB_MAX], g_otb_rows[OTB_MAX];

static void otab_drop(void)
{
	if (g_otb_blk >= 0)
		sceKernelFreePartitionMemory(g_otb_blk);
	g_otb_blk = -1;
	g_otb_n = 0;
	g_extra.otab_bytes = 0;
	g_extra.otab_addr = 0;
}

static unsigned int u16_at(const unsigned char *p) { return p[0] | (unsigned int)p[1] << 8; }

static int otab_prepare(const unsigned char *b, unsigned int size, const RegHdr *h)
{
	unsigned int off, len, n, i, k, nslots, total = 0, sidx = OTB_MAX, used = 0, pos = 0, slen = 0;
	const unsigned char *o, *str = 0;
	volatile unsigned int *dir;
	unsigned char *mem, *sdst = 0;
	if (h->hdr < REG_HDR_OTAB)
		return OTB_NONE;
	off = *(const unsigned int *)(b + 0x48);
	len = *(const unsigned int *)(b + 0x4C);
	if (!len)
		return OTB_NONE;
	if (!sec_ok(off, len, h->hdr, size) || (off & 3) || len < 8)
		return OTB_BAD;
	o = b + off;
	n = u16_at(o + 4);
	if (*(const unsigned int *)o != MAGIC_OTB1 || u16_at(o + 6) != 1 || !n || n > OTB_MAX || 8 + 16 * n > len)
		return OTB_BAD;
	dir = eboot_word(OTP_VA);
	if (!dir || dir[0] != MAGIC_OTP1 || (dir[1] >> 16) != 1)
		return OTB_NO_DIR;
	nslots = dir[1] & 0xFFFFu;
	if (!nslots || nslots > OTB_SLOTS)
		return OTB_NO_DIR;
	for (i = 0; i < n; i++) {
		const unsigned char *r = o + 8 + 16 * i;
		unsigned int slot = u16_at(r), st = u16_at(r + 2), rows = u16_at(r + 4), fl = u16_at(r + 6);
		unsigned int doff = *(const unsigned int *)(r + 8), dlen = *(const unsigned int *)(r + 12);
		if ((doff & 3) || doff < 8 + 16 * n || doff > len || dlen > len - doff || !dlen || st * rows != dlen)
			return OTB_BAD;
		if (slot == OTB_STR) {
			if (st != 1 || fl || sidx != OTB_MAX || o[doff + dlen - 1])
				return OTB_BAD;         /* one strings record, NUL-terminated */
			sidx = i;
			str = o + doff;
			slen = dlen;
		} else {
			unsigned int dv;
			if (slot >= nslots || (used >> slot & 1) || !st || st > OTB_STRIDE || rows > OTB_ROWS ||
			    (fl & ~OTB_KEYREF) || ((fl & OTB_KEYREF) && st != 4))
				return OTB_BAD;
			dv = dir[2 + slot];
			if (dv < OTB_IMG_LO || dv >= OTB_IMG_HI)
				return OTB_NO_DIR;      /* not a vanilla default: no engine 2.8.0 directory there */
			used |= 1u << slot;
		}
		total += (dlen + 15u) & ~15u;
	}
	g_otb_blk = sceKernelAllocPartitionMemory(2, "xtra_otab", PSP_SMEM_High, total, 0);
	if (g_otb_blk < 0) {
		g_otb_blk = -1;
		return OTB_ALLOC;
	}
	mem = sceKernelGetBlockHeadAddr(g_otb_blk);
	if (str) {                              /* strings first: KEYREF entries need their address */
		sdst = mem;
		for (k = 0; k < slen; k++)
			sdst[k] = str[k];
		pos = (slen + 15u) & ~15u;
	}
	for (i = 0; i < n; i++) {
		const unsigned char *r = o + 8 + 16 * i;
		unsigned int slot = u16_at(r), fl = u16_at(r + 6);
		unsigned int doff = *(const unsigned int *)(r + 8), dlen = *(const unsigned int *)(r + 12);
		unsigned char *d = mem + pos;
		if (slot == OTB_STR)
			continue;
		for (k = 0; k < dlen; k++)
			d[k] = o[doff + k];
		if (fl & OTB_KEYREF) {
			unsigned int *w = (unsigned int *)d;
			for (k = 0; k < dlen / 4; k++) {
				unsigned int v = w[k], x = v & 0xFFFFu;
				if ((v & 0xFFFF0000u) != 0x80000000u)
					continue;
				if (!sdst || x >= slen || (x && str[x - 1])) {      /* a string start inside the record */
					otab_drop();
					return OTB_BAD;
				}
				w[k] = PTR32(sdst + x);
			}
		}
		g_otb_slot[g_otb_n] = slot;
		g_otb_ptr[g_otb_n] = PTR32(d);
		g_otb_rows[g_otb_n] = u16_at(r + 4);    /* 2.8.2: the GRID record's row count (page 2) */
		g_otb_n++;
		pos += (dlen + 15u) & ~15u;
	}
	g_extra.otab_bytes = total;
	g_extra.otab_addr = PTR32(mem);
	return OTB_READY;
}

static int otab_publish(void)
{
	volatile unsigned int *dir = eboot_word(OTP_VA);
	unsigned int i;
	if (!g_otb_n)
		return OTB_NONE;
	if (!dir || dir[0] != MAGIC_OTP1) {
		otab_drop();
		return OTB_NO_DIR;
	}
	for (i = 0; i < g_otb_n; i++) {         /* every slot still holds its disc default (one writer only) */
		unsigned int v = dir[2 + g_otb_slot[i]];
		if (v < OTB_IMG_LO || v >= OTB_IMG_HI) {
			otab_drop();
			return OTB_TAKEN;
		}
	}
	for (i = 0; i < g_otb_n; i++) {
		g_otb_old[i] = dir[2 + g_otb_slot[i]];
		dir[2 + g_otb_slot[i]] = g_otb_ptr[i];
		g_extra.otab_slots |= 1u << g_otb_slot[i];
	}
	return OTB_LIVE;
}

/* ---- 2.8.2 (Phase 3 P3.5, notes/phase3/P3.5-grid-page2.md): grid page 2 ------------------------------------------
 * The select grid code of the menu overlay is shared by every grid scene. The engine package (p33_tables.py layout
 * 2.8.2) gives it two more OTP1 slots: GRID (the row table the grid getter returns; module copy = the 34 page-1 rows +
 * the page-2 rows of EXTRA.REG, installer data) and HOOKS (a table of u32: the targets of the menu trampolines of the
 * grid's init / frame handlers / random pick / mark function, the builder's row range PG_START / PG_END, and the game
 * functions the module calls back: BUILD, CURSOR_OWNER, CURSOR_HOME; its disc default is the vanilla copy of that table
 * in the menu block, so a disc without the module runs the game's own functions). Row indexes stay GLOBAL (page 2 =
 * rows 34..): only the builder's loop is page-aware. grid_publish (after otab_publish) points HOOKS at g_hooks. The
 * menu overlay is not loaded at boot: the vanilla table (g_hook_van) is read only from the wrappers (menu code calls).
 * Wrappers:
 *   INIT   the grid's list becomes a module copy (the scene's 35 entries + the unlocked UNLOCK rows its 35-row walk
 *          never reached; link play: unchanged); start page = the page of the initial owner; PG set around the build.
 *   FRAME  with 2 pages and the grid taking input: L / R (shoulder pair 0x30000, "triggered") or Right on the last /
 *          Left on the first cell of a row -> hide the cells, rebuild the other page, cursor on the remembered owner of
 *          that page (L / R) or on the row's last / first cell (the game's own Right / Left then wraps inside the row).
 *   RANDOM the random pick from every page (Mat M3): fighters in the list, shown in this mode, not marked, not excluded.
 *   MARK   keeps the "marked" bit (list entry +4 bit 1) with the grid's mark calls, so a rebuild restores the marks
 *          (the game's builder end FUN_08A80130 marks list entries with that bit). */
#define OTP_SLOT_UNLOCK 19u
#define OTP_SLOT_GRID   21u
#define OTP_SLOT_HOOKS  22u
#define HK_MAGIC_V      0x31544B48u    /* bytes "HKT1" */
enum { HK_MAGIC, HK_N, HK_INIT, HK_FRAME_A, HK_FRAME_B, HK_PG_START, HK_PG_END, HK_RANDOM, HK_BUILD, HK_CURSOR_OWNER,
       HK_CURSOR_HOME, HK_MARK, HK_PAGE_ROWS, HK_SPARE, HK_WORDS };
enum { GRD_LIVE = 2, GRD_OFF = 0, GRD_NO_SLOT = -1, GRD_TAKEN = -2, GRD_ALLOC = -3 };
#define GL_MAX       72u               /* list entries per grid: the scene's 35 + rows its walk never reaches */
#define GP_N         6u                /* grids remembered at once (opened grids: 1-2 per scene) */
#define GRID_ROW     12u
#define UNLOCK_ROW   20u
#define WALK_ROWS    35u               /* every scene walks 35 unlock rows (FUN_088D5AC8, N = 35) */
#define G_FLAGS_VA   0x089D726Cu       /* save flag array pointer */
#define G_NET_VA     0x089D8140u       /* link-play object pointer (+0x1C bit 0) */
#define G_PAD_VA     0x089D6008u       /* pad objects (FUN_08872088 / FUN_088729A0) */
#define G_RNG_VA     0x09B6CD84u       /* the grid's random seed (FUN_08A8067C) */
#define M_MODES_VA   0x08A8665Cu       /* menu: mode table (0x14-B rows by variant, s16 mode), getter FUN_08A85ED8 */
#define M_UNMARK_VA  0x08A85B70u       /* menu: the "not marked" cell animation id (FUN_08A810A4) */
#define G_NEWFLAG(o)   GFN(unsigned int (*)(int), 0x088D60E4)(o)      /* not seen yet (walker entry +4) */
#define G_COSTUMES(o)  GFN(unsigned int (*)(int), 0x088D5E0C)(o)      /* costume bits (walker entry +6) */
#define G_HIDE(e)      GFN(void (*)(void *), 0x088D9CFC)(e)
#define G_ANIM(e, a)   GFN(void (*)(void *, int, int), 0x088D9F5C)(e, a, 1)
struct gpage {
	unsigned int grid, state;           /* the grid object and its state block (a reused object = a new grid) */
	unsigned short n, ext;              /* entries in list, of them added by the module */
	unsigned char page, npages, redirected, mode;
	unsigned int held;                  /* buttons held last frame (1 L / R, 2 Right, 4 Left): fresh presses only */
	int cur_owner[2];                   /* cursor owner last seen on each page */
	unsigned int list[2 * GL_MAX];      /* walker entries: i32 owner, u16 flags, u16 costume bits */
};
static struct gpage *g_gp;              /* GP_N entries in the module block (the game sees list addresses) */
static unsigned int *g_hooks;           /* HK_WORDS, published in the HOOKS slot */
static unsigned int g_gp_next, g_hook_van, g_grid_rows, g_grid_blk_bytes;
static SceUID g_grid_blk = -1;

static const unsigned int *hk_van(void) { return (const unsigned int *)GMEM(g_hook_van); }
static unsigned char *grid_rows(void) { return GMEM(eboot_word(OTP_VA)[2 + OTP_SLOT_GRID]); }
static int row_owner(unsigned int r) { return S32(grid_rows(), GRID_ROW * r + 8); }
static int link_play(void) { return (U32(GMEM(U32(GMEM(G_NET_VA), 0)), 0x1C) & 1) != 0; }
static int flag_on(unsigned int n)
{
	return (U32(GMEM(U32(GMEM(G_FLAGS_VA), 0)), 4 * (n >> 5)) >> (n & 31)) & 1;
}
static unsigned char *list_entry(unsigned char *grid, int owner)
{
	unsigned char *l = P32(grid, 0x20);
	int i, n = S32(grid, 0x14);
	for (i = 0; l && i < n; i++)
		if (S32(l, 8 * i) == owner)
			return l + 8 * i;
	return 0;
}
static int shown(unsigned int mode, int owner) { return owner != 23 || mode == 1 || mode == 3; }   /* FUN_08A80A4C */
static unsigned int pg_lo(int page) { return page ? hk_van()[HK_PAGE_ROWS] : 0; }
static unsigned int pg_hi(int page) { return page ? g_grid_rows : hk_van()[HK_PG_END]; }
static void set_pg(int page) { g_hooks[HK_PG_START] = pg_lo(page); g_hooks[HK_PG_END] = pg_hi(page); }
static unsigned int page_cells(unsigned char *grid, unsigned int mode, int page)
{
	unsigned int r, n = 0;
	if (page && g_grid_rows <= hk_van()[HK_PAGE_ROWS])
		return 0;
	for (r = pg_lo(page); r < pg_hi(page); r++) {
		int o = row_owner(r);
		if (o > 0 && shown(mode, o) && list_entry(grid, o))
			n++;
	}
	return n;
}
static int owner_page(int owner)
{
	unsigned int r;
	for (r = hk_van()[HK_PAGE_ROWS]; r < g_grid_rows; r++)
		if (row_owner(r) == owner)
			return 1;
	return 0;
}
static struct gpage *gp_find(unsigned char *grid)
{
	unsigned int i;
	if (!g_gp)
		return 0;
	for (i = 0; i < GP_N; i++)
		if (g_gp[i].grid == PTR32(grid) && g_gp[i].state == U32(grid, 0x28))
			return &g_gp[i];
	return 0;
}
static struct gpage *gp_take(unsigned char *grid)
{
	unsigned int i;
	struct gpage *g = 0;
	for (i = 0; i < GP_N; i++)
		if (g_gp[i].grid == PTR32(grid))
			g = &g_gp[i];
	if (!g)
		g = &g_gp[g_gp_next++ % GP_N];
	g->grid = PTR32(grid);
	g->state = U32(grid, 0x28);
	return g;
}

/* the scene's entries + the unlocked rows its walk never reached; the grid then reads the module copy */
static void build_list(unsigned char *grid, struct gpage *g)
{
	const unsigned char *src = P32(grid, 0x20), *tbl;
	unsigned int n = (unsigned int)S32(grid, 0x14), i, k, ext = 0;
	g->redirected = 0;
	g->n = g->ext = 0;
	if (!src || n > WALK_ROWS || link_play())
		return;
	for (i = 0; i < 2 * n; i++)
		g->list[i] = ((const unsigned int *)src)[i];
	tbl = GMEM(eboot_word(OTP_VA)[2 + OTP_SLOT_UNLOCK]);
	for (i = WALK_ROWS; i < OTB_ROWS && n < GL_MAX; i++) {
		const unsigned char *r = tbl + UNLOCK_ROW * i;
		int o = S32(r, 0), fl = S32(r, 4);
		if (o == -1)
			break;
		for (k = 0; k < n && (int)g->list[2 * k] != o; k++)
			;
		if (k < n || (fl >= 0 && !flag_on((unsigned int)fl)))
			continue;
		g->list[2 * n] = (unsigned int)o;
		g->list[2 * n + 1] = (G_NEWFLAG(o) & 0xFFFFu) | (G_COSTUMES(o) & 0xFFFFu) << 16;
		n++;
		ext++;
	}
	g->n = (unsigned short)n;
	g->ext = (unsigned short)ext;
}

static void redirect(unsigned char *grid, struct gpage *g)
{
	U32(grid, 0x20) = PTR32(g->list);
	S32(grid, 0x14) = g->n;
	g->redirected = 1;
}

void p35_init(unsigned char *grid)
{
	const unsigned int *van = hk_van();
	struct gpage *g;
	unsigned int mode;
	g_extra.grid_inits++;
	g = gp_take(grid);
	mode = (unsigned int)(int)*(const short *)(GMEM(M_MODES_VA) + 0x14 * S32(grid, 0x04));
	g->mode = (unsigned char)mode;
	g->page = 0;
	g->npages = 1;
	g->cur_owner[0] = g->cur_owner[1] = 0;
	g->held = 7;                        /* a button already held when the grid opens must be released first */
	build_list(grid, g);
	if (g->n) {
		unsigned int sl = U32(grid, 0x20), sn = (unsigned int)S32(grid, 0x14);
		redirect(grid, g);              /* (counted on the full list; undone below when nothing changes) */
		if (page_cells(grid, mode, 1))
			g->npages = 2;
		if (g->npages == 2 && owner_page(S32(grid, 0x18)))
			g->page = 1;                /* the initial owner (the last pick) is a page-2 fighter */
		if (!g->ext && g->npages == 1) {
			U32(grid, 0x20) = sl;       /* one page and nobody added: the scene's own list, exactly as 2.8.1 */
			S32(grid, 0x14) = (int)sn;
			g->redirected = 0;
		}
	}
	g_extra.grid_info = (g_grid_rows > van[HK_PAGE_ROWS] ? g_grid_rows - van[HK_PAGE_ROWS] : 0) | g->ext << 8 |
			    (unsigned int)g->npages << 16 | (unsigned int)g->page << 20 | (g_extra.grid_info & 0xFF000000u);
	set_pg(g->page);
	gcall(van[HK_INIT], PTR32(grid), 0, 0, 0);
	set_pg(0);
}

/* pad: kind 0 = FUN_08872088(0) (raw PSP button bits), 1 = FUN_088729A0(0) (the menu's button masks, honours the input
 * lock FUN_08873084); entry = the vtable entry offset (s16 this-adjust, u32 function): 0x08 held, 0x10 pressed this
 * frame, 0x20 pressed or repeating (the grid's own direction test) */
static unsigned int pad_hit(int kind, unsigned int entry, unsigned int mask)
{
	unsigned char *o = GMEM(U32(GMEM(G_PAD_VA), 0) + (kind ? 0xC0u : 0u)), *vt = P32(o, 0x34);
	return gcall(U32(vt, entry + 4), PTR32(o) + (unsigned int)(int)*(const short *)(vt + entry), 0, mask, 0);
}
static int row_edge(unsigned char *st, int d)
{
	int c = S32(st, 0x608) + d, row = S32(st, 0x60C);
	if (row < 0 || row > 3)
		return 0;
	for (; c >= 0 && c <= 9; c += d)
		if (U16(st, 0x678 + 0x50 * row + 8 * c) & 1)
			return 0;
	return 1;
}
static void cursor_at(unsigned char *st, int col, int row)
{
	unsigned int i = 10u * (unsigned int)row + (unsigned int)col;
	S32(st, 0x608) = col;
	S32(st, 0x60C) = row;
	S32(st, 0x5FC) = *(short *)(st + 0x67C + 8 * i);
	S32(st, 0x600) = *(short *)(st + 0x67A + 8 * i);
	S32(st, 0x614) = S32(st, 0x600);
	U32(st, 0x5E8) |= 4;                /* as FUN_08A81240: the frame handler refreshes the side panel */
}
static void cursor_first(unsigned char *grid, unsigned char *st)
{
	int i;                              /* the first used cell in reading order (a page-2 row of < 7 cells starts at
					     * column 3: the game's home cell (2, 0) of FUN_08A812FC can be empty) */
	for (i = 0; i < 40; i++)
		if (U16(st, 0x678 + 8 * i) & 1) {
			cursor_at(st, i % 10, i / 10);
			return;
		}
	gcall(hk_van()[HK_CURSOR_HOME], PTR32(grid), 0, 0, 0);
}
static void flip(unsigned char *grid, struct gpage *g, int how)
{
	const unsigned int *van = hk_van();
	unsigned char *st = P32(grid, 0x28);
	int np = !g->page, row0 = S32(st, 0x60C), i, r, c;
	unsigned int idx = 10u * (unsigned int)S32(st, 0x60C) + (unsigned int)S32(st, 0x608);
	if (idx < 40) {
		r = *(short *)(st + 0x67C + 8 * idx);
		if (r >= 0 && (unsigned int)r < (g_grid_rows ? g_grid_rows : van[HK_PG_END]))
			g->cur_owner[g->page] = row_owner((unsigned int)r);
	}
	for (i = 0; i < 40; i++) {
		unsigned int f = U16(st, 0x678 + 8 * i);
		int slot = *(short *)(st + 0x67A + 8 * i);
		if (!(f & 1) || slot < 0 || slot >= 39)
			continue;
		if (f & 4)
			G_ANIM(P32(st, 0x458 + 4 * slot), S32(GMEM(M_UNMARK_VA), 0));
		G_HIDE(P32(st, 0x458 + 4 * slot));
		G_HIDE(P32(st, 0x4F4 + 4 * slot));
	}
	g->page = (unsigned char)np;
	set_pg(np);
	gcall(van[HK_BUILD], PTR32(grid), (unsigned int)S32(st, 0), 0, 0);
	set_pg(0);
	g_extra.grid_flips++;
	if (how == 1) {
		int o = g->cur_owner[np];
		if (!o || !(gcall(van[HK_CURSOR_OWNER], PTR32(grid), (unsigned int)o, 0, 0) & 0xFF))
			cursor_first(grid, st);
		return;
	}
	for (r = row0 > 3 ? 3 : row0; r >= 0; r--)          /* edge: the row's last (Right) / first (Left) cell */
		for (i = 0; i < 10; i++) {
			c = how == 2 ? 9 - i : i;
			if (U16(st, 0x678 + 0x50 * r + 8 * c) & 1) {
				cursor_at(st, c, r);
				return;
			}
		}
	cursor_first(grid, st);
}
static void p35_frame(unsigned char *grid)
{
	struct gpage *g = gp_find(grid);
	unsigned char *st;
	unsigned int h, fresh;
	if (!g || g->npages < 2)
		return;
	st = P32(grid, 0x28);
	/* L 0x10000 / R 0x20000, Right 0x80, Left 0x40 (up 0x10, down 0x20) in the menu pad object FUN_088729A0(0) (raw
	 * PSP bits in object 0: L 0x100, R 0x200); vtable entry 0x08 = held. A flip needs a FRESH press (held now, not
	 * last frame): this hook runs before the game's frame handler, so on that frame the game has not moved the cursor
	 * yet, and a held / repeating button never flips again (runtime, P3.5 note §3) */
	h = (pad_hit(1, 0x08, 0x30000) ? 1u : 0u) | (pad_hit(1, 0x08, 0x80) ? 2u : 0u) | (pad_hit(1, 0x08, 0x40) ? 4u : 0u);
	fresh = h & ~g->held;
	g->held = h;
	if ((U32(st, 0x5E8) & 0x1000) || S32(st, 0x620) > 0)
		return;                         /* the grid does not take input now (as its frame handlers) */
	if (fresh & 1)
		flip(grid, g, 1);
	else if ((fresh & 2) && row_edge(st, 1))         /* Right on the row's last cell */
		flip(grid, g, 2);
	else if ((fresh & 4) && row_edge(st, -1))        /* Left on the row's first cell */
		flip(grid, g, 3);
}
void p35_frame_a(unsigned char *grid) { p35_frame(grid); gcall(hk_van()[HK_FRAME_A], PTR32(grid), 0, 0, 0); }
void p35_frame_b(unsigned char *grid) { p35_frame(grid); gcall(hk_van()[HK_FRAME_B], PTR32(grid), 0, 0, 0); }

/* FUN_08A8067C(grid, n, excluded rows, out row): one row from every page (M3) */
void p35_random(unsigned char *grid, int nx, const int *excl, int *out)
{
	struct gpage *g = gp_find(grid);
	unsigned int pool[2 * GL_MAX], n = 0, r, k;
	int p;
	g_extra.grid_info = (g_extra.grid_info & 0x00FFFFFFu) | ((g_extra.grid_info + 0x01000000u) & 0xFF000000u);
	if (!g || !g->redirected) {
		gcall(hk_van()[HK_RANDOM], PTR32(grid), (unsigned int)nx, PTR32(excl), PTR32(out));
		return;
	}
	*out = -1;
	for (p = 0; p < g->npages; p++)
		for (r = pg_lo(p); r < pg_hi(p) && n < 2 * GL_MAX; r++) {
			int o = row_owner(r);
			unsigned char *e = o > 0 && shown(g->mode, o) ? list_entry(grid, o) : 0;
			if (!e || (U16(e, 4) & 2))
				continue;
			for (k = 0; k < (unsigned int)(nx > 0 ? nx : 0) && excl[k] != (int)r; k++)
				;
			if (k == (unsigned int)(nx > 0 ? nx : 0))
				pool[n++] = r;
		}
	if (!n)
		return;
	U32(GMEM(G_RNG_VA), 0) = U32(GMEM(G_RNG_VA), 0) * 0x343FDu + 0x269EC3u;
	*out = (int)pool[(U32(GMEM(G_RNG_VA), 0) >> 16 & 0x7FFFu) % n];
}

/* FUN_08A810A4(grid, on, owner) -> found: the list bit follows the mark (only in the module copy) */
unsigned int p35_mark(unsigned char *grid, unsigned int on, unsigned int owner)
{
	struct gpage *g = gp_find(grid);
	unsigned char *e = g && g->redirected ? list_entry(grid, (int)owner) : 0;
	if (e)
		U16(e, 4) = (unsigned short)((on & 0xFF) ? (U16(e, 4) | 2) : (U16(e, 4) & ~2u));
	return gcall(hk_van()[HK_MARK], PTR32(grid), on, owner, 0);
}

static int grid_publish(void)
{
	volatile unsigned int *dir = eboot_word(OTP_VA);
	unsigned int v, i;
	unsigned char *mem;
	if (!dir || dir[0] != MAGIC_OTP1 || (dir[1] & 0xFFFFu) <= OTP_SLOT_HOOKS)
		return GRD_NO_SLOT;
	v = dir[2 + OTP_SLOT_HOOKS];
	if (!v)
		return GRD_NO_SLOT;             /* an older engine directory (spare slot) */
	if (v < OTB_IMG_LO || v >= OTB_IMG_HI)
		return GRD_TAKEN;
	g_grid_blk_bytes = GP_N * sizeof(struct gpage) + 4 * HK_WORDS;
	g_grid_blk = sceKernelAllocPartitionMemory(2, "xtra_grid", PSP_SMEM_High, g_grid_blk_bytes, 0);
	if (g_grid_blk < 0) {
		g_grid_blk = -1;
		return GRD_ALLOC;
	}
	mem = sceKernelGetBlockHeadAddr(g_grid_blk);
	for (i = 0; i < g_grid_blk_bytes; i++)
		mem[i] = 0;
	g_hooks = (unsigned int *)mem;
	g_gp = (struct gpage *)(mem + 4 * HK_WORDS);
	for (i = 0; i < g_otb_n; i++)
		if (g_otb_slot[i] == OTP_SLOT_GRID)
			g_grid_rows = g_otb_rows[i];
	g_hook_van = v;
	g_hooks[HK_MAGIC] = HK_MAGIC_V;
	g_hooks[HK_N] = HK_WORDS;
	g_hooks[HK_INIT] = PTR32(p35_init);
	g_hooks[HK_FRAME_A] = PTR32(p35_frame_a);
	g_hooks[HK_FRAME_B] = PTR32(p35_frame_b);
	g_hooks[HK_RANDOM] = PTR32(p35_random);
	g_hooks[HK_MARK] = PTR32(p35_mark);
	g_hooks[HK_PG_END] = 34;            /* set from the vanilla table before every build (p35_init / flip) */
	dir[2 + OTP_SLOT_HOOKS] = PTR32(g_hooks);
	return GRD_LIVE;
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
#define REG_FAIL(code) do { otab_drop(); sceKernelFreePartitionMemory(blk); return (code); } while (0)
	if (h->magic != MAGIC_REG || h->version != 1 || h->hdr < sizeof(RegHdr) || (h->hdr & 3) ||
	    h->hdr > (unsigned int)size || h->row_size < REG_ROW || (h->row_size & 3) || h->row_count > REG_MAX_SLOTS)
		REG_FAIL(REG_BAD_HEADER);
	if (!sec_ok(h->rows_off, (unsigned int)h->row_size * h->row_count, h->hdr, size) ||
	    !sec_ok(h->io_off, h->item_count, h->hdr, size) ||
	    h->fx_count > (unsigned int)size / 8 || !sec_ok(h->fx_off, h->fx_count * 8, h->hdr, size) ||
	    h->fr_count > FRANGE_MAX || h->fr_zero || (h->fr_off & 3) ||
	    !sec_ok(h->fr_off, 4u * h->fr_count, h->hdr, size) ||
	    !sec_ok(h->aux_off, h->aux_size, h->hdr, size) || !sec_ok(h->st_off, h->st_size, h->hdr, size) ||
	    (h->rows_off & 3) || (h->fx_off & 3) || h->fx_count > FX_MAX || h->item_count > ITEM_MAX)
		REG_FAIL(REG_BAD_SECTION);
	for (i = h->hdr; i < (unsigned int)size; i += 4)
		sum += *(const unsigned int *)(b + i);
	if (sum != h->sum)
		REG_FAIL(REG_BAD_SUM);
	if (h->min_engine > ENGINE_VERSION)
		REG_FAIL(REG_TOO_NEW);
	if (h->hdr >= REG_HDR_ROSTER) {     /* 2.6.0 (E7): roster id + the installer's stub ABI hash */
		g_extra.roster_reg = *(const unsigned int *)(b + 0x40);
		g_extra.reg_abi = *(const unsigned int *)(b + 0x44);
		g_extra.roster_info |= RI_REG_ID;
	}
	if (!roster_ok())
		REG_FAIL(REG_ROSTER);
	g_extra.otab_state = otab_prepare(b, (unsigned int)size, h);     /* 2.8.0 (P3.3): before anything is built */
	if (g_extra.otab_state < 0) {
		g_extra.first_bad = 0xD0000u | (unsigned int)(-g_extra.otab_state);
		REG_FAIL(REG_BAD_SECTION);
	}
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
	/* P2.3: gate-flag ranges (sorted, non-overlapping, 1..n flags each, inside 0..5119) -> g_franges; published
	 * (FLAG_PTR / FLAG_N) with the registry for the EBOOT helper FLAGPKG (Jukebox gates) */
	{
		unsigned int end = 0, tot = 0;
		for (i = 0; i < h->fr_count; i++) {
			unsigned int x = *(const unsigned int *)(b + h->fr_off + 4 * i), lo = x & 0xFFFFu, n = x >> 16;
			if (!n || lo + n > FLAG_LIMIT || lo < end) {
				g_extra.first_bad = 0xC0000u | i;
				REG_FAIL(REG_BAD_SECTION);
			}
			end = lo + n;
			tot += n;
			g_franges[i] = x;
		}
		g_fr_n = h->fr_count;
		g_extra.flag_ranges = g_fr_n | tot << 16;
	}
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
			g_fx[i].owner = io < h->item_count ? b[h->io_off + io] & 0x3Fu : 0;   /* bit 7 = start-owned */
			g_fx[i].ivalue = v > 0.0f && v < 100000.0f ? (int)v : 0;
			g_fx[i].fbits = *(const unsigned int *)(x + 4);
			if (!(v > 0.0f) || g_fx[i].fbits > FX_EX_DRAIN_MAX)
				g_fx[i].fbits = 0;      /* (positive floats order like their bits) */
			/* REFLECT_POWER as R4's /128 fixed point: q7 = round(v * 128) (1.5 -> 192); 0 = unusable */
			g_fx[i].q7 = v > 0.0f && v <= FX_REFLECT_POWER_MAX ? (int)(v * 128.0f + 0.5f) : 0;
		}
		g_fx_count = h->fx_count;
		/* item_owner bytes (P2.4 step 4): owner (bits 0-5, 0 = vanilla item) must have a row, bit 6 = 0, the
		 * start-owned bit 7 needs an owner */
		for (i = 0; i < h->item_count; i++) {
			unsigned int ob = b[h->io_off + i], ow = ob & 0x3Fu;
			if ((ob & 0x40u) || ((ob & ITEM_START_BIT) && !ow) ||
			    (ow && (ow < REG_FIRST || ow - REG_FIRST >= slots ||
				    ROW_OWNER(g_reg_dense + (ow - REG_FIRST) * REG_ROW) != ow))) {
				g_extra.first_bad = 0xB0000u | i;
				g_reg_slots = 0;
				g_fx_count = 0;
				sceKernelFreePartitionMemory(dblk);
				g_reg_dense = 0;
				REG_FAIL(REG_BAD_SECTION);
			}
		}
		if (!aux_load(b + h->aux_off, h->aux_size, h)) {
			g_reg_slots = 0;
			g_tri_owners = g_eeguard_owners = g_expage_owners = 0;
			g_scale_n = 0;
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
		/* P2.4 step 4: item ownership (only rows with ITEM_OWNER own items for the equip / list / menu / panel
		 * stubs), start-owned list (ENSURE / NEWGAME), level scaling (ITEM_SCALING rows, their own items only) */
		g_item_lo = h->item_lo;
		g_item_n = h->item_count;
		for (i = 0; i < h->item_count; i++) {
			unsigned int ob = b[h->io_off + i], ow = ob & 0x3Fu;
			g_item_own[i] = 0;
			g_item_start[i] = 0;
			if (!ow || !(ROW_FEAT(g_reg_dense + (ow - REG_FIRST) * REG_ROW) & FEAT_BIT(FEAT_ITEM_OWNER)))
				continue;
			g_item_own[i] = (unsigned char)ow;
			g_itemown_owners |= 1u << (ow - REG_FIRST);
			if (ob & ITEM_START_BIT) {
				g_item_start[i] = 1;
				g_start_ids[g_start_n++] = (unsigned short)(h->item_lo + i);
				g_start_owners |= 1u << (ow - REG_FIRST);
			}
		}
		g_ens_max = g_start_n ? g_start_ids[g_start_n - 1] : 0;
		g_ens_lim = g_start_n < ITEM_CEIL ? ITEM_CEIL - g_start_n : 0;
		for (i = 0; i < g_scale_n; i++) {
			struct scale_row *sr = &g_scale[i];
			unsigned int io = (unsigned int)sr->item - h->item_lo, ow = sr->owner;
			if (io >= h->item_count || (b[h->io_off + io] & 0x3Fu) != ow ||
			    !(ROW_FEAT(g_reg_dense + (ow - REG_FIRST) * REG_ROW) & FEAT_BIT(FEAT_ITEM_SCALING))) {
				sr->owner = 0;                  /* not usable */
				continue;
			}
			g_scale_owners |= 1u << (ow - REG_FIRST);
		}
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
	g_extra.owners_items = g_itemown_owners | g_start_owners << 16;
	g_extra.owners_pics_scale = g_expage_owners | g_scale_owners << 16;
	g_extra.item_info = g_start_n | g_scale_n << 8 | g_item_n << 16;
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
	/* 1. registry pointers (REG_PTR first, the flag ranges, REG_COUNT last) */
	*eboot_word(XSTB_VA + 0x18) = PTR32(g_reg_dense);
	if (g_fr_n) {                   /* P2.3: FLAG_PTR (+0x20) before FLAG_N (+0x24); FLAGPKG reads N first */
		*eboot_word(XSTB_VA + 0x20) = PTR32(g_franges);
		*eboot_word(XSTB_VA + 0x24) = g_fr_n;
	}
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

/* ---- P2.14 (2.7.0): bigger menu picture pool ------------------------------------------------------------------
 * The game's ring (menu manager FUN_088CE968, 270 nodes {u32 object, u32 next} + 270 objects of 20 B, free head at
 * +0x1095C, tail at +0x10960, next of the 270th node at +0xF440) is rebuilt by FUN_088CE968 AFTER module_start (boot
 * order FUN_0893354C: 0x0893361C loads this module, 0x08933934 calls FUN_088CE968). So the module only prepares a
 * chain of POOL_EXTRA nodes + zeroed objects in its own memory and publishes it; the EBOOT words of the engine package
 * (p214_pool.py) then set node 270's next = POOL_HEAD and the chain's last next = node 1 when POOL_HEAD != 0. Every
 * alloc / free site of the game only follows head / tail / next, so nothing else changes. Not undone at module_stop
 * once FUN_088CE968 has linked it (the game keeps the pointers; the module never unloads while the game runs). */
#define POOL_EXTRA   256u               /* extra picture objects (12 more fighters x ~6 per scene = 72; notes §4) */
#define POOL_OBJ     20u                /* game picture object size (FUN_088D11C8: 0x10E x 0x14) */
#define POOL_NODE    8u                 /* ring node {object, next} */
#define POOL_HEAD_VA (XSTB_VA + 0x28)   /* 0x089A8B4C: first extra node (0 = no pool; the EBOOT words test this) */
#define POOL_LAST_VA (XSTB_VA + 0x2C)   /* 0x089A8B50: last extra node (its next is written by the EBOOT words) */
#define POOL_SITE_VA 0x088CEC58u        /* the EBOOT words that read them (picture_pool_splice.json) */
#define POOL_SITE_W0 0x3C05089Bu        /* lui a1,0x089b */
#define POOL_SITE_W1 0x8CA68B4Cu        /* lw a2,-0x74b4(a1) = POOL_HEAD */
enum { POOL_LIVE = 2, POOL_OFF = 0, POOL_NO_XSTB = -1, POOL_NO_HOOK = -2, POOL_TAKEN = -3, POOL_ALLOC = -4 };

static int pool_start(void)
{
	volatile unsigned int *hd = eboot_word(XSTB_VA), *ph = eboot_word(POOL_HEAD_VA), *pl = eboot_word(POOL_LAST_VA);
	volatile unsigned int *w0 = eboot_word(POOL_SITE_VA), *w1 = eboot_word(POOL_SITE_VA + 4);
	unsigned int *nodes;
	unsigned char *objs;
	unsigned int i, bytes = POOL_EXTRA * (POOL_NODE + POOL_OBJ);
	SceUID blk;
	if (!hd || *hd != MAGIC_XSTB || !ph || !pl)
		return POOL_NO_XSTB;
	if (!w0 || !w1 || *w0 != POOL_SITE_W0 || *w1 != POOL_SITE_W1)
		return POOL_NO_HOOK;            /* engine words older than 2.7.0: the game would never read the chain */
	if (*ph || *pl)
		return POOL_TAKEN;
	blk = sceKernelAllocPartitionMemory(2, "xtra_pool", PSP_SMEM_High, bytes, 0);
	if (blk < 0)
		return POOL_ALLOC;
	nodes = (unsigned int *)sceKernelGetBlockHeadAddr(blk);
	objs = (unsigned char *)nodes + POOL_EXTRA * POOL_NODE;
	for (i = 0; i < POOL_EXTRA * POOL_OBJ; i++)
		objs[i] = 0;                    /* the game zeroes its own 270 objects in FUN_088CE968 */
	for (i = 0; i < POOL_EXTRA; i++) {
		nodes[2 * i] = PTR32(objs + POOL_OBJ * i);
		nodes[2 * i + 1] = i + 1 < POOL_EXTRA ? PTR32(&nodes[2 * i + 2]) : 0;   /* last: set by the EBOOT words */
	}
	g_extra.pool_extra = POOL_EXTRA;
	g_extra.pool_nodes = PTR32(nodes);
	g_extra.pool_bytes = bytes;
	*pl = PTR32(&nodes[2 * (POOL_EXTRA - 1)]);
	*ph = PTR32(nodes);                 /* published last: the EBOOT words test POOL_HEAD */
	return POOL_LIVE;
}

static void v2_start(void)
{
	g_extra.tail2 = MAGIC_TAIL2;
	if (ROSTER_ACCEPT_OLD)
		g_extra.roster_info |= RI_ACCEPT_OLD;
	g_extra.v2_step = 1;
	g_extra.reg_state = reg_load();
	g_extra.v2_step = 4;
	g_extra.stub_state = stubs_install();
	g_extra.v2_step = 6;
	g_extra.pool_state = pool_start();  /* P2.14: independent of the registry result (v2_step stays 6) */
	if (g_extra.reg_state == REG_LIVE)  /* P3.3: the owner-table copies only with a live registry */
		g_extra.otab_state = otab_publish();
	else
		otab_drop();
	if (g_extra.otab_state == OTB_LIVE) /* P3.5: the grid hooks only with the owner tables (GRID / UNLOCK copies) */
		g_extra.grid_state = grid_publish();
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
		*eboot_word(XSTB_VA + 0x24) = 0;
		*eboot_word(XSTB_VA + 0x20) = 0;
		*eboot_word(XSTB_VA + 0x18) = 0;
	}
	if (g_extra.otab_state == OTB_LIVE) {     /* P3.3: the vanilla tables back (only slots still ours) */
		volatile unsigned int *dir = eboot_word(OTP_VA);
		for (i = 0; i < g_otb_n; i++)
			if (dir && dir[2 + g_otb_slot[i]] == g_otb_ptr[i])
				dir[2 + g_otb_slot[i]] = g_otb_old[i];
	}
	if (g_extra.grid_state == GRD_LIVE) {     /* P3.5: the vanilla hook table back */
		volatile unsigned int *dir = eboot_word(OTP_VA);
		if (dir && dir[2 + OTP_SLOT_HOOKS] == PTR32(g_hooks))
			dir[2 + OTP_SLOT_HOOKS] = g_hook_van;
	}
	if (g_extra.pool_state == POOL_LIVE && *eboot_word(POOL_HEAD_VA) == g_extra.pool_nodes) {
		*eboot_word(POOL_HEAD_VA) = 0;  /* un-publish (only matters before FUN_088CE968 ran; memory is kept) */
		*eboot_word(POOL_LAST_VA) = 0;
	}
}
