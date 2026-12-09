@echo off
rem Install-HWLogger.bat (Nov 20) - starts C:\LocalAI\Tools\HW-Logger.ps1 at every Windows startup (as SYSTEM, before anyone logs in,
rem so a PC that hangs at the desktop is still logged) and starts it now. Logs and crash reports: C:\LocalAI\Logs\HW
rem It asks for admin once (say Yes).
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\LocalAI\Tools\HW-Logger.ps1 -Dir C:\LocalAI\Logs\HW';" ^
  "$t = New-ScheduledTaskTrigger -AtStartup;" ^
  "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1);" ^
  "Register-ScheduledTask -TaskName 'LocalAI HW Logger' -Action $a -Trigger $t -Settings $s -User 'SYSTEM' -RunLevel Highest -Force | Out-Null;" ^
  "Start-ScheduledTask -TaskName 'LocalAI HW Logger'; Start-Sleep 6;" ^
  "Get-ChildItem C:\LocalAI\Logs\HW | Format-Table Name, Length, LastWriteTime -AutoSize"
echo.
echo The hardware logger is running and starts with Windows from now on. Logs: C:\LocalAI\Logs\HW
pause
