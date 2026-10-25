"""Summary of reflect_seq.py raw logs (LOG=FILE): the same rules for every disc (P2.4 step 2, notes/phase2/P2.4-reflect.md).

  python3 -I tools/qa/runtime/p24/reflect_sum.py RAW [RAW ...]

Per log (and the total):
  guards          player guard windows: motion 470/471 from its start to the next motion change
  attacks         attacker motions >= 10000 (starts)
  HP reflect      attacker HP drops inside a guard window (+0.6 s) with the attacker's Bravery going to 0 at the same
                  poll: lost == Bravery before (= the game's "hit by his own HP attack" rule) / other
  Bravery moved   player Bravery up and attacker Bravery down at the same poll inside a guard window (+0.6 s)
  guard broken    player motion goes straight from 470/471 to a hurt / blown motion (5xx-7xx)
  player damage   player HP drops inside a guard window (+0.3 s) or right when it is broken
  attacker hurt   attacker motion 5xx-7xx / 9xx starting inside a guard window (+0.6 s)
"""
import sys


def parse(path):
    ev = []
    for ln in open(path):
        p = ln.split()
        if len(p) >= 3 and p[1] in ('P', 'O', 'Pbrv', 'Obrv', 'Php', 'Ohp', 'EX'):
            try:
                ev.append((float(p[0]), p[1], int(p[2])))
            except ValueError:
                pass
    return ev


def summarize(path):
    ev = parse(path)
    cur = {}
    guards, gstart = [], None
    attacks = 0
    hp_ref, hp_other, moved, broken, pdmg, ohurt = [], [], [], [], [], []
    by_t = {}
    for t, k, v in ev:
        by_t.setdefault(t, {})[k] = v

    def in_guard(t, pad):
        return any(a - 0.02 <= t <= b + pad for a, b in guards) or (gstart is not None and t >= gstart)
    for t in sorted(by_t):
        ch = by_t[t]
        prev = dict(cur)
        cur.update(ch)
        if 'P' in ch:
            if ch['P'] in (470, 471) and gstart is None:
                gstart = t
            elif ch['P'] not in (470, 471) and gstart is not None:
                guards.append((gstart, t))
                if 500 <= ch['P'] < 800:
                    broken.append(round(t, 2))
                gstart = None
        if 'O' in ch and ch['O'] >= 10000 and prev.get('O') != ch['O']:
            attacks += 1
        if 'O' in ch and (500 <= ch['O'] < 800 or 900 <= ch['O'] < 1000) and in_guard(t, 0.6):
            ohurt.append(round(t, 2))
        if 'Ohp' in ch and 'Ohp' in prev and ch['Ohp'] < prev['Ohp'] and in_guard(t, 0.6):
            lost, b0 = prev['Ohp'] - ch['Ohp'], prev.get('Obrv')
            b1 = cur.get('Obrv')
            (hp_ref if b0 and lost == b0 and b1 == 0 else hp_other).append((round(t, 2), lost, b0, b1))
        if 'Pbrv' in ch and 'Obrv' in ch and 'Pbrv' in prev and 'Obrv' in prev and ch['Pbrv'] > prev['Pbrv'] and \
                ch['Obrv'] < prev['Obrv'] and in_guard(t, 0.6):
            moved.append((round(t, 2), ch['Pbrv'] - prev['Pbrv'], ch['Obrv'] - prev['Obrv']))
        if 'Php' in ch and 'Php' in prev and ch['Php'] < prev['Php'] and (in_guard(t, 0.3) or round(t, 2) in broken):
            pdmg.append((round(t, 2), prev['Php'] - ch['Php']))
    return dict(guards=len(guards), attacks=attacks, hp_ref=hp_ref, hp_other=hp_other, moved=moved, broken=broken,
                pdmg=pdmg, ohurt=ohurt)


def main():
    tot = {}
    for p in sys.argv[1:]:
        s = summarize(p)
        print('%s: guards %d, attacks %d, HP reflect %d (lost == Bravery, Bravery -> 0) + %d other attacker HP drops, '
              'Bravery moved %d, guard broken %d, player damage while guarding %d, attacker hurt/recoil after a guard %d'
              % (p.split('/')[-1], s['guards'], s['attacks'], len(s['hp_ref']), len(s['hp_other']), len(s['moved']),
                 len(s['broken']), len(s['pdmg']), len(s['ohurt'])))
        print('    HP reflect (t, lost, Bravery before, after): %s' % s['hp_ref'][:12])
        if s['hp_other']:
            print('    other attacker HP drops: %s' % s['hp_other'][:12])
        if s['moved']:
            print('    Bravery moved (t, player +, attacker -): %s' % s['moved'][:12])
        if s['pdmg']:
            print('    player damage (t, HP): %s' % s['pdmg'][:12])
        for k in ('guards', 'attacks'):
            tot[k] = tot.get(k, 0) + s[k]
        for k in ('hp_ref', 'hp_other', 'moved', 'broken', 'pdmg', 'ohurt'):
            tot[k] = tot.get(k, 0) + len(s[k])
    if len(sys.argv) > 2:
        print('TOTAL: %s' % ', '.join('%s %d' % kv for kv in tot.items()))


if __name__ == '__main__':
    main()
