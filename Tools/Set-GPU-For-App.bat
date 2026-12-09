@echo off
rem Which graphics card Windows gives one program (Dec 3). Run on the PC where the program runs.
rem   Set-GPU-For-App.bat "D:\Builds\KC\KC.exe" igpu     (or: high, a card word like 2060, windows = take the choice off)
rem   Set-GPU-For-App.bat "D:\Builds\KC\KC.exe"          shows what is set
if "%~1"=="" (echo Drag a program's .exe onto this file to see its card choice, or run:  Set-GPU-For-App.bat "path\app.exe" igpu ^| high ^| 2060 ^| windows & pause & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Set-GPU-For-App.ps1" -Exe "%~1" -Card "%~2"
echo.
pause
