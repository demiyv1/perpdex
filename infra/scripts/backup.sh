#!/bin/sh
set -eu
umask 077

backup_dir="${CARRYSCOPE_BACKUP_DIR:-/opt/carryscope/backups}"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
output="$backup_dir/carryscope-$timestamp.dump"
mkdir -p "$backup_dir"

docker compose exec -T \
  -e PGPASSWORD="$CARRYSCOPE_BACKUP_PASSWORD" \
  postgres pg_dump --format=custom --compress=9 --no-owner \
  --dbname="$POSTGRES_DB" --username=carryscope_backup > "$output"
sha256sum "$output" > "$output.sha256"

if [ -z "${BACKUP_BUCKET:-}" ] || [ -z "${BACKUP_ENDPOINT:-}" ]; then
  echo "backup created locally; off-site upload NOT_TESTED because BACKUP_BUCKET/BACKUP_ENDPOINT are unset" >&2
  exit 0
fi

aws --endpoint-url "$BACKUP_ENDPOINT" s3 cp "$output" "s3://$BACKUP_BUCKET/$(basename "$output")" --sse AES256
aws --endpoint-url "$BACKUP_ENDPOINT" s3 cp "$output.sha256" "s3://$BACKUP_BUCKET/$(basename "$output.sha256")" --sse AES256
