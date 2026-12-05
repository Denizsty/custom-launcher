@echo off
rem Custom Launcher'i baslatir. Argumanlar launcher.py'ye aktarilir (or. --dry-run, --check).
setlocal
set "ROOT=%~dp0.."
if exist "%ROOT%\.venv\Scripts\pythonw.exe" (
    if "%~1"=="" (
        start "" "%ROOT%\.venv\Scripts\pythonw.exe" "%ROOT%\launcher.py"
        exit /b 0
    )
    "%ROOT%\.venv\Scripts\python.exe" "%ROOT%\launcher.py" %*
    exit /b %ERRORLEVEL%
)
py -3 "%ROOT%\launcher.py" %*
