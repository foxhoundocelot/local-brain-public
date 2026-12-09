@echo off
rem Builds Local-Brain.exe (its own window app) into D:\Tools\lb-desktop\dist. Needs the build venv in D:\Tools\lb-desktop\venv
rem (made once; see the top of Tools\desktop\build_exe.py). Takes about a minute.
cd /d "%~dp0desktop"
python build_exe.py
echo.
pause
