#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

if [[ $(id -u) -ne 0 ]]; then
  echo "run as root on the CarryScope production host" >&2
  exit 77
fi

active_dir=${CARRYSCOPE_ACTIVE_DIR:-/opt/carryscope}
archive_dir=${CARRYSCOPE_OLP_ARCHIVE_DIR:-/opt/carryscope/archives/olp}
lock_file=/run/lock/carryscope-olp-archive.lock
compose=(docker compose -f docker-compose.yml -f infra/compose/docker-compose.prod.yml)

cd "$active_dir"
exec 9>"$lock_file"
flock -n 9 || {
  echo "another OLP archive operation is running" >&2
  exit 75
}

postgres_user=$(awk -F= '/^POSTGRES_USER=/{print substr($0, index($0, "=") + 1); exit}' .env)
postgres_db=$(awk -F= '/^POSTGRES_DB=/{print substr($0, index($0, "=") + 1); exit}' .env)
[[ -n $postgres_user && -n $postgres_db ]] || {
  echo "POSTGRES_USER and POSTGRES_DB are required" >&2
  exit 78
}

mkdir -p "$archive_dir"
archive_owner=$(stat -c '%U' "$active_dir")
archive_group=$(stat -c '%G' "$active_dir")
chown "$archive_owner:$archive_group" "$archive_dir"
chmod 0750 "$archive_dir"

mapfile -t active_timers < <(
  systemctl list-units 'carryscope-olp-*.timer' --type=timer --state=active \
    --no-legend --plain | awk '{print $1}'
)

restore_timers() {
  local unit
  for unit in "${active_timers[@]}"; do
    systemctl start "$unit" || true
  done
}

cleanup_partial() {
  find "$archive_dir" -maxdepth 1 -type f -name '*.partial' -delete
  restore_timers
}
trap cleanup_partial EXIT
trap 'cleanup_partial; exit 1' HUP INT TERM

if ((${#active_timers[@]})); then
  systemctl stop "${active_timers[@]}"
fi
mapfile -t active_jobs < <(
  systemctl list-units 'carryscope-job@olp-*.service' --type=service --state=active \
    --no-legend --plain | awk '{print $1}'
)
if ((${#active_jobs[@]})); then
  systemctl stop "${active_jobs[@]}"
fi

recent_backup_max_age=${CARRYSCOPE_RECENT_BACKUP_MAX_AGE_SECONDS:-7200}
latest_backup=$(
  find /opt/carryscope/backups -maxdepth 1 -type f -name 'carryscope-*.dump' \
    -printf '%T@ %p\n' | sort -nr | awk 'NR == 1 {print $2}'
)
reuse_backup=false
if [[ -n $latest_backup && -f $latest_backup.sha256 ]]; then
  backup_age=$(( $(date +%s) - $(stat -c '%Y' "$latest_backup") ))
  if ((backup_age <= recent_backup_max_age)) && sha256sum -c "$latest_backup.sha256" >/dev/null; then
    reuse_backup=true
    echo "reusing verified recent backup: $latest_backup"
  fi
fi
if [[ $reuse_backup != true ]]; then
  systemctl reset-failed carryscope-job@backup.service 2>/dev/null || true
  systemctl start carryscope-job@backup.service
  [[ $(systemctl show carryscope-job@backup.service -p Result --value) == success ]] || {
    echo "verified pre-compaction backup failed" >&2
    exit 70
  }
fi

available_kb=$(df -Pk "$active_dir" | awk 'NR==2 {print $4}')
if ((available_kb < 8 * 1024 * 1024)); then
  echo "at least 8 GiB free space is required before archive export" >&2
  exit 73
fi

cutoff_utc=$(date -u -d '90 days ago 00:00:00' '+%Y-%m-%dT%H:%M:%SZ')
archive_stamp=$(date -u '+%Y%m%dT%H%M%SZ')

psql_scalar() {
  "${compose[@]}" exec -T postgres psql -X --set ON_ERROR_STOP=1 \
    --username="$postgres_user" --dbname="$postgres_db" -Atc "$1"
}

flow_rows=$(psql_scalar "SELECT count(*) FROM erc20_flows WHERE block_timestamp < '$cutoff_utc'::timestamptz")
pool_rows=$(psql_scalar "SELECT count(*) FROM pool_balance_snapshots")
epoch_rows=$(psql_scalar "SELECT count(*) FROM erc20_flows WHERE block_timestamp < '1971-01-01T00:00:00Z'::timestamptz")
flow_period=$(psql_scalar "SELECT coalesce(min(block_timestamp)::text,''), coalesce(max(block_timestamp)::text,'') FROM erc20_flows WHERE block_timestamp < '$cutoff_utc'::timestamptz")
pool_period=$(psql_scalar "SELECT coalesce(min(timestamp)::text,''), coalesce(max(timestamp)::text,'') FROM pool_balance_snapshots")

if ((flow_rows == 0 && pool_rows == 0)); then
  echo "no OLP cold rows are eligible for archive"
  exit 0
fi

export_dataset() {
  local dataset=$1
  local query=$2
  local expected_rows=$3
  local period=$4
  local timestamp_quality=$5
  local dataset_epoch_rows=$6
  local output="$archive_dir/${dataset}-${archive_stamp}.csv.gz"
  local partial="$output.partial"

  "${compose[@]}" exec -T postgres psql -X --set ON_ERROR_STOP=1 \
    --username="$postgres_user" --dbname="$postgres_db" \
    --command="COPY ($query) TO STDOUT WITH (FORMAT csv, HEADER true)" \
    | gzip -6 > "$partial"
  gzip -t "$partial"

  local actual_rows
  actual_rows=$(gzip -cd "$partial" | awk 'END {if (NR > 0) print NR - 1; else print 0}')
  [[ $actual_rows == "$expected_rows" ]] || {
    echo "$dataset row-count mismatch: database=$expected_rows archive=$actual_rows" >&2
    exit 74
  }

  mv "$partial" "$output"
  chown "$archive_owner:$archive_group" "$output"
  chmod 0640 "$output"

  local digest bytes period_start period_end manifest manifest_digest
  digest=$(sha256sum "$output" | awk '{print $1}')
  bytes=$(stat -c '%s' "$output")
  period_start=${period%%|*}
  period_end=${period#*|}
  manifest="$output.manifest.json"
  printf '{\n  "dataset": "%s",\n  "cutoff_utc": "%s",\n  "period_start": "%s",\n  "period_end": "%s",\n  "row_count": %s,\n  "byte_size": %s,\n  "sha256": "%s",\n  "format": "CSV_GZIP_V1",\n  "schema_version": "olp-archive-v1",\n  "timestamp_quality": "%s",\n  "epoch_timestamp_rows": %s\n}\n' \
    "$dataset" "$cutoff_utc" "$period_start" "$period_end" "$expected_rows" \
    "$bytes" "$digest" "$timestamp_quality" "$dataset_epoch_rows" > "$manifest"
  manifest_digest=$(sha256sum "$manifest" | awk '{print $1}')
  printf '%s  %s\n%s  %s\n' "$digest" "$(basename "$output")" \
    "$manifest_digest" "$(basename "$manifest")" > "$output.sha256"
  chown "$archive_owner:$archive_group" "$manifest" "$output.sha256"
  chmod 0640 "$manifest" "$output.sha256"

  local manifest_id
  manifest_id="archive-${digest:0:56}"
  "${compose[@]}" exec -T postgres psql -X --set ON_ERROR_STOP=1 \
    --username="$postgres_user" --dbname="$postgres_db" \
    --set=manifest_id="$manifest_id" --set=dataset="$dataset" \
    --set=cutoff_utc="$cutoff_utc" --set=period_start="$period_start" \
    --set=period_end="$period_end" --set=row_count="$expected_rows" \
    --set=byte_size="$bytes" --set=sha256="$digest" --set=storage_path="$output" \
    --set=timestamp_quality="$timestamp_quality" --set=epoch_rows="$dataset_epoch_rows" <<'SQL'
INSERT INTO olp_archive_manifests (
    id, created_at, dataset, cutoff_at, period_start, period_end, row_count,
    byte_size, sha256, storage_path, archive_format, schema_version, status,
    evidence
) VALUES (
    :'manifest_id', now(), :'dataset', :'cutoff_utc'::timestamptz,
    nullif(:'period_start', '')::timestamptz,
    nullif(:'period_end', '')::timestamptz,
    :'row_count'::bigint, :'byte_size'::bigint, :'sha256', :'storage_path',
    'CSV_GZIP_V1', 'olp-archive-v1', 'VERIFIED_LOCAL',
    json_build_object(
        'timestamp_quality', :'timestamp_quality',
        'epoch_timestamp_rows', :'epoch_rows'::bigint,
        'verification', json_build_array('gzip_test', 'row_count', 'sha256')
    )
) ON CONFLICT (dataset, cutoff_at, sha256) DO NOTHING;
SQL

  printf '%s\n' "$output"
}

if ((flow_rows > 0)); then
  flow_quality=PASS
  if ((epoch_rows > 0)); then
    flow_quality=PARTIAL_HISTORICAL_TIMESTAMP_UNAVAILABLE
  fi
  export_dataset erc20_flows \
    "SELECT id, created_at, chain_id, block_number, block_hash, block_timestamp, tx_hash, log_index, from_address, to_address, amount_raw, amount_usdc, from_role, to_role FROM erc20_flows WHERE block_timestamp < '$cutoff_utc'::timestamptz" \
    "$flow_rows" "$flow_period" "$flow_quality" "$epoch_rows"
fi

if ((pool_rows > 0)); then
  export_dataset pool_balance_snapshots \
    "SELECT id, created_at, snapshot_run_id, timestamp, block_number, block_hash, pool_address, amount_raw, usdc_balance FROM pool_balance_snapshots" \
    "$pool_rows" "$pool_period" PASS 0
fi

"${compose[@]}" exec -T postgres psql -X --set ON_ERROR_STOP=1 \
  --username="$postgres_user" --dbname="$postgres_db" \
  --set=cutoff_utc="$cutoff_utc" \
  --set=archived_flow_rows="$flow_rows" \
  --set=archived_pool_rows="$pool_rows" \
  --file=/dev/stdin < infra/sql/olp_hot_retention_compact.sql

echo "OLP archive and hot-table compaction completed"
echo "cutoff_utc=$cutoff_utc"
echo "archived_flow_rows=$flow_rows"
echo "archived_pool_rows=$pool_rows"
echo "epoch_timestamp_rows=$epoch_rows"
