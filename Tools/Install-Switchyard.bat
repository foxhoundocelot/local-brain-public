@echo off
rem Install-Switchyard.bat - installs NVIDIA's Switchyard model router once (needs the internet; afterwards it runs offline).
rem Double-click it. Log: C:\LocalAI\Logs\install-switchyard.log
setlocal
set LOG=C:\LocalAI\Logs\install-switchyard.log
set UV=%USERPROFILE%\.local\bin\uv.exe
if not exist "%UV%" set UV=uv
echo Installing Switchyard (Python 3.12 is fetched automatically if needed)...
echo ===== %date% %time% ===== > "%LOG%"
rem 0.3.0 dropped the command-line tool from the Python package, so pin the last 0.2 release that has it
"%UV%" tool install --force --python 3.12 "nemo-switchyard[cli,server]<0.3" >> "%LOG%" 2>&1
echo ----- where it went >> "%LOG%"
dir "%USERPROFILE%\.local\bin\switchyard*.exe" >> "%LOG%" 2>&1
echo ----- help >> "%LOG%"
"%USERPROFILE%\.local\bin\switchyard.exe" --help >> "%LOG%" 2>&1
"%USERPROFILE%\.local\bin\switchyard.exe" serve --help >> "%LOG%" 2>&1
if exist "%USERPROFILE%\.local\bin\switchyard.exe" (
  echo DONE >> "%LOG%"
  echo.
  echo Switchyard is installed. In Local-Brain pick the chat choice "Switchyard router" to use it.
) else (
  echo FAILED >> "%LOG%"
  echo.
  echo It did not install - Switchyard may not have a Windows build yet. Tell Claude; the log is in C:\LocalAI\Logs\install-switchyard.log
  echo "Local first" in Local-Brain does the same job without it.
)
pause
