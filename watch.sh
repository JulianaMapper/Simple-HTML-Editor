#!/bin/bash
# HTML Review Loop watcher. Exits (waking Claude) when either:
#  - review.done appears (Done reviewing clicked), or
#  - comments.json has new content and has been quiet for QUIET seconds
# Usage: watch.sh <dir> [quiet-seconds]
DIR="$1"
QUIET="${2:-10}"
last=0
stable=0
while :; do
  if [ -f "$DIR/review.done" ]; then echo "done"; exit 0; fi
  size=$(stat -f%z "$DIR/comments.json" 2>/dev/null || echo 0)
  if [ "$size" -gt 0 ]; then
    if [ "$size" -eq "$last" ]; then
      stable=$((stable + 2))
      if [ "$stable" -ge "$QUIET" ]; then echo "comments"; exit 0; fi
    else
      stable=0
      last=$size
    fi
  fi
  sleep 2
done
