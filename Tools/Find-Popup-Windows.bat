@echo off
rem Find-Popup-Windows.bat - leave this open; every window that pops up is written to C:\LocalAI\Logs\popup-windows.txt
rem with the program that opened it. Close this window to stop. Then tell Claude to read that file.
title Popup window finder (close to stop)
python "%~dp0popup_spy.py" 14400
pause
