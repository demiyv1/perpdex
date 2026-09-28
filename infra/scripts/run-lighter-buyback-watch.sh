#!/bin/sh
set -eu

compose="docker compose -f docker-compose.yml -f infra/compose/docker-compose.prod.yml"
exec $compose --profile jobs run --rm \
  --name carryscope-job-lighter-buyback-watch \
  collector carryscope lighter-buyback-watch
