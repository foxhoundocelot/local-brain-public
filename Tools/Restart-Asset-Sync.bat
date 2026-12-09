@echo off
rem Restart-Asset-Sync.bat - written by Claude (Nov 15 2026). Stops the background asset sync and starts it again,
rem so a changed Tools\Sync-Assets.ps1 (e.g. the new Unity Inbox pass) takes effect without logging out.
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object { $_.CommandLine -like '*Sync-Assets.ps1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; Write-Host ('stopped old sync, pid ' + $_.ProcessId) }"
timeout /t 2 >nul
call "C:\LocalAI\Tools\Start-Asset-Sync.bat"
