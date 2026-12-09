@echo off
rem Install-HardwareLog-AutoStart.bat - run once (it asks for admin).
rem Makes the Windows task "LocalAI-HardwareMonitor" that starts LibreHardwareMonitor with admin rights
rem at every logon, so Local-Brain gets real CPU temperatures for both Xeons without asking you each time.
rem Local-Brain's Services page (Hardware monitor > Start) also uses this task.
setlocal
set "EXE=%~dp0LibreHardwareMonitor\LibreHardwareMonitor.exe"
set "TASK=LocalAI-HardwareMonitor"

net session >nul 2>&1
if errorlevel 1 (
  echo Asking for admin rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

if not exist "%EXE%" (
  echo LibreHardwareMonitor is not in %~dp0LibreHardwareMonitor.
  echo Run Setup-HardwareLog.ps1 in this folder first, then this again.
  pause
  exit /b 1
)

echo Making the task %TASK% (starts at logon, with admin rights)...
schtasks /create /tn "%TASK%" /tr "\"%EXE%\"" /sc onlogon /rl highest /it /f /delay 0000:30
if errorlevel 1 (
  echo Could not make the task. Take a photo of this window for Claude.
  pause
  exit /b 1
)

echo Starting it now...
schtasks /run /tn "%TASK%"
echo.
echo Done. LibreHardwareMonitor sits in the tray. In its Options menu make sure
echo "Log Sensors" is ticked (that's what Local-Brain reads).
echo Local-Brain shows the Xeon temperatures within a minute.
echo.
pause
