"""Version OLP TVL metrics with Settlement-Pools-only scope."""

from alembic import op

revision = "0019_olp_tvl_scope_v4"
down_revision = "0018_olp_reconciliation_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    # Preserve every prior result and append a v4 interpretation. Metrics whose
    # meaning did not change are copied so every chart stays on one calculation
    # version. TVL comparison metrics are deterministically rebuilt from the
    # time-aligned Settlement Pool and official TVL inputs.
    op.execute(
        """
        INSERT INTO olp_metric_snapshots (
            id, created_at, metric_key, timestamp, value, block_number,
            source_classification, completeness, calculation_version, evidence
        )
        SELECT
            'v4-' || md5(id || '|olp-monitor-p0-v4'), now(), metric_key,
            timestamp, value, block_number, source_classification, completeness,
            'olp-monitor-p0-v4',
            evidence::jsonb || jsonb_build_object(
                'migrated_from', 'olp-monitor-p0-v3',
                'scope_version', 'SETTLEMENT_POOLS_ONLY'
            )
        FROM olp_metric_snapshots
        WHERE calculation_version = 'olp-monitor-p0-v3'
          AND metric_key IN (
              'settlement_pool_tvl', 'core_olp_vault', 'official_tvl',
              'core_olp_injection_24h', 'pool_to_core_olp_24h',
              'net_pool_deployment_24h', 'core_olp_vault_change_24h',
              'core_olp_vault_change_7d', 'total_oi',
              'gross_implied_olp_exposure'
          )
        ON CONFLICT ON CONSTRAINT uq_olp_metric DO NOTHING
        """
    )
    op.execute(
        """
        WITH aligned AS (
            SELECT
                timestamp,
                max(block_number) AS block_number,
                max(value) FILTER (WHERE metric_key = 'settlement_pool_tvl') AS pool_tvl,
                max(value) FILTER (WHERE metric_key = 'official_tvl') AS official_tvl
            FROM olp_metric_snapshots
            WHERE calculation_version = 'olp-monitor-p0-v3'
              AND metric_key IN ('settlement_pool_tvl', 'official_tvl')
            GROUP BY timestamp
        ), rebuilt AS (
            SELECT
                timestamp,
                block_number,
                metric_key,
                value,
                source_classification
            FROM aligned
            CROSS JOIN LATERAL (
                VALUES
                    ('onchain_verified_tvl', pool_tvl, 'ONCHAIN_VERIFIED'),
                    ('tvl_difference',
                        CASE WHEN official_tvl IS NULL THEN NULL ELSE pool_tvl - official_tvl END,
                        'DERIVED'),
                    ('tvl_difference_pct',
                        CASE WHEN official_tvl IS NULL OR official_tvl = 0 THEN NULL
                             ELSE (pool_tvl - official_tvl) / official_tvl * 100 END,
                        'DERIVED'),
                    ('verification_match',
                        CASE WHEN official_tvl IS NULL OR official_tvl = 0 THEN NULL
                             ELSE 1 - abs(pool_tvl - official_tvl) / official_tvl END,
                        'DERIVED')
            ) AS metrics(metric_key, value, source_classification)
            WHERE pool_tvl IS NOT NULL
        )
        INSERT INTO olp_metric_snapshots (
            id, created_at, metric_key, timestamp, value, block_number,
            source_classification, completeness, calculation_version, evidence
        )
        SELECT
            'v4-' || md5(metric_key || ':' || timestamp::text), now(), metric_key,
            timestamp, value, block_number, source_classification,
            CASE WHEN value IS NULL THEN 'PARTIAL' ELSE 'PASS' END,
            'olp-monitor-p0-v4',
            jsonb_build_object(
                'formula', CASE
                    WHEN metric_key = 'onchain_verified_tvl' THEN 'settlement_pool_tvl'
                    WHEN metric_key = 'tvl_difference' THEN 'settlement_pool_tvl - official_tvl'
                    WHEN metric_key = 'tvl_difference_pct' THEN '(settlement_pool_tvl - official_tvl) / official_tvl * 100'
                    ELSE '1 - abs(settlement_pool_tvl - official_tvl) / official_tvl'
                END,
                'excludes', jsonb_build_array('core_olp_vault'),
                'migrated_from', 'olp-monitor-p0-v3'
            )
        FROM rebuilt
        ON CONFLICT ON CONSTRAINT uq_olp_metric DO NOTHING
        """
    )
    op.execute(
        """
        UPDATE olp_anomalies
        SET resolved = true,
            resolved_at = now(),
            details = details::jsonb || jsonb_build_object(
                'resolution', 'REMOVED_FROM_PUBLIC_SCOPE',
                'scope_version', 'olp-monitor-p0-v4'
            )
        WHERE type = 'LOSS_REFUND_MISMATCH' AND resolved = false
        """
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is disabled; apply a forward repair")
