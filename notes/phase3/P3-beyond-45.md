# P3 beyond 45 — more than 12 new fighters (track F8, static research)

Written 2026-10-23 by Claude (research helper, track F8 of the project's future plan).
**Static only:** no disc built or written, no emulator, no tool changed. Read: the notes and decompiles named in
each section; one read-only run of `tools/pkg/allocate.py plan --owner N` (writes nothing); one scratch script
outside the repo that compares `tools/dlc/flag_map.json` with `tools/pkg/ref/flags_runtime_set.json`.
Background: [PHASE3-PLAN.md](../../docs/PHASE3-PLAN.md) §2 / §4 / §8 M1, [P3-research.md](P3-research.md),
[P2.6-allocator.md](../phase2/P2.6-allocator.md), [P2.5-saves.md](../phase2/P2.5-saves.md),
[P2.14-picture-pool.md](../phase2/P2.14-picture-pool.md) §3-4, [ENGINE.md](../../docs/ENGINE.md) §4.

## In plain words (for Mat and other modders)
- **Phase 3 stops at 12 new fighters because three things run out at the same time:** the save flags for
  unlocking, the friend-card space for saved progress, and the room for menu pictures. None of the three is a real
  wall. There is room for more of each, but each needs a bit more work.
- **Save flags: plenty of room.** Two more free areas look as safe as the one we use today. Together they hold
  168 more fighters' flags. Only 18 are needed to reach the engine's limit.
- **Saved progress: the friend cards are the real limit.** Today each new fighter takes one friend card, so at 12
  new fighters a player keeps 12 cards. If we pack the fighters' save data tightly (about two fighters per card),
  the engine's full 30 new fighters fit, and the player still keeps 8 cards. That is the most the game can lock.
  At the Phase 3 size (12 new fighters) packing lets a player keep 18 cards instead of 12.
- **Menu pictures: the Original Quest editor is the tight spot.** It has the least free memory. By one reading of
  the code it fits only about 6 more fighters' pictures, not 12. A short emulator check settles it. Smaller
  pictures for new fighters (about half size) roughly double what fits everywhere.
- **Update 2026-10-23 (Mat, Q-P38-1 (a)): the final ceiling is 61 = Sora + 28 more** (every statistic kept in the packed save, 2,460 B per owner, notes/phase3/P3.8-save-v2.md). The text below was written for 63. **The engine's ceiling was 63 fighter numbers = Sora + 30 more.** Going past 63 would need a new music table, a
  new registry format and, above all, save space the game doesn't have. It is not realistic. 63 is the practical
  end.
- **Found on the way (matters before 45):** the tool that hands out fighter numbers can't plan fighters 40, 41
  and 42 today (an effect-file number clash with the game). A few small tables also run out early: Battle Tips
  pages (3 left), voice subtitle numbers (about 7 fighters' worth), EX stance rows (2 left). All are cheap to fix.

## Summary table
"Max" = the highest fighter number (owner) the option reaches. Sora = 33. Phase 3 target = 45 (12 new fighters).
The engine ceiling is 63 (Sora + 30); the final ceiling is **61** (save room, Q-P38-1 (a)). Cost = helper days on top of Phase 3.
| limit | today (Phase 3 plan) | options | max owner | cost | risk |
|---|---|---|---|---|---|
| unlock flags (8 per fighter) | pool 3200-3295 = owners 34-45 | **A** flags 3776-4095 (40 blocks) · **B** flags 4096-5119 = block 2 (128 blocks) · C small holes (≈ 44 blocks) · D flags outside the flag array | A 63 (room to 85) · **B 63** (room to 173) · C 63 · D — | A 0.5 · B 1 · C 0.5 · D ≥ 4 | A low-medium · B low · C medium · D high |
| saved progress (record + stats) | one friend card per pack, slot 57 − owner | R0 as planned · R1 owners 35/36 inside cards 24/23 · **R2 fixed packed offsets** (≈ 2 per card) · R3 dense region, moved on roster change · R4 Memory Stick side file | R0 49 · R1 51 · **R2 63** · R3 63 (any 30 packs) · R4 63 | 0 · 0.5 · **1** · 2.5-3 · 3-5 | low · low · low-medium · medium · high |
| picture files per scene | QB ≈ 5-6, main select ≈ 4, OQ ≈ 7 (pack room); P3.9 grows the buffer words | P1 buffer words (P3.9) · P2 extra packs per scene · **P3 half-size art for new fighters** · P4 per-page loading | P1/P2: QB ≈ 28, select ≈ 35, **OQ 6-17** more · P3 ≈ double · P4 any | P1 (in P3.9) · P2 1 · P3 0.25 + art · P4 3-5 | P1 low · P2 low-medium · P3 low (looks) · P4 high |
| 63-owner ceiling | REG rows 33-63, music mask 64 bits | go past 63 | — | ≥ 8-12 + a side file | high; not recommended |
| grid pages | 2 pages (owners to 63 fit) | write page count as a variable now | 63 (page 3 for more) | 0.25-0.5 now (1-2 later) | low |
| FEP id rule | 3146 + (owner − 33) | first free id in 3100-3199 (75 free) | 63 | 0.25 | low |
| other near-45 limits | §7 list | per item | — | ≈ 2-3 total | low |

## 1. Method and sources
- Flags: `tools/dlc/flag_map.json` (static readers/writers of all 5,120 flags, free ranges, code-writer ranges, 53
  unresolved table-driven functions) against `tools/pkg/ref/flags_runtime_set.json` (1,774 flags set on Mat's 100 %
  save, read live in P2.10). Scratch script (outside the repo): flags that are in no static list, not a code writer,
  not set at run time and not a package flag, grouped into whole 32-flag save words.
- Flag access: the project's private decompiles of the EBOOT and menu overlay (every variable flag access is an inline
  "array + (n / 32) word, bit n mod 32" with no bound; flag fields in data are u16 / s16 / i32).
- Saves: `notes/release-save-safety.md` §1.1 / §5, P2.5 notes (card size, record place, locked-card limit).
- Pictures: P2.14 §2-4, P3-research §5 / §9.4, `notes/qb-grid-pictures.md`, and the picture loader in the
  decompile (EBOOT FUN_088D00FC, FUN_088D2980, FUN_088DE0E8, FUN_0899BB68, FUN_088667DC).
- Ceiling: ENGINE.md §3-§6, `tools/dlc/owner_tables.json` (capacity per table), battle-overlay FUN_08ADF04C.
- Numbers: `tools/dlc/id_spaces.json`, `allocate.py plan --owner 39 / 40 / 43 / 44 / 46 / 51` (read only).

## 2. Unlock flags past 3295 (question 1)
**Facts.** The save's flag array is 640 bytes = flags 0-5119 at save base + 0x1DF88, in two parts: block 1 = flags
0-4095 (128 words), block 2 = flags 4096-5119 (32 words). The new-game set-up clears both (EBOOT FUN_088B0788); the
whole array is saved (flag section size 0x280 in the save header, release-save-safety §5). Game code reads flags
inline with no upper bound, so any number up to 5119 works the same way; the data fields that carry flag numbers
are 16 bits or wider (PP Catalog: s16, music rows: s16, unlock table: i32).

**Free whole save words** (no static user, no code writer, clear on the 100 % save, not a package flag):
| flags | words | blocks of 8 | nearest game-set flag | note |
|---|---|---|---|---|
| 3232-3295 | 101-102 | 8 | 3200 (test fighter) / 3311 | today's pool (3200-3231 holds the test fighter and owner 35-37) |
| **3776-4095** | 118-127 | **40** | 3760 (16 flags below) | end of block 1; static free range 3686-5119 |
| **4096-5119** | 128-159 (block 2) | **128** | none | no code or data reference at all |
| 2304-2399 | 72-74 | 12 | 2400-2401 (used) | hole between vanilla areas |
| 2432-2527 | 76-78 | 12 | 2402-2431 runtime clear, 2554 used | hole |
| 3168-3199 | 99 | 4 | 3151 (game-set run 3104-3151) | next to a table-driven run |
| 3552-3583 | 111 | 4 | 3548 (game-set run 3401-3548) | next to a table-driven run |
| 640-671, 800-831, 1984-2015 | 20, 25, 62 | 4 each | — | small holes |

**Block 2 extra evidence (static).** The only code that copies the flag array somewhere else (EBOOT FUN_088F9320,
called by FUN_088F6A58 / FUN_088F9BB0, which fill a per-player data block from the record, the inventory and the
flags) copies exactly 0x200 bytes = block 1. Block 2 isn't copied, read or written anywhere: the 183 loads of the
flag-array pointer have no block-2 word, and no direct save-base offset in 0x1E188-0x1E207 appears in either
decompile. P2.6 left block 2 out only because its reader was unknown ("it may not be flags at all"). The answer is
that nothing reads it. It's 128 words of saved, cleared, unused bits.

**Options.**
| option | what changes | fighters | cost | risk |
|---|---|---|---|---|
| **A** words 118-127 | allocator pool 2 = 3776-4095 (owner 46 → 3776 + 8·(owner − 46)); registry pool list; selftests; one gate range for the pool | 40 → owners 46-85 (63 is the ceiling: 18 used) | 0.5 day | low-medium: same proof as today's pool (no static user + clear on one 100 % save); 16 flags above a table-driven run (3723-3760) |
| **B** block 2 | allocator stops refusing block 2 for the package pool; pool 4096-5119; check every data field that will carry such a flag is ≥ 13 bits (catalog s16 ✓, music s16 ✓, unlock i32 ✓, Museum / icon rows to check); runtime save → reload of one block-2 bit on a copy | 128 → far past 63 | 0.5 + 0.5 runtime | **low**: strongest evidence (no reference at all, not in the link-data copy) |
| C small holes | as A with several pools | ≈ 44 blocks | 0.5 | medium: holes sit next to vanilla rows that may continue |
| D flags elsewhere (module memory or the package card) | every game reader / writer of a package flag hooked (catalog purchase, Museum, icons, Jukebox, unlock list: no central flag helper exists, 183 inline sites) | any | ≥ 4 days | high. One trick was looked at and rejected: flag numbers above 5119 point past the array into later save bytes, but the catalog's s16 field reaches only about 4 KB past it, and any later bounds change in vanilla-style code would break it. |
Also counted: the "16 gate-flag ranges" module table (FRANGE_MAX, registry.py) gets one range per package, so it
fills at owner 46. Publishing each pool as one range removes that limit (P2.6 already suggested it).
**Open risk for every pool, today's included:** Sony's real downloadable files (EDATs) were not on the 100 % save's
system. Data loaded from them can't be seen by a static scan or by that save. Low, because those files add costumes
and music rows (notes/dlc.md §1.2), but unproven.

## 3. Saved progress without one friend card per fighter (question 2)
**Facts.** The friend-card list holds 25 cards of 0x10A8 = 4,264 B (save base + 0x1FECC; count word after the list).
The game never writes a card at or above the card limit (cap), and at most **8 cards can be locked** (EBOOT
FUN_088F5508 refuses a 9th). A package record is 0x778 = 1,912 B (one contiguous block that game code reads through a
pointer). Phase 3 adds 356 B of statistics per owner ≥ 35 ("as" 200, "vs" 48, 3 words, a 96-B block). Today's rule:
card = 57 − owner, record at +0x10C, stats in the card's tail (+0x884..+0x10A8 = 2,084 B). The cap is
**57 − highest installed owner**. So a player with only Sora + owner 45 also loses 12 cards (the empty slots between
are skipped). No save space outside the cards is provably free (P3.0; release-save-safety §5: three zero runs
563 + 1,325 + 1,317 B, owners unknown).

**What fits in one card:** two records = 3,824 B, leaving 440 B, but two owners' stats need 712 B. So "two complete
fighters per card" doesn't fit. Sora's card (24) and fighter #2's card (23) are special: their stats stay in the
game's own rows (owners ≤ 34), so each card has 268 + 2,084 = 2,352 B free. That's enough for **one whole owner ≥ 35**
(record in the tail, "as" row in the first 268 B, the rest after the record).
Records can also **cross a card boundary**. Package cards are back to back in memory, and nothing in the game
touches them while they're above the cap.

| option | what changes | max owner (8 cards kept) | cards a player keeps at the 45 target | cost | risk |
|---|---|---|---|---|---|
| R0 Phase 3 as decided (M5) | — | 49 (17 package cards) | 12 | 0 | low (built design) |
| R1 owners 35 / 36 live inside cards 24 / 23 | card rule 59 − owner from owner 37 | 51 | 14 | 0.5 | low |
| **R2 fixed packed offsets** | each owner ≥ 37 gets a fixed byte offset counted down from card 23's start (2,268 B per owner, by owner number, may cross cards); owners 35 / 36 as R1; cap = the card holding the lowest used byte of the highest installed owner; installer-written offset table (SRC1 v2); the migration works on a byte range | **63** (owners 37-63 = 61,236 B = 15 cards → cap 8) | **18** | 1 (part of P3.8) | low-medium: same checks as P2.5 (owner byte + level + mark) at any offset; host test as P2.5 |
| R3 dense region by installed set | like R2, but blocks are placed by the **installed** set, not by owner number; at the first record read after a roster change the module finds each block by its owner byte and moves it | 63 (all 30 new packs = 17 cards; fewer packs, fewer cards) | 18 (and a player with few packs loses only their size: ≈ 1 card per 2 packs) | 2.5-3 | medium: moving records is where progress could be lost; needs "never overwrite a valid block" rules and many host cases |
| R4 side file on the Memory Stick | the module writes its own file when the game saves | 63, no cards lost | 25 | 3-5 + Vita tests | high (P3 plan S3): must save exactly with the game, players copying saves can lose it |
| R5 the three zero runs | prove them free, store pieces | +1 fighter | — | 2+ | unproven |
**Effect on players' friend cards:** with R0 every pack costs a card (more if owners have gaps). With R2 it's about
half a card per pack. With R3 it's half a card per **installed** pack, whatever the numbers. Locked cards are never
touched in any option. The installer message (M5) stays.
**Recommendation: R2, decided before P3.8 is built** (it changes the P3.8 layout, not extra work later). It is the
only cheap option that reaches the engine ceiling and gives players 6 more cards even at the 12-fighter target. R3
can come later if players install sparse sets.

## 4. Picture-file buffers and heap (question 3)
**Facts.** Each scene loads its picture packs one by one into one temporary buffer of a fixed size (one value per
load call, P2.14 §3) and then keeps every picture resident while the scene is open (≈ 95 KB per Sora-sized fighter
in Quick Battle and Original Quest, ≈ 87 KB in the main select). Free memory measured with Sora (P3.0, after the
scene finished loading): Quick Battle 3,607 KB, main-menu Customization select 4,560 KB, **Original Quest editor +
grid 1,670 KB**, main menu 6,523 KB.
**New static detail:** the picture copies go through the graphics library's own allocator, which the game points
at its "GRAPHICS::GRAPHICS" heap (EBOOT FUN_088667DC sets the callback FUN_088664C4 → that heap). Quick Battle's
temporary buffer comes from the **same** heap (its load call passes the same heap pointer). The Original Quest
editor's buffer comes from its scene object's heap (field +0x3C); which heap that is hasn't been traced yet.
- If buffer and pictures share one heap, the load needs "free after load ≥ buffer". Original Quest's largest
  vanilla pack is ≈ 991 KB (buffer 1 MB), so: (1,670 − 1,024) / 95 ≈ **6 more fighters** before its load runs out
  of memory. That is less than Phase 3's 12. (P3-research §9.4 counted only the resident pictures.)
- If they are separate heaps: 1,670 / 95 ≈ **17 more**.
- A short emulator read decides it: the lowest free value of that heap during the Original Quest editor load, and
  which heap the call's +0x3C points at. **This should be done before P3.9.**

| option | what changes | QB | main select | OQ editor | cost | risk |
|---|---|---|---|---|---|---|
| today | pack room only | 5-6 | 4 | 7 | 0 | — |
| P1 buffer value per load call (P3.9 plan) | installer writes each scene's buffer = largest pack; validator refuses a bigger pack | ≈ 14 if one pack grows, ≈ 28 if spread | ≈ 20 / 35 | 6 or 17 (heap) | in P3.9 | low |
| P2 extra packs per scene | each scene's pack list moved and lengthened (installer data), new fighters' pictures in new packs, so buffers stay as they are | ≈ 28 | ≈ 35 | 6 or 17 | 1 | low-medium (list move in ~6 scenes) |
| **P3 half-size art for new fighters** | package rule: a size budget per scene (validator), art at a lower colour depth | ≈ double | ≈ double | 13 or 34 | 0.25 + art tooling | low (looks a little softer) |
| P4 per-page picture loading | the module loads only the shown grid page's package pictures and unloads them on page flip | any | any | any | 3-5 | high (load stalls, picture lookup hook) |
| P5 split vanilla OQ packs so the buffer can shrink | repack vanilla files | — | — | +5 (shared-heap case) | 1.5 | medium (vanilla files) |
Other scenes have room for ≥ 14 (party setting), ≥ 26 (party arrange), ≥ 30 (Story top and the rest) by pack room.
Their heaps weren't measured. The picture **objects** (engine 2.7.0, 526) fit about 43 more fighters in Quick Battle.
The Museum scene's own pool (480) fits 29 more (owners 34-62; owner 63 is one over, §7).
**Vita:** the notes don't give a Vita memory figure. The game uses the usual 24 MB user space (0x08800000-0x0A000000,
P0.2 probe), so its heaps are its own and should be the same on the Vita. Memory outside the game's heaps is
445,440 B (largest block 247,040 B, PPSSPP P0.3), enough for the module's bigger tables. Scene load time grows by
≈ 0.1 MB of packs per fighter (Quick Battle reads ≈ 4.3 MB today, ≈ 7.3 MB at 30 more), which is a Vita check.

## 5. The 63-owner ceiling (question 4)
What sits at 63, and what going past it would need:
| wall | where | at owner 64 | change |
|---|---|---|---|
| music owner mask | bgm rows (44 B), mask words at +0x10 / +0x14, read as word = owner / 32 (battle overlay FUN_08ADF04C and siblings) | owner 64 reads the row's **stage** mask word (+0x18): wrong music | no own auto music for 64+, or a module hook in the music picker |
| EXTRA.REG rows | module table 31 rows (owners 33-63), REG_ROW "owner < 64", load rule "owner ≤ 63" | no row = fighter hidden (E6 gate) | new registry format + module version (stub ABI review) |
| item owner byte | REG item table: owner in bits 0-5, bit 6 must be 0, bit 7 start-owned | doesn't fit | format change (bit 6 or a 16-bit field) |
| grwp RAM copy | 64 rows (33 used + 31 free) | no row = crash in battle set-up on real hardware | move the buffer |
| module per-owner tables | Phase 3 builds 64-entry tables (T7-T17, SRC1 v2 in EBOOT, ≈ 110 free EBOOT words) | past the end | 128 entries; SRC1 needs more EBOOT room |
| save space | 25 cards; R2/R3 fit ≈ 30 packs with 8 cards kept | no room | Memory Stick side file (R4) only |
| grid / Characters panel | 2 pages each fit exactly to 63 (§6) | no cell | page 3 |
Game data itself mostly uses 8-bit or wider owner fields (battle owner byte, model rows +6, ability ids owner·256 +
index, grwp u16, unlock and grid rows 32-bit), so the game isn't the wall. Our engine formats and the save are.
**Realistic? No.** It costs ≥ 8-12 helper days plus a side file for saves (the high-risk option), for fighters past
Sora + 30. Recommendation: keep 63 as the end and build the 64-entry tables as planned. (Decided later: 61, the packed save's room.)

## 6. Grid pages (question 5)
- Phase 3 builds **two pages** (PHASE3-PLAN §9 "a third page" out of scope). Page 1 = today's 34 cells. Page 2 = 34
  cells minus "?" (random), Chaos's row in the two modes that lost it (M4) and the party-edit "delete" cell = 31 for
  packages. Owners 35-63 = 29 fighters, **so two pages reach the ceiling.**
- Characters panel page 2 = Feral Chaos back + owners 34-63 = exactly its 31 cells.
- A 3rd page is needed only past 63 (or if pages are split by series). What would change: page index state per grid
  scene (0..N−1 instead of a flag), the page hint (a "page n of N" picture or arrows that work for any N), L / R
  wrap order, cursor memory per page (small array), "?" per page, page count from the installer, the full list
  longer than 64, and resident pictures for every page (heap, §4).
- **Recommendation:** write P3.5 / P3.6 with the page count as an installer value and no constant 2 (≈ 0.25-0.5
  day now; a retrofit later ≈ 1-2 days).

## 7. Everything else that ends near 45 (question 6)
Census of P3-research §1 / §8 plus owner_tables.json capacities and the allocator rules. **New** = not in the
Phase 3 lists yet.
| item | ends at | fix | cost |
|---|---|---|---|
| **FEP id rule** 3146 + (owner − 33) (allocate.py) — **new** | owners 40, 41, 42 refused today (3153-3155 are game ids); again 50-51, 60-62 | rule "first free id in 3100-3199" (75 free) | 0.25 (tool owner) |
| **sound-bank proof** 210000 + 1000·(owner − 24) — **new** | id_spaces.json scanned 210000-229999 only: owners ≤ 43 proven, 44+ unproven | re-run tools/dlc/id_spaces.py with a wider window (read-only disc pass ≈ 25 min) | 0.25 |
| **SEEN flag rule** 3600 + owner — **new** | owner 50 (3651 = a game-set Museum flag) | SEEN from the package's own unlock block (it's an unlock-table field, any free flag works) | 0.25 |
| **gate-flag ranges** 16 — **new** | owner 46 | one range per pool | 0.25 |
| **Battle Tips rows** — **new** | 3 free (loader room 205 rows, 202 used) | loader room as an installer value | 0.5 |
| **EX stance rows (jobp)** — **new** | 2 free (13-row buffer); only fighters that swap motions in EX | buffer move | 0.5-1 |
| **voice line ids** — **new** | ids 0-1205 free ≈ 7 Sora-sized sets (144 incl. "vs Sora" rows) | new ids after 3260 (subtitle table count grows), check the subtitle buffer; line ids into allocate.py | 0.5-1 |
| **Museum scene picture pool** 480 — **new** | owner 62 (owner 63 is one over) | pool size value in FUN_08A4094C as an installer value | 0.25 |
| Encounter Voice flags 889-891 (C3) | 3 packs | own unlock block / block 2 | (P3.9) |
| catalog NEW flags 2094-2130 | 37 flags: fine at 1 per pack, ≈ 5 packs at Sora's full catalog | own unlock block / block 2 | 0.25 |
| title call (T21) | 1 caller, days 26 / 31 | string repack + day table (P3.7, at fighter #3) | (P3.7) |
| record slot 57 − owner | 49 with 8 locked cards | §3 R2 | §3 |
| unlock pool | 45 | §2 | §2 |
| BGM rows | 122 free ≈ 40 packs at 3 tracks (fewer if a player has Sony's DLC music, which also appends rows) | — | 0 |
| picture objects (engine 2.7.0) | ≈ 43 more in Quick Battle | — | 0 |
| grwp rows, music mask, REG rows | 63 | §5 | — |
| assist picker list (P2.15), Records list (T18), EX Mode page list (T19) | owner 34 | Phase 3 P3.7 already | — |

## 8. Recommendation
For "as many fighters as the engine allows" (Sora + 30, owners up to 63):
1. **Flags:** pool B (block 2, 4096-5119), with pool A (3776-4095) as the fallback if the runtime check shows a
   problem; one gate range per pool; SEEN, Museum, NEW and Encounter Voice flags from each package's own block.
2. **Saves:** R2 fixed packed offsets, decided **before P3.8 is built**. It is also better at the 12-fighter target
   (players keep 18 cards, not 12).
3. **Pictures:** first the Original Quest heap read during its load (it may cap Phase 3 itself at ≈ 6 more own
   picture sets). Then P1 (P3.9) plus a per-scene size budget for package pictures (P3). P2 only if a scene still
   runs out. No per-page loading.
4. **Ceiling:** stay at 63 (final, 2026-10-23: **61**, Q-P38-1 (a)).
5. **Pages:** page count as an installer value in P3.5 / P3.6.
6. **Cheap tool fixes now** (tool owners, not done here): FEP "first free" rule (needed for owners 40-42 inside
   the Phase 3 target), wider sound-bank scan, SEEN rule, gate ranges.
Cost: ≈ 8-11 helper days on top of Phase 3 (flags 1, saves 1, pictures 1.5-2, rules 1, small tables 2-3, pages
0.5, tests + Vita 1-1.5), all after Phase 3's foundation (P3.2-P3.4).

## 9. Questions for Mat
**DECIDED 2026-10-23 (Mat): yes to every recommendation (Q-F8-1..6).** Packed save data (R2) replaces "one package card per
pack" for Phase 3 (P3.8 builds it); block 2 (flags 4096-5119) is the next unlock pool after a save → reload check on a
copy; a helper may do the Original Quest editor memory read (with the emulator lock) before P3.9; later fighters get
half-size menu pictures (Sora unchanged); 63 owners (Sora + 30) is the final ceiling (changed 2026-10-23 to **61** by Q-P38-1 (a)); the tool-rule fixes went to the
allocator owner (done in P3.2).

- **Q-F8-1:** Change Phase 3's save plan (M5) to packed save data (R2) before it's built? Players keep 18 friend
  cards at 12 new fighters instead of 12, and the engine's full 30 new fighters fit. *Recommended: yes.*
- **Q-F8-2:** Use block 2 (flags 4096-5119, never touched by the game) as the next unlock pool, after one
  save → reload check on a copy? *Recommended: yes.*
- **Q-F8-3:** May a helper do the short emulator read of the Original Quest editor's memory during its load (with
  the emulator lock)? It decides whether 12 new fighters' pictures fit there. *Recommended: yes, before P3.9.*
- **Q-F8-4:** New fighters' menu pictures at about half size (slightly softer art) to stay inside every screen's
  memory? *Recommended: yes for fighters past the first few; Sora unchanged.*
- **Q-F8-5:** Keep 63 (Sora + 30) as the final ceiling? *Recommended: yes.*
- **Q-F8-6:** Hand the FEP / sound-bank / SEEN / gate-range rule fixes to the allocator's owner now (owners 40-42
  can't be planned today)? *Recommended: yes, with P3.2.*
