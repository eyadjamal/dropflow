@echo off
rem Double-click to package an app that is already built. Output: the release folder.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Transcript -Path build-log.txt -Force | Out-Null; try { & .\build.ps1 -InstallerOnly; $code = 0 } catch { Write-Host $_ -ForegroundColor Red; $code = 1 }; Stop-Transcript | Out-Null; exit $code"
if errorlevel 1 (echo. & echo The build stopped. Details are in build-log.txt.) else (start "" explorer release)
pause
