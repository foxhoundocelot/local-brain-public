@echo off
title Test ZIM library search
rem Test-ZIM-Search.bat (Nov 30): checks that Local-Brain can search inside Kiwix .zim files without the panel running.
rem Uses the NHS medicines .zim in D:\LocalAI-Data\Reference, or drop another (small) .zim onto this file.
rem Changes nothing: it works in a throw-away folder and deletes it at the end.
set "PY=%~dp0..\..\ComfyUI\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0..\tests\zim-library\t_zim_library.py" %1
set RC=%errorlevel%
echo.
if not "%RC%"=="0" (echo Something failed - see the FAIL lines above.) else (echo All good: .zim search works.)
pause
