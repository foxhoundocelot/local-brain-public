@echo off
REM Install-NodeDoor.bat - lets Neurons (other PCs on your home network) reach Local-Brain's node door.
REM Adds two Windows Firewall rules for port 8191 (TCP heartbeats, UDP network search), HOME (Private) network only.
REM Only the node door listens there; the rest of Local-Brain (port 8190) stays on this PC. Run once. Safe to run again.
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for admin rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$n='Local-Brain node door';" ^
 "Get-NetFirewallRule -DisplayName $n -ErrorAction SilentlyContinue | Remove-NetFirewallRule;" ^
 "New-NetFirewallRule -DisplayName $n -Direction Inbound -Protocol TCP -LocalPort 8191 -Action Allow -Profile Private | Out-Null;" ^
 "New-NetFirewallRule -DisplayName $n -Direction Inbound -Protocol UDP -LocalPort 8191 -Action Allow -Profile Private | Out-Null;" ^
 "Write-Host 'Firewall: port 8191 open on the home (Private) network only.' -ForegroundColor Green;" ^
 "$pub = Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' -and $_.IPv4Connectivity -ne 'Disconnected' };" ^
 "foreach ($c in $pub) {" ^
 "  Write-Host ('This PC calls the network ' + $c.Name + ' (' + $c.InterfaceAlias + ') Public, so the rule does not apply there.') -ForegroundColor Yellow;" ^
 "  $a = Read-Host 'It is your home network: set it to Private? (Y/N)';" ^
 "  if ($a -match '^[Yy]') { Set-NetConnectionProfile -InterfaceIndex $c.InterfaceIndex -NetworkCategory Private; Write-Host 'Set to Private.' -ForegroundColor Green } }"
echo.
echo Done. Local-Brain's Neurons page shows the node door and any nodes that link up.
pause
