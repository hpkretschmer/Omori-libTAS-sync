#!/usr/bin/env python3
"""Map 92 after the Boss fight: from the scripted locate (encounter roll at index L) to the arrival roll on map 95.
Built from a TAS Snap trace of the reference (moles/v3full.trace): per frame the fixed RNG calls, the step
completions that count down the encounter counter, and whether an event runs (no encounter roll then)."""
import json, math, re, sys

def build(trace, locate_frame=33895, transfer_frame=34414):
    rows = {}
    for l in open(trace):
        m = re.match(r'f=(\d+) rng=(\d+) .* map=(\d+) player=([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+),\d+,\d+ int=(\S+)', l)
        if m:
            rows[int(m.group(1))] = (int(m.group(2)), float(m.group(4)), float(m.group(5)), float(m.group(6)), float(m.group(7)), m.group(8))
    frames = []
    for f in range(locate_frame + 1, transfer_frame):
        rng, x, y, rx, ry, it = rows[f]
        p = rows[f - 1]
        moved_before = p[1] != p[3] or p[2] != p[4]
        stopped = x == rx and y == ry
        started_event = not it.startswith('0:0:0') and p[5].startswith('0:0:0')
        frames.append(dict(frame=f, calls=rng - p[0], step=moved_before and stopped and not started_event,
                           free=it.startswith('0:0:0')))
    return dict(first_rng=rows[locate_frame][0] - 2, frames=frames, end_rng=rows[transfer_frame - 1][0])

def arrival(seg, v, L, extra=None):
    """index of the map 95 arrival roll, for the locate roll at L (two calls L, L+1); extra: {full movie frame:
    calls} added by manips after the locate roll"""
    count = math.floor(30 * v(L)) + math.floor(30 * v(L + 1)) + 1
    i = L + 2
    rolls = 0
    for f in seg['frames']:
        calls = f['calls'] + (extra.get(f['frame'], 0) if extra else 0)
        if f['step']:
            count -= 1
        if f['free'] and count <= 0:
            count = math.floor(30 * v(i)) + math.floor(30 * v(i + 1)) + 1
            i += 2; rolls += 1
            calls -= 2 if f.get('refroll') else 0
        i += max(calls, 0)
    return i, rolls

if __name__ == '__main__':
    seg = build(sys.argv[1])
    # the reference's own step roll is in the trace's calls: mark it so it is not counted twice
    for f in seg['frames']:
        if f['frame'] == 34102:
            f['calls'] -= 2
    json.dump(seg, open(sys.argv[2], 'w'))
    import seeds
    v = seeds.Values(49864743, 27000, 6000)
    print('steps', sum(f['step'] for f in seg['frames']), 'fixed calls', [(f['frame'], f['calls']) for f in seg['frames'] if f['calls']])
    print('reference: arrival roll at', arrival(seg, v, 28173), '(game: 28181)')
