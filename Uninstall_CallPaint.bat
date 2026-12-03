@echo off
setlocal EnableDelayedExpansion
title Uninstall CallPaint
cd /d "%~dp0"
echo ===========================================================
echo   Uninstall CallPaint
echo ===========================================================
echo.
echo This removes, one step at a time:
echo   1. the running program (it is closed for you)
echo   2. the shortcuts (Desktop and Start menu)
echo   3. the program's own files in this folder (only if you agree)
echo   4. your saved messages and backups (only if you agree, separately)
echo.
echo Python is NOT removed. Nothing inside Thetis or its recordings folder is removed:
echo sound files this program already copied there stay where they are.
echo.
pause

echo.
echo --- Step 1: closing the program ---
set "PY=py -3"
where py >nul 2>&1 || set "PY=python"
%PY% -B callpaint.py --stop >nul 2>&1
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*callpaint.py*' -and $_.CommandLine -notlike '*--stop*' -and $_.Name -match '^(python|pythonw|py|pyw)' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
echo Done.

echo.
echo --- Step 2: shortcuts ---
powershell -NoProfile -Command "foreach($f in 'Desktop','Programs','Startup'){ $p=[Environment]::GetFolderPath($f); if($p){ Get-ChildItem -LiteralPath $p -Filter 'CallPaint*.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue } }" >nul 2>&1
echo Shortcuts removed.

echo.
echo --- Step 3: the program's own files ---
echo This folder may hold other things too. Only this program's own files are deleted.
set /p DEL=Delete the program files (program, help, settings, logs)? (y/N): 
if /i not "%DEL%"=="y" goto keep
for %%F in (callpaint_engine.py callpaint_thetis.py callpaint_files.py callpaint.py page.html selftest.py Start_CallPaint.bat Stop_CallPaint.bat Run_Selftest.bat CallPaint_Help.html README.txt LICENSE callpaint.ico callpaint_icon.png callpaint_settings.json callpaint_settings.json.tmp callpaint_registry.json install_log.txt install_selftest.txt selftest_result.txt) do del "%~dp0%%F" 2>nul
del "%~dp0*.py.*.bak" 2>nul
del "%~dp0page.html.*.bak" 2>nul
rmdir /s /q "%~dp0__pycache__" 2>nul

echo.
echo --- Step 4: your saved messages ---
echo The folders Messages, Thetis_Exports and Thetis_Backups hold your sound files.
set /p DELM=Delete them too? Keep them if you may want the messages again. (y/N): 
if /i "!DELM!"=="y" (
  rmdir /s /q "%~dp0Messages" 2>nul
  rmdir /s /q "%~dp0Thetis_Exports" 2>nul
  rmdir /s /q "%~dp0Thetis_Backups" 2>nul
  echo Deleted.
) else (
  echo Kept.
)
echo.
echo Other files in the folder were not touched.
echo This uninstaller removes itself now (and the folder if it is empty).
pause
start "" cmd /c "timeout /t 2 >nul & del ""%~f0"" & rmdir ""%~dp0."" 2>nul"
exit /b
:keep
echo.
echo Files kept. You can delete them yourself later.
pause
