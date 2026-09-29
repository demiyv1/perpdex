#!/bin/sh
set -eu

backup_file="${1:?backup dump required}"
test_db="carryscope_restore_verify"
sha256sum -c "$backup_file.sha256"
docker compose exec -T postgres dropdb --if-exists --username="$POSTGRES_USER" "$test_db"
docker compose exec -T postgres createdb --username="$POSTGRES_USER" "$test_db"
docker compose exec -T postgres pg_restore --exit-on-error --no-owner --username="$POSTGRES_USER" --dbname="$test_db" < "$backup_file"
docker compose exec -T postgres psql --username="$POSTGRES_USER" --dbname="$test_db" --tuples-only --command="SELECT version_num FROM alembic_version;"
docker compose exec -T postgres psql --username="$POSTGRES_USER" --dbname="$test_db" --tuples-only --command="
SELECT 'swap_schedule_document_checks', count(*) FROM swap_schedule_document_checks
UNION ALL SELECT 'swap_schedule_versions', count(*) FROM swap_schedule_versions
UNION ALL SELECT 'wallet_registry', count(*) FROM wallet_registry
UNION ALL SELECT 'settlement_pools', count(*) FROM settlement_pools
UNION ALL SELECT 'clearing_events', count(*) FROM clearing_events
UNION ALL SELECT 'erc20_flows', count(*) FROM erc20_flows
UNION ALL SELECT 'pool_balance_snapshots', count(*) FROM pool_balance_snapshots
UNION ALL SELECT 'wallet_balance_snapshots', count(*) FROM wallet_balance_snapshots
UNION ALL SELECT 'variational_stats_snapshots', count(*) FROM variational_stats_snapshots
UNION ALL SELECT 'variational_listing_snapshots', count(*) FROM variational_listing_snapshots
UNION ALL SELECT 'olp_metric_snapshots', count(*) FROM olp_metric_snapshots
UNION ALL SELECT 'olp_settlement_daily_snapshots', count(*) FROM olp_settlement_daily_snapshots
UNION ALL SELECT 'olp_anomalies', count(*) FROM olp_anomalies
ORDER BY 1;"
echo "Restore smoke completed in isolated database $test_db; record row counts and schema revision before marking PASS."
