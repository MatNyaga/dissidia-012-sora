"""Median per-frame ground speed per ppexspeed label (dumps/exspeed_runs.csv): for consecutive motion-2 samples whose
frame counter advanced, v = horizontal distance / frames; median over the run (robust against the acceleration at
the start and a pillar/edge at the end). Read only.
  python3 -I tools/qa/runtime/p24/exspeed_median.py LABEL [LABEL ...]    (prefix match: 'pilot-F' -> its 3 runs)"""
import csv
import math
import os
import statistics
import sys

CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../../dumps/exspeed_runs.csv')


def med(rows):
    run = [r for r in rows if r['motion'] == '2']
    v = []
    for a, b in zip(run, run[1:]):
        df = (int(b['frame']) - int(a['frame'])) & 0xFFFFFFFF
        if df:
            v.append(math.hypot(float(b['x']) - float(a['x']), float(b['z']) - float(a['z'])) / df)
    return (statistics.median(v), len(v)) if v else (float('nan'), 0)


def main():
    rows = list(csv.DictReader(open(CSV)))
    labels = []
    for r in rows:
        if any(r['label'].startswith(p) for p in sys.argv[1:]) and r['label'] not in labels:
            labels.append(r['label'])
    res = {}
    for lab in labels:
        m, n = med([r for r in rows if r['label'] == lab])
        bc = statistics.median(float(r['bc']) for r in rows if r['label'] == lab and r['motion'] == '2')
        res[lab] = (m, bc)
        print('%-28s median speed %.5f units/frame (%d steps)  bc median %.5f' % (lab, m, n, bc))
    for p in sys.argv[1:]:
        n1, ex, n2 = (res.get(p + s) for s in ('-normal1', '-ex', '-normal2'))
        if n1 and ex and n2:
            print('%s: EX/normal1 %.3f  normal2/normal1 %.3f  (bc %.4f / %.4f)' % (
                p, ex[0] / n1[0], n2[0] / n1[0], ex[1] / n1[1], n2[1] / n1[1]))


if __name__ == '__main__':
    main()
