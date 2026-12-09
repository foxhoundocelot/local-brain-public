@echo off
rem Watch-Video.bat - drag a video onto this file: the local video eye watches it and tells you what it sees.
rem Nothing leaves this PC. The first question loads the model (about a minute).
setlocal
set "PY=python"
if exist "%~dp0..\ComfyUI\.venv\Scripts\python.exe" set "PY=%~dp0..\ComfyUI\.venv\Scripts\python.exe"
if "%~1"=="" (
  echo Drag a video file onto Watch-Video.bat.
  echo.
  "%PY%" "%~dp0video_eye.py" status
  pause
  exit /b 1
)
echo Video: %~1
set "Q="
set /p "Q=What should it look for? (Enter = anything that looks wrong): "
if "%Q%"=="" (
  "%PY%" "%~dp0video_eye.py" ask "%~1"
) else (
  "%PY%" "%~dp0video_eye.py" ask "%~1" "%Q%"
)
echo.
pause
