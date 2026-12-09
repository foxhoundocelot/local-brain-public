@echo off
rem Blender-Bridge-Test.bat - Dec 9. See Blender-Bridge.ps1 for what it does.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Blender-Bridge.ps1" -Action Test
echo.
pause
