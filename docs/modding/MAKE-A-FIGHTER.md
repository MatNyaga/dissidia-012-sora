# Make a fighter

What a new fighter package needs today, step by step, as far as the tools are real. Read
[OVERVIEW.md](OVERVIEW.md) first. Terms: [glossary](../learn/GLOSSARY.md#phase-2-engine-and-package-terms).

> **Status 2026-10-22 (end of Phase 2):** a second fighter installs and plays next to Sora with no new fighter
> code. The throw-away **test fighter** (a Cloud copy on owner 34, never released) was installed with Sora and tested
> in the emulator: select, fight, Customization, Original Quest, Labyrinth, save and reload, Sora unchanged
> (`packages/testfighter`, [P2.9-build.md](../../notes/phase2/P2.9-build.md)); with its own CPU AI, an assist and a PP
> Catalog item (`packages/testfighter-2`, [P2.15-shared-tables.md](../../notes/phase2/P2.15-shared-tables.md)). The
> numbers come from the allocator (step 3), the engine checks that its files belong together (roster id, step 6), and
> engine 2.7.0 gives the menus room for a fighter's own pictures (step 5). Both test fighters are the worked examples
> for every step below. A **real** fighter still needs the items under "Known limits" marked "needed before a real
> fighter".
> Status: [ROADMAP.md](../ROADMAP.md).

> **Tools in this repository.** The tools named on this page are in `tools/`. The packages (`packages/`) and the
> test discs are not published. What runs without game files: [REPRODUCIBILITY.md](../REPRODUCIBILITY.md#phase-2-tools).

---

## What a fighter is made of

| part | what | where it goes |
|---|---|---|
| **files** | battle file (`obj/p_<key>.objx`: moves, hits, effects, sounds), models per outfit (`obj/P_<KEY>_1P.gmo` + `.cosx` + `.exex`), voice bank and line list, menu pictures (`.gim`), optional music (`DATA/BGM/*.AT3`) | `files/package/<PACKAGE path>`, `files/iso/<ISO path>` |
| **rows** | small edits inside game files that every fighter shares: ability table, level tables, text lists, model table (`objentry`), CPU AI rows, Museum and PP Catalog rows, voice lists of other fighters | `rows/<owner_tables id>.json` |
| **registry source** | the fighter's numbers and switches: owner, name index, record slot, pictures, feature bits, items, flags, install fields | `registry.json` |
| **manifest** | identity (owner, key, names), `requires` the engine, every number it takes from a shared space, the file list with sha256 | `manifest.json` |

A real example: `packages/sora-C` has 36 rows files (from `ability_text.json` to `vold_lists.json`), a
`registry.json`, and files for models, voices, pictures and three music tracks.

The full checklist of what Sora has (and so what a "full quality" fighter has) is in
[learn/14-dlc-and-more-fighters.md](../learn/14-dlc-and-more-fighters.md) §14.4 and [notes/dlc.md](../../notes/dlc.md) §2.

---

## Step 1: pick the owner number and the key

- **Owner:** only **34** is free (Cosmos's number; Cosmos is never playable). 33 is Sora. The registry checker
  refuses owners above 34 (they need Phase 3 work).
- **Key:** a 6-letter file key, like the game's own (`sev100` = Cloud, `sev120` = Sora). The test fighter uses
  `tst034`. File names follow it: `obj/p_tst034.objx`, `obj/P_TST034_1P.gmo`.
- **Record slot:** fixed by the owner: slot = 57 − owner. Owner 34 → slot index 23 (the 24th friend card's space).
  With Sora and a second fighter, players keep 23 friend cards.

*Real today:* yes (rules enforced by `tools/dlc/registry.py`).

## Step 2: make the files

Start from a vanilla fighter's files and change them. Sora started as a copy of Cloud's files. The methods are in
the learning path: models and animations [chapter 3](../learn/03-model-skeleton-animation.md), moves
[chapter 4](../learn/04-moves-and-combos.md), sounds [chapter 5](../learn/05-sounds-and-voices.md), effects
[chapter 6](../learn/06-visual-effects.md), menus [chapter 8](../learn/08-menus-and-abilities.md).

The file list for a Cloud-based fighter is in [P2.9-testfighter.md](../../notes/phase2/P2.9-testfighter.md) §4.1.

Watch out:
- **Everything with an id clashes when copied.** A copied battle file keeps the source fighter's effect-package id
  and sound-bank ids. Then the copy and the original cannot meet in one battle. Give the copy its own ids (free ones
  are in `tools/dlc/id_spaces.json`) or never test that match-up. Story: [learn/12-lessons-learned.md](../learn/12-lessons-learned.md) §B.
- **Effect files must never grow** and have alignment rules ([learn/06-visual-effects.md](../learn/06-visual-effects.md) §6.4, §6.10).
- **The model has a memory budget** ([learn/03-model-skeleton-animation.md](../learn/03-model-skeleton-animation.md) §3.10).

*Real today:* the methods are proven on Sora. The scripts in `tools/scripts/spot33_*.py` are written for owner 33
and edit a disc, not a package: use them as worked examples, not as a pipeline for a new fighter.

## Step 3: take your numbers

A fighter takes numbers from shared spaces: unlock and purchase flags, model-table ids, effect ids, sound banks,
picture numbers, text entries.

| space | where to look | rule |
|---|---|---|
| flags | `tools/dlc/flag_map.json` | package flags come from the pool **3200-3295** (8 per fighter: fighter #2 = 3200-3207; its Museum / icon "viewed" flags go in the same block). Never use a flag the game itself writes (the map lists them). `python3 -I tools/pkg/allocate.py plan --owner N` picks them for you. |
| model-table (`objentry`) ids | `tools/dlc/id_spaces.json` | free ids below 1338 (Cosmos's rows start at 1338); the test fighter uses 1335-1337 |
| effect ids, sound banks | `tools/dlc/id_spaces.json` | reserved per owner (owner 34: effect package 3147, sound banks from 220000) |
| per-table checklist | `python3 -I tools/dlc/owner_tables.py --owner 34` | prints every per-fighter table and what owner 34 needs there (DATA, ALLOC, FULL, CODE …) |

*Real today:* yes (P2.6, 2026-10-22). The allocator hands out every number from fixed per-owner rules (so a number
never moves when other fighters come and go) and never one the game itself reads, writes, or has switched on in a
100 % save:

```
python3 -I tools/pkg/allocate.py plan --roster packages/sora-C --owner 34 --assist   # your numbers (writes nothing)
python3 -I tools/pkg/allocate.py plan --roster packages/sora-C --owner 34 --assist --json mine.json   # saved as a report
python3 -I tools/pkg/allocate.py check packages/engine packages/sora-C packages/<id> # your package next to Sora
```

`--assist` adds the two assist sound banks; `--unlock-flags N`, `--catalog-new N`, `--museum-viewed N`, `--icons N`,
`--objentry N` ask for more of each (defaults 1, 1, 1, 0, 3). `--roster` names the packages already on the disc
(default: Sora + the test fighter, which holds owner 34). For owner 35 and up the plan is clash-free but lists
**blockers** (tables that end at owner 34, Phase 3); `--strict` turns them into exit code 1. Not handed out yet: CPU AI
ids (brain sets) and assist presets (`eqaa`); reuse a vanilla one, as the test fighter does. Details:
[P2.6-allocator.md](../../notes/phase2/P2.6-allocator.md).

## Step 4: write the registry source

Copy `tools/dlc/registry/testfighter.json` (the tested test fighter; `testfighter-2.json` = the same with an assist
and a PP Catalog item; `test34.json` is the older placeholder kept as a host-test fixture). Every field is a pair
`[value, "where this value comes from"]`, so a reviewer can check it. The groups:

- `row`: owner, `name_index`, `record_slot`, `museum_record`, picture slots, Original Quest name/face/banner,
  `burst_ctl` (which EX Burst controller), `ex_run_mult`, `key`, `features` (the switches, e.g. `PKG_FLAGS`,
  `RECORD_SLOT`; Sora also has the behaviour features).
- `items`: items the fighter owns, their effects.
- `flags`: every flag and its use.
- `install`: what the installer writes into the game's own tables: `objentry_ids`, `unlock_flag`, `seen_flag`,
  `qb_row: "append"` (a new grid row), `title_call {sqe, ddd, days}`, `start_preset`, `jukebox_group`,
  `records_append`, `record_mark`, `picture_owner` (show a vanilla fighter's menu pictures), `assist_picker: "append"`,
  and more.

Check it together with Sora's, so clashes show:

```
python3 -I tools/dlc/registry.py validate tools/dlc/registry/sora.json tools/dlc/registry/testfighter.json
python3 -I tools/dlc/registry.py build tools/dlc/registry/sora.json tools/dlc/registry/testfighter.json -o OUT.EXTRA.REG
python3 -I tools/dlc/registry.py decode OUT.EXTRA.REG
```

Exit code 1 = an error (warnings never fail). `--disc ISO` also checks the values against a disc.

*Real today:* yes. In a format-1.1 package this file becomes the package's `registry.json`.

## Step 5: build the package folder (format 1.1)

```
packages/<id>/
  manifest.json      id, kind "fighter", owner, key, format_version "1.1", requires engine >= 2.5.0,
                     distribution "never-publish-raw", allocations, files, inventory, package_sha256
  registry.json      step 4
  files/package/...  whole files served through EXTRA.IDX
  files/iso/...      loose ISO files (music)
  rows/<id>.json     row edits, one file per shared table, keyed by identity (owner, text entry, model id, picture id)
```

Spec: [PACKAGE-FORMAT.md](../PACKAGE-FORMAT.md) (§1 layout, §2 determinism, §6 allocations, §16 format 1.1 codecs).
Then seal and check:

```
python3 -I tools/pkg/pkgformat.py seal packages/<id>
python3 -I tools/pkg/validate.py --strict packages/engine packages/sora-C packages/<id>
```

`validate.py` with all packages together also checks the cross-package rules: no number taken twice, no file or row
edited twice, no overlapping code edits.

*Real today:* the format, the codecs (`tools/pkg/containers.py`), sealing and validation exist. Two ways a package
was made: Sora's by `tools/pkg/extract.py` (reference disc minus clean disc) + `tools/pkg/pkg11.py convert`; the test
fighter's by a small generator, `tools/pkg/make_testfighter.py`, that writes the 1.1 rows directly. Use it as the
template for a generator of your own. Rules it follows (P2.9-build §3):
- Content you **own** (your art, audio, text) goes in `files/` and `raw` as usual. Content the player **already has**
  (a template copied from a vanilla fighter) is named, not shipped: `produce: "clean_copy"` for files and
  `raw_from` / `old_from` + `set` for rows ([PACKAGE-FORMAT.md](../PACKAGE-FORMAT.md) §16.2).
- **Ability ids carry the owner** (`owner << 8 | index`): when you copy a fighter's rows, remap its ids in ablt
  links, amas, chrl, and give the fighter a start preset with its own owner byte (owner 34: Chaos's unused preset
  78). Otherwise a new save record learns no attacks.
- **Menu pictures:** a menu scene holds at most 270 picture objects on engines up to 2.6.0, and Quick Battle has 2
  free with Sora; one more picture is a crash. Two ways: reuse a vanilla fighter's pictures (registry
  `install.picture_owner`, as the test fighters do), or install with **engine 2.7.0** (`packages/engine-2.7.0`,
  526 objects, P2.14: a test fighter with its own Quick Battle pictures works there). 2.7.0 is built and tested but
  not yet the default `packages/engine` (Mat decides). The next limit is each scene's picture-file buffer (Quick
  Battle: about 5-6 more fighters' pictures).

### Shared tables: CPU AI, assist, PP Catalog item (P2.15)
Three tables hold one entry per fighter and are shared by every package. Write your entries with these codecs
([PACKAGE-FORMAT.md](../PACKAGE-FORMAT.md) §16.4); the installer places them, whatever the package order.
- **CPU AI** (`rows/brai_seco.json`, ns `pkg:battle_non_residing.bin!brai.0`, codec `seco.v1`): at least
  `key.at = "owner:<owner>"` with `raw` = your row of the battle-style → brain-set matrix (40 × s16). Simplest: copy a
  vanilla fighter's row (`raw_from` the clean node: the test fighter uses Cloud's). Own brain sets: `"set:<id>"`
  (brain-set row + its 0x24 rows), spacing / reaction rows `"0xc0:<id>"` / `"0xcc:<id>"`, style groups `"group:<id>"`.
  Your fighter's own AI attack table (`brat`) lives in its battle file.
- **Assist** (`rows/assist_bin.json`, ns `pkg:general_archive/main/main.bin!assist.bin`, codec `assist.v1`):
  `key.at` = owner, `raw` = the 104-byte row (owner at +0, eqaa preset at +4, 4 move records), `fields.actions` = the
  action ids of the records. Also: kind-8 objentry rows (the assist model, ids from the allocator), the assist files
  (`obj/P_<KEY>_nP_A.gmo`, `obj/p_<key>_a.objx`, `voice/EN/battle/voice_P_<KEY>_a_00.scd`) and registry
  **`install.assist_picker: "append"`** — the assist picker only lists owners of a fixed menu table, which has one
  free place (owner 34).
- **PP Catalog item** (`rows/pp_catalog.json`, ns `pkg:update_list_param.bin`, codec `catalog.v1`): `key.at` = the
  save flag the item sets when bought (your unlock flag from the allocator; it also names the item), `raw` = the
  28-byte item, `fields.tab` (0 = Characters) and `fields.after` = the flag of the item it follows. Put the flag and
  a catalog NEW flag (allocator pool 2094-2130) in the registry flags list.
- Example generator: `python3 -I tools/pkg/make_testfighter.py --shared` → `packages/testfighter-2`.
- In battle the assist is called with **L + ○** (Bravery) / **L + □** (HP); R + ○ is not an assist command.

## Step 6: install

Always try `--dry` first (computes everything, writes nothing):

```
python3 -I tools/pkg/install.py dumps/ULUS10566.iso dumps/ULUS10566-mine.iso packages/engine packages/sora-C packages/<id> --layout C --dry
python3 -I tools/pkg/install.py dumps/ULUS10566.iso dumps/ULUS10566-mine.iso packages/engine packages/sora-C packages/<id> --layout C
```

The installer refuses anything but the known clean dump, never overwrites an existing file, and builds the
per-fighter tables for the whole roster from the registry sources.

*Real today:* yes. Engine + Sora (P2.8), engine + Sora + the test fighter (P2.9, `dumps/ULUS10566-P29-roster.iso`),
the same with CPU AI / assist / PP Catalog rows (P2.15, `dumps/ULUS10566-P215-shared.iso`) and on engine 2.7.0 (P2.14,
`dumps/ULUS10566-P214-pool.iso`), each tested in PPSSPP incl. strict mode; the package order does not change the disc.

Engine versions (the `packages/engine*` folders; `packages/engine` is the default):

| engine | what it adds | use it for |
|---|---|---|
| 2.5.0 | the engine as a package | rebuilding the P2.8 discs only |
| 2.5.1 | **visibility gate**: a package fighter is listed only when its registry row exists | rebuilding the P29-gate / P29-test34 discs only |
| 2.6.0 | **roster id**: `EXTRA.REG` (+0x40) and `EXTRA.IDX` (+0x20) carry one fingerprint of the installed packages; if they differ (a file copied from another disc), the engine switches the fighter list off and the game runs as the plain game | rebuilding the P29-roster / P215-shared discs (`packages/engine-2.6.0`) |
| **2.7.0 (default since 2026-10-23)** | 256 more menu picture objects (270 → 526), + everything in 2.6.0 | every new disc (`packages/engine`); a fighter with its own menu pictures needs it |

The installer writes the roster id by itself; you never set it. Files from discs made before 2.6.0 (no id) are
accepted for one release.

## Step 7: test

See [TESTING.md](TESTING.md). In short: a profile file for your disc kind and `run_static.py` (no emulator), then
the emulator steps `runtime_plan.py` prints, with PPSSPP strict mode, then the five-minute check on a PS Vita.
Every menu that shows a fighter is checked with a vanilla fighter on the same screen as a control. In battle an
assist is called with **L + ○** / **L + □** (R + ○ is the summon).

## Step 8: deliver it as a fighter pack (built, not released)

Players never get a package folder (it holds data derived from the game). They get the patch app, which shows a
**"Fighters to add"** checklist and builds the ticked mix from their own clean disc (P2.11, release.json format 3,
[RELEASE-POLICY.md](../RELEASE-POLICY.md) §11). The release maker makes it from the same packages you installed in
step 6, and checks every shipped byte the way release 1.0 was checked:

```
python3 -I tools/pkg/make_pack_release.py dumps/ULUS10566.iso OUT_DIR --engine packages/engine --pack packages/sora-C --pack packages/<id> --version 1.1 --dry
python3 -I tools/pkg/make_pack_release.py dumps/ULUS10566.iso OUT_DIR --engine packages/engine --pack packages/sora-C --pack packages/<id> --version 1.1
sorapatch-cli OUT_DIR --list                                                      # the packs and mixes in it
sorapatch-cli OUT_DIR dumps/ULUS10566.iso --out-dir SCRATCH --packs sora,<id>     # = install.py of the same packages
```

`--dry` prints the plan (packs, mixes, file names, roster ids) and writes nothing; without it the tool builds every
mix with `install.py --layout C`, rebuilds each one from the shipped files and refuses any shipped byte that comes
from the game. It refuses the test fighters (only `--local-test`, never shipped). `sorapatch-cli` is the patch app's
engine on the command line (`tools/installer/`). Today this is built and proven on Mat's machine only; the next
release (1.1, Mat's decision) will be the first one made this way.

---

## Known limits for a second fighter

From [P2.7-capacity.md](../../notes/phase2/P2.7-capacity.md) §3 / §8 and [P2.9-testfighter.md](../../notes/phase2/P2.9-testfighter.md) §4.6.
Mat decided (2026-10-20, question Q-M1) that the test fighter may pass while missing the first five (Records list,
Characters panel, Museum, Jukebox list, Original Quest face); a **real** fighter must have them.

| limit | why | fix |
|---|---|---|
| No line in Museum → Records | the Records list arrays hold the vanilla fighters + Sora | about 40-60 code words + data; needed before a real fighter |
| No Characters panel cell | the panel layout has 31 cells | Phase 3 |
| No Museum character record | the test fighter has none | a real fighter adds its record (package data) |
| No Jukebox entry | the test fighter does not set it | a real fighter sets `install.jukebox_group: true`; the installer checks the list still fits |
| No Original Quest face unless set | needs the OQ icon picture and the `OQ_FACE` feature | the engine allows it for owner 34; a real fighter sets it |
| No EX Mode page in Customization | the EX Mode page table is full | a new home for a 1.1 KB table + about 4 code words; needed before a real fighter |
| **34 grid cells per page** | one page = Sora + one more fighter. With both installed, the team-edit grids drop their "delete" cell. Mat accepted this (2026-10-22). | a second page, Phase 3 |
| **Title-call days** | only days 26 and 31 are free "second days"; fighter #2 takes one | Mat decided (2026-10-22): choose a shared-day table at fighter #3 |
| Start equipment preset | the preset buffer is full; `-1` = empty loadouts, and never use "reset to default" with it | data fix: rewrite Chaos's unused preset 78 |
| Shares Garland's equipment bit | owner 34 maps to Garland's bit in the game's 32-bit masks | handled by the module's item-owner table while `EXTRA.PRX` runs |
| Cosmos in story scenes | the game finds Cosmos's extra files by "owner 34, costume 1" | fix F6 (2 bytes, in the test fighter's package: Cosmos's rows move to costume 15); static check PASS; no story scene with Cosmos's 3D model is known, so the check stays static (Mat, 2026-10-22) |
| **Menu picture pool** | a menu scene loads at most ~270 pictures; Quick Battle has 2 free with Sora | ✅ engine 2.7.0 (P2.14): 526 picture objects; not yet the default engine (Mat decides). Or reuse vanilla pictures (`install.picture_owner`). Next limit: the picture-file buffers (Phase 3) |
| Text tables shared with Sora | ability names, item names, music names, battle subtitles, manual and command-list pages are still `bytes.v1` (one package per table) | identity codecs for them; needed before two packages both add text there |
| CPU random assist | `acas` has no row for owner 34: a CPU never picks the fighter as a random assist | an owner-keyed codec for `acas` |
| CPU AI, assist, PP Catalog item | ✅ fixed 2026-10-22 (P2.15): identity codecs `seco.v1` / `assist.v1` / `catalog.v1` | see "Shared tables" in step 5; the assist picker list has one free place (owner 34) |
| Item ids | the item table stops at 683 | raising it is save-inventory work (separate task) |

## Read next

- How it is checked: [TESTING.md](TESTING.md). How to share and report: [CONTRIBUTING.md](CONTRIBUTING.md).
- The test fighter recipe in full: [P2.9-testfighter.md](../../notes/phase2/P2.9-testfighter.md).
- Lessons every new fighter must respect: [notes/dlc.md](../../notes/dlc.md) §F.
