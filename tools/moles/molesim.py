#!/usr/bin/env python3
"""Simulation of map 95 (OMORI, Vast Forest sprout mole area) from the arrival to the end of the Sad Mole fight,
for any stream of Math.random values: the three random walkers (butterflies, events 4/8/12), the encounter
counter, fixed calls (letter sounds etc., from the reference timeline), and the three mole fights.

v(i) gives the value of RNG tracer index i. The timeline (timeline.py) comes from a walkprobe log of the movie.
"""
import json, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
GW, GH, TILE = 640, 480, 32
DPF = 2 ** 2 / 256 * (48 / TILE)      # speed 2 walkers, tiled map with 32 px tiles: 43 frames per tile
STEP = 30                             # map 95 encounter step
FILTERS = 24                          # calls of Spriteset_Base.createScreenEffectFilters (map/battle scene start)


class Pass:
    def __init__(self, line):
        f = line.split()
        self.w, self.h = int(f[1]), int(f[2])
        self.bits = [[int(c, 16) for c in row] for row in f[3:]]

    def can(self, x, y, d):
        if not (0 <= x < self.w and 0 <= y < self.h):
            return False
        return (self.bits[y][x] >> {2: 0, 4: 1, 6: 2, 8: 3}[d]) & 1 == 1


class Timeline:
    def __init__(self, path=os.path.join(HERE, 'ref2.tl.json')):
        t = json.load(open(path))
        self.arrival_idx = t['arrival_idx']
        self.P = Pass(t['passability'])
        self.walkers0 = [t['walkers'][str(e)] for e in (4, 8, 12)]
        self.frames = []
        for f in t['frames']:
            walk = []
            for dx, tag in f['walk']:
                x, y = map(float, dx.split(','))
                walk.append((x, y, tag > 0))
            self.frames.append((f['frame'], f['pre'], tuple(f['pre_rolls']), walk, f['step'], f['check'],
                                f['battle'], f['post'], f.get('block')))
        self.tables = json.load(open(os.path.join(HERE, 'tables.json')))


def walker_state(s):
    v = s.split(',')
    return [int(v[0]), int(v[1]), float(v[2]), float(v[3]), int(v[4]), int(v[5])]   # x y rx ry dir stop


def walker_update(w, P, v, i, dx, dy, frozen):
    """One Game_Event.update of a random walker; returns the next index"""
    x, y, rx, ry, d, stop = w
    if rx == x and ry == y:
        stop += 1
        px = (rx - dx) * TILE + TILE / 2 - GW / 2
        py = (ry - dy) * TILE + TILE / 2 - GH / 2
        if not frozen and stop > 0 and -GW <= px <= GW and -GH <= py <= GH:
            k = math.floor(6 * v(i)); i += 1
            if k <= 1:
                nd = 2 + math.floor(4 * v(i)) * 2; i += 1
                if P.can(x, y, nd):
                    d = nd; x += (nd == 6) - (nd == 4); y += (nd == 2) - (nd == 8); stop = 0
            elif k <= 4:
                if P.can(x, y, d):
                    x += (d == 6) - (d == 4); y += (d == 2) - (d == 8)
                stop = 0          # moveStraight: increaseSteps or setDirection reset the stop count
            else:
                stop = 0
    if rx != x or ry != y:
        if x < rx: rx = max(rx - DPF, x)
        if x > rx: rx = min(rx + DPF, x)
        if y < ry: ry = max(ry - DPF, y)
        if y > ry: ry = min(ry + DPF, y)
    w[:] = [x, y, rx, ry, d, stop]
    return i


def roll_count(v, i):
    return math.floor(STEP * v(i)) + math.floor(STEP * v(i + 1)) + 1


# ------------------------------------------------------------------------------------------------------------
# The fights. S = the index of the battle scene's first call. L = letter sound calls of the tutorial boxes.
# Each returns a dict: ok (the planned route), the block length (calls up to the map scene's first update),
# and details.
# ------------------------------------------------------------------------------------------------------------

LETTERS = {541: 14, 542: 10, 543: 14}     # tutorial boxes without manips


def attack(tables, troop, actor, emo, v, i):
    """An attack invoked at i: reflection i, counter i+1, hit i+2, evasion i+3, crit i+4, variance i+5, i+6"""
    t = tables[str(troop)][actor][emo]
    crit = v(i + 4) < t['cri']
    tab = t['crit'] if crit else t['normal']
    n = len(tab)
    return tab[math.floor(n * v(i + 5))][math.floor(n * v(i + 6))], crit


def victory(S, end, v, den):
    """resetStateCounts at end, the drop roll at end+1; the map scene's filters"""
    return dict(block=end + 2 + FILTERS - S, tofu=v(end + 1) * den < 1, drop=end + 1)


def angry(T, v, S, L):
    O = S + 38 + L + 2 + 4
    hp = 42
    o, oc = attack(T, 541, 'OMORI', 'now', v, O); hp -= o
    if v(O + 8) < 0.5:                       # the mole's AI: line 1, Random 50%: ATTACK
        return dict(ok=False, why='mole attacks', omori=O)
    i = O + 11                               # its other lines are sealed: no action (4 calls)
    k, kc = attack(T, 541, 'KEL', 'now', v, i); hp -= k
    crits = [oc, kc]
    dmg = [o, k]
    if hp > 0:
        i += 7
        a, ac = attack(T, 541, 'AUBREY', 'now', v, i); hp -= a
        crits.append(ac); dmg.append(a)
    if hp > 0:
        return dict(ok=False, why='alive after 3 attacks', omori=O, dmg=dmg)
    r = victory(S, i + 7, v, 5)
    r.update(ok=True, omori=O, attacks=len(dmg), crits=sum(crits), dmg=dmg, crit=crits)
    return r


def happy(T, v, S, L):
    O = S + 52 + L
    hp = 42
    dmg, crits = [], []
    i = O
    for actor in ('OMORI', 'KEL', 'AUBREY'):
        d, c = attack(T, 542, actor, 'now', v, i); hp -= d
        dmg.append(d); crits.append(c)
        if hp <= 0:
            break
        i += 7
    if hp > 0:
        return dict(ok=False, why='alive after 3 attacks', omori=O, dmg=dmg)
    r = victory(S, i + 7, v, 3)
    r.update(ok=True, omori=O, attacks=len(dmg), crits=sum(crits), dmg=dmg, crit=crits)
    return r


def sad(T, v, S, L, mp=21):
    O = S + 39 + L + 2
    hp = 42
    o, oc = attack(T, 543, 'OMORI', 'now', v, O)
    oh = o - min(math.floor(o * 0.3), mp)      # SAD: 30% of the damage to JUICE
    hp -= oh
    i = O + 7 + 8                              # KEL's ANNOY (8 calls): the mole becomes ANGRY
    a, ac = attack(T, 543, 'AUBREY', 'ANGRY', v, i); hp -= a
    dmg, crits = [oh, a], [oc, ac]
    if hp > 0:
        i += 7
        h, hc = attack(T, 543, 'HERO', 'ANGRY', v, i); hp -= h
        dmg.append(h); crits.append(hc)
    if hp > 0:
        return dict(ok=False, why='alive after 4 actions', omori=O, dmg=dmg, crit=crits)
    r = victory(S, i + 7, v, 5)
    r.update(ok=True, omori=O, turns=1 + len(dmg), crits=sum(crits), dmg=dmg, crit=crits)
    return r


GUARD_CALLS = 6     # KEL's GUARD (measured 2026-12-13): invokeAction 2, apply 2 (hit, evasion), add state 1, resetStateCounts 1


def happy_guard(T, v, S, L):
    """KEL guards (acts first, 6 calls), OMORI and AUBREY attack; both must hit for 42 (only with two crits)"""
    G = S + 52 + L
    O = G + GUARD_CALLS
    hp = 42
    o, oc = attack(T, 542, 'OMORI', 'now', v, O); hp -= o
    i = O + 7
    a, ac = attack(T, 542, 'AUBREY', 'now', v, i); hp -= a
    if hp > 0:
        return dict(ok=False, why='alive after OMORI + AUBREY', omori=O, dmg=[o, a])
    r = victory(S, i + 7, v, 3)
    r.update(ok=True, omori=O, attacks=2, crits=oc + ac, dmg=[o, a], crit=[oc, ac])
    return r


FIGHTS = {541: angry, 542: happy, 543: sad}


def set_happy(mode):
    FIGHTS[542] = happy_guard if mode == 'guard' else happy


def run(tl, v, arrival, letters_=None, extra=None, stop_at=None, trace=None):
    """Simulates from the arrival roll at index `arrival`. letters: {troop: L}; extra: {frame: calls} added to the
    post calls of a frame (letter sound manips). Returns the list of fight results (stops at a failed fight)."""
    letters = dict(LETTERS); letters.update(letters_ or {})
    P = tl.P
    W = [walker_state(s) for s in tl.walkers0]
    count = roll_count(v, arrival)
    i = arrival + 2 + FILTERS
    out = []
    for fr, pre, pre_rolls, walk, step, check, battle, post, _ in tl.frames:
        if trace is not None:
            trace.append((fr, i))
        for p in pre_rolls:
            count = roll_count(v, i + p)
        i += pre
        for w, (dx, dy, frozen) in zip(W, walk):
            i = walker_update(w, P, v, i, dx, dy, frozen)
        if step:
            count -= 1
        if check == 0 and count <= 0:
            count = roll_count(v, i); i += 2
        if battle:
            r = FIGHTS[battle](tl.tables, v, i, letters[battle])
            r['troop'] = battle; r['start'] = i; r['frame'] = fr
            out.append(r)
            if not r['ok']:
                return out
            i += r['block']
        else:
            i += post + (extra.get(fr, 0) if extra else 0)
        if stop_at is not None and fr >= stop_at:
            break
    return out


# ------------------------------------------------------------------------------------------------------------
# Stepper with manips (for the search). A state is [frame position, index, encounter count, walkers].
# A manip at timeline position q: `inserted` extra frames (copies of frame q, no step, no battle) and the letter
# calls of frames q-inserted.. replaced: `pattern` gives the letter calls per frame from q on, in the manipulated
# timeline (inserted frames first), `ref` the reference letter calls per frame from q on.
# ------------------------------------------------------------------------------------------------------------

class Stepper:
    def __init__(self, tl, v):
        self.tl, self.v, self.P = tl, v, tl.P
        self.pos = {f[0]: n for n, f in enumerate(tl.frames)}     # probe frame -> position

    def start(self, arrival):
        v = self.v
        return [0, arrival + 2 + FILTERS, roll_count(v, arrival), [walker_state(s) for s in self.tl.walkers0]]

    def copy(self, st):
        return [st[0], st[1], st[2], [w[:] for w in st[3]]]

    def frame(self, st, f, post_override=None, inserted=False):
        """one timeline frame (tuple f) on state st (in place); returns ('battle', troop, S) or None"""
        v = self.v
        fr, pre, pre_rolls, walk, step, check, battle, post, _ = f
        i, count, W = st[1], st[2], st[3]
        if not inserted:
            for p in pre_rolls:
                count = roll_count(v, i + p)
            i += pre
        for w, (dx, dy, frozen) in zip(W, walk):
            i = walker_update(w, self.P, v, i, dx, dy, frozen)
        if step and not inserted:
            count -= 1
        if check == 0 and count <= 0:
            count = roll_count(v, i); i += 2
        st[1], st[2] = i, count
        if battle and not inserted:
            return ('battle', battle, i)
        st[1] += post if post_override is None else post_override
        return None

    def run_to_battle(self, st, manips=()):
        """advances st (in place) to the next battle frame; manips: list of (position, inserted, pattern, ref)
        sorted by position, applied when reached. Returns (troop, S) or None at the end."""
        frames = self.tl.frames
        mi = 0
        manips = sorted(manips)
        override = {}
        while st[0] < len(frames):
            n = st[0]
            while mi < len(manips) and manips[mi][0] == n:
                q, ins, pat, ref = manips[mi]
                for j in range(ins):
                    self.frame(st, frames[n], post_override=pat[j], inserted=True)
                for j in range(len(ref)):
                    if n + j < len(frames):
                        base = frames[n + j][7]
                        override[n + j] = base - ref[j] + (pat[ins + j] if ins + j < len(pat) else ref[j])
                mi += 1
            r = self.frame(st, frames[n], post_override=override.pop(n, None))
            st[0] = n + 1
            if r:
                return r[1], r[2]
        return None

    def battle(self, st, troop, S, L):
        r = FIGHTS[troop](self.tl.tables, self.v, S, L)
        if r['ok']:
            st[1] = S + r['block']
        return r
