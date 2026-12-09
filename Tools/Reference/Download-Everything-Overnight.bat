@echo off
setlocal
title Overnight downloads for Local-Brain
echo.
echo  Overnight: downloads every reference set, no questions asked.
echo    Window 1 (this one): MedlinePlus + NHS medicines -^> Library\Medical, Wikipedia plants with pictures -^> Library\Plants
echo    Window 2: big sets with pictures to the cluster drive (Intranet folder, searched live):
echo              full Wikipedia (127 GB), Wikipedia Medicine (1.9 GB), farming + livestock sets (6 GB)
echo  Needs about 135 GB free on the cluster drive. Closing a window is safe: run this again and it carries on.
echo.
set "ZIMDIR=N:\Intranet"
if not exist "N:\" set "ZIMDIR=\\STORAGE-PC\Cluster\Intranet"
if not exist "%ZIMDIR%\" (
  echo  Can't reach the cluster drive ^(%ZIMDIR%^). Is the Z440 on?
  goto fail
)
set "VENV=D:\LocalAI-Data\ref-venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo  First run: making a small Python setup on D: ...
  python -m venv "%VENV%" || goto fail
  "%VENV%\Scripts\python.exe" -m pip install -q libzim || goto fail
)
echo  Starting window 2 (big downloads to %ZIMDIR%) ...
start "Big downloads to the cluster drive" cmd /k ""%VENV%\Scripts\python.exe" -I "%~dp0ref_libraries.py" --wikimed --farm --wikipedia --zim-dir "%ZIMDIR%""
echo.
"%VENV%\Scripts\python.exe" -I "%~dp0ref_libraries.py" --medical --plants
if errorlevel 1 goto fail
echo.
echo  This window is done. Window 2 keeps going until the big sets are in (it says Done. at the end).
pause
exit /b 0
:fail
echo.
echo  Something went wrong (see above). Running it again picks up where it stopped.
pause
exit /b 1
