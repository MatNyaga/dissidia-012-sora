# Phase 3 — more than 34 fighter cells (plan for Claude and Codex)

Written 2026-10-22 by Claude (Phase 3 planning helper), static only; the owners of each task update it.
**Status (2026-10-22): planned; P3.0 (open facts) and P3.1 (census) done, nothing built; Mat decided §8 M1-M9 (all as
recommended); the Phase 2 prerequisites (picture pool P2.14, shared-table codecs P2.15) are built.** Evidence:
[notes/phase3/P3-research.md](../notes/phase3/P3-research.md) (the "ends at 34" table with sources, the button / list /
picture-pack / save scans; §8 census, §9 the four P3.0 answers, §10 what they change). One-page status for readers:
[ROADMAP.md](ROADMAP.md). Background: [PHASE2-PLAN.md](PHASE2-PLAN.md) (same protocol), [PHASE2-START.md](PHASE2-START.md)
§6-§8 (space map, owner-34 capacity, save plan), [ENGINE.md](ENGINE.md), `notes/dlc-phase0.md` §P0.5 (grid study),
`notes/phase2/P2.5-P2.7-saves-capacity.md`, `P2.7-capacity.md`, `P2.6-allocator.md`, `P2.9-build.md` §3,
`tools/dlc/owner_tables.json`.

## In plain words (for Mat)
- Today the engine takes **two extra fighters**: Sora (owner 33) and one more (owner 34, the test fighter's number).
  The select grid has 34 cells per page and they are all used (31 vanilla + Sora + fighter #2 + "?").
- Phase 3 makes room for **fighter #3 and later**. The obvious part is a **second grid page** (L/R or moving the cursor
  off the edge). The less obvious part: about **25 small tables in the game end at fighter number 34**, the game's
  "who is unlocked" lists have room for 35 entries, the battle statistics in the save stop at 34, and the menu
  pictures have a size budget. Each is cheap alone; together they are most of the work.
- **The save keeps its size.** Owners 35+ get their record *and* their battle statistics inside the friend-card space
  their fighter pack already uses (one card per pack, as today). Release-1.0 saves keep working; adding packs replaces
  the oldest unlocked friend cards (never locked ones), as it does for fighter #2.
- **Fighter #2 does not need Phase 3.** The cheap static research (P3.0, P3.1) can start now; the building can wait
  until fighter #3 is planned. Estimate: **about 12-17 helper days** for the full plan (owners up to 45), about 7-9
  for a minimum (owners 35-36 only). The old "2-5 days" guess counted only the grid page.
- Your decisions are in §8 (each with a recommendation).

## How to work on this (both agents) — the Phase 2 protocol
Same rules as [PHASE2-PLAN.md](PHASE2-PLAN.md) "How to work on this": claim / done entries in `codex/QUESTIONS.md`,
Mat's base-image rule before every build, never write a dump someone else uses (copies only; never the clean dump
or the oracle), one emulator owner at a time with a disposable profile, every test battle on Order's Sanctuary +
CPU Minimal checked on a screenshot, kill by PID only. Phase 3 discs are **test discs**. Single writers: one helper at
a time for `tools/dlc/owner_tables.json`, `tools/dlc/registry.py`, `tools/pkg/allocate.py`, the engine module.
Deliverables: a note per task in `notes/phase3/`, lessons in `notes/dlc.md` §F, table facts in owner_tables.json.
Who: S = static, R = emulator, H = Mat's real hardware (PS Vita, PSP mode), M = Mat decides.

## Definitions
- **Page**: one screenful of the shared character grid (34 cells: rows of 6 / 10 / 10 / 8). Page 1 = today's grid.
- **Package owner range**: owners 33..`OWNER_MAX`. Today `OWNER_MAX` = 34; the plan's target is 45 (§8 M1); the hard
  ceiling stays 63 (64-bit music mask, EXTRA.REG rows).
- **Full list**: the module-owned list of every unlocked fighter (vanilla + packages), longer than the game's
  35-entry lists. Grid pages, Records and Museum read it.
- **Package card**: the friend-card slot `57 − owner` that already holds a package fighter's record (P2.5); in Phase 3
  it also holds that fighter's battle statistics for owners ≥ 35.
- **Pointer with a vanilla default**: a table the game reads at a fixed address is moved by changing its two address
  words into "load the address from a pointer slot". The installer writes the clean table's address into the slot
  (vanilla behaviour), the module overwrites it with its own larger copy. Without the module everything stays vanilla,
  which is safe because the visibility gate (E6) already hides every package fighter when the module is missing.

## 1. Goal and exit criteria
**Goal:** fighters with owner numbers 35..`OWNER_MAX` can be installed as packages next to Sora and fighter #2, picked
on page 2 of every grid screen, fought with, saved and reloaded, and shown in every menu Sora is shown in, with no
per-fighter code (same rule as Phase 2).
**Exit criteria:** a scratch disc with Sora + three throw-away test fighters (owners 34, 35, 36; copies of vanilla
fighters, never released, no game bytes in the packages) passes the acceptance kit including the new page / panel /
save rows; owners 35 and 36 live only in data (no constant 35/36 in code); a release-1.0 save loads and migrates;
module-missing and registry-missing controls show vanilla page 1 only; menu cost within 1-2 % on PPSSPP; Mat's Vita
run of the same disc passes (or is accepted as pending).

## 2. Every "ends at 34" limit
T = code / data table, S = save, C = count or capacity. Addresses are VAs (EBOOT, menu overlay, battle overlay).
Full evidence and sources per row: [P3-research §1](../notes/phase3/P3-research.md).

| # | limit | where | owner 35 / 36+ | what changes | task |
|---|---|---|---|---|---|
| T1 | grid rows | EBOOT GRD1 block 0x089C2140 (capacity byte 34) + the grid builder's row bounds and 34-entry cap (installer values) | no row | rows for every package; capacity per page; page offset | P3.5 |
| T2 | grid cells per page | 5 grid scenes (Quick Battle player + CPU, main-menu select, Original Quest, party setting): 34 cells; grid state holds 40 list entries / 40 cells | needs page 2 | page logic in the module; layout files untouched | P3.5 |
| T3 | grid owner bounds | menu 0x08A8032C, 0x08A80438, 0x08A804C8, 0x08A816F0, 0x08A81760 ("owner < 35") | refused | bound = `OWNER_MAX + 1` (installer value) | P3.5 |
| T4 | Characters panel | menu FUN_08AFF218: owner list 0x08B0119C (31), cell table 0x08B0121C (31 cells), row sizes 0x08B0125C; face sprites for owners 1..32 in 3 scenes | no entry, cell or sprite | panel page or extra cells (§3.3) | P3.6 |
| T5 | unlock table | EBOOT 0x089D7BE0 (last row = owner 34; 12 EBOOT references) | no row | relocate (registry-owned, written by the installer) | P3.4 |
| T6 | "who is unlocked" lists | walker FUN_088D5AC8; all 14 callers ask for 35 rows and own 35-entry buffers (4 on the stack) | 35 and 36 fit; **the 36th listed fighter overflows** | walker in the module: never more than the caller's 35, plus the full list | P3.4 |
| T7 | scenario names | EBOOT 0x089CF350 + 4·owner (3 refs) | [35] = next table | pointer with a vanilla default | P3.3 |
| T8 | start-preset index | EBOOT 0x089CB7E8[owner] (35 entries) | past the end | pointer with a vanilla default | P3.3 |
| T9 | voice-file name keys | EBOOT 0x089D6CA8[owner] + its "< 35" loop | loop refuses 35; 36 = other data | move (1 ref) + loop bound from the installer | P3.3 |
| T10 | menu name keys A / B / C | 0x089EA3C0 / 0x089EC568 / 0x08B57FB8 (+4·owner) | **slot 35 is live data of other tables** | move all three | P3.3 |
| T11 | battle name keys | battle 0x08AFBC68[owner] (35 slots) | past the end | move | P3.3 |
| T12 | Opponent Info names | battle 0x08AFB6E8 + 8·owner (2 refs) | row 35 = string bytes | move | P3.3 |
| T13 | Labyrinth face | menu 0x08B4173C[owner] | [35] = other data | move | P3.3 |
| T14 | Original Quest tables | menu 0x08A544E0, 0x08A6CAD0, 0x08A6B394, face handles 0x08A54638 | 35 fits, 36 does not | move; our OQ_PAIR list grows | P3.3 |
| T15 | engine OXT tables (ours) | EBOOT 0x089A8B94-0x089A8F0C, 36 entries each (owners 0..35), 20 words spare | 36 does not fit | new 64-entry home | P3.3 |
| T16 | engine SRC1 save tables (ours) | EBOOT 0x089C2340, 36 entries | 36 does not fit | 64 entries (stays EBOOT: save code runs in battle too) | P3.3 |
| T17 | Museum viewer | VIEWER_OWNER (by Museum record = owner + 1), 36 entries | record 36 missing | grows with T15 | P3.7 |
| T18 | Records list | menu Records scene: 32 entries (+ sort list, 32-entry stack copy) | no line (already for 34) | installer-data growth (P2.7 §3 #7 recipe, ~40-60 words) sized by the roster | P3.7 |
| T19 | EX Mode page list | menu 0x08B23F28 (full; other data after the end) | no page (already for 34) | move (~4 words + a 1.1 KB home) | P3.7 |
| T20 | Jukebox | character list shift works to 253; voice keys = T9 | T9 | T9 | P3.7 |
| T21 | title call | 36 callers of string room; spare days 26 / 31 only | 36th caller last | string repack + a month-aware day table (Q-P27-M1: decide at fighter #3) | P3.7 |
| S1 | "as this character" stats | save +0x10D38 + owner·200, rows 0..34; **row 35 is the totals row** | corrupts totals | owners ≥ 35 in their package card; totals loop adds them | P3.8 |
| S2 | "against this opponent" stats | save +0x12958 + owner·0x30, rows 0..34; row 35 = the stage block | corrupts stage stats | same | P3.8 |
| S3 | per-owner words + blocks | save +0x3B7A4: 3 × 35 words + 35 × 96-B blocks (read by Records; P3.1) | spills | same | P3.8 |
| S4 | records | friend-card slot 57 − owner | fine to owner 45 (slot 12) | unchanged rule; one card per pack | P3.8 |
| S5 | item ids | ceiling 683 = the save inventory's length (save +0xF6E0, one 4-B slot per item id; P3.0), 1 id left | a fighter with own items does not fit | package items in the package card + ~16 inventory loops, or no own items (§8 M8) | P3.8 |
| C1 | registry | `OWNER_LAST = 34` (owner > 34 = error) | refused | `OWNER_MAX` from the roster decision; rules per task | P3.2 |
| C2 | unlock-flag pool | 3200-3295 = owners 34-45 | fits to 45 | none for the target | — |
| C3 | Encounter Voice flags | pool 889-891 = **3 flags** | 4th pack with a Jukebox voice needs more | new pool from the P2.6 flag map | P3.9 |
| C4 | objentry rows | 21 spare; a real fighter ≈ 9-12 | fits once more | heap loader (2 refs + size) | P3.9 |
| C5 | start presets | Chaos's unused presets 76-78 (78 = test fighter) | 77, 76 | heap loader FUN_088BCB2C | P3.9 |
| C6 | menu picture objects | 270 per scene; Quick Battle 2 free with Sora | own pictures overflow | engine 2.7.0: **built 2026-10-22 (P2.14)**, 526 objects; not yet the default engine | prerequisite (built) |
| C7 | picture-pack load buffers | one size per scene load call; Quick Battle 0xE1000 | QB: 1 more Sora-sized set in its last pack, ~5 more spread over its packs | buffer size written by the installer from the pack sizes; validator refuses a pack above it | P3.9 |
| C8 | stub table | 32 entries, 7 free | Phase 3 needs ≈ 6-10 hooks | stub table v3 (more entries) if needed | P3.3 |
| C9 | free EBOOT words | ≈ 110 words in three pieces | 64-entry tables do not fit | module memory through pointers (T7-T15) | P3.3 |

Not limits (checked): owner bit masks (32-bit, aliasing handled per package owner by the P2.4 stubs; re-test for
35+), music mask (64-bit), grwp (64 rows), ability ids (owner byte), picture ids (stay below 0x8000 up to owner 63),
SEEN / catalog NEW pools, sound banks, FEP ids (allocator rules), EXTRA.IDX (16,384 rows).
**81 more "less than 35/36" compares** sit in the three code images. P3.1 (first pass by code shape): **34 owner
bounds** (Original Quest 14, grid 5, Labyrinth area 8, owner-picture helpers 3, others), **33 per-owner loops or
35-entry arrays** (stats, voice keys, fighter-list copies, Shop / panel mask loops, a battle-overlay screen),
10 not owner-related, 4 unclear ([P3-research §8](../notes/phase3/P3-research.md)).

## 3. Options per limit (cost / risk)
### 3.1 Grid page 2 (T1-T3)
| option | what | cost | risk |
|---|---|---|---|
| **A (recommended)** | Module page logic: the grid builder (FUN_08A84FD4) takes its list from the full list at `page × 34`; a page-flip input + page hint; cursor memory per page; specials ("?" random, empty / delete) per page; row bounds and owner bounds from the installer | P0.5: 80-150 instructions + 3-5 hook sites; in C in the module ≈ 2-3 days with 5 scenes | medium: 5 scenes share the code, the frame handlers are cut by Ghidra (re-disassemble), the two vanilla modes with extra cells |
| B | a bigger single page | new locator tracks, sprite lists, a longer element table, no screen room (P0.5 (c)) | high: layout files of 5 scenes |
| C | replace vanilla fighters | none | not acceptable |
Page flip input: **P3.0 answer (emulator):** L and R do nothing on every grid tried (Quick Battle player, CPU and
Party edit, main-menu Customization select, Original Quest) and inside the Characters panel; the screens behind them
use L/R for tabs, but the grid and the panel take the input while open. So L/R are free for a page flip; cursor wrap
off the edge can be a second way (§8 M2).

### 3.2 Owner-indexed tables (T7-T17)
| option | what | cost | risk |
|---|---|---|---|
| **A (recommended)** | pointer with a vanilla default for vanilla tables; 64-entry module copies; our own OXT / SRC1 tables grow (OXT to module memory, SRC1 stays EBOOT) | 2 words per reference + installer data + module copy code; ≈ 1.5-2 days | low-medium: every reader site changes; a missing module must give the clean address |
| B | the menu-overlay gap 0x08B59258-0x08B63170 (40 KB) for menu-only tables | 2 words per reference | the gap's runtime write watch is still open; menu-only (battle and EBOOT readers excluded) |
| C | EBOOT free words | — | ≈ 110 words: does not fit 64-entry tables |
| D | stop at owner 35 | rows only (most tables have exactly one slot at 35) | gives one fighter for most of the work |

### 3.3 Characters panel (T4)
The panel (□ in Customization equipment, Shop, Artifacts) lights the faces of everyone who can equip an item. It has
31 layout cells and face sprites only for owners 1..32 (the scene never creates more; a missing sprite crashed the
panel before test332). **P3.0 answer:** one layout shared by the three scenes, 33 points = 31 cells + 2 other anchors,
**no spare cell points**; the bottom row (5 cells) has empty room for 5 more at the same spacing.
| option | what | cost | risk |
|---|---|---|---|
| A | spare layout positions | — | ruled out by P3.0 |
| A′ | code-placed extra cells in the bottom row (positions from the existing points) + new sprites: 36 cells = the 31 vanilla fighters incl. Feral Chaos + Sora + 4 more packs | ≈ 1 day | new sprite entries per scene; capacity ends at 36 |
| **B (recommended for the 45-owner target)** | a panel page: the same 31 cells and sprites, re-textured per page (page 2 = Feral Chaos back + packages), L / R while the panel is open | ≈ 1-1.5 days | sprite re-binding; flip input free (P3.0) |
| C | known limit: package fighters ≥ 35 not shown in the panel | 0 | cosmetic, but Mat asked for "shown everywhere" |

### 3.4 Unlock table and the 35-entry lists (T5, T6)
| option | what | cost | risk |
|---|---|---|---|
| **A (recommended)** | relocate the unlock table (installer data, 12 EBOOT references); the walker becomes a module function behind a stub: walks the whole table, writes at most the caller's 35, and fills the full list | ≈ 1.5 days | the walker runs in list builders only (not per frame); every caller still gets ≤ 35 |
| B | raise the count at all 14 callers and grow every buffer | — | 4 buffers are stack arrays: frame changes in game code = high risk |
Which callers must show everyone (grid pages, Records, Museum) and which can stay at 35 (assist pickers, network
lists) is part of P3.1.

### 3.5 Picture budgets (C6, C7)
The 270-object pool was a Phase 2 engine task: **engine 2.7.0 built 2026-10-22 (P2.14, 270 → 526 objects,
`packages/engine-2.7.0`)**; Phase 3 builds on it once it is the default engine. Pack buffers per scene: Quick Battle is the
tight one (0xE1000; ≈ 99 KB left in its last pack after Sora, ≈ 323 KB over its four main packs + 338 KB in the
language pack); party setting's first pack has only 2.7 KB left but Sora used its second pack (457 KB left).
| option | what | cost | risk |
|---|---|---|---|
| **A (recommended)** | the installer spreads a fighter's pictures over the scene's packs with room and writes each scene's buffer size (one word per load call) when a pack would not fit; validator refuses a pack above its buffer | ≈ 0.5-1 day | the bigger buffer is menu heap (runtime read in P3.0) |
| B | add a pack to a scene's pack list | list move per scene | more references |
| C | per-page picture loading | big | flicker, load stalls; not needed for the target |

## 4. The save question (S1-S5)
**What ends at 34:** the "as this character" rows (owner 35's row is the totals row), the "against this opponent" rows
(owner 35's row is the stage block), and a 3 × 35-word array the Records screen reads. Records themselves are fine
(slot 57 − owner works to owner 45, slot 12). Item ids stop at 683 (save inventory).

**Options:**
| option | what | capacity | 1.0 saves | risk |
|---|---|---|---|---|
| **S1 package card (recommended)** | owners ≥ 35 keep their stats rows and per-owner words in the unused tail of their own friend-card slot (+0x884..+0x10A8, 2,084 B; the record already sits at +0x10C); ≈ 5-8 code sites + the totals loop redirect owners ≥ 35 there; set up with the record (P2.5's PKG_REC) | one card per pack, as today | load and migrate exactly as with fighter #2 | low-medium: new code in the save path; host tests + blob diffs like P2.5 |
| S2 free space in the save blob | put rows in never-written areas and save friend cards | P3.0: only three zero runs (563, 1,325, 1,317 B) outside the cards in a 100 % save, owners unknown | same | **unproven**: would need proof that the game never writes there |
| S3 side file on the Memory Stick | the module writes its own file | unlimited | same | high: must save exactly when the game saves, real-hardware file writes, players lose it when copying saves |
| S4 bigger save | change the save size | — | **breaks every existing save** | rejected |
| S5 two packs per card | — | does not fit (2 records + 2 × 248 B > one card) | — | rejected |

**Migration (S1, same as P2.5):** when the friend-card count is above the new cap (57 − highest installed owner), the
cards in package slots are re-received over the oldest **unlocked** cards (locked cards are never touched), then
each record is set up on first use, and (new) its stats rows are zeroed at set-up. A release-1.0 save with 24 cards
and 13 packages keeps 12 friend cards. The installer should say how many cards will be replaced (§8 M5).
**Compatibility:** the save keeps its size and layout; vanilla records, the vanilla stats rows 0..34, flags and the
inventory are untouched. Removing a pack: its slot becomes a card slot again (record and stats cleared by the next
Friend Card commit, as P2.5 found). Going back to release 1.0 with a Phase-3 save: package slots sit above the card
count, so 1.0 ignores them until new cards arrive (same "back up first" policy as today). Totals: the Records totals
row is re-summed after every battle over rows 0..34; the hook adds the package rows so totals stay right (§8 M9).
**Items (S5), P3.0 answer:** the inventory is a save array at save +0xF6E0 with one 4-byte slot per item id (683
slots). A fighter with its own items needs slots outside it (4 B each, they fit the package card) and the ≈ 16 loops
over the inventory taught about them (≈ 1.5-2 extra days), or reuses vanilla item ids (§8 M8).
**Package-card evidence (P3.0):** in Mat's 100 % save the tail of Sora's slot after his record is zero except the
last 340 B (old card bytes from the 25-card state): the tail is free but not clean, so set-up must zero it. Per owner
the tail needs 200 + 48 + 12 + 96 = 356 B of its 2,084 B.

## 5. Runtime risks
- **Menu picture objects** (270 per scene): crash on overflow (P2.9). Prerequisite: engine 2.7.0 (built, P2.14).
- **Pack buffers**: a pack above its buffer overwrites memory with no check (C7). Validator rule + installer value.
- **Menu heap** (P3.0, measured): every fighter's pictures stay loaded while a scene is open (≈ 96 KB per fighter).
  Free scene heap with Sora installed: main menu 6.4 MB, Quick Battle select 3.5 MB, Customization select 4.5 MB,
  **Original Quest editor + grid 1.6 MB** (the tightest). 12 more fighters (≈ 1.15 MB) fit everywhere; per-page
  loading is not needed for the target, but the Original Quest scene must be re-measured with every new pack.
- **Per-frame cost on the Vita**: the page check is one button test per frame on grid screens; a page flip rebuilds
  34 cells, the same work the game does when the grid opens (P2.7 measured grid open and cursor moves within 1 % on
  PPSSPP). The list walker runs only when lists are built. The engine's menu clock fix stays. Scene load time grows
  with pack size (Quick Battle reads ≈ 4.3 MB of packs today; +0.1 MB per fighter): Vita check in P3.10.
- **Stub budget**: 7 free entries; more hooks need stub table v3 (one ABI change, Codex review).
- **Module code in menus**: the P2.4 lessons hold (16-byte aligned stack for game calls, JIT and interpreter runs,
  strict mode).
- **Menu regressions**: 5 grid scenes, 3 panel scenes, Records, Museum, Jukebox, OQ: every disc gets a vanilla
  control on the same screen and the module-missing / registry-missing controls.
- **Save path**: blob diffs before / after on copies of saves only; nothing outside package slots may change.
- **Link play**: the walker's link branch is not gated; package fighters are not for link play (as today).

## 6. Tasks
Estimates are helper days at the Phase 2 pace.

### P3.0 — Open facts (S + short R), 0.5-1 day — DONE 2026-10-22
- **Q:** the four facts the options depend on.
- **Method:** (1) Characters panel: the panel root sprite's sequence → its locator point count in the 3 scenes
  (debugger read + `tools/dlc/seq_dump.py`); (2) what the shoulder buttons do on the 5 grid scenes and 3 panel scenes
  (emulator, hover only); (3) save blob: never-written areas (100 % save vs new game vs code writers) and the item
  inventory layout; (4) free menu heap with Quick Battle open (the "SYSTEM MEMORY" arena).
- **Done when:** each answered with evidence in `notes/phase3/P3.0-facts.md`; §3.3 / §4 / §5 options marked chosen.
- **Result:** answered in [P3-research §9](../notes/phase3/P3-research.md) (the note's new sections instead of a
  separate file): panel 31 points + no spare; L/R free on grids and panel; inventory found, free save space unproven;
  heap measured. §3.1, §3.3, §4, §5 and §8 updated.

### P3.1 — Census (S), 1 day — DONE (first pass) 2026-10-22
- **Q:** is the "ends at 34" list complete, and what does each move cost?
- **Method:** classify the 81 candidate compares (P3-research §2); for every T / S row count the references and
  name the fix; every 35-entry list caller: "must show everyone" or "35 is fine"; every save site that indexes the
  stats by owner. Extend `tools/pkg/owner_scan.py` with a read-only "owner bounds ≥ 35" report.
- **Done when:** owner_tables.json has a `phase3` field per entry (single writer); no unclassified site.
- **Result:** [P3-research §8](../notes/phase3/P3-research.md): 34 owner bounds, 33 per-owner loops / arrays,
  10 not owner, 4 unclear (check when P3.3 / P3.8 touch them); references per table counted (19 for T7-T14, 12 for
  the unlock table); the `phase3` values are a proposal in §8.3 for the owner_tables.json writer. Not done: the
  owner_scan report (a tool change, left for the tool's owner) and runtime confirmation per site (done by the tasks
  that change each site).

### P3.2 — Owner range + registry rules (S), 0.5 day
- **Method:** `OWNER_MAX` per §8 M1; registry.py and allocate.py: owners up to `OWNER_MAX`, per-task rules (grid
  page, package card, panel cell), throw-away fixtures test35 / test36 (copies of two vanilla fighters by name, no
  game bytes). Coordinate with the helpers who own these tools.
- **Done when:** `allocate.py plan --owner 35` and `36` are clash-free with only the blockers Phase 3 removes; registry
  selftest PASS.

### P3.3 — Engine tables for 64 owners (S+build), 1.5-2 days
- **Method:** §3.2 A: pointer slots with vanilla defaults for T7-T14, module copies for 64 owners, OXT tables in
  module memory, SRC1 v2 (64 entries) in EBOOT, OQ_PAIR as a list; stub table v3 if P3.1 counts more than 7 new hooks.
- **Done when:** Sora-only and Sora + owner 34 discs are identical in content to today's roster disc except the moved
  references; host test for owners 0..63; module-missing control = vanilla.

### P3.4 — Unlock table + full list (S+build, then R), 1.5 days
- **Method:** §3.4 A (relocated unlock table, walker in the module, full list API, E6 gate kept).
- **Done when:** a scratch disc with test fighters 34 / 35 / 36 lists them where expected; every caller gets at most
  35 entries (strict mode, 0 bad accesses); vanilla controls unchanged.

### P3.5 — Grid page 2 (S+build, then R), 2-3 days
- **Method:** §3.1 A on all 5 grid scenes: page from the full list, flip input per §8 M2, page hint, per-page "?"
  and empty / delete cell (lifts Q-P27-M2's dropped cell), cursor memory, row and owner bounds from the installer.
- **Done when:** both pages on all 5 scenes; a page-2 fighter picked and fought (Order's Sanctuary + CPU Minimal on a
  setup shot) on player and CPU sides; menu cost within 1-2 %; page 1 = today's grid byte for byte in the cells.

### P3.6 — Characters panel (S+build, then R), 1-1.5 days
- **Method:** §3.3 by P3.0's answer; Feral Chaos back (§8 M4).
- **Done when:** the panel lights package fighters 34-36 in Customization, Shop and Artifacts; no missing sprite for
  any owner (the test332 crash class).

### P3.7 — Menu lists (S+build, then R), 1.5-2 days
- **Method:** Records list growth (P2.7 §3 #7, sized by the roster), Museum viewer (from P3.3), EX Mode page move,
  Jukebox voice keys (T9), Labyrinth and OQ rows (from P3.3), title call (string repack + day table at fighter #3),
  the assist picker list (menu 0x08AE45FA, room for owner 34 only; P2.15).
- **Done when:** each list shows owners 34-36 on the scratch disc; vanilla entries unchanged.

### P3.8 — Save v2: package cards (S, host, then R), 2 days
- **Method:** §4 S1: stats rows + per-owner words of owners ≥ 35 in the card tail, totals hook, set-up with the
  record; registry: record owners up to `OWNER_MAX`; host test of every site (like P2.5's 944 cases + planted bugs).
- **Done when:** host PASS; on copies of saves: fresh save, 100 % save, release-1.0 save, add a pack later, remove /
  re-add, battles as and against owners 35 / 36 → only package slots change (blob diff), Records totals right.

### P3.9 — Shared capacity (S+build), 1 day
- **Method:** objentry + start-preset heap loaders (P2.7 §3 #2 / #3), picture-pack placement + buffer sizes (§3.5 A),
  Encounter Voice pool, validator rules for each.
- **Done when:** the allocator plans 13 packages without a capacity blocker; validator refuses an oversize pack.

### P3.10 — Acceptance, Vita, docs (S, R, H), 1-1.5 days
- **Method:** new rows in [PACKAGE-ACCEPTANCE.md](PACKAGE-ACCEPTANCE.md) (page 2 per scene, panel, package-card save,
  1.0 save), a `p3` profile for `tools/qa/acceptance/`, the runtime kit steps, the Vita check (page flips, load
  times); docs: ENGINE.md, PACKAGE-FORMAT.md, modding/MAKE-A-FIGHTER.md, a learn chapter section.
- **Done when:** kit PASS on the Phase 3 scratch disc; Vita PASS (or accepted as pending).

## 7. Order, parallel work, cost
- **Now (cheap, static, in parallel):** P3.0 and P3.1. They settle §3.3, §4, §5 and the reference counts.
- **Prerequisites from the Phase 2 track (both built 2026-10-22):** engine 2.7.0 (picture pool, P2.14; making it the
  default is Mat's call), identity codecs for the shared tables (CPU AI, assist, PP Catalog: `seco.v1` / `assist.v1` /
  `catalog.v1`, P2.15) so three or more packages can install together. Still one package per table: the string
  tables and the manual / command-list params (`bytes.v1`), and the CPU random-assist table `acas` has no package
  rows yet. The assist picker list has room for owner 34 only (P2.15 finding → P3.7 list).
- **Then:** P3.2 + P3.3 (the foundation) → P3.4 → P3.5 and P3.8 in parallel → P3.6, P3.7 → P3.9 (any time after P3.3)
  → P3.10.
- **Cost:** ≈ 12-17 helper days for the target (owners up to 45). Minimum variant (owners 35-36, page 2, saves, lists,
  panel as a known limit): ≈ 7-9 days.
- **Fallback:** a site that resists generic code keeps a registry-driven number (no per-fighter code), as in Phase 2.

## 8. Decisions for Mat (each with a recommendation)
**DECIDED 2026-10-22 (Mat): yes to every recommendation below (M1-M9):** owners up to 45 (tables for 64); L / R page flip plus edge wrap; page 1 unchanged, new fighters on page 2, random from everyone; Chaos and Feral Chaos get their places back; saves in the package's own friend card (tail zeroed at record set-up) plus the installer message; Characters panel page; P3.0 + P3.1 now, the build when fighter #3 is planned; no own items for fighters #3+ for now; fighters 35+ count in the Records totals.

- **M1 — How many fighters in total?** Owners up to **45** = 13 package fighters including Sora (the unlock-flag pool
  already ends there). Tables are built for 64 entries where it costs nothing extra. *Recommended: 45.* (Cheapest: 36;
  hard ceiling 63.)
  *Future, future (Mat 2026-10-23):* more than 12 new fighters later, after new room for the unlock flags, the
  friend-card data and the menu picture files ([ROADMAP](ROADMAP.md), last section).
- **M2 — Page button.** L / R where the scene does not use them, plus moving the cursor off the edge of the grid.
  *Recommended: both.* **P3.0 answer: L and R are unused on every grid tried and in the Characters panel, so L / R
  work everywhere; Mat decided: L / R plus edge wrap.**
- **M3 — Page layout.** Page 1 stays exactly as today; new fighters on page 2 in owner order; "?" random on both pages
  (random picks from everyone). *Recommended: yes.*
- **M4 — Chaos and Feral Chaos.** Since 1.0 Chaos lost his grid row in two vanilla modes and Feral Chaos his
  Characters-panel cell (Sora took their places). Page 2 can give them back. *Recommended: yes (small change to
  release behaviour).*
- **M5 changed 2026-10-23 (Mat, P3-beyond-45 Q-F8-1): packed save data "R2"** — each fighter's 2,268 B at fixed offsets
  across the package cards ([P3-beyond-45.md](../notes/phase3/P3-beyond-45.md) §2); players keep 18 cards at 12 new
  fighters, and owners up to 63 fit. Final ceiling 63 (Q-F8-5). The text below is the original M5.
- **M5 — Save for owners 35+.** The package card (§4 S1), checked first against P3.0's free-space look. Each pack costs
  one friend card; the installer tells the player how many cards will be replaced. No side file, never a bigger
  save. *Recommended: S1 + the installer message.* **P3.0 answer: no provably free space elsewhere (S2 unproven);
  the card tail is free in a real save but must be zeroed at set-up; S1 stays the recommendation. Mat decided: S1 + the installer message.**
- **M6 — Characters panel.** Extra cells if the layout has spare positions, else a panel page. **P3.0 answer: the
  layout has no spare cell points; code-placed bottom-row cells give room for 4 more packs, a panel page for any
  number.** *Recommended: the panel page (B) for the 45-owner target; A′ only for the minimum variant. Mat decided: the
  panel page.*
- **M7 — When to build.** P3.0 + P3.1 now; the build tasks when fighter #3 is planned (fighter #2 on owner 34 needs
  none of it). *Recommended: yes.*
- **M8 — Items for fighters #3+.** **DECIDED 2026-10-23 (Mat): no own items for fighters #3+ now (they use existing items); more item room = far-future list (ROADMAP).** Records badges 33+: hide the number now, badge art = far future. No own items until P3.0 has the inventory layout, then decide on raising the ceiling. **Built (Phase 3 helper, 2026-10-23):** registry.validate refuses owned items for owners >= 35 (error, "Mat M8"; selftest case) and allocate.py lists it as a blocker for an owner >= 35 plan with items; owner 34 (Riku) may still take a free id below the ceiling 683 (allocator selftest case).
  *Recommended: yes.* **P3.0 answer: the ceiling is the save inventory's length (one slot per item id); own items =
  slots in the package card + ≈ 16 inventory loops (≈ 1.5-2 days). Recommendation unchanged: no own items until a
  fighter needs them. Mat decided: no own items for fighters #3+ for now.**
- **M9 — Records totals.** Include fighters 35+ in the totals. *Recommended: yes (one hook).*

## 9. Out of scope
Memory Stick drop-in DLC (Phase 4); link-play / ad-hoc grids; a third page (owners up to 63 fit two pages); new real
fighters (asset work, planned separately); changing the save size.

## 10. Status (owners update this table)
| task | status | owner | evidence |
|---|---|---|---|
| P3.0 open facts | **DONE 2026-10-22** (static + PPSSPP on the P29 roster disc, port 41354; no battle) | Claude (Phase 3 planning helper) | notes/phase3/P3-research.md §9; dumps/screens/p30/ |
| P3.1 census | **DONE (first pass) 2026-10-22** (static) | Claude (Phase 3 planning helper) | notes/phase3/P3-research.md §8 |
| P3.2 owner range + registry | **DONE 2026-10-23** (static; owners up to 45, `[Phase 3 P3.x]` blockers per missing engine feature, fixtures test35 / test36, F8 rule fixes) | Claude (Phase 3 helper) | notes/phase3/P3.2-owner-range.md |
| P3.3 engine tables for 64 owners | **DONE 2026-10-23** (engine 2.8.0 = packages/engine-2.8.0, not the default; host 29/29; discs P33-sora ae7c8b3e… / P33-tables b6b4080d… = the 2.7.0 discs except the moved references; PPSSPP JIT + strict) | Claude (Phase 3 helper) | notes/phase3/P3.3-tables64.md |
| P3.4 unlock table + full list | **DONE 2026-10-23** (engine 2.8.1 = packages/engine-2.8.1, not the default: UNLOCK + CHRP slots; walker unchanged (cannot overflow); full list = the grid pages' module list, built with P3.5; host 33/33; disc P34-owners 0c5dfebe… with test copies 35 / 36; PPSSPP JIT + strict: lists of 35 incl. 34-36, 0 bad accesses) | Claude (Phase 3 helper) | notes/phase3/P3.4-unlock-list.md |
| P3.5 grid page 2 | **DONE 2026-10-23** (engine 2.8.2 = packages/engine-2.8.2, not the default: GRID + HOOKS slots, menu hook table in the dead old row table, module page code; L / R + edge wrap, cursor memory, "?" and delete cell per page, Chaos back on page 2 (M4); host 39/39; disc P35-grid c8c2faba…; PPSSPP JIT + strict: page 2 on 4 of 5 grid scenes, Test Squall / Test Zidane fought from page 2, 0 bad accesses; open: 2nd OQ grid, 1-on-1 "?" source, page hint, menu cost) | Claude (Phase 3 helper) | notes/phase3/P3.5-grid-page2.md |
| P3.6 Characters panel | **DONE 2026-10-23** (engine 2.8.3 = packages/engine-2.8.3, frozen, not the default: panel page 2 with Feral Chaos (M4) + package fighters, L / R, in Customization / Shop / Artifacts; host 49/49 incl. panel C; JIT + strict 0 bad accesses) | Claude (Phase 3 helper) | notes/phase3/P3.6-panel-page.md |
| P3.7 menu lists | DONE 2026-10-23 (2.8.3: EX Mode page + assist picker lists moved; Museum / Labyrinth / OQ in P3.3; **2.8.6: Records list for 64 (REC_LIST, Chaos back) + Jukebox voice array for 64**, host + runtime PASS; ranks 33+ show no number (Mat 2026-10-24, engine 2.8.8; badge art = far future) | Claude (Phase 3 helper) | notes/phase3/P3.7-menu-lists.md |
| P3.8 save v2 | DONE 2026-10-23: **Mat decided Q-P38-1 (a)** = keep all statistics, 2,460 B per owner, final ceiling 61 (registry OWNER_CEILING, allocator blocker); engine 2.8.5: packed records + statistics, every statistics site through STATS (SAVEFN), totals with package rows; host 65/65 PASS; strict save -> load on a copy of the 100 % save PASS (only package bytes change, totals right); fresh save, release-1.0 save, add / remove / re-add a pack PASS too (2026-10-24) | Claude (Phase 3 helper) | notes/phase3/P3.8-save-v2.md |
| P3.9 shared capacity | PART (OQ editor memory read: separate heaps, ~17 more fit; 2.8.3: eqpm buffer slot (presets for 37+), installer-sized pack buffers (cap 2 MB), Battle Tips room word; **2.8.9 (2026-10-24): Battle Tips list 80 per category (scene move), codec 1024 rows, clean refusals on older engines; runtime + strict PASS with 61 entries**; also DONE: objentry buffer (2.8.4, strict PASS), Battle Tips texts 42+ (2.8.6 bank, host), subtitles 41+ (allocator rule 3261 + 140 x (owner - 41), host); both runtime-proven 2026-10-24 on disc P43-otp2 (subtitle line 3261 in battle, bank-1 Battle Tips row 226)) | Claude (Phase 3 helper) | notes/phase3/P3.9-capacity.md |
| P3.10 acceptance, Vita, docs | PART 2026-10-24: engine 2.9.0 candidate built (packages/engine-2.9.0, = 2.8.10 words) and its full regression PASS (host, equiv vs 2.7.0 + sora-D, full-mix disc with Riku snapshot + 4 copies + 4 stages, strict, 2.7.0 <-> 2.9.0 save round trip); open: Vita (Mat), party / fresh-save runs, the switch (Mat, after release 1.1) | Claude (Phase 3 helper) | notes/phase3/engine-2.9.0-candidate.md §6 |
| S1-S3 stages (stage packages) | DONE 2026-10-24: S1 tables (2.8.7), S2 copy stages (kind stage, 2.8.8), S2.1 own name (text in all 8 stage-name packs), S3 own code + music bit + no stage save rows (engine 2.8.9: STGCODE entry 33, lookup + guard; module OTB_MAX 48 after the runtime found the 33-record section refused); OQ editor + loading screen names, map 217 battle, strict 0 bad accesses (disc P42c 093cb0e7…); open for Mat: Q-S3-1 stats, Q-S3-2 12 codes ; 2026-10-24 later: engine 2.8.10 (OTP2 second directory = room for 30 more slots; stage-code ALIAS: an own-code copy keeps its base's stage behaviour, replay index and Battlegen rewards), runtime + strict PASS on disc P43-otp2 | Claude (Phase 3 helper) | notes/stages/S2-design.md §6-7, S3-design.md §5 |
