#!/usr/bin/env python3
"""pauseplan.py WALKLOG OUTPLAN [--kmax 10] [--lo F --hi F]: map 95 message box presses other than the first one
(the existing points): each release of a \\! pause after the first and each closing press. Writes a measure.sh plan
(save P-2, ref, k1..kmax inserts before the press, back) and prints the points (movie frame = probe + 18)."""
import argparse, json
ap = argparse.ArgumentParser()
ap.add_argument('walk'); ap.add_argument('plan')
ap.add_argument('--kmax', type=int, default=10)
ap.add_argument('--offset', type=int, default=18)
ap.add_argument('--hi', type=int, default=4900, help='probe frames before the Sad battle')
ap.add_argument('--only', help='only these points (movie frames)')
ap.add_argument('--skip', default='572,596,668,2039,2116,2183,2266,2650,4046,4070,4149,4216,4299,4612,4624')
a = ap.parse_args()
skip = set(int(x) for x in a.skip.split(','))
pts = []
box = None; lastp = None
for line in open(a.walk, errors='replace'):
    f = line.split()
    if not f or f[0] != 'W': continue
    fr = int(f[2])
    if fr > a.hi: break
    if f[1] == 'start':
        box = None if f[4] == 'troop' else dict(start=fr, ref=f[4], text=line.split('"', 1)[1][:40], first=True)
        lastp = None
    elif box and f[1] == 't':
        p = int(f[f.index('p') + 1])
        if lastp == 1 and p == 0:
            pts.append(dict(P=fr + a.offset, probe=fr, how='pause', box=box['start'], text=box['text']))
        lastp = p
    elif box and f[1] == 'close':
        pts.append(dict(P=fr + a.offset, probe=fr, how='close', box=box['start'], text=box['text']))
        box = None
# a pause release in the same frame as an existing point (the first press) is that point
pts = [p for p in pts if not any(abs(p['P'] - s) <= 1 for s in skip)]
if a.only:
    only = set(int(x) for x in a.only.split(','))
    pts = [p for p in pts if p['P'] in only]
with open(a.plan, 'w') as o:
    for n, p in enumerate(pts):
        P = p['P']
        o.write('save %d\n' % (P - 2))
        o.write('variant p%d-ref %d\n' % (P, P + 200))
        for k in range(1, a.kmax + 1):
            o.write('variant p%d-k%d %d +%d:%d\n' % (P, k, P + 200 + k, P, k))
        # back to the plain movie, up to the next point's save (not past it)
        nxt = pts[n + 1]['P'] - 2 if n + 1 < len(pts) else P + 20
        o.write('variant p%d-back %d\n' % (P, min(P + 20, nxt)))
json.dump(pts, open(a.plan + '.points.json', 'w'), indent=0)
for p in pts:
    print(p['P'], p['probe'], p['how'], p['box'], p['text'])
print(len(pts), 'points')
