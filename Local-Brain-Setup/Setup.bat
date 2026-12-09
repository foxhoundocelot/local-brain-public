@echo off
rem Setup.bat - Local-Brain setup. Run it from the folder (or USB stick) it came in. It looks at this PC first and asks
rem what this PC should be: Local-Brain (the hub), Neuron (a worker) or Cortex (storage). Admin is asked for only at the end.
rem   Setup.bat test    installs a TEST hub on ports 8290/8291 next to a real one (for trying an update safely)
cd /d "%~dp0"
if /i "%~1"=="test" (
  powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0setup\Setup.ps1" -Test
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0setup\Setup.ps1"
)
