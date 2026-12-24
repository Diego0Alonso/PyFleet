#!/bin/bash
set -euo pipefail
test "$(id -u)" = 0
test -d /etc/pve/local/lxc
for exe in pct lxc-info nsenter ip python3 systemctl; do command -v "$exe" >/dev/null; done
cd "$(dirname "$0")"
root=/usr/local/lib/pyfleet-notes
install -d -m 755 "$root"
for file in proxmox_sync.py proxmox-notes.html proxmox-notes-oci.html; do
    install -m 644 "$file" "$root/$file"
done
cat > /etc/systemd/system/pyfleet-notes.service <<'UNIT'
[Unit]
Description=Synchronize PyFleet LXC notes and tags
After=pve-cluster.service
ConditionPathIsDirectory=/etc/pve/local/lxc

[Service]
Type=oneshot
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/pyfleet-notes/proxmox_sync.py
TimeoutStartSec=5min
UNIT
cat > /etc/systemd/system/pyfleet-notes.timer <<'UNIT'
[Unit]
Description=Detect PyFleet installations on this Proxmox node

[Timer]
OnBootSec=90s
OnUnitInactiveSec=2min
AccuracySec=10s

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now pyfleet-notes.timer
systemctl start pyfleet-notes.service || { journalctl -u pyfleet-notes.service -n 12 --no-pager; exit 1; }
systemctl is-active pyfleet-notes.timer
