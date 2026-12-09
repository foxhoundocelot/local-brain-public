@echo off
rem Run-Code-Checks.bat - the Code Inspector by hand: lint, the test suite (in a throw-away copy), pip-audit and a secret scan.
rem It never changes any file. Double-click it. Add "quick" to leave out the test suite. Report: Logs\code-checks\
rem It uses the same Python as Local-Brain (Start-Panel.ps1's order), so the tests and the package check see that Python.
setlocal
cd /d "%~dp0.."
set "PY="
if exist "%CD%\Python\python.exe" set PY="%CD%\Python\python.exe"
if not defined PY if exist "%CD%\ComfyUI\.venv\Scripts\python.exe" set PY="%CD%\ComfyUI\.venv\Scripts\python.exe"
if not defined PY ( where py 1>nul 2>nul && set "PY=py -3" )
if not defined PY set "PY=python"
set "CHECKS=lint,tests,deps,secrets"
if /i "%~1"=="quick" set "CHECKS=lint,deps,secrets"
echo Python: %PY%
%PY% "%~dp0code_checks.py" --checks %CHECKS%
echo.
if "%ERRORLEVEL%"=="0" (echo No red checks.) else (echo Something needs a look - see the lines above.)
pause
