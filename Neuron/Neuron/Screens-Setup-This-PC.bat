@echo off
rem Screens-Setup-This-PC.bat - Local-Brain Screens on THIS PC (Dec 9 2026). Double-click it. Windows asks once for admin.
rem   1 = set up (install Sunshine, lock it to the hub, give Neuron its login)   2 = remove the hub lock + login   3 = quit
setlocal
cd /d "%~dp0"
echo.
echo  Local-Brain Screens - this PC
echo  -----------------------------
echo   1. Set up Screens on this PC (or repair it)
echo   2. Take Screens off this PC (Sunshine stays installed; uninstall it in Windows Settings ^> Apps if you like)
echo   3. Quit
echo.
set /p CH=Type 1, 2 or 3 and press Enter: 
if "%CH%"=="1" set ACT=setup
if "%CH%"=="2" set ACT=remove
if not defined ACT goto :eof
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','\"%~dp0screens-setup.ps1\"','-Action','%ACT%','-NeuronUser','%USERNAME%'"
echo.
echo Done. The result is in "%~dp0logs\screens-setup.txt".
type "%~dp0logs\screens-setup.txt" 2>nul
echo.
pause
