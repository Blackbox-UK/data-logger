#!/usr/bin/env bash
# Run on your LAPTOP. Copies the release tarball to the Pi, unpacks it to /opt/envlogger and
# runs the installer over SSH.   Usage: scripts/deploy.sh <pi-address> [envlogger-x.y.z.tar.gz]
# The Pi login account is always "logger" (created in Raspberry Pi Imager).
set -euo pipefail
PI_USER=logger
HOST="${1:?usage: deploy.sh <pi-address> [tarball]}"
TARGET="${PI_USER}@${HOST#*@}"
TARBALL="${2:-$(ls -t envlogger-*.tar.gz 2>/dev/null | head -1)}"
[ -f "$TARBALL" ] || { echo "tarball not found: $TARBALL"; exit 1; }
echo "==> copying $TARBALL to $TARGET"
scp "$TARBALL" "$TARGET:/tmp/envlogger.tar.gz"
echo "==> installing (you will be asked for the sudo password and, first time, a web UI user/password)"
ssh -t "$TARGET" 'set -e
  sudo mkdir -p /opt/envlogger
  sudo tar xzf /tmp/envlogger.tar.gz --strip-components=1 -C /opt/envlogger
  rm -f /tmp/envlogger.tar.gz
  cd /opt/envlogger && sudo ./scripts/install.sh'
echo "==> done. Reboot the Pi, connect directly, then: ssh logger@192.168.7.1 sudo /opt/envlogger/scripts/verify.sh"
