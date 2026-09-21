BEGIN;

WITH duplicate_sources AS (
    SELECT
        type,
        entity,
        max(timestamp) AS latest_timestamp,
        (array_agg(tx_hash ORDER BY timestamp DESC))[1] AS latest_tx_hash,
        count(*) AS duplicate_count
    FROM olp_anomalies
    WHERE type IN ('NEW_POOL_FUNDING_SOURCE', 'UNKNOWN_POOL')
      AND resolved IS FALSE
      AND right(dedupe_key, 1) <> ':'
    GROUP BY type, entity
), resolved_duplicates AS (
    UPDATE olp_anomalies AS anomaly
    SET
        resolved = TRUE,
        resolved_at = now(),
        details = (
            anomaly.details::jsonb
            || jsonb_build_object(
                'resolution', 'SUPERSEDED_BY_ENTITY_SCOPED_ALERT',
                'calculation_version', 'olp-monitor-p0-v2'
            )
        )::json
    FROM duplicate_sources AS source
    WHERE anomaly.type = source.type
      AND anomaly.entity = source.entity
      AND anomaly.resolved IS FALSE
      AND right(anomaly.dedupe_key, 1) <> ':'
    RETURNING anomaly.id
)
INSERT INTO olp_anomalies (
    id,
    created_at,
    dedupe_key,
    timestamp,
    severity,
    type,
    entity,
    expected,
    actual,
    tx_hash,
    details,
    resolved,
    resolved_at
)
SELECT
    md5('carryscope:olp:anomaly:' || type || ':' || entity || ':'),
    now(),
    type || ':' || entity || ':',
    latest_timestamp,
    'WARNING',
    type,
    entity,
    NULL,
    NULL,
    latest_tx_hash,
    json_build_object(
        'latest_tx_hash', latest_tx_hash,
        'classification', CASE
            WHEN type = 'NEW_POOL_FUNDING_SOURCE'
                THEN 'UNVERIFIED_SOURCE_ADDRESS'
            ELSE 'POOL_LIKE_CONTRACT_WITHOUT_FACTORY_PROVENANCE'
        END,
        'superseded_duplicate_rows', duplicate_count,
        'calculation_version', 'olp-monitor-p0-v2'
    ),
    FALSE,
    NULL
FROM duplicate_sources
ON CONFLICT (dedupe_key) DO UPDATE SET
    timestamp = EXCLUDED.timestamp,
    severity = EXCLUDED.severity,
    tx_hash = EXCLUDED.tx_hash,
    details = EXCLUDED.details,
    resolved = FALSE,
    resolved_at = NULL;

COMMIT;
