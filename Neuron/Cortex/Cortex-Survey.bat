@echo off
rem Cortex-Survey.bat - READ-ONLY survey of this PC's drives for building Cortex. Changes nothing.
rem Asks for admin (drive temperatures and error counters need it). Result: Cortex-Survey-<PC>.txt next to this file.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Cortex-Survey.ps1"
echo.
pause
