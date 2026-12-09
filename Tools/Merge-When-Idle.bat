@echo off
rem Merge a git branch into Local-Brain when nothing is running (checks it first in a throw-away copy). Usage: Merge-When-Idle.bat <branch>
if "%~1"=="" ( echo Usage: Merge-When-Idle.bat ^<branch^> & pause & exit /b 1 )
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Merge-When-Idle.ps1" -Branch "%~1"
pause
