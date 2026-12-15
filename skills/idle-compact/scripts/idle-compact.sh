#!/usr/bin/env bash
# Request Arc compaction after DELAY_SECONDS unless the session transcript changed in that time.
# Usage: idle-compact.sh DELAY_SECONDS TRANSCRIPT_PATH WINDOW_ID REQUEST_ID
set -u
if [ "$#" -ne 4 ]; then
  echo "usage: idle-compact.sh DELAY_SECONDS TRANSCRIPT_PATH WINDOW_ID REQUEST_ID" >&2
  exit 2
fi
delay=$1 transcript=$2 window=$3 request=$4
if [ "$delay" -lt 600 ] || [ ! -f "$transcript" ]; then
  echo "idle-compact: delay must be at least 600 seconds and the transcript must exist" >&2
  exit 2
fi
sleep "$delay"
idle=$(( $(date +%s) - $(stat -c %Y "$transcript") ))
if [ "$idle" -lt $(( delay - 300 )) ]; then
  printf '{"state":"skipped","reason":"session active %s seconds ago"}\n' "$idle"
  exit 0
fi
exec arc compact request --self --after-turn --request-id "$request" --window "$window" --json
