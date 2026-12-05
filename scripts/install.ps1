# Custom Launcher — Windows kurulumu
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1            → .venv + bağımlılıklar
#   powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Desktop   → ayrıca Masaüstü kısayolu
param([switch]$Desktop)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (Get-Command py -ErrorAction SilentlyContinue) { $PyExe = "py"; $PyArgs = @("-3") }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $PyExe = "python"; $PyArgs = @() }
else { Write-Error "Python bulunamadı. https://www.python.org adresinden Python 3.11+ kurun ('Add to PATH' işaretli)."; exit 1 }

if (-not (Test-Path ".venv")) {
    Write-Output "» Sanal ortam oluşturuluyor…"
    & $PyExe @PyArgs -m venv .venv
}
$VPy = Join-Path $Root ".venv\Scripts\python.exe"
Write-Output "» Bağımlılıklar kuruluyor (PySide6)…"
& $VPy -m pip install --upgrade pip | Out-Null
& $VPy -m pip install -r requirements.txt

New-Item -ItemType Directory -Force -Path "data\logs" | Out-Null

Write-Output "» Yapılandırma doğrulanıyor…"
& $VPy launcher.py --check
if ($LASTEXITCODE -ne 0) { Write-Warning "Yapılandırmada sorunlar var (yukarıya bakın); launcher yine de açılır." }

if ($Desktop) {
    $Shell = New-Object -ComObject WScript.Shell
    $Lnk = $Shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Custom Launcher.lnk"))
    $Lnk.TargetPath = Join-Path $Root ".venv\Scripts\pythonw.exe"
    $Lnk.Arguments = "`"$(Join-Path $Root 'launcher.py')`""
    $Lnk.WorkingDirectory = $Root
    $Lnk.Save()
    Write-Output "» Masaüstü kısayolu oluşturuldu."
}

Write-Output ""
Write-Output "✔ Kurulum tamam. Çalıştırmak için: scripts\run.bat"
