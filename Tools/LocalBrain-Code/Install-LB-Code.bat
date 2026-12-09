@echo off
rem Installs Local-Brain Code (VS Code + Continue on the local AI) into D:\LocalAI-Tools\lb-code. Safe to run again.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-LB-Code.ps1"
pause
