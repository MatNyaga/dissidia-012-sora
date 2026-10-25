/*
 * EXTRA.PRX engine v2 behaviours. Included by v2.c.
 *  - P2.4 step 1 (notes/phase2/P2.4-tri.md): Sora's Trinity Limit controller TRI (stubs 0-4), the Kingdom Key EX gain
 *    EE_HIT (stub 5), EE_GUARD / EE_PROJ / TRI_HPROW (module-internal since step 2).
 *  - P2.4 step 2 (notes/phase2/P2.4-reflect.md): the EX Reflect guard of the old battle-overlay cave = IS_SORA_EX
 *    (is_reflect_ex), C1 (stub 8, guard kind 4 -> 12), C2 (stub 9, guarded melee hit sent back as a fresh hit through
 *    the game's direct-hit queue + EE_GUARD), C3 (stub 10, projectile outcome 7), C7 (stub 12, aimed deflect +
 *    EE_PROJ) and HELM (stub 6, Crown Pendant EX drain). C4 has no C: it is the stub's EBOOT fallback.
 *  - P2.4 step 3 (notes/phase2/P2.4-shield.md): SHIELD (stub 20, Save the King: a reflected hit's power x the item_fx
 *    REFLECT_POWER value) = the last user of R4's EE_B; EBOOT 0x089A8D24 (SHIELD) and 0x089A8DE4-0x089A8F0C (EE_B +
 *    state) are back to the clean words.
 *  - P2.4 step 4 (notes/phase2/P2.4-items.md): item ownership + the menu hooks of R4's EXITEMS / dead jump table =
 *    ENSURE (13), NEWGAME (14), ELIG (15), ROWMASK (16), MENU_FIX (17), PICID3 / PICID0 (18 / 19), STASH (21), SCALE
 *    (22), PANEL_LIT (24); the rest of EXITEMS and the dead jump table are back to the clean words.
 *
 * Port rule: the same game calls in the same order with the same arguments as the R4 asm (tools/scripts/
 * spot33_reflect.py TRINITY + EE_A + EE_B, spot33_exitems.py SHIELD), the same field reads (float fields compared as their int bit patterns,
 * exactly like the asm's `lw` + `slt`), state re-read after every call. Differences, all on purpose:
 *  - no owner number: "is this fighter's row TRI / EE / reflect?" = registry row lookup (owner -> dense slot, the
 *    module's equivalent of the EBOOT REG_ROW) + feature masks built at load time (v2.c);
 *  - per-fighter numbers come from EXTRA.REG: voice id = aux TRI voice_bank * 100 + params.voice_bar, motions,
 *    banners, prompt text (aux TRI), gains from the item_fx section (EX_HIT_GAIN / EX_GUARD_GAIN of an item the
 *    fighter's owner owns), combo cap/gap, HP-reflect refill + dedup (aux EE). The grade table (taps 5/10/15/19, grade
 *    effects 0x32-0x34) and the 180 / 50 timers are the controller's own constants (Cloud's table);
 *  - the EE state (2 participants x 6 words) lives in the module's .bss instead of EBOOT 0x089A8EDC (same zeroed start,
 *    never reset, as before);
 *  - NULL checks where the asm would read through a NULL pointer (only reachable with broken game state).
 * Battle-overlay functions are called from battle-overlay hook sites (S0-S6, S10, S12: the overlay is resident) and
 * from the two EBOOT hooks C1 / C2 (S8 / S9, the clash resolver), which first check battle_resident() (ENGINE.md
 * overlay rule; R4's cave got this for free because it lived in the overlay).
 * Every vector handed to a game function lives in 16-byte aligned module .bss (the game's VFPU lv.q / sv.q need it),
 * never on the C stack (P2.4-tri.md §8).
 */

/* 32-bit field access (pointers in game structs are 32-bit; the host test maps its fake structs below 4 GB) */
#define P32(b, o)  ((unsigned char *)(unsigned long)*(unsigned int *)((unsigned char *)(b) + (o)))
#define U32(b, o)  (*(unsigned int *)((unsigned char *)(b) + (o)))
#define S32(b, o)  (*(int *)((unsigned char *)(b) + (o)))
#define U16(b, o)  (*(unsigned short *)((unsigned char *)(b) + (o)))
#define U8(b, o)   (*(unsigned char *)((unsigned char *)(b) + (o)))
#define F32(b, o)  (*(float *)((unsigned char *)(b) + (o)))

#ifdef HOST_TEST
void *host_fn(unsigned int addr);
void *host_mem(unsigned int addr);
#define GFN(t, a)  ((t)host_fn(a))
#define GMEM(a)    ((unsigned char *)host_mem(a))
#else
/* Game calls go through gt_<address>, a thunk that re-aligns sp to 16 bytes around the call (P2.4 freeze fix,
 * notes/phase2/P2.4-tri.md §8). psp-gcc's EABI keeps sp only 8-byte aligned (module frames of 8 / 24 / 72 bytes),
 * but the game's code keeps VFPU vectors and matrices on its stack and stores them with sv.q, which needs 16-byte
 * alignment: the bar-full voice (beh_tri_bar, frame 8) reached a stack matrix copy at sp = 8 mod 16, and PPSSPP's JIT
 * (aligned MOVAPS) then looped forever in its fault handler; on hardware it is an address error. The thunk leaves
 * every EABI argument register (a0-a3, t0-t3, f12-f19) alone, clobbers only at and v1, keeps 16 free bytes under the
 * callee's entry sp, and returns the callee's v0 / f0. Every game function used here must be in GAME_FNS. */
#define GFN(t, a)  ((t)(void *)gt_##a)
#define GMEM(a)    ((unsigned char *)(a))
#define GAME_FNS(X) X(0x08B326C4) X(0x088D9F5C) X(0x088A6A78) X(0x088A9DE8) X(0x088A6C70) X(0x088DA060) \
	X(0x08834DF4) X(0x08856D48) X(0x08856A58) X(0x0882FA10) X(0x0882FB90) X(0x0884EA08) X(0x08834C10) \
	X(0x088359A8) X(0x08AFD170) X(0x08B34378) X(0x08836DAC) X(0x08808468) X(0x089A38E0) X(0x089A3BC8) \
	X(0x08ADA2F8) X(0x088D60E4) X(0x088D5E0C) X(0x088D9CFC)
#define GT_DECL(a) extern char gt_##a[];      /* asm thunk (a code label, declared as bytes: no prototype to clash) */
GAME_FNS(GT_DECL)
#define GT_ASM(a) \
	".globl gt_" #a "\n.type gt_" #a ", @function\ngt_" #a ":\n" \
	"  move  $v1, $sp\n" \
	"  addiu $sp, $sp, -32\n" \
	"  addiu $at, $zero, -16\n" \
	"  and   $sp, $sp, $at\n" \
	"  sw    $v1, 16($sp)\n" \
	"  sw    $ra, 20($sp)\n" \
	"  lui   $at, %hi(" #a ")\n" \
	"  addiu $at, $at, %lo(" #a ")\n" \
	"  jalr  $at\n" \
	"  nop\n" \
	"  lw    $ra, 20($sp)\n" \
	"  jr    $ra\n" \
	"  lw    $sp, 16($sp)\n"
__asm__(".text\n.set push\n.set noreorder\n.set noat\n" GAME_FNS(GT_ASM) ".set pop\n");
/* 2.8.2 (P3.5): gcall(fn, a, b, c, d) = fn(a, b, c, d) for a game function known only at run time (the menu hook
 * table), with the same 16-byte stack re-alignment as gt_*: a0 = fn, a1..a3 / t0 = its arguments (EABI). */
unsigned int gcall(unsigned int fn, unsigned int a, unsigned int b, unsigned int c, unsigned int d);
__asm__(".text\n.set push\n.set noreorder\n.set noat\n"
	".globl gcall\n.type gcall, @function\ngcall:\n"
	"  move  $v1, $sp\n"
	"  addiu $sp, $sp, -32\n"
	"  addiu $at, $zero, -16\n"
	"  and   $sp, $sp, $at\n"
	"  sw    $v1, 16($sp)\n"
	"  sw    $ra, 20($sp)\n"
	"  move  $at, $a0\n"
	"  move  $a0, $a1\n"
	"  move  $a1, $a2\n"
	"  move  $a2, $a3\n"
	"  jalr  $at\n"
	"  move  $a3, $t0\n"
	"  lw    $ra, 20($sp)\n"
	"  jr    $ra\n"
	"  lw    $sp, 16($sp)\n"
	".set pop\n");
#endif
#ifdef HOST_TEST
unsigned int host_gcall(unsigned int fn, unsigned int a, unsigned int b, unsigned int c, unsigned int d)
	__attribute__((weak));
#define gcall host_gcall
#endif

/* game functions (battle overlay unless noted), as R4's asm calls them */
#define G_TAPPED(f)               GFN(int (*)(void *), 0x08B326C4)(f)                 /* O pressed this frame */
#define G_ELEM_FLASH(e, a, b)     GFN(void (*)(void *, int, int), 0x088D9F5C)(e, a, b)  /* EBOOT ui element */
#define G_EFF_KILL(h)             GFN(void (*)(void *), 0x088A6A78)(h)
#define G_EFF_SPAWN(m, id, p, z, x) GFN(unsigned int (*)(void *, int, void *, int, int), 0x088A9DE8)(m, id, p, z, x)
#define G_EFF_STOP(h)             GFN(void (*)(void *), 0x088A6C70)(h)
#define G_ELEM_FREE(e)            GFN(void (*)(void *), 0x088DA060)(e)
#define G_SHOW(v, x)              GFN(void (*)(void *, float), 0x08834DF4)(v, x)
#define G_BANNER(m, f, t, k)      GFN(void (*)(void *, void *, int, int), 0x08856D48)(m, f, t, k)
#define G_BANNER_CLR(m)           GFN(void (*)(void *), 0x08856A58)(m)
#define G_MOTION(m, id, z, a, b)  GFN(void (*)(void *, int, int, float, float), 0x0882FA10)(m, id, z, a, b)
#define G_QUEUE(m, id, z, a, b)   GFN(void (*)(void *, int, int, float, float), 0x0882FB90)(m, id, z, a, b)
#define G_VOICE(m, id, k)         GFN(void (*)(void *, int, int), 0x0884EA08)(m, id, k)
#define G_ACTION(f, a, b)         GFN(void (*)(void *, int, int), 0x08834C10)(f, a, b)
#define G_SET_POS(f, p, k)        GFN(void (*)(void *, void *, int), 0x088359A8)(f, p, k)
#define G_EVENT(p, ev, arg)       GFN(void (*)(void *, int, void *), 0x08AFD170)(p, ev, arg)
#define G_IS_EX(f)                GFN(int (*)(void *), 0x08B34378)(f)                 /* native EX Mode predicate */
/* Reflect (step 2): EBOOT unless noted */
#define G_HIT_DIR(b, a, d)        GFN(void (*)(void *, void *, void *), 0x08836DAC)(b, a, d)    /* dir b -> a into d */
#define G_DIRECT_HIT(b, id, a, d, k) GFN(void (*)(void *, int, void *, void *, int), 0x08808468)(b, id, a, d, k)
#define G_VSUB(o, x, y)           GFN(void (*)(void *, void *, void *), 0x089A38E0)(o, x, y)   /* o = x - y (lv.q/sv.q) */
#define G_VNORM(o, x)             GFN(void (*)(void *, void *), 0x089A3BC8)(o, x)              /* o = x / |x| (xyz) */
#define G_DEFLECT(p, g, d, a3, sp, t1, t2) \
	GFN(void (*)(void *, void *, void *, int, int, int, int), 0x08ADA2F8)(p, g, d, a3, sp, t1, t2)  /* battle */
#define BANNER_MGR()              (P32(GMEM(0x089D4DC8), 0) + 0x69C0)
#define FRAME_DT()                F32(GMEM(0x089D5EAC), 0)
#define PARTICIPANTS()            P32(GMEM(0x089D69F8), 0)
/* the resident overlay's ELF header: the loader copies it to 0x089DD46C on every overlay load (p_vaddr at +0x3C,
 * p_filesz at +0x44). Battle overlay = vaddr 0x089DD4C0 and filesz 0x185AB0 (clean; R4's cave made it 0x185CB0;
 * menu 0x17BD98, extra 0x5EF8): accept the clean size up to the 512-byte room before EBOOT's second segment. */
#define OVL_HDR_VADDR()           U32(GMEM(0x089DD4A8), 0)
#define OVL_HDR_FILESZ()          U32(GMEM(0x089DD4B0), 0)
#define BATTLE_FILESZ_LO          0x185AB0u
#define BATTLE_FILESZ_HI          0x185CB0u

/* per-slot behaviour configuration (filled by the registry loader in v2.c from the aux section) */
struct tri_cfg { int voice; unsigned short full, inc, follow; signed char banner_full, banner_name; unsigned char prompt; };
struct ee_cfg { int cap, gap, hpref, dup, in_ex; };
struct tri_cfg g_tri[REG_MAX_SLOTS];
struct ee_cfg g_ee[REG_MAX_SLOTS];
unsigned int g_tri_owners, g_eehit_owners, g_eeguard_owners, g_reflect_owners;   /* bit (owner - 33) */
unsigned int g_helm_owners, g_c2_owners;     /* step 2: EX_DRAIN item owners (HELM); reflect | EE_GUARD rows (C2) */
unsigned int g_shield_owners;                /* step 3: ITEM_EFFECTS rows owning a REFLECT_POWER item (SHIELD) */
int g_ee_state[2][6];        /* per participant: combo used, last hit frame, guard attacker / motion / time / frame */
static unsigned int g_tri_pos[4] __attribute__((aligned(16)));  /* TRI exit: 16-B position vector (asm: sp+0x10) */
static unsigned int g_c2_dir[4] __attribute__((aligned(16)));   /* C2: hit direction (asm: C2's frame sp+0x10) */
static unsigned int g_c7_dir[4] __attribute__((aligned(16)));   /* C7: aim vector (asm: FUN_08adaa68's sp+0x10) */

/* item effects (EXTRA.REG item_fx + item_owner, copied by the loader) */
#define FX_MAX 32u
struct fx_row { unsigned short item; unsigned char effect, owner; int ivalue; unsigned int fbits; int q7; };
struct fx_row g_fx[FX_MAX];
unsigned int g_fx_count;
#define FX_EX_HIT_GAIN 1u
#define FX_EX_GUARD_GAIN 2u
#define FX_REFLECT_POWER 3u             /* Save the King: reflected-hit power factor, used as q7 = round(v * 128), 0 < v <= 3 */
#define FX_EX_DRAIN 4u                  /* Crown Pendant: EX drain factor (float bits, 0 < v <= 4) */

/* controller TRI's own constants (Cloud's grade table 0x08a3b268: taps, grade effect id or -1) */
static const int TRI_GRADES[4][2] = {{5, 0x32}, {10, 0x33}, {15, 0x34}, {19, -1}};
#define F_180 0x43340000        /* 180.0f: charge timer limit */
#define F_100 0x42C80000        /* 100.0f: full bar */
#define F_50  0x42480000        /* 50.0f: banner time after a full charge */

/* fighter -> dense slot when its owner's row is in MASK, else -1 (the owner byte is *(f+0x2F8)+6) */
static int slot_in(unsigned char *f, unsigned int mask)
{
	unsigned char *rec;
	unsigned int o;
	if (!f || !mask)
		return -1;
	rec = P32(f, 0x2F8);
	if (!rec)
		return -1;
	o = (unsigned int)U8(rec, 6) - REG_FIRST;
	if (o >= g_reg_slots || !(mask >> o & 1))
		return -1;
	return (int)o;
}

/* ---- TRI (feature BURST_MODULE, burst_ctl 0x80, aux TRI record) ---- */
static void tri_voice(unsigned char *f, unsigned char *S, const struct tri_cfg *t)   /* asm TBV_VOICE */
{
	if (U32(S, 0x60))
		return;
	U32(S, 0x60) = 1;                       /* latch: once per charge (manager zeroes it at every burst start) */
	if (t->voice)
		G_VOICE(f + 0xCF0, t->voice, 1);
}

static void tri_update(unsigned char *c, const struct tri_cfg *t)    /* asm TRI_GO .. T_DONE; c = controller */
{
	unsigned char *S = P32(c, 0x14), *e;
	unsigned int s1 = U32(S, 0), st;
	float v;
	if (!s1)
		U32(S, 0) = 1;
	st = U32(S, 0);
	if (st == 1) {
		if (S32(S, 4) < 19 && G_TAPPED(P32(c, 0))) {
			int taps, g;
			S = P32(c, 0x14);
			e = P32(S, 0x44 + 4 * (S32(S, 4) % 5));
			if (e)
				G_ELEM_FLASH(e, 3, 1);          /* tap icon flash */
			S = P32(c, 0x14);
			taps = S32(S, 4) + 1;
			S32(S, 4) = taps;
			g = S32(S, 0x10);
			if ((unsigned int)g < 4 && taps == TRI_GRADES[g][0]) {
				int eff = TRI_GRADES[g][1];
				if (eff != -1) {
					unsigned char *f, *h = P32(S, 0x24);
					unsigned int nh;
					if (h)
						G_EFF_KILL(h);
					f = P32(c, 0);
					nh = G_EFF_SPAWN(P32(P32(f, 0x390), 0x5C), eff, f + 0x4C8, 0, 0);
					S = P32(c, 0x14);
					U32(S, 0x24) = nh;
				}
				S = P32(c, 0x14);
				S32(S, 0x10) += 1;
			}
		}
		S = P32(c, 0x14);                                       /* T_END_CHK */
		if (!(S32(S, 0x18) < F_180) || !(S32(S, 0x14) < F_100)) {
			unsigned char *V;                               /* T_CHARGE_END */
			e = P32(S, 0x24);
			if (e)
				G_EFF_STOP(e);
			S = P32(c, 0x14);
			U32(S, 0x24) = 0;
			e = P32(S, 0x58);
			if (e)
				G_ELEM_FREE(e);
			S = P32(c, 0x14);
			U32(S, 0x58) = 0;
			V = P32(c, 4);
			if (V)
				G_SHOW(V, 1.0f);                        /* victim visible again */
			S = P32(c, 0x14);
			if (S32(S, 0x10) >= 4) {                        /* full: LIMIT BREAK banner + 8500 */
				G_BANNER(BANNER_MGR(), P32(c, 0), t->banner_full, 1);
				S = P32(c, 0x14);
				e = P32(S, 0x5C);
				if (e)
					G_ELEM_FLASH(e, 1, 1);
				tri_voice(P32(c, 0), P32(c, 0x14), t);
				G_MOTION(P32(c, 0) + 0x130, t->full, 0, 0.0f, 0.0f);
				S = P32(c, 0x14);
				U32(S, 0) = 2;
			} else {                                        /* T_INC: incomplete -> inc motion once */
				e = P32(S, 0x5C);
				if (e)
					G_ELEM_FREE(e);
				S = P32(c, 0x14);
				U32(S, 0x5C) = 0;
				G_MOTION(P32(c, 0) + 0x130, t->inc, 0, 0.0f, 0.0f);
				if (t->follow)
					G_QUEUE(P32(c, 0) + 0x130, t->follow, 0, 0.0f, 0.0f);
				S = P32(c, 0x14);
				U32(S, 0) = 5;
			}
		}
	} else if (st == 2) {                                           /* T_S2: banners after 50.0 */
		if (!(S32(S, 0x18) < F_50)) {
			G_BANNER_CLR(BANNER_MGR());
			G_BANNER(BANNER_MGR(), P32(c, 0), t->banner_name, 1);
			S = P32(c, 0x14);
			e = P32(S, 0x5C);
			if (e)
				G_ELEM_FREE(e);
			S = P32(c, 0x14);
			U32(S, 0x5C) = 0;
			U32(S, 0) = 5;
		}
	}
	S = P32(c, 0x14);                                               /* T_DONE: timer */
	v = 0.0f;
	if (s1 == U32(S, 0))
		v = F32(S, 0x18) + FRAME_DT();
	F32(S, 0x18) = v;
}

/* S0 (FUN_08a39db4 variant-1 call): 1 = TRI ran, 0 = not ours (wrapper jumps to the fallback) */
int beh_tri_dispatch(unsigned char *c)
{
	int o = slot_in(P32(c, 0), g_tri_owners);
	if (o < 0)
		return 0;
	tri_update(c, &g_tri[o]);
	return 1;
}

/* S1 (bar display setter, every controller-0 fighter's charge frame): 1 = handled (store + voice latch) */
int beh_tri_bar(float *bar, unsigned char *c, float fill)
{
	unsigned char *f = P32(c, 0), *S;
	int o = slot_in(f, g_tri_owners);
	if (o < 0)
		return 0;
	*bar = fill;                                    /* what FUN_088d9aec does */
	S = P32(c, 0x14);
	if (U32(S, 0) == 1 && S32(S, 0x10) == 4 && U32(S, 0x14) == F_100)
		tri_voice(f, S, &g_tri[o]);
	return 1;
}

/* S2 (variant-1 prompt): the text index to pass on */
int beh_tri_prompt(unsigned char *c, int text)
{
	int o = slot_in(P32(c, 0), g_tri_owners);
	return o < 0 ? text : (int)g_tri[o].prompt;
}

/* S4 (controller-0 vtable +0x5c, opening banner): 1 = ours (no early banner, v0 = -1), 0 = vanilla function */
int beh_tri_vt5c(unsigned char *c)
{
	return U32(c, 8) == 1 && slot_in(P32(c, 0), g_tri_owners) >= 0;
}

/* S3 (burst end, FUN_08a3f448): a0 = fighter, mgr = caller's s0. 1 = grounded exit done (wrapper returns to
 * 0x08A3FCE0, skipping the airborne 8600 + queued 101), 0 = vanilla j 0x08834C10 */
int beh_tri_exit(unsigned char *f, unsigned char *mgr, int a2)
{
	unsigned char *a;
	int o = slot_in(f, g_tri_owners);
	if (o < 0 || U16(mgr, 0x1E4) != g_tri[o].inc)
		return 0;
	G_ACTION(f, 0, a2);                             /* action state 0 */
	a = P32(mgr, 0x26C);
	g_tri_pos[0] = U32(a, 0x80);
	g_tri_pos[1] = U32(a, 0x84);
	g_tri_pos[2] = U32(a, 0x88);
	g_tri_pos[3] = U32(a, 0x8C);
	F32(g_tri_pos, 4) = F32(g_tri_pos, 4) + -1.0f; /* undo the arena-entry lift (1.0 m) */
	G_SET_POS(a, g_tri_pos, 1);
	G_MOTION(P32(mgr, 0x26C) + 0x130, 1, 0, 0.0f, 0.0f);   /* motion 1 = battle stance */
	return 1;
}

/* ---- item / reflect EX gains (EE_B helpers in C) ---- */
static int loadout_has(unsigned char *f, unsigned int item)      /* asm EE_HAS */
{
	unsigned char *rec = P32(f, 0x30C), *p;
	int i;
	if (!rec)
		return 0;
	p = rec + (signed char)U8(rec, 0x773) * 0xC6;
	for (i = 0; i < 4; i++)
		if (U16(p, 0xAA + 2 * i) == item)
			return 1;
	return 0;
}

static unsigned char *participant_of(unsigned char *f, int **st)  /* asm EE_PIDX */
{
	unsigned char *arr = PARTICIPANTS(), *p;
	if (!arr)
		return 0;
	p = P32(arr, 0);
	if (p && P32(p, 0) == f) {
		*st = g_ee_state[0];
		return p;
	}
	p = P32(arr, 4);
	if (p && P32(p, 0) == f) {
		*st = g_ee_state[1];
		return p;
	}
	return 0;
}

static void ex_add(unsigned char *p, int n)                       /* asm EE_GIVE: event 0x16 = EX gauge + n */
{
	int v = n;
	G_EVENT(p, 0x16, &v);
}

/* gain of the first EFFECT row whose item the fighter's owner owns and has in the live loadout, else 0 */
static int fx_gain(unsigned char *f, int slot, unsigned int effect)
{
	unsigned int i;
	for (i = 0; i < g_fx_count; i++)
		if (g_fx[i].effect == effect && g_fx[i].owner == (unsigned int)slot + REG_FIRST && loadout_has(f, g_fx[i].item))
			return g_fx[i].ivalue;
	return 0;
}

/* S5 (FUN_08ae6d2c event 0x10 "hit gave Bravery"): part = attacker's participant, bs = caller's s1 (battle state) */
void beh_ee_hit(unsigned char *part, int ev, int *dmg, unsigned char *bs)
{
	unsigned char *f = P32(part, 0), *p;
	int o, gain, *st = 0, now, used, room;
	(void)ev;
	if (!f || P32(bs, 0x10) != f)                   /* his own hit (no assist hits) */
		return;
	o = slot_in(f, g_eehit_owners);
	if (o < 0 || *dmg <= 0)
		return;
	if (!g_ee[o].in_ex && G_IS_EX(f))
		return;
	gain = fx_gain(f, o, FX_EX_HIT_GAIN);           /* Kingdom Key equipped */
	if (!gain)
		return;
	p = participant_of(f, &st);
	if (!p)
		return;
	now = S32(f, 0x324);
	used = st[0];
	if (!((unsigned int)(now - st[1]) < (unsigned int)g_ee[o].gap + 1))
		used = 0;                               /* a new combo */
	st[1] = now;
	room = g_ee[o].cap - used;
	st[0] = used;
	if (room <= 0)
		return;
	if (room < gain)
		gain = room;
	st[0] = used + gain;
	ex_add(p, gain);
}

/* TRI_HPROW: incoming kind-2 Bravery row of an HP attack -> the id of the next HP row in the attacker's own atkp
 * table (*(attacker+0x49c): +4 count, rows of 0x44 B from +8; at most 24 rows), else id */
int beh_hprow(unsigned char *hit, int id)
{
	unsigned char *r = P32(hit, 0x34), *a, *tab, *rows, *end;
	int n;
	if (!r || U8(r, 4) != 2 || (U8(r, 8) & 2))
		return id;
	a = P32(hit, 0x18);
	if (!a)
		return id;
	tab = P32(a, 0x49C);
	if (!tab)
		return id;
	rows = tab + 8;
	if (r < rows)
		return id;
	end = rows + S32(tab, 4) * 0x44;
	for (n = 24; n; n--) {
		r += 0x44;
		if (!(r < end))
			return id;
		if ((U8(r, 8) & 2) && U8(r, 4) == 2)
			return S32(r, 0);
	}
	return id;
}

/* EE_GUARD (C2: every guarded melee clash; b = guarder, a = attacker, hit = A's hit = C2's fp) */
void beh_ee_guard(unsigned char *b, unsigned char *a, unsigned char *hit)
{
	unsigned char *p, *row;
	int o, *st = 0, gain;
	o = slot_in(b, g_eeguard_owners);
	if (o < 0)
		return;
	p = participant_of(b, &st);
	if (!p)
		return;
	if ((g_reflect_owners >> o & 1) && G_IS_EX(b)) {
		int hp = 0;
		row = P32(hit, 0x34);
		if (U8(row, 4) == 3)
			hp = 1;                                 /* kind-3 HP magic */
		else if (U8(row, 4) == 2)
			hp = (U8(row, 8) & 2) || beh_hprow(hit, -1) != -1;
		if (hp) {                                       /* innate HP Reflect in EX: refill once per attack */
			unsigned int m = U16(a, 0x180);
			int tm = S32(a, 0x1A8), fr = S32(b, 0x324);
			int dup = U32(&st[2], 0) == (unsigned int)(unsigned long)a && (unsigned int)st[3] == m &&
				  !(tm < st[4]) && (unsigned int)(fr - st[5]) < (unsigned int)g_ee[o].dup;
			st[2] = (int)(unsigned long)a;
			st[3] = (int)m;
			st[4] = tm;
			st[5] = fr;
			if (!dup) {
				ex_add(p, g_ee[o].hpref);
				return;
			}
		}
	}
	gain = fx_gain(b, o, FX_EX_GUARD_GAIN);         /* Protect Belt: per blocked hit */
	if (gain)
		ex_add(p, gain);
}

/* EE_PROJ (C7: projectile deflect): b = guarder, a = the projectile's current owner, hit = projectile +0x100 */
void beh_ee_proj(unsigned char *b, unsigned char *a, unsigned char *hit)
{
	if (b != a)
		beh_ee_guard(b, a, hit);
}

/* ---- EX Reflect guard (feature REFLECT_GUARD), P2.4 step 2: R4's battle cave in C ---- */
static int battle_resident(void)
{
	unsigned int n = OVL_HDR_FILESZ();
	return OVL_HDR_VADDR() == 0x089DD4C0u && n >= BATTLE_FILESZ_LO && n <= BATTLE_FILESZ_HI;
}

/* asm IS_SORA_EX: the fighter's owner has a REFLECT_GUARD row and the native EX predicate says EX Mode */
static int is_reflect_ex(unsigned char *f)
{
	return slot_in(f, g_reflect_owners) >= 0 && G_IS_EX(f) != 0;
}

/* S8 C1 (clash resolver, defender hit kind 4 = guard): 1 = the defender's guard becomes kind 12 (unbreakable) */
int beh_c1(unsigned char *def)
{
	if (!battle_resident())
		return 0;
	return is_reflect_ex(def);
}

/* S9 C2 (clash resolver, before FUN_0884a53c applies the defender's outcome): a guarded melee hit of a main fighter
 * (outcome 3, incoming hit class +0x2c == 1, touched hit = GUARD kind 4, owner == atkp source, attacker +0x542 == 0,
 * defender's first clash this frame) -> EE_GUARD; then, Reflect owner in EX Mode: the attacker's move (its HP row for
 * the Bravery part of an HP attack, TRI_HPROW) comes back as a fresh direct hit, id | 0x4000 = the C4 mark. */
void beh_c2(unsigned char *b, unsigned char *ahit, unsigned char *bhit, int outcome)
{
	unsigned char *row, *a;
	int id;
	if (outcome != 3 || (short)U16(ahit, 0x2C) != 1)
		return;
	row = P32(bhit, 0x34);
	if (!row || U8(row, 4) != 4)
		return;
	a = P32(ahit, 0x18);
	if (!a || a != P32(ahit, 0x20) || !b || U8(a, 0x542) || (U32(b, 0x384) & 0x20))
		return;
	if (!battle_resident())
		return;
	beh_ee_guard(b, a, ahit);
	if (!is_reflect_ex(b))
		return;
	G_HIT_DIR(b, P32(ahit, 0x18), g_c2_dir);
	id = beh_hprow(ahit, (short)U16(ahit, 0x24)) | 0x4000;
	G_DIRECT_HIT(b, id, P32(ahit, 0x18), g_c2_dir, 1);
}

/* S10 C3 (projectile vs hit outcome): the touched hit's fighter (projectile +0x100 -> +0x1c) is a Reflect owner in EX
 * and the touched hit is his guard (kind 4 or 12) -> 7 (C7 = aimed deflect); -1 = the vanilla table (FUN_08adb330) */
int beh_c3(unsigned char *proj, int kind)
{
	unsigned char *hit = P32(proj, 0x100);
	if (!hit || !is_reflect_ex(P32(hit, 0x1C)))
		return -1;
	return kind == 4 || kind == 12 ? 7 : -1;
}

/* S12 C7 (FUN_08adaa68 case 7): EE_PROJ, then the game's deflect FUN_08ada2f8 aimed at the caster (dir = normalize(
 * caster pos - guarder pos), w = 0, spark 1), every projectile (no "magi row +2" reflectable check = PROJ_ALL).
 * 1 = deflected (wrapper: v0 = 1, FUN_08adaa68's epilogue), 0 = no caster (vanilla: return 3) */
int beh_c7(unsigned char *proj, unsigned char *g)
{
	unsigned char *caster = P32(proj, 0x68);
	if (!caster)
		return 0;
	beh_ee_proj(g, caster, P32(proj, 0x100));
	caster = P32(proj, 0x68);
	if (!caster)
		return 0;
	G_VSUB(g_c7_dir, caster + 0x80, g + 0x80);
	G_VNORM(g_c7_dir, g_c7_dir);
	g_c7_dir[3] = 0;
	G_DEFLECT(proj, g, g_c7_dir, 0, 1, 0, 0);
	return 1;
}

/* S6 HELM (EX gauge drain, only called for owners in g_helm_owners): the EX_DRAIN factor (float bits) of the first
 * item_fx row of the fighter's owner whose item is in his live loadout, else 0 (wrapper: f13 = factor, f12 *= f13).
 * No game call: per frame of every Reflect/Crown owner in EX Mode. */
unsigned int beh_helm(unsigned char *f)
{
	unsigned int i;
	int o = slot_in(f, g_helm_owners);
	if (o < 0)
		return 0;
	for (i = 0; i < g_fx_count; i++)
		if (g_fx[i].effect == FX_EX_DRAIN && g_fx[i].owner == (unsigned int)o + REG_FIRST && g_fx[i].fbits &&
		    loadout_has(f, g_fx[i].item))
			return g_fx[i].fbits;
	return 0;
}

/* ---- Save the King (feature ITEM_EFFECTS, item_fx REFLECT_POWER), P2.4 step 3: R4's EXITEMS SHIELD in C ---- */
/* S20 SHIELD (EBOOT 0x088079AC, end of FUN_08807860 = every hit the game builds; hit = a0 = its s0): a REFLECTED hit
 * (source +0x18 and owner +0x20 both set and different, e.g. C2's hit sent back) whose source has a REFLECT_POWER item
 * of his owner in the live loadout gets power +0x2a = (s16 power * q7) >> 7 (arithmetic), stored as 16 bits: R4's
 * `lh t5 / li t6,192 / mult / mflo / sra 7 / sh` bit for bit (q7 = round(1.5 * 128) = 192; the product of an s16 and
 * q7 <= 384 never overflows 32 bits). R4 had no owner test (EE_HAS(source, 680) for anybody); the module asks the
 * registry (only the item's owner, 680 = owner 33's), like HELM. No game call. */
void beh_shield(unsigned char *hit)
{
	unsigned char *src = P32(hit, 0x18), *own = P32(hit, 0x20);
	unsigned int i;
	int o;
	if (src == own || !own || !src)
		return;
	o = slot_in(src, g_shield_owners);
	if (o < 0)
		return;
	for (i = 0; i < g_fx_count; i++)
		if (g_fx[i].effect == FX_REFLECT_POWER && g_fx[i].owner == (unsigned int)o + REG_FIRST && g_fx[i].q7 &&
		    loadout_has(src, g_fx[i].item)) {
			int p = (int)(short)U16(hit, 0x2A) * g_fx[i].q7;
			U16(hit, 0x2A) = (unsigned short)(p >> 7);
			return;
		}
}

/* ---- item ownership + menus (features ITEM_OWNER / ITEM_SCALING, aux EXPAGE / SCALE), P2.4 step 4: R4's EXITEMS
 * ENSURE / NEWGAME_GIVE / ELIG_MASK / ROWMASK / MENU_FIX / PICID / PANEL_LIT and the dead jump table's STASH / SCALE in
 * C (tools/scripts/spot33_exitems.py). "Is this a package item, and whose?" = the item_owner byte of EXTRA.REG (only
 * rows with the ITEM_OWNER feature count), never an owner number; the start-owned bit (bit 7 of that byte) replaces
 * R4's fixed 678..681 list, the aux SCALE record replaces R4's TAB, the aux EXPAGE record R4's 15434 / 15435. ---- */
#define ITEM_CEIL         683u          /* item loader + save-inventory ceiling (ids 0..682, owner_tables item_rows) */
#define SAVE_INV_OFF      0xF6E0u       /* the real save inventory = *(0x089D712C) + 0xF6E0 */
#define INV_COUNT         0x15F4u       /* inventory: u32 count at +0x15F4, entries of 4 B (s16 id, u8 count, u8 flags) */
#define INV_OWNED_ONE     0x0B01u       /* count 1, flags 0x0B (1 | 2 seen | 8 owned) */
#define EXPAGE_FACE_BASE  15395u        /* EX Mode scene picture bases (menu overlay 0x08B23F22, vanilla): face, name */
#define EXPAGE_NAME_BASE  15363u
#define SCALE_MAX         16u
/* menu overlay = vaddr 0x089DD4C0 and p_filesz 0x17BD98 (clean = R4; battle 0x185AB0, extra 0x5EF8): accept the
 * clean size up to 512 bytes more, like the battle guard */
#define MENU_FILESZ_LO    0x17BD98u
#define MENU_FILESZ_HI    0x17BF98u

unsigned int g_item_lo, g_item_n;               /* item_owner section range of the live registry */
unsigned char g_item_own[ITEM_MAX];             /* owner of item g_item_lo + k when its row has ITEM_OWNER, else 0 */
unsigned char g_item_start[ITEM_MAX];           /* 1 = start-owned (bit 7) and g_item_own[k] != 0 */
unsigned short g_start_ids[ITEM_MAX];           /* start-owned item ids, ascending */
unsigned int g_start_n, g_ens_max, g_ens_lim;   /* count, largest id, ITEM_CEIL - count (R4: 683 - 4 = 679) */
unsigned int g_itemown_owners, g_start_owners, g_expage_owners, g_scale_owners;   /* bit (owner - 33) */
struct expage_cfg { unsigned short face, name; };
struct expage_cfg g_expage[REG_MAX_SLOTS];
struct scale_row { unsigned short item; unsigned char slot, owner; unsigned short pts[5]; };
struct scale_row g_scale[SCALE_MAX];            /* owner 0 = entry not usable (no ITEM_SCALING / not the owner's item) */
unsigned int g_scale_n;
unsigned int g_scale_rec;                       /* STASH (wrap_stash, asm): the record argument a3 of FUN_088be63c */

static unsigned int item_owner_of(unsigned int id)     /* id as the game loaded it (sign-extended s16 or a word) */
{
	unsigned int k = id - g_item_lo;
	return k < g_item_n ? g_item_own[k] : 0;
}

static int menu_resident(void)
{
	unsigned int n = OVL_HDR_FILESZ();
	return OVL_HDR_VADDR() == 0x089DD4C0u && n >= MENU_FILESZ_LO && n <= MENU_FILESZ_HI;
}

/* S13 ENSURE (entry of FUN_088b8fd0 = every inventory lookup; wrap_ensure's asm fast path already skipped the
 * inventories with nothing to add): for the real save inventory only, if its sorted list (count 1..ITEM_CEIL - n)
 * ends below a start-owned item, append every start-owned item above the last id with count 1 + flags 0x0B (an old
 * save made before the package owns them once; later saves contain them). R4: ids max(last, 677) + 1 .. 681 = the
 * same for its contiguous 678..681. The count is written back every time (as R4). No game call. */
void beh_item_ensure(unsigned char *inv)
{
	unsigned char *save = P32(GMEM(0x089D712C), 0);
	unsigned int n, i;
	int last;
	if (PTR32(save) + SAVE_INV_OFF != PTR32(inv))
		return;
	n = U32(inv, INV_COUNT);
	if (n - 1u >= g_ens_lim)
		return;
	last = (short)U16(inv, 4 * n - 4);
	if (last < 0)
		return;
	for (i = 0; i < g_start_n; i++) {
		if ((int)g_start_ids[i] <= last)
			continue;
		U16(inv, 4 * n) = g_start_ids[i];
		U16(inv, 4 * n + 2) = INV_OWNED_ONE;
		n++;
	}
	U32(inv, INV_COUNT) = n;
}

/* S14 NEWGAME (end of the new-game inventory init FUN_088b8634): the fresh inventory lists every item (count 0);
 * start-owned items -> count 1 + flags 0x0B. Walks from the end (where the package items are) and stops after every
 * start-owned item was seen; R4 looked at the last 4 entries only (= the same for any sorted inventory). */
void beh_item_newgame(unsigned char *inv)
{
	int i = S32(inv, INV_COUNT);
	unsigned int found = 0;
	while (i > 0 && found < g_start_n) {
		unsigned int k;
		i--;
		k = (unsigned int)(int)(short)U16(inv, 4 * i) - g_item_lo;
		if (k < g_item_n && g_item_start[k]) {
			U16(inv, 4 * i + 2) = INV_OWNED_ONE;
			found++;
		}
	}
}

/* S15 ELIG (FUN_088c1ae8 "may character ch keep / equip this item", after FUN_088c1998 returned v): a package item ->
 * every bit for its owner, none for anybody else (the owner shares a vanilla equip bit: Sora = WoL's bit 0) */
unsigned int beh_item_elig(unsigned int v, unsigned char *item, unsigned int ch)
{
	unsigned char *row;
	unsigned int o;
	if (!item || !(row = P32(item, 0)))
		return v;
	o = item_owner_of((unsigned int)(int)(short)U16(row, 0));
	if (!o)
		return v;
	return ch == o ? 0xFFFFFFFFu : 0u;
}

/* S16 ROWMASK (FUN_088c1234 item list search, the word at row +0x18 = the row's equip mask; wrap_rowmask only calls this
 * for ids inside the item_owner range): same rule with character ch = the caller's s2 */
unsigned int beh_item_rowmask(unsigned char *row, unsigned int ch)
{
	unsigned int o = item_owner_of((unsigned int)(int)(short)U16(row, 0));
	if (!o)
		return U32(row, 0x18);
	return ch == o ? 0xFFFFFFFFu : 0;
}

/* S17 MENU_FIX (menu overlay, after FUN_08af8e14 = the effective item mask v): same rule with the character word
 * **(ctx + 0x140); no character -> 0. Menu sites only: when the menu overlay is not resident (cannot happen at these
 * sites) the vanilla mask stays and g_extra.menu_guard counts it. */
unsigned int beh_item_menufix(unsigned int v, unsigned char *ctx, unsigned char *item)
{
	unsigned char *row, *c;
	unsigned int o;
	if (!item || !(row = P32(item, 0)))
		return v;
	o = item_owner_of((unsigned int)(int)(short)U16(row, 0));
	if (!o)
		return v;
	if (!menu_resident()) {
		g_extra.menu_guard++;
		return v;
	}
	c = P32(ctx, 0x140);
	if (!c)
		return 0;
	return U32(c, 0) == o ? 0xFFFFFFFFu : 0;
}

/* S18 / S19 PICID (EBOOT FUN_088d5638, Customization + EX Mode page header; only called for owners with an aux EXPAGE
 * record): picture id for base + owner - 1, except the EX scene's face / name bases -> the owner's own pictures */
unsigned int beh_picid(unsigned int base, unsigned int owner)
{
	unsigned int o = owner - REG_FIRST;
	if (o < g_reg_slots && (g_expage_owners >> o & 1)) {
		if (base == EXPAGE_FACE_BASE && g_expage[o].face)
			return g_expage[o].face;
		if (base == EXPAGE_NAME_BASE && g_expage[o].name)
			return g_expage[o].name;
	}
	return base + owner - 1u;
}

/* S24 PANEL_LIT (menu FUN_08aff218, the square-button "Can be equipped by" panel shared by Customization / Shop /
 * Artifacts): vanilla lit test = bit & mask; a package item lights only the portrait whose sprite cell (s4) is its
 * owner's row panel_sprite (+0x0A; Sora 32). (Its owner shares WoL's bit 0, so no mask can light him alone.) */
unsigned int beh_panel_lit(unsigned int bit, unsigned int mask, unsigned char *panel, unsigned int sprite)
{
	unsigned int o = item_owner_of(U32(panel, 0));
	if (!o)
		return mask & bit;
	if (!menu_resident()) {
		g_extra.menu_guard++;
		return mask & bit;
	}
	return sprite == U16(g_reg_dense + (o - REG_FIRST) * REG_ROW, 0x0A) ? 1u : 0u;
}

/* S22 SCALE (FUN_088be63c's call of FUN_088bdb2c(.., row + 0x1c, ..); r1c = row + 0x1c, only called for ids inside the
 * item_owner range): a level-scaled item's stat u16 at r1c + 0x20 + 2 * slot = piecewise linear in the stashed
 * record's level (byte +1): d = level - 1, v = pts[d >> 5] + ((pts[(d >> 5) + 1] - pts[d >> 5]) * (d & 31) >> 5)
 * (arithmetic shift), R4's SCALE bit for bit for levels 1..128 (the game's are 1..100). Deliberate differences: no
 * stashed record -> nothing; level 0 or > 128 (R4 read outside its table) -> clamped to 1 / 128. No game call. */
void beh_item_scale(unsigned char *r1c)
{
	unsigned int id = (unsigned int)(int)(short)U16(r1c, -0x1C), i, d, k;
	unsigned char *rec = (unsigned char *)(unsigned long)g_scale_rec;
	const struct scale_row *e = 0;
	int v0, v1;
	for (i = 0; i < g_scale_n; i++)
		if (g_scale[i].owner && g_scale[i].item == id) {
			e = &g_scale[i];
			break;
		}
	if (!e || !rec)
		return;
	d = (unsigned int)U8(rec, 1) - 1u;
	if (d > 127u)
		d = U8(rec, 1) ? 127u : 0u;
	k = d >> 5;
	v0 = e->pts[k];
	v1 = e->pts[k + 1];
	U16(r1c, 0x20 + 2 * e->slot) = (unsigned short)(v0 + (((v1 - v0) * (int)(d & 31u)) >> 5));
}
