#!/bin/bash
# Daily backup: PostgreSQL + audio files
set -e
BACKUP_DIR="/opt/parsgoo/backups"
RETENTION_DAYS=${BACKUP_RETENTION_DAYS:-7}
DATE=$(date '+%Y%m%d-%H%M%S')
LOG="/var/log/parsgoo-backup.log"

mkdir -p "$BACKUP_DIR"
cd /opt/parsgoo || exit 1

echo "$(date '+%Y-%m-%d %H:%M:%S') - backup start ($DATE)" >> "$LOG"

# 1. PostgreSQL dump
if docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' 2>/dev/null | gzip > "$BACKUP_DIR/db-$DATE.sql.gz"; then
    DB_SIZE=$(du -h "$BACKUP_DIR/db-$DATE.sql.gz" | cut -f1)
    echo "$(date '+%Y-%m-%d %H:%M:%S') - db backup OK ($DB_SIZE)" >> "$LOG"
else
    echo "$(date '+%Y-%m-%d %H:%M:%S') - db backup FAILED" >> "$LOG"
    rm -f "$BACKUP_DIR/db-$DATE.sql.gz"
fi

# 2. Audio files (from Docker volume)
AUDIO_VOLUME=$(docker volume ls -q | grep -i 'audio_data' | head -1)
if [ -n "$AUDIO_VOLUME" ]; then
    AUDIO_PATH=$(docker volume inspect "$AUDIO_VOLUME" -f '{{.Mountpoint}}' 2>/dev/null)
    if [ -d "$AUDIO_PATH" ]; then
        if tar czf "$BACKUP_DIR/audio-$DATE.tar.gz" -C "$AUDIO_PATH" . 2>/dev/null; then
            AUDIO_SIZE=$(du -h "$BACKUP_DIR/audio-$DATE.tar.gz" | cut -f1)
            echo "$(date '+%Y-%m-%d %H:%M:%S') - audio backup OK ($AUDIO_SIZE)" >> "$LOG"
        else
            echo "$(date '+%Y-%m-%d %H:%M:%S') - audio backup FAILED" >> "$LOG"
            rm -f "$BACKUP_DIR/audio-$DATE.tar.gz"
        fi
    else
        echo "$(date '+%Y-%m-%d %H:%M:%S') - audio path not found: $AUDIO_PATH" >> "$LOG"
    fi
else
    echo "$(date '+%Y-%m-%d %H:%M:%S') - audio volume not found" >> "$LOG"
fi

# 3. Retention
find "$BACKUP_DIR" -name "db-*.sql.gz" -mtime +$RETENTION_DAYS -delete 2>/dev/null
find "$BACKUP_DIR" -name "audio-*.tar.gz" -mtime +$RETENTION_DAYS -delete 2>/dev/null

TOTAL=$(ls -1 "$BACKUP_DIR" 2>/dev/null | wc -l)
SIZE=$(du -sh "$BACKUP_DIR" 2>/dev/null | cut -f1)
echo "$(date '+%Y-%m-%d %H:%M:%S') - backup done | total: $TOTAL files, $SIZE" >> "$LOG"
