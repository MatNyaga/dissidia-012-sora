# S2 — stage package format + a copy-stage test package

Claude (Phase 3 helper), 2026-10-23. Builds on [S1-design.md](S1-design.md) (engine 2.8.7: the stage tables read
through slots 29-32). Mat decided Q-S0-1: copy-style stages first.

## In plain words
- A **stage package** is a small package (manifest `kind: "stage"`) that adds one more Quick Battle stage. A copy
  stage reuses an existing arena: the package says "copy stage X under the new map number N". It ships no game bytes:
  the installer copies the base stage's line of the stage list (mapentry.bin) from the player's own disc.
- The installer then gives the stage the next free place in the Quick Battle stage list and the Original Quest editor
  list. Removing the package removes the stage again; a saved stage choice that no longer exists falls back to
  Random (the game already does that).

## 1. Format
- `manifest.json`: `kind: "stage"`, `requires: engine >= 2.8.7`, layout C, and a `stage` block:
  `map_id` (215..254, unique; allocation space `map_id`), `base_map` (one of the 34 Quick Battle maps), `unlock_flag`
  (-1 = always listed, or a save flag). No registry row, no owner.
- `rows/mapentry.json`: one `grid-id.v1` add on `main.bin!mapentry.bin` keyed by the map id: `raw_from` = the base
  map's clean 92-B row (sha256-guarded), `set` = the new id at +0. The codec inserts it in id order (the game finds
  rows by binary search). (containers.py: mapentry leaf `('grid', 8, 92, (4, '<I'))` + GRID_ID `<I`.)
- Things a copy stage shares with its base: arena files (the stage code string), music (code bit), per-stage save
  stats (code row), the name frame in the stage list, the preview picture, the OQ editor picture and text. A stage
  with its own name / music / stats = S3 (own codes) and later.

## 2. Installer (layoutc -> rostergen -> p33_tables.stage_tables)
Every installed stage gets the next stage bit 34.. in map-id order (row index = bit, no gaps; cell = bit + 1; at most
29 stages) and these records in EXTRA.REG's owner-tables section:
| slot | record |
|---|---|
| 29 QBUNLOCK | rows 0..33 as installed + (bit, unlock flag, map id) per stage + the (-1, 0, 0) end |
| 30 QBDESC (OTB_SELF) | descriptor block 0x5F0 B: desc[0] = {self + 0x2F0, 35 + stages}, desc[1..5] = the vanilla pairs; PREV / PREV2 u16[64] (new cells = 0x708B + the base cell); pointer table {self + 0x170 / 0x1F0 / 0x270}; the 3 cell -> map tables (s16[64], new cells = the map id in all 3 variants); cell rows 64 x 12 (new cell = (cell, base frame, base kind)) |
| 31 MAPENTRY (ZERO) | load buffer 367 x 64 B (255 rows) |
| 32 OQPIC | rows as installed + (map id, base picture, base text) per stage + the (-2, 36, ...) end |
Refused: a stage package on an engine without the stage slots, a map id twice, a base map outside the 34, more than
29 stages.

## 3. Test package
`python3 -I tools/pkg/make_copystage.py --base-map 37 --map-id 215 --out packages/stage-copy-orgs --name "Order's
Sanctuary (copy)"` -> `packages/stage-copy-orgs` (package_sha256 5b43e80f…; VALID; map 215 = copy of map 37
ORG51_EASY, code org50). Registry / tables: owner_tables.json `mapentry`, spaces.json `map_id`.

## 4. Tests
- Static read-back of `dumps/ULUS10566-P41-stage.iso` (engine-2.8.8 + sora-C + testfighter + copy-squall35s +
  copy-zidane36s + stage-copy-orgs): EXTRA.REG records QBUNLOCK 36 rows (row 34 = (34, -1, 215)), QBDESC 380 words
  SELF (desc[0] = self + 0x2F0, 36 cells; cell 35 = (35, frame 23, kind 2), maps 215 x 3, preview 0x7096), MAPENTRY
  367 x 64 ZERO, OQPIC 37 rows ending (215, 12, 25753), (-2, 36, 25777); mapentry.bin 169 rows, sorted, row 215 = row
  37 except the id.
- Host (run_p33_test part 10, mips_emu with the records in RAM as the module puts them): unlock mask bit 34, cell 35
  -> map 215 in all 3 variants, cell 11 -> 37 and cell 12 variant 1 -> 74 as before, preview cell 35 = 0x708B + 11,
  OQ tail, buffer size, a map id twice refused; plant caught.
- Runtime: see §5.

## 5. Runtime (2026-10-24; engine 2.8.8 disc `dumps/ULUS10566-P41-stage.iso` 16d7d3aa…; lock taken / released)
- JIT, Mat's 100 % save (via the base disc): Quick Battle STAGE list 1/36; Left from Random = **36/36 "Order's
  Sanctuary"** with the Order's Sanctuary preview (PREV of the base cell); battle setup in RAM map id **215**; the
  Order's Sanctuary arena loads; Test Squall beat CPU Test Zidane (Minimal 1/9 set and checked on the setup shot);
  the per-stage save row of code org50 (stage block 11) counts it (shared with the base, as designed).
- Fresh save (new game, SAVES=none): the stage list reads 16/16 with the copy last (unlock flag -1), battle on it.
- Strict (release-1.0 save case): battle on the copy stage (map 215), 0 bad memory accesses (logs/X6-strict.log).
- Removing / adding: the minus-36 disc kept the stage (same package), cells unchanged. A disc without the stage
  package (the base disc) was only used to load and autosave; its stage list was not opened at runtime (statically
  it has no stage records, so the slots keep the vanilla 35-cell tables).
- Not run: the Original Quest editor list with the copy (static: row (215, 12, 25753) in OQPIC), the scene-2 preview
  (FUN_08AA9350, PREV2 assumed = scene 1), ad-hoc with a vanilla peer (unsupported), the Vita.

## 6. Original Quest editor + scene-2 preview (2026-10-24)
- Runtime (disc P41-stage, JIT): Create New Quest -> battle rules lists **36 stages**; 36/36 = "Order's Sanctuary"
  with the Order's Sanctuary picture (the copy's OQPIC row (215, 12, 25753)). PASS.
- Scene-2 preview FUN_08AA9350 (callers 0x08AA9AB8 / 0x08AAC5A0): a breakpoint was never hit in the 1-on-1 setup nor
  in the party setup (5 screens walked), so the "scene 2 uses 0x708B too" assumption could not be checked at runtime.
  Engine 2.8.9 removes the assumption: PREV2 holds the base CELL (0..34) and H_PREV2 adds it to the scene's own base
  (layout flag prev2_off; host part 9 checks both scenes). 2.8.7 / 2.8.8 stay as built (frozen).

## 7. S2.1: a copy stage with its own name (2026-10-24)
In plain words: a stage package may carry its own English name. The name is a new text entry; the copied stage row
points at it. The Original Quest editor and the battle loading screen show it; the Quick Battle stage list keeps the
base stage's name picture (that list draws a sprite frame, not text).
- Manifest: `stage.name_text` = text id 75 + (map id - 215) (allocator space stage_name_text 75..114, one per map id).
  make_copystage.py `--name-text "..."` writes the text rows and a mapentry `set` of +0x4A.
- The name group (75 entries, id 63 = "Order's Sanctuary", ids 0-based = entry id + 1 in the u16 group) exists in
  **8 text packs**: mess_pk_chara_select_0 #1, creation_room_0 #2, dungeon_0 #1, loading_0 #3, md_list_0 #3,
  story_mode_0 #11, update_list_0 #1, worldmap_0 #6 (found by scanning every text/EN pack named in the images for the
  group). The first build wrote only md_list / dungeon: the OQ editor (creation_room) showed an EMPTY name for maps
  216 / 217. Fixed: all 8 (notes/dlc.md F36). Ids below a package's own id that no package uses stay empty entries
  (offset 0 = empty text, safe).
- Test package packages/stage-copy-orgs-named (map 216, "Sanctuary of Dawn", 140e25b0…).
- Runtime (disc P42c 093cb0e7…, strict): OQ editor 37/38 = "Sanctuary of Dawn", 38/38 = "Dawn Sanctuary" (S3
  package, also named), 36/38 = "Order's Sanctuary"; battle loading screen "STAGE Dawn Sanctuary". 0 bad accesses.
