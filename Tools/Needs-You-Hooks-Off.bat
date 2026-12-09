@echo off
rem Turns off the kiosk "Needs You" alerts for Claude Code on this PC (takes the hooks out of your Claude settings, backup first).
python "%~dp0needs_you_hooks.py" --off
pause
