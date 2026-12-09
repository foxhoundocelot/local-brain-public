@echo off
title Local-Brain: Gmail + Google Calendar for the status panel
rem Saves your Gmail app password and calendar secret address on this PC only (Keys\google-feed.json). Nothing is shown on screen.
python "%~dp0google_feed_setup.py"
pause
