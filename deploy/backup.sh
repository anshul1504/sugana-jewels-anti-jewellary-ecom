#!/usr/bin/env bash
# Daily backup of the database and the uploaded photos. Installed by cron (see deploy/cron-sugana). Keeps 14 days.
set -euo pipefail
DEST=/var/backups/sugana
STAMP=$(date +%Y-%m-%d)
mkdir -p "$DEST"
sudo -u postgres pg_dump sugana | gzip > "$DEST/db-$STAMP.sql.gz"
tar -czf "$DEST/media-$STAMP.tar.gz" -C /srv/sugana media
find "$DEST" -type f -mtime +14 -delete
echo "backup $STAMP done: $(du -sh "$DEST" | cut -f1)"
