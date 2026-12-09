@echo off
setlocal
title Reference libraries for Local-Brain
echo.
echo  Downloads free reference sets for Local-Brain's search:
echo    Medical  - MedlinePlus health topics + NHS medicines A-Z   -^> C:\LocalAI\Library\Medical
echo    Plants   - Wikipedia edible / medicinal / poisonous plants and fungi, with pictures   -^> C:\LocalAI\Library\Plants
echo    Extras   - big .zim sets with pictures for Kiwix and the local web search   -^> D:\LocalAI-Data\Reference
echo  Run it again any time: it refreshes and picks up where it stopped.
echo.
set "VENV=D:\LocalAI-Data\ref-venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo  First run: making a small Python setup on D: ...
  python -m venv "%VENV%" || goto fail
  "%VENV%\Scripts\python.exe" -m pip install -q libzim || goto fail
)
set "EXTRA="
choice /c YN /n /m " Also download Wikipedia Medicine with pictures (1.9 GB)? [Y/N] "
if not errorlevel 2 set "EXTRA=%EXTRA% --wikimed"
choice /c YN /n /m " Also download the farming + livestock sets (crops, soil, animals, bees, preserving; 6 GB)? [Y/N] "
if not errorlevel 2 set "EXTRA=%EXTRA% --farm"
echo.
echo  The plant part takes about an hour the first time (Wikipedia only allows slow downloads).
echo.
"%VENV%\Scripts\python.exe" -I "%~dp0ref_libraries.py" --medical --plants %EXTRA%
if errorlevel 1 goto fail
echo.
echo  All done. Local-Brain - Library: "Medical" and "Plants" are there.
echo  Word search works now; meaning search fills in over the next hours in the background.
pause
exit /b 0
:fail
echo.
echo  Something went wrong (see above). Running it again picks up where it stopped.
pause
exit /b 1
