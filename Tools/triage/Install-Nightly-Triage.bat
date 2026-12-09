@echo off
rem Install-Nightly-Triage.bat - runs the overnight check every morning at 6:30 (Windows Task Scheduler, task "Local-Brain Nightly Triage").
rem Run it once. To remove it again: Remove-Nightly-Triage.bat. Reads only; changes nothing on the cluster.
schtasks /Create /F /SC DAILY /ST 06:30 /TN "Local-Brain Nightly Triage" /TR "python \"%~dp0nightly_triage.py\" --hours 24"
if errorlevel 1 (echo Could not add the task. & pause & exit /b 1)
echo.
echo Done. Every morning at 6:30 the list lands in %~dp0..\..\Logs\triage\latest.md
pause
