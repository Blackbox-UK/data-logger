#!/usr/bin/env bash
# Format a USB stick as exFAT with the label ENVLOG (the only label the logger will mount).
# Works on the Pi or any Linux laptop with exfatprogs.   Usage: sudo scripts/prepare-usb.sh /dev/sdX
set -euo pipefail
DEV="${1:?usage: prepare-usb.sh /dev/sdX  (whole device, not a partition)}"
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
[ -b "$DEV" ] || { echo "$DEV is not a block device"; exit 1; }
ROOTDEV="$(findmnt -no SOURCE / | sed -E 's/p?[0-9]+$//')"
BOOTDEV="$(findmnt -no SOURCE /boot/firmware 2>/dev/null | sed -E 's/p?[0-9]+$//')"
case "$DEV" in "$ROOTDEV"|"$BOOTDEV") echo "REFUSING: $DEV holds the running system"; exit 1;; esac
lsblk -nro TRAN "$DEV" | grep -q usb || { echo "REFUSING: $DEV is not a USB device"; exit 1; }
lsblk -o NAME,SIZE,MODEL,TRAN,MOUNTPOINT "$DEV"
read -rp "ERASE EVERYTHING on $DEV and format as exFAT 'ENVLOG'? type yes: " ok; [ "$ok" = yes ] || exit 1
umount "${DEV}"* 2>/dev/null || true
wipefs -a "$DEV"
# Partition type must be "Microsoft basic data" or Windows hides the partition entirely.
parted -s "$DEV" mklabel gpt mkpart ENVLOG 1MiB 100%
sfdisk --part-type "$DEV" 1 EBD0A0A2-B9E5-4433-87C0-68B6B72699C7
sleep 1; partprobe "$DEV" || true; sleep 1
PART="$(lsblk -nrpo NAME "$DEV" | sed -n 2p)"
mkfs.exfat -L ENVLOG "$PART"
echo "Formatted $PART as exFAT, label ENVLOG. Serial: $(lsblk -nrdo SERIAL "$DEV" 2>/dev/null || echo n/a)"
echo "Record the serial in docs/DEPLOYMENT_LOG.md."
