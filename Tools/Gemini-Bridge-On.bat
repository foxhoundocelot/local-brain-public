@echo off
rem Gemini-Bridge-On.bat - Dec 8. See Gemini-Bridge.ps1 for what it does.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Gemini-Bridge.ps1" -Action On
echo.
pause
