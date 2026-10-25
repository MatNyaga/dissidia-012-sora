"""Find and decode EXTRA.PRX's status block in a running game (PPSSPP remote debugger, read only).

  python3 -I tools/pkg/engine/find_status.py PORT [ADDR]      (ADDR = known block address: skip the search)
  python3 -I tools/pkg/engine/find_status.py PORT [ADDR] --watch SECONDS
                       (engine v2: reads stub_calls[] twice, SECONDS apart, and prints calls per second per stub)
  python3 -I tools/pkg/engine/find_status.py --selftest      (decoder test on a fake block, no emulator)

Search: user RAM 0x08800000-0x0A000000 (high RAM first, where the module loads) for the u32 "XTRA" at a 16-aligned
address A whose word A+8 equals A (self pointer) and whose last word A+0x7C is ~"XTRA". Prints every field, the
live rows and the API block. The game is not written. Layout v1 = tools/pkg/engine/extra/extra.c struct
extra_status, docs/ENGINE.md. Layout 2 (engine v2, 0x140 B, extra/v2.c): + registry / stub-table state, the XSTB
header and REG block words read live from the EBOOT, the dense registry rows and stub_calls[32]. Size 0x160 (P2.4 step
1, engine 2.1): + abi_disc / abi_module (XSTB v2 stub-list hash), TRI / EE owner masks, aux record counts; the live
XSTB v2 table (FN_PTR[n] -> module wrapper or disc fallback) is printed per stub. Size 0x170 (P2.4 step 4, engine
2.4): + owners_items (ITEM_OWNER rows | start-owned rows << 16), owners_pics_scale (EXPAGE rows | ITEM_SCALING rows <<
16), item_info (start items | scale entries << 8 | item_owner range << 16), menu_guard (menu-overlay guard refusals).
Size 0x180 (P2.9b, engine 2.6.0, E7): + roster_reg / roster_idx (roster ids of EXTRA.REG +0x40 / EXTRA.IDX +0x20),
roster_info (1 IDX header read, 2 IDX id, 4 REG id, 0x100 old files accepted), reg_abi; reg_state -9 = roster mismatch.
Size 0x1A0 (Phase 3 P3.3, engine 2.8.0, owner tables): + otab_state (2 live, 0 no section, -1 no OTP1 directory,
-2 bad section, -3 no memory, -4 a slot taken), otab_slots (bit n = slot n published), otab_bytes, otab_addr.
Size 0x190 (P2.14, engine 2.7.0, bigger menu picture pool): + pool_state (2 live, -1 no XSTB, -2 disc without the 2.7.0
FUN_088CE968 words, -3 POOL words not 0, -4 no memory), pool_extra, pool_nodes, pool_bytes.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '../../..'))

MAGIC, TAIL = 0x41525458, 0xBEADABA7
FIELDS = ['magic', 'layout_size', 'self', 'base', 'version', 'state', 'warn', 'rows', 'count', 'file_rows',
          'rejected', 'overrides', 'lookups', 'hits', 'last_hit', 'last_hash', 'hook_at', 'hook_word', 'guard_seen',
          'guard_mode', 'boot_max', 'boot_total', 'api', 'info_rows', 'first_rejected', 'pkg_size',
          'row_hits0', 'row_hits1', 'row_hits2', 'row_hits3', 'step', 'tail']
STATES = {0: 'starting (or died in module_start: see step)', 1: 'index OK but no live rows -> no hook',
          2: 'LIVE: rows loaded + hook written', -1: 'no EXTRA.IDX -> vanilla', -2: 'bad header', -3: 'no memory',
          -4: 'short read', -5: 'bad row (sort/sector/flag/size)', -6: 'bad checksum',
          -7: 'hook word not vanilla (someone else patched 0x08871420)', -8: 'row past the end of PACKAGE.BIN',
          -9: 'bad override bitmap'}
WARN = {1: 'PACKAGE_INFO unreadable, collision check skipped', 2: 'PACKAGE.BIN size unknown, bounds check skipped',
        4: 'JIT marker accepted at the hook', 8: 'hook read-back differs (JIT marker over our jal is fine)'}
USER_LO, USER_HI = 0x08800000, 0x0A000000
FIELDS2 = ['reg_state', 'reg_rows', 'reg_addr', 'reg_file_size', 'stub_state', 'stub_hdr', 'stub_count',
           'stub_written', 'feat_live', 'item_count', 'fx_count', 'flag_ranges', 'first_bad', 'reg_slots', 'v2_step',
           'tail2']
REG_STATES = {2: 'LIVE: EXTRA.REG loaded', -1: 'no EXTRA.REG (normal for an engine-only disc)', -2: 'bad header',
              -3: 'no memory', -4: 'short read', -5: 'bad row', -6: 'bad sum', -7: 'engine too old for the file',
              -8: 'section outside the file',
              -9: 'ROSTER MISMATCH: EXTRA.REG and EXTRA.IDX carry different roster ids (or a new EXTRA.REG without a '
                  'usable EXTRA.IDX, or an old file with the transition off) -> nothing published (engine 2.6.0)',
              0: 'not reached'}
STUB_STATES = {2: 'written', 1: 'table OK, nothing to write (no registry / no row uses a stub)',
               -1: 'no XSTB header at 0x089A8B24 (pre-Phase-2 disc)', -2: 'XSTB version/count/address mismatch',
               -3: 'a FN_PTR outside the fallback area', -4: 'REG block not empty on disc (someone else?)',
               -5: 'abi_hash on the disc != the module\'s stub list (other engine version)', 0: 'not reached'}
STUB_NAMES_S1 = {0: 'TRI_DISPATCH', 1: 'TRI_BAR_VOICE', 2: 'TRI_PROMPT', 3: 'TRI_EXIT', 4: 'TRI_VT5C', 5: 'EE_HIT',
                 7: 'EXRUN', 29: 'TMP_EE_GUARD', 30: 'TMP_EE_PROJ', 31: 'TMP_TRI_HPROW'}   # engine 2.1.x (step 1, tri2)
STUB_NAMES = dict([(n, v) for n, v in STUB_NAMES_S1.items() if n < 29] +              # engine 2.2 (step 2, STUBS_V2R)
                  [(6, 'CROWN_DRAIN'), (8, 'REFLECT_C1'), (9, 'REFLECT_C2'), (10, 'REFLECT_C3'), (11, 'REFLECT_C4'),
                   (12, 'REFLECT_C7'), (20, 'ITEM_SHIELD'),                             # (pilot v1: 0 = EXRUN)
                   (13, 'ITEM_ENSURE'), (14, 'ITEM_NEWGAME'), (15, 'ITEM_ELIG'), (16, 'ITEM_ROWMASK'),
                   (17, 'ITEM_MENU'), (18, 'ITEM_PICID3'), (19, 'ITEM_PICID0'), (21, 'ITEM_STASH'),
                   (22, 'ITEM_SCALE'), (24, 'PANEL_LIT')])
# (20 ITEM_SHIELD = engine 2.3, step 3, STUBS_V2S; a 2.2 module never writes it; 13-19, 21, 22, 24 = engine 2.4, step 4)
FIELDS3 = ['abi_disc', 'abi_module', 'owners_tri', 'owners_ee', 'aux_rows', 'owners_reflect', 'owners_helm',
           'owners_shield']
FIELDS4 = ['owners_items', 'owners_pics_scale', 'item_info', 'menu_guard']      # +0x160 (engine 2.4, P2.4 step 4)
FIELDS5 = ['roster_reg', 'roster_idx', 'roster_info', 'reg_abi']               # +0x170 (engine 2.6.0, P2.9b E7)
FIELDS6 = ['pool_state', 'pool_extra', 'pool_nodes', 'pool_bytes']              # +0x180 (engine 2.7.0, P2.14 picture pool)
POOL_STATES = {2: 'LIVE', 0: 'not run', -1: 'no XSTB table', -2: 'disc without the 2.7.0 FUN_088CE968 words',
               -3: 'POOL words not 0 on the disc', -4: 'no memory'}
FIELDS7 = ['otab_state', 'otab_slots', 'otab_bytes', 'otab_addr']              # +0x190 (engine 2.8.0, P3.3 owner tables)
OTAB_STATES = {2: 'LIVE', 1: 'prepared (not published)', 0: 'no owner-tables section', -1: 'no OTP1 directory / a slot '
               'not at its disc default', -2: 'bad section', -3: 'no memory', -4: 'a slot taken'}
FEATURES = ['EX_RUN', 'REFLECT_GUARD', 'EX_BURST_SOUND_SKIP', 'ITEM_OWNER', 'ITEM_EFFECTS', 'ITEM_SCALING',
            'BURST_MODULE', 'PKG_FLAGS', 'RECORD_SLOT', 'OQ_FACE']
TAIL2 = 0x32525458


def find(buf, base):
    out = []
    i = buf.find(struct.pack('<I', MAGIC))
    while i >= 0:
        a = base + i
        if a % 16 == 0 and i + 0x80 <= len(buf):
            w = struct.unpack_from('<32I', buf, i)
            if w[2] == a and w[31] == TAIL:
                out.append(a)
        i = buf.find(struct.pack('<I', MAGIC), i + 1)
    return out


def s32(v):
    return struct.unpack('<i', struct.pack('<I', v))[0]


def decode(raw):
    w = struct.unpack('<32I', raw[:0x80])
    d = dict(zip(FIELDS, w))
    d['layout'], d['size'] = d['layout_size'] & 0xFFFF, d['layout_size'] >> 16
    d['state'] = s32(d['state'])
    if d['layout'] >= 2 and len(raw) >= 0x140:
        d.update(zip(FIELDS2, struct.unpack_from('<16I', raw, 0x80)))
        d['reg_state'], d['stub_state'] = s32(d['reg_state']), s32(d['stub_state'])
        d['stub_calls'] = list(struct.unpack_from('<32I', raw, 0xC0))
    if d['layout'] >= 2 and d['size'] >= 0x160 and len(raw) >= 0x160:
        d.update(zip(FIELDS3, struct.unpack_from('<8I', raw, 0x140)))
    if d['layout'] >= 2 and d['size'] >= 0x170 and len(raw) >= 0x170:
        d.update(zip(FIELDS4, struct.unpack_from('<4I', raw, 0x160)))
    if d['layout'] >= 2 and d['size'] >= 0x180 and len(raw) >= 0x180:
        d.update(zip(FIELDS5, struct.unpack_from('<4I', raw, 0x170)))
    if d['layout'] >= 2 and d['size'] >= 0x190 and len(raw) >= 0x190:
        d.update(zip(FIELDS6, struct.unpack_from('<4I', raw, 0x180)))
        d['pool_state'] = s32(d['pool_state'])
    if d['layout'] >= 2 and d['size'] >= 0x1A0 and len(raw) >= 0x1A0:
        d.update(zip(FIELDS7, struct.unpack_from('<4I', raw, 0x190)))
        d['otab_state'] = s32(d['otab_state'])
    return d


def report2(d, read=None):
    print('v2: tail2 %s, v2 step %d/6' % ('OK' if d['tail2'] == TAIL2 else 'BAD 0x%08X' % d['tail2'], d['v2_step']))
    print('registry: state %d = %s; rows %d, slots published %d, dense rows at 0x%08X, file %d B; items %d, fx %d, '
          'flag ranges %d (%d flags; 2.4.x: bitmap bits); feat_live 0x%X (%s); first_bad 0x%X' % (
              d['reg_state'], REG_STATES.get(d['reg_state'], '?'), d['reg_rows'], d['reg_slots'], d['reg_addr'],
              d['reg_file_size'], d['item_count'], d['fx_count'], d['flag_ranges'] & 0xFFFF, d['flag_ranges'] >> 16,
              d['feat_live'],
              ','.join(n for i, n in enumerate(FEATURES) if d['feat_live'] >> i & 1) or '-', d['first_bad']))
    print('stubs: state %d = %s; header 0x%08X count %d written 0x%X' % (
        d['stub_state'], STUB_STATES.get(d['stub_state'], '?'), d['stub_hdr'], d['stub_count'], d['stub_written']))
    if 'abi_disc' in d:
        print('stub ABI: disc 0x%08X module 0x%08X (%s); owners TRI 0x%X, EE_HIT 0x%X, EE_GUARD 0x%X (bit = owner - 33); '
              'aux records TRI %d EE %d' % (d['abi_disc'], d['abi_module'], 'match' if d['abi_disc'] == d['abi_module']
                                             else 'MISMATCH', d['owners_tri'], d['owners_ee'] & 0xFFFF,
                                             d['owners_ee'] >> 16, d['aux_rows'] & 0xFF, d['aux_rows'] >> 8 & 0xFF))
        if d['version'] >= 0x00020200:
            print('step 2: owners REFLECT_GUARD 0x%X, C2 (reflect | EE_GUARD) 0x%X, HELM (Crown) 0x%X' % (
                d['owners_reflect'] & 0xFFFF, d['owners_reflect'] >> 16, d['owners_helm']))
        if d['version'] >= 0x00020300:
            print('step 3: owners SHIELD (Save the King, item_fx REFLECT_POWER) 0x%X' % d['owners_shield'])
        if 'owners_items' in d:
            print('step 4: owners ITEM_OWNER 0x%X, start-owned 0x%X, EX-page pictures 0x%X, ITEM_SCALING 0x%X; '
                  'start items %d, scale entries %d, item_owner range %d; menu guard refusals %d' % (
                      d['owners_items'] & 0xFFFF, d['owners_items'] >> 16, d['owners_pics_scale'] & 0xFFFF,
                      d['owners_pics_scale'] >> 16, d['item_info'] & 0xFF, d['item_info'] >> 8 & 0xFF,
                      d['item_info'] >> 16, d['menu_guard']))
        if 'roster_info' in d:
            ri = d['roster_info']
            print('roster id (E7): EXTRA.REG %s, EXTRA.IDX %s -> %s; files without an id %s; REG stub ABI 0x%08X' % (
                '0x%08X' % d['roster_reg'] if ri & 4 else 'no id (old 0x40 header)',
                ('0x%08X' % d['roster_idx'] if ri & 2 else 'no id (old 0x20 header)') if ri & 1 else 'missing / refused',
                'MISMATCH' if d['reg_state'] == -9 else 'same' if ri & 6 == 6 and d['roster_reg'] == d['roster_idx']
                else 'not compared (one side without an id)', 'accepted (transition)' if ri & 0x100 else 'refused',
                d['reg_abi']))
        if 'pool_state' in d:
            print('picture pool (P2.14): %s, +%d objects at 0x%08X (%d B)' % (
                POOL_STATES.get(d['pool_state'], str(d['pool_state'])), d['pool_extra'], d['pool_nodes'],
                d['pool_bytes']))
        if 'otab_state' in d:
            print('owner tables (P3.3): %s, slots 0x%08X (%d published), %d B at 0x%08X' % (
                OTAB_STATES.get(d['otab_state'], str(d['otab_state'])), d['otab_slots'], bin(d['otab_slots']).count('1'),
                d['otab_bytes'], d['otab_addr']))
    calls = d['stub_calls']
    names = STUB_NAMES if d['version'] >= 0x00020200 else STUB_NAMES_S1 if d.get('abi_disc') or \
        d['version'] >= 0x00020100 else {0: 'EXRUN'}
    print('stub_calls: %s' % (', '.join('%d %s %d' % (n, names.get(n, ''), c) for n, c in enumerate(calls) if c)
                              or 'all 0'))
    if read is None:
        return
    hd = struct.unpack('<10I', read(0x089A8B24, 40))
    print('XSTB live: magic %s ver %d count %d fnptr_base 0x%08X stub_base 0x%08X fallback 0x%08X-0x%08X; '
          'REG_PTR 0x%08X REG_COUNT %d; word +0x20 0x%08X' % (
              struct.pack('<I', hd[0]), hd[1] & 0xFFFF, hd[1] >> 16, hd[2], hd[3], hd[4], hd[5], hd[6], hd[7], hd[8]))
    if hd[1] & 0xFFFF == 2 and 0x08804000 <= hd[2] < 0x089DD3C0:
        cnt = min(hd[1] >> 16, 32)
        t = struct.unpack('<%dI' % (cnt + 1), read(hd[2] - 4, 4 * (cnt + 1)))
        print('XSTB v2 abi_hash 0x%08X; FN_PTR (n: value = module wrapper / disc fallback / 0 not on disc):' % t[0])
        try:                                    # module base = &module_start - its offset (engine_v2.json)
            import json
            man = 'engine_v2.json' if d['version'] >= 0x00020400 else 'extra/shield/engine_v2_shield.json' \
                if d['version'] >= 0x00020300 else 'extra/reflect/engine_v2_reflect.json' \
                if d['version'] >= 0x00020200 else 'extra/tri2/engine_v2_tri2.json'
            ms = int(json.load(open(os.path.join(HERE, man)))['symbols_from_module_base']['module_start'], 16)
        except (OSError, KeyError, ValueError):
            ms = None
        base = d['base'] - ms if ms is not None and d['version'] >= 0x00020100 else None
        for n in range(cnt):
            v = t[1 + n]
            if not v:
                continue
            where = 'fallback' if hd[4] <= v < hd[5] else 'module +0x%X' % (v - base) if base and v >= base else '?'
            print('  %2d %-14s 0x%08X %s' % (n, names.get(n, ''), v, where))
    if d['reg_addr'] and d['reg_slots']:
        raw = read(d['reg_addr'], 64 * min(d['reg_slots'], 31))
        for i in range(len(raw) // 64):
            own, fl, feat = struct.unpack_from('<BBH', raw, 64 * i)
            mult, = struct.unpack_from('<f', raw, 64 * i + 0x28)
            print('  slot %d (owner %d): owner byte %d flags %d feat 0x%X ex_run_mult %.7f' % (
                i, 33 + i, own, fl, feat, mult))


def report(d, read=None):
    print('status block 0x%08X  layout %d size 0x%X  engine %d.%d.%d  module_start 0x%08X%s' % (
        d['self'], d['layout'], d['size'], d['version'] >> 16, d['version'] >> 8 & 0xFF, d['version'] & 0xFF,
        d['base'], ' (base = this - 0x124)' if d['layout'] == 1 else ' (v2: &module_start; module base = it - the '
        'module_start offset in engine_v2.json; 0x1FC on the 2.0 pilot)'))
    print('state %d = %s;  step %d/8' % (d['state'], STATES.get(d['state'], '?'), d['step']))
    print('warn 0x%X%s' % (d['warn'], ''.join('\n  - ' + t for b, t in WARN.items() if d['warn'] & b)))
    print('rows: file %d, live %d at 0x%08X, rejected %d (first %08x), overrides %d; disc PACKAGE_INFO rows scanned %d;'
          ' PACKAGE.BIN %d B' % (d['file_rows'], d['count'], d['rows'], d['rejected'], d['first_rejected'],
                                 d['overrides'], d['info_rows'], d['pkg_size']))
    print('lookups %d, hits %d (rows 0-3: %d %d %d %d), last hit %08x, last hash %08x' % (
        d['lookups'], d['hits'], d['row_hits0'], d['row_hits1'], d['row_hits2'], d['row_hits3'], d['last_hit'],
        d['last_hash']))
    print('hook 0x%08X: written/read back 0x%08X, guard saw 0x%08X, guard mode %d; boot free max %d total %d; api 0x%08X'
          % (d['hook_at'], d['hook_word'], d['guard_seen'], d['guard_mode'], d['boot_max'], d['boot_total'], d['api']))
    if read is None:
        return
    if d['count'] and d['rows']:
        raw = read(d['rows'], 12 * min(d['count'], 16))
        for i in range(len(raw) // 12):
            print('  row %d: %08x sector %d size %d' % ((i,) + struct.unpack_from('<III', raw, 12 * i)))
    if d['api']:
        a = struct.unpack('<12I', read(d['api'], 48))
        print('api: magic %s ver %d size %d registry 0x%08X count %d find_row 0x%08X feature 0x%08X status 0x%08X' % (
            struct.pack('<I', a[0]), a[1] & 0xFFFF, a[1] >> 16, a[2], a[3], a[4], a[5], a[6]))
    if d['layout'] >= 2 and 'stub_calls' in d:
        report2(d, read)
    hw = struct.unpack('<I', read(d['hook_at'], 4))[0]
    print('word at 0x%08X now: 0x%08X (%s)' % (d['hook_at'], hw, 'our jal' if hw == d['hook_word'] and hw else
                                              'vanilla jal 0x08871288' if hw == 0x0E21C4A2 else
                                              'JIT marker' if hw >> 26 == 0x1A else 'other'))


def selftest():
    a = 0x09B8E1E0
    w = [0] * 32
    w[0], w[1], w[2], w[3], w[4], w[5], w[31], w[30] = MAGIC, 1 | 0x80 << 16, a, 0x09B8DB24, 0x10000, 2, TAIL, 8
    blk = struct.pack('<32I', *w)
    buf = b'\0' * 0x1E0 + blk + b'XTRA' + b'\0' * 60
    found = find(buf, 0x09B8E000)
    assert found == [a], found
    d = decode(blk)
    assert d['state'] == 2 and d['layout'] == 1 and d['size'] == 0x80
    report(d)
    w[1], w[5] = 2 | 0x140 << 16, 0xFFFFFFFF
    v2 = [2, 1, 0x09B90000, 220, 2, 0x089A8B24, 1, 1, 0x1F7, 4, 4, 383, 0, 1, 6, TAIL2] + [0] * 32
    v2[16] = 1234
    d = decode(struct.pack('<32I', *w) + struct.pack('<48I', *v2))
    assert d['layout'] == 2 and d['state'] == -1 and d['reg_state'] == 2 and d['stub_state'] == 2
    assert d['stub_calls'][0] == 1234 and d['tail2'] == TAIL2
    report(d)
    report2(d)
    w[1], w[4] = 2 | 0x170 << 16, 0x00020400                       # engine 2.4 block (P2.4 step 4)
    v3 = [0x2F2EAE84, 0x2F2EAE84, 1, 0x10001, 0x101, 0x10001, 1, 1, 0x10001, 0x10001, 0x40404, 0]
    d = decode(struct.pack('<32I', *w) + struct.pack('<48I', *v2) + struct.pack('<12I', *v3))
    assert d['size'] == 0x170 and d['owners_items'] == 0x10001 and d['item_info'] == 0x40404 and d['menu_guard'] == 0
    report2(d)
    w[1], w[4] = 2 | 0x180 << 16, 0x00020600                       # engine 2.6.0 block (P2.9b, E7 roster id)
    v2[0] = 0xFFFFFFF7
    d = decode(struct.pack('<32I', *w) + struct.pack('<48I', *v2) + struct.pack('<12I', *v3) +
               struct.pack('<4I', 0x5EC0FFEE, 0x0BADF00D, 0x107, 0x2F2EAE84))
    assert d['size'] == 0x180 and d['reg_state'] == -9 and d['roster_reg'] == 0x5EC0FFEE and d['roster_info'] == 0x107
    report2(d)
    w[1], w[4] = 2 | 0x190 << 16, 0x00020700                       # engine 2.7.0 block (P2.14 picture pool)
    v2[0] = 2
    d = decode(struct.pack('<32I', *w) + struct.pack('<48I', *v2) + struct.pack('<12I', *v3) +
               struct.pack('<4I', 0x5EC0FFEE, 0x5EC0FFEE, 0x107, 0x2F2EAE84) + struct.pack('<4I', 2, 256, 0x09A00000, 7168))
    assert d['size'] == 0x190 and d['pool_state'] == 2 and d['pool_extra'] == 256 and d['pool_bytes'] == 7168
    report2(d)
    w[1], w[4] = 2 | 0x1A0 << 16, 0x00020800                       # engine 2.8.0 block (P3.3 owner tables)
    d = decode(struct.pack('<32I', *w) + struct.pack('<48I', *v2) + struct.pack('<12I', *v3) +
               struct.pack('<4I', 0x5EC0FFEE, 0x5EC0FFEE, 0x107, 0x2F2EAE84) + struct.pack('<4I', 2, 256, 0x09A00000, 7168)
               + struct.pack('<4I', 2, 0x7FFFF, 4960, 0x09A10000))
    assert d['size'] == 0x1A0 and d['otab_state'] == 2 and d['otab_slots'] == 0x7FFFF and d['otab_bytes'] == 4960
    report2(d)
    print('selftest OK')


def main():
    if '--selftest' in sys.argv:
        return selftest()
    sys.path.insert(0, os.path.join(ROOT, 'tools/scripts'))
    import websocket
    import ppdbg
    port = sys.argv[1]
    ws = websocket.create_connection('ws://127.0.0.1:%s/debugger' % port, timeout=90, suppress_origin=True)

    def read(addr, size):
        return ppdbg.read(ws, addr, size)
    if len(sys.argv) > 2:
        hits = [int(sys.argv[2], 0)]
    else:
        hits, step = [], 0x40000
        ranges = list(range(0x09800000, USER_HI, step)) + list(range(USER_LO, 0x09800000, step))
        for base in ranges:
            hits += find(read(base, min(step + 0x80, USER_HI - base)), base)
            if hits:
                break
    if not hits:
        sys.exit('no XTRA status block in user RAM: EXTRA.PRX not loaded/started (check the PPSSPP log for '
                 'sceKernelLoadModule(...EXTRA.PRX))')
    watch = None
    if '--watch' in sys.argv:
        watch = float(sys.argv[sys.argv.index('--watch') + 1])
    for a in hits:
        head = decode(read(a, 0x80))
        size = (0x1A0 if head['size'] >= 0x1A0 else 0x190 if head['size'] >= 0x190 else 0x180 if head['size'] >= 0x180 else 0x170 if head['size'] >= 0x170 else 0x160 if head['size'] >= 0x160
                else 0x140) if head['layout'] >= 2 else 0x80
        d = decode(read(a, size))
        report(d, read)
        if watch and d['layout'] >= 2:
            import time
            t0 = time.time()
            c0 = d['stub_calls']
            time.sleep(watch)
            c1 = decode(read(a, size))['stub_calls']
            dt = time.time() - t0
            print('stub_calls over %.1f s: %s' % (dt, ', '.join(
                '%d %s +%d (%.1f/s)' % (n, (STUB_NAMES if d['version'] >= 0x00020200 else STUB_NAMES_S1).get(n, ''),
                                        (y - x) & 0xFFFFFFFF, ((y - x) & 0xFFFFFFFF) / dt)
                for n, (x, y) in enumerate(zip(c0, c1)) if x or y) or 'no calls'))


if __name__ == '__main__':
    main()
