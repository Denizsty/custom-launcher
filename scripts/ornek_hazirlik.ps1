# Örnek hazırlık betiği (Windows): sistem durumunu raporlar.
# Launcher şu ortam değişkenlerini sağlar: LAUNCHER_ITEM_ID, LAUNCHER_OS (+ profildeki env)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$baslik = if ($env:RAPOR_BASLIK) { $env:RAPOR_BASLIK } else { "Sistem Raporu" }
Write-Output "=== $baslik ==="
Write-Output ("Öğe: {0}  |  OS: {1}  |  Tarih: {2}" -f $env:LAUNCHER_ITEM_ID, $env:LAUNCHER_OS, (Get-Date -Format "dd.MM.yyyy HH:mm"))
Write-Output ""
Write-Output "--- Sürücüler ---"
Get-PSDrive -PSProvider FileSystem | ForEach-Object {
    $kullanilan = [math]::Round($_.Used / 1GB, 1)
    $bos = [math]::Round($_.Free / 1GB, 1)
    Write-Output ("  {0}:  kullanılan {1} GB, boş {2} GB" -f $_.Name, $kullanilan, $bos)
}
Write-Output ""
Write-Output "--- Bellek ---"
$os = Get-CimInstance Win32_OperatingSystem
Write-Output ("  Toplam {0} GB, boş {1} GB" -f [math]::Round($os.TotalVisibleMemorySize / 1MB, 1), [math]::Round($os.FreePhysicalMemory / 1MB, 1))
