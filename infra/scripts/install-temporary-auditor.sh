#!/bin/sh
set -eu

public_key_file=${1:?public key file required}
duration_hours=${2:-4}
account=auditor
allow_users_file=/etc/ssh/sshd_config.d/00-carryscope-hardening.conf

if [ "$(id -u)" -ne 0 ]; then
    echo "run as root" >&2
    exit 1
fi
case "$duration_hours" in
    ''|*[!0-9]*) echo "duration must be whole hours" >&2; exit 64 ;;
esac
if [ "$duration_hours" -lt 1 ] || [ "$duration_hours" -gt 24 ]; then
    echo "duration must be between 1 and 24 hours" >&2
    exit 64
fi
if [ ! -f "$public_key_file" ]; then
    echo "public key file not found" >&2
    exit 66
fi
if [ "$(wc -l < "$public_key_file")" -ne 1 ] || ! grep -Eq '^ssh-ed25519 [A-Za-z0-9+/=]+( .*)?$' "$public_key_file"; then
    echo "only one valid ssh-ed25519 public key is accepted" >&2
    exit 65
fi
if id "$account" >/dev/null 2>&1; then
    echo "account already exists: $account" >&2
    exit 73
fi
if ! grep -qxF 'AllowUsers ubuntu' "$allow_users_file"; then
    echo "unexpected AllowUsers policy in $allow_users_file" >&2
    exit 78
fi

useradd --create-home --shell /bin/bash --user-group "$account"
# Keep public-key authentication usable while making password login infeasible
# even if the SSH policy is accidentally loosened later. The random password is
# never retained or disclosed.
password_hash=$(openssl rand -hex 48 | openssl passwd -6 -stdin)
usermod --password "$password_hash" "$account"
unset password_hash
auditor_uid=$(id -u "$account")

install -d -o root -g root -m 0755 /home/auditor
install -d -o root -g root -m 0755 /home/auditor/.ssh
install -o root -g root -m 0644 "$public_key_file" /home/auditor/.ssh/authorized_keys
install -o root -g root -m 0644 /dev/null /home/auditor/.hushlogin

install -o root -g root -m 0755 infra/security/carryscope-audit-readonly /usr/local/sbin/carryscope-audit-readonly
install -o root -g root -m 0755 infra/security/carryscope-auditor-expire /usr/local/sbin/carryscope-auditor-expire
install -o root -g root -m 0644 infra/security/91-carryscope-auditor.conf /etc/ssh/sshd_config.d/91-carryscope-auditor.conf
install -o root -g root -m 0440 infra/security/90-carryscope-auditor.sudoers /etc/sudoers.d/90-carryscope-auditor

printf '%s\n' \
    'auditor hard nproc 128' \
    'auditor hard nofile 4096' \
    'auditor hard core 0' \
    'auditor hard maxlogins 2' \
    'auditor hard fsize 262144' \
    > /etc/security/limits.d/90-carryscope-auditor.conf
chmod 0644 /etc/security/limits.d/90-carryscope-auditor.conf

slice_dir="/etc/systemd/system/user-${auditor_uid}.slice.d"
install -d -o root -g root -m 0755 "$slice_dir"
printf '%s\n' \
    '[Slice]' \
    'CPUQuota=50%' \
    'MemoryMax=768M' \
    'TasksMax=128' \
    > "$slice_dir/50-carryscope-auditor.conf"
chmod 0644 "$slice_dir/50-carryscope-auditor.conf"

expiry_calendar=$(date -u -d "+${duration_hours} hours" '+%Y-%m-%d %H:%M:%S UTC')
expiry_iso=$(date -u -d "+${duration_hours} hours" '+%Y-%m-%dT%H:%M:%SZ')
install -d -o root -g root -m 0755 /var/lib/carryscope-auditor
cp -p "$allow_users_file" /var/lib/carryscope-auditor/00-carryscope-hardening.conf.original
sed -i 's/^AllowUsers ubuntu$/AllowUsers ubuntu auditor/' "$allow_users_file"
printf '%s\n' "$expiry_iso" > /var/lib/carryscope-auditor/expires-at-utc
printf '%s\n' "$auditor_uid" > /var/lib/carryscope-auditor/auditor-uid
chmod 0644 /var/lib/carryscope-auditor/expires-at-utc
chmod 0644 /var/lib/carryscope-auditor/auditor-uid
chmod 0600 /var/lib/carryscope-auditor/00-carryscope-hardening.conf.original

printf '%s\n' \
    '[Unit]' \
    'Description=Revoke temporary CarryScope auditor access' \
    '' \
    '[Service]' \
    'Type=oneshot' \
    'ExecStart=/usr/local/sbin/carryscope-auditor-expire' \
    > /etc/systemd/system/carryscope-auditor-expire.service

printf '%s\n' \
    '[Unit]' \
    'Description=Four-hour CarryScope auditor expiry timer' \
    '' \
    '[Timer]' \
    "OnCalendar=${expiry_calendar}" \
    'AccuracySec=1s' \
    'Persistent=true' \
    'Unit=carryscope-auditor-expire.service' \
    '' \
    '[Install]' \
    'WantedBy=timers.target' \
    > /etc/systemd/system/carryscope-auditor-expire.timer
chmod 0644 /etc/systemd/system/carryscope-auditor-expire.service /etc/systemd/system/carryscope-auditor-expire.timer

visudo -cf /etc/sudoers.d/90-carryscope-auditor
sshd -t
systemctl daemon-reload
systemctl reload ssh 2>/dev/null || systemctl reload sshd
systemctl enable --now carryscope-auditor-expire.timer

printf 'account=%s\nuid=%s\nexpires_at_utc=%s\n' "$account" "$auditor_uid" "$expiry_iso"
