@echo off
rem Video-Eye-Setup.bat - downloads what the local video eye needs. Pick the model that fits your graphics card.
setlocal
set "PY=python"
if exist "%~dp0..\ComfyUI\.venv\Scripts\python.exe" set "PY=%~dp0..\ComfyUI\.venv\Scripts\python.exe"
echo.
echo   Local video eye - setup
echo.
"%PY%" "%~dp0video_eye.py" status
echo.
echo   1) Qwen3.8 27B      best    - a 24 GB card (like a Tesla P40). Downloads up to 18 GB.
echo   2) Qwen3.6 35B-A3B  quick   - an 8 GB card plus 32 GB of system memory. Up to 23 GB.
echo   3) Qwen3.5 9B       small   - an 8 GB card on its own. About 7 GB.
echo   4) Gemma 4 31B      second opinion - a 24 GB card. Up to 19 GB.
echo.
set "C=1"
set /p "C=Which one? (Enter = 1): "
set "M=qwen3.8-27b"
if "%C%"=="2" set "M=qwen3.6-35b-a3b"
if "%C%"=="3" set "M=qwen3.5-9b"
if "%C%"=="4" set "M=gemma-4-31b"
"%PY%" "%~dp0video_eye.py" setup --model %M%
echo.
pause
