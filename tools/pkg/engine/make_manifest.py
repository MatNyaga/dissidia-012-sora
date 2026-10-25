"""Write tools/pkg/engine/engine.json (EXTRA.PRX identity + layout) and patches/engine-loader.json (EBOOT patch set),
plus engine_v2.json for the engine v2 module extra/extra_v2.prx (current P2.4 step; same loader patch) when it exists.
The step-0 pilot module + its manifest are frozen in extra/pilot/ (install_engine.py --engine v2-pilot), the step-1
tri2 module (2.1.1) in extra/tri2/ (--engine v2-tri2), the step-2 reflect module (2.2.0) in extra/reflect/
(--engine v2-reflect), the step-3 shield module (2.3.0) in extra/shield/ (--engine v2-shield); none of them is
written here.

  tools/dlc/pspenv.sh make -C tools/pkg/engine/extra
  python3 -I tools/pkg/engine/make_manifest.py [--check]     (--check: only compare, exit 1 if the files differ)
  python3 -I tools/pkg/engine/make_manifest.py --roster [--check]
        (P2.9b: ONLY extra/roster/engine_v2_roster.json for the frozen engine 2.6.0 module extra/roster/extra_v2_roster.prx,
         built by bash tools/pkg/engine/extra/roster/build.sh; nothing else is written)
  python3 -I tools/pkg/engine/make_manifest.py --p3 [--check]
        (Phase 3 P3.3: ONLY extra/p3/engine_v2_p3.json for the engine 2.8.0 module extra/p3/extra_v2_p3.prx)
  python3 -I tools/pkg/engine/make_manifest.py --pool [--check]
        (P2.14: ONLY extra/pool/engine_v2_pool.json for the frozen engine 2.7.0 module extra/pool/extra_v2_pool.prx,
         built by bash tools/pkg/engine/extra/pool/build.sh; nothing else is written)

The loader patch words come from the P0.2 hand-assembled rewrite (tools/dlc/p02_module_disc.py build_loader, runtime
PASS on PPSSPP): 54 words of FUN_0886eebc (loader rewrite + "try once" mode 2 + stub + "extra.prx") and the boot site
0x0893361C. install_engine.py only reads the JSON (old words checked before writing, so a wrong disc is refused).
F9: the two stored files keep only the addresses, our new words and sha256 values of the game's words (old words and
context); patches/gamewords.py fills them in from the clean dump for every reader (checked), and this tool proves the
stored form gives back exactly the full documents before it writes.
"""
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../..'))
sys.path.insert(0, os.path.join(ROOT, 'tools/dlc'))
sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
import p02_module_disc as p02  # noqa: E402
sys.path.insert(0, HERE)
import p24_stubs as p24  # noqa: E402

PRX = os.path.join(HERE, 'extra/extra.prx')
LAYOUT = os.path.join(HERE, 'extra/extra.layout')
PRX_V2 = os.path.join(HERE, 'extra/extra_v2.prx')
LAYOUT_V2 = os.path.join(HERE, 'extra/extra_v2.layout')


def loader_patch():
    p02.need_ref()          # the vanilla loader words come from the local reference file (p02_module_disc.py --make-ref)
    new = p02.build_loader()
    words = [dict(va='0x%08X' % (p02.LOADER + 4 * i), old='0x%08X' % o, new='0x%08X' % w)
             for i, (o, w) in enumerate(zip(p02.LOADER_OLD, new))]
    words.append(dict(va='0x%08X' % p02.SITE, old='0x%08X' % p02.SITE_OLD, new='0x%08X' % p02.jal(p02.STUB)))
    ctx = [dict(va='0x%08X' % va, value='0x%08X' % w) for va, w in sorted({**p02.SITE_CTX, **p02.CALLERS}.items())]
    return {
        'id': 'engine-loader',
        'format': 1,
        'what': 'EBOOT: module loader FUN_0886eebc rewritten (same behaviour for libfont/libsuppreacc + mode 2 = one '
                'try, no retry) + stub 0x0886EF60 loading data/module/extra.prx once; boot site 0x0893361C '
                'jal FUN_08862650 -> jal stub (stub tail-jumps to FUN_08862650). Missing/failed EXTRA.PRX = boot '
                'continues (P0.2 runtime PASS).',
        'file': 'EBOOT.BIN (plain ELF)',
        'iso_sector': p02.EBOOT_SECTOR,
        'va_to_file': 'file offset = VA - 0x08804040 + 0x1018',
        'words': words,
        'context': ctx,
        'stub': '0x%08X' % p02.STUB,
        'spare_word': '0x0886EF90',
    }


def package_patch(lp):
    """Same edits in the P1.1 package shape (docs/PACKAGE-FORMAT.md section 8): patches/extra_prx.json."""
    return {
        'format_version': '1.0',
        'site': 'extra_prx',
        'set': 'engine',
        'layouts': ['A', 'B'],
        'note': 'engine loader: FUN_0886eebc rewrite + stub 0x0886ef60 + boot site 0x0893361c (= engine-loader.json)',
        'edits': [dict(image='EBOOT', va=w['va'].lower(), old=w['old'].lower(), new=w['new'].lower())
                  for w in sorted(lp['words'], key=lambda w: int(w['va'], 16)) if w['old'] != w['new']],
    }


def engine_manifest(prx_path=PRX, layout_path=LAYOUT, v2=False):
    prx = open(prx_path, 'rb').read()
    if prx[:4] != b'\x7fELF' or struct.unpack_from('<H', prx, 16)[0] != 0xFFA0:
        sys.exit('extra.prx is not a plain PRX')
    syms, sections = {}, {}
    for line in open(layout_path):
        p = line.split()
        if len(p) == 3 and not p[0].startswith('.'):
            syms[p[2]] = '0x%X' % int(p[0], 16)
        elif len(p) == 3:
            sections[p[0]] = dict(size=int(p[1]), offset='0x%X' % int(p[2]))
    if v2:
        return {
            'name': 'EXTRA.PRX',
            'module_name': 'ExtraEngine',
            'version': '2.5.0',
            'build': 'extra/extra_v2.prx = extra.c + v2.c + beh.c with -DENGINE_V2 (Makefile.v2); P2.3 flag gate '
                     '(engine 2.5.0: EXTRA.REG gate-flag range list published as XSTB REG FLAG_PTR / FLAG_N for the '
                     'EBOOT helper FLAGPKG) on P2.4 step 4 '
                     '(XSTB v2, STUBS_V2I: TRI S0-S4, EE_HIT S5, HELM S6, EXRUN S7, Reflect C1 S8 / C2 S9 / C3 S10 / '
                     'C7 S12, C4 S11 = EBOOT fallback only, SHIELD S20 (Save the King), item ownership + menus S13 '
                     'ENSURE / S14 NEWGAME / S15 ELIG / S16 ROWMASK / S17 MENU_FIX / S18-S19 PICID / S21 STASH / S22 '
                     'SCALE / S24 PANEL_LIT; the battle-overlay cave, EBOOT EE_B, EXITEMS and the dead-jump-table '
                     'SCALE are gone); game calls through 16-byte stack-aligning thunks (docs/ENGINE.md section 10). '
                     'Step-1 module 2.1.1 frozen in extra/tri2/, step-2 module 2.2.0 in extra/reflect/, step-3 module '
                     '2.3.0 in extra/shield/, step-4 module 2.4.0 in extra/items/',
            'disc_path': 'PSP_GAME/USRDIR/DATA/MODULE/EXTRA.PRX',
            'size': len(prx),
            'sha256': hashlib.sha256(prx).hexdigest(),
            'status_block': dict(symbol='g_extra', offset=syms.get('g_extra'), size='0x170', layout=2,
                                 signature='u32 "XTRA" at a 16-aligned address A with u32 at A+8 == A; '
                                           'A+0x7C ~"XTRA", A+0xBC "XTR2"'),
            'stub_table': dict(header='0x089A8B24', version=2, count=p24.V2_COUNT,
                               abi_hash='0x%08X' % p24.abi_hash(p24.MODULE_STUBS),
                               fnptr_base='0x%08X' % p24.V2_FNPTR, stub_base='0x%08X' % p24.V2_STUB,
                               fallbacks='0x%08X-0x%08X' % (p24.V2_FB, p24.v2_fallbacks(p24.MODULE_STUBS)[2]),
                               stubs={str(n): '%s (%s; %s)' % (name, feat, ', '.join(sites))
                                      for n, name, feat, sites, _, _ in p24.MODULE_STUBS},
                               writer='tools/pkg/engine/p24_stubs.py --layout v2i'),
            'registry': 'PSP_GAME/USRDIR/DATA/EXTRA.REG (tools/dlc/registry.py build)',
            'symbols_from_module_base': syms,
            'sections': sections,
            'loader_patch': 'patches/engine-loader.json',
        }
    return {
        'name': 'EXTRA.PRX',
        'module_name': 'ExtraEngine',
        'version': '1.0.0',
        'disc_path': 'PSP_GAME/USRDIR/DATA/MODULE/EXTRA.PRX',
        'size': len(prx),
        'sha256': hashlib.sha256(prx).hexdigest(),
        'status_block': dict(symbol='g_extra', offset=syms.get('g_extra'), size='0x80', layout=1,
                             signature='u32 "XTRA" at a 16-aligned address A with u32 at A+8 == A'),
        'symbols_from_module_base': syms,
        'sections': sections,
        'loader_patch': 'patches/engine-loader.json',
    }


PRX_ROSTER = os.path.join(HERE, 'extra/roster/extra_v2_roster.prx')
LAYOUT_ROSTER = os.path.join(HERE, 'extra/roster/extra_v2_roster.layout')


def roster_manifest():
    """P2.9b (E7): the 2.5.0 v2 manifest shape for the frozen 2.6.0 module (status block 0x180, roster id check)"""
    m = engine_manifest(PRX_ROSTER, LAYOUT_ROSTER, v2=True)
    m['version'] = '2.6.0'
    m['build'] = ('extra/roster/extra_v2_roster.prx = extra/roster/{extra,v2,beh}_roster.c + stub_abi_roster.h with '
                  '-DENGINE_V2 (Makefile.v2.roster; bash tools/pkg/engine/extra/roster/build.sh) = the frozen engine '
                  '2.5.0 (extra/flags/) + the E7 roster id: EXTRA.REG +0x40 vs EXTRA.IDX +0x20, mismatch -> reg_state '
                  '-9 (REG_ROSTER), nothing published; files without an id accepted while ROSTER_ACCEPT_OLD = 1 (Q3 '
                  'transition; notes/phase2/P2.9b-roster.md). Stub list STUBS_V2I unchanged.')
    m['status_block']['size'] = '0x180'
    m['registry'] = ('PSP_GAME/USRDIR/DATA/EXTRA.REG (tools/dlc/registry.py build; header 0x48 with roster_id + '
                     'stub_abi_hash from the layout-C installer)')
    return m


PRX_POOL = os.path.join(HERE, 'extra/pool/extra_v2_pool.prx')
LAYOUT_POOL = os.path.join(HERE, 'extra/pool/extra_v2_pool.layout')


def pool_manifest():
    """P2.14: the 2.6.0 manifest shape for the frozen 2.7.0 module (status block 0x190, bigger menu picture pool)"""
    m = engine_manifest(PRX_POOL, LAYOUT_POOL, v2=True)
    m['version'] = '2.7.0'
    m['build'] = ('extra/pool/extra_v2_pool.prx = extra/pool/{extra,v2,beh}_pool.c + stub_abi_pool.h with -DENGINE_V2 '
                  '(Makefile.v2.pool; bash tools/pkg/engine/extra/pool/build.sh) = the frozen engine 2.6.0 '
                  '(extra/roster/) + the P2.14 picture pool: pool_start chains 256 extra menu picture objects and '
                  'publishes POOL_HEAD / POOL_LAST at XSTB + 0x28 / + 0x2C; the engine package words in FUN_088CE968 '
                  '(patches/picture_pool_splice.json) splice them into the game ring (notes/phase2/P2.14-picture-pool.md). '
                  'Stub list STUBS_V2I unchanged.')
    m['status_block']['size'] = '0x190'
    m['registry'] = ('PSP_GAME/USRDIR/DATA/EXTRA.REG (tools/dlc/registry.py build; header 0x48 with roster_id + '
                     'stub_abi_hash from the layout-C installer)')
    m['picture_pool'] = {'extra_objects': 256, 'pool_head': '0x089A8B4C', 'pool_last': '0x089A8B50',
                         'hook_words': '0x088CEC3C-0x088CEC83 (FUN_088CE968)', 'status': '+0x180 pool_state, +0x184 '
                         'pool_extra, +0x188 pool_nodes, +0x18C pool_bytes'}
    return m


PRX_P3 = os.path.join(HERE, 'extra/p3/extra_v2_p3.prx')
LAYOUT_P3 = os.path.join(HERE, 'extra/p3/extra_v2_p3.layout')


def p3_manifest():
    """Phase 3 P3.3: the 2.7.0 manifest shape for the engine 2.8.0 module (status block 0x1A0, owner tables)"""
    m = pool_manifest()
    m2 = engine_manifest(PRX_P3, LAYOUT_P3, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.0'
    m['build'] = ('extra/p3/extra_v2_p3.prx = extra/p3/{extra,v2,beh}_p3.c + stub_abi_p3.h with -DENGINE_V2 '
                  '(Makefile.v2.p3; bash tools/pkg/engine/extra/p3/build.sh) = the frozen engine 2.7.0 (extra/pool/) + '
                  'the Phase 3 owner tables: otab_prepare / otab_publish copy the EXTRA.REG OTB1 section (header 0x50) '
                  'into module memory and write the copies into the EBOOT pointer slots OTP1 0x089C2028 (engine package '
                  'patches/p3_tables.json); gate-flag ranges 64 (notes/phase3/P3.3-tables64.md). Stub list STUBS_V2I '
                  'unchanged.')
    m['status_block']['size'] = '0x1A0'
    m['registry'] = ('PSP_GAME/USRDIR/DATA/EXTRA.REG (tools/dlc/registry.py build; header 0x50 = roster_id + '
                     'stub_abi_hash + the OTB1 owner-tables section from the layout-C installer)')
    m['owner_tables'] = {'directory': '0x089C2028 OTP1', 'status': '+0x190 otab_state, +0x194 otab_slots, +0x198 '
                         'otab_bytes, +0x19C otab_addr', 'frange_max': 64}
    return m


PRX_P31 = os.path.join(HERE, 'extra/p31/extra_v2_p31.prx')
LAYOUT_P31 = os.path.join(HERE, 'extra/p31/extra_v2_p31.layout')


def p31_manifest():
    """Phase 3 P3.4: the 2.8.0 manifest shape for the engine 2.8.1 module (slot defaults in game RAM)"""
    m = p3_manifest()
    m2 = engine_manifest(PRX_P31, LAYOUT_P31, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.1'
    m['build'] = ('extra/p31/extra_v2_p31.prx = extra/p31/{extra,v2,beh}_p31.c + stub_abi_p31.h (Makefile.v2.p31; bash '
                  'tools/pkg/engine/extra/p31/build.sh) = the frozen engine 2.8.0 (extra/p3/) + slot defaults in game '
                  'RAM below 0x09C00000 (the chrp load buffer; notes/phase3/P3.4-unlock-list.md). Stub list unchanged.')
    return m


PRX_P32 = os.path.join(HERE, 'extra/p32/extra_v2_p32.prx')
LAYOUT_P32 = os.path.join(HERE, 'extra/p32/extra_v2_p32.layout')


def p32_manifest():
    """Phase 3 P3.5: the engine 2.8.2 module (grid page 2: menu hook table, status block 0x1B0)"""
    m = p3_manifest()
    m2 = engine_manifest(PRX_P32, LAYOUT_P32, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['status_block']['size'] = '0x1B0'
    m['version'] = '2.8.2'
    m['build'] = ('extra/p32/extra_v2_p32.prx = extra/p32/{extra,v2,beh}_p32.c + stub_abi_p32.h (Makefile.v2.p32; bash '
                  'tools/pkg/engine/extra/p32/build.sh) = the frozen engine 2.8.1 (extra/p31/) + grid page 2: the OTP1 '
                  'slot HOOKS (menu hook table: grid init / frame / random / mark wrappers, builder row range) and the '
                  'GRID rows copy (notes/phase3/P3.5-grid-page2.md). Stub list unchanged.')
    m['grid'] = {'hooks_slot': 22, 'grid_slot': 21, 'status': '+0x1A0 grid_state, +0x1A4 grid_inits, +0x1A8 grid_flips, '
                 '+0x1AC grid_info'}
    return m


PRX_P36 = os.path.join(HERE, 'extra/p36/extra_v2_p36.prx')
LAYOUT_P36 = os.path.join(HERE, 'extra/p36/extra_v2_p36.layout')


def p36_manifest():
    """Phase 3 batch 2 (P3.6 / P3.7 / P3.9): the engine 2.8.3 module"""
    m = p32_manifest()
    m2 = engine_manifest(PRX_P36, LAYOUT_P36, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.3'
    m['build'] = ('extra/p36/extra_v2_p36.prx = extra/p36/{extra,v2,beh}_p36.c + stub_abi_p36.h (Makefile.v2.p36; bash '
                  'tools/pkg/engine/extra/p36/build.sh) = the frozen engine 2.8.2 (extra/p32/) + the Characters panel '
                  'page (P3.6; hook table 24 words, PANELTEX record) and the Phase 3 batch-2 menu work '
                  '(notes/phase3/P3.6-panel-page.md). Stub list unchanged.')
    m['grid']['panel'] = 'hook table entries 13-16 (panel open / frame / unlock mask / cells), OTP1 slot 23 PANELTEX'
    return m


PRX_P37 = os.path.join(HERE, 'extra/p37/extra_v2_p37.prx')
LAYOUT_P37 = os.path.join(HERE, 'extra/p37/extra_v2_p37.layout')


def p37_manifest():
    """Phase 3 P3.9 objentry: the engine 2.8.4 module"""
    m = p36_manifest()
    m2 = engine_manifest(PRX_P37, LAYOUT_P37, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.4'
    m['build'] = ('extra/p37/extra_v2_p37.prx = extra/p37/{extra,v2,beh}_p37.c + stub_abi_p37.h (Makefile.v2.p37; bash '
                  'tools/pkg/engine/extra/p37/build.sh) = the frozen engine 2.8.3 (extra/p36/) + OTB_ROWS 2048 for the '
                  'objentry buffer record (notes/phase3/P3.9-capacity.md). Stub list unchanged.')
    return m


PRX_P38 = os.path.join(HERE, 'extra/p38/extra_v2_p38.prx')
LAYOUT_P38 = os.path.join(HERE, 'extra/p38/extra_v2_p38.layout')


def p38_manifest():
    """Phase 3 P3.8 packed save: the engine 2.8.5 module"""
    m = p37_manifest()
    m2 = engine_manifest(PRX_P38, LAYOUT_P38, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.5'
    m['status_block']['size'] = '0x1C0'
    m['build'] = ('extra/p38/extra_v2_p38.prx = extra/p38/{extra,v2,beh}_p38.c + stub_abi_p38.h (Makefile.v2.p38; bash '
                  'tools/pkg/engine/extra/p38/build.sh) = the frozen engine 2.8.4 (extra/p37/) + the packed-save '
                  'statistics function p38_stats in OTP1 entry SAVEFN 28 (notes/phase3/P3.8-save-v2.md). Stub list '
                  'unchanged.')
    m['save_v2'] = {'savefn_entry': 28, 'vanilla': '0x089C2114 ST_VAN', 'trampoline': '0x089D2068 ST_TR',
                    'status': '+0x1B0 save_state, +0x1B4 save_calls, +0x1B8 save_scratch, +0x1BC save_info'}
    return m


PRX_P39 = os.path.join(HERE, 'extra/p39/extra_v2_p39.prx')
LAYOUT_P39 = os.path.join(HERE, 'extra/p39/extra_v2_p39.layout')


def p39_manifest():
    """Phase 3 P3.7 Records / Jukebox lists + Battle Tips text bank: the engine 2.8.6 module (code = 2.8.5)"""
    m = p38_manifest()
    m2 = engine_manifest(PRX_P39, LAYOUT_P39, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.6'
    m['build'] = ('extra/p39/extra_v2_p39.prx = extra/p39/{extra,v2,beh}_p39.c + stub_abi_p39.h (Makefile.v2.p39; bash '
                  'tools/pkg/engine/extra/p39/build.sh) = the engine 2.8.5 module (extra/p38/) with ENGINE_VERSION '
                  '2.8.6; the Records list, Jukebox voice array and Battle Tips text bank are menu / EBOOT words '
                  '(notes/phase3/P3.7-menu-lists.md, census-battle-tips.md). Stub list unchanged.')
    return m


PRX_P40 = os.path.join(HERE, 'extra/p40/extra_v2_p40.prx')
LAYOUT_P40 = os.path.join(HERE, 'extra/p40/extra_v2_p40.layout')


def p40_manifest():
    """S1 stage tables: the engine 2.8.7 module"""
    m = p39_manifest()
    m2 = engine_manifest(PRX_P40, LAYOUT_P40, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.7'
    m['build'] = ('extra/p40/extra_v2_p40.prx = extra/p40/{extra,v2,beh}_p40.c + stub_abi_p40.h (Makefile.v2.p40; bash '
                  'tools/pkg/engine/extra/p40/build.sh) = the engine 2.8.6 module (extra/p39/) + OTB_SLOTS 34, OTB_SELF '
                  'records, REC_MARK64 / ST_VAN from the directory size (notes/stages/S1-design.md). Stub list unchanged.')
    m['owner_tables']['directory'] = '0x089C2028 OTP1 (34 entries on 2.8.7)'
    return m


PRX_P41 = os.path.join(HERE, 'extra/p41/extra_v2_p41.prx')
LAYOUT_P41 = os.path.join(HERE, 'extra/p41/extra_v2_p41.layout')


def p41_manifest():
    """Records badge hide (Mat 2026-10-23) + S2: the engine 2.8.8 module (code = 2.8.7)"""
    m = p40_manifest()
    m2 = engine_manifest(PRX_P41, LAYOUT_P41, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.8'
    m['build'] = ('extra/p41/extra_v2_p41.prx = extra/p41/{extra,v2,beh}_p41.c + stub_abi_p41.h (Makefile.v2.p41; bash '
                  'tools/pkg/engine/extra/p41/build.sh) = the engine 2.8.7 module (extra/p40/) with ENGINE_VERSION 2.8.8; '
                  'the Records badge hide is a menu word change (notes/phase3/P3.7-menu-lists.md). Stub list unchanged.')
    return m


PRX_P42 = os.path.join(HERE, 'extra/p42/extra_v2_p42.prx')
LAYOUT_P42 = os.path.join(HERE, 'extra/p42/extra_v2_p42.layout')


def p42_manifest():
    """S3 own stage codes + Battle Tips list for 80: the engine 2.8.9 module (code = 2.8.7)"""
    m = p41_manifest()
    m2 = engine_manifest(PRX_P42, LAYOUT_P42, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.9'
    m['build'] = ('extra/p42/extra_v2_p42.prx = extra/p42/{extra,v2,beh}_p42.c + stub_abi_p42.h (Makefile.v2.p42; bash '
                  'tools/pkg/engine/extra/p42/build.sh) = the engine 2.8.8 module (extra/p41/) with ENGINE_VERSION 2.8.9; '
                  'S3 stage codes / Battle Tips list / scene-2 preview are EBOOT / overlay words (notes/stages/S3-design.md). '
                  'Stub list unchanged.')
    return m


PRX_P43 = os.path.join(HERE, 'extra/p43/extra_v2_p43.prx')
LAYOUT_P43 = os.path.join(HERE, 'extra/p43/extra_v2_p43.layout')


def p43_manifest():
    """OTP2 second directory + stage-code alias: the engine 2.8.10 module (2.8.9 code + OTP2 slots 34..63)"""
    m = p42_manifest()
    m2 = engine_manifest(PRX_P43, LAYOUT_P43, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.8.10'
    m['build'] = ('extra/p43/extra_v2_p43.prx = extra/p43/{extra,v2,beh}_p43.c + stub_abi_p43.h (Makefile.v2.p43; bash '
                  'tools/pkg/engine/extra/p43/build.sh) = the engine 2.8.9 module (extra/p42/) with ENGINE_VERSION 2.8.10 '
                  'and the OTP2 directory (slots 34..63, otp_ent); the stage-code alias is EBOOT / overlay words '
                  '(notes/stages/S3-design.md §5). Stub list unchanged.')
    return m


PRX_P44 = os.path.join(HERE, 'extra/p44/extra_v2_p44.prx')
LAYOUT_P44 = os.path.join(HERE, 'extra/p44/extra_v2_p44.layout')


def p44_manifest():
    """the 2.9.0 candidate: the engine 2.8.10 module code with ENGINE_VERSION 2.9.0"""
    m = p43_manifest()
    m2 = engine_manifest(PRX_P44, LAYOUT_P44, v2=True)
    for k in ('sha256', 'size', 'sections', 'symbols_from_module_base'):
        m[k] = m2[k]
    m['status_block']['offset'] = m2['status_block']['offset']
    m['version'] = '2.9.0'
    m['build'] = ('extra/p44/extra_v2_p44.prx = extra/p44/{extra,v2,beh}_p44.c + stub_abi_p44.h (Makefile.v2.p44; bash '
                  'tools/pkg/engine/extra/p44/build.sh) = the engine 2.8.10 module (extra/p43/) with ENGINE_VERSION 2.9.0 '
                  '(release candidate, notes/phase3/engine-2.9.0-candidate.md). Stub list unchanged.')
    return m


def main():
    if '--p44' in sys.argv:
        path = os.path.join(HERE, 'extra/p44/engine_v2_p44.json')
        text = json.dumps(p44_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p43' in sys.argv:
        path = os.path.join(HERE, 'extra/p43/engine_v2_p43.json')
        text = json.dumps(p43_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p42' in sys.argv:
        path = os.path.join(HERE, 'extra/p42/engine_v2_p42.json')
        text = json.dumps(p42_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p41' in sys.argv:
        path = os.path.join(HERE, 'extra/p41/engine_v2_p41.json')
        text = json.dumps(p41_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p40' in sys.argv:
        path = os.path.join(HERE, 'extra/p40/engine_v2_p40.json')
        text = json.dumps(p40_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p39' in sys.argv:
        path = os.path.join(HERE, 'extra/p39/engine_v2_p39.json')
        text = json.dumps(p39_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p38' in sys.argv:
        path = os.path.join(HERE, 'extra/p38/engine_v2_p38.json')
        text = json.dumps(p38_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p37' in sys.argv:
        path = os.path.join(HERE, 'extra/p37/engine_v2_p37.json')
        text = json.dumps(p37_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else 'written', os.path.relpath(path, ROOT)))
        return
    if '--p36' in sys.argv:
        path = os.path.join(HERE, 'extra/p36/engine_v2_p36.json')
        text = json.dumps(p36_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else ('DIFFERS' if '--check' in sys.argv else 'written'),
                         os.path.relpath(path, ROOT)))
        return
    if '--p32' in sys.argv:
        path = os.path.join(HERE, 'extra/p32/engine_v2_p32.json')
        text = json.dumps(p32_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else ('DIFFERS' if '--check' in sys.argv else 'written'),
                         os.path.relpath(path, ROOT)))
        if '--check' in sys.argv and old != text:
            sys.exit(1)
        return
    if '--p31' in sys.argv:
        path = os.path.join(HERE, 'extra/p31/engine_v2_p31.json')
        text = json.dumps(p31_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else ('DIFFERS' if '--check' in sys.argv else 'written'),
                         os.path.relpath(path, ROOT)))
        if '--check' in sys.argv and old != text:
            sys.exit(1)
        return
    if '--p3' in sys.argv:
        path = os.path.join(HERE, 'extra/p3/engine_v2_p3.json')
        text = json.dumps(p3_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else ('DIFFERS' if '--check' in sys.argv else 'written'),
                         os.path.relpath(path, ROOT)))
        if '--check' in sys.argv and old != text:
            sys.exit(1)
        return
    if '--pool' in sys.argv:
        path = os.path.join(HERE, 'extra/pool/engine_v2_pool.json')
        text = json.dumps(pool_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else ('DIFFERS' if '--check' in sys.argv else 'written'),
                         os.path.relpath(path, ROOT)))
        if '--check' in sys.argv and old != text:
            sys.exit(1)
        return
    if '--roster' in sys.argv:
        path = os.path.join(HERE, 'extra/roster/engine_v2_roster.json')
        text = json.dumps(roster_manifest(), indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text and '--check' not in sys.argv:
            open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else ('DIFFERS' if '--check' in sys.argv else 'written'),
                         os.path.relpath(path, ROOT)))
        if '--check' in sys.argv and old != text:
            sys.exit(1)
        return
    lp = loader_patch()
    if os.path.join(HERE, 'patches') not in sys.path:
        sys.path.append(os.path.join(HERE, 'patches'))
    import gamewords as GW          # F9: the two loader files keep addresses + our words + sha256 of the game's words
    pp = package_patch(lp)
    stored_l, stored_p = GW.stored_loader(lp), GW.stored_extra_prx(pp)
    rt = lambda o: json.loads(json.dumps(o))                                        # noqa: E731
    if GW.fill_loader(rt(stored_l)) != rt(lp) or GW.fill_extra_prx(rt(stored_p)) != rt(pp):
        sys.exit('make_manifest: the stored loader files would not give back the full documents')
    out = {os.path.join(HERE, 'engine.json'): engine_manifest(),
           os.path.join(HERE, 'patches/engine-loader.json'): stored_l,
           os.path.join(HERE, 'patches/extra_prx.json'): stored_p}
    if os.path.exists(PRX_V2):
        out[os.path.join(HERE, 'engine_v2.json')] = engine_manifest(PRX_V2, LAYOUT_V2, v2=True)
    diff = False
    for path, obj in out.items():
        text = json.dumps(obj, indent=2, sort_keys=True) + '\n'
        old = open(path).read() if os.path.exists(path) else None
        if old != text:
            diff = True
            if '--check' not in sys.argv:
                open(path, 'w').write(text)
        print('%s %s' % ('same   ' if old == text else ('DIFFERS' if '--check' in sys.argv else 'written'),
                         os.path.relpath(path, ROOT)))
    if '--check' in sys.argv and diff:
        sys.exit(1)


if __name__ == '__main__':
    main()
