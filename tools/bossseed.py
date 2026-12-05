#!/usr/bin/env python3
"""Find seeds (initial times of the movie) for a fast fight against BOSS in the Forest
Playground (troop 547), without manipulating the random numbers in the game.

The fight ends with BOSS's body slam (troop page 4) as soon as his HP is 15 or less
(10% of 150), so the party has to deal 135 damage. This tool simulates the random
numbers of the fight for each seed, with rngtool.py's prediction of Math.random.

Commands:
  predict  show the fight for one seed: each random number and what it decides
  search   try seeds in order and save the best ones (fewest attacks) in a file, see
           --save; needs numpy
  check    compare the fast simulation of search with predict, for testing

Examples:
  bossseed.py predict --seed 1 --timeline ref1.log
  bossseed.py search --timeline ref1.log --to 10000000   (continues bossseeds.txt)

Before the fight: the encounter counter and a few random waits of BERLY on the Forest
Playground call Math.random a number of times that depends on the seed, so the fight
starts at another total with another seed (9244 instead of 9238 with seed 927). With
--timeline, the tool simulates them from the log of the probe mod (bossprobe) in a run of
the movie (see the Timeline class); --total is then the total at the fight in that run.
One of the waits, 30-44 frames with "Wait for Completion" (map 92, event 39, command 29),
changes the time: the search reports it, and the frames saved compared with --ref-seed.
Without --timeline, the fight starts at --total for every seed.

The random numbers of the fight, from the RNG tracer's index TOTAL + 1 (--total, the
tracer's total before the battle starts, 9238 in the movie this was measured with). The
indices shown are the tracer's; rngtool.py's indices are higher by --offset (1).
  - 4 calls when the battle starts (Change Enemy State: resetStateCounts)
  - BOSS's AI, when the commands are chosen (see below)
  - each attack of OMORI, KEL, AUBREY and HERO (in this order, by agility), 7 calls:
      1. magic reflection  (BattleManager.invokeAction, YEP_BattleEngineCore)
      2. counter attack    (BattleManager.invokeAction)
      3. hit: misses if the value >= the hit rate (1 for the party)
      4. evasion: evaded if the value < BOSS's evasion (0)
      5. critical hit if the value < the crit rate (LUK * 0.01)
      6. 7. the variance (applyVariance: 2 x Math.randomInt)
    The damage: base = ATK * 2 - BOSS's DEF (2), for a critical hit base * 1.5 + 1.5
    (YEP_X_CriticalControl), then the variance: amp = floor(value * 20%),
    value + randomInt(amp + 1) + randomInt(amp + 1) - amp, rounded.
  - after the attack that brings BOSS to 120 HP or less (80%), troop page 2 runs: 7
    calls (1 Change Enemy State, 6 for the sounds of the message); the same for 60 HP
    or less (40%, page 3)
  - BOSS's action: his AI again, then the action. DO NOTHING: 4 calls (reflection,
    counter, hit, evasion). ATTACK: 7 calls (3 if it misses, his hit rate is 95%).
    ATTACK TWICE: 2 calls for its random targets and 2 attacks.
  - the AI for the next turn, when the commands are chosen.
BOSS's AI (YEP_BattleAICore, <AI Priority> in his note) rolls one value per line it
checks (the AI level check) and one for each "Random x%" line:
  HP <= 15% (22 HP):  1 call, DO NOTHING
  otherwise           3 calls, then ATTACK if the 4th value < 0.3,
                      2 more calls, then ATTACK TWICE if the 6th value < 0.3,
                      2 more calls, then DO NOTHING
followed by 2 calls for the target.

Time: seeds with the same number of attacks are sorted by the frames they lose
compared with the fastest fight of that many attacks: 17 per critical hit (its line
"IT HIT RIGHT IN THE HEART!" in the battle log), 17 for BOSS's ATTACK (one line more
than DO NOTHING; 17 more if he crits), about 80 for his ATTACK TWICE (not measured),
and BERLY's wait before the fight minus 30 (with --timeline). Measured with the
battle log speed option 0.
"""

import argparse
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rngtool  # noqa: E402

# Party in the order of their actions: name, base damage (ATK * 2 - DEF), crit rate
PARTY = [('OMORI', 18, 0.05), ('KEL', 12, 0.07), ('AUBREY', 18, 0.03), ('HERO', 14, 0.05)]
BOSS_HP = 150
BOSS_CRIT = 0.10
BOSS_HIT = 0.95
VARIANCE = 20
START_CALLS = 4
TEXT_CALLS = 7
TEXT_HP = (120, 60)   # pages 2 and 3: HP <= 80% and 40%
SLAM_HP = 15          # page 4: HP <= 10%
AI_LOW_HP = 22        # "User HP% param <= 15%"

DO_NOTHING, ATTACK, ATTACK_TWICE = 'DO NOTHING', 'ATTACK', 'ATTACK TWICE'

# Frames that the fight takes longer (measured with the battle log speed option 0): a
# critical hit adds the line "IT HIT RIGHT IN THE HEART!" to the battle log (17
# frames), BOSS's ATTACK has one line more than his DO NOTHING (17 frames, the
# animation plays meanwhile). ATTACK TWICE was not measured: an estimate.
CRIT_FRAMES = 17
BOSS_ATTACK_FRAMES = 17
BOSS_TWICE_FRAMES = 80
WAIT_MIN = 30         # BERLY's shortest wait
# After the body slam, BOSS gets 2 HP back (troop page 4), and the fight only ends at the
# end of a turn with his HP at 1 or less (page 5): OMORI's attack in the next turn (15-21
# damage without a critical hit) always ends it if BOSS has at most this many HP when
# the slam starts
SURE_HP = 14


def damage(base, critical, r1, r2):
    """The damage of an attack, as the game computes it"""
    value = base * 1.5 + 1.5 if critical else float(base)
    amp = math.floor(max(abs(value) * VARIANCE / 100, 0))
    v = math.floor((amp + 1) * r1) + math.floor((amp + 1) * r2) - amp
    return max(0, math.floor(value + v + 0.5))


def damage_range(base, critical):
    value = base * 1.5 + 1.5 if critical else float(base)
    amp = math.floor(abs(value) * VARIANCE / 100)
    return math.floor(value - amp + 0.5), math.floor(value + amp + 0.5)


#---------------------------------------------------------------------------------
# The encounter counter before the fight
#---------------------------------------------------------------------------------

class Timeline:
    """The random numbers before the fight whose number depends on the seed, read from the
    log of the probe mod (a run of the movie, the reference):

    - the encounter counter (Game_Player.makeEncounterCount, 2 calls): rolled on each map
      transfer, and at the first encounter check (Game_Player.executeEncounter) without a
      running event once the steps (updateEncounterCount) brought it to 0
    - Forest Playground (map 92), event 38 page 3 command 110: BERLY's route with 3
      random waits rwait(30,60) (30-59 frames), replaced 120 frames later: the third wait
      is rolled at the start + w1 + w2 + 5, so not if w1 + w2 >= 115
    - map 92, event 39 page 4 command 29: BERLY waits rwait(30,45) (30-44 frames) with
      "Wait for Completion": the timesave
    - map 92, event 39 page 4 command 32: a repeated route (turn at random, rwait(30,45))
      during a 90-frame wait: 6 calls if its first 2 waits are <= 84 frames together, 5
      if 85, 4 if more

    Positions are those of the reference run without its encounter rolls (the tracer's
    index minus 2 per roll before). Events: ('T', position, encounter steps of the map),
    ('S', position, value) for a step, ('X', position) for the first check without a
    running event after a step, ('H', [3 positions]), ('W', position), ('L', [6
    positions])."""

    def __init__(self, path):
        self.path = path
        self.events = []
        self.logged = []      # (kind, count) of the rolls in the log
        rolls = 0
        pending = False       # a step since the last check without a running event
        self.setup = None     # position of BattleManager.setup of troop 547
        collect = None        # ('H'|'W'|'L', positions) while reading a route
        for line in open(path):
            f = line.split()
            if not f or f[0] not in ('R', 'S', 'X', 'B', 'M', 'I'):
                continue
            if f[0] in ('M', 'I'):
                position = int(f[2]) - 2 * rolls
                text = ' '.join(f[3:])
            else:
                position = int(f[1]) - 2 * rolls
            if f[0] == 'I':
                if collect and collect[0] == 'L' and text.startswith('ev39 line 36 '):
                    self.add_route(collect)
                    collect = None
                if text.startswith('ev38 line 110 code 205'):
                    collect = ['H', []]
                elif text.startswith('ev39 line 29 code 205'):
                    collect = ['W', []]
                elif text.startswith('ev39 line 32 code 205'):
                    collect = ['L', []]
            elif f[0] == 'M':
                if collect and ('rwait' in text or (collect[0] == 'L' and ' code 24' in text)):
                    collect[1].append(position)
                    if (collect[0] == 'H' and len(collect[1]) == 3) or (collect[0] == 'W' and len(collect[1]) == 1):
                        self.add_route(collect)
                        collect = None
            elif f[0] == 'B':
                if f[2] == '547':
                    self.setup = position
                    break
            elif f[0] == 'R':
                if f[2] == 'transfer':
                    self.events.append(('T', position, int(f[3])))
                if len(f) >= 9 and f[8] != '0':
                    sys.exit('%s: the map has random encounters (%s), which are not simulated' % (path, line.strip()))
                self.logged.append((f[2], int(f[4])))
                rolls += 1
            elif f[0] == 'S':
                self.events.append(('S', position, float(f[2])))
                pending = True
            elif f[0] == 'X' and f[2] == '0' and pending:
                self.events.append(('X', position))
                pending = False
        if self.setup is None:
            sys.exit('%s: the log does not reach the BOSS fight (troop 547)' % path)
        kinds = [e[0] for e in self.events]
        for kind in 'HWL':
            if kind not in kinds:
                sys.exit('%s: the log has no route %s (an older probe?)' % (path, kind))
        self.rolls = rolls

    def add_route(self, collect):
        kind, positions = collect
        if kind == 'L' and len(positions) != 6:
            sys.exit('%s: the reference run has %d calls in the repeated route of event 39, not 6: '
                     'use a run with another seed as the reference' % (self.path, len(positions)))
        self.events.append((kind, positions[0]) if kind == 'W' else (kind, positions))

    def simulate(self, value, say=None):
        """For the values value(index) of a seed (the tracer's index): returns (calls
        before the fight minus those of the reference, BERLY's wait in frames, rolls)"""
        count = 0
        steps = 30
        shift = 0
        wait = None
        rolls = []

        def roll(position, kind):
            index = position + shift
            new = math.floor(steps * value(index)) + math.floor(steps * value(index + 1)) + 1
            if say:
                say('  #%d-#%d encounter counter (%s, map with %d steps): %d' % (index, index + 1, kind, steps, new))
            rolls.append((kind, new))
            return new

        for event in self.events:
            kind = event[0]
            if kind == 'T':
                steps = event[2]
                count = roll(event[1], 'transfer')
                shift += 2
            elif kind == 'S':
                count -= event[2]
            elif kind == 'X':
                if count <= 0:
                    count = roll(event[1], 'expire')
                    shift += 2
            elif kind == 'H':
                p = event[1]
                w1 = 30 + math.floor(30 * value(p[0] + shift))
                w2 = 30 + math.floor(30 * value(p[1] + shift))
                if say:
                    say('  #%d #%d BERLY looks around (map 92 event 38): waits %d and %d frames%s' %
                        (p[0] + shift, p[1] + shift, w1, w2, ', no third wait (1 call less)' if w1 + w2 >= 115 else ''))
                if w1 + w2 >= 115:
                    shift -= 1
            elif kind == 'W':
                wait = 30 + math.floor(15 * value(event[1] + shift))
                if say:
                    say('  #%d BERLY waits %d frames (map 92 event 39, command 29)' % (event[1] + shift, wait))
            elif kind == 'L':
                p = event[1]
                w1 = 30 + math.floor(15 * value(p[1] + shift))
                w2 = 30 + math.floor(15 * value(p[3] + shift))
                calls = 6 if w1 + w2 <= 84 else 5 if w1 + w2 == 85 else 4
                if say and calls < 6:
                    say('  #%d #%d BERLY turns around (map 92 event 39, command 32): waits %d and %d frames, '
                        '%d calls instead of 6' % (p[1] + shift, p[3] + shift, w1, w2, calls))
                shift -= 6 - calls
        return shift - 2 * self.rolls, wait, rolls


#---------------------------------------------------------------------------------
# One seed, with a description of each random number
#---------------------------------------------------------------------------------

class Rolls:
    def __init__(self, seed, total, offset):
        self.index = total + 1
        self.gen = rngtool.values(seed, 0, self.index + offset, 10 ** 6)
        self.lines = []
        self.damages = []   # of each attack, e.g. "34C" for a critical hit

    def next(self, what):
        i, v = next(self.gen)
        self.lines.append('  #%d %.4f  %s' % (self.index, v, what))
        self.index += 1
        return v

    def say(self, text):
        self.lines.append(text)


def boss_ai(rolls, hp, when):
    rolls.next('AI %s: level check, line "HP <= 15%%"' % when)
    if hp <= AI_LOW_HP:
        action = DO_NOTHING
    else:
        rolls.next('AI: level check, line "State 186"')
        rolls.next('AI: level check, line "Random 30%: ATTACK"')
        if rolls.next('AI: random 30% ATTACK') < 0.3:
            action = ATTACK
        else:
            rolls.next('AI: level check, line "Random 30%: ATTACK TWICE"')
            if rolls.next('AI: random 30% ATTACK TWICE') < 0.3:
                action = ATTACK_TWICE
            else:
                rolls.next('AI: level check, line "Random 100%: DO NOTHING"')
                rolls.next('AI: random 100% DO NOTHING')
                action = DO_NOTHING
    rolls.next('AI: target (setProperTarget)')
    rolls.next('AI: target (setRandomTarget)')
    rolls.say('  BOSS chooses %s (HP %d)' % (action, hp))
    return action


def boss_hit(rolls):
    """One hit of BOSS on the party; returns whether it was a critical hit"""
    rolls.next('BOSS attack: reflection')
    rolls.next('BOSS attack: counter')
    if rolls.next('BOSS attack: hit (miss if >= %.2f)' % BOSS_HIT) >= BOSS_HIT:
        rolls.say('  BOSS misses')
        return False
    rolls.next('BOSS attack: evasion')
    crit = rolls.next('BOSS attack: critical (if < %.2f)' % BOSS_CRIT) < BOSS_CRIT
    rolls.next('BOSS attack: variance 1')
    rolls.next('BOSS attack: variance 2')
    rolls.say('  BOSS hits' + (' (critical)' if crit else ''))
    return crit


def fight_total(seed, total, offset, timeline, say=None):
    """The tracer's total when the fight starts, for `seed`, and BERLY's wait (None
    without a timeline): `total` is that of the reference run of the timeline"""
    if not timeline:
        return total, None
    # values from the tracer's index `first` (rngtool's first + offset)
    first = timeline.events[0][1] if timeline.events else 0
    values = [v for _, v in rngtool.values(seed, 0, first + offset, timeline.setup + 400 - first)]

    def value(index):
        return values[index - first]

    extra, wait, rolls = timeline.simulate(value, say)
    result = total + extra
    if say:
        say('Encounter counter rolled %d times before the fight (%d in the reference run); the fight starts '
            'at total %d' % (len(rolls), timeline.rolls, result))
    return result, wait


def predict(seed, total, offset, turns=10, timeline=None):
    """Simulates the fight; returns (attacks until the body slam or None, frames lost to
    critical hits and BOSS's attacks, rolls with the description). rolls.crits: the
    number of critical hits of the party, rolls.boss: BOSS's actions on the party."""
    lines = []
    total, wait = fight_total(seed, total, offset, timeline, lines.append)
    rolls = Rolls(seed, total, offset)
    rolls.lines = lines
    rolls.total = total
    rolls.wait = wait
    hp = BOSS_HP
    texts = set()
    attacks = 0
    frames = 0
    rolls.crits = 0
    rolls.boss = []
    rolls.hp = None
    rolls.say('Battle start')
    for k in range(START_CALLS):
        rolls.next('battle start: Change Enemy State (resetStateCounts)')
    for turn in range(1, turns + 1):
        rolls.say('Turn %d: commands' % turn)
        boss_ai(rolls, hp, 'for the commands')
        for name, base, cri in PARTY:
            attacks += 1
            rolls.say('Attack %d: %s' % (attacks, name))
            rolls.next('reflection')
            rolls.next('counter')
            rolls.next('hit (always)')
            rolls.next('evasion (never)')
            crit = rolls.next('critical (if < %.2f)' % cri) < cri
            r1 = rolls.next('variance 1')
            r2 = rolls.next('variance 2')
            dmg = damage(base, crit, r1, r2)
            low, high = damage_range(base, crit)
            hp -= dmg
            if crit:
                rolls.crits += 1
                frames += CRIT_FRAMES
            rolls.damages.append('%d%s' % (dmg, 'C' if crit else ''))
            rolls.say('  %s %d damage%s (%d-%d), BOSS HP %d' %
                      (name, dmg, ' CRITICAL' if crit else '', low, high, hp))
            for limit in TEXT_HP:
                if hp <= limit and limit not in texts:
                    texts.add(limit)
                    for k in range(TEXT_CALLS):
                        rolls.next('text at HP <= %d' % limit)
            if hp <= SLAM_HP:
                rolls.say('BOSS HP %d <= %d: body slam after %d attacks' % (hp, SLAM_HP, attacks))
                rolls.hp = hp
                if hp > SURE_HP:
                    rolls.say('After the slam, BOSS has %d HP: OMORI needs %d damage in the next turn '
                              '(1 in 16 attacks without a critical hit does less)' % (hp + 2, hp + 1))
                return attacks, frames, rolls
        rolls.say('Turn %d: BOSS' % turn)
        action = boss_ai(rolls, hp, 'for his action')
        if action == DO_NOTHING:
            for what in ('reflection', 'counter', 'hit', 'evasion'):
                rolls.next('BOSS DO NOTHING: ' + what)
        elif action == ATTACK:
            crit = boss_hit(rolls)
            frames += BOSS_ATTACK_FRAMES + (CRIT_FRAMES if crit else 0)
            rolls.boss.append('attack+crit' if crit else 'attack')
        else:
            rolls.next('ATTACK TWICE: random target 1')
            rolls.next('ATTACK TWICE: random target 2')
            crits = boss_hit(rolls) + boss_hit(rolls)
            frames += BOSS_TWICE_FRAMES + CRIT_FRAMES * crits
            rolls.boss.append('twice' + '+crit' * crits)
    return None, frames, rolls


#---------------------------------------------------------------------------------
# Many seeds at once, with numpy
#---------------------------------------------------------------------------------

def values_np(np, seeds, start, count):
    """Math.random values from index `start` (0 = first call of the game) for each
    seed, as rngtool.values: an array (seeds, count)"""
    U = np.uint64
    s0 = np.array(seeds, dtype=U)
    s1 = s0.copy()
    mant = U(rngtool.MANTISSA)
    exp = U(0x7FF)
    canonical = U(rngtool.CANONICAL_NAN)
    first_block = start // rngtool.BLOCK
    blocks = (start + count + rngtool.BLOCK - 1) // rngtool.BLOCK
    out = np.empty((len(seeds), (blocks - first_block) * rngtool.BLOCK), dtype=U)
    for block in range(blocks):
        keep = block >= first_block
        base = (block - first_block) * rngtool.BLOCK
        for j in range(rngtool.BLOCK):
            a = s0
            a = a ^ (a << U(23))
            a = a ^ (a >> U(17))
            a = a ^ s1
            a = a ^ (s1 >> U(26))
            s0, s1 = s1, a
            if keep:
                # each block of values is returned in reverse order
                out[:, base + rngtool.BLOCK - 1 - j] = (s0 + s1) & mant
        for s in (s0, s1):
            nan = (((s >> U(52)) & exp) == exp) & ((s & mant) != 0)
            s[nan] = canonical
    offset = start - first_block * rngtool.BLOCK
    return out[:, offset:offset + count].astype(np.float64) / float(1 << 52)


class StreamNP:
    """The values of many seeds, generated block by block, keeping the last few blocks:
    get(a) returns the values at rngtool's indices `a` (one per seed)"""

    def __init__(self, np, seeds, capacity=24):
        self.np = np
        U = np.uint64
        self.U = U
        self.s0 = np.array(seeds, dtype=U)
        self.s1 = self.s0.copy()
        self.rows = np.arange(len(seeds))
        self.buf = np.empty((len(seeds), capacity * rngtool.BLOCK), dtype=np.float64)
        self.base = 0       # rngtool's index of buf[:, 0]
        self.filled = 0     # columns of buf that hold values

    def block(self, keep=True):
        """Generates the next block; returns its values if `keep`"""
        np, U = self.np, self.U
        mant = U(rngtool.MANTISSA)
        # one row per value: writing a row is faster than a column
        out = np.empty((rngtool.BLOCK, len(self.rows)), dtype=U) if keep else None
        s0, s1 = self.s0, self.s1
        for j in range(rngtool.BLOCK):
            a = s0
            a = a ^ (a << U(23))
            a = a ^ (a >> U(17))
            a = a ^ s1
            a = a ^ (s1 >> U(26))
            s0, s1 = s1, a
            if keep:
                np.bitwise_and(s0 + s1, mant, out=out[rngtool.BLOCK - 1 - j])
        exp = U(0x7FF)
        for st in (s0, s1):
            nan = (((st >> U(52)) & exp) == exp) & ((st & mant) != 0)
            st[nan] = U(rngtool.CANONICAL_NAN)
        self.s0, self.s1 = s0, s1
        return out.T.astype(np.float64) / float(1 << 52) if keep else None

    def ensure(self, low, high):
        """Keeps the values from index `low` (no smaller index is asked for later), and
        generates them up to index `high`"""
        while self.base + self.filled <= high:
            if self.filled == 0 and self.base + rngtool.BLOCK <= low:
                self.block(False)              # not needed: skipped
                self.base += rngtool.BLOCK
                continue
            if self.filled + rngtool.BLOCK > self.buf.shape[1]:
                # full: drops the blocks before `low`
                drop = min((low - self.base) // rngtool.BLOCK * rngtool.BLOCK, self.filled)
                if drop <= 0:
                    raise RuntimeError('the seeds are too far apart in the random numbers')
                self.buf[:, :self.filled - drop] = self.buf[:, drop:self.filled]
                self.filled -= drop
                self.base += drop
            self.buf[:, self.filled:self.filled + rngtool.BLOCK] = self.block()
            self.filled += rngtool.BLOCK

    def get(self, a):
        return self.buf[self.rows, a - self.base]


# Math.random in C, compiled with gcc on the first use (much faster than numpy); the
# numpy version is used without gcc
C_SOURCE = r"""
#include <stdint.h>
#define BLOCK 62
#define MANTISSA ((1ULL << 52) - 1)
#define CANONICAL_NAN 0x7FF8000000000000ULL
static uint64_t stored(uint64_t x) {
    if (((x >> 52) & 0x7FF) == 0x7FF && (x & MANTISSA)) return CANONICAL_NAN;
    return x;
}
/* values of rngtool.values(seed, 0, start, count) for each seed, into out[n][count] */
void generate(const int64_t *seeds, int n, int64_t start, int count, double *out) {
    for (int i = 0; i < n; i++) {
        uint64_t s0 = (uint64_t)seeds[i], s1 = s0;
        double *row = out + (int64_t)i * count;
        for (int64_t base = 0; base < start + count; base += BLOCK) {
            uint64_t block[BLOCK];
            for (int j = 0; j < BLOCK; j++) {
                uint64_t a = s0, b = s1;
                a ^= a << 23; a ^= a >> 17; a ^= b; a ^= b >> 26;
                s0 = b; s1 = a;
                block[BLOCK - 1 - j] = (s0 + s1) & MANTISSA;
            }
            s0 = stored(s0); s1 = stored(s1);
            for (int k = 0; k < BLOCK; k++) {
                int64_t index = base + k;
                if (index >= start && index < start + count)
                    row[index - start] = (double)block[k] / 4503599627370496.0;
            }
        }
    }
}
"""

_C_GENERATE = False


def c_generate():
    """The C function, or None without gcc"""
    global _C_GENERATE
    if _C_GENERATE is False:
        _C_GENERATE = None
        try:
            import ctypes
            import hashlib
            import subprocess
            import tempfile
            cache = os.path.join(os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache'), 'bossseed')
            os.makedirs(cache, exist_ok=True)
            lib = os.path.join(cache, 'xorshift-%s.so' % hashlib.sha1(C_SOURCE.encode()).hexdigest()[:12])
            if not os.path.exists(lib):
                with tempfile.TemporaryDirectory() as tmp:
                    src = os.path.join(tmp, 'xorshift.c')
                    with open(src, 'w') as f:
                        f.write(C_SOURCE)
                    subprocess.run(['gcc', '-O2', '-shared', '-fPIC', '-o', lib + '.tmp', src], check=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    os.replace(lib + '.tmp', lib)
            function = ctypes.CDLL(lib).generate
            function.restype = None
            function.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int64, ctypes.c_int, ctypes.c_void_p]
            _C_GENERATE = function
        except Exception:
            _C_GENERATE = None
    return _C_GENERATE


class ArrayValues:
    """The values of many seeds from rngtool's index `start`, generated in C at once:
    the same interface as StreamNP"""

    def __init__(self, np, seeds, start, count):
        self.rows = np.arange(len(seeds))
        self.base = start
        self.filled = count
        seeds = np.ascontiguousarray(seeds, dtype=np.int64)
        self.buf = np.empty((len(seeds), count), dtype=np.float64)
        c_generate()(seeds.ctypes.data, len(seeds), start, count, self.buf.ctypes.data)

    def ensure(self, low, high):
        if low < self.base or high >= self.base + self.filled:
            raise RuntimeError('values %d-%d not generated' % (low, high))

    def get(self, a):
        return self.buf[self.rows, a - self.base]


def fight_values_np(np, seeds, total, offset, timeline, width):
    """The values from the fight's start for each seed (the tracer's index total + 1),
    with the random numbers of the timeline before it; returns (V, totals, BERLY's waits)"""
    if c_generate() and len(seeds) > 1024:
        # in parts, as the values before the fight take 76 kB per seed
        parts = [fight_values_np(np, seeds[i:i + 1024], total, offset, timeline, width)
                 for i in range(0, len(seeds), 1024)]
        return tuple(np.concatenate([part[k] for part in parts]) for k in range(3))
    if c_generate():
        first = (timeline.events[0][1] if timeline and timeline.events else total) + offset
        # the fight starts at most 2 calls per roll later than in the reference run
        last = total + offset + width + (2 * len(timeline.events) if timeline else 0)
        stream = ArrayValues(np, seeds, first, last - first + 1)
    else:
        stream = StreamNP(np, seeds)
    n = len(seeds)
    shift = np.zeros(n, dtype=np.int64)
    wait = np.zeros(n, dtype=np.int64)

    def value(position):
        a = position + offset + shift
        stream.ensure(int(a.min()), int(a.max()) + 1)
        return stream.get(a)

    if timeline:
        count = np.zeros(n, dtype=np.float64)
        steps = 30
        for event in timeline.events:
            kind = event[0]
            if kind == 'T':
                steps = event[2]
                count = np.floor(steps * value(event[1])) + np.floor(steps * value(event[1] + 1)) + 1
                shift += 2
            elif kind == 'S':
                count -= event[2]
            elif kind == 'X':
                expired = count <= 0
                if expired.any():
                    new = np.floor(steps * value(event[1])) + np.floor(steps * value(event[1] + 1)) + 1
                    count = np.where(expired, new, count)
                    shift += 2 * expired
            elif kind == 'H':
                p = event[1]
                w = np.floor(30 * value(p[0])) + np.floor(30 * value(p[1])) + 60
                shift -= w >= 115
            elif kind == 'W':
                wait = 30 + np.floor(15 * value(event[1])).astype(np.int64)
            elif kind == 'L':
                p = event[1]
                w = np.floor(15 * value(p[1])) + np.floor(15 * value(p[3])) + 60
                shift -= np.where(w <= 84, 0, np.where(w == 85, 1, 2))
        totals = total + shift - 2 * timeline.rolls
    else:
        totals = np.full(n, total, dtype=np.int64)
    start = totals + 1 + offset
    stream.ensure(int(start.min()), int(start.max()) + width)
    V = stream.buf[stream.rows[:, None], (start - stream.base)[:, None] + np.arange(width)[None, :]]
    return V, totals, wait


def simulate_np(np, V, turns):
    """predict() for each row of values V; returns (attacks, frames lost, ATTACK TWICE
    used, BOSS's HP at the slam), attacks = 0 where the fight is not over after `turns`
    turns"""
    n, width = V.shape
    rows = np.arange(n)
    c = np.zeros(n, dtype=np.int64)
    hp = np.full(n, BOSS_HP, dtype=np.int64)
    attacks = np.zeros(n, dtype=np.int64)
    done = np.zeros(n, dtype=bool)
    texts = {limit: np.zeros(n, dtype=bool) for limit in TEXT_HP}
    frames = np.zeros(n, dtype=np.int64)
    twice_used = np.zeros(n, dtype=bool)

    def at(k):
        return V[rows, np.minimum(c + k, width - 1)]

    def ai():
        """Returns (calls, action: 0 nothing, 1 attack, 2 attack twice)"""
        low = hp <= AI_LOW_HP
        attack = ~low & (at(3) < 0.3)
        twice = ~low & ~attack & (at(5) < 0.3)
        calls = np.where(low, 3, np.where(attack, 6, np.where(twice, 8, 10)))
        return calls, np.where(attack, 1, np.where(twice, 2, 0))

    def boss_hit_calls():
        return np.where(at(2) >= BOSS_HIT, 3, 7)

    c += START_CALLS
    for turn in range(turns):
        calls, _ = ai()
        c += np.where(done, 0, calls)
        for name, base, cri in PARTY:
            active = ~done
            crit = at(4) < cri
            value = np.where(crit, base * 1.5 + 1.5, float(base))
            amp = np.floor(value * VARIANCE / 100)
            v = np.floor((amp + 1) * at(5)) + np.floor((amp + 1) * at(6)) - amp
            dmg = np.maximum(0, np.floor(value + v + 0.5)).astype(np.int64)
            hp = np.where(active, hp - dmg, hp)
            frames += CRIT_FRAMES * (active & crit)
            attacks += active
            c += np.where(active, 7, 0)
            for limit in TEXT_HP:
                show = active & ~texts[limit] & (hp <= limit)
                texts[limit] |= show
                c += np.where(show, TEXT_CALLS, 0)
            done |= active & (hp <= SLAM_HP)
        active = ~done
        calls, action = ai()
        c += np.where(active, calls, 0)
        nothing = action == 0
        attack = action == 1
        first = np.where(attack, 0, 2)          # ATTACK TWICE rolls 2 targets first
        hit1 = np.where(at(first + 2) >= BOSS_HIT, 3, 7)
        hit2 = np.where(at(first + hit1 + 2) >= BOSS_HIT, 3, 7)
        crit1 = (hit1 == 7) & (at(first + 4) < BOSS_CRIT)
        crit2 = (hit2 == 7) & (at(first + hit1 + 4) < BOSS_CRIT)
        boss_frames = np.where(nothing, 0, np.where(attack, BOSS_ATTACK_FRAMES + CRIT_FRAMES * crit1,
                               BOSS_TWICE_FRAMES + CRIT_FRAMES * (crit1.astype(np.int64) + crit2)))
        frames += np.where(active, boss_frames, 0)
        twice_used |= active & (action == 2)
        action_calls = np.where(nothing, 4, np.where(attack, hit1, 2 + hit1 + hit2))
        c += np.where(active, action_calls, 0)
    if c.max() >= width:
        raise RuntimeError('not enough values: %d needed' % c.max())
    return np.where(done, attacks, 0), frames, twice_used, hp


#---------------------------------------------------------------------------------

TIMELINE = None


def init_worker(path):
    global TIMELINE
    TIMELINE = Timeline(path) if path else None


def search_chunk(job):
    """Simulates the seeds from `first` to `last`; returns the finished fights that need
    at most `keep` attacks, as (attacks, BOSS has 15 HP at the slam, frames lost, ATTACK
    TWICE used, BERLY's wait, seed)"""
    import numpy as np
    first, last, total, offset, turns, keep = job
    seeds = list(range(first, last + 1))
    V, _, wait = fight_values_np(np, seeds, total, offset, TIMELINE, 40 + turns * 110)
    attacks, frames, twice, hp = simulate_np(np, V, turns)
    finished = np.nonzero((attacks > 0) & (attacks <= keep))[0]
    lost = frames + (np.maximum(wait - WAIT_MIN, 0) if TIMELINE else 0)
    return len(seeds), last, [(int(attacks[k]), bool(hp[k] > SURE_HP), int(lost[k]), bool(twice[k]), int(wait[k]),
                               seeds[k]) for k in finished]


class SavedSeeds:
    """The file of found seeds: the settings, the seeds searched, and the seeds with the
    fewest attacks (and all with at most --max-attacks), sorted by the number of attacks,
    then with BOSS at 15 HP after the seeds with less, then by the frames lost:
        # bossseed.py search: total 9238, offset 1, turns 2, timeline ref1.log, frames, hp
        # searched 1-30000000
        # seed  attacks  hp  lost  total  wait  crits  BOSS  damage of each attack
        34629396  5  11  87  9244  32  5  nothing  33C 22C 32C 23C 29C
    hp: BOSS's HP when the slam starts (at 15, OMORI's next attack has to do more than
    15 damage, see SURE_HP). lost: the frames lost compared with the fastest possible
    fight of this many attacks
    (BERLY's shortest wait, no critical hit, BOSS doing nothing): BERLY's wait - 30, 17
    per critical hit, 17 for BOSS's ATTACK, about 80 for his ATTACK TWICE (marked
    "twice", not measured). total: the RNG tracer's total when the fight starts. wait:
    BERLY's random wait on map 92 (event 39, command 29). BOSS: his actions on the
    party (nothing, attack, attack+crit, twice).
    """

    def __init__(self, path, args):
        self.path = path
        self.settings = 'total %d, offset %d, turns %d' % (args.total, args.offset, args.turns)
        if args.timeline:
            self.settings += ', timeline ' + os.path.basename(args.timeline)
        self.settings += ', frames, hp'
        self.timeline = Timeline(args.timeline) if args.timeline else None
        self.max_attacks = args.max_attacks
        self.args = args
        self.ranges = []     # [first, last] searched
        self.seeds = {}      # seed: (attacks, BOSS at 15 HP, frames lost, ATTACK TWICE used)
        self.details = {}    # seed: text after the "lost" column
        self.hps = {}        # seed: BOSS's HP at the slam
        if not os.path.exists(path):
            return
        for line in open(path):
            line = line.strip()
            if line.startswith('# bossseed.py search:'):
                settings = line.split(':', 1)[1].strip()
                if settings != self.settings:
                    sys.exit('%s was searched with %s, not %s: use --save with another file'
                             % (path, settings, self.settings))
            elif line.startswith('# searched '):
                for part in line[len('# searched '):].split(','):
                    first, last = part.strip().split('-')
                    self.ranges.append([int(first), int(last)])
            elif line and not line.startswith('#'):
                f = line.split()
                seed = int(f[0])
                self.seeds[seed] = (int(f[1]), int(f[2]) > SURE_HP, int(f[3]), 'twice' in f[7])
                self.hps[seed] = int(f[2])
                self.details[seed] = ' '.join(f[4:])

    def searched(self, first, last):
        self.ranges.append([first, last])
        self.ranges.sort()
        merged = []
        for r in self.ranges:
            if merged and r[0] <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], r[1])
            else:
                merged.append(list(r))
        self.ranges = merged

    def last_searched(self):
        return self.ranges[-1][1] if self.ranges else 0

    def add(self, seed, key):
        self.seeds[seed] = key

    def best_attacks(self):
        return min(k[0] for k in self.seeds.values()) if self.seeds else None

    def keep_limit(self):
        """Seeds with more attacks than this are dropped"""
        best = self.best_attacks()
        return max(self.max_attacks, best or 0)

    def kept(self):
        """(attacks, BOSS at 15 HP, frames lost, ATTACK TWICE used, seed), best first"""
        limit = self.keep_limit()
        return sorted(k + (seed,) for seed, k in self.seeds.items() if k[0] <= limit)

    def detail(self, seed):
        if seed not in self.details:
            attacks, frames, rolls = predict(seed, self.args.total, self.args.offset, self.args.turns, self.timeline)
            self.hps[seed] = rolls.hp
            wait = rolls.wait if rolls.wait is not None else 0
            self.details[seed] = '%d  %d  %d  %s  %s' % (rolls.total, wait, rolls.crits, ','.join(rolls.boss) or 'nothing',
                                                       ' '.join(rolls.damages))
        return self.details[seed]

    def save(self):
        kept = self.kept()
        self.seeds = dict((k[-1], k[:-1]) for k in kept)
        lines = ['# bossseed.py search: ' + self.settings,
                 '# searched ' + ', '.join('%d-%d' % tuple(r) for r in self.ranges),
                 '# seed  attacks  hp  lost  total  wait  crits  BOSS  damage of each attack (C: critical hit)']
        for k in kept:
            lines.append(self.line(k[-1]))
        tmp = self.path + '.tmp'
        with open(tmp, 'w') as f:
            f.write('\n'.join(lines) + '\n')
        os.replace(tmp, self.path)

    def line(self, seed):
        detail = self.detail(seed)
        attacks, risky, lost, twice = self.seeds[seed]
        return '%d  %d  %d  %d  %s' % (seed, attacks, self.hps[seed], lost, detail)

    def describe(self, seed, attacks, risky, lost, twice, wait):
        text = 'seed %d: %d attacks, %d frames lost' % (seed, attacks, lost)
        if risky:
            text += ', BOSS at 15 HP at the slam'
        if self.timeline:
            text += ' (BERLY waits %d)' % wait
        if twice:
            text += ', BOSS uses ATTACK TWICE (frames estimated)'
        return text


def search(args):
    import multiprocessing
    saved = SavedSeeds(args.save, args)
    start = args.start if args.start is not None else saved.last_searched() + 1
    if start > args.end:
        sys.exit('Nothing to search: %s has the seeds up to %d' % (args.save, saved.last_searched()))
    best = saved.best_attacks()
    if best:
        print('%s: %d seeds searched before, best %d attacks (%d seeds)' %
              (args.save, sum(r[1] - r[0] + 1 for r in saved.ranges), best, len(saved.kept())))
    print('searching seeds %d-%d' % (start, args.end), flush=True)
    # the workers return the fights with up to 2 attacks more than the most kept, in
    # case the best is not found
    keep = max(args.max_attacks, best or 0) + 2
    jobs = [(first, min(first + args.batch - 1, args.end), args.total, args.offset, args.turns, keep)
            for first in range(start, args.end + 1, args.batch)]
    tried = 0
    t0 = time.time()
    last_report = last_save = t0
    try:
        with multiprocessing.Pool(args.jobs, init_worker, (args.timeline,)) as pool:
            # in order of the seeds, so that the seeds searched are always from `start`
            # to `last`
            for count, last, results in pool.imap(search_chunk, jobs):
                for attacks, risky, lost, twice, wait, seed in results:
                    if best is None or attacks < best:
                        best = attacks
                        print('best so far: ' + saved.describe(seed, attacks, risky, lost, twice, wait), flush=True)
                    elif attacks <= args.max_attacks:
                        print('  ' + saved.describe(seed, attacks, risky, lost, twice, wait), flush=True)
                    if attacks <= max(saved.keep_limit(), best):
                        saved.add(seed, (attacks, risky, lost, twice))
                saved.searched(start, last)
                tried += count
                now = time.time()
                if now - last_save > 60:
                    saved.save()
                    last_save = now
                if now - last_report > 60:
                    print('  ... %d seeds tried (up to %d), %.0f seeds/s' % (tried, last, tried / (now - t0)),
                          file=sys.stderr, flush=True)
                    last_report = now
    except KeyboardInterrupt:
        print('interrupted')
    saved.save()
    print('%d seeds tried in %.0f s' % (tried, time.time() - t0))
    kept = saved.kept()
    if kept:
        print('%s: %d seeds with %d attacks or fewer, the fewest frames lost first (seeds %s searched):' %
              (args.save, len(kept), saved.keep_limit(), ', '.join('%d-%d' % tuple(r) for r in saved.ranges)))
        print('  seed  attacks  hp  lost  total  wait  crits  BOSS  damage')
        for k in kept[:args.max]:
            print('  ' + saved.line(k[-1]))
        if len(kept) > args.max:
            print('  ... %d more' % (len(kept) - args.max))
    else:
        print('No seed ends the fight within %d turns' % args.turns)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('predict', 'search', 'check'):
        p = sub.add_parser(name)
        p.add_argument('--total', type=int, default=9238,
                       help="the RNG tracer's total when the fight starts (default 9238); with "
                            "--timeline, in the run of its log")
        p.add_argument('--timeline', metavar='LOG',
                       help='log of the probe mod (bossprobe) in a run of the movie: the encounter '
                            'counter and the random waits before the fight')
        p.add_argument('--offset', type=int, default=1,
                       help="rngtool.py's index of the tracer's #0 (default 1: the game calls "
                            "Math.random twice before the tracer is loaded)")
        p.add_argument('--turns', type=int, default=2 if name != 'predict' else 10,
                       help='turns simulated (default 2, 10 for predict)')
        if name == 'predict':
            p.add_argument('--seed', type=int, required=True)
        else:
            p.add_argument('--from', dest='start', type=int,
                           help='first seed (default: after the seeds searched before, or 1)')
            p.add_argument('--to', dest='end', type=int, default=2 ** 31 - 1, help='last seed')
            p.add_argument('--batch', type=int, default=8192, help='seeds computed at once')
            p.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) // 2),
                           help='processes (default: half the CPUs, more do not help)')
        if name == 'search':
            p.add_argument('--max-attacks', type=int, default=5,
                           help='also keep the seeds that need at most this many attacks (default 5)')
            p.add_argument('--max', type=int, default=20, help='maximum number of seeds listed (default 20)')
            p.add_argument('--save', default='bossseeds.txt',
                           help='file that keeps the seeds searched and found (default bossseeds.txt); '
                                'a search continues it')
    args = parser.parse_args()
    timeline = Timeline(args.timeline) if args.timeline else None

    if args.command == 'predict':
        if args.seed == 0:
            sys.exit('V8 ignores the seed 0')
        attacks, frames, rolls = predict(args.seed, args.total, args.offset, args.turns, timeline)
        print('\n'.join(rolls.lines))
        if attacks is None:
            print('The fight is not over after %d turns' % args.turns)
        else:
            lost = frames + (max(rolls.wait - WAIT_MIN, 0) if rolls.wait is not None else 0)
            print('%d attacks, BOSS at %d HP at the slam, %d critical hits, BOSS: %s; %d frames lost (wait %s, '
                  '%d frames in the fight)%s' %
                  (attacks, rolls.hp, rolls.crits, ','.join(rolls.boss) or 'nothing', lost,
                   rolls.wait if rolls.wait is not None else '-', frames,
                   '; ATTACK TWICE is an estimate' if any('twice' in b for b in rolls.boss) else ''))
    elif args.command == 'search':
        if args.start is not None and args.start < 1:
            sys.exit('V8 ignores the seed 0')
        search(args)
    else:
        # compare the fast simulation with predict()
        import numpy as np
        args.start = args.start or 1
        seeds = list(range(args.start, min(args.end, args.start + args.batch - 1) + 1))
        V, totals, waits = fight_values_np(np, seeds, args.total, args.offset, timeline, 40 + args.turns * 110)
        attacks, frames, twice, hp = simulate_np(np, V, args.turns)
        wrong = 0
        for k, s in enumerate(seeds):
            a, f, rolls = predict(s, args.total, args.offset, args.turns, timeline)
            t = any('twice' in b for b in rolls.boss)
            if (a or 0) != attacks[k] or (a and (f != frames[k] or t != twice[k] or rolls.hp != hp[k])) or \
                    rolls.total != totals[k] or \
                    (timeline and rolls.wait != waits[k]):
                wrong += 1
                if wrong <= 10:
                    print('seed %d: predict %s %s %s total %d wait %s, search %s %s %s total %d wait %d' %
                          (s, a, f, t, rolls.total, rolls.wait, attacks[k], frames[k], twice[k], totals[k], waits[k]))
        print('%d seeds compared, %d differ' % (len(seeds), wrong))


if __name__ == '__main__':
    main()
