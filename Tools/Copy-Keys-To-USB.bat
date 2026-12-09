@echo off
rem Copy-Keys-To-USB.bat - on the Surface (Documents\Local-Brain Keys Backup): copies the newest ENCRYPTED Keys backup and the
rem restore files onto a USB stick (into <stick>:\Local-Brain Keys Backup) and checks the copy. No password needed for this.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Copy-Keys-To-USB.ps1"
pause
