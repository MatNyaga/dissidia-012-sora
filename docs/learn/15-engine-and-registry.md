# Chapter 15 — The engine and the registry

**The big idea:** release 1.0 knows Sora because about 86 places in the game say, in effect, "if
the owner is 33, do Sora's thing". Phase 2 asks each of those places a different question:
"what does **this owner's row** say?" The rows live in data the installer writes, and the special
code lives in our own module. After that, a new fighter is data (a package and one registry
row), not new code. This chapter explains how, step by step, with one worked example.

Everything here is **[PROVEN]** in PPSSPP against the frozen reference disc, unless a tag says otherwise
(state of 2026-10-22, the end of Phase 2). **[BUILT, NOT DEFAULT]** = built and tested, but not yet the
version the tools use by default; **[OPEN]** = not done yet. The short version of
this chapter is [modding/OVERVIEW.md](../modding/OVERVIEW.md); the full spec is
[ENGINE.md](../ENGINE.md).

---

## 15.1 Words you need first

- **Owner:** the game's fighter number. Vanilla playable fighters are 1-32, Sora is 33, and 34
  (Cosmos's number) is the one more free number. (Chapter 2)
- **Engine:** the one-time set of changes that makes the game ask "what does this owner's row
  say?" instead of "is this owner 33?".
- **Registry:** the file `EXTRA.REG` with one row per package fighter. A **registry row** is 64
  bytes: owner, name index, record slot, pictures, **feature bits** (switches such as "EX run" or
  "Reflect guard") and parameters (numbers such as the EX run multiplier).
- **Registry source:** the JSON file a row is built from, e.g. `tools/dlc/registry/sora.json`.
- **Module:** `EXTRA.PRX`, our own C code that the game loads at boot. (Chapter 7 §7.9)
- **Stub:** a fixed 4-instruction jump in the game's main program. It jumps into the module, or
  into a copy of the original instructions (the **fallback**).
- **Oracle:** the frozen reference disc every Phase 2 disc is compared with (release 1.0 plus
  the 1.0.1 fix).

---

## 15.2 Counting the "owner 33" places

Before changing anything, every Sora-specific place was listed **from the bytes**, not from the
names of the scripts that made them (P2.0). `tools/pkg/owner_scan.py` decodes every changed code
word and lists instructions whose constant is an owner number (33 = `0x21`) or a Sora-only
number (his item ids, sound bank, motion ids).

Result: **86 places**. Some surprises: one feature thought to exist (an EX Burst sound skip)
was never built, and one table was listed twice under two names. Lesson: **an inventory comes
from the bytes.** [PROVEN]

Each place got one of three treatments (15.3-15.5).

---

## 15.3 Way 1: tables the installer fills in (no code at run time)

Most places were "a table indexed by owner" in disguise. Example: the menu needs a picture
number for each fighter. Vanilla had a table for owners 0-32; release 1.0 added code that said
"if owner is 33, use picture 245".

Phase 2 builds a new, longer table in a dead part of the main program (the **OXT** block,
"owner-extension tables", at EBOOT `0x089A8B94`). The installer writes it:

| owner | value comes from |
|---|---|
| 0-32 | copied from the clean game's own table |
| 33 (Sora) | his registry source: `pic_slot` = 245 |
| 34 (a second fighter) | its registry source |

The menu code now reads the new table, so the "if owner is 33" code is gone. This costs exactly
what vanilla costs, the installer can check every value offline, and it works even if the module
fails to load. The same idea covers the grid rows (the **GRD1** block), the save-record data
(**SRC1**), the name keys (**KEY_POOL**), and about 20 lists and limits that already existed
in the game (unlock rows, Opponent Info names, title-call tables). One generator,
`tools/pkg/rowgen.py`, computes all of them for a roster; with only Sora installed it
reproduces the release bytes exactly. [PROVEN] (P2.3, P2.5, P2.7)

---

## 15.4 Way 2: asking the registry (REG_ROW)

A few places need a fighter's row at the moment something happens, for example the Labyrinth
music fallback ("this opponent has no own music → play the stage's"). They call a small EBOOT
helper, **REG_ROW**: "give me owner N's row, or 0". The rows come from `EXTRA.REG`, which the
module loads at boot.

Order matters. The module first copies the rows into memory, then publishes the pointer, and
only then the row **count**. Code that reads the count therefore never sees half-written rows.
If `EXTRA.REG` is missing or broken, the count stays 0 and every caller gets "no row": vanilla
behaviour. [PROVEN]

Building and checking the file:

```
python3 -I tools/dlc/registry.py validate tools/dlc/registry/sora.json
python3 -I tools/dlc/registry.py build tools/dlc/registry/sora.json -o OUT.EXTRA.REG
python3 -I tools/dlc/registry.py decode OUT.EXTRA.REG
```

---

## 15.5 Way 3: behaviour stubs (code in the module)

Some places really are behaviour: Sora's EX run speed, the Trinity Limit, the Reflect guard,
his item effects and item menus. That code moved from hand-written MIPS in caves to C in the
module (P2.4). The game reaches it through a **stub table** whose header, **XSTB**, sits at EBOOT
`0x089A8B24`.

**Worked example: EX run speed.**

1. In release 1.0, the battle code that stores a fighter's run speed (battle overlay
   `0x08B2D380`) jumped into a small cave: "if owner 33 and in EX Mode and running, multiply the
   speed".
2. In Phase 2 that store calls a **stub** instead. A stub is 4 instructions:
   `lui at / lw at,FN_PTR / jr at / nop` — load a pointer, jump to it.
3. On the disc, the pointer points at the **fallback**: a copy of the original game
   instructions. With no module, the game runs exactly as vanilla.
4. At boot the module checks the stub table (right header, pointer inside the fallback area),
   keeps the old pointer, and writes the address of its own function. It writes **data**, never
   instructions, so the emulator's cached translated code never goes stale.
5. The module's function looks up the fighter's registry row: if the row has the EX-run feature
   bit and the fighter is running in EX Mode, it multiplies the speed by the row's
   `ex_run_mult` (Sora: 1.4). Every other fighter goes straight on.

The first try ran Sora at ×1.3984 instead of ×1.40. The multiplier had been copied from only the
upper half of a two-instruction float constant. The byte comparison could not see that, because
the number had moved from code into data. Lesson: **every converted behaviour needs a measured
run next to the oracle**, with identical steps (A/B), and registry numbers are decoded from the
whole instruction pair. [PROVEN] (P2.4 step 0)

A stub list has a hash (`abi_hash`, today `0x2F2EAE84`), so a module refuses a disc built for a
different list. [PROVEN]

---

## 15.6 What runs every frame must stay cheap

Some stubs run every frame for every fighter (EX run, the EX Mode helper), and some menu hooks
run thousands of times while a list is built. Opening the Shop's Buy list calls one item hook
about 29,600 times in **one** frame. Rules:
- the owner test runs in a few asm instructions before any C code;
- no loops over packages, no file access, no system calls in a hook;
- measure the busiest frame of each action against the oracle (`tools/qa/runtime/p24/menu_cost.py`),
  not only still screens. [PROVEN] (P2.4 step 4)

---

## 15.7 Saves: one slot rule for every fighter

A package fighter's saved record lives in the bytes of one friend-card slot: **slot = 57 −
owner** (Sora 24, owner 34 23, as 0-based indexes). Never "the n-th installed package": then
removing a package would hand its record to the next one. The installer writes the friend-card
limit (the lowest used slot) and one catch-up marker per fighter into the **SRC1** block. Old
saves are moved once, for all package slots together, with the game's own "receive a friend
card" function, so no card is lost. [PROVEN] (P2.5)

---

## 15.8 Packages and the installer — [PROVEN] (P2.8, 2026-10-22)

With 15.3-15.7 in place, Sora needs no code of his own. P2.8 turned that into packages (a
**package** is a folder with everything one fighter, or the engine, adds to the clean game):

- The **engine package** (`packages/engine`; in P2.8 it was version 2.5.0) holds the module, the module loader
  patch (53 code words), the menu speed fix (menus at 333 MHz, 5 words) and 832 more engine code
  words: 890 words in all. Their "before" value is the clean game's, so the engine installs on a
  clean disc. [PROVEN: the engine-only disc boots, shows the normal character grid and runs a
  Lightning vs Lightning battle in PPSSPP]
- Sora is now **format 1.1** (`packages/sora-C`): his `registry.json`, his files, and his edits
  to shared tables stored by identity (owner, text entry, model id, picture id), never by final
  row position. That is what lets a second package edit the same tables. It carries **no game-code
  patches** at all. [PROVEN: converted from the 1.0 package; each of the 70 game files its rows
  touch comes out byte-identical from the 1.0 rows and from the 1.1 rows]
- The installer's **layout C** builds a disc from the clean ISO + the engine + any fighters, and
  writes the tables of 15.3 for the whole roster:
  `python3 -I tools/pkg/install.py dumps/ULUS10566.iso OUT.iso packages/engine packages/sora-C --layout C`.
  [PROVEN: the engine + Sora disc gives the game the same bytes as the P2.7 test disc (0 code
  words differ); in PPSSPP the file index, the registry and the stubs are live together for the
  first time, and EX run, Reflect, the full Trinity Limit and the menus work; a second build has
  the same sha256]
- Since 2026-10-23 the default engine package is **2.7.0** (the bigger menu picture pool; 2.6.0
  added the roster id, 15.9). Older versions stay as frozen folders (`packages/engine-2.5.0`,
  `-2.5.1`, `-2.6.0`), so every older test disc can be rebuilt byte for byte.

Steps and limits for a new fighter: [modding/MAKE-A-FIGHTER.md](../modding/MAKE-A-FIGHTER.md).

---

## 15.9 A second fighter, and two safety checks — [PROVEN] (P2.9, 2026-10-22)

The proof that the engine is generic is a **test fighter**: a copy of Cloud named "Test Fighter",
on owner 34, with the file key `tst034` (`packages/testfighter`). It is never released. The package
holds none of Cloud's bytes: it names where they sit on the player's own clean disc
(`"produce": "clean_copy"` for files, `raw_from` for table rows), and the installer copies them at
install time, checked by sha256. Made by:

```
python3 -I tools/pkg/make_testfighter.py --dry          # what it would write (packages/testfighter)
python3 -I tools/pkg/install.py dumps/ULUS10566.iso OUT.iso packages/engine packages/sora-C packages/testfighter --layout C
```

On that disc the test fighter is in the 34th grid cell, can be picked, fights, saves and reloads,
and Sora is unchanged. Two checks keep a half-installed fighter from ever showing:

- **Visibility gate** (engine 2.5.1): the two game functions that build "who can be picked" lists
  show an owner of 33 or more only when the registry has a row for exactly that owner. No module or
  no registry → the plain vanilla lists.
- **Roster id** (engine 2.6.0): `EXTRA.REG` and `EXTRA.IDX` are always written together. Both now
  carry a **roster id** (a 4-byte fingerprint of exactly which packages, in which versions, were
  installed: EXTRA.REG +0x40, EXTRA.IDX +0x20). If somebody copies one file from another disc, the
  ids differ, the engine switches the fighter list off, and the game runs as the plain game: no
  crash, no hang. Files from older discs (no id) are still accepted for one release (Mat's choice).

---

## 15.10 Numbers for every fighter: the allocator — [PROVEN] (P2.6, 2026-10-22)

Each fighter needs its own numbers: save flags (bought / seen / viewed), model-table ids, a save
slot, sound banks, an effect id, name and picture slots. Two fighters with the same number, or a
fighter using a number the game itself uses, break things in ways that are hard to see. (Sora's
first music flags were switched on by the game's own level-up code.)

`tools/pkg/allocate.py` hands the numbers out from **fixed rules per owner**, so they never move
when other fighters are added or removed. Example rules: save flags = a block of 8 starting at
`3200 + 8 × (owner − 34)` (the pool 3200-3295 holds 12 fighters, owners 34-45); save slot =
`57 − owner`; sound banks = `210000 + 1000 × (owner − 24)`. It never gives out a flag that the
game reads or writes (the list from the code scan), or one that is switched on in a 100 % save.
Sora keeps his release-1.0 numbers.

```
python3 -I tools/pkg/allocate.py reproduce                       # Sora's and the test fighter's numbers come back exactly
python3 -I tools/pkg/allocate.py check packages/engine packages/sora-C packages/testfighter
python3 -I tools/pkg/allocate.py plan --owner 35 --assist        # a clash-free set for a third fighter
python3 -I tools/pkg/allocate.py selftest                        # planted mistakes and broken copies of the tool
```

For owner 35 the plan is clash-free but prints **blockers**: tables that end at owner 34. Those are
room problems, not number problems, and they are Phase 3.

---

## 15.11 Tables several fighters share — [PROVEN] (P2.15, 2026-10-22)

Some game tables hold one entry per fighter in one shared block: the CPU AI table ("brai seco"),
the assist table (`assist.bin`) and the PP Catalog item list. Until P2.15 a package could only say
"write these bytes at this offset" there (codec `bytes.v1`), so only one package could edit each.
Three new **identity codecs** store each entry by what it is, and the installer works out the
positions, counts and start indexes from all packages together:

| codec | table | an entry is named by |
|---|---|---|
| `seco.v1` | CPU AI | the owner (its AI row), or the id of a brain set |
| `assist.v1` | assists | the owner |
| `catalog.v1` | PP Catalog | the item's purchase flag (unique in the whole catalog) |

Sora's package keeps its old `bytes.v1` rows; they apply first, and the other packages' identity
rows go on top ("layering"). Proven: Sora's rows rewritten in the new codecs give exactly the same
bytes. A second test fighter, `packages/testfighter-2`, adds Cloud's CPU AI, an assist and a PP
Catalog item:

```
python3 -I tools/pkg/make_testfighter.py --shared --dry     # packages/testfighter-2
python3 -I tools/pkg/p215_shared.py prove                    # Sora re-expressed = his bytes; both package orders = same
python3 -I tools/pkg/p215_shared.py selftest
```

In the emulator: buying its PP Catalog item sets exactly its flag 3200; the assist picker lists it;
the CPU test fighter fights (without its AI row it stood still); its assist attacks. One more
finding: in battle an assist is called with **L + ○** (Bravery attack) or **L + □** (HP attack).
R + ○ is the summon command; older tests that pressed R + ○ never saw an assist.

The assist picker shows only owners from a fixed menu list with room for exactly one more owner
(34). The installer adds the owner when the registry says `install.assist_picker: "append"`.
[OPEN] for owner 35 and up (Phase 3). Still one package per table: the text tables for ability
names, item names, music names and battle subtitles, and the manual / command-list pages.

---

## 15.12 More menu pictures: the picture pool — [BUILT, NOT DEFAULT] (P2.14, 2026-10-22)

The menus keep every loaded picture in a **picture object** taken from one ring of 270. The game
builds that ring once at boot. With Sora, Quick Battle uses 268, so a fighter with its own menu
pictures ran out and crashed the game (P2.9 found it; that is why the test fighter shows Cloud's
pictures).

Engine **2.7.0** adds 256 more objects: the module allocates them at boot, and 16 changed words in
the game's set-up function link them into the ring, giving **526**. Nothing that takes or gives
back pictures changes; without the module the ring is the vanilla 270. A test fighter with its own
Quick Battle pictures crashed on engine 2.6.0 and works on 2.7.0; every menu scene with fighter
pictures opens, and opening Quick Battle costs +0.9 %.

```
python3 -I tools/pkg/install.py dumps/ULUS10566.iso OUT.iso packages/engine-2.7.0 packages/sora-C --layout C
python3 -I tools/pkg/engine/test/run_p214_test.py            # host test with the game's real menu code (reads its words from your clean disc)
```

Engine 2.7.0 lives in `packages/engine-2.7.0`; making it the default `packages/engine` is Mat's
call. The next limit is the size of each scene's picture **file** buffer (Quick Battle: room for
about 5-6 more fighters' pictures), planned for Phase 3.

---

## 15.13 Getting fighters to players: fighter packs — [BUILT, NOT RELEASED] (P2.11, 2026-10-22)

Release 1.0 is one patch for one result. With packages, the patch app shows a checklist,
**"Fighters to add"**, and builds the ticked mix from the player's own clean disc:

- `packs/engine.vcdiff` and one `packs/<fighter>.vcdiff` per fighter rebuild each pack's own data
  in memory (a pack's bytes are shipped once, however many mixes use it);
- one small `sets/<mix>.vcdiff` per offered mix turns "your disc + the ticked packs' data" into the
  finished file;
- before the new file gets its name, the app checks its sha256 **and** its roster id (15.9).

That is `release.json` **format 3**. The Sora-only pack release is 12.8 MB (release 1.0: 14.7 MB)
and gives exactly the bytes of `install.py` with the engine and Sora. The test fighter is refused
by the release maker (only a local test build, never shipped).

```
python3 -I tools/pkg/make_pack_release.py dumps/ULUS10566.iso OUT_DIR --engine packages/engine --pack packages/sora-C --version 1.1 --dry
sorapatch-cli OUT_DIR --list                                  # the packs and mixes in a release
sorapatch-cli OUT_DIR dumps/ULUS10566.iso --out-dir OUT --packs sora
```

(`sorapatch-cli` is the patch app's engine on the command line, `tools/installer/`.) Mat decided:
the next release is **1.1**, and it is not published yet.

---

## 15.14 How we know it still works

Every engine step was proven the same way:
1. **Static:** `tools/pkg/equiv.py` against the oracle: the game reads the same bytes, and the
   code differs only at the declared sites, with the exact word count.
2. **Host test:** the old asm runs in a small MIPS emulator next to the new C on the same fake
   game memory; every game call and its arguments must match.
3. **Runtime A/B:** the same scripted steps on the new disc and on the oracle, in PPSSPP's JIT and
   IR interpreter, with "module missing" and "registry missing" controls, and strict mode.
4. **Hardware:** the Vita. The full P2.4 disc "works just like before" there. The release 1.1
   engine disc (layout C) passed there too (2026-10-25: start, battles, EX Mode, Reflect, EX Burst, saves).

All of the static part is now one command per disc (`tools/qa/acceptance/run_static.py --profile …`),
and the emulator part is a printed plan (`runtime_plan.py`), followed end to end on the Sora + test
fighter disc on 2026-10-22: 30 PASS, 1 partial (the assist row, re-checked with L + ○), 0 FAIL.
[modding/TESTING.md](../modding/TESTING.md).

---

## 15.15 Lessons (the short list)

- An inventory comes from the bytes, not from names. (15.2)
- A table the installer writes beats code that asks at run time. (15.3)
- Publish data first, the count last; stubs last of all. (15.4)
- The module writes pointers, never instructions. (15.5)
- Module C calls game code only with a 16-byte aligned stack (Chapter 7 §7.9).
- Measure converted behaviour next to the oracle; byte checks cannot see a wrong number in data. (15.5)
- Every per-owner table needs a row for every package owner: PPSSPP hides the missing row, the
  Vita crashes.
- Store package edits by identity, never by final position. (15.8, 15.11)
- Numbers come from fixed per-owner rules, checked against the game's own code and a 100 % save. (15.10)
- Two files that belong together carry one fingerprint (the roster id). (15.9)
- Count the game's own pools (pictures, lists) before adding a fighter: one more picture than the
  pool holds is a crash. (15.12)
- Check the button before calling a feature broken (the assist is L + ○, not R + ○). (15.11)

The full list, with stories: [notes/dlc.md](../../notes/dlc.md) §F.

---

## 15.16 Where to look

- [ENGINE.md](../ENGINE.md): the stub table, the registry row, EXTRA.REG, every as-built step.
- [PACKAGE-FORMAT.md](../PACKAGE-FORMAT.md) §16: format 1.1.
- [PHASE2-START.md](../PHASE2-START.md) §6 (address map), §11 (traps).
- [PACKAGE-FORMAT.md](../PACKAGE-FORMAT.md) §16.2-§16.4: clean copies, the roster id, the shared-table codecs.
- [RELEASE-POLICY.md](../RELEASE-POLICY.md) §11: fighter-pack releases.
- `notes/phase2/`: P2.3 (lookups), P2.4 (behaviour), P2.5 (saves), P2.6 (allocator), P2.7 (capacity),
  P2.8 (packages), P2.9 / P2.9b (test fighter, roster id), P2.11 (delivery), P2.14 (picture pool),
  P2.15 (shared tables).
- Tools: `tools/dlc/registry.py`, `tools/pkg/rowgen.py`, `tools/pkg/allocate.py`, `tools/pkg/install.py`,
  `tools/pkg/make_pack_release.py`, `tools/pkg/engine/p24_stubs.py` (not public yet, see
  [REPRODUCIBILITY.md](../REPRODUCIBILITY.md#phase-2-tools)), `tools/pkg/engine/find_status.py`,
  `tools/pkg/owner_scan.py`.
- Status: [ROADMAP.md](../ROADMAP.md).

Back to [14 — DLC and adding more fighters](14-dlc-and-more-fighters.md) · [00 — Start here](00-START-HERE.md)
