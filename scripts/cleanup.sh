#!/bin/bash
# Cleanup old audio files (>7 days) from the app container
DAYS=${AUDIO_RETENTION_DAYS:-7}
LOG="/var/log/parsgoo-cleanup.log"
cd /opt/parsgoo || exit 1

BEFORE_COUNT=$(docker compose exec -T app sh -c 'ls /app/audio/*.mp3 2>/dev/null | wc -l')
BEFORE_SIZE=$(docker compose exec -T app sh -c 'du -sm /app/audio 2>/dev/null | cut -f1')

DELETED_MP3=$(docker compose exec -T app sh -c "find /app/audio -name '*.mp3' -type f -mtime +${DAYS} -delete -print 2>/dev/null | wc -l")
DELETED_PART=$(docker compose exec -T app sh -c "find /app/audio -name '*.part*.wav' -type f -mtime +1 -delete -print 2>/dev/null | wc -l")

AFTER_COUNT=$(docker compose exec -T app sh -c 'ls /app/audio/*.mp3 2>/dev/null | wc -l')
AFTER_SIZE=$(docker compose exec -T app sh -c 'du -sm /app/audio 2>/dev/null | cut -f1')

echo "$(date '+%Y-%m-%d %H:%M:%S') - cleanup: ${DELETED_MP3} mp3 + ${DELETED_PART} part | before=${BEFORE_COUNT} (${BEFORE_SIZE}MB), after=${AFTER_COUNT} (${AFTER_SIZE}MB)" >> "$LOG"
