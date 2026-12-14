#!/usr/bin/env python3
"""minfight.py: the lowest crit cost of each mole fight (and of the 3-attack HAPPY fight) over 4 seeds x 4000 fight
starts with every tutorial box shift: the lower bounds molesearch.py prunes with (LB_ANGRY, LB_HAPPY_*, LB_SAD)"""
import sys, os, collections
sys.argv = ['x']
HERE = os.path.dirname(os.path.abspath(__file__)); os.chdir(HERE); sys.path.insert(0, HERE)
import molesearch as M, molesim as ms, cmolesim as cm, seeds as sd
tl = ms.Timeline(os.path.join(M.HERE, 'base.tl.json')); M.CTL = cm.CTl(tl)
opts, bopts = M.load_manips('manips2.json', tl)
cm.set_happy('both')
shifts = {t: sorted(M.battle_shifts(bopts[t]).items()) for t in (541, 542, 543)}
mins = collections.defaultdict(lambda: 10**9); cnt = collections.Counter()
for seed in (41345270, 139744834, 55614350, 45804465):
    v = sd.Values(seed, 9000, 40000)
    st0 = cm.CStepper(tl, v, M.CTL); scratch = st0.start(28000)
    for S in range(27000, 31000):
        for t in (541, 542, 543):
            for extra, _ in shifts[t]:
                for mode in ((None,) if t != 542 else ('guard', 'attack')):
                    r = st0.battle(scratch, t, S, ms.LETTERS[t] + extra, happy=mode)
                    if not r['ok']: continue
                    if t == 541 and r['attacks'] != 2: continue
                    if t == 543 and r.get('turns') != 3: continue
                    c = M.CRIT * r['crits'] + (M.HAPPY_ATTACK if mode == 'attack' else 0)
                    k = (t, mode); mins[k] = min(mins[k], c); cnt[(k, r['crits'])] += 1
print(dict(mins)); print(sorted(cnt.items()))
