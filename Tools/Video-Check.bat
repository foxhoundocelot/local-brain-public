@echo off
rem Video-Check.bat - drag a game test folder (like Claude-Tasks\kz44-video) onto this file.
rem The local video eye watches every clip on this PC; only the clips it flags go on to the last checker
rem (none = just listed; review-queue = queued for Gemini, you upload the clip in the Gemini tab).
setlocal
set "PY=python"
if exist "%~dp0..\ComfyUI\.venv\Scripts\python.exe" set "PY=%~dp0..\ComfyUI\.venv\Scripts\python.exe"
if "%~1"=="" (
  echo Drag a ...-video folder onto Video-Check.bat.
  "%PY%" "%~dp0video_layers.py" setting
  pause
  exit /b 1
)
set "L="
set /p "L=Send flagged clips to Gemini's Review Queue? (y = yes, Enter = no): "
if /i "%L%"=="y" (
  "%PY%" "%~dp0video_check.py" "%~1" --last review-queue
) else (
  "%PY%" "%~dp0video_check.py" "%~1" --last none
)
echo.
pause
