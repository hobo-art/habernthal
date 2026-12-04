#!/usr/bin/env bash
# Mount ASPIRE_BACKUP (exFAT), restore into ~/aspire-windows-backup, and verify SHA256SUMS.txt.
# Does NOT delete the partition automatically — prints the exact reclaim commands once verified.

set -euo pipefail

MOUNT_DIR="/mnt/aspire_backup"
TARGET_DIR="${HOME}/aspire-windows-backup"

echo "=== Habernthal Stage 1: Restore & Verify ASPIRE_BACKUP ==="

DEV=$(blkid -L ASPIRE_BACK || blkid -L ASPIRE_BACKUP || true)
if [[ -z "$DEV" ]]; then
  echo "ERROR: No partition labeled ASPIRE_BACKUP found. Check 'lsblk -f'." >&2
  exit 1
fi

echo "Found ASPIRE_BACKUP on: $DEV"
sudo mkdir -p "$MOUNT_DIR"
if ! mountpoint -q "$MOUNT_DIR"; then
  sudo mount -o ro,uid="$(id -u)",gid="$(id -g)" "$DEV" "$MOUNT_DIR"
fi

if [[ ! -d "${MOUNT_DIR}/Aspire7_Backup" ]]; then
  echo "ERROR: ${MOUNT_DIR}/Aspire7_Backup not found on $DEV." >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"
echo "Copying files from ${MOUNT_DIR}/Aspire7_Backup -> ${TARGET_DIR} ..."
rsync -ah --info=progress2 "${MOUNT_DIR}/Aspire7_Backup/" "${TARGET_DIR}/"

if [[ -f "${TARGET_DIR}/SHA256SUMS.txt" ]]; then
  echo "Verifying SHA-256 checksums..."
  (
    cd "$TARGET_DIR"
    sed '1s/^\xEF\xBB\xBF//; s/\r$//' SHA256SUMS.txt | grep -v '^LARGE(' | sha256sum -c --quiet
  )
  echo "ALL SHA-256 CHECKSUMS PASSED!"
else
  echo "Warning: SHA256SUMS.txt not found; skipping checksum verification."
fi

sudo umount "$MOUNT_DIR"
echo ""
echo "=== Restore complete: ${TARGET_DIR} ==="
echo "Double-check your files in ${TARGET_DIR} first."
echo "When you are 100% confident everything is intact, you can delete ${DEV} and grow your Linux root partition:"
echo "  lsblk -f"
echo "  # Delete the ASPIRE_BACKUP partition in 'sudo cfdisk /dev/nvme0n1', then run:"
echo "  # sudo growpart /dev/nvme0n1 <root-part-num> && sudo resize2fs /dev/nvme0n1p<root-part-num>"
echo "  # (or 'sudo lvextend -l +100%FREE -r /dev/ubuntu-vg/ubuntu-lv' if Ubuntu Server used LVM)"
