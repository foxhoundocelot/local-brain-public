@echo off
rem What is running on this PC right now (Dec 8): jobs with who started them and for how long, things that run but are
rem not work (wait loops, watchers, open editors, things left running), and the always-on programs. Read only.
rem Python: the small one Neuron ships (Neuron\Neuron\python, unpacked on Neuron's first run), else one on the PATH.
setlocal
set "ARCH=amd64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "ARCH=arm64"
set "PY="
for %%D in ("%~dp0..\Neuron\Neuron\python\%ARCH%" "%~dp0python\%ARCH%" "%~dp0..\Neuron\python\%ARCH%") do if not defined PY if exist "%%~D\python.exe" set "PY=%%~D\python.exe"
if not defined PY for %%P in (python.exe) do if not "%%~$PATH:P"=="" set "PY=%%~$PATH:P"
if not defined PY (
  echo No Python found. Start Neuron on this PC once ^(it unpacks its own small Python^), then run this again.
  echo.
  pause
  exit /b 1
)
"%PY%" "%~dp0activity.py" scan
echo.
pause
