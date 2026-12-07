#!/usr/bin/env bash
# Nightly database backup (run by temphum-backup.timer, or by hand as root).
# Keeps the newest KEEP dumps in BACKUP_DIR. Data is kept forever, so ALSO copy
# these files off the server (a server loss would otherwise lose everything).
# Restore: sudo -u postgres pg_restore --clean --if-exists -d temphum <file>.dump
set -euo pipefail
umask 077   # the dump holds all the data: owner-only
BACKUP_DIR=${BACKUP_DIR:-/var/backups/temphum}
KEEP=${KEEP:-7}

install -d -m 700 -o postgres -g postgres "$BACKUP_DIR"
file="$BACKUP_DIR/temphum-$(date +%Y-%m-%d_%H%M).dump"
runuser -u postgres -- pg_dump --format=custom --compress=6 --file="$file.part" temphum
mv "$file.part" "$file"
echo "Backup written: $file ($(du -h "$file" | cut -f1))"

# Remove old dumps, keeping the newest $KEEP
ls -1t "$BACKUP_DIR"/temphum-*.dump 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f --
