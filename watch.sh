#!/bin/bash
# HTML Review Loop watcher. Exits (waking Claude) when either:
#  - review.done appears (Done reviewing clicked) -> prints "done": the
#    review is FINISHED, flush everything and stop watching.
#  - comments.json has unflushed content AND the reviewer has gone quiet
#    (no /save, /comment, or /annotation activity) for QUIET seconds ->
#    prints "wave": an INTERIM feedback wave, not the end of the review.
#    Apply the new feedback, then restart this script to keep watching —
#    it does not mean the review is done.
# Activity (including plain text edits, which never touch comments.json)
# is tracked by the server in <dir>/.rv-activity, so a wave only fires once
# the reviewer has actually paused, not merely because comments.json stopped
# growing while they kept typing elsewhere.
# Usage: watch.sh <dir> [quiet-seconds]
DIR="$1"
QUIET="${2:-45}"
while :; do
  if [ -f "$DIR/review.done" ]; then echo "done"; exit 0; fi
  size=$(stat -f%z "$DIR/comments.json" 2>/dev/null || echo 0)
  if [ "$size" -gt 0 ]; then
    act=$(stat -f%m "$DIR/.rv-activity" 2>/dev/null || echo 0)
    now=$(date +%s)
    if [ "$act" -gt 0 ] && [ $((now - act)) -ge "$QUIET" ]; then
      echo "wave"; exit 0
    fi
  fi
  sleep 2
done
