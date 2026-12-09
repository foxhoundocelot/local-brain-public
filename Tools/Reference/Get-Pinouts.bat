@echo off
setlocal
title Board pinouts for Local-Brain
echo.
echo  Downloads open board and module pinouts and adds them to Local-Brain's "Pinouts" library:
echo    ~650 CircuitPython boards, ~420 ESP32 and ~150 RP2040/RP2350 Arduino boards (many Waveshare),
echo    ~250 Raspberry Pi HATs + the 40-pin header, ~1,750 parts and breakout modules (Fritzing).
echo  Sources go to D:\LocalAI-Data\Pinouts\src. Run it again any time to pick up new boards.
echo.
set "VENV=D:\LocalAI-Data\ref-venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo  First run: making a small Python setup on D: ...
  python -m venv "%VENV%" || goto fail
  "%VENV%\Scripts\python.exe" -m pip install -q libzim || goto fail
)
"%VENV%\Scripts\python.exe" -c "import yaml" 2>nul || "%VENV%\Scripts\python.exe" -m pip install -q pyyaml || goto fail
"%VENV%\Scripts\python.exe" -I "%~dp0pinouts.py"
if errorlevel 1 goto fail
echo.
echo  All done. In Local-Brain pick the "Pinouts" library and ask, e.g.
echo    "How do I wire a BME280 to a Waveshare ESP32-C3-Zero, and what pins go in the code?"
pause
exit /b 0
:fail
echo.
echo  Something went wrong (see above). Running it again picks up where it stopped.
pause
exit /b 1
