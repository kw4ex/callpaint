@echo off
REM Starts CallPaint with no window left on the screen. It makes sound files only and cannot transmit.
REM It stops by itself when you close its page in the browser (or press "Stop program").
REM If it is already running, this just opens its page again.
REM To see messages while it runs (for troubleshooting), start it as:  Start_CallPaint.bat visible
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if errorlevel 1 (
  echo.
  echo CallPaint did not start. Is Python 3.8 or newer installed?
  pause
  exit /b 1
)
if /i "%~1"=="visible" (
  title CallPaint
  %PY% -B callpaint.py --autoquit
  if errorlevel 1 pause
  exit /b 0
)
set "PYW=pyw -3"
where pyw >nul 2>nul || set "PYW=pythonw"
start "" %PYW% -B callpaint.py --autoquit
exit /b 0
