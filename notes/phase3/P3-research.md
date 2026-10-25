# Phase 3 research — what ends at owner 34, and what a second grid page needs

Written 2026-10-22 by Claude (Phase 3 planning helper). **Static only**: no disc built or patched, no emulator.
Plan built on this note: [docs/PHASE3-PLAN.md](../../docs/PHASE3-PLAN.md).

Inputs read: notes/dlc.md §1.5 / §3.3 / §4.1 / §D, notes/dlc-phase0.md §P0.5, notes/phase2/P2.5-P2.7-saves-capacity.md
§A / §B, P2.5-saves.md, P2.6-allocator.md, P2.7-capacity.md, P2.9-build.md §3, notes/qb-grid-pictures.md,
notes/menu-art.md (Characters panel), notes/roster.md, docs/ENGINE.md, docs/PHASE2-START.md §6-§8,
tools/dlc/owner_tables.json (110 entries), tools/dlc/registry.py constants. New checks (read only, scratch scripts
outside the repo, run on the clean dump `dumps/ULUS10566.iso`, the oracle and `dumps/ULUS10566-P29-roster.iso`;
nothing written): §2 owner-bound census, §3 grid buttons, §4 list walker callers, §5 picture-pack budgets, §6 save
stats sites. Addresses: EBOOT VA = ELF offset − 0x1018 + 0x08804040; overlays VA = offset − 0x54 + 0x089DD4C0
(menu, battle and extra overlays share the base, so the same VA can mean different code).
**Update 2026-10-22 (same helper): P3.0 and P3.1 done → §8 (census), §9 (the four facts), §10 (what changes in
the plan).** Correction to §1 T5: the unlock table has **12** references (all in FUN_088D5AC8..FUN_088D617C); 6 more
references point at the runtime pointer right after it (0x089D7E78), not at the table.

## In plain words (for Mat)
- **Owner 35 hits about 25 separate walls**, not one. Most are small tables in the game's code that have exactly one
  free row after Sora and the test fighter. Each is cheap alone (a few words plus a new home for the table), but
  together they are most of Phase 3.
- **The select grid itself is the easy part to describe**: 34 cells per page, page 2 reuses the same 34 cells. The
  grid code never reads the L or R buttons, but at least two screens that use the grid (Quick Battle and Original
  Quest) do read one shoulder button for something else, so the page button needs a short look on the emulator.
- **The game makes every "who is unlocked" list with room for 35 entries** (14 places). Today 33 are used. So
  fighters 36 and up need that list made longer everywhere, not only on the grid.
- **Pictures are a real budget.** Each menu scene loads its picture files into a fixed-size buffer. On Quick
  Battle, Sora used half of the spare room; one more Sora-sized set fits in that file, and about five more fit if
  they are spread over the scene's other picture files. After that one number (the buffer size) must grow.
- **Saves:** the per-fighter battle statistics stop at owner 34 (number 35 is the "totals" row). Owners 35+ need
  their own place. The tidy option: put everything for that fighter (record and statistics) in the same friend-card
  space the fighter already uses, so the save keeps its size and release-1.0 saves still load.

## 1. The "ends at 34" list (evidence per row; T = code/data table, S = save, C = count/capacity)
"Room" = what owner 35 / 36+ hits. Refs = code references to the table (what a move costs).
| # | limit | where | today | owner 35 | 36+ | source |
|---|---|---|---|---|---|---|
| T1 | QB / select-grid rows | EBOOT GRD1 0x089C2140 (cap byte 34), builder + row bounds (installer immediates), GRID_CAP | 33 rows + random = 34 entries = 34 cells | no row, no cell | same | P2.7 §1, P0.5 |
| T2 | grid cells per page | 5 grid scenes: 34 cell sprites, 38-point locator (6/10/10/8); grid state 0x7DC B: list +0x628 = 40 s16, cells +0x678 = 40 × 8 B | full | needs page 2 | page 2 holds 34 more | P0.5 |
| T3 | grid owner bounds | menu 0x08A8032C, 0x08A80438, 0x08A804C8, 0x08A816F0, 0x08A81760 ("owner < 35") | pass ≤ 34 | refused | refused | P0.5, owner_tables grid_owner_bounds |
| T4 | Characters panel | menu FUN_08AFF218: owner list 0x08B0119C (31 + end marker), cell table 0x08B0121C (31 cells), row sizes 0x08B0125C (6/10/10/5); sprites exist for owners 1..32 per scene (Customization, Shop, Artifacts) | 31 / 31 (Sora took Feral Chaos's entry) | no entry, no cell | same | P2.5-P2.7 §B #8/#9, menu-art.md |
| T5 | unlock table | EBOOT 0x089D7BE0, 20-B rows; −1 end; 12 EBOOT refs | last row = owner 34 | no row | same | P2.7 §3 #1 |
| T6 | available-fighter lists | walker FUN_088D5AC8 walks at most N rows; all 14 callers pass N = 35 and size their buffers for 35 (§4) | 33 rows listed | fits (34 rows) | **row 36 overflows every list** | §4 |
| T7 | scenario names | EBOOT 0x089CF350 + 4·owner (FUN_08911D68; 3 refs) | [34] used by 34 | [35] = start of the next table 0x089CF3DC | same | owner_tables scenario_names |
| T8 | start-preset index | EBOOT 0x089CB7E8[owner] (FUN_088B97D0) | 35 entries (0..34) | past the end | same | owner_tables start_preset_table |
| T9 | name keys, EBOOT (voice files) | EBOOT 0x089D6CA8[owner], loop FUN_088A3A94 "< 35"; [35] = 0, [36] = other data | slot 34 used | slot exists, loop refuses | table move (1 ref) | P2.5-P2.7 §B #6b |
| T10 | name keys, menu A / B / C | A 0x089EA3C0, B 0x089EC568, C 0x08B57FB8 (+4·owner), readers index directly | slot 34 used | **B's next word is another table's base, C's next word is a live state word** | relocate | §B #11 + side finding |
| T11 | battle name keys | battle 0x08AFBC68[owner] | 35 slots | past the end | relocate | owner_tables battle_name_keys |
| T12 | Opponent Info names | battle 0x08AFB6E8 + 8·owner (2 refs) | row 34 last | row 35 = string bytes | relocate | §B #12 |
| T13 | Labyrinth face | menu 0x08B4173C[owner] (6-B rows) | [34] = padding | [35] = other data | relocate | owner_tables labyrinth_face |
| T14 | Original Quest tables | full name 0x08A544E0, party rows 0x08A6CAD0, picker 0x08A6B394, face handles 0x08A54638 (36 words) | 34 used | [35] fits in all four | relocate | §B #14/#15 |
| T15 | OXT tables (ours) | EBOOT 0x089A8B94-0x089A8F0C: PIC_IDX, PARTY_FRAME, SETUP_OFF, VIEWER_OWNER, REC_ICON, PANEL_SPRITE (36 entries = owners 0..35), OQ_PAIR (owners 33, 34 only); 20 words spare | 0..35 | fits | grow (no room in the block) | ENGINE.md P2.3 as built |
| T16 | SRC1 save tables (ours) | EBOOT 0x089C2340: REC_MARK / REC_FLAGS u8[36] | 0..35 | fits | grow | ENGINE.md P2.5 |
| T17 | Museum viewer | VIEWER_OWNER is indexed by Museum record (= owner + 1), 36 entries = records 0..35 | 34 = record 35 | record 36 past the end | grow with T15 | P2.3-museum |
| T18 | Records list | menu scene work struct: 32 × 0x10C entries + sort list 32 + 32-entry stack copy | 32 / 32 | no line (already for 34) | same | P2.7 §3 #7 |
| T19 | EX Mode page list | menu 0x08B23F28, 0x20-B rows, end marker at row 32, other data at row 33 | full (34 has none) | no page | same | P2.7 §3 #21 |
| T20 | Jukebox | char list shift rule OK to N ≤ 253; voice key table = T9 | fine | T9 | T9 | P2.7 #6 |
| T21 | title call | 36 callers of string room; days 26 / 31 the only spare second days | 35 callers | caller 36 = last | string repack + a day table | P2.7 §4 |
| S1 | "as this character" stats | save +0x10D38 + owner·200, rows 0..34; **row 35 = the totals row** (re-summed over rows 0..34 after every battle) | 34 fits | **corrupts the totals** | same | P2.5-P2.7 §A.1 |
| S2 | "against this opponent" stats | save +0x12958 + owner·0x30, rows 0..34; row 35 = row 0 of the stage block | 34 fits | **corrupts stage stats** | same | §A.1 |
| S3 | per-owner words | save +0x3B7A4, 3 × 35 words (FUN_08902734; read by the Records screen FUN_08A3F518) | 34 fits | spills into the next array | same | §A.1 |
| S4 | fighter records | friend-card slot 57 − owner (P2.5); each package costs one friend card | 24 (Sora), 23 (34) | slot 22 fits | fine to owner 45 (slot 12); 8 locked cards always kept | P2.5 |
| S5 | item ids | ceiling 683 (loader + save inventory), 1 id left after Sora | — | a fighter with own items does not fit | same | owner_tables item_rows |
| C1 | registry | `OWNER_LAST = 34` (registry.py: owner > 34 = ERROR); EXTRA.REG rows 33..63 (64-bit music mask) | | refused | refused (hard ceiling 63) | registry.py |
| C2 | unlock-flag pool | 3200-3295 = 12 blocks = owners 34-45 (Mat, 2026-10-22) | | fits | ends at 45 | P2.6 |
| C3 | Encounter Voice flags | pool 889-891 = **3 flags** | | fits | 4th package with a Jukebox voice entry needs a new pool | registry PACKAGE_FLAG_POOLS |
| C4 | objentry | 21 spare rows, test fighter uses 3; real fighter ≈ 9-12 | | fits once more | heap loader (2 refs + size) | P2.7 §3 #3 |
| C5 | start presets (eqpm) | Chaos's unreferenced presets 76-78 (78 = test fighter); buffer full | | 77 | 76, then heap loader FUN_088BCB2C | P2.7 §3 #2 |
| C6 | menu picture objects | 270 per scene; Quick Battle 2 free with Sora | | own pictures overflow | — | P2.9 §3.1 (engine 2.7.0 task, Mat yes) |
| C7 | picture pack load buffers | per scene, one immediate per load call (§5) | | QB: one more set fits gim_3 | see §5 | §5 |
| C8 | stub table | XSTB count 32; S0-S22 + S24 used, S23 retired, 25-31 free = 7 | | | Phase 3 needs ≈ 6-10 hooks | ENGINE.md |
| C9 | free EBOOT room | TRI tail 70 words, dead jump table 20 words, OXT spare 20 words | | | not enough for 64-entry tables | PHASE2-START §6 |

## 2. Owner-bound census (candidate sites)
Every "less than 35" / "less than 36" compare with an immediate in the clean code images (whole files, so a few hits
may be data): **EBOOT 23, menu 47, battle 11 = 81 candidates.** Known owner bounds among them: the 5 grid owner bounds
(T3), the OQ has-record bound 0x089293E8 (EBOOT, kept on purpose by P2.5), the name-index bound 0x088D6258, the stats
loops 0x088B3034 / 0x088B30A8 / 0x088B3154 (S1/S2: 35 rows), the voice-key loop region 0x088A3BBC-0x088A3C78 (T9),
the OQ slot code 0x08A54028 / 0x08A541E8. The rest are unclassified (loop counts, other 35-entry tables, or owner
bounds). Addresses:
- EBOOT: 0880433C 088A3BBC 088A3C08 088A3C78 088B3034 088B30A8 088B3154 088C460C 088D5688 088D56FC 088D5A70 088D6258
  08900A2C 08901108 08902780 089027D4 089209A0 08928ED4 089293E8 089294B8 089295A4 0893695C 0893A2A0 (0880433C is
  the "< 36" one).
- menu: 089F4EDC 089FAC68 089FC464 089FC4AC 089FE95C 08A050E8 08A1BE74 08A40BC8* 08A425E4* 08A42784* 08A4CB10 08A54028
  08A541E8 08A6A0C8 08A6A930 08A6AA68 08A6ADDC 08A6BF3C 08A6C098 08A6C450 08A8032C 08A80438 08A804C8 08A816F0 08A81760
  08AB1CE8 08ACC2E4* 08ACD744* 08ACD768* 08AD6B04* 08AD6DB8* 08AE44C8 08AF3600 08B16BB8 08B173B4 08B25768* 08B25FFC*
  08B329A0 08B35E9C 08B36268 08B38720 08B388BC 08B3A758 08B3AB08 08B3E968* 08B409A8 08B41024 (* = "< 36").
- battle: 08A82C84 08ADC2EC 08B1DCF0 08B4A334 08B4B3C8 08B4B3FC 08B4B49C 08B4B7A8 08B4B7D4 08B4B808 08B4BB74.
Also P2.7 found the "< 33 / < 34" grid row bounds (now installer values) and P0.5 lists the 40-cell loops
(6 sites) and the magic row 32 (random) compares. **Next step (plan P3.1):** classify all 81 (owner bound / other),
like P2.0 did for owner 33.

## 3. Grid buttons (static)
- The shared grid code (menu 0x08A7EB00-0x08A86760) reads the pad through one object call with a table of button
  masks at menu 0x08A85C40-0x08A85C98: select, square, "any direction", up, right, left, down, confirm, triangle,
  start/cancel. **No shoulder buttons.** In this game's menu tables the two shoulder buttons appear as the pair
  0x10000 / 0x20000 (they sit together in the Museum, Records, Customization and battle-setup tables).
- Scene tables that the grid scenes use: Quick Battle select (menu 0x08AA8808, read by FUN_08AA5xxx) has one of the
  pair (0x10000); Original Quest (0x08A63808) has 0x10000; main-menu select (0x08A88A50) and party setting
  (0x08B2D228) have none. **So L/R are probably free on two grid scenes and one shoulder button is taken on two.**
  Which physical button 0x10000 is and what it does there needs a short emulator look (plan P3.0).
- P0.5 already showed the grid code handles "row not on this page" (FUN_08A7F2B4 returns −1 and callers handle it),
  remembers the cursor by owner and row, and builds the 34 cells in FUN_08A84FD4 (+ FUN_08A7FB54 per slot). Ghidra cuts
  the frame handlers FUN_08A8255C / FUN_08A83304 at FUN_088729A0 (the pad object getter, wrongly marked "no return"):
  re-disassemble before hooking.

## 4. The 35-entry fighter lists
FUN_088D5AC8(out, N, flags…) walks at most N unlock-table rows and writes one 8-B entry per unlocked row (plus an
optional extra entry). Every caller passes N = 35 (0x23) and owns a buffer for 35 entries:
EBOOT FUN_0892905C (stack); menu FUN_08A1938C, FUN_08A197CC (+0x1540 of a scene object), FUN_08A3D7FC (Records,
+0x2838), FUN_08A5B9D0 / FUN_08A69E28 (Original Quest grids), FUN_08A8799C (main-menu select), FUN_08A89BE4 (stack),
FUN_08A8EAA4 (stack), FUN_08A9A68C (Quick Battle, +0x81D0), FUN_08AB185C (stack, large), FUN_08B2DFB4 (party
setting, +0x70C); FUN_08AF42C4 / FUN_08AF4374 pass their caller's N. The walker's link-play branch has its own
35-entry stack array. **Rows listed today: 31 vanilla + Sora + test fighter = 33.** Owners 35 and 36 still fit the
35-row walk (if the unlock table had room, T5); a 36th row is never walked and a longer walk would overflow the
buffers. Raising N at 14 sites is not enough (4 buffers are on the stack). Cheapest robust fix: the walker becomes a
module function (one stub at its entry) that walks the relocated table and **never writes more than the caller's
35**, plus a module-owned full list for the callers that must show everyone (grid pages, Records, Museum).

## 5. Picture-pack budgets (sizes from the discs, buffers from the load calls)
Each scene loads its packs one by one into a temporary buffer of a fixed size (one immediate per call of
FUN_088D00FC); every pack file must fit (no bounds check, notes/qb-grid-pictures.md). Sizes: clean → P29-roster
(engine + Sora + test fighter; the test fighter adds no pictures).
| scene (group) | buffer | pack that grew for Sora | clean → now (B) | room left (B) | other packs' room |
|---|---|---|---|---|---|
| Quick Battle grid (0x1D) | 0xE1000 = 921,600 | free_battle gim_3 | 725,056 → 822,624 (+97,568) | **98,976** | gim_0 34,064, gim_1 119,312, gim_2 70,544, EN lpk 337,856 |
| main-menu select (0x22) | 0x180000 | upper_chara_select gim_1 | 1,079,888 → 1,166,512 (+86,624) | 406,352 | gim_0 only 24,928 |
| party setting (0x19) | 0xB6800 = 747,520 | party_setting gim_1 | 259,952 → 290,528 (+30,576) | 456,992 | **gim_0 only 2,736** |
| Original Quest (0x1A) | 0x100000 | original_quest gim_3 | 256,768 → 354,432 (+97,664) | 694,144 | gim_0 33,120 |
| Artifacts / network (9) | 0x100000 | network gim_0 | 542,512 → 545,872 (+3,360) | 502,704 | |
| Customization (5), Shop (8) | 0xB6800 | (panel icons) | unchanged | ≥ 197,088 | |
A Sora-sized Quick Battle set is ≈ 96 KB (big art ≈ 67 KB of it). **Quick Battle fits one more set in gim_3 and
about five more spread over its other packs**; then the buffer immediate must grow (one word at the load call, menu
heap headroom = a runtime read) or the scene gets one more pack (its pack list 0x08AA3D38 has no spare entry: move).
Picture ids stay below 0x8000 up to owner 63 (bases 0x700C-0x70D2 + 212 + owner). Separate from the 270-object
picture pool (C6) and from texture memory: all fighters' pictures are resident while the scene is open.

## 6. Save stats sites (S1-S3)
- Init: FUN_088B3224 (block: 19 words, "as" 35 rows + totals, "vs" 35 rows, stage block, one word); the "as" / "vs"
  inits FUN_088B3004 / FUN_088B312C loop 35 rows; totals FUN_088B3060 zeroes the totals row and re-sums rows 0..34.
- Writers after a battle: FUN_08ADCFA0 (battle results; "as" row of the player's owner, "vs" row of the opponent's
  owner, owner bytes at fighter +0x5A4). Readers: Records FUN_08A3F518 (as / vs rows + the 3 × 35 words at
  +0x3B7A4), FUN_088C2A48 (loops over a fixed list of 31 vanilla owners: unaffected).
- So the row address is computed in a handful of places, not behind one getter. **Static cost estimate for
  "owners ≥ 35 elsewhere": ≈ 5-8 sites + the totals loop** (P3.1 counts them exactly).
- Free room for them: a package's friend-card slot holds its record at +0x10C..+0x884 (0x778 B) of a 0x10A8-B card;
  the game never writes a slot at or above the friend-card cap (P2.5), so +0x884..+0x10A8 (2,084 B) and +0..+0x10C
  (268 B) are unused and saved. "as" 200 B + "vs" 48 B + 3 words fit with room to spare. Two records per card do not
  fit (2 × 0x778 + 2 × 248 B > 0x10A8).
- Not checked yet: whether the save blob (0x3ECC8 B) has never-written areas (would spare friend cards), and where
  the item inventory lives (S5).

## 7. Open questions this note leaves for the plan
1. Characters panel locator: how many positions the panel's layout really has (31, or more like the grid's 34)? The
   panel positions sprite `base + owner + 1` at a cell number from 0x08B0121C through FUN_088D3AE8; the parts tables
   are found (face parts at network 0x08A23590, Customization 0x08AEB180, Shop 0x08B1B64C: 32 owner faces each) but the
   locator sequence of the panel root sprite is not resolved yet (needs its sprite id → seq id; a debugger read is
   quickest). Decides "page" vs "a few new cells".
2. Which physical button the Quick Battle / Original Quest scenes read as 0x10000, and for what (§3).
3. The 81 candidate bound sites (§2).
4. Free never-written areas of the save blob, and the item inventory layout (S5).
5. Menu heap headroom with N fighters' pictures resident in Quick Battle (runtime read of the "SYSTEM MEMORY" arena).

## 8. P3.1 census (static, clean images, 2026-10-22)
Method: every "less than 35 / 36" compare with an immediate in the three clean code images, read with ten words of
context (own read-only scratch reader) plus the Ghidra decompile of the containing function (the project's private
decompiles, not in this repository); every table of §1 counted for high-half + low-half address references
in all three images. Scratch scripts only (outside the repo); nothing written. **This is a first pass by code shape:
"owner bound" means the compared value is read from an owner field and the code then indexes a per-owner table or
draws an owner's picture. A runtime breakpoint per site would confirm it; P3.3-P3.7 do that for the sites they change.**

### 8.1 The 81 compares
| class | count | sites (EBOOT / menu / battle) | what it means for owners ≥ 35 |
|---|---|---|---|
| **owner bound** | **34** | EBOOT 088D5688, 088D56FC (FUN_088D5638, owner picture via the picture lookup), 088D5A70 (FUN_088D5A00, same family), 088D6258 (name index: generic since P2.3, reads T7), 089209A0 (FUN_08920978), 08928ED4, 089294B8, 089295A4 (Original Quest party owners before the list builder FUN_0892905C), 089293E8 (OQ has-record, kept by P2.5) · menu 08A1BE74 (network / friend card), 08A4CB10, 08A54028 (OQ slot face), 08A541E8 (OQ full name, T14), 08A6A0C8 (OQ grid result), 08A6A930, 08A6AA68, 08A6ADDC (OQ party), 08A6BF3C, 08A6C098, 08A6C450 (OQ party rows T14), the 5 grid bounds 08A8032C 08A80438 08A804C8 08A816F0 08A81760 (T3), 08AB1CE8 (Quick Battle setup area; also excludes Chaos 23), 08B35E9C, 08B36268, 08B38720, 08B388BC, 08B3A758, 08B3AB08, 08B409A8, 08B41024 (Labyrinth area: the Labyrinth face table T13 is read at 08B3B9C8 / 08B3C7EC / 08B414E4 in the same range) | each refuses or mis-draws an owner ≥ 35; the bound word itself is cheap (installer value, like the P2.7 grid bounds), the table behind it is the real cost (T7, T13, T14, OQ face / pair) |
| **per-owner loop / 35-entry array** | **33** | EBOOT 088A3BBC, 088A3C08, 088A3C78 (voice-file key family, 35 × 12-B entries, T9) · 088B3034, 088B30A8, 088B3154 (stats init / totals, S1 S2) · 088C460C (FUN_088C45BC: loop over the 35 "vs" rows, S2) · 08900A2C, 08901108 (35-byte flag arrays next to the link-play list builder) · 08902780, 089027D4 (FUN_08902734: **S3 = 3 × 35 words + 35 × 0x60-B blocks**, larger than §1 said) · menu 089F4EDC, 089FAC68, 089FC464, 089FC4AC, 089FE95C, 08A050E8 (35-word / 35-u16 arrays in scene objects: copies of the 35-entry fighter lists, T6) · 08A40BC8, 08A425E4, 08A42784 (**36**-word arrays in the Records / collection scene) · 08AE44C8 (Customization, list from FUN_08AF4374 with N = 35) · 08AF3600 (owner loop 0..34 next to the unlock-mask builder) · 08B16BB8, 08B173B4 (Shop: owner loops over the equip mask) · 08B329A0 (party arrange) · battle 08ADC2EC (35 × 5 loop next to the battle-results stats writer) · 08B4B3C8, 08B4B3FC, 08B4B49C, 08B4B7A8, 08B4B7D4, 08B4B808, 08B4BB74 (battle-overlay screen with one entry per owner 0..34 and the owner-mask helper FUN_088C1AE8) | owners ≥ 35 are simply not visited: the array behind each loop must grow or the loop must also visit the package rows |
| not owner | 10 | EBOOT 0893695C, 0893A2A0 (text formatting) · menu 08ACD744, 08ACD768, 08AD6B04, 08AD6DB8 (a 36-slot index split, 12 per group), 08B25768, 08B25FFC (UI element numbers 3..38), 08B3E968 (switch bound) · battle 08A82C84 (value − 4 < 35: a kind range) | none |
| unclear | 4 | EBOOT 0880433C (36-byte clear before main) · menu 08ACC2E4 (count > 35 test) · battle 08B1DCF0 (range 25..34 after a switch), 08B4A334 | check with a breakpoint when P3.3 / P3.8 touch these areas |

### 8.2 References per table (lui + low half, clean images)
| table | refs | sites |
|---|---|---|
| T5 unlock table 0x089D7BE0 | 12 | EBOOT 088D5BA4, 088D5D74, 088D5E3C, 088D5E6C, 088D5E90, 088D5EB4, 088D5F14, 088D5F40, 088D5F9C, 088D5FC0, 088D60E8, 088D6180 (+ 6 to the runtime pointer 0x089D7E78: 08877AC4, 088DFC34, 088DFC4C, 088DFC84, 088E90B0, 088E9C90) |
| T7 scenario names | 3 | EBOOT 08911DBC; menu 08B4E414, 08B4E688 |
| T8 start-preset index | 1 | EBOOT 088B97D8 |
| T9 voice-file keys | 1 | EBOOT 088A3AB0 (+ the 3 loops of §8.1) |
| save owner list (vanilla records) | 2 | EBOOT 088CB23C, 088CB3C0 |
| T10 name keys A / B / C | 1 / 1 / 2 | menu 089E9F20 / 089EA530 / 08B54DFC, 08B55B00 |
| T11 battle name keys | 1 | battle 08AF6D18 |
| T12 Opponent Info names | 2 | battle 08AF90F4, 08AF9DB8 |
| T13 Labyrinth face | 3 | menu 08B3B9C8, 08B3C7EC, 08B414E4 |
| T14 OQ full names / party rows / picker / face handles | 1 / 2 / 1 / 1 | menu 08A541FC / 08A6BF58, 08A6C0B0 / 08A6AB18 / 08A54054 |
| T4 panel owner list / cells / row sizes | 1 / 2 / 5 | menu 08AFF2D8 / 08AFF360, 08AFF448 / 08AFF3AC, 08AFF3CC (×2), 08AFF41C, 08AFF468 |
| T19 EX Mode page | 2 | menu 08B22EF8, 08B230BC |
| T17 / Records icons / party frame / setup frames (clean homes; P2.3 moved the readers to OXT) | 1 / 1 / 1 / 4 | menu 08A32018 / 08A3F580 / 08B2C3C8 / 08AA44DC, 08AA6C24, 08AA6E18, 08AA6E20 |
| T18 Records owner list | 1 | menu 08A3D864 |
**Totals for "pointer with a vanilla default" (plan §3.2 A): T7-T14 = 19 references (≈ 38 words), plus 9 owner
bounds (installer values).** Unlock table: 12 references (P3.4).

### 8.3 Proposed `phase3` field for owner_tables.json (single writer: not edited here)
One value per entry: `fits-63` (nothing to do), `bound` (installer-written bound only), `move` (pointer with a vanilla
default + installer rows), `grow` (our own table: more entries), `list` (full-list consumer), `save` (package card),
`page` (page logic), `limit` (accepted). Proposal: unlock_table move; owner_bit_masks fits-63 (stubs per owner);
name_key_ptrs_eboot move + bound; scenario_names move; start_preset_table move; save_stats_blocks save;
qb_grid_rows / qb_grid_bounds / grid_owner_bounds / grid_cells page; select_panel_list + char_panel_sprites page
(§9.1); labyrinth_face move + bound; records_list / records_icons list + grow; museum_viewer_owners grow;
menu_name_keys move; battle_name_keys move; opp_info_name / battle_names_file move; oq_slot_tables / oq_slot_code
move + bound; title_call grow (strings) + days; ex_mode_page move; jukebox_voice / jukebox_list_code fits-63 (shift
rule) + T9; item_rows save (§9.3); menu_picture_pool engine; qb_pictures installer (buffer value); objentry /
eqpm_presets heap; uicn / ablt_cap fits-63 (installer values); bgm_entry / grwp fits-63; chrp: unknown (loader not
checked yet: P3.3).

## 9. P3.0 — the four open facts (2026-10-22)
### 9.1 Characters panel layout (static, clean dump)
- The panel's cell positions come from **one locator sequence used by all three scenes** (Customization seq 3656,
  Artifacts 8742, Shop 7706 — identical tracks; the sprite right before the 32 face sprites in each scene list).
  Its anims 4 / 5 / 6 have **33 points: 31 face cells + 2 other anchors**. Cells: top row 6 (y 78, x 142-302), two
  rows of 10 (y 117 and 156, x 78-366), bottom row 5 (y 195, x 142-270), exactly the 6 / 10 / 10 / 5 the code table
  0x08B0125C says.
- **No spare cell points** (unlike the grid, which has a 34th). The bottom row has empty room for 5 more cells at the
  same 32-pixel pitch (x 78, 110, 302, 334, 366), but the layout has no point for them.
- Sprites: each scene's sprite list holds exactly 32 face sprites (owners 1..32); in Customization the list end marker
  follows the 32nd. New faces need new sprite entries (list moved or sprites made by the module).
- Runtime look (screens d12, e03): the panel shows 6 / 10 / 10 / 5 with Sora in the last bottom cell; Feral Chaos is
  not shown (known since test 14).
- **Answer:** option A ("spare positions exist") is out. Two real options: **A′** code-placed extra cells in the
  bottom row (positions computed from the existing points, new sprites; up to 36 cells = the 31 vanilla
  fighters incl. Feral Chaos + Sora + 4 more packs) or **B** a panel page (same 31 cells re-textured). The plan's target (13 packages) needs B.

### 9.2 Shoulder buttons (runtime, P29-roster, screens `dumps/screens/p30/`)
| screen | L | R | help bar |
|---|---|---|---|
| Quick Battle 1-on-1 player select (b01-b04) and CPU select (b09-b11) | nothing | nothing | SELECT Set, □ Look, △ Customization |
| Quick Battle Party edit grid (c02-c04; 8th bottom cell = the "back / delete" cell) | nothing | nothing | same |
| main-menu Customization select (d02-d04) | nothing | nothing | SELECT Set, □ Look |
| Original Quest battle-slot grid (g06-g08) | nothing | nothing | SELECT Set, □ Look, △ Customization |
| Characters panel in Equipment (d12-d14) and Shop Buy (e03-e04) | nothing (no tab switch behind it) | nothing | — |
| around them: Equipment (d10) L Abilities / R Accessories; Shop Buy (e02) L/R switch category; OQ editor (g04-g05) L/R switch Basic / Battle & Event tabs | | | |
Not run: the story / Labyrinth party-setting scene (static: its button table has no shoulder buttons), the
Artifacts panel (same panel code as the two tried). **Answer: L and R are free while any grid or the Characters panel
is open; the screens behind them use L/R for tabs, so a page flip must only act while the grid / panel has focus
(it already gets the input exclusively).** The scene tables with 0x10000 (§3) belong to those tab screens.

### 9.3 Save: free space and the item inventory (static)
- **Inventory found:** save base + 0xF6E0 (set up by FUN_088CB210 → FUN_088B8634 / FUN_088B8538): 683 slots × 4 B
  (u16 item id, u8 count, u8 flags), **one slot per item id** (slot i = item row i), then 630 × 4 B, 64 × 4 B,
  50 × 2 B and 2 × 4 B arrays. The 683 ceiling is this array's length. ~16 loops of 683 in EBOOT / menu code walk it.
  A package's own items therefore need slots outside the array (4 B each: they fit the package-card tail) and every
  683-loop / accessor taught about them, or vanilla item ids reused. Cost estimate: 1.5-2 days on top of P3.8.
- **Free space:** Mat's 100 % save blob (P2.5 A1-loaded) has, outside the friend cards, only three long zero runs:
  base + 0x1C4C1 (563 B), + 0x1E64C (1,325 B), + 0x1EC10 (1,317 B). Whose arrays they belong to is unknown, so they are
  not provably free (a fresh save or the code writers would have to prove it). **S2 stays unproven; S1 stands.**
- Package-card evidence: in that save Sora's slot 24 holds his record, then 1,746 zero bytes, then the last 340 B of
  the card still hold bytes from when the slot was a friend card (the save was in the old 25-card state). The tail is
  free but not clean: **set-up must zero it.**

### 9.4 Menu heap (runtime, read only: walk of the game's own arena block list)
| moment | scene heap (arena 0x08C15F80, 7,679 KB) free | largest block |
|---|---|---|
| main menu | 6,523 KB | 6,523 KB |
| Quick Battle player select | 3,607 KB | 3,607 KB |
| main-menu Customization select | 4,560 KB | 4,560 KB |
| Original Quest editor + battle-slot grid | **1,670 KB** | 1,670 KB |
The general arena used by FUN_088820D8 (2,683 KB) is ≈ 97 % used at every moment, but menu pictures do not come from
it. **Answer:** about 96 KB of pictures per fighter per scene; 12 more fighters (≈ 1.15 MB) fit in every scene
measured; the Original Quest editor is the tightest (≈ 0.5 MB left at 13 packages). Per-page picture loading is not
needed for the target.

## 10. What P3.0 / P3.1 change in the plan
- **M2 (page button):** L / R are free on all grids and in the panel → recommend L / R as the page flip, cursor wrap
  at the edges as a second way (no conflict found).
- **M5 (save):** S2 (free space) unproven, S1 (package card) confirmed workable (tail free in the one real save, must
  be zeroed at set-up). S3 block is bigger than first written (3 × 35 words + 35 × 96-B blocks): all fit the 2,084-B
  tail per owner (200 + 48 + 12 + 96 = 356 B).
- **M6 (Characters panel):** no spare layout points → code-placed bottom-row cells (A′: Feral Chaos back + Sora + 4 more packs) or a panel
  page (B, any number). For the 45-owner target: B.
- **M8 (items):** the item ceiling is a save array length → own items for fighters #3+ = package-card item slots +
  ~16 loops; keep "no own items" until a fighter really needs them.
- **Risks:** Original Quest heap is the tightest scene (1.6 MB free with Sora). Census: 34 owner bounds + 33
  per-owner loops; 19 references for the "pointer with a vanilla default" tables.
