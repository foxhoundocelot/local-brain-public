@echo off
rem Panel-AutoStart-On.bat - opens the control panel by itself each time you log in to Windows.
rem (Launch-All still starts the AI programs at login; this only adds the panel window.)
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup')+'\LocalAI Panel.lnk'); $s.TargetPath='C:\LocalAI\Panel\Start-Panel.bat'; $s.WindowStyle=7; $s.Save()"
echo The panel will now open at login. Run Panel-AutoStart-Off to undo.
timeout /t 5
