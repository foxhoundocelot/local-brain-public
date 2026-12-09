@echo off
REM Phone-Full-Panel-On.bat - run on the HUB (the Dell). Lets your own Tailscale devices (phone, laptop, an off-site Neuron)
REM use the full Local-Brain panel and the Neuron door from anywhere - over Tailscale only, never the open internet.
REM   - firewall: port 8190 (panel) and 8191 (Neuron door) open to Tailscale addresses only (100.64.0.0/10)
REM   - tells Local-Brain to let Tailscale devices in (they type the owner PIN once; home network and internet stay refused)
REM Takes effect after the next Local-Brain restart (only when the cluster is idle). Safe to run again.
REM Undo: Phone-Full-Panel-Off.bat
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for admin rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$n='Local-Brain panel (Tailscale)'; $d='Local-Brain node door (Tailscale)';" ^
 "Get-NetFirewallRule -DisplayName $n,$d -ErrorAction SilentlyContinue | Remove-NetFirewallRule;" ^
 "New-NetFirewallRule -DisplayName $n -Direction Inbound -Protocol TCP -LocalPort 8190 -RemoteAddress 100.64.0.0/10 -Action Allow -Profile Any | Out-Null;" ^
 "New-NetFirewallRule -DisplayName $d -Direction Inbound -Protocol TCP -LocalPort 8191 -RemoteAddress 100.64.0.0/10 -Action Allow -Profile Any | Out-Null;" ^
 "Write-Host 'Firewall: ports 8190 and 8191 open to Tailscale addresses only (100.64.0.0/10).' -ForegroundColor Green;" ^
 "try { $r = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8190/api/panel_away' -Body (@{on=$true} | ConvertTo-Json) -ContentType 'application/json' -TimeoutSec 10; Write-Host $r.message -ForegroundColor Green }" ^
 "catch { Write-Host 'Local-Brain is not running (or too old), so the setting is not saved yet. Start Local-Brain and run this again.' -ForegroundColor Yellow }"
echo.
echo Then on the phone (Tailscale on, Wi-Fi off): open http://hub-pc:8190 and type the owner PIN.
pause
