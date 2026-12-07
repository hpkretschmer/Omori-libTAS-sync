"""Seed side of the mole search: the Boss seeds (bossseed.py search --manips output), each seed's Math.random
values, the end of the Boss fight and the arrival roll on map 95."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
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
        if attacks == 5 and hp == 'ok' and boss in actions:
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
