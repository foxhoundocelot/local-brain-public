@echo off
title Local-Brain voice: set up
rem Makes D:\LocalAI-Tools\venv-voicefx (Kokoro + pitch tools) for Local-Brain's spoken warnings. Without it the status panel uses its own Android voice.
set VENV=D:\LocalAI-Tools\venv-voicefx
if not exist "%VENV%\Scripts\python.exe" python -m venv "%VENV%"
"%VENV%\Scripts\python.exe" -m pip install -q numpy soundfile pyworld kokoro-onnx
if not exist "D:\KCVoice\Kokoro\models\kokoro-v1.0.onnx" if "%LB_KOKORO_MODELS%"=="" echo Kokoro models not found: put kokoro-v1.0.onnx + voices-v1.0.bin in a folder and set LB_KOKORO_MODELS to it.
"%VENV%\Scripts\python.exe" "%~dp0lb_voice.py" --text "Local-Brain voice check. All systems normal." --out "%TEMP%\lb_voice_check.wav" && start "" "%TEMP%\lb_voice_check.wav"
pause
