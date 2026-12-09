@echo off
rem Show-Keys-Password.bat - Dec 4 - on the Surface: shows the keys backup password saved by Save-Keys-Password.bat
rem (only when signed in to this Surface as you).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Show-Keys-Password.ps1"
pause
