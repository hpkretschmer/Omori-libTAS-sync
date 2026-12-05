#!/bin/bash
# Usage: runvariants.sh PLAN OUTDIR
#
# Plays a libTAS movie with variants.lua: saves states and replays variants of the movie with some frames of
# z/x cleared (see variants.lua for the plan format, variants.py for writing plans and reading the results).
# Each session writes OUTDIR/sessionN.rng (the RNG tracer's log with frame markers); OUTDIR/progress keeps
# the variants done, so that a session that hangs (nothing written for STALL seconds) is restarted where it
# stopped.
#
# Environment:
#   MOVIE      the movie (.ltm), required
#   NW         the NW.js binary (nw), required
#   GAME       the game folder, required (its TAS Display mod must be enabled: it writes the RNG tracer's
#              log to RNG_TRACE_LOG, which this script sets)
#   GAME_ARGS  NW.js's arguments after the game folder (default: OMORI's Steam key)
#   LIBTAS     libTAS (default: libTAS from PATH; savestates need its file capability, as installed)
#   LIBTAS_SO  libtas.so (default: libTAS's own)
#   NESTED     an X display for a nested X server, e.g. :5 (Xephyr), so that the game does not take the
#              screen; default: the current display
#   MARKFROM   first frame with a marker (default 100)
#   KEYS       hex keysyms that variants clear (default "78 7a": x and z)
#   STALL      seconds without progress before a session is restarted (default 90)
#   ATTEMPTS   sessions at most (default 6)
# libTAS uses its settings for the game (File > Executable Options), like when started by hand.
set -u
DIR=$(cd "$(dirname "$0")" && pwd)
[ $# -eq 2 ] || { sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 1; }
: "${MOVIE:?set MOVIE}" "${NW:?set NW}" "${GAME:?set GAME}"
PLAN=$(realpath "$1"); OUT=$(realpath -m "$2")
mkdir -p "$OUT"
tar xzf "$MOVIE" -O inputs > "$OUT/inputs" || { echo "cannot read the inputs of $MOVIE"; exit 1; }
GAME_ARGS=${GAME_ARGS:---6bdb2e585882fbd48826ef9cffd4c511}
SO_ARG=()
[ -n "${LIBTAS_SO:-}" ] && SO_ARG=(--libtas-so-path="$LIBTAS_SO")

for attempt in $(seq 1 "${ATTEMPTS:-6}"); do
  grep -q '^done$' "$OUT/progress" 2>/dev/null && break
  echo "attempt $attempt" >> "$OUT/progress"
  LOG=$OUT/session$attempt.rng
  : > "$LOG"
  XP=
  DISP=${DISPLAY:-}
  if [ -n "${NESTED:-}" ]; then
    Xephyr "$NESTED" -screen 1280x720 -ac > "$OUT/xephyr.log" 2>&1 &
    XP=$!
    sleep 2
    DISP=$NESTED
  fi
  DISPLAY=$DISP RNG_TRACE_LOG=$LOG PLAN=$PLAN PROGRESS=$OUT/progress INPUTS=$OUT/inputs \
    MARKFROM=${MARKFROM:-100} KEYS=${KEYS:-78 7a} \
    "${LIBTAS:-libTAS}" -n -r "$MOVIE" "${SO_ARG[@]}" -l "$DIR/variants.lua" "$NW" "$GAME $GAME_ARGS" \
    > "$OUT/session$attempt.log" 2>&1 &
  LT=$!
  last=""; t=$(date +%s)
  while kill -0 $LT 2>/dev/null; do
    sleep 5
    cur=$(stat -c %s "$LOG" 2>/dev/null)
    if [ "$cur" != "$last" ]; then last=$cur; t=$(date +%s); fi
    if [ $(( $(date +%s) - t )) -gt "${STALL:-90}" ]; then
      echo "stalled (attempt $attempt)" >> "$OUT/progress"
      # the game and its processes are libTAS's children
      pkill -KILL -P $LT 2>/dev/null
      kill -KILL $LT 2>/dev/null
      break
    fi
  done
  wait $LT 2>/dev/null
  pkill -KILL -P $LT 2>/dev/null
  [ -n "$XP" ] && { kill $XP 2>/dev/null; wait $XP 2>/dev/null; }
done
grep -q '^done$' "$OUT/progress" && echo "done: $OUT" || echo "not finished, see $OUT/progress"
