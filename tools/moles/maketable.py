#!/usr/bin/env python3
"""maketable.py RESULT.json BOSSROWS.txt [MANIPS]: the manip table of a molesearch result (--happy both): the Boss
manips (types and frames from the manips file, default ../bossmanips-w2.txt next to bossseed.py), the Boss fight, the
manips after it, and RNG checkpoints.

Each manip has two frames:
  original: the frame in the original movie (movie-v3, seed 49864743: the any% movie up to the Boss, map 92 after
            the Boss, map 95 = base-snap frame + 34393), as measured;
  new:      the frame in the new movie, made from the original one in the order of the table: the White Space
            timesave (10 frames earlier after the Meow box), every manip above it (its inserted frames), BERLY's
            wait (map 92 event 39: textboxes after it start (wait - 30) frames later than in movie-v3) and, after
            the Boss, the Boss fight's frames lost against movie-v3's fight (4 crits, BOSS does nothing).
The mole fights themselves are not counted: after each mole fight, the new frames move by the difference between
your fight and movie-v3's.
The textbox texts come from boxtexts.json (boxtexts.py, from walkprobe runs of movie-v3)."""
import bisect, json, os, sys
import seeds as sd
import molesearch as M
import bossseed

HERE = os.path.dirname(os.path.abspath(__file__))
SNAP92, SNAP95 = 11994, 34393
REF_WAIT = 30               # BERLY's wait in movie-v3 (frames)
REF_BOSS_LOST = 68          # movie-v3's Boss fight: 4 crits, BOSS does nothing
WS_SAVE = 10                # the White Space timesave (frames)

r = M.rescore(json.load(open(sys.argv[1])))     # the current scoring (stored results may be older)
rows = [l for l in open(sys.argv[2]) if l.split('  clear:')[0].split(None, 8)[-1].strip() == r['boss_manips'].strip()]
assert rows, 'Boss row not found'
row = rows[0]
mpath = sys.argv[3] if len(sys.argv) > 3 else next(
    (x for x in (os.path.join(HERE, '..', 'bossmanips-w2.txt'), os.path.join(HERE, '..', 'boss', 'bossmanips-w2.txt'))
     if os.path.exists(x)), os.path.join(HERE, '..', 'bossmanips-w2.txt'))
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

# which Boss manips come after BERLY's wait (the Boss tool's reference timeline)
tl = bossseed.Timeline(os.path.join(getattr(sd, 'BOSS_DIR', os.environ.get('OMORI_BOSS_DIR', '.')), 'ref1.log'))
wait_pos = [e[1] for e in tl.events if e[0] == 'W'][0]
after_wait = {name: pos - 2 * bisect.bisect_left(tl.roll_indices, pos) > wait_pos
              for name, pos, _ in bossseed.load_manips(mpath)}

texts = json.load(open(os.path.join(HERE, 'boxtexts.json')))
tframes = {k: [f for f, _ in v] for k, v in texts.items()}


def text(frame, section):
    """the textbox on screen at `frame` of the original movie (the last one that started by then)"""
    k = bisect.bisect_right(tframes[section], frame) - 1
    return texts[section][k][1] if k >= 0 else '?'


rf = row.split()
wait, boss_lost = int(rf[5]), int(rf[3])
dwait = wait - REF_WAIT

# the manips in movie order: (original frame, last frame or None, name, calls, frames inserted, frames lost, what,
# text, section, after the wait, after the Boss)
items = []
boss_frames = 0
for m in r['boss_manips'].split():
    k = max(m.rfind('+'), m.rfind('-'))
    name, d = m[:k], int(m[k:])
    lost, _ = opts.get(name, {}).get(d, (None, None))
    lost = lost or 0
    boss_frames += lost
    c = clears.get(m, '')
    aw = after_wait.get(name, False)
    if name == 'white-space':
        items.append((6360, 6641, name, d, -WS_SAVE, lost,
                      'hold the Meow box open until 6641 (%s)' % ('both sentences typed' if d == 28 else
                                                                   '%d calls more than mashed' % (d - 2)),
                      text(6360, 'boss'), 'boss', False, False))
    elif name.startswith('pre-') or name.startswith('early-'):
        P = int(name.split('-')[1]) + (SNAP92 if name.startswith('pre-') else 0)
        items.append((P, None, name, d, lost, lost, 'insert %d empty frame%s before' % (lost, 's' if lost > 1 else ''),
                      text(P, 'boss'), 'boss', aw, False))
    elif c and not c.endswith('see-file'):
        # the Boss list's clear frames are those of the movie with this seed (BERLY's wait included)
        a, _, b = c.partition('-')
        a = int(a) - (dwait if aw else 0)
        b = int(b) - (dwait if aw else 0) if b else None
        if lost == 0:
            items.append((a, b, name, d, 0, 0, 'clear z/x (0 frames)', text(a, 'boss'), 'boss', aw, False))
        else:
            items.append((a, None, name, d, lost, lost, 'insert %d empty frame%s before' % (lost, 's' if lost > 1 else ''),
                          text(a, 'boss'), 'boss', aw, False))
    else:
        items.append((None, None, name, d, lost, lost, '? (see the manips file)', info.get(name, ''), 'boss', aw, False))
# the Boss fight's frames against movie-v3's (crits, BOSS's actions; BERLY's wait and the manips are counted apart)
dboss = boss_lost - boss_frames - dwait - REF_BOSS_LOST
for m in r['manips']:
    P, v = m.split(':')
    P, n = int(P), int(v[1:])
    full = P if P > 20000 else P + SNAP95
    where = ('map 92' if P > 20000 else 'Angry tutorial box' if 1095 <= P < 1300 else
             'Happy tutorial box' if 2926 <= P < 3100 else 'Sad tutorial box' if P >= 4880 else 'map 95')
    if v[0] in 'kd':
        what = 'insert %d empty frame%s before (%s)' % (n, 's' if n > 1 else '', 'completing press late' if v[0] == 'k'
                                                         else 'pause/close press late')
        items.append((full, None, m, None, n, n, what, text(full, 'map92' if P > 20000 else 'map95'), where, True, True))
    else:
        items.append((full, full + n - 1, m, None, 0, 0, 'clear z/x (0 frames)',
                      text(full, 'map92' if P > 20000 else 'map95'), where, True, True))

print('ROUTE %d: seed %d (%d attacks, %s, %s frames lost in the Boss part, total %s, BERLY wait %s, %s crits, BOSS %s)' % (
    r['loss'], r['seed'], int(rf[1]), rf[2], rf[3], rf[4], rf[5], rf[6], rf[7]))
print('  WTF roll at #%d -> WTF %d' % (sd.wtf_index_with(r['seed'], r['boss_manips'], mpath), sd.wtf_with(r['seed'], r['boss_manips'], mpath)))
print()
print('original = frame in movie-v3 (seed 49864743, no White Space timesave); new = frame in the new movie (the')
print('timesave, the manips above inserted, BERLY waits %d frames (movie-v3: %d), the Boss fight %+d frames against' % (
    wait, REF_WAIT, dboss))
print("movie-v3's). The mole fights are not counted: after each one, add your fight's difference to movie-v3's.")
print('For inserts the frame is the one to insert before (the completing press); for clears the frames to clear.')

shift = 0


def show(it):
    global shift
    a, b, name, calls, ins, lost, what, txt, section, aw, ab = it
    add = shift + (dwait if aw else 0) + (dboss if ab else 0)
    if a is None:
        o = n = '?'
    else:
        o = '%d' % a if b is None else '%d-%d' % (a, b)
        n = '%d' % (a + add) if b is None else '%d-%d' % (a + add, b + add)
    print('  %-16s %6s %5s %11s %11s  %s' % (name, '' if calls is None else '%+d' % calls, lost, o, n, what))
    print('  %16s %6s %5s %11s %11s  "%s"' % ('', '', '', '', '', txt))
    shift += ins


hdr = '  %-16s %6s %5s %11s %11s  %s' % ('manip', 'calls', 'lost', 'original', 'new', 'what to do / textbox')
print()
print('BEFORE THE BOSS')
print(hdr)
for it in sorted((i for i in items if not i[10]), key=lambda i: (i[0] is None, i[0] or 0)):
    show(it)
print()
print('BOSS FIGHT: first fight call #%d (total %s); %d frames against movie-v3\'s fight' % (int(rf[4]) + 1, rf[4], dboss))
# each attack as bossseed.py predicts it (crit roll: the RNG index of its critical hit roll)
print('  BOSS (%d HP)' % bossseed.BOSS_HP)
_, _, rolls = bossseed.predict(r['seed'], int(rf[4]), 1, turns=3, timeline=None)
crit_roll = None
for l in rolls.lines:
    if 'critical (if' in l:
        crit_roll = l.split()[0]
    elif ' damage' in l and 'BOSS HP' in l:
        f = l.split()
        print('    %-7s %3s damage%-9s crit roll %-7s BOSS HP %s' % (f[0], f[1], ' CRITICAL' if 'CRITICAL' in l else '',
                                                                 crit_roll, f[-1]))
    elif 'body slam' in l or 'After the slam' in l:
        print('    ' + l)
print()
print('AFTER THE BOSS')
print(hdr)
last = None
for it in sorted((i for i in items if i[10]), key=lambda i: i[0]):
    if it[8] != last:
        print('  -- %s' % it[8])
        last = it[8]
    show(it)
print()
print('FIGHTS: arrival roll #%d (the moles have 42 HP; crit roll = the RNG index of the attack\'s critical hit roll,' % r['arrival'])
print('  4 calls after the attack starts: reflection, counter, hit, evasion)')
for x in r['fights']:
    t, O, mode = x['troop'], x['omori'], x.get('mode')
    # the attackers and their start indices (molesim.angry/happy/happy_guard/sad)
    if t == 541:
        who = [('OMORI', O), ('KEL', O + 11), ('AUBREY', O + 18)]
        title = 'ANGRY mole (%d attacks)' % len(x['dmg'])
    elif t == 542 and mode == 'guard':
        who = [('OMORI', O), ('AUBREY', O + 7)]
        title = 'HAPPY mole (KEL guards first, OMORI and AUBREY attack)'
    elif t == 542:
        who = [('OMORI', O), ('KEL', O + 7), ('AUBREY', O + 14)]
        title = 'HAPPY mole (%d attacks)' % len(x['dmg'])
    else:
        who = [('OMORI', O), ('AUBREY', O + 15), ('HERO', O + 22)]
        title = 'SAD mole (%d actions: OMORI, KEL\'s ANNOY, AUBREY%s)' % (x['turns'], ', HERO' if x['turns'] > 3 else '')
    print('  %s%s' % (title, ', TOFU' if x['tofu'] else ''))
    hp = 42
    for k, d in enumerate(x['dmg']):
        name, at = who[k]
        hp -= d
        note = ' (to HEART: 30% of the damage goes to JUICE, the mole is SAD)' if t == 543 and k == 0 else ''
        print('    %-7s %3d damage%-9s crit roll #%-6d mole HP %d%s%s' % (name, d, ' CRITICAL' if x['crit'][k] else '', at + 4,
                                                                         max(hp, 0), ' (%d overkill)' % -hp if hp < 0 else '', note))
        if t == 543 and k == 0:
            print('    %-7s ANNOY (8 calls from #%d): the mole becomes ANGRY' % ('KEL', O + 7))
print('  TOFU total %d' % r['tofu'])
