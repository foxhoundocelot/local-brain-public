@echo off
rem Try the modular Local-Brain (branch modular-core) WITHOUT touching the live one: a demo panel with its own data in
rem D:\LB-Sandbox\<style>, on its own port, opened in Local-Brain.exe (its own window). Close this black window to stop it.
rem Nothing here changes C:\LocalAI, the live panel (8190), the queue or the cluster PCs.
cd /d "%~dp0"
echo.
echo   Which size of setup?
echo     1 = Solo    (one PC)               port 8391
echo     2 = Home    (+ helper PCs, NAS)    port 8392
echo     3 = Studio  (everything)           port 8393
echo.
set /p pick=  Type 1, 2 or 3 and press Enter:
set style=solo& set port=8391
if "%pick%"=="2" set style=home& set port=8392
if "%pick%"=="3" set style=studio& set port=8393
start "" /b python sandbox_panel.py %style%
timeout /t 6 /nobreak >nul
if exist "D:\Tools\lb-desktop\dist\Local-Brain.exe" (start "" "D:\Tools\lb-desktop\dist\Local-Brain.exe" --root "%~dp0.." --port %port%) else (start "" http://127.0.0.1:%port%)
echo.
echo   Sandbox Local-Brain (%style%) is running on port %port%. Looks: bottom of the page list (Plain dark / Plain white / ...).
echo   Close this window to stop it.
pause >nul
