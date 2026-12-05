#!/usr/bin/env bash
# Örnek hazırlık betiği: sistem durumunu raporlar.
# Launcher şu ortam değişkenlerini sağlar: LAUNCHER_ITEM_ID, LAUNCHER_OS (+ profildeki env)
set -euo pipefail

echo "=== ${RAPOR_BASLIK:-Sistem Raporu} ==="
echo "Öğe: ${LAUNCHER_ITEM_ID:-?}  |  OS: ${LAUNCHER_OS:-?}  |  Tarih: $(date '+%d.%m.%Y %H:%M')"
echo
echo "--- Disk kullanımı ---"
df -h --output=target,size,used,avail,pcent -x tmpfs -x devtmpfs -x squashfs -x efivarfs 2>/dev/null || df -h
echo
echo "--- Bellek ---"
free -h
echo
echo "--- Bağlı NTFS / USB sürücüler ---"
findmnt -rn -t ntfs,ntfs3,fuseblk,vfat,exfat -o TARGET,FSTYPE,OPTIONS | sed 's/^/  /' || echo "  (yok)"
