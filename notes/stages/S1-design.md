# S1 — engine table moves for stage packs (design + first build)

Claude (Phase 3 helper), 2026-10-23. Mat decided Q-S0-1 (stage packs wanted, copy-style stages first: S1 + S2 of
[S0-research.md](S0-research.md) §7). Census of every table reader: S1-census.md (research census, not published: it lists game code).

## In plain words
- The game keeps Quick Battle's stages in six small tables. Each of them ends at the 34 vanilla stages. S1 makes
  the engine read each table through a pointer, so the engine program can hand the game a bigger copy (room for 29
  more stages: 63 in all, the most the stage screen can hold).
- On a disc without stage packs every pointer still points at the game's own table, so nothing changes.
- The stage list file (mapentry.bin) gets a bigger load buffer the same way the fighter list did (objentry, P3.9).
- What S1 does not do: the stage package format and a test copy stage (S2), own stage codes / music bits / save
  rows (S3).

## 1. Decisions (engineering, inside Mat's Q-S0-1)
- **Directory grows to 34 entries** (engine layout 2.8.7) instead of the census's Plan A / Plan B: the 3 spare entries
  (29-31) are not enough for all four moves without a second module feature, and growing the directory is the
  general fix (the next phase needs slots too). ST_VAN, H_PIC2 / H_PIC, OQ_LIST and REC_MARK64 move +8 B (all
  addresses come from p33_tables.use()); ST_VAN then ends exactly at GRD1 (0x089C2140). The module gets OTB_SLOTS 34
  and a 64-bit "slot used" mask (the status word +0x194 keeps slot bits 0..31).
- Slots: **29 QBUNLOCK** (QB stage unlock list, EBOOT 0x089D6F58), **30 QBDESC** (QB stage-list descriptor block:
  cell table, 3 cell -> map id tables, preview ids; menu 0x08AB2344), **31 MAPENTRY** (mapentry load buffer, ZERO
  record 64 x 368 B = 255 rows; static 0x09B49220 = 169 rows), **32 OQPIC** (Original Quest editor stage pictures,
  menu 0x08A58478), 33 spare.
- New module flag **OTB_SELF**: in a stride-4 record, a word 0x4000xxxx becomes "this record's copy + xxxx" (the
  QBDESC block points at its own tables). Slots 29 and 30 are published together or not at all (cells >= 35 would
  index the vanilla 35-row cell table).
- Limits: stage bits 0..62 (the stage list holds 64 bytes, the OQ editor 64 entries) = 34 vanilla + 29; cell =
  bit + 1; map ids 215..254; preview pictures from the group-0x1D pool (>= 0x7101).

## 2. Words (census §1-§7; all old words = clean at every site, none touched by engine 2.8.6)
| table | where | words |
|---|---|---|
| #2 unlock list | EBOOT FUN_088AD574 / 088AD684 / 088AD6D8 lui/addiu -> lui/lw slot 29 | 6 |
| #1 mapentry loader | EBOOT FUN_08897190 rewritten in its 43 words (buffer from slot 31, cut to 169 rows on the static buffer, 255 in the module buffer) | 43 |
| #5 descriptor | menu FUN_08AB0CC8 / 08AB0E30 / 08AB0F80 / 08AB0FB8 -> slot 30 | 8 |
| #6 map tables | menu FUN_08AB1510 / 08AB15EC -> slot 30, table load +0x164 | 6 |
| #8 preview | menu 3 sites -> H_PREV / H_PREV2 (MB spare, 20 words) reading PREV / PREV2 in the QBDESC block | 26 |
| #10 OQ pictures | menu FUN_08A56058 / 08A5627C -> slot 32 | 4 |
| directory | +2 entries; slots 29-32 defaults | 4 |

## 3. First build (2026-10-23) — status: see §4
Engine layout 2.8.7 in tools/pkg/engine/patches/p33_tables.py (stage sites, loader, directory 34), module folder
tools/pkg/engine/extra/p40 (OTB_SLOTS 34, OTB_SELF), host tests (defaults = the old code for every site; copies =
the old code on the bigger tables in place; the loader's static clamp and module buffer). No installer rows yet (S2):
without a stage package the slots keep their defaults.

## 4. Build log
- 2026-10-23: layout 2.8.7 in p33_tables.py (LAYOUTS '2.8.7', ALL_SLOTS + SAVEFN placeholder / QBUNLOCK / QBDESC /
  MAPENTRY / OQPIC, VANILLA_REFS rows for the 9 plain pairs, stage_sites: the 2 pointer-table readers (slot + load
  offset 0x164), 3 preview sites + H_PREV (0x08A865F8) / H_PREV2 (0x08A86620), mapentry_loader (43 words);
  ST_VAN = REC_MARK64 + 64 from use()). Frozen layouts 2.8.0-2.8.6 still reproduce their packages' patch files byte
  for byte. selfcheck PASS (874 changed words vs 2.7.0).
- Module extra/p40 (ENGINE_VERSION 2.8.7, 6738a95c…): OTB_SLOTS 34 with a 2 x u32 slot mask (no libgcc 64-bit
  shifts on the PSP toolchain), OTB_SELF relocation (0x4000xxxx -> the record's copy + xxxx; an offset past the record
  refuses the section), REC_MARK64 / ST_VAN of the statistics function from the directory size. Stack rule PASS.
  packages/engine-2.8.7 c98019f6… (not the default; nothing installs stage rows yet).
- Host (run_p33_test --layout 2.8.7): part 9 (mips_emu): pointer-table reads, both preview scenes = old for cells
  0..34, the QBDESC block for 35..63; mapentry loader 168 / 169 rows = old, 170 rows on the static buffer cut to 169
  (vanilla loaded nothing), module buffer 200 rows whole / 300 cut to 255; 3 plants caught. Part 1 (module C):
  cases live_self (QBDESC block with 4 self-pointers relocated) and self_past_end (refused) + plant "SELF not
  relocated". The 9 plain pairs run in part 2 with the slot defaults (= old code for every input).
- Next (S2): stage package format (mapentry row codec, QBUNLOCK / QBDESC / OQPIC / MAPENTRY records built by the
  installer from the packages, allocator id spaces map id 215..254 / stage bit 34..62 / cell / preview picture),
  a copy-stage test package, then the runtime (63-stage list, OQ editor, loader timing).
- Runtime smoke (strict, `dumps/ULUS10566-P40-stages.iso` c15bea1b…): module 2.8.7 live, directory 34 (entries 28..33 =
  SAVEFN in the module, QBUNLOCK / QBDESC / MAPENTRY / OQPIC defaults, 0), the statistics function published with the
  moved REC_MARK64 / ST_VAN; mapentry loaded by the rewritten loader into the static buffer (168 rows); Quick Battle
  stage list 1/35, Order's Sanctuary 12/35 with its preview picture (H_PREV, cell < 35), Minimal 1/9, battle loaded
  (map id 37), forfeit; 0 bad memory accesses (logs/S6-ppsspp-strict-287.log).
