# S3 — stages with their own code, music and save stats (as built, engine 2.8.9)

Claude (Phase 3 helper), 2026-10-24. Census: notes/stages/S3-census.md. Builds on S1 (stage tables), S2 (copy-stage
packages), S2.1 (own name).

## In plain words
1. A stage package can now give its stage its own short code (like the game's "org50"). The game finds a stage's
   files, sounds and effects by that code, so the package brings renamed copies of the base stage's files (made from
   the player's own disc at install time, never shipped).
2. The game turns a code into a number for two things: stage music and per-stage save statistics. Engine 2.8.9 reads
   package codes from a small list (directory entry 33): they get numbers 19..30. The number is also the music bit:
   the installer gives the new stage the same music as its base stage.
3. Per-stage statistics: the game never shows them anywhere, so own-code stages keep none (no save change). The same
   fix stops a vanilla bug where an unknown code wrote its stage numbers over fighter 34's statistics.
4. At most 12 own-code stages (music bits 19..30). Codes are 3..5 characters ([a-z][a-z0-9]{2,4}).

## 1. Engine 2.8.9 (EBOOT / battle words, 0 free words used)
- Code lookup FUN_088967E0 rewritten in place (29 words): the 20 vanilla entries first, then the STGCODE list
  ({name pointer, value} pairs, {0, 0} end) from OTP1 entry 33 (default 0x089CAA14 = an empty list). Unknown -> -1.
- Stage-row guard at battle 0x08ADD060 (11 words, B1): the per-stage save row is written only for values 0..18.
- Directory: entry 33 used -> the OTP1 directory (34 entries) is full (S3-census Q-S3-3).
- Module: same code as 2.8.7 (p40) with version 2.8.9 and **OTB_MAX 48** (see §4).

## 2. Package format
- `stage.code` / `stage.base_code` in the manifest (schema: code ^[a-z][a-z0-9]{2,4}$ because `<code>_route` must fit
  the 12-byte row field). make_copystage.py `--code` (needs engine >= 2.8.9).
- Files (target package, table stage_files): map/<c>.gmo and map/<c>.id = `produce: clean_copy` of the base's;
  map/maparc_<c>_1..3.mpk = `produce: stage_rename` (pkgapply.stage_rename: every MPK member name containing the base
  code renamed, nested MPKs too: <c>-effe.mpk, map_se_<c>-msnd.mpk, map_se_<c>_rt.mpk; the map_sound_param.bin code
  row renamed). sha256 / size of the produced bytes in the manifest; the installer checks them.
- mapentry row: copy of the base row with +0x20 code, +0x2A <c>_fobj, +0x38 <c>_route, +0x4C <c> (arr stem) set.
- Installer (layoutc / rostergen): code values 19.. in map-id order (refuse a duplicate, > 12, or engines without
  stage_codes); STGCODE record (SELF flag: name pointers into the record); music: positional.v1 `or` rows set bit v
  in bgm_entry +24 of every row that has the base code's bit (org50 = value 11: rows 62 / 66 / 67).

## 3. Tests
- Host run_p33_test 2.8.9 98/98: part 12 (lookup = vanilla for the 20 codes, package codes -> 19.., unknown -> -1;
  guard: rows only for 0..18), part 10 STGCODE record in RAM, part 1 live_stages (a full stage install: 33 records)
  + records_past_cap + installer refusal; planted bugs caught. 2.8.8 / 2.8.7 92/92 with the new cases.
- Disc dumps/ULUS10566-P42c-codes.iso 093cb0e7… (engine-2.8.9 38a7ee94…, sora-C, testfighter, copy-squall35s,
  copy-zidane36s, stage-copy-orgs, stage-copy-orgs-named 140e25b0…, stage-own-dwn01 e806fd9f…, test-tips-fill
  ea90c353…). Static read-back: the 5 stage files in EXTRA.IDX, maparc members renamed (= stage_rename of the clean
  files), mapentry rows 215-217, names in all 8 packs, bit-19 rows = bit-11 rows.
- Runtime (JIT P42b + strict P42c, lock taken / released): Quick Battle stage 38/38 = map 217: the Order's Sanctuary
  arena loads from the dwn01 files with its stage effects; the lookup returns 19 at the music pool (131 calls); a won
  battle changes no per-stage row and not fighter 34's row (save diff); loading screen "STAGE Dawn Sanctuary";
  strict 0 bad memory accesses.
- Not checked: hearing the music (MUTE=1; the pool's bit test is proven by the lookup value + the bgm rows); a base
  stage with its own controller object (b = 1 rows; org50 is not one); the replay description name (cosmetic,
  S3-census §6).

## 4. Bug found by the runtime test (fixed before freezing)
The first P42 disc booted with the owner tables refused (status otab state -2): 32 slot records + the strings record =
33 > the module's OTB_MAX 32, so the whole section was dropped (every table vanilla, package fighters hidden — safe
fallback, nothing else broke). Host tests never built a section with stages. Fix: p42 OTB_MAX 48; p33 layout
`otb_max` (32 up to 2.8.8, 48 on 2.8.9) and otab_bytes refuses a bigger section (rostergen error = clean install
refusal); host cases live_stages / records_past_cap / installer refusal for every layout. 2.8.7 / 2.8.8 can never
exceed 32 (no STGCODE slot): checked by the same case (32 records accepted). notes/dlc.md F35.

## Open (for Mat)
- Q-S3-1: per-stage statistics for own-code stages: none (built, B1) or keep them in the free heads of friend cards
  23 / 24 (A).
- Q-S3-2: at most 12 own-code stages (bits 19..30); more would share a code (music + stats).

## 5. Engine 2.8.10: package codes act as their base stage (stage behaviour, replay name, rewards) + OTP2
In plain words: some game lookups find "which stage is this" by the stage code: the stage's special behaviour (the
Ω stages' moving / breaking parts), the stage line of a saved replay and the stage's own Battlegen items. A new code
found nothing there. 2.8.10 makes those three lookups treat a package code as its base stage's code. The same
engine adds a second slot directory, so new tables have room again.
- ALIAS (dead EBOOT function FUN_0886F5D4, 38 of 45 words): ALIASCMP(a, b) = the game's case-insensitive compare
  FUN_0893585C on alias(a), alias(b); alias(s) walks the STGCODE list (entry 33) and returns the vanilla code name of
  the base (value word bits 8..15 = the base's index in the vanilla code table 0x089CAA10; the game uses only v & 31
  and v < 19, so the extra bits change nothing else). The three compare calls retargeted (1 word each): battle
  0x08AFFBFC (stage controller FUN_08AFFBA4: 15-name table one00..thn00, only rows with +6 != 0), EBOOT 0x088D5214
  (replay description index FUN_088D51D0), EBOOT 0x088B2460 (per-stage reward record FUN_088B2410, system.bin brwd).
  Without stage packages the list is empty -> the plain compare (host-proven equal to 2.8.9 for every case).
- OTP2 (dead EBOOT function FUN_0886FAC0, 54 words): magic "OTP2", count 30, entries = slots 34..63 (all spare, 0).
  Module p43 (32539105…): otp_ent(slot) reads OTP1 for 0..33 and OTP2 for 34..63 in prepare / publish / stop; a record
  for a slot without an entry = refused section, a spare entry (0) = no default = refused (NO_DIR). p33_tables:
  slot_va() maps slots 34.. into OTP2; the next new table just adds a slot there.
- Dead-code proof (scratch deadfn.py): 17 unreferenced EBOOT functions (no jal / j / data word / lui+addiu /
  lui+ori anywhere, no branch into them from outside); FUN_0886FAC0 / FUN_0886F5D4 / FUN_08870000 (38 words, still
  free) are clean library leftovers (savedata helpers, "ms0:/PSP/SAVEDATA/%s%s"). Runtime: breakpoints on 0x0886FAC0
  and 0x08870000 never hit through boot, menus, 3 battles, replay save / load / playback.
- Tests: host run_p33_test 2.8.10 104/104 (part 13 alias: ALIASCMP, replay index, reward record, controller allocation
  = old without a list, = the base with a list; part 1 otp2_slot34 / otp2_missing / otp2_spare; 2 alias plants).
  Test package packages/stage-own-ocs01 (map 218 = own-code copy of map 4 ONE00 = Old Chaos Shrine (Ω), name "Shrine
  of Dawn", 9bc7a9ca…). make_copystage now sorts files by (target, path) (validator rule; dwn01 happened to be sorted).
- Runtime (disc dumps/ULUS10566-P43-otp2.iso 860a7e83…, JIT + strict): ocs01 battle: ALIASCMP("ocs01", "one00") = 0
  in the controller loop -> one00's controller (case 0, allocation 0x2C), the Ω arena; Opponent Info Battlegen
  "Blackcrystal Sliver … Old Chaos Shrine" (one00's reward list), BGM "FFI - Battle"; replay plays with "STAGE
  Shrine of Dawn". dwn01 battle: Battlegen "Order of Emptiness … Order's Sanctuary" (org50's list), BGM "Cosmos" /
  "DFF - Opening" (bit-19 rows); replay save index 25 (= org50 index 10 + 15; 15 without the alias). Strict battle on
  map 218: 0 bad memory accesses.
- Where the replay "description name" shows: not in the PSP save detail (that holds date / player / time only); the
  replay viewer's loading screen uses the mapentry name (own name). The index is stored in the replay info.
