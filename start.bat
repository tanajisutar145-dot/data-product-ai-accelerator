@echo off
rem Double-click to set up (first run) and start ProductForge. Close this window to stop it.
rem Options are passed on to start.ps1, for example: start.bat -Live
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Warehouses %*
echo.
pause
