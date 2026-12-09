@echo off
rem Starts the background asset sync (Dell -> Z440 asset library). Safe to run twice: a second copy just exits.
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\LocalAI\Tools\Sync-Assets.ps1" -Watch
echo Asset sync started in the background. Log: C:\LocalAI\Logs\Asset-Sync-Log.txt
timeout /t 5
