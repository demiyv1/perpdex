\set ON_ERROR_STOP on

-- Forward-only table swap. The caller must stop every OLP writer, export and
-- verify the cold rows, then pass cutoff_utc and the two verified archive counts.
BEGIN;
SET LOCAL lock_timeout = '60s';
SET LOCAL statement_timeout = '0';
CREATE TEMP TABLE olp_retention_parameters (
    cutoff_utc timestamptz NOT NULL,
    archived_flow_rows bigint NOT NULL,
    archived_pool_rows bigint NOT NULL
) ON COMMIT PRESERVE ROWS;
INSERT INTO olp_retention_parameters
VALUES (
    :'cutoff_utc'::timestamptz,
    :'archived_flow_rows'::bigint,
    :'archived_pool_rows'::bigint
);

CREATE TABLE erc20_flows_hot_stage (LIKE erc20_flows INCLUDING ALL);

INSERT INTO erc20_flows_hot_stage
SELECT *
FROM erc20_flows
WHERE block_timestamp >= (SELECT cutoff_utc FROM olp_retention_parameters);

DO $$
DECLARE
    source_count bigint;
    cold_count bigint;
    hot_count bigint;
BEGIN
    SELECT count(*), count(*) FILTER (
               WHERE block_timestamp < (
                   SELECT cutoff_utc FROM olp_retention_parameters
               )
           )
      INTO source_count, cold_count
      FROM erc20_flows;
    SELECT count(*) INTO hot_count FROM erc20_flows_hot_stage;
    IF cold_count <> (SELECT archived_flow_rows FROM olp_retention_parameters) THEN
        RAISE EXCEPTION 'verified ERC20 archive mismatch: expected %, found %',
            (SELECT archived_flow_rows FROM olp_retention_parameters), cold_count;
    END IF;
    IF source_count <> cold_count + hot_count THEN
        RAISE EXCEPTION 'ERC20 partition mismatch: source %, cold %, hot %',
            source_count, cold_count, hot_count;
    END IF;
END $$;

ALTER TABLE erc20_flows RENAME TO erc20_flows_cold_drop;
ALTER TABLE erc20_flows_cold_drop
    RENAME CONSTRAINT erc20_flows_pkey TO erc20_flows_cold_drop_pkey;
ALTER TABLE erc20_flows_cold_drop
    RENAME CONSTRAINT uq_erc20_flow_log TO uq_erc20_flow_log_cold_drop;
ALTER INDEX ix_erc20_flow_time RENAME TO ix_erc20_flow_time_cold_drop;
ALTER INDEX ix_erc20_flow_addresses RENAME TO ix_erc20_flow_addresses_cold_drop;

ALTER TABLE erc20_flows_hot_stage RENAME TO erc20_flows;
ALTER TABLE erc20_flows
    RENAME CONSTRAINT erc20_flows_hot_stage_pkey TO erc20_flows_pkey;
ALTER TABLE erc20_flows
    RENAME CONSTRAINT erc20_flows_hot_stage_chain_id_tx_hash_log_index_key
    TO uq_erc20_flow_log;
ALTER INDEX erc20_flows_hot_stage_block_timestamp_idx
    RENAME TO ix_erc20_flow_time;
ALTER INDEX erc20_flows_hot_stage_from_address_to_address_idx
    RENAME TO ix_erc20_flow_addresses;
ALTER TABLE erc20_flows OWNER TO carryscope_migrator;
CREATE TRIGGER erc20_flows_immutable
BEFORE UPDATE OR DELETE ON erc20_flows
FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation();
GRANT SELECT ON erc20_flows TO carryscope_readonly, carryscope_backup;
GRANT SELECT, INSERT ON erc20_flows TO carryscope_ingest;
GRANT SELECT ON erc20_flows TO carryscope_compute;
DROP TABLE erc20_flows_cold_drop;

COMMIT;

-- Per-pool historical changes are not read by the product. Current balances,
-- aggregate snapshot runs and derived metric history remain in PostgreSQL.
BEGIN;
SET LOCAL lock_timeout = '60s';
SET LOCAL statement_timeout = '0';

CREATE TABLE pool_balance_snapshots_hot_stage
    (LIKE pool_balance_snapshots INCLUDING ALL);

DO $$
DECLARE
    source_count bigint;
BEGIN
    SELECT count(*) INTO source_count FROM pool_balance_snapshots;
    IF source_count <> (SELECT archived_pool_rows FROM olp_retention_parameters) THEN
        RAISE EXCEPTION 'verified pool snapshot archive mismatch: expected %, found %',
            (SELECT archived_pool_rows FROM olp_retention_parameters), source_count;
    END IF;
END $$;

ALTER TABLE pool_balance_snapshots RENAME TO pool_balance_snapshots_cold_drop;
ALTER TABLE pool_balance_snapshots_cold_drop
    RENAME CONSTRAINT pool_balance_snapshots_pkey
    TO pool_balance_snapshots_cold_drop_pkey;
ALTER TABLE pool_balance_snapshots_cold_drop
    RENAME CONSTRAINT uq_pool_balance_snapshot
    TO uq_pool_balance_snapshot_cold_drop;
ALTER INDEX ix_pool_balance_snapshot_time
    RENAME TO ix_pool_balance_snapshot_time_cold_drop;
ALTER INDEX ix_pool_balance_snapshot_pool_time
    RENAME TO ix_pool_balance_snapshot_pool_time_cold_drop;

ALTER TABLE pool_balance_snapshots_hot_stage RENAME TO pool_balance_snapshots;
ALTER TABLE pool_balance_snapshots
    RENAME CONSTRAINT pool_balance_snapshots_hot_stage_pkey
    TO pool_balance_snapshots_pkey;
ALTER TABLE pool_balance_snapshots
    RENAME CONSTRAINT pool_balance_snapshots_hot_stage_pool_address_block_number_key
    TO uq_pool_balance_snapshot;
ALTER INDEX pool_balance_snapshots_hot_stage_timestamp_idx
    RENAME TO ix_pool_balance_snapshot_time;
ALTER INDEX pool_balance_snapshots_hot_stage_pool_address_timestamp_idx
    RENAME TO ix_pool_balance_snapshot_pool_time;
ALTER TABLE pool_balance_snapshots
    ADD CONSTRAINT pool_balance_snapshots_snapshot_run_id_fkey
    FOREIGN KEY (snapshot_run_id) REFERENCES olp_snapshot_runs(id);
ALTER TABLE pool_balance_snapshots OWNER TO carryscope_migrator;
CREATE TRIGGER pool_balance_snapshots_immutable
BEFORE UPDATE OR DELETE ON pool_balance_snapshots
FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation();
GRANT SELECT ON pool_balance_snapshots TO carryscope_readonly, carryscope_backup;
GRANT SELECT, INSERT ON pool_balance_snapshots TO carryscope_ingest;
GRANT SELECT ON pool_balance_snapshots TO carryscope_compute;
DROP TABLE pool_balance_snapshots_cold_drop;

COMMIT;

ANALYZE erc20_flows;
ANALYZE pool_balance_snapshots;

SELECT 'erc20_flows' AS dataset, count(*) AS hot_rows
FROM erc20_flows
UNION ALL
SELECT 'pool_balance_snapshots', count(*)
FROM pool_balance_snapshots;
