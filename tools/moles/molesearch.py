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
import argparse, json, math, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import molesim as ms
import cmolesim as cm
CTL = None
import seeds as sd

CRIT = 17          # battle log line "IT HIT RIGHT IN THE HEART!" (measured in the Boss fight)
ACTION = 140       # one attack action in the mole fights (estimate from movie-v3: AUBREY -> HERO 157 incl. a crit)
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


def map_combos(points, opts, maxn):
    """manip combinations for a map stage: (cost, names, manips for the stepper), cheapest first"""
    single = [(P, o) for P in points for o in opts.get(P, []) if o['pos'] is not None]
    out = [(0, (), [])]
    for P, o in single:
        out.append((o['cost'], ('%d:%s' % (P, o['name']),), [(o['pos'], o['ins'], o['pattern'], o['ref'])]))
    if maxn >= 2:
        for a in range(len(single)):
            for b in range(a + 1, len(single)):
                (P1, o1), (P2, o2) = single[a], single[b]
                if P1 == P2:
                    continue
                out.append((o1['cost'] + o2['cost'], ('%d:%s' % (P1, o1['name']), '%d:%s' % (P2, o2['name'])),
                            [(o1['pos'], o1['ins'], o1['pattern'], o1['ref']),
                             (o2['pos'], o2['ins'], o2['pattern'], o2['ref'])]))
    out.sort(key=lambda x: x[0])
    return out


def fight_loss(r):
    loss = CRIT * r['crits']
    if r['troop'] == 541 and r['attacks'] == 2:
        loss -= ACTION
    if r['troop'] == 543 and r['turns'] == 4:
        loss += ACTION
    return loss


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
    return search_arrival(row, tl, opts, battle_opts, args, results, v, A, cost92, names92, rolls92, good3)


def search_arrival(row, tl, opts, battle_opts, args, results, v, A, cost92, names92, rolls92, good3):
    seed = row['seed']
    st0 = cm.CStepper(tl, v, CTL) if args.engine == 'c' else ms.Stepper(tl, v)
    skey = (lambda x: bytes(x)) if args.engine == 'c' else (lambda x: (x[0], x[1], x[2], tuple(tuple(w) for w in x[3])))
    base_loss = row['lost'] + cost92
    n = 0
    # states: (loss, manips, fights, stepper state); after a map stage also the battle (troop, S) reached
    states = [(base_loss, (), (), st0.start(A))]
    for kind, troop, points in STAGES:
        new = {}
        if kind == 'map':
            combos = map_combos(points, opts, int(str(args.max_map).split(',')[troop - 541]))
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
                    l2 = loss + cost + fight_loss(res)
                    if l2 > args.max_loss:
                        continue
                    key = (skey(s2), res['tofu'] if tr < 543 else 0,
                           sum(f['tofu'] for f in fights))
                    cand = (l2, mans + names, fights + (res,), s2)
                    if key not in new or cand[0] < new[key][0]:
                        new[key] = cand
        states = sorted(new.values(), key=lambda c: c[0])[:args.beam]
        if not states:
            return n
    for loss, mans, fights, st in states:
        tofu = sum(f['tofu'] for f in fights)
        if args.tofu == 'one' and tofu != 1:
            continue
        if args.sad3 and fights[2].get('turns') != 3:
            continue
        results.append(dict(seed=seed, loss=loss, boss_lost=row['lost'], boss_manips=row['boss_manips'],
                            arrival=A, rolls92=rolls92, manips=names92 + mans, tofu=tofu,
                            fights=[dict(troop=f['troop'], dmg=f['dmg'], crit=f['crit'],
                                         turns=f.get('turns', f.get('attacks')), tofu=f['tofu'], omori=f['omori'])
                                    for f in fights]))
    return n


_W = None


def _plan(row):
    tl, opts, battle_opts, args = _W
    return plan_seed(row, tl, args)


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
    ap.add_argument('--max-map', default='1,1,1', help='manips per map stage before Angry, Happy, Sad (each 1 or 2)')
    ap.add_argument('--max-loss', type=int, default=400)
    ap.add_argument('--tofu', choices=('one', 'any'), default='one')
    ap.add_argument('--sad3', action='store_true', help='only record 3-action Sad Mole fights (skips states whose '
                    'Sad fight cannot reach a good position, see --window)')
    ap.add_argument('--post-boss', help='post-Boss box manips (json from post92.py); default none')
    ap.add_argument('--max-post-boss', type=int, default=60, help='frames for post-Boss manips in all')
    ap.add_argument('--reach', default='400,500', help='3-action search: calls below/above arrival+627 that the Sad '
                    'OMORI attack can reach with the map 95 manips (an arrival is skipped without a good position there)')
    ap.add_argument('--window', default='150,200', help='calls below/above the no-manip Sad start the manips may reach')
    ap.add_argument('--beam', type=int, default=100000, help='states kept after each stage (cheapest)')
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument('--keep', type=int, default=50, help='results kept per seed')
    ap.add_argument('--only', type=int, help='one seed')
    ap.add_argument('--engine', choices=('c', 'python'), default='c', help='map simulation in C (molesim_c.so) or Python')
    ap.add_argument('--boss-actions', default='nothing', help='BOSS actions of the seeds to use: nothing,attack,attack+crit,twice')
    ap.add_argument('--out', default=os.path.join(HERE, 'moleseeds.txt'))
    args = ap.parse_args()
    args.window = [int(x) for x in args.window.split(',')]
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
    rows = sd.boss_seeds(args.seeds, tuple(args.boss_actions.split(',')))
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
            d = json.loads(line)
            if 'done' in d:
                done.add(tuple(d['done']))
            else:
                results.append(d)

    def write():
        results.sort(key=lambda r: r['loss'])
        with open(args.out + '.tmp', 'w') as o:
            o.write('# molesearch.py: loss = Boss loss + manip frames + %d per mole crit + %d per extra action\n' % (CRIT, ACTION))
            o.write('# loss  seed  sad-actions  crits(A/H/S)  tofu  boss-manips | mole manips (point:variant) | damage\n')
            for r in results:
                f = r['fights']
                o.write('%4d  %9d  sad%d  %d/%d/%d  tofu%d  [%s] | %s | A %s H %s S %s\n' % (
                    r['loss'], r['seed'], f[2]['turns'], sum(f[0]['crit']), sum(f[1]['crit']), sum(f[2]['crit']),
                    r['tofu'], r['boss_manips'], ' '.join(r['manips']) or '-',
                    f[0]['dmg'], f[1]['dmg'], f[2]['dmg']))
        os.replace(args.out + '.tmp', args.out)

    with mp.Pool(args.jobs) as pool:
        jobs = [j for js in pool.imap(_plan, rows) for j in js]
        todo = [j for j in jobs if (j[0]['seed'], j[1]) not in done]
        print('%d seeds, %d arrivals to search, %d done before (%.0f s)' % (len(rows), len(todo), len(jobs) - len(todo),
              time.time() - t0), file=sys.stderr, flush=True)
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
