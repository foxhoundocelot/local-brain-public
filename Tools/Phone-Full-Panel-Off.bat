@echo off
REM Phone-Full-Panel-Off.bat - run on the HUB. Undoes Phone-Full-Panel-On.bat: the full panel is for this PC only again
REM (the phone app's own door, port 8193, is not touched). Takes effect after the next Local-Brain restart.
REM The Neuron door rule for Tailscale (8191) is kept, so an off-site Neuron keeps working; remove it in Windows Firewall if not wanted.
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for admin rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "Get-NetFirewallRule -DisplayName 'Local-Brain panel (Tailscale)' -ErrorAction SilentlyContinue | Remove-NetFirewallRule;" ^
 "Write-Host 'Firewall: the panel rule for Tailscale is gone.' -ForegroundColor Green;" ^
 "try { $r = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8190/api/panel_away' -Body (@{on=$false} | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 10; Write-Host $r.message -ForegroundColor Green }" ^
 "catch { Write-Host 'Local-Brain is not running, so the setting is not changed. Start Local-Brain and run this again.' -ForegroundColor Yellow }"
pause
