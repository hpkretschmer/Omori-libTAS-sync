#!/usr/bin/env python3
"""In-game savestates (the TAS Snap mod, mods/tassnap): test movies that start from a map transfer of the
full movie, and copying their inputs back into the full movie.

The mod records a snapshot of the game at each map transfer of a run (TASSNAP_RECORD=<folder>), and a run
started with TASSNAP_LOAD=<snapshot> goes from the boot straight to that transfer, with the same state
and RNG. The transfer's "anchor" is the frame in which the new map scene is created: in the full movie
the frame F of the snapshot, in a test movie the frame G where the mod loaded it. From the anchor on,
frame G + i of the test movie plays like frame F + i of the full movie, given the same inputs.

The mod numbers frames as the page script of libTAS does; the movie's frame is that number plus
FRAME_OFFSET (measured: see --offset).

Commands:
  list     the snapshots of a recording folder
  make     a test movie from a snapshot: Scroll Lock (every other frame) while the game boots, then the full movie's inputs
           from the snapshot's frame on (so that it first plays like the full movie: check with compare)
  splice   copy a test movie's inputs into the full movie: the full movie up to the anchor, the test
           movie from its anchor, and with --to N, the full movie again from transfer N on (transfer N
           must have the same state in both, which compare shows)
  compare  compare two traces (TASSNAP_TRACE) frame by frame, aligned at the anchor: prints the first
           frames where fields differ

Examples:
  # 1. record the full movie once (snapshots and trace):
  #    TASSNAP_RECORD=full TASSNAP_TRACE=full.trace (paths relative to <game>/tassnap)
  tassnap.py list full
  tassnap.py make movie.ltm full/0012-f5123-m87-m92.snap.gz test.ltm --config <game>/tassnap
  # 2. play test.ltm (it presses Scroll Lock while booting, so the mod loads the snapshot of "load")
  tassnap.py compare full.trace test.trace
  # 3. edit test.ltm in libTAS, then put its inputs back (here up to transfer 14):
  tassnap.py splice movie.ltm test.ltm out.ltm --full full --test test --test-trace test.trace --to 14
"""
import argparse
import glob
import gzip
import io
import json
import os
import re
import sys
import tarfile

# movie frame = mod frame + FRAME_OFFSET
FRAME_OFFSET = 0
EMPTY = '|M0:0:A:.....:0|'
# while the game boots, a test movie presses Scroll Lock on even frames: the mod then loads the snapshot
# of "load" in tassnap/config.json (it is loaded in frame 19, after the first frame's key events, so a
# key held from the start would not reach it)
MARKER = '|Kff14|M0:0:A:.....:0|'
# frame in which a test run creates the map scene of the snapshot (measured with OMORI 1.0.8, the TAS
# Display and this mod enabled; the "## load" line of a test run's trace has it)
ANCHOR = 21


# ---------------------------------------------------------------------------------------------------
# Movies
# ---------------------------------------------------------------------------------------------------

def read_movie(path):
    """{name: bytes} of the .ltm and its input lines (line f is frame f)"""
    files = {}
    with tarfile.open(path, 'r:gz') as tar:
        for member in tar.getmembers():
            if member.isfile():
                files[member.name] = tar.extractfile(member).read()
    lines = files['inputs'].decode().split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    return files, lines


def write_movie(path, files, lines, rerecords=None):
    """Writes the .ltm with the input lines `lines` and the frame count and length in config.ini"""
    files = dict(files)
    files['inputs'] = ('\n'.join(lines) + '\n').encode()
    config = files['config.ini'].decode()
    n = len(lines)
    num, den = 60, 1
    m = re.search(r'^framerate_num=(\d+)', config, re.M)
    if m:
        num = int(m.group(1))
    m = re.search(r'^framerate_den=(\d+)', config, re.M)
    if m:
        den = int(m.group(1))
    nsec = n * den * 1000000000 // num
    for key, value in (('frame_count', n), ('savestate_frame_count', n),
                       ('length_sec', nsec // 1000000000), ('length_nsec', nsec % 1000000000)):
        config = re.sub(r'^%s=.*$' % key, '%s=%d' % (key, value), config, flags=re.M)
    files['config.ini'] = config.encode()
    order = ['inputs', 'config.ini', 'editor.ini', 'annotations.txt']
    names = [x for x in order if x in files] + sorted(x for x in files if x not in order)
    with tarfile.open(path, 'w:gz') as tar:
        for name in names:
            info = tarfile.TarInfo(name)
            info.size = len(files[name])
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(files[name]))


# ---------------------------------------------------------------------------------------------------
# Snapshots and traces
# ---------------------------------------------------------------------------------------------------

def read_markers(files):
    """{frame: text} of the input editor markers (editor.ini, [markers])"""
    text = files.get('editor.ini', b'').decode()
    m = re.search(r'^\[markers\]\n(.*?)(?=^\[|\Z)', text, re.M | re.S)
    if not m:
        return {}
    values = {}
    for line in m.group(1).splitlines():
        k = re.match(r'^(\d+)\\(frame|text)=(.*)$', line)
        if k:
            v = k.group(3)
            if v.startswith('"') and v.endswith('"'):
                v = v[1:-1].replace('\\"', '"').replace('\\\\', '\\')
            values.setdefault(int(k.group(1)), {})[k.group(2)] = v
    return {int(v['frame']): v.get('text', '') for v in values.values() if 'frame' in v}


def write_markers(files, markers):
    """Puts the markers {frame: text} into editor.ini (replacing its [markers] section)"""
    files = dict(files)
    text = files.get('editor.ini', b'').decode()
    lines = ['[markers]']
    for i, frame in enumerate(sorted(markers), 1):
        t = markers[frame]
        if re.search(r'[,;=#"\\]|^\s|\s$', t):
            t = '"' + t.replace('\\', '\\\\').replace('"', '\\"') + '"'
        lines += ['%d\\frame=%d' % (i, frame), '%d\\text=%s' % (i, t)]
    lines.append('size=%d' % len(markers))
    section = '\n'.join(lines) + '\n'
    if re.search(r'^\[markers\]$', text, re.M):
        text = re.sub(r'^\[markers\]\n.*?(?=^\[|\Z)', lambda m: section + ('\n' if m.end() < len(text) else ''),
                      text, count=1, flags=re.M | re.S)
    else:
        text = text.rstrip('\n') + ('\n\n' if text.strip() else '') + section
    files['editor.ini'] = text.encode()
    return files


def read_snapshot(path):
    with gzip.open(path, 'rt') as f:
        return json.load(f)


def read_index(folder):
    """{seq: {'frame', 'from', 'to', 'rng', 'file'}} of a recording folder"""
    index = {}
    with open(os.path.join(folder, 'index.tsv')) as f:
        next(f)
        for line in f:
            seq, frame, a, b, rng, name = line.rstrip('\n').split('\t')
            index[int(seq)] = {'frame': int(frame), 'from': int(a), 'to': int(b), 'rng': int(rng),
                               'file': os.path.join(folder, name)}
    return index


def find_snapshot(folder, seq):
    return read_index(folder)[seq]


def read_trace(path):
    """{frame: {field: value}} and the anchor (test frame, full frame, seq) of a load, or None"""
    frames, load = {}, None
    for line in open(path, errors='replace'):
        if line.startswith('## load '):
            m = re.search(r'seq (\d+) frame (\d+) \(recorded at (\d+)\)', line)
            if m:
                load = (int(m.group(2)), int(m.group(3)), int(m.group(1)))
            continue
        if not line.startswith('f='):
            continue
        fields = dict(part.split('=', 1) for part in line.split() if '=' in part)
        frames[int(fields.pop('f'))] = fields
    return frames, load


def loaded_anchor(test_trace):
    """(test frame, full frame) of the load in a test run's trace (mod frames)"""
    _, load = read_trace(test_trace)
    if not load:
        sys.exit('%s: no "## load" line (was the run started with TASSNAP_LOAD?)' % test_trace)
    return load


# ---------------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------------

def cmd_list(args):
    index = read_index(args.folder)
    print('seq  movie frame  map > map    rng  file')
    for seq in sorted(index):
        s = index[seq]
        print('%4d  %10d  %4d > %-4d %6d  %s' % (seq, s['frame'] + args.offset, s['from'], s['to'], s['rng'],
                                                 os.path.basename(s['file'])))


def cmd_make(args):
    snap = read_snapshot(args.snapshot)
    files, lines = read_movie(args.full)
    start = snap['frame'] + args.offset
    anchor = args.anchor + args.offset
    out = [MARKER if f % 2 == 0 else EMPTY for f in range(anchor)] + lines[start:]
    if args.length is not None:
        out = out[:anchor + args.length]
    # the input editor markers of the full movie from the start frame on, at their frames in the test movie
    markers = {m - start + anchor: t for m, t in read_markers(files).items() if start <= m < start + len(out) - anchor}
    files = write_markers(files, markers)
    write_movie(args.out, files, out)
    if args.config:
        path = os.path.join(args.config, 'config.json')
        try:
            config = json.load(open(path))
        except FileNotFoundError:
            config = {}
        config['load'] = os.path.relpath(os.path.abspath(args.snapshot), os.path.abspath(args.config))
        with open(path, 'w') as f:
            json.dump(config, f, indent=2)
            f.write('\n')
        print('%s: "load": "%s"' % (path, config['load']))
    print('%s: frames 0-%d Scroll Lock on even frames (the game boots and loads the state), from frame %d the inputs of %s from '
          'frame %d (transfer %d, map %d > %d); %d frames' % (args.out, anchor - 1, anchor, args.full, start,
                                                            snap['seq'], snap['fromMap'], snap['toMap'], len(out)))


def cmd_splice(args):
    files, full = read_movie(args.full)
    test_files, test = read_movie(args.test)
    full_markers, test_markers = read_markers(files), read_markers(test_files)
    g, f, seq = loaded_anchor(args.test_trace)
    full_index = read_index(args.full_folder)
    if full_index.get(seq, {}).get('frame') != f:
        sys.exit('the test run loaded transfer %d of frame %d, the full recording has it at frame %s: '
                 'not the same recording' % (seq, f, full_index.get(seq, {}).get('frame')))
    F, G = f + args.offset, g + args.offset
    if args.to:
        test_index = read_index(args.test_folder)
        if args.to not in test_index or args.to not in full_index:
            sys.exit('transfer %d is not in both recordings' % args.to)
        a, b = full_index[args.to], test_index[args.to]
        if (a['from'], a['to']) != (b['from'], b['to']):
            sys.exit('transfer %d goes map %d > %d in the full movie, %d > %d in the test movie'
                     % (args.to, a['from'], a['to'], b['from'], b['to']))
        if a['rng'] != b['rng']:
            print('warning: at transfer %d the RNG is at %d in the test movie, %d in the full movie: the '
                  'rest of the full movie may play differently' % (args.to, b['rng'], a['rng']))
        F2, G2 = a['frame'] + args.offset, b['frame'] + args.offset
        out = full[:F] + test[G:G2] + full[F2:]
        markers = {m: t for m, t in full_markers.items() if m < F}
        markers.update({m - G + F: t for m, t in test_markers.items() if G <= m < G2})
        markers.update({m - F2 + F + G2 - G: t for m, t in full_markers.items() if m >= F2})
        print('%s: full movie 0-%d, test movie %d-%d (as %d-%d), full movie from %d (as %d); %+d frames'
              % (args.out, F - 1, G, G2 - 1, F, F + G2 - G - 1, F2, F + G2 - G, (G2 - G) - (F2 - F)))
    elif args.rest:
        n = len(test) - G
        out = full[:F] + test[G:] + full[F + n:]
        markers = {m: t for m, t in full_markers.items() if m < F or m >= F + n}
        markers.update({m - G + F: t for m, t in test_markers.items() if m >= G})
        print('%s: full movie 0-%d, test movie %d-%d (as %d-%d), full movie from %d (same frames)'
              % (args.out, F - 1, G, len(test) - 1, F, F + n - 1, F + n))
    else:
        out = full[:F] + test[G:]
        markers = {m: t for m, t in full_markers.items() if m < F}
        markers.update({m - G + F: t for m, t in test_markers.items() if m >= G})
        print('%s: full movie 0-%d, test movie from %d (as %d on)' % (args.out, F - 1, G, F))
    write_movie(args.out, write_markers(files, markers), out)


def cmd_compare(args):
    a, _ = read_trace(args.full_trace)
    b, load = read_trace(args.test_trace)
    if args.test_anchor is not None:
        g, f = args.test_anchor, args.full_anchor
    elif load:
        g, f = load[0], load[1]
    else:
        g = f = 0
    fields = args.fields.split(',') if args.fields else None
    shown = 0
    first = {}
    compared = 0
    # the last frame of a run is the one in which libTAS quit (its inputs are not applied): left out
    last_a, last_b = max(a, default=0), max(b, default=0)
    for tf in sorted(b):
        if tf < g or tf == last_b:
            continue
        ff = f + tf - g
        if ff not in a or ff == last_a:
            continue
        compared += 1
        x, y = a[ff], b[tf]
        keys = fields or sorted(set(x) | set(y))
        diff = [k for k in keys if x.get(k) != y.get(k) and k not in args.ignore.split(',')]
        for k in diff:
            first.setdefault(k, (ff, tf))
        if diff and shown < args.show:
            shown += 1
            print('full %d / test %d (movie %d / %d):' % (ff, tf, ff + args.offset, tf + args.offset))
            for k in diff:
                print('  %-7s %s | %s' % (k, x.get(k), y.get(k)))
    print('compared %d frames from the anchor (full %d = test %d)' % (compared, f, g))
    if not first:
        print('no differences')
    for k, (ff, tf) in sorted(first.items(), key=lambda kv: kv[1]):
        print('  %-7s first differs at full %d / test %d (movie %d)' % (k, ff, tf, ff + args.offset))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--offset', type=int, default=FRAME_OFFSET,
                   help='movie frame minus the mod\'s frame (default %(default)s)')
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('list')
    s.add_argument('folder')
    s = sub.add_parser('make')
    s.add_argument('full')
    s.add_argument('snapshot')
    s.add_argument('out')
    s.add_argument('--anchor', type=int, default=ANCHOR,
                   help='frame where a test run creates the map scene (default %(default)s; see "## load" in '
                        'its trace)')
    s.add_argument('--config', metavar='TASSNAP_FOLDER',
                   help='write "load" into config.json of this folder (<game folder>/tassnap)')
    s.add_argument('--length', type=int, help='frames after the anchor to keep (default: to the end)')
    s = sub.add_parser('splice')
    s.add_argument('full')
    s.add_argument('test')
    s.add_argument('out')
    s.add_argument('--full', dest='full_folder', required=True, help='recording folder of the full movie')
    s.add_argument('--test', dest='test_folder', help='recording folder of the test movie (for --to)')
    s.add_argument('--test-trace', required=True, help='trace of a run of the test movie (for its anchor)')
    s.add_argument('--to', type=int, help='go back to the full movie at this transfer')
    s.add_argument('--rest', action='store_true',
                   help='after the test movie\'s last frame, the full movie from the same frame on (for edits '
                        'that do not change when things happen after it)')
    s = sub.add_parser('compare')
    s.add_argument('full_trace')
    s.add_argument('test_trace')
    s.add_argument('--full-anchor', type=int)
    s.add_argument('--test-anchor', type=int)
    s.add_argument('--fields', help='only these fields (comma-separated)')
    s.add_argument('--ignore', default='', help='fields not to compare')
    s.add_argument('--show', type=int, default=5, help='frames with differences to print')
    args = p.parse_args()
    {'list': cmd_list, 'make': cmd_make, 'splice': cmd_splice, 'compare': cmd_compare}[args.cmd](args)


if __name__ == '__main__':
    main()
