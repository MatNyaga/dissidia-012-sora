# Research notes

These are the project's working notes, exported on 22 October 2026 as a reviewed subset and
updated after Phase 2. They hold the exact
findings: addresses, table layouts, file formats and test results. The guides in [docs/](../docs/) explain the same
things in plain words; start with [docs/modding/OVERVIEW.md](../docs/modding/OVERVIEW.md) or the learning path
[docs/learn/00-START-HERE.md](../docs/learn/00-START-HERE.md).

How to read them:

- **They are working notes.** Many were written during a test and later corrected in the same file. When an early
  line and a later line disagree, the later one is the newer finding. Newer Phase 2 notes are in
  [phase2/](phase2/), one per step.
- **No game code.** Where the private notes quote the game's own instructions, this copy says the address and what
  changes instead. Short code that remains is our own patch code (stubs, thunks, hook words we wrote).
- **Local file names.** Paths such as `dumps/…` (test discs, screenshots, logs) and `packages/…` are files on the
  project's own machine. They are named so a result can be traced; they are never published.
- **Tools.** The Phase 2 tools are in `tools/`; what each needs (and the few held back) is in
  [docs/REPRODUCIBILITY.md](../docs/REPRODUCIBILITY.md#phase-2-tools).
- **The 100 % save** used in many tests is a downloaded save with every fighter and menu unlocked; only copies of it
  are used.
- **Phase 2 is finished** except the checks named in [docs/ROADMAP.md](../docs/ROADMAP.md). Phase 3 research is in
  [phase3/](phase3/).

## Topics

| note | about |
|---|---|
| [dlc.md](dlc.md) | DLC and new-fighter research; §F: lessons every new fighter must respect |
| [dlc-phase2.md](dlc-phase2.md) | Phase 2 start: the owner-33 inventory and the engine design inputs |
| [roster.md](roster.md) | How owner 33 became Sora's roster slot |
| [character-file.md](character-file.md), [package-format.md](package-format.md), [gmo-format.md](gmo-format.md) | The battle file, the disc's packages, the model format |
| [abilities-owner33.md](abilities-owner33.md), [ability-table.md](ability-table.md), [ability-text.md](ability-text.md), [hitbox-shapes.md](hitbox-shapes.md) | Moves, abilities, their text and hit shapes |
| [kh2-sora.md](kh2-sora.md), [kh2-finishers.md](kh2-finishers.md), [kh2-limit.md](kh2-limit.md), [kh2-effects.md](kh2-effects.md), [kh2-extraction-instructions.md](kh2-extraction-instructions.md) | Bringing KH2 content over |
| [reflect.md](reflect.md), [ex-burst-controller.md](ex-burst-controller.md), [ex-damage.md](ex-damage.md), [ex-equipment.md](ex-equipment.md), [hp-magic.md](hp-magic.md), [thunder.md](thunder.md), [effects-clash.md](effects-clash.md) | EX Mode, the Reflect barrier, the Trinity Limit EX Burst, magic and effects |
| [voice-and-sound.md](voice-and-sound.md), [sound-bank-ids.md](sound-bank-ids.md), [music.md](music.md) | Voices, sounds and music |
| [menu-art.md](menu-art.md), [qb-grid-pictures.md](qb-grid-pictures.md), [outfits.md](outfits.md), [unlocks.md](unlocks.md) | Menus, pictures, outfits, unlocks |
| [assist.md](assist.md), [cpu-ai.md](cpu-ai.md) | Sora as an assist, CPU behaviour |
| [release-save-safety.md](release-save-safety.md), [release-1.0-lessons.md](release-1.0-lessons.md) | Saves and friend cards; how release 1.0 shipped |
| [phase2/](phase2/) | One note per Phase 2 step (P2.1-P2.15): allocator [P2.6](phase2/P2.6-allocator.md), test fighter and gate [P2.9](phase2/P2.9-build.md), roster id [P2.9b](phase2/P2.9b-roster.md), runtime dry run [P2.10](phase2/P2.10-runtime-dryrun.md), fighter packs [P2.11](phase2/P2.11-delivery.md), picture pool [P2.14](phase2/P2.14-picture-pool.md), shared tables [P2.15](phase2/P2.15-shared-tables.md); after Phase 2: Sora package 1.1 [P2.17](phase2/P2.17-sora-d.md), string-table codecs [P2.18](phase2/P2.18-string-codecs.md), fighter copy tool [P2.19](phase2/P2.19-fighter-copy.md) |
| [phase3/](phase3/) | Phase 3 (more fighters than the grid holds): research [P3-research.md](phase3/P3-research.md), beyond 45 owners [P3-beyond-45.md](phase3/P3-beyond-45.md), owner range [P3.2](phase3/P3.2-owner-range.md), tables for 64 owners [P3.3](phase3/P3.3-tables64.md), unlock list [P3.4](phase3/P3.4-unlock-list.md), grid page 2 [P3.5](phase3/P3.5-grid-page2.md), Characters panel page [P3.6](phase3/P3.6-panel-page.md), menu lists [P3.7](phase3/P3.7-menu-lists.md), packed save [P3.8](phase3/P3.8-save-v2.md), shared capacity [P3.9](phase3/P3.9-capacity.md) |
| [stages/](stages/) | New stages as packages: research [S0](stages/S0-research.md), stage tables [S1](stages/S1-design.md), copy stages [S2](stages/S2-design.md), own stage codes [S3](stages/S3-design.md) |
