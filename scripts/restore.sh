#!/bin/bash
# Usage: ./restore.sh <backup.sql.gz>
if [ -z "$1" ]; then
    echo "Usage: $0 <backup.sql.gz>"
    echo "Available:"
    ls -lh /opt/parsgoo/backups/db-*.sql.gz 2>/dev/null
    exit 1
fi

if [ ! -f "$1" ]; then
    echo "File not found: $1"
    exit 1
fi

echo "⚠️  WARNING: This will DROP existing data and restore from backup!"
read -p "Type 'yes' to continue: " CONFIRM
if [ "$CONFIRM" != "yes" ]; then
    echo "Aborted"
    exit 0
fi

cd /opt/parsgoo || exit 1
gunzip -c "$1" | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
echo "✅ Restore complete"
