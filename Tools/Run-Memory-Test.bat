@echo off
:: Run-Memory-Test.bat - sets up Windows Memory Diagnostic to run on the next restart, then restarts.
:: Afterwards, double-click Memory-Test-Result.bat to see the result (it also saves it for Claude).
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'" & exit /b)
title Memory test setup
echo.
echo  Windows Memory Diagnostic - tests all the RAM before Windows starts.
echo.
echo  1 = Standard  (about 1-2 hours for 80 GB) - a good everyday check
echo  2 = Extended  (very thorough, can take 10+ hours for 80 GB) - run it overnight
echo.
choice /c 12 /m "Which test"
if errorlevel 2 (set MIX=extended) else (set MIX=basic)
bcdedit /set {memdiag} testmix %MIX% >nul 2>&1 || echo  (Could not pre-set the test type: press F1 on the blue test screen and pick it there.)
bcdedit /set {memdiag} passcount 1 >nul 2>&1
bcdedit /bootsequence {memdiag} >nul 2>&1
if errorlevel 1 (
  echo  Could not schedule it this way. Opening the normal Windows Memory Diagnostic instead...
  mdsched.exe
  exit /b
)
echo.
echo  The test is set for the next restart. PAUSE THE ASSET QUEUE in Local-Brain first.
echo  Windows starts again by itself when the test is done; then run Memory-Test-Result.bat.
echo.
choice /c YN /m "Restart now"
if errorlevel 2 (echo  OK - it runs the next time you restart. & pause & exit /b)
shutdown /r /t 5 /c "Restarting for the memory test"
