@echo off
rem Fix-Neuron-PC.bat - "make this Neuron work" in one go, for a PC where you're not sure what was tried or left undone.
rem Asks for admin, then checks and fixes, in order:
rem   1. network: connection sharing off, no stuck 192.168.137.x address, network set to Private
rem   2. firewall: the allow rule for LM Studio (port 1234), and switches off any rule that BLOCKS LM Studio
rem      (Windows makes one if its "allow access?" pop-up was closed or cancelled - it beats the allow rule)
rem   3. LM Studio's server: restarted so it answers the network, not only this PC
rem   4. the profile's models: downloads any that are missing
rem   5. Neuron: newest copy from this stick, pointed at the Dell, started again
rem   6. a final check from both sides, with a plain list of what is still wrong (if anything)
rem Off-site PCs (Nov 25): if this PC is signed in to Tailscale it also gets the Tailscale firewall rule, and when the
rem Dell does not answer on the home network Neuron is pointed at the Dell's Tailscale name instead (never the home IP).
rem Safe to run again. Writes Fix-Neuron-Log.txt next to this file.
rem   Fix-Neuron-PC.bat                  uses this PC's profile (from C:\Neuron\neuron.ini)
rem   Fix-Neuron-PC.bat am5-5060-lmstudio  uses that profile
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs -ArgumentList ('%*' + ' ')" & exit /b)
set "FIX_ARGS=%*"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:FIXBAT='%~f0'; $s=[IO.File]::ReadAllText('%~f0'); iex ($s.Substring($s.IndexOf('#PS'+'START')))"
echo.
pause
exit /b

#PSSTART
$ErrorActionPreference = 'Continue'
$Here = Split-Path $env:FIXBAT
$Hub = '192.168.1.134'; $Port = 1234; $Dst = 'C:\Neuron'
$Log = Join-Path $Here 'Fix-Neuron-Log.txt'
$Problems = New-Object System.Collections.ArrayList
function Say($t, $c = 'Gray') { Write-Host $t -ForegroundColor $c; try { Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $t) } catch { } }
function Bad($t) { Say "   PROBLEM: $t" Red; [void]$Problems.Add($t) }
Say "=== Fix-Neuron-PC on $env:COMPUTERNAME ===" Cyan

# which profile
$ini = Join-Path $Dst 'neuron.ini'
$Prof = ('' + $env:FIX_ARGS).Trim()
if (-not $Prof -and (Test-Path $ini)) { $m = Select-String -Path $ini -Pattern '^\s*profile\s*=\s*(\S+)' | Select-Object -First 1; if ($m) { $Prof = $m.Matches[0].Groups[1].Value } }
$Models = @()
$pjf = Join-Path $Here "Neuron\profiles\$Prof\profile.json"
if ($Prof -and (Test-Path $pjf)) {
  $pj = Get-Content $pjf -Raw | ConvertFrom-Json
  foreach ($m in $pj.roles[0].models) { $Models += $(if ($m -is [string]) { $m } else { $m.id }) }
  if ($pj.roles[0].port) { $Port = [int]$pj.roles[0].port }
  $RunAdmin = [bool]$pj.run_as_admin
}
Say ("Profile: " + $(if ($Prof) { $Prof } else { 'unknown' }) + "   models: " + ($Models -join ', ') + "   port: $Port")

# --- MSI-style "everything as admin" (profile run_as_admin): LM Studio always starts as admin, even on a
# double-click (the same as ticking "Run this program as an administrator" in its Properties). Otherwise a
# double-clicked LM Studio (normal user) cannot join the one Neuron or the setup started as admin, and fails with
# error 0xc0000142. Also gives you full rights on its folders, so nothing is left owned by "admin only".
function Set-AdminMode {
  $layers = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers'
  New-Item -Path $layers -Force -ErrorAction SilentlyContinue | Out-Null
  $exes = @("$env:LOCALAPPDATA\Programs\LM Studio\LM Studio.exe", "$env:ProgramFiles\LM Studio\LM Studio.exe", "$env:USERPROFILE\.lmstudio\bin\lms.exe") | Where-Object { Test-Path $_ }
  foreach ($e in $exes) { Set-ItemProperty -Path $layers -Name $e -Value '~ RUNASADMIN' -ErrorAction SilentlyContinue }
  $me = "$env:USERDOMAIN\$env:USERNAME"
  foreach ($d in @("$env:USERPROFILE\.lmstudio\", 'D:\LMStudio', 'C:\Neuron', "$env:APPDATA\LM Studio")) {
    if (Test-Path $d) { & icacls $d /grant "${me}:(OI)(CI)F" /T /C /Q 2>&1 | Out-Null }
  }
  return $exes
}
# close Neuron while we work
try { Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8195/api/quit' -Body '{}' -ContentType 'application/json' -TimeoutSec 5 | Out-Null; Say 'Closed Neuron for now.' } catch { }

if ($RunAdmin) {
  Say '0. Admin mode (this PC runs LM Studio and Neuron as admin)...' Cyan
  Get-Process -Name 'LM Studio' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  $ex = Set-AdminMode
  if ($ex) { Say "   LM Studio now always starts as admin (also on a double-click): $($ex.Count) program(s) marked" Green } else { Bad 'LM Studio is not installed here. Run Reset-MSI-Clean.bat or Setup.bat.' }
  Say '   gave you full rights on LM Studio''s and Neuron''s folders' Green
}
# 1. network
Say '1. Network...' Cyan
try {
  $hn = New-Object -ComObject HNetCfg.HNetShare
  foreach ($c in $hn.EnumEveryConnection) { $cfg = $hn.INetSharingConfigurationForINetConnection.Invoke($c); if ($cfg.SharingEnabled) { $cfg.DisableSharing(); Say "   turned off connection sharing on '$($hn.NetConnectionProps.Invoke($c).Name)'" Yellow } }
} catch { }
$s = Get-Service icssvc -ErrorAction SilentlyContinue; if ($s -and $s.Status -eq 'Running') { Stop-Service icssvc -Force -ErrorAction SilentlyContinue; Say '   stopped Mobile Hotspot' Yellow }
foreach ($a in @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -like '192.168.137.*' -and $_.PrefixOrigin -ne 'Dhcp' })) {
  Say "   '$($a.InterfaceAlias)' was stuck on $($a.IPAddress): back to automatic" Yellow
  Remove-NetIPAddress -InterfaceIndex $a.InterfaceIndex -IPAddress $a.IPAddress -Confirm:$false -ErrorAction SilentlyContinue
  Set-NetIPInterface -InterfaceIndex $a.InterfaceIndex -Dhcp Enabled -ErrorAction SilentlyContinue
  Restart-NetAdapter -Name $a.InterfaceAlias -Confirm:$false -ErrorAction SilentlyContinue; Start-Sleep 12
}
foreach ($p in @(Get-NetConnectionProfile -ErrorAction SilentlyContinue)) {
  if ($p.NetworkCategory -eq 'Public') { Set-NetConnectionProfile -InterfaceIndex $p.InterfaceIndex -NetworkCategory Private -ErrorAction SilentlyContinue; Say "   '$($p.InterfaceAlias)' set to Private (was Public)" Yellow }
}
$myip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -like '192.168.1.*' } | Select-Object -First 1).IPAddress
$tsip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -match '^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.' } | Select-Object -First 1).IPAddress
if ($tsip) { Say "   this PC is $tsip on Tailscale" Green }
if ($myip) { Say "   this PC is $myip on the home network" Green }
elseif ($tsip) { Say '   no home-network address: treating this PC as off-site (Tailscale)' Yellow }
else { Bad 'No 192.168.1.x address and no Tailscale: is the network cable in (same switch as the Dell)? Off-site PC: run Neuron-Tailscale.bat.' }
# where the Dell answers: the home address first, then its Tailscale names (hub.json), never guessed from the internet
function Find-Hub {
  $cands = @($Hub)
  foreach ($hj in @((Join-Path $Dst 'hub.json'), (Join-Path $Here 'Neuron\hub.json'))) { try { $cands += @((Get-Content $hj -Raw -ErrorAction Stop | ConvertFrom-Json).names) } catch { } }
  if (-not ($cands -contains 'hub-pc')) { $cands += 'hub-pc' }
  # the Dell's 100.x address from Tailscale's own device list (works even when the name does not resolve)
  $tsx = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
  if (Test-Path $tsx) {
    try {
      $st = & $tsx status --json 2>$null | Out-String | ConvertFrom-Json
      foreach ($pr in @($st.Peer.PSObject.Properties | ForEach-Object { $_.Value })) {
        if ($cands -contains ('' + $pr.HostName).ToLower()) { $cands += @($pr.TailscaleIPs | Where-Object { $_ -match '\.' }) }
      }
    } catch { }
  }
  foreach ($n in @($cands | Where-Object { $_ } | ForEach-Object { ('' + $_).ToLower() } | Select-Object -Unique)) {
    # IPv4 only: Windows tries a name's IPv6 address first and the Dell's doors listen on IPv4, so that just times out
    $ips = @()
    if ($n -match '^\d+\.\d+\.\d+\.\d+$') { $ips = @($n) }
    else { try { $ips = @([Net.Dns]::GetHostAddresses($n) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | ForEach-Object { $_.ToString() }) } catch { } }
    foreach ($ip in $ips) {
      try { $r = Invoke-RestMethod -Uri "http://${ip}:8191/neuron/ping" -TimeoutSec 4; if ($r.v) { return $n } } catch { }
    }
  }
  return ''
}
$HubFound = Find-Hub
if ($HubFound -and $HubFound -ne $Hub) { Say "   the Dell answers over Tailscale at $HubFound (not on the home network)" Green; $Hub = $HubFound }

# 2. firewall
Say '2. Firewall...' Cyan
if (-not (Get-NetFirewallRule -DisplayName 'Neuron - LM Studio server' -ErrorAction SilentlyContinue)) {
  New-NetFirewallRule -DisplayName 'Neuron - LM Studio server' -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private | Out-Null
  Say "   added the allow rule for port $Port (Private network)" Yellow
} else { Enable-NetFirewallRule -DisplayName 'Neuron - LM Studio server' -ErrorAction SilentlyContinue; Say "   allow rule for port $Port is there" Green }
$blocks = @(Get-NetFirewallRule -Direction Inbound -Action Block -Enabled True -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -match 'LM ?Studio|^lms|llama' })
foreach ($r in $blocks) { Disable-NetFirewallRule -Name $r.Name -ErrorAction SilentlyContinue; Say "   switched off a rule that BLOCKED it: '$($r.DisplayName)'" Yellow }
if (-not $blocks) { Say '   no rule blocks LM Studio' Green }
if ($tsip) {
  $rn = 'Neuron - Tailscale (Local-Brain)'
  Get-NetFirewallRule -DisplayName $rn -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  New-NetFirewallRule -DisplayName $rn -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -RemoteAddress 100.64.0.0/10 -Profile Any | Out-Null
  Say "   Tailscale rule: port $Port open to Tailscale addresses only (100.64.0.0/10)" Green
}

# 3. LM Studio server on the network
Say '3. LM Studio server...' Cyan
$lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe'
if (-not (Test-Path $lms)) { Bad 'LM Studio is not set up on this PC (no lms tool). Run this PC''s Setup.bat from the stick.' }
else {
  & $lms daemon up 2>&1 | Out-Null
  & $lms server stop 2>&1 | Out-Null; Start-Sleep 2
  & $lms server start --bind 0.0.0.0 --port $Port 2>&1 | Out-Null; Start-Sleep 4
  $listen = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | ForEach-Object LocalAddress)
  if ($listen -contains '0.0.0.0' -or $listen -contains '::') { Say "   server listens on the network (port $Port)" Green }
  elseif ($listen) { Bad "The server only listens on $($listen -join ', '). In LM Studio: Developer > Settings > turn on 'Serve on Local Network', then run this again." }
  else { Bad "Nothing listens on port $Port. Open LM Studio once (finish any welcome screens), then run this again." }
}

# 4. models
if ((Test-Path $lms) -and $Models) {
  Say '4. Models...' Cyan
  $lmdir = Get-Item (Join-Path $env:USERPROFILE '.lmstudio') -Force -ErrorAction SilentlyContinue
  $where = if ($lmdir -and ($lmdir.Attributes -band [IO.FileAttributes]::ReparsePoint)) { "$($lmdir.Target)" } else { Join-Path $env:USERPROFILE '.lmstudio' }
  $drv = (Split-Path -Qualifier $where).TrimEnd(':')
  $free = (Get-PSDrive $drv -ErrorAction SilentlyContinue).Free
  Say ("   models live in $where ($drv`: has {0:N1} GB free)" -f ($free / 1GB))
  if ($drv -eq 'C' -and $free -lt 15GB) { Bad 'Models are on C: and C: is nearly full. Run Move-LMStudio-To-D.bat first, then this again.' }
  function HaveModel($x) {
    $n = [regex]::Escape(($x -split '/')[-1])
    if ((& $lms ls 2>&1 | Out-String) -match $n) { return $true }
    try { return [bool]((Invoke-RestMethod "http://127.0.0.1:$Port/v1/models" -TimeoutSec 6).data | Where-Object { $_.id -match $n }) } catch { return $false }
  }
  $missing = @()
  foreach ($x in $Models) { if (HaveModel $x) { Say "   [have]    $x" Green } else { Say "   [missing] $x" Yellow; $missing += $x } }
  foreach ($x in $missing) {
    Say "   downloading $x (several GB)..." Cyan
    & $lms get $x --yes
    if (HaveModel $x) { Say "   [added]   $x" Green } else { Bad "$x did not download (internet, or disk space on $drv`:?)." }
  }
  if (-not $missing) { Say '   every model the profile lists is here' Green }
}

# 5. Neuron from the stick
Say '5. Neuron...' Cyan
if (Test-Path (Join-Path $Here 'Neuron\neuron.py')) {
  & robocopy (Join-Path $Here 'Neuron') $Dst /E /XF neuron.ini /XD logs __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null
  Say "   newest Neuron copied to $Dst" Green
}
if (Test-Path $ini) {
  $t = @(Get-Content $ini)
  $set = @{ 'hub' = $Hub }; if ($Prof) { $set['profile'] = $Prof }
  foreach ($k in $set.Keys) {
    if ($t -match "^\s*$k\s*=") { $t = $t -replace "^\s*$k\s*=.*$", "$k = $($set[$k])" }
    else { $o = @(); foreach ($l in $t) { $o += $l; if ($l -match '^\s*\[neuron\]') { $o += "$k = $($set[$k])" } }; $t = $o }
  }
  [IO.File]::WriteAllLines($ini, [string[]]$t)
  Say ("   Neuron points at the Dell ($Hub)" + $(if ($HubFound -and $HubFound -ne '192.168.1.134') { ' over Tailscale' } else { '' })) Green
}
if ($RunAdmin) {
  # this PC runs Neuron as admin (LM Studio was started as admin by its setup): a "Neuron" task with highest
  # privileges starts it without a prompt; it also starts at sign-in if Neuron did before
  $startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Neuron.lnk'
  $old = Get-ScheduledTask -TaskName 'Neuron' -ErrorAction SilentlyContinue
  $atLogon = (Test-Path $startup) -or ($old -and $old.Triggers.Count)
  Remove-Item $startup -ErrorAction SilentlyContinue
  $who = "$env:USERDOMAIN\$env:USERNAME"
  $act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + "$Dst\Neuron.ps1" + '" -NoWindow')
  $set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
  $pri = New-ScheduledTaskPrincipal -UserId $who -LogonType Interactive -RunLevel Highest
  if ($atLogon) { Register-ScheduledTask -TaskName 'Neuron' -Action $act -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $who) -Principal $pri -Settings $set -Force | Out-Null }
  else { Register-ScheduledTask -TaskName 'Neuron' -Action $act -Principal $pri -Settings $set -Force | Out-Null }
  Say ('   Neuron runs as admin here, through the "Neuron" task (no prompt)' + $(if ($atLogon) { ', also at sign-in' } else { '' })) Green
}
if (Test-Path "$Dst\Neuron.bat") { Start-Process explorer.exe -ArgumentList "$Dst\Neuron.bat"; Say '   Neuron is starting' Green } else { Bad 'Neuron is not installed in C:\Neuron. Run this PC''s Setup.bat from the stick.' }

# 6. final checks
Say '6. Checking...' Cyan
try { $r = Invoke-RestMethod -Uri "http://${Hub}:8191/neuron/ping" -TimeoutSec 4; if ($r.v) { Say '   the Dell (Local-Brain) answers' Green } } catch { Bad "The Dell does not answer at ${Hub}:8191 ($($_.Exception.Message))." }
$chk = $(if ($myip) { $myip } else { $tsip })
if ($chk) {
  $myip = $chk
  try { $m = Invoke-RestMethod -Uri "http://${myip}:$Port/v1/models" -TimeoutSec 6; Say ("   LM Studio answers on $myip`:$Port - models: " + (($m.data | ForEach-Object id) -join ', ')) Green }
  catch { Bad "LM Studio does not answer on ${myip}:$Port, so the Dell can't reach it either." }
}
Say ''
if ($Problems.Count -eq 0) { Say 'ALL GOOD. In a few seconds this PC shows as ready on the Dell''s Neurons page.' Green }
else { Say "Still wrong ($($Problems.Count)):" Red; $Problems | ForEach-Object { Say "  - $_" Red }; Say 'Bring the stick to the Dell and tell Claude: it can read Fix-Neuron-Log.txt.' Yellow }
