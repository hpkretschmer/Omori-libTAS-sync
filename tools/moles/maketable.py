#!/usr/bin/env python3
"""maketable.py RESULT.json BOSSROWS.txt [MANIPS]: the manip table of a molesearch result (--happy both): the Boss
manips (types and frames from the manips file, default ../bossmanips-w2.txt next to bossseed.py), the Boss fight, the manips
after it, and RNG checkpoints. Frames are those of the original movie (boss/movie.ltm before the Boss, map 95 =
base-snap frame + 34393)."""
import json, os, sys
import seeds as sd
import molesearch as M
r = M.rescore(json.load(open(sys.argv[1])))     # the current scoring (stored results may be older)
rows = [l for l in open(sys.argv[2]) if l.split('  clear:')[0].split(None, 8)[-1].strip() == r['boss_manips'].strip()]
assert rows, 'Boss row not found'
row = rows[0]
mpath = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bossmanips-w2.txt')
clears = dict(zip(r['boss_manips'].split(), row.split('clear:')[1].split()))
opts, info = {}, {}
for l in open(mpath):
    f = l.split('#')[0].split()
    if not f:
        continue
    info[f[0]] = l.split('#', 1)[1].strip() if '#' in l else ''
    opts[f[0]] = {}
    for o in f[2:]:
        if o.startswith('@'):
            continue
        p = o.split(':')
        opts[f[0]][int(p[0])] = (int(p[1]), int(p[2]) if len(p) > 2 else None)
SNAP92, SNAP95 = 11994, 34393
rf = row.split()
print('ROUTE %d: seed %d (%d attacks, %s, %s frames lost in the Boss part, total %s, BERLY wait %s, %s crits, BOSS %s)' % (
    r['loss'], r['seed'], int(rf[1]), rf[2], rf[3], rf[4], rf[5], rf[6], rf[7]))
print('  WTF roll at #%d -> WTF %d' % (sd.wtf_index_with(r['seed'], r['boss_manips'], mpath), sd.wtf_with(r['seed'], r['boss_manips'], mpath)))
print()
print('BEFORE THE BOSS (frames of the original movie, unmanipped; after the White Space box your timesave movie is')
print('10 frames earlier)')
print('%-16s %6s %7s  %-40s %s' % ('manip', 'calls', 'frames', 'what to do', 'box'))
for m in r['boss_manips'].split():
    k = max(m.rfind('+'), m.rfind('-'))
    name, d = m[:k], int(m[k:])
    lost, clr = opts.get(name, {}).get(d, (None, None))
    c = clears.get(m, '')
    if name == 'white-space':
        what = 'Meow box 6360-6641: %d calls more than mashed' % (d - 2) if d < 28 else 'Meow box 6360-6641: both sentences typed'
    elif name.startswith('pre-') or name.startswith('early-'):
        P = int(name.split('-')[1]) + (SNAP92 if name.startswith('pre-') else 0)
        what = 'insert %d empty frame%s before %d' % (lost, 's' if lost > 1 else '', P)
    elif c and not c.endswith('see-file'):
        what = 'clear z/x on %s' % c if lost == 0 else 'insert %d empty frame%s before %s' % (lost, 's' if lost > 1 else '', c.split('-')[0])
    else:
        what = '? (see the manips file)'
    print('%-16s %+6d %7s  %-40s %s' % (name, d, lost, what, info.get(name, '')[:60]))
print()
print('BOSS FIGHT: first fight call #%d (total %s)' % (int(rf[4]) + 1, rf[4]))
print()
print('AFTER THE BOSS (map 92 = original movie frames, map 95 = base-snap frame + %d)' % SNAP95)
for m in r['manips']:
    P, v = m.split(':')
    P, n = int(P), int(v[1:])
    full = P if P > 20000 else P + SNAP95
    where = ('map 92 (after the Boss)' if P > 20000 else 'Angry tutorial box' if 1095 <= P < 1300 else
             'Happy tutorial box' if 2926 <= P < 3100 else 'Sad tutorial box' if P >= 4880 else 'map 95')
    what = ('insert %d empty frame%s before %d' % (n, 's' if n > 1 else '', full) if v[0] in 'kd'
            else 'clear z/x on %d-%d (0 frames)' % (full, full + n - 1))
    kind = {'k': 'completing press late', 'd': 'pause/close press late', 'c': 'clear'}[v[0]]
    print('  %-10s %-24s %-42s %s' % (m, where, what, kind))
print()
print('FIGHTS: arrival roll #%d' % r['arrival'])
for x in r['fights']:
    print('  %-5s OMORI attack at #%d  dmg %s crits %s%s%s' % ({541: 'Angry', 542: 'Happy', 543: 'Sad'}[x['troop']] + ':',
          x['omori'], x['dmg'], x['crit'], '  (3 attacks)' if x.get('mode') == 'attack' else '  (KEL guards)' if x.get('mode') == 'guard' else '',
          '  TOFU' if x['tofu'] else ''))
print('  TOFU total %d' % r['tofu'])
