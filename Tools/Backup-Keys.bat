@echo off
rem Backup-Keys.bat - makes an ENCRYPTED backup of C:\LocalAI\Keys on the Z440's mirror drive
rem (\\STORAGE-PC\AssetLibrary\_Keys-Backup) and on the Surface (Documents\Local-Brain Keys Backup, with Copy-Keys-To-USB.bat). You pick a password; it is never saved. Restore with Restore-Keys.bat.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Backup-Keys.ps1"
pause
