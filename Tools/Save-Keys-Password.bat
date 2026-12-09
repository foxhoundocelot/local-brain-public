@echo off
rem Save-Keys-Password.bat - Dec 4 - on the Surface: type the keys backup password once; it is checked against the newest
rem backup here and kept LOCKED to your Windows sign-in on this PC. Show it again with Show-Keys-Password.bat.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Save-Keys-Password.ps1"
pause
