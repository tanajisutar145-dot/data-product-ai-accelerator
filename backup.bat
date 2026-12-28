@echo off
rem Double-click to back up the whole project into a dated zip next to this folder.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" backup.py) else (python backup.py)
echo.
pause
