# Örnek hazırlık betiği / Example preparation script (Windows): sistem durumunu raporlar.
# Launcher şu ortam değişkenlerini sağlar / The launcher provides:
#   LAUNCHER_ITEM_ID, LAUNCHER_OS, LAUNCHER_LANG (+ profildeki env / profile env)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$en = $env:LAUNCHER_LANG -eq "en"
$t = if ($en) {
    @{ Title = "System Report"; Item = "Item"; Date = "Date"; Drives = "Drives"; Used = "used"; Free = "free"; Mem = "Memory"; Total = "Total" }
} else {
    @{ Title = "Sistem Raporu"; Item = "Öğe"; Date = "Tarih"; Drives = "Sürücüler"; Used = "kullanılan"; Free = "boş"; Mem = "Bellek"; Total = "Toplam" }
}

$baslik = if ($env:RAPOR_BASLIK) { $env:RAPOR_BASLIK } else { $t.Title }
Write-Output "=== $baslik ==="
Write-Output ("{0}: {1}  |  OS: {2}  |  {3}: {4}" -f $t.Item, $env:LAUNCHER_ITEM_ID, $env:LAUNCHER_OS, $t.Date, (Get-Date -Format "yyyy-MM-dd HH:mm"))
Write-Output ""
Write-Output "--- $($t.Drives) ---"
Get-PSDrive -PSProvider FileSystem | ForEach-Object {
    Write-Output ("  {0}:  {1} {2} GB, {3} {4} GB" -f $_.Name, $t.Used, [math]::Round($_.Used / 1GB, 1), $t.Free, [math]::Round($_.Free / 1GB, 1))
}
Write-Output ""
Write-Output "--- $($t.Mem) ---"
$os = Get-CimInstance Win32_OperatingSystem
Write-Output ("  {0} {1} GB, {2} {3} GB" -f $t.Total, [math]::Round($os.TotalVisibleMemorySize / 1MB, 1), $t.Free, [math]::Round($os.FreePhysicalMemory / 1MB, 1))
