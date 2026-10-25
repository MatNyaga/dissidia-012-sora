# How it fits together (one page)

This page explains the architecture of the Sora patch and its fighter engine. It is the map; the detail is in
[ENGINE.md](../ENGINE.md) (the engine) and [PACKAGE-FORMAT.md](../PACKAGE-FORMAT.md) (the package folder).
Terms are in the [glossary](../learn/GLOSSARY.md#phase-2-engine-and-package-terms).

Status words: **works today** = built and tested in the emulator (and where named, on a PS Vita); **built, not
default** / **built, not released** = tested, but not yet what the tools use by default / what players get;
**planned** = designed, not built. State: 2026-10-22, the end of Phase 2. Phases: [ROADMAP.md](../ROADMAP.md).

---

## The idea in four sentences

The game knows its fighters by an **owner** number (the game's fighter number: vanilla playable fighters are 1-32,
Sora is 33). Release 1.0 adds Sora by changing about 86 places that, in effect, say "owner 33 = Sora". The
**engine** replaces those places once with generic ones that read small per-fighter tables. A new fighter is then a
**package** (a folder of data) that an **installer** merges into your own clean copy of the game.

## The picture

```mermaid
flowchart TD
    CLEAN["Your clean ISO, US ULUS-10566"] --> INST["Installer: tools/pkg/install.py, layout C"]
    ENGPKG["Engine package: packages/engine"] --> INST
    FIGPKG["Fighter packages: packages/sora-C, later more"] --> INST
    INST --> ISO["New ISO, never the original"]
    ISO --> EBOOT["EBOOT.BIN, plain: module loader patch, stub table, per-owner tables"]
    EBOOT -->|"game's own module loader, at boot"| PRX["EXTRA.PRX: our C module"]
    PRX -->|"reads"| REG["EXTRA.REG: one row per package fighter"]
    PRX -->|"reads"| IDX["EXTRA.IDX: our file list"]
    PRX -->|"writes stub pointers"| EBOOT
```

Players do not run the installer themselves. The patch app applies one patch (a VCDIFF delta) that turns the
player's clean ISO into the installed result. Release 1.0 ships Sora this way in **layout B** (see below).
A patch app with a **"Fighters to add" checklist** (one delta per fighter pack, release.json format 3) is **built,
not released** (P2.11, 2026-10-22); the next release, 1.1, will be the first one made that way.

## The pieces, from the disc up

### 1. The disc and the plain EBOOT
- `PSP_GAME/SYSDIR/EBOOT.BIN` is the game's main program. On the original disc it is encrypted. The installer
  decrypts **your own** copy (step `produce: eboot_plain`), so no game code is ever shipped. A decrypted EBOOT needs
  custom firmware on real hardware; PPSSPP and Adrenaline on the Vita run it.
- The battle code and the menu code are two **overlays** (`USRDIR/DATA/OVL_BATTLE_APP.ELF`, `OVL_MENU_APP.ELF`).
  They take turns at the same memory address, `0x089DD4C0`. Code that touches an overlay must check which one is
  loaded first.
- Details: [learn/01-the-disc.md](../learn/01-the-disc.md), [learn/07-game-code.md](../learn/07-game-code.md).

### 2. The module loader patch (works today)
A small EBOOT change (53 words) makes the game's own module loader also start `DATA/MODULE/EXTRA.PRX` at boot, the
way it starts the game's own modules. If the file is missing, nothing happens and the game runs as vanilla.

### 3. EXTRA.PRX, our C module (works today)
- Written in C (`tools/pkg/engine/extra/`: `extra.c`, `v2.c`, `beh.c`; each released step frozen in a subfolder),
  built with the pspdev compiler. Default since 2026-10-23: engine **2.7.0** (`packages/engine`, a bigger menu
  picture pool); 2.6.0 stays frozen as `packages/engine-2.6.0`.
- At boot it (a) loads `EXTRA.IDX` and patches **one instruction in memory** in the game's "find file" function, so
  our file list is asked first; (b) loads `EXTRA.REG`, publishes the rows, and only then (c) writes the **stub
  pointers** (data words, never instructions). Every check that fails leaves the game vanilla.
- It runs Sora's special behaviour: EX run speed, the Trinity Limit, the Reflect guard, item effects and item menus.
- It keeps a status block in memory (signature `XTRA`); `tools/pkg/engine/find_status.py PORT` prints it through
  PPSSPP's debugger.
- **The 16-byte stack rule:** module C must call game code only through an aligning thunk. The C compiler keeps the
  stack 8-byte aligned, the game's vector stores need 16. Breaking it froze the emulator once
  ([P2.4-tri.md](../../notes/phase2/P2.4-tri.md) §8). `tools/qa/acceptance/stack_rule.py` checks it.

### 4. The stub table, XSTB (works today)
- A fixed table in a never-called part of the EBOOT. Its header (`XSTB`) sits at **EBOOT `0x089A8B24`** and points at
  the stub arrays.
- A **stub** is 4 instructions: `lui at / lw at,FN_PTR / jr at / nop`. It jumps wherever its pointer says: into the
  module if the module loaded and a package uses that feature, otherwise into a **fallback** (a copy of the
  original game instructions).
- A **hook** is one changed game instruction that calls a stub instead of the old code.
- The stub list has a hash (`abi_hash`, today `0x2F2EAE84`) so the module refuses a disc built for another list.

### 5. EXTRA.REG, the registry (works today)
- `PSP_GAME/USRDIR/DATA/EXTRA.REG`: one 64-byte **registry row** per package fighter (owner, name index, record
  slot, pictures, feature bits, parameters), plus item, flag and string sections.
- Built by `tools/dlc/registry.py build` from each package's `registry.json` (the **registry source**).
- Code that needs a fighter's row asks the EBOOT helper **REG_ROW** ("give me owner N's row, or 0").
- **Two safety checks (works today):** the **visibility gate** (engine 2.5.1 and later) lists a package fighter only
  when its registry row exists; the **roster id** (engine 2.6.0) is one fingerprint of the installed packages in both
  `EXTRA.REG` (+0x40) and `EXTRA.IDX` (+0x20). If the two files do not belong together, the engine switches the
  fighter list off and the game runs as the plain game.

### 6. Per-owner tables written by the installer (works today)
Most "is this owner 33?" places did not need module code at all. They became small tables, indexed by owner, that
the installer fills in: vanilla values for owners 0-32, package values for 33 and 34. They cost what vanilla costs,
the installer can check them offline, and they work even without the module.

| block | where (EBOOT) | holds |
|---|---|---|
| **OXT** (owner-extension tables) | `0x089A8B94-0x089A8F0C` | picture index, party frame, setup banner, Museum viewer owner, Records icon, panel sprite, Original Quest face pair, name-key pool (`KEY_POOL` at `0x089A8D7C`) |
| **GRD1** | `0x089C2140-0x089C2340` | the Quick Battle / select-grid rows (34 cells) + the 34-entry cap |
| **SRC1** | `0x089C2340-0x089C2508` | save-record data: friend-card cap, catch-up markers |

Plus about 20 tables and limits that already existed in the game (unlock rows, Opponent Info names, title-call
tables, list sizes); the installer computes their values (`tools/pkg/rowgen.py`, one generic writer).

### 7. Packages (Sora on the engine: works today)
- A **package** is a folder: `manifest.json` (who it is, every number it takes, every file with its sha256),
  `registry.json`, `files/` (whole files it adds or replaces), `rows/` (small edits inside shared game files).
- **Format 1.1** stores each edit by **what it is** (owner, text entry, model id, picture id), never by its final row
  position. That is what lets two packages edit the same shared table.
- The **engine package** (`packages/engine`, kind `engine`) holds `EXTRA.PRX`, the module loader patch, the menu
  clock fix and the engine's code words (about 890 words, "old" = the clean game's words).
- Sora's package in format 1.1 is `packages/sora-C`. It carries **no game-code patches**. Built and tested in P2.8
  (2026-10-22): installed on the engine, Sora gives the game the same bytes as the P2.7 test disc.
- A second package next to Sora works today: the owner-34 **test fighter** (a Cloud copy, never released;
  `packages/testfighter`, and `packages/testfighter-2` with its own CPU AI, an assist and a PP Catalog item). It
  ships none of Cloud's bytes: it names them on the player's clean disc (`produce: "clean_copy"`, `raw_from`).
- Each fighter's numbers (flags, model ids, save slot, sound banks …) come from the **allocator**
  (`tools/pkg/allocate.py`), from fixed rules per owner.
- Packages hold data derived from the game: **never publish a package folder.**

### 8. The installer (layout C: works today)
`python3 -I tools/pkg/install.py CLEAN.iso OUT.iso packages/engine packages/sora-C --layout C`
- Tested in P2.8-P2.15 (2026-10-22): engine only, engine + Sora, engine + Sora + test fighter; the package order and a
  second build give the same sha256. Layout C is not the release path yet (release 1.0 uses layout B); the fighter-pack
  release (P2.11) is built from layout-C discs.
- Refuses anything but the known clean dump; never overwrites; writes `OUT.iso.part` and renames it only after a
  self-check.
- Order: decrypt the EBOOT → engine code words → per-owner tables for the whole roster → rows in shared files →
  whole files → `EXTRA.REG`, `EXTRA.PRX`, `EXTRA.IDX` (both with the roster id) → self-check.
- It is designed to stay generic: it should never compare an owner with a number; owner limits come from data
  (`tools/dlc/owner_tables.json` and the registry checker).

## Disc layouts

| layout | Sora's files are found through | owner-33 code patches | module | used for |
|---|---|---|---|---|
| **R** | the game's own file list (`PACKAGE_INFO.BIN`) | yes | no | reference builds by `build_sora.sh` |
| **A** | the game's own file list | yes | no | the first installer output |
| **B** | `EXTRA.IDX`; the game's file list stays clean | yes | file lookup only | **release 1.0** |
| **C** | `EXTRA.IDX` | **no** (engine + registry instead) | full engine | Phase 2 engine discs (works today since P2.8; not released) |

## What lives where

The layout of the working project. The tools below are in this repository (what runs without game files:
[REPRODUCIBILITY.md](../REPRODUCIBILITY.md#phase-2-tools)); `packages/` is never published.

| path | what |
|---|---|
| `tools/pkg/engine/extra/` | module source; frozen module copies per step in subfolders (`flags/` = engine 2.5.0) |
| `tools/pkg/engine/` | stub writer `p24_stubs.py` (not public yet, see [REPRODUCIBILITY.md](../REPRODUCIBILITY.md#phase-2-tools)), `install_engine.py`, test-disc recipes `build_p2*.sh`, `patches/` (P2.3-P2.7 writers), host tests in `test/` |
| `tools/pkg/` | `install.py`, `extract.py`, `pkg11.py`, `validate.py`, `pkgformat.py`, `pkgapply.py`, `equiv.py`, `rowgen.py`, `containers.py` (codecs), `allocate.py` (numbers), `make_testfighter.py`, `make_release.py` (release 1.0), `make_pack_release.py` (fighter packs) |
| `tools/dlc/` | `registry.py`, registry sources `registry/sora.json`, `registry/testfighter.json`, `registry/testfighter-2.json` (+ the old fixture `test34.json`), the table spec `owner_tables.json` (each entry's state after Phase 2 in `phase2_status`), free flags `flag_map.json`, free ids `id_spaces.json` |
| `tools/qa/` | static checks and the acceptance kit (`acceptance/`), runtime helpers (`runtime/`) |
| `tools/installer/` | an early copy of the patch app (the maintained one is <https://github.com/MatNyaga/sora-fan-patch>; the fighter-pack code of format 3 goes there when a pack release is planned) |
| `packages/` | `engine` (2.7.0) + frozen `engine-2.5.0` / `-2.5.1` / `-2.6.0` / `-2.7.0`, `sora-C` (format 1.1), `testfighter`, `testfighter-2` (never released), `sora-R4` (frozen format-1.0 Sora, the reference) and older copies |

## Limits today

- **Owners 33 and 34 only.** Owner 35 and up need save and table work (Phase 3); the checker refuses them.
- **34 cells per grid page**, so Sora plus one more fighter. A second page is Phase 3.
- **Menu pictures:** a menu scene holds 270 picture objects (526 with engine 2.7.0, the default since 2026-10-23);
  with Sora, Quick Battle has 2 free on 270, so a fighter with its own pictures needs 2.7.0 (or reuses a vanilla
  fighter's pictures).
- **Assist picker:** room for one more owner (34).
- **Text tables** (ability / item / music names, battle subtitles, manual and command-list pages): one package per
  table until they get identity codecs.
- Fighter #2's other known limits are listed in [MAKE-A-FIGHTER.md](MAKE-A-FIGHTER.md#known-limits-for-a-second-fighter).

## Read next

- Making a fighter: [MAKE-A-FIGHTER.md](MAKE-A-FIGHTER.md). Checking a change: [TESTING.md](TESTING.md).
- The engine in depth: [ENGINE.md](../ENGINE.md). The package format: [PACKAGE-FORMAT.md](../PACKAGE-FORMAT.md).
- The teaching version, with a worked example: [learn/15-engine-and-registry.md](../learn/15-engine-and-registry.md).
- Why it was built this way: [learn/14-dlc-and-more-fighters.md](../learn/14-dlc-and-more-fighters.md),
  [notes/dlc.md](../../notes/dlc.md) §F (lessons).
