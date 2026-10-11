#!/bin/sh
set -eu

job="${1:?job name required}"
compose="docker compose -f docker-compose.yml -f infra/compose/docker-compose.prod.yml"
case "$job" in
  buybacks)
    exec $compose --profile jobs run --rm --name "carryscope-job-$job" collector carryscope value-capture-daily
    ;;
  buyback-retention)
    exec $compose --profile jobs run --rm --name "carryscope-job-$job" collector carryscope prune-buyback-raw
    ;;
  olp-retention)
    exec $compose --profile jobs run --rm --name "carryscope-job-$job" collector carryscope prune-olp-core-events
    ;;
  discovery|observation|funding-sync|daily-snapshot)
    exec $compose --profile jobs run --rm --name "carryscope-job-$job" collector carryscope collect "$job" --persist
    ;;
  olp-logs|olp-pool-created|olp-protocol-events|olp-pool-returns|olp-core-flows|olp-receipt-flows|olp-user-deposits|olp-wallet-balances|olp-balances|olp-stats|olp-listings|olp-aggregate|olp-reconcile|olp-repair-timestamps)
    olp_job="${job#olp-}"
    if [ "$job" = "olp-logs" ] || [ "$job" = "olp-pool-created" ] || [ "$job" = "olp-protocol-events" ] || [ "$job" = "olp-pool-returns" ] || [ "$job" = "olp-core-flows" ] || [ "$job" = "olp-receipt-flows" ]; then
      max_chunks="${OLP_LOG_MAX_CHUNKS_OVERRIDE:-${OLP_LOG_MAX_CHUNKS_PER_STREAM:-12}}"
      if [ "$job" = "olp-protocol-events" ]; then
        # Protocol-event history is the only remaining deep backfill. Give it
        # an independent limit so the conservative systemd default for the
        # other log jobs does not silently override the deployment setting.
        max_chunks="${OLP_PROTOCOL_LOG_MAX_CHUNKS_PER_STREAM:-${OLP_LOG_MAX_CHUNKS_PER_STREAM:-24}}"
        set +e
        output=$($compose --profile jobs run --rm \
          --name "carryscope-job-$job" \
          -e "OLP_LOG_MAX_CHUNKS_PER_STREAM=$max_chunks" \
          collector carryscope olp "$olp_job" 2>&1)
        result=$?
        set -e
        printf '%s\n' "$output"
        [ "$result" -eq 0 ] || exit "$result"
        top_level_status=$(printf '%s\n' "$output" \
          | sed -n 's/^[[:space:]]*"status":[[:space:]]*"\([^"]*\)".*/\1/p' \
          | head -n 1)
        if [ "$top_level_status" = "CAUGHT_UP" ]; then
          # Restore the normal cadence before retiring temporary acceleration,
          # so a failed systemd operation can never leave the stream unscheduled.
          if systemctl enable --now carryscope-olp-protocol-events.timer \
            >/dev/null 2>&1; then
            systemctl disable --now carryscope-olp-protocol-backfill.timer \
              >/dev/null 2>&1 || true
          fi
        fi
        exit 0
      fi
      if [ "$job" = "olp-core-flows" ]; then
        set +e
        output=$($compose --profile jobs run --rm \
          --name "carryscope-job-$job" \
          -e "OLP_LOG_MAX_CHUNKS_PER_STREAM=$max_chunks" \
          collector carryscope olp "$olp_job" 2>&1)
        result=$?
        set -e
        printf '%s\n' "$output"
        [ "$result" -eq 0 ] || exit "$result"
        top_level_status=$(printf '%s\n' "$output" \
          | sed -n 's/^[[:space:]]*"status":[[:space:]]*"\([^"]*\)".*/\1/p' \
          | head -n 1)
        if [ "$top_level_status" = "CAUGHT_UP" ]; then
          # Retire the temporary ten-minute backfill cadence only after both
          # directional streams reach the same safe head. Keep the normal
          # hourly incremental timer enabled before disabling acceleration.
          if systemctl enable --now carryscope-olp-core-flows.timer \
            >/dev/null 2>&1; then
            systemctl disable --now carryscope-olp-core-flows-backfill.timer \
              >/dev/null 2>&1 || true
          fi
        fi
        exit 0
      fi
      exec $compose --profile jobs run --rm \
        --name "carryscope-job-$job" \
        -e "OLP_LOG_MAX_CHUNKS_PER_STREAM=$max_chunks" \
        collector carryscope olp "$olp_job"
    fi
    exec $compose --profile jobs run --rm --name "carryscope-job-$job" collector carryscope olp "$olp_job"
    ;;
  rolling-create|cohort-state|maturity|experiment-discover|experiment-open|experiment-variational-funding|experiment-funding|experiment-value|experiment-reconcile)
    if [ "$job" = "rolling-create" ]; then
      f1_manifest="${F1_MANIFEST:-/app/docs/validation/f1-template.json}"
      $compose --profile jobs run --rm --name "carryscope-job-$job-f1" collector \
        carryscope validate-f1 "$f1_manifest"
    fi
    exec $compose --profile jobs run --rm --name "carryscope-job-$job" research python services/research/main.py "$job"
    ;;
  backup)
    exec /opt/carryscope/infra/scripts/backup.sh
    ;;
  *)
    echo "unknown job: $job" >&2
    exit 64
    ;;
esac
