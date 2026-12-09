@echo off
rem Run-All-Tests.bat - runs Local-Brain's fast test set (everything in Tools\tests except skip-in-run-all.txt).
rem Double-click it. Add words to run only some tests, e.g.  Run-All-Tests.bat backup cards
rem Add "smoke" to also run smoke.py on the Panel first. Full output goes to Logs\tests\.
setlocal
cd /d "%~dp0.."
set "PY=python"
where py 1>nul 2>nul && set "PY=py -3"
%PY% "%~dp0run_all_tests.py" %*
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (echo All tests passed.) else (echo Some tests FAILED - see the list above.)
pause
exit /b %RC%
