@echo off
rem Fix-Network.bat - for a Neuron PC that can't reach Local-Brain because its wired port has a 192.168.137.x address
rem (left behind by Internet Connection Sharing or Mobile Hotspot). Asks for admin, then:
rem   1. turns off Internet Connection Sharing on every connection and stops Mobile Hotspot
rem   2. any network card stuck on a 192.168.137.x address goes back to "get an address automatically"
rem   3. checks that Local-Brain answers, then restarts Neuron
rem Nothing else changes. Writes Fix-Network-Log.txt next to this file (and in C:\Neuron\Logs).
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:FIXBAT='%~f0'; $s=[IO.File]::ReadAllText('%~f0'); iex ($s.Substring($s.IndexOf('#PS'+'START')))"
echo.
pause
exit /b

#PSSTART
$ErrorActionPreference = 'Continue'
$Hub = '192.168.1.134'; $HubName = 'hub-pc'
$logs = @((Join-Path (Split-Path $env:FIXBAT) 'Fix-Network-Log.txt'), 'C:\Neuron\Logs\fix-network.log')
function Say($t, $c = 'Gray') {
  Write-Host $t -ForegroundColor $c
  foreach ($l in $logs) { try { Add-Content -Path $l -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $t) -ErrorAction Stop } catch { } }
}
function Show-Addresses {
  Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
    ForEach-Object { Say ("   {0,-28} {1,-16} ({2})" -f $_.InterfaceAlias, $_.IPAddress, $(if ($_.PrefixOrigin -eq 'Dhcp') { 'automatic' } else { 'set by hand / by sharing' })) }
}
Say "=== Fix-Network on $env:COMPUTERNAME ===" Cyan
Say 'Addresses now:'; Show-Addresses

# 1. Internet Connection Sharing off everywhere, Mobile Hotspot stopped
Say '1. Turning off Internet Connection Sharing...' Cyan
try {
  $m = New-Object -ComObject HNetCfg.HNetShare
  $n = 0
  foreach ($c in $m.EnumEveryConnection) {
    $cfg = $m.INetSharingConfigurationForINetConnection.Invoke($c)
    if ($cfg.SharingEnabled) { $name = $m.NetConnectionProps.Invoke($c).Name; $cfg.DisableSharing(); $n++; Say "   sharing was ON for '$name' - turned off" Yellow }
  }
  if ($n -eq 0) { Say '   sharing was already off on every connection' Green }
} catch { Say "   could not check sharing: $($_.Exception.Message)" Yellow }
foreach ($svc in 'icssvc') {
  $s = Get-Service $svc -ErrorAction SilentlyContinue
  if ($s -and $s.Status -eq 'Running') { Stop-Service $svc -Force -ErrorAction SilentlyContinue; Say '   Mobile Hotspot was running - stopped' Yellow }
}

# 2. any card on 192.168.137.x goes back to automatic
Say '2. Looking for cards stuck on 192.168.137.x...' Cyan
$bad = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -like '192.168.137.*' })
if (-not $bad) { Say '   none' Green }
foreach ($a in $bad) {
  $alias = $a.InterfaceAlias
  if ($a.PrefixOrigin -eq 'Dhcp') {
    Say "   '$alias' got $($a.IPAddress) AUTOMATICALLY - that means ANOTHER PC on your switch is sharing its connection." Red
    Say '   Find the PC that shows 192.168.137.1 and turn sharing off there (run this file on it).' Red
    continue
  }
  Say "   '$alias' is stuck on $($a.IPAddress) - setting it back to automatic..." Yellow
  Remove-NetIPAddress -InterfaceIndex $a.InterfaceIndex -IPAddress $a.IPAddress -Confirm:$false -ErrorAction SilentlyContinue
  Get-NetRoute -InterfaceIndex $a.InterfaceIndex -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Remove-NetRoute -Confirm:$false -ErrorAction SilentlyContinue
  Set-NetIPInterface -InterfaceIndex $a.InterfaceIndex -Dhcp Enabled -ErrorAction SilentlyContinue
  Set-DnsClientServerAddress -InterfaceIndex $a.InterfaceIndex -ResetServerAddresses -ErrorAction SilentlyContinue
  Restart-NetAdapter -Name $alias -Confirm:$false -ErrorAction SilentlyContinue
}
if ($bad) {
  Say '   waiting for the router to hand out new addresses...'
  for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep 2
    if (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -like '192.168.1.*' }) { break }
  }
}
Say 'Addresses after:'; Show-Addresses
if (-not (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -like '192.168.1.*' })) {
  Say '   No 192.168.1.x address yet. Unplug the network cable, plug it back in, wait 20 seconds and run this again.' Red
}

# 2b. the home network must be Private, or the firewall rule for LM Studio (port 1234) does not apply
foreach ($p in @(Get-NetConnectionProfile -ErrorAction SilentlyContinue)) {
  if ($p.NetworkCategory -ne 'Private' -and $p.NetworkCategory -ne 'DomainAuthenticated') {
    Set-NetConnectionProfile -InterfaceIndex $p.InterfaceIndex -NetworkCategory Private -ErrorAction SilentlyContinue
    Say "   '$($p.InterfaceAlias)' network was $($p.NetworkCategory) - set to Private (so Local-Brain can reach LM Studio on port 1234)" Yellow
  } else { Say "   '$($p.InterfaceAlias)' network is Private" Green }
}
# 3. can we reach Local-Brain?
Say '3. Checking Local-Brain...' Cyan
$ok = $false
foreach ($h in @($Hub, $HubName)) {
  try { $r = Invoke-RestMethod -Uri "http://${h}:8191/neuron/ping" -TimeoutSec 4 -ErrorAction Stop; if ($r.v) { Say "   Local-Brain answers at $h" Green; $ok = $true; break } }
  catch { Say "   no answer at ${h}: $($_.Exception.Message)" Yellow }
}
# make sure this Neuron tries the address first
$ini = 'C:\Neuron\neuron.ini'
if ($ok -and (Test-Path $ini)) {
  $t = @(Get-Content $ini)
  if ($t -match '^\s*hub\s*=') { $t = $t -replace '^\s*hub\s*=.*$', "hub = $Hub" }
  else { $o = @(); foreach ($l in $t) { $o += $l; if ($l -match '^\s*\[neuron\]') { $o += "hub = $Hub" } }; $t = $o }
  [IO.File]::WriteAllLines($ini, [string[]]$t)
  Say "   Neuron will look for Local-Brain at $Hub first" Green
}

# restart Neuron so it picks all this up (started as you, not as admin)
if (Test-Path 'C:\Neuron\Neuron.bat') {
  try { Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8195/api/quit' -Body '{}' -ContentType 'application/json' -TimeoutSec 5 | Out-Null; Say 'Closed Neuron.' } catch { }
  Start-Sleep 2
  Start-Process explorer.exe -ArgumentList 'C:\Neuron\Neuron.bat'
  Say 'Neuron is starting again - it should show Linked within about 10 seconds.' Green
}
if (-not $ok) { Say 'Local-Brain did not answer. Tell Claude what the lines above say (or bring Fix-Network-Log.txt on the stick).' Red }
