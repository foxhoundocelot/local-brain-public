@echo off
rem Tells Local-Brain you added info to the cluster: looks through the intranet drop folder (N:\Intranet) and adds what is new
rem to the local web search. Drag files or folders onto this file to copy them into the drop folder first.
python "%~dp0intranet.py" --add %*
echo.
pause
