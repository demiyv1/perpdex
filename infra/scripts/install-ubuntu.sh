#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "run as root on a reviewed Ubuntu host" >&2
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker Engine and Compose plugin are required; install from the reviewed Docker repository" >&2
  exit 1
fi

if ! getent group carryscope >/dev/null; then
  groupadd --system carryscope
fi
if ! id carryscope >/dev/null 2>&1; then
  useradd --system --gid carryscope --home-dir /opt/carryscope --shell /usr/sbin/nologin carryscope
fi

if [ ! -f /opt/carryscope/.env ]; then
  echo "/opt/carryscope/.env is missing; provision reviewed secrets with mode 0600 first" >&2
  exit 1
fi

install -d -o carryscope -g carryscope -m 0750 \
  /opt/carryscope /opt/carryscope/backups /opt/carryscope/archives /opt/carryscope/archives/olp
chown carryscope:carryscope /opt/carryscope/.env
chmod 0600 /opt/carryscope/.env
install -m 0644 infra/systemd/*.service infra/systemd/*.timer /etc/systemd/system/
install -d -o root -g root -m 0755 /etc/systemd/journald.conf.d
install -o root -g root -m 0644 \
  infra/systemd/90-carryscope-journald.conf \
  /etc/systemd/journald.conf.d/90-carryscope.conf
install -o root -g root -m 0750 \
  infra/scripts/carryscope-deploy-package \
  /usr/local/sbin/carryscope-deploy-package
chmod 0750 infra/scripts/*.sh
chmod 0750 infra/scripts/deploy-local infra/scripts/carryscope-deploy-package
systemctl daemon-reload
systemctl restart systemd-journald
systemctl disable --now carryscope-olp-logs.timer 2>/dev/null || true
systemctl disable --now carryscope-olp-receipt-flows.timer 2>/dev/null || true
systemctl disable --now carryscope-funding-sync.timer 2>/dev/null || true
systemctl disable --now carryscope-rolling-create.timer 2>/dev/null || true
systemctl disable --now carryscope-lighter-buyback-watch.service 2>/dev/null || true
systemctl reset-failed carryscope-lighter-buyback-watch.service 2>/dev/null || true
systemctl enable --now carryscope-buybacks.timer carryscope-discovery.timer carryscope-observation.timer carryscope-daily-snapshot.timer carryscope-cohort-state.timer carryscope-maturity.timer carryscope-experiment-discover.timer carryscope-experiment-open.timer carryscope-experiment-variational-funding.timer carryscope-experiment-funding.timer carryscope-experiment-value.timer carryscope-experiment-reconcile.timer carryscope-olp-pool-created.timer carryscope-olp-protocol-events.timer carryscope-olp-pool-returns.timer carryscope-olp-core-flows.timer carryscope-olp-user-deposits.timer carryscope-olp-reconcile.timer carryscope-olp-wallet-balances.timer carryscope-olp-balances.timer carryscope-olp-stats.timer carryscope-olp-listings.timer carryscope-olp-aggregate.timer carryscope-olp-retention.timer carryscope-olp-archive.timer carryscope-buyback-retention.timer carryscope-backup.timer
echo "Systemd timers installed. Firewall, SSH hardening, secrets and Cloudflare settings require operator review."
