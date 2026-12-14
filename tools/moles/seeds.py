"""Seed side of the mole search: the Boss seeds (bossseed.py search --manips output), each seed's Math.random
values, the end of the Boss fight and the arrival roll on map 95."""
import json, math, os, sys
sys.path.insert(0, os.environ.get('OMORI_TOOLS', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')))
import bossseed, rngtool
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import seg92 as _seg92

SLAM_TO_LOCATE = 18923      # the Boss tool's index after the slam-starting attack -> map 92 locate roll
SEG92 = json.load(open(os.path.join(HERE, 'seg92.json')))


def boss_seeds(path, actions=('nothing',)):
    """rows of a bossseed.py search file: 5 attacks, BOSS's HP ok at the slam, BOSS's action in `actions`
    (nothing, attack: +17 frames, measured 2026-12-07; attack+crit; twice)"""
    out = []
    for line in open(path):
        if line.startswith('#') or not line.strip():
            continue
        f = line.split()
        seed, attacks, hp, lost, total = int(f[0]), int(f[1]), f[2], int(f[3]), int(f[4])
        boss = f[7]
        if attacks == 5 and boss in actions:      # hp15 too (user 2026-12-08: rare enough)
            manips = ' '.join(f[8:]).split(' clear:')[0]
            out.append(dict(seed=seed, lost=lost, total=total, crits=int(f[6]), boss=boss, boss_manips=manips))
    return out


class Values:
    """Math.random values of a seed by the RNG tracer's index (#N = rngtool index N + 1)"""
    def __init__(self, seed, first, count):
        self.first = first
        self.vals = [x for _, x in rngtool.values(seed, 0, first + 1, count)]

    def __call__(self, i):
        return self.vals[i - self.first]


def boss_end(seed, total):
    """the Boss tool's index after the slam-starting attack (None unless 5 attacks)"""
    attacks, _, rolls = bossseed.predict(seed, total, 1, turns=3, timeline=None)
    return rolls.index if attacks == 5 else None


def arrival(seed, total, v, shift=0, extra=None, end=None):
    """(index of the map 95 arrival roll, encounter rolls on map 92 after the Boss, locate roll index):
    shift = extra calls of post-Boss manips before the locate roll, extra = {full movie frame: calls} after it"""
    if end is None:
        end = boss_end(seed, total)
    if end is None:
        return None
    L = end + SLAM_TO_LOCATE + shift
    a, r = _seg92.arrival(SEG92, v, L, extra)
    return a, r, L


# ------------------------------------------------------------------------------------------------------------
# WTF (variable 143), set to Math.randomInt(13) + 1 by map 89 event 5 "Stump Intro" (page 2, command 1) the first
# time the map is entered: the route needs 1..3 (user 2026-12-13). Its tracer index is #304 in the reference run
# (seed 1, the any% movie) and moves by 2 per encounter counter roll before it (as the Boss
# tool's Timeline models): #308 for seed 927 .
# ------------------------------------------------------------------------------------------------------------
WTF_REF_INDEX = 304
# the folder with the Boss tool's reference timeline (ref1.log, the probe log of the movie with seed 1)
BOSS_DIR = os.environ.get('OMORI_BOSS_DIR', '.')
_TL = None


def wtf_index(seed):
    global _TL
    if _TL is None:
        _TL = bossseed.Timeline(os.path.join(BOSS_DIR, 'ref1.log'))
        ref_rolls = sum(1 for i in _TL.roll_indices if i < WTF_REF_INDEX)
        _TL.wtf_pos = WTF_REF_INDEX - 2 * ref_rolls
    v = Values(seed, 0, 1000)
    steps, count, shift = 30, 0, 0
    for e in _TL.events:
        pos = e[1] if isinstance(e[1], int) else e[1][0]
        if pos >= _TL.wtf_pos:
            break
        if e[0] == 'T':
            steps = e[2]
            i = pos + shift
            count = math.floor(steps * v(i)) + math.floor(steps * v(i + 1)) + 1
            shift += 2
        elif e[0] == 'S':
            count -= e[2]
        elif e[0] == 'X' and count <= 0:
            i = pos + shift
            count = math.floor(steps * v(i)) + math.floor(steps * v(i + 1)) + 1
            shift += 2
    return _TL.wtf_pos + shift


def wtf(seed):
    """the WTF value of a seed (1..13)"""
    return math.floor(13 * Values(seed, 0, 1000)(wtf_index(seed))) + 1


_WEV = {}


def wtf_index_with(seed, boss_manips, manips_path=None):
    """the tracer index of the WTF roll for a seed with its Boss manip choices ("name+delta ..." as in the Boss
    lists): the Boss tool's timeline with the manips before the roll (their extra calls can change the encounter
    rolls before it, as in bossseed.reachable)"""
    here = BOSS_DIR
    path = manips_path or os.path.join(HERE, '..', 'bossmanips-w2.txt')
    if path not in _WEV:
        tl = bossseed.Timeline(os.path.join(here, 'ref1.log'))
        old = bossseed.WTF
        bossseed.WTF = (WTF_REF_INDEX, 1, 13)
        _WEV[path] = bossseed.manip_events(tl, bossseed.load_manips(path), 99)
        bossseed.WTF = old
    choice = {}
    for m in boss_manips.split():
        k = max(m.rfind('+'), m.rfind('-'))
        if k > 0 and m[k + 1:].isdigit():
            choice[m[:k]] = int(m[k:])
    v = Values(seed, 0, 2000)
    shift, count, steps = 0, 0.0, 30
    for e in _WEV[path]:
        k = e[0]; pos = e[1] if not isinstance(e[1], list) else e[1][0]
        if k == 'T':
            steps = e[2]; count = math.floor(steps * v(pos + shift)) + math.floor(steps * v(pos + shift + 1)) + 1; shift += 2
        elif k == 'S':
            count -= e[2]
        elif k == 'X':
            if count <= 0:
                count = math.floor(steps * v(pos + shift)) + math.floor(steps * v(pos + shift + 1)) + 1; shift += 2
        elif k == 'M':
            shift += choice.get(e[3], 0)
        elif k == 'F':
            return pos + shift


def wtf_with(seed, boss_manips, manips_path=None):
    """WTF of a seed with its Boss manip choices"""
    return math.floor(13 * Values(seed, 0, 2000)(wtf_index_with(seed, boss_manips, manips_path))) + 1
