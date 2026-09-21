\set ON_ERROR_STOP on

-- Destructive, forward-only compaction for OLP_DATA_SCOPE=core.
-- Run only after a verified pg_dump backup and while every OLP writer is stopped.
-- The table-swap approach avoids a multi-million-row DELETE and VACUUM FULL cycle.

BEGIN;
SET LOCAL lock_timeout = '60s';
SET LOCAL statement_timeout = '0';

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM olp_reconciliation_results AS result
        JOIN clearing_events AS event
          ON event.id = result.clearing_event_id
        WHERE event.event_type <> 'olp_to_pool_transfer'
    ) THEN
        RAISE EXCEPTION 'non-OLP reconciliation rows prevent core-ledger compaction';
    END IF;
END $$;

CREATE TABLE clearing_events_core_stage
    (LIKE clearing_events INCLUDING ALL);

INSERT INTO clearing_events_core_stage
SELECT *
FROM clearing_events
WHERE event_type IN ('pool_created', 'olp_to_pool_transfer');

DO $$
DECLARE
    expected_count bigint;
    actual_count bigint;
BEGIN
    SELECT count(*) INTO expected_count
    FROM clearing_events
    WHERE event_type IN ('pool_created', 'olp_to_pool_transfer');

    SELECT count(*) INTO actual_count FROM clearing_events_core_stage;
    IF expected_count <> actual_count THEN
        RAISE EXCEPTION 'clearing event copy mismatch: expected %, got %',
            expected_count, actual_count;
    END IF;
END $$;

ALTER TABLE olp_reconciliation_results
    DROP CONSTRAINT olp_reconciliation_results_clearing_event_id_fkey;

ALTER TABLE clearing_events RENAME TO clearing_events_full_archive;
ALTER TABLE clearing_events_full_archive
    RENAME CONSTRAINT clearing_events_pkey TO clearing_events_full_archive_pkey;
ALTER TABLE clearing_events_full_archive
    RENAME CONSTRAINT uq_clearing_event_log TO uq_clearing_event_log_full_archive;
ALTER INDEX ix_clearing_event_time
    RENAME TO ix_clearing_event_time_full_archive;
ALTER INDEX ix_clearing_event_pool_time
    RENAME TO ix_clearing_event_pool_time_full_archive;

ALTER TABLE clearing_events_core_stage RENAME TO clearing_events;
ALTER TABLE clearing_events
    RENAME CONSTRAINT clearing_events_core_stage_pkey TO clearing_events_pkey;
ALTER TABLE clearing_events
    RENAME CONSTRAINT clearing_events_core_stage_chain_id_tx_hash_log_index_key
    TO uq_clearing_event_log;
ALTER INDEX clearing_events_core_stage_event_type_block_timestamp_idx
    RENAME TO ix_clearing_event_time;
ALTER INDEX clearing_events_core_stage_pool_address_block_timestamp_idx
    RENAME TO ix_clearing_event_pool_time;
ALTER TABLE clearing_events OWNER TO carryscope_migrator;

CREATE TRIGGER clearing_events_immutable
BEFORE UPDATE OR DELETE ON clearing_events
FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation();

ALTER TABLE olp_reconciliation_results
    ADD CONSTRAINT olp_reconciliation_results_clearing_event_id_fkey
    FOREIGN KEY (clearing_event_id) REFERENCES clearing_events(id);

GRANT SELECT ON clearing_events TO carryscope_readonly, carryscope_backup;
GRANT SELECT, INSERT ON clearing_events TO carryscope_ingest, carryscope_compute;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM olp_reconciliation_results AS result
        LEFT JOIN clearing_events AS event
          ON event.id = result.clearing_event_id
        WHERE event.id IS NULL
    ) THEN
        RAISE EXCEPTION 'orphaned reconciliation rows after clearing event swap';
    END IF;
END $$;

DROP TABLE clearing_events_full_archive;

COMMIT;

-- Commit the 17 GB clearing-event replacement before building the flow stage so
-- PostgreSQL can return that relation's blocks to the filesystem.
BEGIN;
SET LOCAL lock_timeout = '60s';
SET LOCAL statement_timeout = '0';

CREATE TABLE erc20_flows_core_stage
    (LIKE erc20_flows INCLUDING ALL);

INSERT INTO erc20_flows_core_stage
SELECT flow.*
FROM erc20_flows AS flow
WHERE (
        flow.from_role = 'settlement_pool'
        AND flow.to_role = 'core_olp'
    )
    OR EXISTS (
        SELECT 1
        FROM clearing_events AS event
        WHERE event.event_type = 'olp_to_pool_transfer'
          AND event.chain_id = flow.chain_id
          AND event.tx_hash = flow.tx_hash
    );

DO $$
DECLARE
    expected_count bigint;
    actual_count bigint;
BEGIN
    SELECT count(*) INTO expected_count
    FROM erc20_flows AS flow
    WHERE (
            flow.from_role = 'settlement_pool'
            AND flow.to_role = 'core_olp'
        )
        OR EXISTS (
            SELECT 1
            FROM clearing_events AS event
            WHERE event.event_type = 'olp_to_pool_transfer'
              AND event.chain_id = flow.chain_id
              AND event.tx_hash = flow.tx_hash
        );

    SELECT count(*) INTO actual_count FROM erc20_flows_core_stage;
    IF expected_count <> actual_count THEN
        RAISE EXCEPTION 'ERC20 flow copy mismatch: expected %, got %',
            expected_count, actual_count;
    END IF;
END $$;

ALTER TABLE erc20_flows RENAME TO erc20_flows_full_archive;
ALTER TABLE erc20_flows_full_archive
    RENAME CONSTRAINT erc20_flows_pkey TO erc20_flows_full_archive_pkey;
ALTER TABLE erc20_flows_full_archive
    RENAME CONSTRAINT uq_erc20_flow_log TO uq_erc20_flow_log_full_archive;
ALTER INDEX ix_erc20_flow_time RENAME TO ix_erc20_flow_time_full_archive;
ALTER INDEX ix_erc20_flow_addresses
    RENAME TO ix_erc20_flow_addresses_full_archive;

ALTER TABLE erc20_flows_core_stage RENAME TO erc20_flows;
ALTER TABLE erc20_flows
    RENAME CONSTRAINT erc20_flows_core_stage_pkey TO erc20_flows_pkey;
ALTER TABLE erc20_flows
    RENAME CONSTRAINT erc20_flows_core_stage_chain_id_tx_hash_log_index_key
    TO uq_erc20_flow_log;
ALTER INDEX erc20_flows_core_stage_block_timestamp_idx
    RENAME TO ix_erc20_flow_time;
ALTER INDEX erc20_flows_core_stage_from_address_to_address_idx
    RENAME TO ix_erc20_flow_addresses;
ALTER TABLE erc20_flows OWNER TO carryscope_migrator;

CREATE TRIGGER erc20_flows_immutable
BEFORE UPDATE OR DELETE ON erc20_flows
FOR EACH ROW EXECUTE FUNCTION carryscope_reject_mutation();

GRANT SELECT ON erc20_flows TO carryscope_readonly, carryscope_backup;
GRANT SELECT, INSERT ON erc20_flows TO carryscope_ingest, carryscope_compute;

DROP TABLE erc20_flows_full_archive;

UPDATE olp_indexer_checkpoints
SET
    status = 'DISABLED_CORE_SCOPE',
    parser_version = 'olp-core-ledger-v1',
    updated_at = now(),
    error = json_build_object(
        'reason', 'NOT_COLLECTED_IN_CORE_LEDGER',
        'disabled_at', now()
    )
WHERE stream = 'receipt_flows';

UPDATE olp_indexer_checkpoints
SET
    parser_version = 'olp-core-ledger-v1',
    updated_at = now()
WHERE stream = 'protocol_events';

COMMIT;

ANALYZE clearing_events;
ANALYZE erc20_flows;

SELECT event_type, count(*) AS rows
FROM clearing_events
GROUP BY event_type
ORDER BY event_type;

SELECT from_role, to_role, count(*) AS rows
FROM erc20_flows
GROUP BY from_role, to_role
ORDER BY rows DESC;

SELECT stream, status, parser_version, last_confirmed_block
FROM olp_indexer_checkpoints
WHERE stream IN ('pool_created', 'protocol_events', 'pool_returns', 'receipt_flows')
ORDER BY stream;
