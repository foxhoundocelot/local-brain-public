@echo off
rem Video-Benchmark.bat - drag a game test folder that Gemini already checked (for example Claude-Tasks\kz44-video) onto this.
rem The local video eye watches the same clips with the same question, and you get a side-by-side report.
rem Nothing goes to Google. A full tour (47 clips) takes about an hour on the P40.
setlocal
set "PY=python"
if exist "%~dp0..\ComfyUI\.venv\Scripts\python.exe" set "PY=%~dp0..\ComfyUI\.venv\Scripts\python.exe"
if "%~1"=="" (
  echo Drag a ...-video folder that has video\gemini_raw.txt onto Video-Benchmark.bat.
  pause
  exit /b 1
)
"%PY%" "%~dp0video_bench.py" "%~1"
echo.
pause
