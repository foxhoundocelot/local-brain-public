@echo off
rem Brainstem.bat - starts Brainstem, the off-site controller for Local-Brain. Double-click it (or its desktop shortcut).
rem It runs on the Python that comes with it (python\python-amd64.zip or -arm64, unpacked on first start), or on any
rem Python already on this PC. Nothing is installed into Windows.
setlocal
set "HERE=%~dp0"
set "ARCH=amd64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "ARCH=arm64"
set "PY=%HERE%python\%ARCH%\pythonw.exe"
set "BS_ZIP=%HERE%python\python-%ARCH%.zip"
set "BS_TO=%HERE%python\%ARCH%"
if exist "%PY%" goto run
if not exist "%BS_ZIP%" goto findpy
echo Unpacking Python for Brainstem, once...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Force -LiteralPath $env:BS_ZIP -DestinationPath $env:BS_TO"
if exist "%PY%" goto run
:findpy
set "PY="
for %%P in (pythonw.exe) do set "PY=%%~$PATH:P"
if defined PY goto run
echo.
echo Brainstem needs Python and none was found.
echo Get Brainstem-Setup.exe again (it carries Python), or install Python 3 from python.org.
pause
exit /b 1
:run
start "" "%PY%" "%HERE%brainstem.py"
