#!/usr/bin/env python3
"""molesearch.py: search seeds (and manips) for the fast tutorial mole fights on top of a fast Boss fight.

For each Boss seed (bossseed.py search --manips file: 5 attacks, BOSS does nothing), the RNG index at the map 95
arrival is computed (Boss end + map 92), then map 95 is simulated (molesim) with combinations of textbox manips:
  - map boxes: complete the box k = 1..10 frames late (k blank frames inserted before the completing press,
    costs k) or clear the completing press (0 frames, only where the movie stays in sync);
  - tutorial boxes in the battles: the same (pure shifts of the battle's RNG, costs k).
Goals: Angry Mole killed by OMORI + KEL (+ AUBREY) without the mole acting; Happy Mole in 3 attacks; Sad Mole by
OMORI, KEL's ANNOY, AUBREY (3 actions, fast) or + HERO (4 actions). Exactly one TOFU from the three moles (the
movie needs one; --tofu any allows others).
Time loss (frames) = Boss loss + manip frames + 17 per critical hit in the mole fights + 140 for HERO's action
(4-action Sad); a 2-attack Angry fight saves 140. Output sorted by time loss.
"""
import argparse, glob, json, math, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import molesim as ms
import cmolesim as cm
CTL = None
import seeds as sd

CRIT = 17          # crit line: measured in the Boss fight and in the Angry fight (2026-12-08)
ACTION = 148      # one attack action in the mole fights: measured 2026-12-08 (Angry, AUBREY skipped: victory 148 frames earlier)
GUARD_SAVE = 41    # Happy Mole with KEL guarding (OMORI + AUBREY attack) vs the 3-attack fight: measured 2026-12-13
                   # (mole's 2nd action to AUBREY's attack 400 frames vs 441, both with an OMORI crit)
PROBE_OFFSET = 18  # probe frame = movie frame - 18 in the snapshot movie

# stages: map points (movie frames of base-snap.ltm) before each fight, then the fight's tutorial box points
STAGES = [('map', 541, [572, 596, 668]), ('battle', 541, None),
          ('map', 542, [2039, 2116, 2183, 2266, 2650]), ('battle', 542, None),
          ('map', 543, [4046, 4070, 4149, 4216, 4299, 4612, 4624]), ('battle', 543, None)]


def load_manips(path, tl):
    """manips.json: map options per point (with timeline position) and battle shift options per troop"""
    M = json.load(open(path))
    pos = {f[0]: n for n, f in enumerate(tl.frames)}
    opts = {}
    for P, lst in M['map'].items():
        opts[int(P)] = [dict(o, pos=pos.get(int(P) - PROBE_OFFSET)) for o in lst]
    battle = {int(t): {int(P): lst for P, lst in d.items()} for t, d in M['battle'].items()}
    return opts, battle


def battle_shifts(points):
    """{shift of the fight's calls: (cost, manips)} with at most one option per point (cheapest per shift)"""
    best = {0: (0, ())}
    for P, lst in points.items():
        new = dict(best)
        for o in lst:
            for e, (c, m) in best.items():
                key = e + o['shift']
                cand = (c + o['cost'], m + ('%d:%s' % (P, o['name']),))
                if key not in new or cand[0] < new[key][0]:
                    new[key] = cand
        best = new
    return best


_COMBOS = {}


def map_combos(points, opts, maxn):
    k = (tuple(points), maxn)
    if k not in _COMBOS:
        _COMBOS[k] = _map_combos(points, opts, maxn)
    return _COMBOS[k]


def _map_combos(points, opts, maxn):
    """manip combinations for a map stage (at most maxn manips, at different points): (cost, names, manips for the
    stepper), cheapest first"""
    import itertools
    single = [(P, o) for P in points for o in opts.get(P, []) if o['pos'] is not None]
    by_point = {}
    for P, o in single:
        by_point.setdefault(P, []).append(o)
    out = [(0, (), [])]
    for n in range(1, maxn + 1):
        for pts in itertools.combinations(sorted(by_point), n):
            for os_ in itertools.product(*(by_point[P] for P in pts)):
                out.append((sum(o['cost'] for o in os_), tuple('%d:%s' % (P, o['name']) for P, o in zip(pts, os_)),
                            [(o['pos'], o['ins'], o['pattern'], o['ref']) for o in os_]))
    out.sort(key=lambda x: x[0])
    return out


_PLISTS = {}


def stage_points(points, opts):
    """the manip points of a map stage in timeline order with their options by cost (cached)"""
    k = (tuple(points), id(opts))
    pl = _PLISTS.get(k)
    if pl is None:
        pl = []
        for P in points:
            os_ = [o for o in opts.get(P, []) if o['pos'] is not None]
            if os_:
                pl.append((P, os_[0]['pos'], sorted([(o['cost'], o['name'], (o['pos'], o['ins'], o['pattern'], o['ref']))
                                                     for o in os_], key=lambda x: x[0])))
        pl.sort(key=lambda x: x[1])
        _PLISTS[k] = pl = (pl, opts)
    return pl[0]


class VFilter:
    """per arrival: can a fight of `troop` starting at S succeed (fn(S)), as a byte table for the C stage search
    (-1 = not computed yet, filled when a leaf asks)"""
    def __init__(self, fn, base, n):
        import ctypes
        self.fn, self.base = fn, base
        self.arr = (ctypes.c_byte * n)(*([-1] * n))

    def __call__(self, S):
        k = S - self.base
        if 0 <= k < len(self.arr):
            if self.arr[k] < 0:
                self.arr[k] = 1 if self.fn(S) else 0
            return self.arr[k] == 1
        return self.fn(S)


def map_stage_dfs(st0, st, troop, points, opts, maxn, loss, mans, fights, args, viable, skey, new, on_leaf=None,
                  count_only=False, rest=0, vfilter=None):
    """all manip combinations of a map stage (at most maxn, at different points, total loss <= max_loss) from state
    st, depth first over the points in timeline order: the state is advanced from point to point once and shared by
    every combination with the same earlier manips (prefix sharing); each combination is simulated alone only from
    its last manip to the battle. Adds the viable end states to `new` (cheapest per state). Returns the number of
    simulations to the battle. rest: a lower bound on the loss still to come after this stage (pruning).
    vfilter: a VFilter of the fights that can succeed (the C search skips leaves without one; with --engine c and
    without --py-dfs the whole search runs in C, cmolesim.stage_dfs)."""
    plist = stage_points(points, opts)
    count = [0]
    if getattr(args, 'c_dfs', False) and hasattr(st0, 'stage_dfs'):
        vf = vfilter or VFilter(lambda S: viable(troop, S), st.i - 3000, 12000)

        def cleaf(x, S, names, nch, cost):
            if not vf(S):
                return
            r = (troop, S)
            if on_leaf is not None:
                on_leaf(x, r, nch, cost, names)
                return
            if not viable(troop, S):
                return
            key = skey(x)
            cand = (loss + cost, mans + names, fights, x, r)
            if key not in new or cand[0] < new[key][0]:
                new[key] = cand
        return st0.stage_dfs(st, troop, plist, maxn, args.max_loss - loss - rest, args.memo, vf.arr, vf.base, cleaf)

    def leaf(s, chosen, cost, names):
        x = st0.copy(s)
        r = st0.run_to_battle(x, chosen)
        count[0] += 1
        if not r or r[0] != troop:
            return
        if on_leaf is not None:
            on_leaf(x, r, len(chosen), cost, names)
            return
        if not viable(troop, r[1]):
            return
        key = skey(x)
        cand = (loss + cost, mans + names, fights, x, r)
        if key not in new or cand[0] < new[key][0]:
            new[key] = cand

    memo = {}

    def dfs(s, i0, chosen, cost, names):
        # memo: a node with the same state, the same manips still taking effect (inserts to come or overrides of
        # the letter calls ahead) and as many manips used has the same subtree; skip it unless cheaper now
        if args.memo:
            pos = s.pos
            active = tuple((m[0], m[1], id(m[2])) for m in chosen if m[0] + len(m[3]) > pos or m[0] >= pos)
            key = (bytes(s), active, len(chosen))
            if key in memo and memo[key] <= cost:
                return
            memo[key] = cost
        leaf(s, chosen, cost, names)
        if len(chosen) >= maxn:
            return
        cur = st0.copy(s)
        for j in range(i0, len(plist)):
            P, pos, olist = plist[j]
            if cur.pos > pos:
                continue
            if st0.run_manips_until(cur, chosen, pos):
                return                      # the battle comes before this point
            for oc, oname, om in olist:
                if loss + cost + oc + rest > args.max_loss:
                    break
                dfs(cur, j + 1, chosen + [om], cost + oc, names + ('%d:%s' % (P, oname),))

    if loss + rest <= args.max_loss:
        dfs(st, 0, [], 0, ())
    return count[0]


# ------------------------------------------------------------------------------------------------------------
# --happy both (2026-12-13 evening, user's rules): 2-attack Angry, Happy with KEL guarding (baseline) or 3 attacks
# (+HAPPY_ATTACK), 3-action Sad, any number of TOFU (+TOFU_EXTRA each beyond the first). Manips: up to --max-map
# per stage; for 3-attack Happy routes at most --hs-budget map manips before Happy and Sad together (guard routes:
# the stage limits). Streaming over the stages (no state lists after the Angry fight): memory stays small.
# ------------------------------------------------------------------------------------------------------------
LAST_STAT = {}
HAPPY_ATTACK = 56  # user 2026-12-14: a 3-attack Happy fight loses 56 frames against KEL guarding (was 39: crit counted twice)
TOFU_EXTRA = 33    # user 2026-12-13: each TOFU beyond the first (replaced 2026-12-14 by tofu_cost)
ANGRY_SCHEME = 2   # user 2026-12-14: no negative scores; a 2-attack Angry fight is 0 and a 3-attack one +ACTION
                   # (scheme 1 before: 2 attacks -ACTION, 3 attacks 0, i.e. every route 148 lower)
TOFU_SCHEME = 3    # user 2026-12-14: 0 TOFU lose 17 frames (picking one up later: 50 vs 33 for a victory line),
                   # 1 or 2 lose nothing, each one more 33 (its victory line)


def tofu_cost(n, scheme=TOFU_SCHEME):
    if scheme == 3:
        return 17 if n == 0 else 0 if n <= 2 else 33 * (n - 2)
    if scheme == 2:                       # briefly on 2026-12-14 (wrong numbers)
        return 33 if n == 0 else 0 if n <= 2 else 17 * (n - 2)
    return TOFU_EXTRA * max(0, n - 1)     # scheme 1 (2026-12-13)


# lower bounds of the fight losses (crits, 3-attack Happy) for pruning, 2026-12-14: measured over 4 seeds x 4000
# starts x all box shifts (minfight.py) and true for all 3852 stored results: Angry >= 1 crit, Happy guard 2 crits, Happy 3-attack >= 1 crit + HAPPY_ATTACK, Sad 3-action 2 crits
LB_ANGRY = CRIT
LB_HAPPY_GUARD = 2 * CRIT
LB_HAPPY_ATTACK = CRIT + HAPPY_ATTACK
LB_SAD = 2 * CRIT


def points_of(troop):
    return [p for k, t, p in STAGES if k == 'map' and t == troop][0]


def search_both(row, tl, opts, battle_opts, args, results, v, A, cost92, names92, rolls92, good3, angry_only=False,
                angry_items=None):
    """angry_only: returns (simulations, the post-Angry states as picklable items); angry_items: continues from
    such items (the Angry stage is skipped)"""
    seed = row['seed']
    st0 = cm.CStepper(tl, v, CTL)
    skey = lambda x: bytes(x)
    n = [0]
    scratch = st0.start(A)
    shifts = {t: sorted(battle_shifts(battle_opts[t]).items()) for t in (541, 542, 543)}
    fcache = {}
    maxmap = [int(x) for x in str(args.max_map).split(',')]

    def fight(troop, S, extra, mode=None):
        k = (troop, S, extra, mode)
        r = fcache.get(k)
        if r is None:
            r = st0.battle(scratch, troop, S, ms.LETTERS[troop] + extra, happy=mode)
            if r['ok']:
                if troop == 541 and r['attacks'] != 2: r = {'ok': False}
                if troop == 543 and r.get('turns') != 3: r = {'ok': False}
            fcache[k] = r
        return r

    vcache = {}

    def viable(troop, S, modes=(None,)):
        k = (troop, S, modes)
        if k not in vcache:
            vcache[k] = any(fight(troop, S, e, m)['ok'] for e, _ in shifts[troop] for m in modes)
        return vcache[k]

    def tofu_loss(fights):
        return tofu_cost(sum(f['tofu'] for f in fights))

    # fights that can succeed at S (any box shift; HAPPY: guard or 3 attacks), as tables for the C stage search
    vf = {541: VFilter(lambda S: viable(541, S), A - 3000, 12000),
          542: VFilter(lambda S: viable(542, S, ('guard', 'attack')), A - 3000, 12000),
          543: VFilter(lambda S: viable(543, S), A - 3000, 12000)}

    # ---- Angry: map stage (cheapest state per key) and the fight
    angry = {}
    new = {}
    if angry_items is not None:
        new = {}
    else:
        st = st0.start(A)
        n[0] += map_stage_dfs(st0, st, 541, points_of(541), opts, maxmap[0], row['lost'] + cost92, (), (), args,
                              lambda t, S: viable(541, S), skey, new,
                              rest=LB_ANGRY + min(LB_HAPPY_GUARD, LB_HAPPY_ATTACK) + LB_SAD, vfilter=vf[541])
    for loss, mans, fights, s, (tr, S) in new.values():
        for extra, (cost, names) in shifts[541]:
            res = fight(541, S, extra)
            if not res['ok']:
                continue
            res = dict(res, troop=541)
            l2 = loss + cost + CRIT * res['crits']          # 2-attack Angry = 0 (ANGRY_SCHEME 2)
            if l2 + min(LB_HAPPY_GUARD, LB_HAPPY_ATTACK) + LB_SAD > args.max_loss:
                continue
            s2 = st0.copy(s); s2.i = S + res['block']
            key = (skey(s2), res['tofu'])
            if key not in angry or l2 < angry[key][0]:
                angry[key] = (l2, mans + names, (res,), s2)
    del new

    # ---- Sad: prefilter (a viable start within the stage's reach), map stage, the fight -> results
    stat = dict(happy_leaves=0, sad_entries=0, sad_keys=set(), sad_pass=0, sad_sims=0)

    sad_seen = {}

    def sad_stage(x2, loss, mans, fights, cap):
        stat['sad_entries'] += 1
        key = (bytes(x2), cap, sum(f['tofu'] for f in fights))
        if key in sad_seen and sad_seen[key] <= loss:
            return            # the same state (same manip budget, TOFU so far) was searched at no higher loss
        sad_seen[key] = loss
        stat['sad_keys'].add(key[0])
        s = st0.copy(x2)
        r0 = st0.run_to_battle(s, [])
        n[0] += 1
        if not r0 or r0[0] != 543:
            return
        S0 = r0[1]
        if not any(viable(543, X) for X in range(S0 - args.sad_window[0], S0 + args.sad_window[1] + 1)):
            return
        stat['sad_pass'] += 1

        def sad_leaf(x, r, nch, cost, names):
            S = r[1]
            for extra, (c2, nm2) in shifts[543]:
                res = fight(543, S, extra)
                if not res['ok']:
                    continue
                res = dict(res, troop=543)
                fs = fights + (res,)
                l3 = loss + cost + c2 + CRIT * res['crits'] + tofu_loss(fs)
                if l3 > args.max_loss:
                    continue
                results.append(dict(seed=seed, loss=l3, boss_lost=row['lost'], boss_manips=row['boss_manips'],
                                    arrival=A, rolls92=rolls92, manips=names92 + mans + names + nm2,
                                    tofu=sum(f['tofu'] for f in fs), scheme='both', crit=CRIT, action=ACTION,
                                    happy_attack=HAPPY_ATTACK, tofu_extra=TOFU_EXTRA, tofu_scheme=TOFU_SCHEME,
                                    angry_scheme=ANGRY_SCHEME,
                                    fights=[dict(troop=f['troop'], dmg=f['dmg'], crit=f['crit'], mode=f.get('mode'),
                                                 turns=f.get('turns', f.get('attacks')), tofu=f['tofu'], omori=f['omori'])
                                            for f in fs]))
                if len(results) > 4 * args.keep:          # keep the cheapest only
                    results.sort(key=lambda r: r['loss']); del results[args.keep:]
        k = map_stage_dfs(st0, x2, 543, points_of(543), opts, cap, loss, mans, fights, args, None, skey, None,
                          on_leaf=sad_leaf, rest=LB_SAD, vfilter=vf[543])
        n[0] += k; stat['sad_sims'] += k

    if angry_only:
        return n[0], [(l1, mans1, fights1, bytes(s1)) for l1, mans1, fights1, s1 in sorted(angry.values(), key=lambda a: a[0])]
    if angry_items is not None:
        angry = {k: (l1, mans1, fights1, cm.State.from_buffer_copy(b)) for k, (l1, mans1, fights1, b) in enumerate(angry_items)}

    # ---- Happy: per Angry state; guard routes up to maxmap[1] manips (only if a guard kill is within reach),
    # 3-attack routes up to hs_budget manips here and hs_budget - (these) before Sad
    for l1, mans1, fights1, s1 in sorted(angry.values(), key=lambda a: a[0]):
        s = st0.copy(s1)
        r0 = st0.run_to_battle(s, [])
        n[0] += 1
        if not r0 or r0[0] != 542:
            continue
        S0 = r0[1]
        guard_ok = any(viable(542, X, ('guard',)) for X in range(S0 - args.happy_window[0], S0 + args.happy_window[1] + 1))
        hmax = maxmap[1] if guard_ok else min(maxmap[1], args.hs_budget)

        def happy_leaf(x, r, nch, cost, names, l1=l1, mans1=mans1, fights1=fights1):
            stat['happy_leaves'] += 1
            if os.environ.get('MOLESTATS') and stat['happy_leaves'] % 200 == 0:
                print('    ... happy leaves %d, sad entries %d (%d distinct), pass %d, sad sims %d' % (
                    stat['happy_leaves'], stat['sad_entries'], len(stat['sad_keys']), stat['sad_pass'], stat['sad_sims']),
                    file=sys.stderr, flush=True)
            S = r[1]
            for mode in ('guard', 'attack'):
                if mode == 'attack' and nch > args.hs_budget:
                    continue
                for extra, (c2, nm2) in shifts[542]:
                    res = fight(542, S, extra, mode)
                    if not res['ok']:
                        continue
                    res = dict(res, troop=542, mode=mode)
                    l2 = l1 + cost + c2 + CRIT * res['crits'] + (HAPPY_ATTACK if mode == 'attack' else 0)
                    if l2 + LB_SAD > args.max_loss:
                        continue
                    x2 = st0.copy(x); x2.i = S + res['block']
                    cap = maxmap[2] if mode == 'guard' else min(maxmap[2], args.hs_budget - nch)
                    sad_stage(x2, l2, mans1 + names + nm2, fights1 + (res,), cap)
        k = map_stage_dfs(st0, s1, 542, points_of(542), opts, hmax, l1, mans1, fights1, args, None, skey, None,
                          on_leaf=happy_leaf,
                          rest=(LB_HAPPY_GUARD if guard_ok else LB_HAPPY_ATTACK) + LB_SAD, vfilter=vf[542])
        n[0] += k             # (not n[0] += f(): the Sad stage adds to n[0] during the call)
        LAST_STAT['sad_pass'] = stat['sad_pass']
        if os.environ.get('MOLESTATS'):
            print('  angry state: happy leaves %d, sad entries %d (%d distinct), pass %d, sad sims %d, sims %d' % (
                stat['happy_leaves'], stat['sad_entries'], len(stat['sad_keys']), stat['sad_pass'], stat['sad_sims'],
                n[0]), file=sys.stderr, flush=True)
    return n[0]


def rescore(r):
    """a stored result with the current CRIT and ACTION (results without them used 17 and 140)"""
    if r.get('scheme') == 'both':
        # results stored with another HAPPY_ATTACK (39 until 2026-12-14): rescore their 3-attack Happy fight
        if r['fights'][1].get('mode') == 'attack' and r.get('happy_attack', 39) != HAPPY_ATTACK:
            r['loss'] += HAPPY_ATTACK - r.get('happy_attack', 39)
            r['happy_attack'] = HAPPY_ATTACK
        # results stored with another TOFU scoring (scheme 1 until 2026-12-14)
        if r.get('tofu_scheme', 1) != TOFU_SCHEME:
            r['loss'] += tofu_cost(r['tofu']) - tofu_cost(r['tofu'], r.get('tofu_scheme', 1))
            r['tofu_scheme'] = TOFU_SCHEME
        return rescore_angry(r)
    f = r['fights']
    if r.get('angry_scheme', 1) == 1:
        # scheme 1 results: their ACTION was r['action'] (140 if missing) on the 2-attack Angry (-) and 4-action Sad (+)
        n = sum(x['turns'] == 2 for x in f[:1]) * -1 + sum(x['turns'] == 4 for x in f[2:])
        r['loss'] += (ACTION - r.get('action', 140)) * n
    crits = sum(sum(x['crit']) for x in f)
    r['loss'] += (CRIT - r.get('crit', 17)) * crits
    r['action'], r['crit'] = ACTION, CRIT
    return rescore_angry(r)


def rescore_angry(r):
    """scheme 1 (2-attack Angry -ACTION, 3 attacks 0) -> scheme 2 (2 attacks 0, 3 attacks +ACTION): +ACTION either way"""
    if r.get('angry_scheme', 1) != ANGRY_SCHEME:
        r['loss'] += ACTION
        r['angry_scheme'] = ANGRY_SCHEME
    return r


def fight_loss(r):
    """(old single-mode search, --happy attack|guard) no negative parts since 2026-12-14: 3-attack Angry and 4-action
    Sad +ACTION, Happy with KEL guarding 0 and 3 attacks +HAPPY_ATTACK (was: 2-attack Angry -ACTION, guard -GUARD_SAVE)"""
    loss = CRIT * r['crits']
    if r['troop'] == 541 and r['attacks'] != 2:
        loss += ACTION
    if r['troop'] == 543 and r['turns'] == 4:
        loss += ACTION
    if r['troop'] == 542 and HAPPY == 'attack':
        loss += HAPPY_ATTACK
    return loss


HAPPY = 'attack'


def arrival_options(row, v, args):
    """[(arrival index, frames, post-Boss manips)], the cheapest per arrival index"""
    end = sd.boss_end(row['seed'], row['total'])
    if end is None:
        return []
    out = {}
    for shift, (cost, names) in (POST_BOSS['pre'] if args.post_boss else {0: (0, ())}).items():
        for extra, cost2, names2 in (POST_BOSS['post'] if args.post_boss else [({}, 0, ())]):
            if cost + cost2 > args.max_post_boss:
                continue
            a = sd.arrival(row['seed'], row['total'], v, shift, extra, end)
            if a and (a[0] not in out or cost + cost2 < out[a[0]][1]):
                out[a[0]] = (a[0], cost + cost2, names + names2, a[1])
    return sorted(out.values(), key=lambda o: o[1])


POST_BOSS = None


def plan_seed(row, tl, args):
    """the arrivals of a seed to search: [(row, A, frames, manips, rolls92, good3)]"""
    v = sd.Values(row['seed'], row['total'] - 10, 40000)
    good3 = None
    out = []
    for A, cost92, names92, rolls92 in arrival_options(row, v, args):
        if args.sad3:
            if good3 is None:
                good3 = [X for X in range(A - 2000, A + 6000)
                         if v(X + 4) < 0.05 and v(X + 19) < 0.03 and ms.sad(tl.tables, v, X - 41, 0).get('turns') == 3]
            # the Sad fight's OMORI attack is near arrival + 627 (base movie); manips move it by a few hundred
            if not any(A + 627 - args.reach[0] <= X <= A + 627 + args.reach[1] for X in good3):
                continue
        out.append((row, A, cost92, names92, rolls92, good3))
    return out


def run_job(job, tl, opts, battle_opts, args, results):
    row, A, cost92, names92, rolls92, good3 = job
    v = sd.Values(row['seed'], row['total'] - 10, 40000)
    if args.happy == 'both':
        return search_both(row, tl, opts, battle_opts, args, results, v, A, cost92, names92, rolls92, good3)
    return search_arrival(row, tl, opts, battle_opts, args, results, v, A, cost92, names92, rolls92, good3)


def search_arrival(row, tl, opts, battle_opts, args, results, v, A, cost92, names92, rolls92, good3):
    seed = row['seed']
    st0 = cm.CStepper(tl, v, CTL) if args.engine == 'c' else ms.Stepper(tl, v)
    skey = (lambda x: bytes(x)) if args.engine == 'c' else (lambda x: (x[0], x[1], x[2], tuple(tuple(w) for w in x[3])))
    base_loss = row['lost'] + cost92
    n = 0
    # states: (loss, manips, fights, stepper state); after a map stage also the battle (troop, S) reached
    states = [(base_loss, (), (), st0.start(A))]
    # can a fight starting at S succeed (with any tutorial box shift, the stage filters)? Map stage states whose
    # battle cannot are dropped at once (memory: millions of states otherwise)
    scratch = st0.start(A)
    shifts_of = {t: sorted(battle_shifts(battle_opts[t])) for t in (541, 542, 543)}
    viable_cache = {}

    def viable(troop, S):
        k = (troop, S)
        if k not in viable_cache:
            ok = False
            for extra in shifts_of[troop]:
                res = st0.battle(scratch, troop, S, ms.LETTERS[troop] + extra)
                if not res['ok']:
                    continue
                if troop == 541 and args.angry2 and res['attacks'] != 2:
                    continue
                if troop == 543 and args.sad3 and res.get('turns') != 3:
                    continue
                ok = True
                break
            viable_cache[k] = ok
        return viable_cache[k]
    for kind, troop, points in STAGES:
        new = {}
        if kind == 'map':
            maxn = int(str(args.max_map).split(',')[troop - 541])
            combos = map_combos(points, opts, maxn) if (args.engine != 'c' or args.no_prefix) else []
            for loss, mans, fights, st in states:
                if troop == 543 and good3 is not None:
                    # the Sad fight's start varies by -50..+77 calls with the manips (measured on 7 seeds,
                    # 100k combinations): skip the state unless a good position is in a wider window
                    s = st0.copy(st)
                    r0 = st0.run_to_battle(s, [])
                    n += 1
                    if not r0:
                        continue
                    lo = r0[1] + 41 + ms.LETTERS[543] - args.window[0]
                    hi = r0[1] + 41 + ms.LETTERS[543] + args.window[1] + 30
                    if not any(lo <= X <= hi for X in good3):
                        continue
                if troop == 542 and HAPPY == 'guard' and args.happy_window:
                    # the Happy start moves by -80..+165 calls with the map manips (reach542.py: all 678,590
                    # combinations of 11 states of 11 seeds); a guard kill needs a viable start in that window
                    s = st0.copy(st)
                    r0 = st0.run_to_battle(s, [])
                    n += 1
                    if not r0 or r0[0] != 542:
                        continue
                    if not any(viable(542, X) for X in range(r0[1] - args.happy_window[0], r0[1] + args.happy_window[1] + 1)):
                        continue
                if args.engine == 'c' and not args.no_prefix:
                    n += map_stage_dfs(st0, st, troop, points, opts, maxn, loss, mans, fights, args, viable, skey, new)
                    continue
                # the state at each manip position without manips (the frames before a combination's first
                # manip are the same for all of them)
                cache = {}
                if args.engine == 'c':
                    s = st0.copy(st)
                    for p in sorted(set(m[0] for _, _, mans_ in combos for m in mans_)):
                        if s.pos <= p and not st0.run_until(s, p):
                            cache[p] = st0.copy(s)
                for cost, names, manips in combos:
                    if loss + cost > args.max_loss:
                        break
                    first_pos = min((m[0] for m in manips), default=None)
                    s = st0.copy(cache[first_pos]) if first_pos in cache else st0.copy(st)
                    r = st0.run_to_battle(s, manips)
                    n += 1
                    if not r or r[0] != troop:
                        continue
                    if not viable(troop, r[1]):
                        continue
                    key = skey(s)
                    cand = (loss + cost, mans + names, fights, s, r)
                    if key not in new or cand[0] < new[key][0]:
                        new[key] = cand
        else:
            shifts = battle_shifts(battle_opts[troop])
            for loss, mans, fights, s, (tr, S) in states:
                for extra, (cost, names) in shifts.items():
                    if loss + cost > args.max_loss:
                        continue
                    s2 = st0.copy(s)
                    res = st0.battle(s2, tr, S, ms.LETTERS[tr] + extra)
                    if not res['ok']:
                        continue
                    res['troop'] = tr
                    if tr == 541 and args.angry2 and res['attacks'] != 2:
                        continue
                    if args.tofu in ('one', 'max1') and sum(f['tofu'] for f in fights) + res['tofu'] > 1:
                        continue
                    l2 = loss + cost + fight_loss(res)
                    if l2 > args.max_loss:
                        continue
                    key = (skey(s2), res['tofu'] if tr < 543 else 0,
                           sum(f['tofu'] for f in fights))
                    cand = (l2, mans + names, fights + (res,), s2)
                    if key not in new or cand[0] < new[key][0]:
                        new[key] = cand
        states = sorted(new.values(), key=lambda c: c[0])[:args.beam]
        if os.environ.get('MOLESTATS'):
            print('  stage %s %d: %d states, %d simulations so far' % (kind, troop, len(states), n), file=sys.stderr, flush=True)
        if not states:
            return n
    for loss, mans, fights, st in states:
        tofu = sum(f['tofu'] for f in fights)
        if args.tofu == 'one' and tofu != 1:
            continue
        if args.tofu == 'max1' and tofu > 1:
            continue
        if args.sad3 and fights[2].get('turns') != 3:
            continue
        results.append(dict(seed=seed, loss=loss, boss_lost=row['lost'], boss_manips=row['boss_manips'],
                            arrival=A, rolls92=rolls92, manips=names92 + mans, tofu=tofu, action=ACTION, crit=CRIT, happy=HAPPY,
                            angry_scheme=ANGRY_SCHEME, happy_attack=HAPPY_ATTACK if HAPPY == 'attack' else 0,
                            fights=[dict(troop=f['troop'], dmg=f['dmg'], crit=f['crit'],
                                         turns=f.get('turns', f.get('attacks')), tofu=f['tofu'], omori=f['omori'])
                                    for f in fights]))
    return n


_W = None


def _plan(row):
    tl, opts, battle_opts, args = _W
    return plan_seed(row, tl, args)


def _angry(job):
    tl, opts, battle_opts, args = _W
    row, A, cost92, names92, rolls92, good3 = job
    v = sd.Values(row['seed'], row['total'] - 10, 40000)
    n, items = search_both(row, tl, opts, battle_opts, args, [], v, A, cost92, names92, rolls92, good3, angry_only=True)
    return job, n, items


def _hs(sub):
    tl, opts, battle_opts, args = _W
    job, items = sub
    row, A, cost92, names92, rolls92, good3 = job
    v = sd.Values(row['seed'], row['total'] - 10, 40000)
    res = []
    LAST_STAT['sad_pass'] = 0
    n = search_both(row, tl, opts, battle_opts, args, res, v, A, cost92, names92, rolls92, good3, angry_items=items)
    res.sort(key=lambda r: r['loss'])
    return job, n, res[:args.keep], LAST_STAT.get('sad_pass', 0)


def _work(job):
    tl, opts, battle_opts, args = _W
    res = []
    n = run_job(job, tl, opts, battle_opts, args, res)
    res.sort(key=lambda r: r['loss'])
    return job, n, res[:args.keep]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seeds', default='bossseeds-manips.txt', help='bossseed.py search --manips file')
    ap.add_argument('--timeline', default=os.path.join(HERE, 'base.tl.json'))
    ap.add_argument('--manips', default=os.path.join(HERE, 'manips.json'))
    ap.add_argument('--max-map', default='1,1,1', help='manips per map stage before Angry, Happy, Sad (each 1-3)')
    ap.add_argument('--max-loss', type=int, default=400)
    ap.add_argument('--tofu', choices=('one', 'max1', 'any'), default='one', help='TOFU drops from the three moles: exactly one, 0 or 1, any')
    ap.add_argument('--sad3', action='store_true', help='only record 3-action Sad Mole fights (skips states whose '
                    'Sad fight cannot reach a good position, see --window)')
    ap.add_argument('--angry2', action='store_true', help='only 2-attack Angry fights (OMORI + KEL)')
    ap.add_argument('--happy', choices=('attack', 'guard', 'both'), default='attack', help='Happy Mole: 3 attacks (old) or '
                    'KEL guards and OMORI + AUBREY attack (needs two crits)')
    ap.add_argument('--post-boss', help='post-Boss box manips (json from post92.py); default none')
    ap.add_argument('--max-post-boss', type=int, default=60, help='frames for post-Boss manips in all')
    ap.add_argument('--reach', default='400,500', help='3-action search: calls below/above arrival+627 that the Sad '
                    'OMORI attack can reach with the map 95 manips (an arrival is skipped without a good position there)')
    ap.add_argument('--window', default='150,200', help='calls below/above the no-manip Sad start the manips may reach')
    ap.add_argument('--beam', type=int, default=100000, help='states kept after each stage (cheapest)')
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument('--keep', type=int, default=50, help='results kept per seed')
    ap.add_argument('--only', type=int, help='one seed')
    ap.add_argument('--arrival', type=int, help='only this arrival index (with --only)')
    ap.add_argument('--arr-shard', default='0/1', help='K/N: only every N-th arrival to search, from the K-th (splits one '
                    'heavy seed list between machines; the arrivals in seed and arrival order)')
    ap.add_argument('--shard', default='0/1', help='K/N: only the seeds with seed %% N == K (split the work between machines)')
    ap.add_argument('--happy-window', default='120,220', help='guard: calls below/above the no-manip Happy start the '
                    'map manips can reach (measured -80..+165 on 11 states); a state without a viable start there is skipped ("" = off)')
    ap.add_argument('--hs-budget', type=int, default=3, help='--happy both: map manips before Happy and Sad together on '
                    '3-attack Happy routes')
    ap.add_argument('--sad-window', default='50,120', help='--happy both: calls below/above the no-manip Sad start '
                    'the Sad map manips can reach (a state without a viable start there is skipped)')
    ap.add_argument('--wtf', default='1,3', help='only seeds whose WTF (map 89, variable 143, 1..13) is in LO,HI '
                    '("" = all)')
    ap.add_argument('--skip-done', help='comma-separated globs of result .jsonl files: their done arrivals are skipped')
    ap.add_argument('--no-memo', dest='memo', action='store_false', help='no memo of map stage nodes (identical '
                    'state + active manips: same subtree)')
    ap.add_argument('--py-dfs', dest='c_dfs', action='store_false', help='the map stage search in Python (the C one, '
                    'cmolesim.stage_dfs, is the same search, faster)')
    ap.add_argument('--no-prefix', action='store_true', help='old map stage loop (every combination from its first manip)')
    ap.add_argument('--engine', choices=('c', 'python'), default='c', help='map simulation in C (molesim_c.so) or Python')
    ap.add_argument('--boss-actions', default='nothing', help='BOSS actions of the seeds to use: nothing,attack,attack+crit,twice')
    ap.add_argument('--out', default=os.path.join(HERE, 'moleseeds.txt'))
    args = ap.parse_args()
    args.window = [int(x) for x in args.window.split(',')]
    args.happy_window = [int(x) for x in args.happy_window.split(',')] if args.happy_window else None
    args.sad_window = [int(x) for x in args.sad_window.split(',')]
    global HAPPY
    HAPPY = args.happy
    cm.set_happy(args.happy)
    args.reach = [int(x) for x in args.reach.split(',')]
    global POST_BOSS
    if args.post_boss:
        P = json.load(open(args.post_boss))
        POST_BOSS = dict(pre={int(k): (c, tuple(n)) for k, (c, n) in P['pre'].items()},
                         post=[({int(f): c for f, c in e.items()}, c2, tuple(n)) for e, c2, n in P['post']])
    tl = ms.Timeline(args.timeline)
    global CTL
    CTL = cm.CTl(tl) if args.engine == 'c' else None
    opts, battle_opts = load_manips(args.manips, tl)
    # map points per stage: every map point of the manips file before that stage's battle (probe frames 1077,
    # 2908, 4862 = movie frames 1095, 2926, 4880 in base-snap.ltm)
    global STAGES
    bounds = {541: (0, 1095), 542: (1095, 2926), 543: (2926, 4880)}
    STAGES = [(k, t, sorted(P for P in opts if bounds[t][0] <= P < bounds[t][1]) if k == 'map' else None)
              for k, t, _ in STAGES]
    print('map points per stage:', [len(p) for k, t, p in STAGES if k == 'map'], file=sys.stderr)
    rows = sd.boss_seeds(args.seeds, tuple(args.boss_actions.split(',')))
    if args.wtf:
        lo, hi = (int(x) for x in args.wtf.split(','))
        n0 = len(rows)
        rows = [r for r in rows if lo <= sd.wtf(r['seed']) <= hi]
        print('WTF %d..%d: %d of %d Boss rows' % (lo, hi, len(rows), n0), file=sys.stderr)
    shard_k, shard_n = (int(x) for x in args.shard.split('/'))
    rows = [r for r in rows if r['seed'] % shard_n == shard_k]
    if args.only:
        rows = [r for r in rows if r['seed'] == args.only]
    t0 = time.time()
    import multiprocessing as mp
    global _W
    _W = (tl, opts, battle_opts, args)
    # resume: results so far (json lines) and the arrivals done
    store = args.out + '.jsonl'
    results, done = [], set()
    if os.path.exists(store):
        for line in open(store):
            try:
                d = json.loads(line)
            except ValueError:
                continue            # a line cut off when a worker was stopped while writing it
            if 'done' in d:
                done.add(tuple(d['done']))
            else:
                results.append(rescore(d))

    if os.path.exists(store) and os.path.getsize(store):
        with open(store, 'rb') as f:
            f.seek(-1, 2)
            cut = f.read(1) != b'\n'
        if cut:
            with open(store, 'a') as f:
                f.write('\n')          # end a cut-off line, so the next one is whole

    def write():
        results.sort(key=lambda r: r['loss'])
        with open(args.out + '.tmp', 'w') as o:
            o.write('# molesearch.py: loss = Boss loss + manip frames + %d per mole crit + %d per extra action (3-attack Angry) + %d for a 3-attack Happy + TOFU\n' % (CRIT, ACTION, HAPPY_ATTACK))
            o.write('# loss  seed  sad-actions  crits(A/H/S)  tofu  boss-manips | mole manips (point:variant) | damage\n')
            for r in results:
                f = r['fights']
                o.write('%4d  %9d  happy-%s  sad%d  %d/%d/%d  tofu%d  [%s] | %s | A %s H %s S %s\n' % (
                    r['loss'], r['seed'], f[1].get('mode') or 'attack', f[2]['turns'], sum(f[0]['crit']), sum(f[1]['crit']), sum(f[2]['crit']),
                    r['tofu'], r['boss_manips'], ' '.join(r['manips']) or '-',
                    f[0]['dmg'], f[1]['dmg'], f[2]['dmg']))
        os.replace(args.out + '.tmp', args.out)

    with mp.get_context('fork').Pool(args.jobs) as pool:
        jobs = [j for js in pool.imap(_plan, rows) for j in js]
        # several Boss totals of a seed can reach the same arrival: the same map 95 run, keep the cheapest
        best = {}
        for j in jobs:
            k = (j[0]['seed'], j[1])
            if k not in best or j[0]['lost'] + j[2] < best[k][0]['lost'] + best[k][2]:
                best[k] = j
        jobs = sorted(best.values(), key=lambda j: (j[0]['seed'], j[0]['total'], j[1]))
        if args.skip_done:
            # arrivals searched before with the same settings (other result files): the map 95 search from an
            # arrival does not depend on the Boss fight that led there
            # (only arrivals without results: where routes were found, a cheaper Boss fight may lower them)
            skip, found = set(), set()
            for pattern in args.skip_done.split(','):
                for path in glob.glob(pattern):
                    for line in open(path):
                        try:
                            d = json.loads(line)
                        except ValueError:
                            continue
                        if 'done' in d:
                            skip.add(tuple(d['done']))
                        elif 'loss' in d:
                            found.add((d['seed'], d['arrival']))
            done |= skip - found
        todo = [j for j in jobs if (j[0]['seed'], j[1]) not in done and (args.arrival is None or j[1] == args.arrival)]
        ak, an = (int(x) for x in args.arr_shard.split('/'))
        if an > 1:
            todo = [j for j in jobs if (args.arrival is None or j[1] == args.arrival)][ak::an]
            todo = [j for j in todo if (j[0]['seed'], j[1]) not in done]
        print('%d seeds, %d arrivals to search, %d done before (%.0f s)' % (len(rows), len(todo), len(jobs) - len(todo),
              time.time() - t0), file=sys.stderr, flush=True)
        if args.happy == 'both':
            # the Angry stage per arrival (cheap), then one sub-job per post-Angry state on all workers; an
            # arrival is stored as done when all its sub-jobs are
            with open(store, 'a') as st:
                pend, subs, k = {}, [], 0
                for job, n1, items in pool.imap_unordered(_angry, todo):
                    key = (job[0]['seed'], job[1])
                    if not items:
                        st.write(json.dumps({'done': list(key)}) + '\n'); k += 1
                        continue
                    pend[key] = [len(items), [], n1, 0]
                    subs += [(job, [it]) for it in items]
                st.flush()
                print('Angry stage done: %d arrivals without a 2-attack Angry state, %d arrivals with %d states (%.0f s)' % (
                      k, len(pend), len(subs), time.time() - t0), file=sys.stderr, flush=True)
                # progress file (args.out + '.progress', rewritten at most every 10 s): sub-jobs done, simulations
                t1, nsub, sims, lastw = time.time(), 0, 0, 0.0
                nsubs = {key: n[0] for key, n in pend.items()}

                def progress(final=False):
                    el = time.time() - t1
                    eta = el * (len(subs) - nsub) / nsub if nsub else 0
                    with open(args.out + '.progress.tmp', 'w') as o:
                        o.write('%s: %s\n' % (os.path.basename(args.out)[:-4], 'finished' if final else 'running'))
                        o.write('sub-jobs (states after the ANGRY fight) done: %d of %d (%.1f%%)\n' % (
                            nsub, len(subs), 100.0 * nsub / max(1, len(subs))))
                        o.write('arrivals done: %d of %d; simulations so far: %d (%.0f per s)\n' % (
                            k, len(todo), sims, sims / max(el, 1)))
                        o.write('running %.1f h; rough ETA by sub-jobs: %.1f h more (sub-jobs differ a lot)\n' % (
                            el / 3600, eta / 3600))
                        for key2, q in sorted(pend.items()):
                            if q[0] < nsubs[key2]:
                                o.write('  arrival %d %d: %d of %d sub-jobs done\n' % (key2[0], key2[1], nsubs[key2] - q[0],
                                                                                       nsubs[key2]))
                    os.replace(args.out + '.progress.tmp', args.out + '.progress')

                for job, n2, res, sp in pool.imap_unordered(_hs, subs):
                    key = (job[0]['seed'], job[1])
                    p = pend[key]; p[0] -= 1; p[1] += res; p[2] += n2; p[3] += sp
                    nsub += 1; sims += n2
                    if time.time() - lastw > 10:
                        progress(); lastw = time.time()
                    if p[0]:
                        continue
                    res = sorted(p[1], key=lambda r: r['loss'])[:args.keep]
                    results.extend(res)
                    for r in res:
                        st.write(json.dumps(r) + '\n')
                    # sad_pass: states with a viable Sad start in reach (promising for a deeper search)
                    st.write(json.dumps({'done': list(key), 'sad_pass': p[3], 'sims': p[2]}) + '\n')
                    st.flush()
                    write()
                    k += 1
                    print('seed %d arrival %d (%d/%d): %d simulations, %d results, %d Sad-promising states, %d sub-jobs, %.0f s' % (
                          key[0], key[1], k, len(todo), p[2], len(res), p[3], nsubs[key], time.time() - t0), file=sys.stderr, flush=True)
                    del pend[key]
                progress(final=True)
            write()
            print('%d results -> %s' % (len(results), args.out))
            return
        with open(store, 'a') as st:
            for k, (job, n, res) in enumerate(pool.imap_unordered(_work, todo)):
                results.extend(res)
                for r in res:
                    st.write(json.dumps(r) + '\n')
                st.write(json.dumps({'done': [job[0]['seed'], job[1]]}) + '\n')
                st.flush()
                write()
                print('seed %d arrival %d (%d/%d): %d simulations, %d results, %.0f s' % (job[0]['seed'], job[1], k + 1,
                      len(todo), n, len(res), time.time() - t0), file=sys.stderr, flush=True)
    write()
    print('%d results -> %s' % (len(results), args.out))


if __name__ == '__main__':
    main()
