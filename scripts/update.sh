#!/usr/bin/env bash
# Run on the PI to apply a new release tarball copied to /home/logger with WinSCP (or scp).
# Usage: sudo scripts/update.sh [path-to-tarball]   (default: newest envlogger-*.tar.gz in /home/logger)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
TAR="${1:-$(ls -t /home/logger/envlogger-*.tar.gz 2>/dev/null | head -1)}"; [ -n "$TAR" ] && [ -f "$TAR" ] || { echo "no tarball found (copy envlogger-x.y.z.tar.gz to /home/logger with WinSCP)"; exit 1; }
if mount | grep -q ' / .*overlay'; then
  echo "Root filesystem is read-only (overlay). Disable it first: raspi-config -> Performance -> Overlay FS -> No, reboot."; exit 1; fi
STATE="$(PYTHONPATH=/opt/envlogger python3 -c 'import sys,json;from envlogger import control;print(control.call("/run/envlogger/control.sock","status",actor="update")["state"])' 2>/dev/null || echo UNKNOWN)"
[ "$STATE" != "LOGGING" ] || { echo "Logger is LOGGING - stop it first (button or web UI)."; exit 1; }
OLD="$(cat /opt/envlogger/VERSION 2>/dev/null || echo none)"
systemctl stop envlogger-web envlogger
rm -rf /opt/envlogger.new && mkdir -p /opt/envlogger.new
tar xzf "$TAR" --strip-components=1 -C /opt/envlogger.new
NEW="$(cat /opt/envlogger.new/VERSION)"
mv /opt/envlogger "/opt/envlogger.prev-$OLD" && mv /opt/envlogger.new /opt/envlogger
cd /opt/envlogger && ./scripts/install.sh
systemctl restart envlogger envlogger-web nginx
PYTHONPATH=/opt/envlogger python3 -m envlogger.audit /var/log/envlogger/audit.jsonl "update:$SUDO_USER" software_update "{\"from\":\"$OLD\",\"to\":\"$NEW\"}" >/dev/null
echo "Updated $OLD -> $NEW. Previous copy kept at /opt/envlogger.prev-$OLD. Add a line to docs/DEPLOYMENT_LOG.md."
