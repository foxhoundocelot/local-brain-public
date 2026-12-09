@echo off
REM ==========================================================================
REM  LocalBrain-Install.bat  -  adds this PC to Owner's Local-Brain as a helper PC (a Neuron). No typed commands.
REM  LocalBrain-Setup.exe is this file plus the Neuron package; the .exe unpacks to C:\Neuron-Setup and runs this.
REM  It also works from an unzipped LocalBrain-Setup folder (double-click it there).
REM  What it does (asks once for admin):
REM    1. looks for Local-Brain (the Dell, HUB-PC, node door 8191): at home, or over Tailscale
REM    2. not found = this PC is away from home: Neuron-Setup installs Tailscale and opens its sign-in page
REM    3. Neuron-Setup.bat: LM Studio, the chat model, firewall (home network / Tailscale only), Neuron in C:\Neuron,
REM       starts at sign-in
REM    4. waits until Neuron reaches Local-Brain and shows the PC name + pairing code to tell Owner
REM  Nothing secret is in here: hub.json (names), hub_pub.json (the hub's PUBLIC key). Owner still accepts the PC
REM  on Local-Brain's Neurons page and checks the code matches.
REM  Test without changing anything:  LocalBrain-Install.bat /dryrun   (or set LB_DRYRUN=1 before running the .exe)
REM  Log: LocalBrain-Install-Log.txt in the setup folder.
REM ==========================================================================
setlocal
set "LB_SELF=%~f0"
set "LB_HERE=%~dp0"
if /i "%~1"=="/dryrun" set "LB_DRYRUN=1"
if /i "%~1"=="/go" set "LB_STAGE=2"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:LB_SELF); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
if "%LB_STAGE%"=="2" if not defined LB_DRYRUN ( echo. & pause )
exit /b

##PS-START
$ErrorActionPreference = 'Continue'
$Here = $env:LB_HERE
$Dry  = [bool]$env:LB_DRYRUN
function IsAdmin { ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) }

# ---------------------------------------------------------------- stage 1: unpack (from the .exe) and ask for admin
if ($env:LB_STAGE -ne '2') {
  $setup = $null
  if (Test-Path (Join-Path $Here 'Neuron\neuron.py')) { $setup = $Here }
  else {
    $zip = Join-Path $Here 'neuron-package.zip'
    if (-not (Test-Path $zip)) { Write-Host 'The Neuron package is missing next to this file. Get LocalBrain-Setup.exe again from Owner.' -ForegroundColor Red; Read-Host 'Press Enter to close'; return }
    $tries = @('C:\Neuron-Setup', (Join-Path $env:LOCALAPPDATA 'Neuron-Setup'))
    if ($env:LB_UNPACK_TO) { $tries = @($env:LB_UNPACK_TO) }        # tests only
    foreach ($d in $tries) {
      try {
        Write-Host "Unpacking to $d ..." -ForegroundColor Cyan
        New-Item -ItemType Directory -Force $d -ErrorAction Stop | Out-Null
        Expand-Archive -Path $zip -DestinationPath $d -Force -ErrorAction Stop
        Copy-Item $env:LB_SELF (Join-Path $d 'LocalBrain-Install.bat') -Force -ErrorAction Stop
        $ht = Join-Path $Here 'LocalBrain-Setup-HowTo.txt'; if (Test-Path $ht) { Copy-Item $ht $d -Force }
        $setup = $d.TrimEnd('\') + '\'; break
      } catch { Write-Host ("   could not use $d : " + $_.Exception.Message) -ForegroundColor Yellow }
    }
    if (-not $setup) { Write-Host 'Could not unpack the setup files.' -ForegroundColor Red; Read-Host 'Press Enter to close'; return }
  }
  $bat = Join-Path $setup 'LocalBrain-Install.bat'
  if ($Dry -or (IsAdmin)) { & cmd.exe /c ('"' + $bat + '" /go'); return }
  Write-Host 'Asking Windows for admin rights (say Yes)...' -ForegroundColor Cyan
  try { Start-Process cmd.exe -ArgumentList ('/c ""' + $bat + '" /go"') -Verb RunAs -Wait -ErrorAction Stop }
  catch { Write-Host 'Admin rights were refused, so nothing was installed. Double-click LocalBrain-Setup again and say Yes.' -ForegroundColor Red; Read-Host 'Press Enter to close' }
  return
}

# ---------------------------------------------------------------- stage 2 (admin): find Local-Brain, set up, join
$Log = Join-Path $Here 'LocalBrain-Install-Log.txt'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
Write-Host ''
Write-Host '  LOCAL-BRAIN SETUP  -  add this PC to Owner''s Local-Brain as a helper' -ForegroundColor Magenta
Write-Host '  -----------------------------------------------------------------------' -ForegroundColor Magenta
Write-Host '  This installs: LM Studio (free AI engine), one AI model (about 6 GB download), the Neuron app'
Write-Host '  (C:\Neuron, starts when you sign in) and, if this PC is away from Owner''s house, Tailscale.'
Write-Host '  Local-Brain can then send this PC AI jobs while it is on. Close Neuron any time to stop that.'
Write-Host ''
if ($Dry) { Say 'DRY RUN: nothing is installed or changed.' Yellow }
elseif (-not (IsAdmin)) { Say 'This part needs admin rights. Double-click LocalBrain-Setup again and say Yes.' Red; return }
Say ("PC: $env:COMPUTERNAME   setup folder: $Here") Cyan

# 1. where is Local-Brain?
$names = @()
try { $names += @((Get-Content (Join-Path $Here 'Neuron\hub.json') -Raw | ConvertFrom-Json).names) } catch { }
$names += @('hub-pc', '192.168.1.134')
$names = @($names | Where-Object { $_ } | ForEach-Object { ('' + $_).ToLower() } | Select-Object -Unique)
Say ('1. Looking for Local-Brain (' + ($names -join ', ') + ')...') Cyan
# IPv4 only (names can resolve to IPv6 first and time out), home addresses before Tailscale (100.x) ones
function IsTs($ip) { "$ip" -match '^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.' }
$cands = @()
foreach ($n in $names) {
  if ($n -match '^\d+\.\d+\.\d+\.\d+$') { $cands += [pscustomobject]@{ name = $n; ip = $n } }
  else { try { foreach ($a in ([Net.Dns]::GetHostAddresses($n) | Where-Object { $_.AddressFamily -eq 'InterNetwork' })) { $cands += [pscustomobject]@{ name = $n; ip = '' + $a } } } catch { } }
}
$seen = @{}
$cands = @(@($cands | Where-Object { -not (IsTs $_.ip) }) + @($cands | Where-Object { IsTs $_.ip }) | Where-Object { if ($seen[$_.ip]) { $false } else { $seen[$_.ip] = 1; $true } })
$found = ''; $foundIp = ''
foreach ($c in $cands) {
  try { $r = Invoke-RestMethod ('http://' + $c.ip + ':8191/neuron/ping') -TimeoutSec 3; if ($r) { $found = $c.name; $foundIp = $c.ip; break } } catch { }
}
$viaTs = IsTs $foundIp
if ($found -and -not $viaTs) { $away = 'N'; Say "   Found it at $found ($foundIp): this PC is on Owner's home network." Green }
elseif ($found) { $away = 'Y'; Say "   Found it over Tailscale at $found ($foundIp): set up as an away-from-home PC." Green }
else {
  $away = 'Y'
  Say '   Not found on this network: this PC is AWAY from home. Tailscale gets set up so it can reach Local-Brain safely.' Yellow
  Say '   (When the Tailscale sign-in page opens, sign in with the account Owner invited you with.)' Yellow
}

# 2. which profile: this PC's own, if Owner made one; else the guest profile (one small model)
$prof = 'guest-lmstudio'
foreach ($d in (Get-ChildItem (Join-Path $Here 'Neuron\profiles') -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -notlike '_*' })) {
  try { $pj = Get-Content (Join-Path $d.FullName 'profile.json') -Raw | ConvertFrom-Json; if ($pj.match_hostname -and $pj.match_hostname -ieq $env:COMPUTERNAME) { $prof = $d.Name } } catch { }
}
Say "2. Profile: $prof" Cyan

if ($Dry) {
  Say ('DRY RUN: would now run Neuron-Setup.bat ' + $prof + '  (away from home: ' + $away + ', start at sign-in: Y)') Yellow
  foreach ($f in @('Neuron-Setup.bat', 'Neuron-Tailscale.bat', 'Fix-Neuron-PC.bat', 'Neuron\neuron.py', 'Neuron\Neuron.bat', 'Neuron\hub.json', 'Neuron\hub_pub.json', "Neuron\profiles\$prof\profile.json")) {
    $ok = Test-Path (Join-Path $Here $f)
    Say ('   ' + $(if ($ok) { 'ok       ' } else { 'MISSING  ' }) + $f) $(if ($ok) { 'Green' } else { 'Red' })
  }
  $py = @(Get-ChildItem (Join-Path $Here 'Neuron\python') -Filter 'python-*.zip' -ErrorAction SilentlyContinue | ForEach-Object Name)
  Say ('   Python for Neuron: ' + $(if ($py) { $py -join ', ' } else { 'not packed (Neuron downloads it on first start)' })) Gray
  Say 'DRY RUN done.' Yellow
  return
}

# 3. the real setup (the same script as Owner's own PCs, answers filled in)
Say '3. Setting up (LM Studio, model, firewall, Neuron). LM Studio may open its welcome screens: click through them, skip any model it offers.' Cyan
$env:NEURON_AWAY = $away; $env:NEURON_AUTOSTART = 'Y'; $env:NEURON_NOPAUSE = '1'; $env:NTS_NOPAUSE = '1'
& cmd.exe /c ('"' + (Join-Path $Here 'Neuron-Setup.bat') + '" ' + $prof)
Remove-Item Env:NEURON_AWAY, Env:NEURON_AUTOSTART, Env:NEURON_NOPAUSE, Env:NTS_NOPAUSE -ErrorAction SilentlyContinue

# 4. did Neuron reach Local-Brain?
Say '4. Waiting for Neuron to reach Local-Brain (up to 3 minutes)...' Cyan
$port = 8195
try { $m = Select-String -Path 'C:\Neuron\neuron.ini' -Pattern '^\s*ui_port\s*=\s*(\d+)' | Select-Object -First 1; if ($m) { $port = [int]$m.Matches[0].Groups[1].Value } } catch { }
$st = $null
for ($i = 0; $i -lt 90; $i++) {
  try { $st = Invoke-RestMethod "http://127.0.0.1:$port/api/state" -TimeoutSec 3 } catch { $st = $null }
  if ($st -and $st.hub.state -in @('linked', 'waiting')) { break }
  Start-Sleep 2
}
Write-Host ''
if ($st -and $st.hub.state -in @('linked', 'waiting')) {
  $code = '' + $st.hub.pair.code
  Say ('  JOINED. Neuron reached Local-Brain (' + $st.hub.addr + ').') Green
  Say ('  Tell Owner:  PC name ' + $st.name + $(if ($code) { "   pairing code $code" } else { '' })) White
  if ($st.hub.state -eq 'waiting') { Say '  Owner now clicks Accept for this PC on Local-Brain''s Neurons page (only if he sees the same code).' White }
  else { Say '  Local-Brain took it in. Owner should still check the PC name and code on his Neurons page.' White }
} else {
  Say '  Neuron is installed but has not reached Local-Brain yet.' Yellow
  if ($st -and $st.hub.error) { Say ('  Neuron says: ' + $st.hub.error) Yellow }
  Say '  Check: Tailscale is on and signed in (away from home), the PC is online. Then double-click Fix-Neuron-PC.bat' Yellow
  Say "  in $Here, or send Owner LocalBrain-Install-Log.txt and Neuron-Setup-Log.txt from that folder." Yellow
}
Say '  The Neuron window (Desktop shortcut "Neuron") shows this PC''s status.' Gray
