@echo off
rem Hide-Archive-Window.bat - the 4 AM "Local-Brain Claude Archive" scheduled task opens a black cmd window.
rem This makes it run through Run-Hidden.vbs (no window). Same job, same time.
schtasks /Change /TN "Local-Brain Claude Archive" /TR "wscript.exe \"C:\LocalAI\Tools\Run-Hidden.vbs\" \"%USERPROFILE%\.claude\archive\nightly.bat\""
if errorlevel 1 (echo Could not change it. & pause & exit /b 1)
echo Done: the nightly archive now runs with no window.
pause
