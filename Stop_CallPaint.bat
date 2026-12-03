@echo off
REM Closes a running CallPaint.
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
%PY% -B callpaint.py --stop
timeout /t 3 >nul
