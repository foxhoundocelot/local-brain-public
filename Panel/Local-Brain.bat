@echo off
rem Local-Brain: starts the local AI programs (hidden - no PowerShell windows) and opens the control panel.
rem Safe to run twice: anything already running is left alone.
powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\LocalAI\Panel\Start-Panel.ps1" -StartAll
