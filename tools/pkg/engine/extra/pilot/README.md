# Frozen P2.4 step-0 pilot module — HISTORY ONLY, never build on it

**Warning (2026-10-22):** this module (`extra_v2_pilot.prx`, sha256 ceb2f4bb…c07e) **breaks the 16-byte stack rule**:
`beh_exrun` calls the game's EX predicate FUN_08B34378 from C without the aligning thunk (`gt_<addr>`). psp-gcc keeps
sp only 8-byte aligned; game code stores VFPU vectors on its stack with `sv.q`, which needs 16. That class of bug froze
PPSSPP's JIT on P24-tri and is unsafe on real hardware (notes/phase2/P2.4-tri.md §8, notes/dlc.md §F 15).
`tools/qa/acceptance/stack_rule.py` FAILS this module (notes/phase2/P2.10-kit-built.md §3).

The files here are frozen only so `tools/pkg/engine/build_p24_pilot.sh` (`install_engine.py --engine v2-pilot`) can
still reproduce the history disc `dumps/ULUS10566-P24-exrun.iso` (f5c2577c…a16e). Do not change any file in this
folder, and do not start new engine work from it: use a current frozen recipe (`extra/flags/` or later), whose module
passes stack_rule.py.
