@echo off
rem Fix-System-Tasks.bat - audit A90 (Nov 23). Double-click it once (Windows asks for admin rights). It moves the scripts that run as
rem SYSTEM out of C:\LocalAI\Tools (which every user may change) to C:\ProgramData\LocalAI\sys and points the tasks there.
rem Log: Fix-System-Tasks-Log.txt next to this file. Run it again after Set-GPUPower.ps1 or HW-Logger.ps1 change.
set "LB_FIXSYS=%~dp0Fix-System-Tasks.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -Wait -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-NoExit','-File',('\"' + $env:LB_FIXSYS + '\"'))"
