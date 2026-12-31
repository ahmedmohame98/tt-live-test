#!/usr/bin/env bash
# Clean re-open: end the current room, wipe local state, start from the first story.
set -u
cd "$(dirname "$0")"
SECS="${1:-19800}"
echo "[reopen] ending current room if any"
python3 endroom.py || true
rm -f logs/current_room logs/clips.log logs/supervisor.log
rm -rf state
mkdir -p logs state
echo "[reopen] starting fresh chain for ${SECS}s"
exec bash run.sh "$SECS"
