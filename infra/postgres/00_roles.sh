#!/bin/sh
set -eu

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set migrator_password="$CARRYSCOPE_MIGRATOR_PASSWORD" \
  --set ingest_password="$CARRYSCOPE_INGEST_PASSWORD" \
  --set compute_password="$CARRYSCOPE_COMPUTE_PASSWORD" \
  --set readonly_password="$CARRYSCOPE_READONLY_PASSWORD" \
  --set backup_password="$CARRYSCOPE_BACKUP_PASSWORD" <<-'SQL'
CREATE ROLE carryscope_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE carryscope_ingest LOGIN PASSWORD :'ingest_password';
CREATE ROLE carryscope_compute LOGIN PASSWORD :'compute_password';
CREATE ROLE carryscope_readonly LOGIN PASSWORD :'readonly_password';
CREATE ROLE carryscope_backup LOGIN PASSWORD :'backup_password';
GRANT CONNECT ON DATABASE carryscope TO carryscope_migrator, carryscope_ingest, carryscope_compute, carryscope_readonly, carryscope_backup;
GRANT CREATE, USAGE ON SCHEMA public TO carryscope_migrator;
GRANT USAGE ON SCHEMA public TO carryscope_ingest, carryscope_compute, carryscope_readonly, carryscope_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE carryscope_migrator IN SCHEMA public GRANT SELECT, INSERT ON TABLES TO carryscope_ingest;
ALTER DEFAULT PRIVILEGES FOR ROLE carryscope_migrator IN SCHEMA public GRANT SELECT, INSERT ON TABLES TO carryscope_compute;
ALTER DEFAULT PRIVILEGES FOR ROLE carryscope_migrator IN SCHEMA public GRANT SELECT ON TABLES TO carryscope_backup;
SQL
