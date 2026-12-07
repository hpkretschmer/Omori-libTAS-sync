#!/usr/bin/env python3
"""Builds the map 95 timeline of a walkprobe log (the reference run): per map frame the fixed RNG calls before the
walkers (pre: interpreter), the walkers' camera and map tag, the player's step (encounter count -1), the encounter
check (run flag), the fixed calls after (post: letter sounds); encounter count rolls of battle processing (in pre);
battles after a frame. Writes JSON."""
import json, sys

def build(path):
    M, E, U, X, R, B, G = [], {}, set(), {}, [], {}, []
    P = None
    for line in open(path):
        f = line.split()
        if not f: continue
        k = f[0]
        if k == 'P': P = line.strip()
        elif k == 'M': M.append((int(f[1]), int(f[2])))
        elif k == 'E':
            fr = int(f[1]); E.setdefault(fr, []).append(dict(eid=int(f[2]), i0=int(f[3]), n=int(f[4]), dx=f[8], tag=float(f[10]), before=f[11], after=f[13]))
        elif k == 'U': U.add(int(f[1]))
        elif k == 'X': X[int(f[1])] = (int(f[5]), int(f[6]), int(f[8]), int(f[3]))   # run, count before, after, idx after
        elif k == 'R': R.append((int(f[1]), int(f[3]), int(f[4])))                    # frame, idx, count
        elif k == 'B': B[int(f[1])] = (int(f[2]), int(f[3]))                            # troop, idx
        elif k == 'G': G.append((int(f[1]), f[2], int(f[3])))
    frames = []
    arrival = R[0]
    for n, (fr, mi) in enumerate(M):
        ev = E[fr]
        assert [e['eid'] for e in ev] == [4, 8, 12], fr
        e_first = ev[0]['i0']
        e_end = ev[-1]['i0'] + ev[-1]['n']
        pre = e_first - mi
        rolls_pre = [r for r in R if r[0] == fr and mi <= r[1] < e_first]
        x = X.get(fr)
        xroll = 2 if x and x[1] <= 0 and x[0] == 0 else 0
        nxt = M[n + 1][1] if n + 1 < len(M) else None
        item = dict(frame=fr, pre=pre, pre_rolls=[r[1] - mi for r in rolls_pre],
                    walk=[(e['dx'], e['tag']) for e in ev], step=fr in U,
                    check=(x[0] if x else None), battle=None)
        if fr in B:
            item['battle'] = B[fr][0]
            item['post'] = 0
            item['block'] = (nxt - (e_end + xroll)) if nxt else None
        else:
            item['post'] = (nxt - (e_end + xroll)) if nxt is not None else 0
        # reference values for checking
        item['ref'] = dict(m=mi, e=[(e['i0'], e['n']) for e in ev], x=x)
        frames.append(item)
    first_state = {e['eid']: e['before'] for e in E[M[0][0]]}
    return dict(arrival_idx=arrival[1], arrival_count=arrival[2], first_m=M[0][1], walkers=first_state,
                passability=P, frames=frames)

if __name__ == '__main__':
    t = build(sys.argv[1])
    json.dump(t, open(sys.argv[2], 'w'))
    fr = t['frames']
    print('frames', len(fr), 'arrival', t['arrival_idx'], 'count', t['arrival_count'], 'first M', t['first_m'],
          'battles', [(f['frame'], f['battle'], f['block']) for f in fr if f['battle']],
          'pre-rolls', [(f['frame'], f['pre_rolls']) for f in fr if f['pre_rolls']])
    print('pre>0 frames', sum(1 for f in fr if f['pre']), 'post>0 frames', sum(1 for f in fr if f['post']),
          'steps', sum(f['step'] for f in fr), 'checks', sum(f['check'] is not None for f in fr))
