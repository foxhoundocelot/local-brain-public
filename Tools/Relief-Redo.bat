@echo off
rem Relief-Redo.bat - rebuild a building's walls with the shape method (Fable's relief_redo.py). Double-click it.
rem Results go to C:\LocalAI\Assets\Code\town_art\new\ (never over the live walls). Look at the *.overlay.jpg pictures first.
rem Not for shop fronts yet (awnings are not rebuilt).
setlocal
set "PY=D:\LocalAI-Tools\venv-relief\Scripts\python.exe"
set "RUN=%~dp0relief_run.py"
if not exist "%PY%" ( echo The relief Python is missing: %PY% & pause & exit /b 1 )
set /p SKIN=Building skin name (for example town_hall):
if "%SKIN%"=="" exit /b 0
set "SIDE=all"
set /p SIDE=Side - front, back, left, right or all [all]:
"%PY%" "%RUN%" relief %SKIN% %SIDE%
echo.
if errorlevel 1 ( echo Something failed - see above. ) else ( echo Done. Opening the results folder - check the overlay pictures. & start "" "C:\LocalAI\Assets\Code\town_art\new" )
echo.
set "INST=n"
set /p INST=Install these over the live walls now (old ones kept as .bak)? y/N:
if /i "%INST%"=="y" "%PY%" "%RUN%" install relief %SKIN% %SIDE%
pause
