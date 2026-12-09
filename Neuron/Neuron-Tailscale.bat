@echo off
REM ==========================================================================
REM  Neuron-Tailscale.bat  -  lets a Neuron on a PC AWAY from home (off-site) work with Local-Brain, over Tailscale only.
REM  Double-click it on that PC (after Neuron-Setup.bat). It asks for admin, then:
REM    1. installs Tailscale if it is missing (from tailscale.com)
REM    2. signs this PC in to Tailscale (the owner's PCs: the SAME account as the hub; someone else's PC: the account the owner invited)
REM    3. checks it can reach Local-Brain (the hub) over Tailscale and, if needed, tells Neuron where it is (neuron.ini hub =)
REM    4. one firewall rule: this PC's AI engine ports open to Tailscale addresses only (100.64.0.0/10), nothing else
REM  Nothing is opened to the internet. Safe to run again. Neuron-Setup.bat runs it too when you say the PC is off-site.
REM  Log: Neuron-Tailscale-Log.txt next to this file.
REM ==========================================================================
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for admin rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
set "NTS_HERE=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText('%~f0'); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
echo.
if not defined NTS_NOPAUSE pause
exit /b

##PS-START
$ErrorActionPreference = 'Continue'
$Here = $env:NTS_HERE
$Log  = Join-Path $Here 'Neuron-Tailscale-Log.txt'
function Say($m, $c = 'White') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
$ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
$dst = 'C:\Neuron'
Say '== Neuron over Tailscale (for a PC away from home) ==' Magenta

# ---------------------------------------------------------------- 1. Tailscale installed?
if (Test-Path $ts) { Say '1. Tailscale is installed.' Green }
else {
  Say '1. Installing Tailscale (about a minute)...' Cyan
  $ok = $false
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    winget install --id Tailscale.Tailscale -e --silent --accept-package-agreements --accept-source-agreements | Out-Null
    $ok = Test-Path $ts
  }
  if (-not $ok) {
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    $url = if ($arch -eq 'ARM64') { 'https://pkgs.tailscale.com/stable/tailscale-setup-latest-arm64.msi' } else { 'https://pkgs.tailscale.com/stable/tailscale-setup-latest-amd64.msi' }
    $msi = Join-Path $env:TEMP 'tailscale-setup.msi'
    try {
      [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
      Invoke-WebRequest -Uri $url -OutFile $msi -UseBasicParsing
      $p = Start-Process msiexec.exe -ArgumentList '/i', ('"' + $msi + '"'), '/quiet', '/norestart', 'TS_UNATTENDEDMODE=always' -Wait -PassThru
      Remove-Item $msi -ErrorAction SilentlyContinue
      $ok = Test-Path $ts
      if (-not $ok) { Say ('   The installer stopped with code ' + $p.ExitCode) Red }
    } catch { Say ('   Download failed: ' + $_.Exception.Message) Red }
  }
  if (-not $ok) { Say '   Tailscale did not install. Install it by hand from tailscale.com/download, then run this again.' Red; return }
  Say '   Tailscale installed.' Green
}

# ---------------------------------------------------------------- 2. signed in?
function TsState { try { (& $ts status --json 2>$null | Out-String | ConvertFrom-Json) } catch { $null } }
$st = TsState
if ($st -and $st.BackendState -eq 'Running') { Say ('2. Tailscale is signed in. This PC: ' + (($st.Self.TailscaleIPs | Where-Object { $_ -match '\.' }) -join ', ')) Green }
else {
  Say '2. Signing in to Tailscale. A web page opens: sign in with the account the hub's owner invited to their Tailscale (the owner's own PCs: the same account as the hub).' Cyan
  Start-Process -FilePath $ts -ArgumentList 'up', '--unattended' -WindowStyle Hidden
  $opened = $false
  for ($i = 0; $i -lt 150; $i++) {
    Start-Sleep 2; $st = TsState
    if ($st -and $st.BackendState -eq 'Running') { break }
    if (-not $opened -and $st -and $st.AuthURL) { Start-Process $st.AuthURL; $opened = $true; Say ('   Sign-in page: ' + $st.AuthURL) White }
  }
  if (-not ($st -and $st.BackendState -eq 'Running')) { Say '   Not signed in yet (waited 5 minutes). Finish the sign-in page, then run this again.' Red; return }
  Say ('   Signed in. This PC: ' + (($st.Self.TailscaleIPs | Where-Object { $_ -match '\.' }) -join ', ')) Green
}

# ---------------------------------------------------------------- 3. can we reach Local-Brain over Tailscale?
Say '3. Looking for Local-Brain over Tailscale...' Cyan
$names = @()
foreach ($hj in @((Join-Path $dst 'hub.json'), (Join-Path $Here 'Neuron\hub.json'))) {
  try { $names += @((Get-Content $hj -Raw | ConvertFrom-Json).names) } catch { }
}
# the hub's own Tailscale entries (from Tailscale's device list): its name and 100.x address
foreach ($p in @($st.Peer.PSObject.Properties | ForEach-Object { $_.Value })) {
  $hn = ('' + $p.HostName).ToLower()
  if ($names -contains $hn) { $names += @(($p.TailscaleIPs | Where-Object { $_ -match '\.' })); if ($p.DNSName) { $names += ('' + $p.DNSName).TrimEnd('.') } }
}
$names = @($names | Where-Object { $_ } | ForEach-Object { ('' + $_).ToLower() } | Select-Object -Unique)
# (Dec 8: no built-in hub name any more: without hub.json the step below says it could not reach Local-Brain)
$found = ''
foreach ($n in $names) {
  try { $r = Invoke-RestMethod ('http://' + $n + ':8191/neuron/ping') -TimeoutSec 4; if ($r.v) { $found = $n; break } } catch { }
}
if (-not $found) {
  Say ('   Could not reach Local-Brain (tried ' + ($names -join ', ') + ').') Yellow
  Say '   Check: Tailscale is on at the hub, the hub has the Tailscale firewall rule (Tools\Phone-Full-Panel-On.bat on the hub),' Yellow
  Say '   and the Tailscale access rules allow your devices to reach the hub on port 8191. The rest of this still runs.' Yellow
} else {
  $ip = $null
  try { $ip = [Net.Dns]::GetHostAddresses($found) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1 } catch { }
  Say ("   Local-Brain answers at $found" + $(if ($ip) { " ($ip)" } else { '' })) Green
  $ini = Join-Path $dst 'neuron.ini'
  $isTs = "$ip" -match '^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.'
  if ($isTs -and (Test-Path $ini) -and -not (Select-String -Path $ini -Pattern '^\s*hub\s*=' -Quiet)) {
    $lines = Get-Content $ini
    $lines = foreach ($l in $lines) { $l; if ($l -match '^\[neuron\]') { "hub = $found" } }
    Set-Content -Path $ini -Encoding ASCII -Value $lines
    Say "   Told Neuron to use $found (neuron.ini hub = $found). Neuron reads it by itself, no restart needed." Green
  }
}

# ---------------------------------------------------------------- 4. firewall: the AI engine ports, Tailscale addresses only
$ports = @()
try {
  $prof = ''
  $m = Select-String -Path (Join-Path $dst 'neuron.ini') -Pattern '^\s*profile\s*=\s*(\S+)' -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($m) { $prof = $m.Matches[0].Groups[1].Value }
  if ($prof) { $ports = @((Get-Content (Join-Path $dst "profiles\$prof\profile.json") -Raw | ConvertFrom-Json).roles | ForEach-Object { [int]$_.port } | Where-Object { $_ -gt 0 }) }
} catch { }
if (-not $ports) { $ports = @(1234) }
$ports = @($ports | Select-Object -Unique)
$rn = 'Neuron - Tailscale (Local-Brain)'
Get-NetFirewallRule -DisplayName $rn -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $rn -Direction Inbound -Action Allow -Protocol TCP -LocalPort $ports -RemoteAddress 100.64.0.0/10 -Profile Any | Out-Null
Say ('4. Firewall: port ' + ($ports -join ', ') + ' open to Tailscale addresses only (100.64.0.0/10).') Green

Write-Host ''
Say '  DONE. On the hub, open the Neurons page: this PC shows up with a 100.x address (accept it if it asks).' Magenta
Say '  Keep Tailscale running on this PC (it starts with Windows by itself).' White
