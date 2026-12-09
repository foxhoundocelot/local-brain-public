@echo off
rem Panel-AutoStart-Off.bat - stops the control panel opening by itself at login.
powershell -NoProfile -Command "Remove-Item ([Environment]::GetFolderPath('Startup')+'\LocalAI Panel.lnk') -ErrorAction SilentlyContinue"
echo The panel no longer opens at login.
timeout /t 5
