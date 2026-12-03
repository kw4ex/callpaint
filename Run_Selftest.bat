@echo off
REM Runs the built-in tests. They use temporary folders only: no radio, no amplifier, no Thetis files.
REM Expect "ALL TESTS PASSED".
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
echo Running the tests, this takes under a minute ...
%PY% -B selftest.py > selftest_result.txt 2>&1
echo.
findstr /i /c:"FAIL" /c:"ALL TESTS" /c:"Traceback" selftest_result.txt
echo.
echo The full results are in selftest_result.txt in this folder.
pause
