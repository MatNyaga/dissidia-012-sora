# Roadmap: every phase on one page

Status on 2026-10-22 (a few lines 2026-10-23). Sources: [PHASE2-PLAN.md](PHASE2-PLAN.md) §5, the phase notes in
[notes/phase2/](../notes/phase2/), and the project's work log. If this page and a phase note disagree, the note is
newer.

**Legend:** ✅ done · 🔧 in progress · 📋 planned · ⚠ done with an open part (named)

Words: an **owner** is the game's fighter number (Sora = 33). A **package** is a folder with everything one fighter
(or the engine) adds to the clean game. The **engine** is the one-time change to the game that lets packages work.
The **oracle** is the frozen reference disc every Phase 2 disc is compared with. More: [glossary](learn/GLOSSARY.md).

```mermaid
flowchart LR
    P0["Phase 0: probes ✅"] --> P1["Phase 1: Sora as a package, release 1.0 ✅"]
    P1 --> P2["Phase 2: the engine ⚠ nearly finished"]
    P2 --> F["New real fighters 📋"]
    P2 --> P3["Phase 3: grid page 2 📋"]
    P3 --> P4["Phase 4: Memory Stick DLC, optional 📋"]
```

---

## Phase 0: probes (✅ 2026-10-18)

Cheap, safe tests to answer "can new fighters be packages?" before building anything.
The Phase 0 plan and its result notes stay in the private working project; the findings are summed up in
[notes/dlc.md](../notes/dlc.md) (background research and lessons) and [learn/14-dlc-and-more-fighters.md](learn/14-dlc-and-more-fighters.md).

| task | in one line | status |
|---|---|---|
| P0.1 | A PSP C compiler works (pspdev, in a container). | ✅ |
| P0.2 | Our own code module loads at boot through the game's own module loader. | ✅ (PPSSPP; later also on the Vita) |
| P0.3 | How much free memory the module gets (largest free block 247,040 bytes after boot). | ✅ |
| P0.4 | Owner 34 is usable like 33 (only Cosmos's model id 1338 collides). | ✅ static |
| P0.5 | The character grid has 34 cells per page, so exactly one more fighter fits. | ✅ |
| P0.6 | The game can read a plain (not encrypted) DLC file from the Memory Stick. | ⚠ stage A on PPSSPP; stage B and real PSP open |
| P0.7 | Our own file list (`EXTRA.IDX`) answers file lookups first: the disc's full file list is no longer a wall. | ✅ |
| P0.8 | Every per-fighter table in the game written down as data (`tools/dlc/owner_tables.json`, 89 entries then, 112 today). | ✅ |
| P0.9 | The game's Data Install is a cache, not a delivery route; installer options studied. | ✅ static |

## Phase 1: Sora as a package, one installer, release 1.0 (✅ released 2026-10-20)

Sora's ~65 build scripts became one package plus one installer, and the release became a patch app.
The Phase 1 plan and its result notes stay in the private working project. How 1.0 shipped: [notes/release-1.0-lessons.md](../notes/release-1.0-lessons.md). Policy: [RELEASE-POLICY.md](RELEASE-POLICY.md).

| task | in one line | status |
|---|---|---|
| P1.0 | Freeze a reference build of Sora (built twice, same bytes). | ✅ |
| P1.1 | The package format: [PACKAGE-FORMAT.md](PACKAGE-FORMAT.md) v1.0 + checker `tools/pkg/validate.py`. | ✅ |
| P1.2 | Extractor: reference build minus clean disc = Sora's package (`tools/pkg/extract.py`). | ✅ |
| P1.3 | Installer, layout A (Sora's files in the game's own file list). | ✅ |
| P1.4 | Production `EXTRA.PRX`: file lookup through `EXTRA.IDX` ([ENGINE.md](ENGINE.md)). | ✅ |
| P1.5 | Layout B: the game's file list stays clean; the release layout. | ✅ |
| P1.6 | Equivalence checker: do two discs give the game the same bytes? (`tools/pkg/equiv.py`) | ✅ |
| P1.7 | Runtime check of layout B. | ⚠ PPSSPP strict smoke and Vita checks passed for the release; real PSP open |
| P1.8 | Release identity: no change to the game's title, disc code or save id. | ✅ decided |
| P1.9 | Release delta: one VCDIFF patch + `release.json` (`tools/pkg/make_release.py`). | ✅ |
| P1.10 | Player patch app for Windows, macOS, Linux ([INSTALLER-TECH.md](INSTALLER-TECH.md), [INSTALLER-UX.md](INSTALLER-UX.md)); source: <https://github.com/MatNyaga/sora-fan-patch>. | ✅ shipped with 1.0 |
| P1.11 | Docs. | ✅ via the public docs rewrite (2026-10-20) and this docs layer |

After 1.0: a **1.0.1 candidate** (Sora's name on Quick Battle "Opponent Info") is built, not released.

### What was checked for 1.0

On release-candidate builds in PPSSPP, using copies of a fresh save and a 100 % save:

- Buying Sora in the PP Catalog, his NEW tag, and the KH2 icons, avatar and music purchases (they no longer clash
  with flags the game uses for level rewards).
- Saves: Sora's record takes friend card slot 25. On a save that already holds 25 cards, the oldest unlocked card
  makes room, the same way the game handles a new card. Sora's level and progress survive saving and reloading.
- Moves on old saves: a one-time catch-up gives Sora every move his level already earned.
- Battles in Quick Battle, Arcade and Labyrinth, mirror matches, and CPU Sora at maximum strength.
- EX Mode ending and clean-up between rounds; replays.
- Menus: Equipment and Optimize, the Characters panel, Records, the Museum viewer with all six outfits,
  and the Jukebox (Sora's voice set and music only show once bought; vs Sora uses the stage music if the KH2 tracks
  aren't bought).
- Original Quest: create, test, save, load, play, forfeit, retry and return; Sora's slot face, name and banner are
  correct.
- Friend cards and ghosts with Sora; Sora as an assist; Data Install on the release layout.
- The patch app on Linux: real-window runs produce the exact expected file and handle every error case.

On a **PS Vita with Adrenaline**: boot, character select, Sora battles, EX Mode, winning and returning to the menu,
Data Install and Sora as an assist all pass. An early crash in every Sora battle on the Vita (a missing Sora row in a
game table that the emulator ignored) was found and fixed this way.

### How 1.0 shipped (20 October 2026)

1. **Release candidate 3** became release 1.0: a clean build with the latest fixes (the Vita crash fix, Original
   Quest menu fixes and faster menus on the Vita).
2. **Patch app** for Windows, macOS and Linux, on the
   [releases page](https://github.com/MatNyaga/sora-fan-patch/releases).
3. **Project page:** <https://matnyaga.github.io/sora-fan-patch/>.
4. This research repository was refreshed with the newer tools (and, on 22 October, with the docs for modders and the
   research notes).

### Known issues in 1.0

- In Quick Battle, "Opponent Info" shows no name for Sora (cosmetic; fixed in the 1.0.1 candidate, not released yet).
- On a Vita, menus can feel a little slower than in the original game. Release 1.0 keeps menus at the higher
  CPU speed (`tools/scripts/spot33_menuclock.py`), which is much better in testing.
- Some old Adrenaline game plugins stop the game from starting; turn game plugins off.
- A real PSP has not been tested. It will need custom firmware.
- Not covered yet: Chaos's round-specific lines, Aerith-assist lines and Cosmos story scenes keep the game's
  normal behaviour.
- Playing online or ad hoc with someone who doesn't have the same mod is not supported.

## Phase 2: the generic fighter engine (⚠ nearly finished, 2026-10-22)

Turn the 86 "owner 33 = Sora" places into one generic engine, then prove it twice: Sora rebuilt on the engine must
behave exactly like the release, and a throw-away test fighter on owner 34 must work with no new fighter code.
Plan: [PHASE2-PLAN.md](PHASE2-PLAN.md). Guide for helpers: [PHASE2-START.md](PHASE2-START.md).
How it works, as a learning chapter: [learn/15-engine-and-registry.md](learn/15-engine-and-registry.md).
Notes: [notes/phase2/](../notes/phase2/). Picture: [modding/OVERVIEW.md](modding/OVERVIEW.md).

**Phase 2 status (2026-10-23): both proofs pass in PPSSPP.** Sora on the engine = the release in every byte the game
reads, and the owner-34 test fighter installs next to Sora, plays, saves and reloads with no fighter code. Still open:
only the PS Vita run of an engine disc (P2.12, Mat). Mat's three choices are made (engine 2.7.0 is the default, it
keeps its 256 extra picture objects, Sora's tables move to the new codecs at his next package version). The outside
review of the engine interface is skipped as a gate; its questions wait on the project's internal review list.
What comes after Phase 2 is planned in the project's (private) future plan. Exit checklist:
[PHASE2-PLAN.md "Exit criteria"](PHASE2-PLAN.md#exit-criteria).

Engine versions (each a package folder; `packages/engine` is the default):

| engine | adds | folder |
|---|---|---|
| 2.5.0 | the engine as a package (P2.8) | `packages/engine-2.5.0` |
| 2.5.1 | hides a package fighter whose registry row is missing (visibility gate, E6) | `packages/engine-2.5.1` |
| 2.6.0 | **roster id**: the two engine files must belong to the same set of packages (E7) | `packages/engine-2.6.0` (the default 2026-10-22 to 10-23) |
| **2.7.0** | **256 more menu picture objects (270 → 526)** | **`packages/engine` (default since 2026-10-23)** = `packages/engine-2.7.0` |
| 2.8.0 | Phase 3: the per-fighter tables hold 64 fighters (pointer slots; P3.3) | `packages/engine-2.8.0` (built 2026-10-23, not the default, still growing with Phase 3) |

| task | in one line | status |
|---|---|---|
| P2.0 | Freeze the oracle disc and list every owner-33 place from the bytes (86 places). | ✅ 2026-10-20 |
| P2.1 | Engine interface: registry row layout, stub table, feature ids ([ENGINE.md](ENGINE.md)). | ✅ built and used since 2026-10-20 (Codex review: on the project's internal review list for later, Mat 2026-10-23) |
| P2.2 | Registry builder and checker (`tools/dlc/registry.py`). | ✅ 2026-10-19 |
| P2.3 | Lookups (names, pictures, Museum, Original Quest face, unlock gates) through per-fighter tables the installer writes. | ✅ 2026-10-21 |
| P2.4 | Sora's behaviour in C inside `EXTRA.PRX`: EX run speed, Trinity Limit, Reflect guard, item effects, item menus. | ✅ 2026-10-21 (also on the Vita) |
| P2.5 | Save records for any package fighter: record slot = 57 − owner, one migration for all. | ✅ 2026-10-22 |
| P2.6 | Number allocator `tools/pkg/allocate.py`: flags, model ids, sound banks, save slot for each fighter, never a number the game uses ([note](../notes/phase2/P2.6-allocator.md)). Flag pool 3200-3295 = 12 fighters (Mat, 2026-10-22). | ✅ 2026-10-22 |
| P2.7 | Shared capacity: grid rows moved to room for a 34th cell, one generic writer for every installer number, title call generated. | ✅ 2026-10-22 |
| P2.8 | Sora as package #1 on the engine: engine package, format 1.1, installer layout C ([note](../notes/phase2/P2.8-build.md)). | ✅ 2026-10-22 |
| P2.9 | Test fighter on owner 34 (a Cloud copy, never released), visibility gate (E6) and roster id (E7, engine 2.6.0) ([note](../notes/phase2/P2.9-build.md), [E7](../notes/phase2/P2.9b-roster.md)). | ✅ 2026-10-22 (Cosmos story scene: static check only, Mat's decision) |
| P2.10 | Acceptance list + test kit ([PACKAGE-ACCEPTANCE.md](PACKAGE-ACCEPTANCE.md), `tools/qa/acceptance/`); runtime dry run on the Sora + test fighter disc: 31 PASS, 0 partial, 0 FAIL, 1 N/A ([note](../notes/phase2/P2.10-runtime-dryrun.md)). | ✅ 2026-10-22; B7 assist re-run with the right buttons (L + ○ / L + □; R + ○ is the summon): Sora as an assist and Sora with a vanilla assist both called in battle |
| P2.11 | Delivery: one patch app with a fighter-pack checklist, all from the player's clean disc (release.json format 3, `tools/pkg/make_pack_release.py`; [note](../notes/phase2/P2.11-delivery.md)). Next release = 1.1 (Mat). | ✅ built and proven locally 2026-10-22; not released |
| P2.12 | Real-hardware gate on Mat's PS Vita ([TEST-ON-VITA.md](TEST-ON-VITA.md)). | ⚠ release 1.0 and the P2.4 disc pass; an engine (layout C) disc is next (Mat) |
| P2.13 | Docs for modders: [README](../README.md), this page, [modding/](modding/OVERVIEW.md), [learn chapter 15](learn/15-engine-and-registry.md), glossary, `owner_tables.json` done / pending marks. | ✅ 2026-10-22 |
| P2.14 | Bigger menu picture pool (engine 2.7.0): a fighter with its own menu pictures no longer crashes Quick Battle ([note](../notes/phase2/P2.14-picture-pool.md)). | ✅ 2026-10-22 (default engine since 2026-10-23) |
| P2.15 | Shared tables: several packages can add CPU AI, an assist and a PP Catalog item (codecs `seco.v1`, `assist.v1`, `catalog.v1`; [note](../notes/phase2/P2.15-shared-tables.md)). | ✅ 2026-10-22 |

Found on the way (P2.15): in battle an assist is called with **L + ○** (Bravery attack) or **L + □** (HP attack).
R + ○ is the summon command. Older tests that pressed R + ○ never saw an assist.

## New real fighters (📋 after Phase 2)

The real fighter #2 is **Riku** (Mat, 2026-10-23), "the plan at the end"; [notes/dlc.md](../notes/dlc.md) §4.2 costs him. Until then, test fighters copied from vanilla fighters (the project's future plan, track F7a). With the engine, a new
fighter is mostly art and sound work: model, animations, effects, voices. Done on the engine side in Phase 2 for
fighter #2: the picture pool (P2.14, engine 2.7.0) and the shared CPU AI / assist / PP Catalog tables (P2.15).
Still needed before a real fighter #2, from [P2.7-capacity.md](../notes/phase2/P2.7-capacity.md) §3 and the
P2.15 note §7:

- a line in the Records list (about 40-60 code words plus data),
- its own EX Mode page in Customization (a new home for a 1.1 KB table),
- a start-equipment preset (data only: an unused Chaos preset can be rewritten),
- a Jukebox entry (a registry flag) and a title-call day (days 26 and 31 are free),
- identity codecs for the string tables that one package at a time may still edit (ability names, item names,
  music names, battle subtitles, manual and command-list pages), so two fighters can both add text there,
- a CPU random-assist row (`acas`) and allocator rules for CPU AI ids and assist presets,
- the menu picture-file buffers: Quick Battle has room for about 5-6 more fighters' pictures (Phase 3 P3.9).

Each table's state after Phase 2 is written in `tools/dlc/owner_tables.json` (field `phase2_status`: done or pending,
the task and the note). How to make a fighter, as far as it works today:
[modding/MAKE-A-FIGHTER.md](modding/MAKE-A-FIGHTER.md).

## Phase 3: a second grid page, more than 34 cells (📋)

Today each character grid page has 34 cells: Sora plus one more fighter. More fighters need an L/R page on the
select screens, and the Characters panel (31 layout cells) needs a new layout. Owners 35 and up also need save and
table work. Plan: [PHASE3-PLAN.md](PHASE3-PLAN.md) (2026-10-22, static research:
[notes/phase3/P3-research.md](../notes/phase3/P3-research.md)): about 25 tables end at owner 34, the game's
"who is unlocked" lists hold 35 entries, the save's battle statistics stop at 34 (owners 35+ go into their pack's
friend-card space, the save keeps its size), and menu pictures have a size budget. Tasks P3.0-P3.10, about 12-17
helper days for owners up to 45 (7-9 for owners 35-36 only); the old 2-5 day guess counted only the grid page.
Nothing built; fighter #2 (owner 34) does not need it. Mat decided plan §8 M1-M9 on 2026-10-22 (all as
recommended: owners up to 45, L / R page flip, saves in the pack's own friend card, build when fighter #3 is planned).
Its Phase 2 prerequisites (the picture pool, the shared-table codecs) were built the same day (P2.14, P2.15).

| task | in one line | status |
|---|---|---|
| P3.0 | Open facts: Characters-panel layout positions, what L/R do on each grid screen, free save space + item inventory, menu heap. | ✅ 2026-10-22: panel has 31 cell points and no spare; L/R free on every grid and in the panel; item ceiling = the save inventory's length, no provably free save space (package card stays the plan); Original Quest is the tightest menu heap (1.6 MB free) |
| P3.1 | Census: classify the 81 candidate "owner < 35" checks and every reference to the tables that end at 34. | ✅ first pass 2026-10-22: 34 owner bounds, 33 per-owner loops, 10 other, 4 unclear ([P3-research §8](../notes/phase3/P3-research.md)) |
| P3.2 | Owner numbers up to 45 in the pack tools; each missing Phase 3 step named when a pack asks for 35+. | ✅ 2026-10-23 ([note](../notes/phase3/P3.2-owner-range.md)) |
| P3.3 | The ~20 per-fighter tables that ended at 34 / 35 hold 64 fighters (engine 2.8.0); nothing changes for Sora and the test fighter. | ✅ 2026-10-23 built + host + PPSSPP incl. strict ([note](../notes/phase3/P3.3-tables64.md)) |
| P3.4-P3.10 | Unlock table + full list, grid page 2, Characters panel, menu lists, save v2, capacity, acceptance + Vita. | 📋 |

## New stages (💭 research, Mat 2026-10-23)

Can a new stage be added? Research first (the project's future plan, track F10): how stages are listed and loaded,
what ends at today's stage count, and a probe with one copied stage.

## Phase 4: Memory Stick drop-in DLC (📋 optional)

Load packages at boot from the Memory Stick and merge their tables in memory, instead of installing them into the
ISO. Possible (P0.6 proved the game reads plain DLC files), but it adds runtime risk for little gain over "install a
package with a tool" ([notes/dlc.md](../notes/dlc.md) §3.2, §4.1). Only after the engine is finished.

## Far future: small leftovers (💭 idea, Mat 2026-10-23)

- **Records rank badges 33+.** The game only has rank-badge art up to 32. For now ranks 33 and up show **no number**
  (Mat 2026-10-23). Far future: add badge art (or a drawn number) for ranks 33-61.
- **Own items for fighters #3+.** Item ids are almost full (1 left, for Riku). For now fighters #3+ use the game's
  existing items (Mat 2026-10-23, M8). Far future: make room for more item ids (save inventory + ≈ 16 inventory
  loops, ≈ 1.5-2 days; [PHASE3-PLAN.md](PHASE3-PLAN.md) §8 M8).

## Future, future: more than 12 new fighters (💭 idea, Mat 2026-10-23)

Phase 3 aims for 12 new fighters next to Sora (owners 34-45). That number is a safe target, not a wall in the game.
Going past it needs new room for three things ([PHASE3-PLAN.md](PHASE3-PLAN.md) §2, §8 M1):
- **Unlock flags.** Each fighter needs an 8-flag unlock block in the save. The free pool 3200-3295 holds exactly 12;
  the game itself uses flags right after it (3311 and up), so more fighters need a new free flag range.
- **Friend cards.** Each package fighter keeps its record in one friend-card slot (`57 − owner`), so every new fighter
  takes a slot away from real friend cards. More fighters need a new place for that data.
- **Menu picture files.** The picture-file buffers fit about 12 more fighters; the Original Quest editor is the tightest.

The final ceiling is **61 owners** (Sora + 28 new fighters; Mat 2026-10-23, Q-P38-1 (a): the packed save keeps every statistic, 2,460 B per owner, and 8 friend cards always stay). The engine tables stay sized for 64 (the 64-bit music mask and the EXTRA.REG rows end at 63), but owners 62 / 63 have no save room and are refused.

## Optional ideas

Not needed for a release, and only if they're picked later: a Sora story campaign or ending, a Keyblade crafting
chain, more music or voice content, and new manikin content.

## How you can help

- Test on a **real PSP** with custom firmware and report what happens.
- Report bugs with your version, platform and steps ([CONTRIBUTING.md](../CONTRIBUTING.md); findings: [modding/CONTRIBUTING.md](modding/CONTRIBUTING.md#how-to-report-a-finding)).
