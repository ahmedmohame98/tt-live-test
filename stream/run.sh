#!/bin/bash
# Supervisor for one GitHub Actions job: fresh room per restart, hard deadline, room closed on exit.
set -u
cd "$(dirname "$0")"
LOG=./logs/supervisor.log
mkdir -p logs
MAX=${1:-19800}
DEADLINE=$(( $(date +%s) + MAX ))
last_ok=$(date +%s)
ROOM_ID=""
echo "$(date -Is) JOB START max=${MAX}s host=$(hostname)" >> $LOG
echo "$ROOM_ID" > logs/current_room
python3 ./heartbeat.py >> $LOG 2>&1 &
SECS=$MAX python3 ./nextrun.py >> $LOG 2>&1 &
while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  eval "$(python3 ./newroom.py 2>>$LOG)"
  if [ -z "$ROOM_ID" ]; then
    echo "$(date -Is) NEWROOM FAILED, retry in 3s" >> $LOG
    sleep 3
    continue
  fi
  start=$(date +%s)
  down=$(( start - last_ok ))
  echo "$ROOM_ID" > logs/current_room
  echo "$(date -Is) room=$ROOM_ID start (downtime_before=${down}s)" >> $LOG
  remain=$(( DEADLINE - start ))
  [ "$remain" -lt 20 ] && remain=20
  python3 ./live_run.py --rtmp "$RTMP" --key "$KEY" --room-id "$ROOM_ID" --seconds "$remain" --game "${GAME:-}" >> $LOG 2>&1
  rc=$?
  last_ok=$(date +%s)
  echo "$(date -Is) runner exited rc=$rc after $(( last_ok - start ))s" >> $LOG
  python3 ./endroom.py "$ROOM_ID" >> $LOG 2>&1
  ROOM_ID=""
  sleep 2
done
echo "$(date -Is) JOB END" >> $LOG
