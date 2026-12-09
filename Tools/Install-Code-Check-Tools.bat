@echo off
rem Install-Code-Check-Tools.bat - puts in the two optional helpers the Code Inspector (Jobs page) uses:
rem   ruff       a fast code checker (lint)
rem   pip-audit  looks up known security holes in Python packages
rem They go in a SEPARATE tools folder (a Python venv) made only for this, so the Python that runs Local-Brain (on some hubs
rem that is ComfyUI's own Python) is never changed. On a PC with a D: drive the folder is D:\LocalAI-Tools\venv-codechecks,
rem otherwise venv-codechecks in the Local-Brain folder. Safe to run again. Double-click it.
setlocal
set "ROOT=%~dp0.."
set "VENV=%ROOT%\venv-codechecks"
if exist D:\ set "VENV=D:\LocalAI-Tools\venv-codechecks"
if not "%LB_CODECHECKS_VENV%"=="" set "VENV=%LB_CODECHECKS_VENV%"

rem a normal Python to make the venv from (never ComfyUI's python_embeded)
set "BASE="
if exist "%ROOT%\Python\python.exe" set "BASE=%ROOT%\Python\python.exe"
if "%BASE%"=="" ( where py 1>nul 2>nul && set "BASE=py -3" )
if "%BASE%"=="" ( where python 1>nul 2>nul && set "BASE=python" )
if "%BASE%"=="" ( echo No Python found. Install Python 3 from python.org first. & pause & exit /b 1 )

echo Tools folder: %VENV%
if not exist "%VENV%\Scripts\python.exe" (
  echo Making the tools folder with: %BASE%
  %BASE% -m venv "%VENV%"
  if errorlevel 1 ( echo Could not make the tools folder - see above. & pause & exit /b 1 )
)
"%VENV%\Scripts\python.exe" -m pip install --upgrade ruff pip-audit
if errorlevel 1 ( echo The install did not work - see the lines above. & pause & exit /b 1 )

rem tell the Code Inspector where the tools folder is
if not exist "%ROOT%\Logs\code-checks" mkdir "%ROOT%\Logs\code-checks"
> "%ROOT%\Logs\code-checks\venv.txt" echo %VENV%
echo.
echo Done. The Jobs page shows ruff and pip-audit within 5 minutes.
pause
