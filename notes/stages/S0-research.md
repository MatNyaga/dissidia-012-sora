# S0 — Can a new stage be added? (track F10, Claude stage helper, 2026-10-23)

## In plain words (for Mat and other modders)
- **Yes, a new stage slot can be added.** The game keeps its stages in a list file plus a few small tables. All of
  them can take one more stage, some with a small move of a table.
- **A copy of a stage is cheap.** A copy of Order's Sanctuary (Ω) in a 35th Quick Battle slot needs only data changes:
  one new row in the stage list file and about 10 table words. No new game code. A probe disc with exactly that is
  built and **works in the emulator**: the Quick Battle list shows 36 stages, the new one loads and plays
  (`dumps/scratch-f10/ULUS10566-S0-stagecopy.iso`, §6).
- **A truly new stage (its own look) is a big job.** It needs a 3D model (same model format as the fighters, so the
  Sora tools are a start), a collision file whose format nobody has decoded yet, CPU path data, intro camera shots
  and a sound bank. Think weeks, not days (§7).
- **One hard rule for now:** a new stage must reuse one of the game's 19 stage "codes" (the 5-letter names like
  `org50`). The music picker and the save's per-stage stats only know those 19. A stage with its own code needs a
  small engine fix first (§3, item 1).
- **First step:** Mat looks at the probe (§6) and says if a "stage pack" is wanted. Then the engine gets the table
  moves as install-time data (like the fighter rows), and a stage package format (§8).

## 1. "Ends at N stages" table

| # | what | where | today | room | what a new stage needs |
|---|---|---|---|---|---|
| 1 | stage list file (one row per map id) | `general_archive/main/main.bin` member `mapentry.bin`: u32 version 9, u32 count, 92-B rows sorted by id (binary search) | 168 rows, ids 0..214 | loader copies it into a fixed buffer only if size < 0x3CC5 (EBOOT 0x08897190 → buffer 0x09B49220) = **169 rows: exactly ONE free row** | 1 row; a 2nd new stage needs the buffer moved (engine) |
| 2 | Quick Battle stage unlock list (bit, unlock flag, map id) | EBOOT 0x089D6F58, 12-B rows, end row −1 at 0x089D70F0; the next table starts at 0x089D70FC | 34 rows (bits 0..33) | **0 rows** (only 3 readers: 0x088AD574 mask, 0x088AD684 row → map id, 0x088AD6D8 random) | relocate (3 readers) or the probe's run-on trick (§6) |
| 3 | unlocked-stage mask | built by 0x088AD574 | 64 bits | bits 34..62 free | – |
| 4 | random stage (story/menu fallback) | 0x088AD6D8 | counts bits **0..31 only** | bits 32+ never picked (vanilla bits 32/33 = codes twe00 / thn00 are already never picked by this path) | nothing (a new stage is just never a "random" pick here; Quick Battle's own Random uses the full list, §2) |
| 5 | Quick Battle stage cells (cell, name frame, kind) | menu 0x08AB21A0, 12-B rows; pointer + count 35 at menu 0x08AB2344 / 0x08AB2348 | 35 cells (Random + 34) | **0 rows** (the pointer table follows) | relocate (data pointer only, no code) |
| 6 | Quick Battle cell → map id, 3 variants | menu 0x08AB23A0 / 0x08AB23E8 / 0x08AB2430, 36 shorts each | cells 0..34 | **1 spare short each (index 35, today −1)** | write index 35; a 2nd new stage → relocate (pointer table 0x08AB24A8, data) |
| 7 | Quick Battle list buffer | setup object +0x11, 64 bytes per option row | 35 | 63 stages + Random | – |
| 8 | Quick Battle stage preview picture | id = 0x708B + cell (menu FUN_08AA43EC / FUN_08AA46DC) | 0x708B..0x70AD | **0**: 0x70AE..0x70B1 are other 64×64 / 256×256 pictures (free-battle gim_3 idx 47..50) | picture id remap (small menu patch) or the P2.14 pool |
| 9 | Quick Battle stage name | sprite frame = cell row +4 (FUN_08AB1800), frames 0..33 | 34 names | 0 | reuse a name (copy) or a new frame (sequence file edit, not traced) |
| 10 | Original Quest editor stage list | menu FUN_08A563B8 mode 0 = every unlocked row of #2 (+ name text = mapentry +0x4A, group 2); stage picture table menu 0x08A58478 (map id, picture, text), 35 rows, end −2, next table right after | 34 + Random | 0 | without a row: default text 0x64B1 / no picture (cosmetic); relocate for a real picture |
| 11 | stage CODE table (code → bit) | EBOOT 0x089CAA10 {name, bit} × **20** (one00 … vni00; two05 shares value 1 with two00 = 19 distinct values); lookup 0x088967E0 | 19 values | **0**; the lookup scans exactly the 20 entries and returns -1 for an unknown code (corrected 2026-10-24, notes/stages/S3-census.md: no bad read) | reuse a code, or fix the lookup + grow the table (engine, S3) |
| 12 | save: per-stage stats | save +0x12FE8 (struct +0x22FC), 19 rows × 0x2C, indexed by the CODE bit (#11); init loop 0x088B31B4 = 19; writer 0x08ADCFA0 | 19 | 0 (one word, then the next block at save +0x13330) | reuse a code (shares that code's stats row) or save work like F8's packed records |
| 13 | music auto-pick by stage | bgm_entry.bin row +24 = 32-bit stage-CODE mask (bits 0..18 used) | 19 | bits 19..31 free | reuse a code = that stage's music; own code → own bit (notes/music.md) |
| 14 | scenario records (Story, Arcade, Colosseum, Labyrinth battles) | 36-B records, stage = **u8** at +4 (0xFF = none) | map ids ≤ 214 | ids ≤ 254 | only if a mode should use the stage |
| 15 | battle setup | map id = short at 0x09AFDE4C (+2 = BGM) | – | – | – |

Things that do NOT end at the stage count: the stage files are found by name hash (any new name works, like the
fighters' new files), the battle loads by the row's code string, and the unlock flag of a new row can be −1 (always
there) or a free flag from the package flag pool.

## 2. How the game lists stages
- **mapentry.bin rows** (92 B, little-endian): +0 u32 map id; +4 u16 stage index a (0..30 for selectable stages:
  normal and Ω versions; 0xFFFF for story / event maps); +6 u16 b (1 = a normal Quick Battle stage); +8 char[4]
  series (`one`, `cos` …); +0x0C char[20] key (`ORG50`, `ORG51_EASY`, `ORG50_BOTH` …); **+0x20 char[10] stage code**
  = the file stem; +0x2A char[14] `<code>_fobj`; +0x38 char[12] `<code>_route`; +0x44 u16 intro-shot group
  (battle overlay FUN_08B11988 → the `.enc` shots, e.g. 0x100C for ORG50); +0x46 s16 (−1 on Ω rows; read at battle
  start, meaning not traced); +0x48 s16; +0x4A s16 stage name text (group 2/3, e.g. 48 = Order's Sanctuary);
  +0x4C char[16] second stem for the `.arr` file (`org50`, `org50_tutorial`).
- **Kinds of rows** (checked in game, §6.1): the plain rows (ids 4..20; two05 / thr05 are alternates of two00 /
  thr00) are the **Ω versions** (unlock flags 901..915); the `*_EASY` rows (ids 21..37, same code = same files with
  another `_fobj` set) are the **normal versions** (always unlocked, e.g. id 37 `ORG51_EASY` = "Order's Sanctuary",
  id 20 `ORG50` = "Order's Sanctuary (Ω)"), 4 `v*` stages (ids 137..140, flags
  893..896), boss-event rows, 15 `*_BOTH` rows (ids 169..197, same codes; used by other modes, not traced), story
  field maps (`wld*`, `nar*`, `sky*`), Labyrinth rooms (`dun*`). All Ω / BOTH / event rows reuse the 19 codes: **the
  game itself makes "copy stages" this way.**
- **Quick Battle**: unlock list #2 → 64-bit mask → cell list (#5/#7: cell = bit + 1, cell 0 = Random) → map id from
  #6 (variant: 0 normal, 1 Chaos-boss rows, 2 two05/thr05 alternates; chooser menu FUN_08AA54B8). Random (cell 0)
  picks among the listed cells (FUN_08AB1510). Unlock flags: normal versions −1 (always) except one (892), v* 893..896, Ω versions 901..915.
  The setup counter is the cell's list position: "12/35" = cell 11 = map 37 = Order's Sanctuary (org50).
- **Original Quest editor**: its own list from #2 (mode 0) or a fixed list {36, 19} (mode 1, Chaos), pictures #10.
- **Story / Arcade / Colosseum / Labyrinth**: scenario records with a u8 map id; if none, the random path #4.
- **Museum / Records**: no per-stage page found. The save's per-stage stats (#12) are written after each battle,
  but no reader was found in the menu code (grep of the decompiles for the block address).

## 3. How a stage is loaded (battle overlay 0x08B13CA0 / 0x08B13EB4, EBOOT 0x08894xxx)
Files (all in PACKAGE.BIN, found by CRC-32 name hash like every other file):

| file | what | Order's Sanctuary | biggest Quick Battle stage (thn00) |
|---|---|---|---|
| `map/<code>.gmo` | stage model (GMO "OMG.00.1PSP": sky, meshes with UV-scroll, `CA_` / `ID_` / `INS_` parts) | 457,900 | 757,680 |
| `map/<code>.id` | "DES4": named markers (`POS_encount_*`, `POS_finish_00`, `POS_cpu_escape_00..`) + most likely the collision data (not decoded) | 391,608 | 412,028 |
| `map/maparc_<code>_1.mpk` | `<code>_fobj.fobx`, `<code>_route.bin` (CPU paths), `<code>-effe.mpk` (effects), `<code>.enc` (intro shots, notes/voice-and-sound.md), `.fin`, `.arr` files, stage objects (`.gmo` + `.objx`) | 60,016 | 472,320 |
| `map/maparc_<code>_2.mpk` | `map_se_<code>-msnd.mpk` (stage sounds) + `scar_NNN.gim` / `piece_NNN.gim` (break pictures) + shared gims | 501,584 | 526,848 |
| `map/maparc_<code>_3.mpk` | story-mode sound (`map_se_<code>_rt.mpk`) + the same gims | 65,024 | 76,368 |

Quick Battle stages are 1.1-2.25 MB each. The model is loaded into a heap block of its own size; maparc files go
through a load buffer (size limit not measured — keep a new stage's files no bigger than the biggest vanilla one).
Correction for notes/voice-and-sound.md (not edited by me): Order's Sanctuary is code **org50** (both the normal
and the Ω version, confirmed by the battle file log notes/files-loaded-spot33-battle.txt and the probe); org00 is the
`cha` series stage.
Also per code: `map_sound_param.bin` (in battle_non_residing.bin) has a row per code (`snd_%s.scd`).

## 4. Is a stage package possible with today's engine?
- **A copy stage (reuses a code): yes, with install-time data only.** Package = one mapentry row + the rows of
  #2/#5/#6 (+ a picture remap for #8). It fits the engine's model "installer writes table rows" (ENGINE.md
  "In plain English" 1). No module code, no registry lookup at runtime.
- What the engine would need (suggestions for the single writer of the engine / owner_tables.json, not done here):
  1. relocate #2 (EBOOT unlock list) to engine room and point its 3 readers there (3 address loads);
  2. relocate #5 (cell table: one data pointer) and #6 (pointer table 0x08AB24A8: three data pointers) when more than
     one stage is added;
  3. move the mapentry buffer (#1) to a bigger one for more than one new row (2 refs: the size check and the copy);
  4. preview pictures (#8): `id = base + cell` → a remap like Sora's owner−1 remap, or pictures through the P2.14
     pool;
  5. for own codes: fix the 20-entry scan in 0x088967E0 (bound 19, unknown → no stats/music bit) and give new codes
     a stats row (save room as in F8) and a music bit (bits 19..31 free).
- New id spaces for the allocator: map id (215..254 for scenario use, short elsewhere), stage bit (34..62),
  cell (35..63), name frame, preview picture.
- Install layout C can carry it: mapentry row = a `bytes`/row codec on main.bin (like objentry rows), the rest are
  table words with old = clean.

## 5. What a truly new stage needs (beyond a copy)
- **Model**: `map/<code>.gmo` is the same GMO container as the fighters (notes/gmo-format.md). The repo can read GMO
  (`tools/scripts/gmo.py`, `gmo2gltf.py`) and write fighter skins from glTF (`gltf2gmo.py`, Blender → glTF → GMO,
  the path Sora's KH2 model took: `kh2_mdlx2gltf.py` / OpenKH export → Blender → `gltf2gmo.py`). A stage writer is
  NOT there yet: stages are unskinned, many meshes and textures, sky, UV scroll, named parts (`CA_*`, `ID_*`,
  `INS_*`). Estimate 3-5 helper days for a "static meshes + textures" GMO writer, checked by round-tripping
  org50.gmo.
- **Collision + markers**: `map/<code>.id` (DES4) is not decoded. Needs a format study (header offsets 0x3160 /
  0x2C80 / 0x150, then sections) and a writer: 3-6 days, the biggest unknown. Markers (start positions, intro / finish
  points, 23+ CPU escape points) live there too.
- **CPU paths**: `<code>_route.bin`, `<code>_fobj.fobx` — not decoded (1-3 days).
- **Intro / finish shots**: `.enc` partly decoded (notes/voice-and-sound.md), `.fin`, `.arr` not; copying
  Order's Sanctuary's files first is fine for a flat arena.
- **Sound**: `map_se_<code>-msnd.mpk` (a sound bank, `sscf.py` knows SSCF) — copy first.
- **Effects**: `<code>-effe.mpk` — copy or empty (notes/effects-clash.md rules for effect blobs apply).
- **Fan port from KH2** (like Sora): KH2 maps exist in the user's own KH2 files; OpenKH (tools/openkh) can export
  map models; KH2 collision ("coct") would have to be converted to DES4. Same rule as Sora: nothing from either game
  is shipped; the package produces the files from the user's own copies at install time.

## 6. Probe S0 — a copy of Order's Sanctuary (Ω) as a 35th Quick Battle stage
**Disc:** `dumps/scratch-f10/ULUS10566-S0-stagecopy.iso` (chmod 444; sha256 in
`dumps/scratch-f10/ULUS10566-S0-stagecopy.sha256`), built from the CLEAN dump.
**Tools (repo, run from the repo root):**
- `python3 -I tools/stages/s0_stagecopy.py dumps/scratch-f10/ULUS10566-S0-<name>.iso [--dry]` — builds the probe
  (guards: source = the clean dump, sha checked; refuses the clean dump, the oracle, an existing output, an output a
  running PPSSPP has open, any path outside `dumps/scratch-f10/ULUS10566-S0*.iso`; every word checked against its
  clean value). Deterministic: prints the result sha and whether it matches f528f31a….
- `python3 -I tools/stages/s0_check.py ISO` — read-only static check (sector diff vs the clean dump + read-back of
  every changed table).
  Proof 2026-10-23: a rebuild with s0_stagecopy.py into a new scratch file gave the same sha f528f31a… and the same
  s0_check.py output (rebuild deleted afterwards).
No engine, no Sora: a vanilla game + the stage copy.

Changes (data only, "address + what changes"):
1. EBOOT → the plain ELF (`dumps/extracted/EBOOT.elf`, as `eboot_plain.py` does, without its owner-33 row).
2. EBOOT 0x089D70F0 (end row of #2): (−1, 0, 0) → (34, −1, 215) = stage bit 34, always unlocked, map id 215.
   **Probe-only trick:** the readers then run on into the next table (0x089D70FC, rows with bits 0..2 that are
   already always unlocked) and stop at its end row. Checked: the mask does not change for bits 0..2, the Original
   Quest list skips those rows (bits 35..37 are 0), random uses bits 0..31 only. A package must relocate instead.
3. EBOOT dead range 0x089C1C9C (ENGINE.md §1, proven dead): a 36-row copy of the cell table #5 with row 35 =
   (35, name frame 11 = Order's Sanctuary's, kind 2).
4. Menu 0x08AB2344: cell table pointer 0x08AB21A0 → 0x089C1C9C; 0x08AB2348: count 35 → 36.
5. Menu 0x08AB23E6 / 0x08AB242E / 0x08AB2476 (index 35 of the three #6 tables): −1 → 215.
6. mapentry.bin: count 168 → 169, new last row = row id 20 (ORG50 = Order's Sanctuary (Ω)) with id 215
   (15,556 B < 0x3CC5).

**Static check (PASS):** sector diff vs the clean dump = exactly the SYSDIR directory record, the EBOOT, the
PACKAGE_INFO sector of main.bin's size, two menu-overlay sectors and main.bin (from mapentry.bin on, members after
it shifted; every other member byte-identical). Read back: unlock rows 33..38, cell rows 0/30/34/35, pointer +
count, the three index-35 shorts = 215, mapentry 169 rows, row 215 = row 20 except the id.

**Expected in game:** Quick Battle setup STAGE counter "x/36"; cell 36/36 shows the name "Order's Sanctuary" and a
wrong preview picture (0x70AE = some other 64×64 picture, #8); the battle loads Order's Sanctuary with map id 215 in
the battle setup (0x09AFDE4C).

sha256 f528f31a302c3f0c1dba8728cb882a00879ee3e5f29b1da74fcf3119bcac7c03.

### 6.1 Runtime (PASS, 2026-10-23 ~06:42-06:52 UTC)
PPSSPP (JIT, MUTE=1, disposable profile via launch_isolated.sh, port 41362, copies of the p29-mat-copy saves,
100 % save slot; lock dumps/.emu-lock taken and released; my PID closed by PID). Screens in
`dumps/screens/s0-stage/`.
- Setup screen: STAGE counter **1/36** (vanilla 1/35). Left from Random → **"Order's Sanctuary (Ω)" 36/36** = the new
  cell; preview box empty (picture 0x70AE does not draw there: cosmetic, as expected) (`setup1.png`).
- Probe battle: setup shot `probe-setup.png` = STAGE 36/36 + STRENGTH (CPU) **Minimal 1/9** set explicitly; Lightning
  vs CPU Lightning. Battle setup in RAM: **map id 215** (0x09AFDE4C), mapentry buffer 0x09B49220 = 169 rows. The
  Order's Sanctuary (Ω) arena loaded and the fight ran 20+ s, forfeit → post-battle menu → setup (the setup kept cell
  36) (`probe-battle*.png`, `post.png`, `setup-back.png`).
- Control battle: STAGE Order's Sanctuary **12/36** (vanilla cells keep their positions) + Minimal 1/9 set explicitly
  (`control-setup.png`), map id 37, battle ran 15+ s (`control-battle*.png`).
- PPSSPP log: 0 "Invalid memory" / bad-memory lines over the whole session.
- Not checked at runtime: Original Quest editor list (static: the stage appears there with the copied name text and
  the default picture), replays, ad-hoc, strict/interpreter mode, Vita.

**Result: a new stage slot works with data-only changes.** The game lists it, saves the choice, loads it by the
new map id and plays it like the original.

## 7. Plan and costs (helper days)
| step | what | cost | risk |
|---|---|---|---|
| S0 | this research + copy probe (runtime PASS) | 1 (done) | – |
| S1 | engine: relocate #2, #5, #6 (pointers), #1 buffer; picture remap #8; allocator id spaces (map id, stage bit, cell, picture) | 2-3 | menu regression (the QB setup + OQ editor lists) |
| S2 | stage package format `stage.v1` (mapentry row codec, rows, name/picture) + a copy-stage test package (Ω-style: same code, other name) | 1-2 | low |
| S3 | own stage codes: fix the code lookup, code table room, music bit, save stats row | 2-3 | save layout (F8-style work) |
| S4 | GMO stage writer (static meshes + textures), round-trip org50 | 3-5 | medium |
| S5 | DES4 `.id` collision + markers: decode + writer | 3-6 | high (unknown format) |
| S6 | route / fobx / enc / fin / arr: decode or copy | 2-4 | medium |
| S7 | first real fan stage (e.g. a KH2 arena), runtime tuning (camera, walls, CPU paths) | 5-10 | high |
A "copy stage" product (S1 + S2) ≈ 3-5 days. A truly new stage ≈ 4-6 weeks of helper time on top.

## 8. Questions for Mat
**DECIDED 2026-10-23 (Mat): yes to the recommendations.** Q-S0-1: stage packs are wanted; start with copy-style stages (an
existing stage base with its own name and music), S1 + S2 in §7. Q-S0-2: no fan-made stage chosen yet (later). Q-S0-3:
keep the probe disc for now.

- Q-S0-1: Is a new stage wanted as a product (a "stage pack"), or was this a "can it be done" question? If wanted:
  start with S1 + S2 (copy-style stages: an existing stage with another name / music), or go straight for a fan-made
  stage (S4-S7)?
- Q-S0-2: If a fan-made stage: which one (e.g. a KH2 place like Hollow Bastion / Twilight Town / the Dive to the
  Heart)? That decides how much of S4-S6 is needed (a flat arena is far less work than a big multi-level map).
- Q-S0-3: OK to keep the probe disc only as a scratch file (not released, deleted after Mat has seen it)?

## Sources
the EBOOT decompile (local, never published): FUN_08897190 (mapentry loader), FUN_0889716C (lookup by id), FUN_088AD574 /
FUN_088AD684 / FUN_088AD6D8 (unlock list), FUN_088967E0 (code lookup), FUN_08896854 (map_sound_param),
FUN_088B3224 / FUN_088B31B4 (save stats init), FUN_08ADCFA0 / FUN_08ADD2A4 (stats writers), FUN_08B13CA0 /
FUN_08B13EB4 (maparc loads), FUN_0888B544 + notes/music.md (music). The menu-overlay decompile (local):
FUN_08AB0CC8 / FUN_08AB1030 / FUN_08AB1510 / FUN_08AB1800 (QB stage list), FUN_08AA43EC (preview), FUN_08A563B8
(OQ list). Tables dumped from `dumps/extracted/EBOOT.elf` and `OVL_MENU_APP.ELF` (clean); files from the clean dump.
