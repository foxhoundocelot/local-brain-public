@echo off
rem Restore-Keys.bat - opens the newest Keys backup (the one next to it, else the mirror drive) with its password and unpacks it into a NEW folder
rem C:\LocalAI\Keys-restored-<date>. C:\LocalAI\Keys itself is never overwritten.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Restore-Keys.ps1"
pause
