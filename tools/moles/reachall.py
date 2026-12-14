#!/usr/bin/env python3
"""reachall.py TROOP NSTATES (SEEDS=bossseeds file): exact min/max of S - S0 over all map manip combinations (3 at most, manips2.json) of
the map stage before TROOP, for NSTATES states (random Boss seeds, their first arrival; the states before the stage
come from playing the fights before at the plain positions)."""
import os, sys, random
troop, nst = int(sys.argv[1]), int(sys.argv[2]); sys.argv = sys.argv[:1]
import molesearch as M, molesim as ms, cmolesim as cm, seeds as sd
tl = ms.Timeline('base.tl.json'); M.CTL = cm.CTl(tl)
opts, bo = M.load_manips('manips2.json', tl)
bounds = {541: (0, 1095), 542: (1095, 2926), 543: (2926, 4880)}
pts = sorted(P for P in opts if bounds[troop][0] <= P < bounds[troop][1])
rows = sd.boss_seeds(os.environ.get('SEEDS', 'bossseeds-k.txt'), ('nothing', 'attack', 'attack+crit', 'twice'))
random.seed(troop); cases = random.sample(rows, 3 * nst)
done = 0; glo = 10**9; ghi = -10**9
for row in cases:
    if done >= nst: break
    arr = M.arrival_options(row, sd.Values(row['seed'], row['total'] - 10, 40000), type('a', (), {'post_boss': None, 'max_post_boss': 0})())
    if not arr: continue
    A = arr[0][0]
    v = sd.Values(row['seed'], A - 10, 40000); st0 = cm.CStepper(tl, v, M.CTL); s = st0.start(A)
    ok = True
    for t in (541, 542, 543):
        if t == troop: break
        r = st0.run_to_battle(s, [])
        if not r or r[0] != t: ok = False; break
        s.i = r[1] + 110             # some battle block (the stage's reach does not depend on it)
    if not ok: continue
    s0 = st0.copy(s); r0 = st0.run_to_battle(s0, [])
    if not r0 or r0[0] != troop: continue
    S0 = r0[1]; lo = hi = 0
    class A_: max_loss = 10 ** 9
    def viable(t, S):
        global lo, hi
        lo = min(lo, S - S0); hi = max(hi, S - S0); return False
    M.map_stage_dfs(st0, s, troop, pts, opts, 3, 0, (), (), A_, viable, bytes, {})
    glo = min(glo, lo); ghi = max(ghi, hi); done += 1
    print(troop, row['seed'], A, 'S - S0 in [%d, %d]' % (lo, hi), 'overall [%d, %d]' % (glo, ghi), flush=True)
