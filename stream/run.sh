#!/bin/bash
# Supervisor for one GitHub Actions job: a room per run, hard deadline, room closed on exit.
# If the streamer itself crashes mid-job we try to resume the SAME room with the same key,
# because a new room means starting the audience from zero again.
set -u
cd "$(dirname "$0")"
LOG=./logs/supervisor.log
mkdir -p logs
MAX=${1:-19800}
DEADLINE=$(( $(date +%s) + MAX ))
last_ok=$(date +%s)
ROOM_ID=""
quickfail=0
NEWROOM_TRIES=0
KEYFILE=logs/last_key
echo "$(date -Is) JOB START max=${MAX}s host=$(hostname)" >> $LOG
printf '{"started": %s, "max": %s, "ends_expected": %s}\n' \
  "$(date +%s)" "$MAX" "$(( $(date +%s) + MAX ))" > logs/job_span.json
echo "$ROOM_ID" > logs/current_room
python3 ./heartbeat.py >> $LOG 2>&1 &
SECS=$MAX python3 ./nextrun.py >> $LOG 2>&1 &
while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  resumed=0
  if [ -s "$KEYFILE" ]; then
    IFS='|' read -r RTMP KEY ROOM_ID GAME < "$KEYFILE"
    if [ -n "${RTMP:-}" ] && [ -n "${KEY:-}" ] && [ -n "${ROOM_ID:-}" ]; then
      resumed=1
      echo "$(date -Is) resume room=$ROOM_ID (same key, keep the room)" >> $LOG
    fi
  fi
  if [ "$resumed" = "0" ]; then
    eval "$(python3 ./newroom.py 2>>$LOG)"
    if [ -z "$ROOM_ID" ]; then
      # never hammer stream/start: every call opens a live session on tiktok, and a
      # three second retry loop opened dozens of them a minute
      NEWROOM_TRIES=$(( NEWROOM_TRIES + 1 ))
      backoff=15
      [ "$NEWROOM_TRIES" -ge 2 ] && backoff=30
      [ "$NEWROOM_TRIES" -ge 4 ] && backoff=60
      echo "$(date -Is) NEWROOM FAILED (try $NEWROOM_TRIES), retry in ${backoff}s" >> $LOG
      sleep "$backoff"
      continue
    fi
    NEWROOM_TRIES=0
    printf '%s|%s|%s|%s\n' "$RTMP" "$KEY" "$ROOM_ID" "${GAME:-}" > "$KEYFILE"
  fi
  start=$(date +%s)
  down=$(( start - last_ok ))
  echo "$ROOM_ID" > logs/current_room
  echo "$(date -Is) room=$ROOM_ID start (downtime_before=${down}s resumed=${resumed})" >> $LOG
  remain=$(( DEADLINE - start ))
  [ "$remain" -lt 20 ] && remain=20
  python3 ./live_run.py --rtmp "$RTMP" --key "$KEY" --room-id "$ROOM_ID" --seconds "$remain" --game "${GAME:-}" >> $LOG 2>&1
  rc=$?
  last_ok=$(date +%s)
  dur=$(( last_ok - start ))
  echo "$(date -Is) runner exited rc=$rc after ${dur}s" >> $LOG
  if [ "$rc" -ne 0 ] && [ "$dur" -lt 60 ]; then
    quickfail=$(( quickfail + 1 ))
  else
    quickfail=0
  fi
  if [ "$rc" -ne 0 ] && [ "$quickfail" -lt 2 ]; then
    # the streamer died, the room is still up: keep the key and take the same room back
    echo "$(date -Is) streamer crashed, keeping room $ROOM_ID for a retry (quickfail=$quickfail)" >> $LOG
    ROOM_ID=""
    sleep 2
    continue
  fi
  python3 ./endroom.py "$ROOM_ID" >> $LOG 2>&1
  rm -f "$KEYFILE"
  quickfail=0
  ROOM_ID=""
  sleep 2
done
echo "$(date -Is) JOB END" >> $LOG
python3 - <<'SPAN'
import json, time
try:
    d = json.load(open("logs/job_span.json"))
except Exception:
    d = {}
d["ended"] = int(time.time())
json.dump(d, open("logs/job_span.json", "w"))
SPAN
