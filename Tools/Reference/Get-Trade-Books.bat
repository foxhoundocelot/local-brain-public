@echo off
setlocal
title Trade books for Local-Brain
echo.
echo  Downloads trade books to the cluster drive and packs them into one Kiwix book for the local web search:
echo    machining (Army TC 9-524, Navy Machinery Repairman, South Bend lathe, Starrett, Machinery's Handbook 1924...),
echo    carpentry (Navy Builder manuals, Cassell's, USDA Wood Handbook), smithing, welding, farming, livestock,
echo    poultry, bees, veterinary, canning, building - about 1,700 public-domain books, ~27 GB.
echo  Books: N:\Reference-Books     Kiwix book: N:\Intranet\localbrain_trade_books.zim
echo  The first run takes many hours (one book at a time, to be gentle on Survivor Library's small server).
echo  Closing the window is safe: run it again and it carries on.
echo.
set "VENV=D:\LocalAI-Data\ref-venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo  First run: making a small Python setup on D: ...
  python -m venv "%VENV%" || goto fail
  "%VENV%\Scripts\python.exe" -m pip install -q libzim || goto fail
)
"%VENV%\Scripts\python.exe" -c "import pypdf" 2>nul || "%VENV%\Scripts\python.exe" -m pip install -q pypdf || goto fail
set "EXTRA="
choice /c YN /n /m " Also download the trade Q&A sets (Stack Exchange woodworking, engineering, DIY, electronics, Arduino, 3D printing, mechanics + iFixit; 11 GB)? [Y/N] "
if not errorlevel 2 set "EXTRA=--kiwix"
echo.
"%VENV%\Scripts\python.exe" -I "%~dp0trades.py" --download --text --zim %EXTRA%
if errorlevel 1 goto fail
echo.
echo  All done. The local web picks up the new books within a few minutes (no restart).
pause
exit /b 0
:fail
echo.
echo  Something went wrong (see above). Running it again picks up where it stopped.
pause
exit /b 1
