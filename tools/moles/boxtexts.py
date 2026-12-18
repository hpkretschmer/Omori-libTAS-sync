#!/usr/bin/env python3
"""boxtexts.py OUT.json V3BOSS.walk MEASURE92.log BASE.walk: the textbox texts for maketable.py, from walkprobe
logs (W text lines: probe frame = libTAS frame - 18), as {section: [[movie frame, text], ...]} in frames of the
original movie (movie-v3, seed 49864743):
  boss:  a run of movie-v3 up to the Boss (V3BOSS),
  map92: the map 92 runs after the Boss (snap92 frames + 11994),
  map95: the base-snap runs of map 95 and the mole fights (base-snap frames + 34393).
The control codes (\\! pauses, \\{ size, \\c[n] colors, \\quake[n], \\lb ...) are removed and line breaks become " / "."""
import json, re, sys

PROBE = 18
OFFSET = {'boss': 0, 'map92': 11994, 'map95': 34393}


def clean(s):
    s = re.sub(r'\x1b(?:[A-Za-z]+(?:\[[^\]]*\])?|.)', '', s)
    s = re.sub(r'\s*\n+\s*', ' / ', s.strip())
    return re.sub(r'  +', ' ', s)


def read(path, offset):
    out = {}
    for line in open(path, errors='replace'):
        m = re.match(r'W text (\d+) \d+ \w+ (".*")\s*$', line)
        if not m:
            continue
        try:
            text = json.loads(m.group(2))
        except ValueError:
            continue
        out[int(m.group(1)) + PROBE + offset] = clean(text)
    return sorted(out.items())


if __name__ == '__main__':
    out, v3, m92, base = sys.argv[1:5]
    t = {'boss': read(v3, 0), 'map92': read(m92, OFFSET['map92']), 'map95': read(base, OFFSET['map95'])}
    json.dump(t, open(out, 'w'), indent=0, ensure_ascii=False)
    print({k: len(v) for k, v in t.items()})
