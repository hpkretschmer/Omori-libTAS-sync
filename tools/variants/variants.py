#!/usr/bin/env python3
"""Plans and results of runvariants.sh (savestate variants of a libTAS movie).

Commands:
  sweep   write a plan that clears 1..N consecutive frames of the z/x mash starting at each frame of a
          range (e.g. to find which presses of a textbox can be delayed and what that changes)
  report  for each variant: the frames that the next textbox (or the battle) after a frame starts later
          than in the base variant, and the RNG tracer's total there and some frames later, compared
          with the base variant

Examples:
  variants.py sweep --save 28652 --end 28760 --from 28654 --to 28661 --max 12 > box.plan
  MOVIE=movie.ltm NW=/path/nw GAME=/path/omori runvariants.sh box.plan out
  variants.py report out --start 28655

The base variant (no frames cleared) has to be the last of each save in a plan: after a variant, the
next save in the plan continues from where the variant ended. sweep writes it last.
"""
import argparse
import glob
import re
import sys

UPDATE = re.compile(r'^update (\d+) (\w+) map (\d+) \| RNG \+(\d+)\s+total (\d+)')
PART = re.compile(r'^(\d+)(?: \[[^\]]*\])? (.*)$')
TEXT = re.compile(r'text ev ([\d,]+) Game_System\.getMessageSound')


def segments(path):
    """The variants in a session's log: [(ID or None before the first, {frame: info})], info: 'total'
    (the tracer's total at the end of the frame), 'texts' (refs of message sounds: textbox starts),
    'battle' (a frame of Scene_Battle). The lines of a frame come before its "@@ FRAME" marker."""
    segs = []
    cur_id, frames = None, {}
    pending = []
    total = None
    active = True
    for line in open(path, errors='replace'):
        line = line.rstrip('\n')
        if line.startswith('@@ '):
            word = line[3:]
            if word.startswith('begin '):
                segs.append((cur_id, frames))
                cur_id, frames, pending, active = word[6:], {}, [], True
            elif word.startswith('end '):
                active = False
            elif active:
                info = {'total': total, 'texts': [], 'battle': False}
                for u in pending:
                    m = UPDATE.match(u)
                    info['total'] = total = int(m.group(5))
                    info['battle'] |= m.group(2) == 'Scene_Battle'
                    for part in u.split(' | ')[1:]:
                        pm = PART.match(part)
                        t = TEXT.search(pm.group(2)) if pm else None
                        if t:
                            info['texts'].append(t.group(1))
                frames[int(word)] = info
                pending = []
        elif active and UPDATE.match(line):
            pending.append(line)
    segs.append((cur_id, frames))
    return segs


def load(outdir):
    variants = {}
    for path in sorted(glob.glob(outdir + '/session*.rng')):
        for vid, frames in segments(path):
            if vid:
                variants[vid] = frames
    return variants


def total_at(frames, F):
    fs = [f for f in frames if f <= F]
    return frames[max(fs)]['total'] if fs else None


def next_marker(frames, start):
    """(frame, total before it) of the first textbox after the one starting at `start`, or the battle"""
    own = None
    for f in sorted(frames):
        if f < start - 1:
            continue
        if frames[f]['battle']:
            return f, total_at(frames, f - 1)
        for ref in frames[f]['texts']:
            if own is None:
                own = ref
            elif ref != own:
                return f, total_at(frames, f - 1)
    return None, None


def report(args):
    variants = load(args.outdir)
    if args.base not in variants:
        sys.exit('no variant %s in %s' % (args.base, args.outdir))
    base = variants[args.base]
    bF, bT = next_marker(base, args.start)
    bA = total_at(base, args.start + args.after)
    print('%s: next textbox or battle at frame %s, total %s before it; total %s at frame %d'
          % (args.base, bF, bT, bA, args.start + args.after))
    print('%-16s %6s %8s %8s' % ('variant', 'lost', 'rng', 'rng+%d' % args.after))
    for vid, frames in variants.items():
        if vid == args.base:
            continue
        F, T = next_marker(frames, args.start)
        A = total_at(frames, args.start + args.after)
        print('%-16s %6s %8s %8s' % (vid, '-' if F is None or bF is None else F - bF,
                                     '-' if T is None or bT is None else T - bT,
                                     '-' if A is None or bA is None else A - bA))


def sweep(args):
    print('save %d' % args.save)
    for s in range(args.first, args.last + 1):
        for k in range(1, args.max + 1):
            print('variant s%dk%d %d %s' % (s, k, args.end, ' '.join(str(f) for f in range(s, s + k))))
    print('variant base %d' % args.end)
    print('quit')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('sweep', help='plan: clear 1..MAX frames from each frame FROM..TO')
    p.add_argument('--save', type=int, required=True, help='frame of the savestate (before FROM)')
    p.add_argument('--end', type=int, required=True, help='frame where each variant ends')
    p.add_argument('--from', dest='first', type=int, required=True)
    p.add_argument('--to', dest='last', type=int, required=True)
    p.add_argument('--max', type=int, default=4, help='most consecutive frames cleared (default 4)')
    p = sub.add_parser('report', help='compare the variants of a run with its base variant')
    p.add_argument('outdir')
    p.add_argument('--start', type=int, required=True, help='frame where the textbox starts')
    p.add_argument('--after', type=int, default=20, help='also compare the totals this many frames after START')
    p.add_argument('--base', default='base', help='ID of the variant without changes (default base)')
    args = parser.parse_args()
    if args.command == 'sweep':
        if args.save >= args.first:
            sys.exit('--save has to be before --from')
        sweep(args)
    else:
        report(args)


if __name__ == '__main__':
    main()
