@echo off
rem Connect-Drives - one window: on the Z440 set the assetuser password, on other PCs connect N: (Cluster) and S: (Asset Library)
rem Nov 22 b: on the Z440 the window needs admin - ask for it here (Windows' Yes/No box), and keep any error visible.
if /i "%COMPUTERNAME%"=="STORAGE-PC" (
  net session >nul 2>&1 || (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
  )
)
powershell -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0Connect-Drives.ps1"
if errorlevel 1 pause
