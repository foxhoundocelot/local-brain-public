@echo off
rem Turns on the kiosk "Needs You" alerts for Claude Code on this PC (adds hooks to your Claude settings, backup first).
python "%~dp0needs_you_hooks.py"
pause
