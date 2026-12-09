@echo off
rem Unblock-1660.bat - undo Block-1660.bat (only once the 1660 riser is replaced). Removes CUDA_VISIBLE_DEVICES,
rem CUDA_DEVICE_ORDER and LB_BLOCKED_CARDS from the PC's settings.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
echo This lets programs use the GTX 1660 again. Only do this once its riser is replaced.
choice /m "Unblock the 1660"
if errorlevel 2 exit /b
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "foreach ($n in 'CUDA_VISIBLE_DEVICES','CUDA_DEVICE_ORDER','LB_BLOCKED_CARDS') { [Environment]::SetEnvironmentVariable($n, $null, 'Machine') };" ^
  "Write-Host 'Unblocked. Restart Local-Brain (when idle) and reboot for everything else.' -ForegroundColor Yellow"
pause
