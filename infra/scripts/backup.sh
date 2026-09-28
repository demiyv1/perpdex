#!/bin/sh
set -eu
umask 077

backup_dir="${CARRYSCOPE_BACKUP_DIR:-/opt/carryscope/backups}"
retention_count="${CARRYSCOPE_BACKUP_RETENTION_COUNT:-3}"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
output="$backup_dir/carryscope-$timestamp.dump"
mkdir -p "$backup_dir"

cleanup_incomplete() {
  if [ -f "$output" ] && [ ! -f "$output.sha256" ]; then
    rm -f -- "$output"
  fi
}
trap cleanup_incomplete EXIT
trap 'cleanup_incomplete; exit 1' HUP INT TERM

case "$retention_count" in
  ''|*[!0-9]*)
    echo "CARRYSCOPE_BACKUP_RETENTION_COUNT must be an integer of at least 2" >&2
    exit 64
    ;;
esac
if [ "$retention_count" -lt 2 ]; then
  echo "CARRYSCOPE_BACKUP_RETENTION_COUNT must be an integer of at least 2" >&2
  exit 64
fi

# Pass the backup credential over stdin instead of Docker Compose's command
# line. This keeps the password out of host process listings while preserving
# pg_dump's non-interactive authentication.
printf '%s\n' "$CARRYSCOPE_BACKUP_PASSWORD" \
  | docker compose exec -T postgres sh -c '
      IFS= read -r backup_password
      export PGPASSWORD="$backup_password"
      exec pg_dump --format=custom --compress=9 --no-owner \
        --dbname="$POSTGRES_DB" --username=carryscope_backup
    ' > "$output"
sha256sum "$output" > "$output.sha256"

if [ -z "${BACKUP_BUCKET:-}" ] || [ -z "${BACKUP_ENDPOINT:-}" ]; then
  echo "backup created locally; off-site upload NOT_TESTED because BACKUP_BUCKET/BACKUP_ENDPOINT are unset" >&2
else
  aws --endpoint-url "$BACKUP_ENDPOINT" s3 cp "$output" "s3://$BACKUP_BUCKET/$(basename "$output")" --sse AES256
  aws --endpoint-url "$BACKUP_ENDPOINT" s3 cp "$output.sha256" "s3://$BACKUP_BUCKET/$(basename "$output.sha256")" --sse AES256
fi

# Rotate only ordinary scheduled/deployment backups after the new checksum (and,
# when configured, the off-site upload) succeeds. Named recovery points such as
# pre-*.dump are deliberately outside this pattern and are never removed here.
completed=0
find "$backup_dir" -maxdepth 1 -type f -name 'carryscope-*.dump' -printf '%T@ %p\n' \
  | sort -nr \
  | cut -d' ' -f2- \
  | while IFS= read -r candidate; do
      [ -f "$candidate.sha256" ] || continue
      completed=$((completed + 1))
      if [ "$completed" -gt "$retention_count" ]; then
        rm -f -- "$candidate" "$candidate.sha256"
      fi
    done
