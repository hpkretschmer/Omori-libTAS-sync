#!/usr/bin/env python3
"""check.py: tests of the mole simulation.
1. The base timeline with movie v3's manips (as measured) gives movie v3's three fights (seed 49864743), with the
   Python and the C engine.
2. The C fights give the Python fights' results at random positions of a few seeds."""
import json, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import molesim as ms, cmolesim as cm, seeds as sd

tl = ms.Timeline()
M = json.load(open(os.path.join(HERE, 'manips.json')))
pos = {f[0]: n for n, f in enumerate(tl.frames)}


def manip(P, name):
    o = [x for x in M['map'][str(P)] if x['name'] == name][0]
    return (pos[P - 18], o['ins'], o['pattern'], o['ref'])


v = sd.Values(49864743, 27000, 6000)
want = [(541, 28364, [16, 11, 15], False), (542, 28570, [26, 6, 11], True), (543, 28767, [7, 25, 11], False)]
stages = [[manip(668, 'c1')], [manip(2039, 'k4'), manip(2650, 'c1')], [manip(4046, 'k1'), manip(4070, 'k4')]]
ok = True
for name, S in (('python', ms.Stepper(tl, v)), ('C', cm.CStepper(tl, v))):
    st = S.start(28181)
    for mans, L, (troop, start, dmg, tofu) in zip(stages, (14, 10, 28), want):
        tr, s = S.run_to_battle(st, mans)
        r = S.battle(st, tr, s, L)
        good = (tr, s, r['dmg'], r['tofu']) == (troop, start, dmg, tofu)
        ok &= good
        print('%-6s troop %d start %d dmg %s tofu %s %s' % (name, tr, s, r['dmg'], r['tofu'], 'ok' if good else 'WRONG'))
random.seed(1)
bad = 0
for seed in (49864743, 2685109):
    v = sd.Values(seed, 27000, 100000)
    Cs = cm.CStepper(tl, v)
    for _ in range(20000):
        troop = random.choice((541, 542, 543)); S = random.randrange(28000, 120000); L = random.choice((10, 14, 18))
        a = ms.FIGHTS[troop](tl.tables, v, S, L)
        b = Cs.battle(Cs.start(28181), troop, S, L)
        keys = ('ok', 'block', 'tofu', 'omori', 'dmg', 'crit')
        if a['ok'] != b['ok'] or (a['ok'] and any(a[k] != b[k] for k in keys)):
            bad += 1
print('C fights vs Python: %d differ of 40000' % bad)
ok &= bad == 0
print('all ok' if ok else 'FAILED')
sys.exit(0 if ok else 1)
