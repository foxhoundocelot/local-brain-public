@echo off
rem Shows every part of every cluster PC (cards, igpu, cpu, unity, blender...): free, or held by which chat until when (Dec 3, part holds).
rem Reads the Callosum board only; changes nothing.
python "%~dp0callosum.py" free %*
echo.
pause
