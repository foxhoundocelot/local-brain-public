# screens-setup.ps1 - one-time Local-Brain Screens setup on this PC (Dec 9 2026). Run by Screens-Setup-This-PC.bat, which
# asks Windows for admin. Never run by Local-Brain itself (Neuron refuses admin work on purpose).
#  setup : 1. finds the hub's addresses (hub.json / neuron.ini)  2. installs Sunshine (version pinned in screens-pins.json,
#          file checked against its SHA-256)  3. locks Sunshine down: its own web page answers this PC only, no UPnP, a new
#          random login for Neuron  4. Windows Firewall: Sunshine's own "allow everyone" rules off, one rule that lets in
#          ONLY the hub  5. writes logs\screens-credential.json (readable by this PC's admins, SYSTEM and the Neuron user)
#  remove: takes the firewall rule and the login away (Sunshine itself stays; uninstall it in Settings > Apps).
param([ValidateSet('setup', 'remove')][string]$Action = 'setup', [string]$NeuronUser = '')
$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Logs = Join-Path $Here 'logs'; New-Item -ItemType Directory -Force $Logs | Out-Null
$Out = Join-Path $Logs 'screens-setup.txt'
$Rule = 'Local-Brain Screens (hub only)'
"Local-Brain Screens setup, $(Get-Date -Format 'yyyy-MM-dd HH:mm')" | Set-Content $Out -Encoding UTF8
function Say($m) { Write-Host $m; Add-Content $Out $m -Encoding UTF8 }
function Stop-Here($m) { Say ''; Say "STOPPED: $m"; Start-Sleep 4; exit 1 }

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { Stop-Here 'This needs admin. Start it with Screens-Setup-This-PC.bat (it asks Windows).' }

if ($Action -eq 'remove') {
  Get-NetFirewallRule -DisplayName "$Rule*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  Remove-Item (Join-Path $Logs 'screens-credential.json') -ErrorAction SilentlyContinue
  Remove-Item (Join-Path $Logs 'screens-setup.json') -ErrorAction SilentlyContinue
  Say '1. The hub-only firewall rule and the Neuron login are gone. Local-Brain can no longer open this screen.'
  Say '   Sunshine is still installed (Windows Settings > Apps > Sunshine to uninstall it).'
  exit 0
}

# ---- 1. the hub's addresses (only home-network or Tailscale ones)
function Is-Private($ip) {
  $b = $ip.GetAddressBytes(); if ($b.Length -ne 4) { return $false }
  return ($b[0] -eq 10) -or ($b[0] -eq 192 -and $b[1] -eq 168) -or ($b[0] -eq 172 -and $b[1] -ge 16 -and $b[1] -le 31) -or ($b[0] -eq 100 -and $b[1] -ge 64 -and $b[1] -le 127)
}
$names = @()
try { $names += (Get-Content (Join-Path $Here 'hub.json') -Raw | ConvertFrom-Json).names } catch { }
try { $ini = Get-Content (Join-Path $Here 'neuron.ini') -ErrorAction Stop; foreach ($l in $ini) { if ($l -match '^\s*hub\s*=\s*(.+)$') { $names += ($Matches[1] -split '[,;\s]+') } } } catch { }
$hub = @()
foreach ($n in ($names | Where-Object { $_ } | Select-Object -Unique)) {
  try { foreach ($a in [System.Net.Dns]::GetHostAddresses($n)) { if (Is-Private $a) { $hub += $a.IPAddressToString } } } catch { }
}
$hub = @($hub | Select-Object -Unique)
if (-not $hub.Count) { Stop-Here 'Could not find the hub''s address. Is this PC''s Neuron linked to Local-Brain (its window says "linked")?' }
Say "1. Hub address(es): $($hub -join ', ')"

# ---- 2. Sunshine (pinned version, checked file)
$exe = Join-Path $env:ProgramFiles 'Sunshine\sunshine.exe'
if (-not (Test-Path $exe)) {
  $pins = Get-Content (Join-Path $Here 'screens-pins.json') -Raw | ConvertFrom-Json
  $p = $pins.sunshine
  Say "2. Getting Sunshine $($p.tag) from GitHub ($($p.repo))..."
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  $rel = Invoke-RestMethod -UseBasicParsing -Headers @{ 'User-Agent' = 'Local-Brain-Screens' } "https://api.github.com/repos/$($p.repo)/releases/tags/$($p.tag)"
  $asset = $rel.assets | Where-Object { $_.name -match $p.windows_asset } | Select-Object -First 1
  if (-not $asset) { Stop-Here "No Windows installer found in Sunshine $($p.tag)." }
  $want = ''
  if ($p.windows_sha256) { $want = $p.windows_sha256.ToLower() }
  elseif ($asset.digest -match '^sha256:([0-9a-f]{64})$') { $want = $Matches[1] }
  if (-not $want) { Stop-Here 'No SHA-256 to check the download against (screens-pins.json has none and GitHub gave none).' }
  $file = Join-Path $env:TEMP $asset.name
  Invoke-WebRequest -UseBasicParsing -Headers @{ 'User-Agent' = 'Local-Brain-Screens' } $asset.browser_download_url -OutFile $file
  $got = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
  if ($got -ne $want) { Remove-Item $file -ErrorAction SilentlyContinue; Stop-Here "The download does not match its SHA-256 ($got). Thrown away." }
  Say "   Checked: SHA-256 $got"
  Say '   Installing (quietly, about a minute)...'
  if ($file -like '*.msi') { $pr = Start-Process msiexec.exe -Wait -PassThru -ArgumentList '/i', "`"$file`"", '/qn', '/norestart' }
  else { $pr = Start-Process $file -Wait -PassThru -ArgumentList '/S' }
  Remove-Item $file -ErrorAction SilentlyContinue
  if (-not (Test-Path $exe)) { Stop-Here "The Sunshine installer finished (code $($pr.ExitCode)) but $exe is not there." }
  Add-Content (Join-Path $Logs 'screens-setup-hash.txt') "$($asset.name) $got" -Encoding UTF8
} else { Say "2. Sunshine is already installed ($exe)" }

# ---- 3. lock Sunshine down + a new login for Neuron
$conf = Join-Path $env:ProgramFiles 'Sunshine\config\sunshine.conf'
New-Item -ItemType Directory -Force (Split-Path $conf) | Out-Null
$want = [ordered]@{ origin_web_ui_allowed = 'pc'; upnp = 'disabled'; address_family = 'ipv4'; lan_encryption_mode = '1' }
$lines = @(); if (Test-Path $conf) { $lines = @(Get-Content $conf) }
$lines = @($lines | Where-Object { $k = ($_ -split '=', 2)[0].Trim(); -not $want.Contains($k) })
foreach ($k in $want.Keys) { $lines += "$k = $($want[$k])" }
Set-Content $conf $lines -Encoding ASCII
$user = 'lbneuron'
$bytes = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$pass = [Convert]::ToBase64String($bytes) -replace '[+/=]', 'x'
$svc = Get-Service -Name 'SunshineService', 'sunshinesvc' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($svc) { Stop-Service $svc.Name -Force -ErrorAction SilentlyContinue }
Get-Process sunshine -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
& $exe --creds $user $pass | Out-Null
$credFile = Join-Path $Logs 'screens-credential.json'
@{ user = $user; pass = $pass; made = (Get-Date -Format 'yyyy-MM-dd HH:mm') } | ConvertTo-Json | Set-Content $credFile -Encoding UTF8
$acl = New-Object Security.AccessControl.FileSecurity
$acl.SetAccessRuleProtection($true, $false)
foreach ($who in @('NT AUTHORITY\SYSTEM', 'BUILTIN\Administrators', $NeuronUser) | Where-Object { $_ }) {
  try { $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule($who, 'Read,Write', 'Allow'))) } catch { Say "   (could not add $who to the login file's access list)" }
}
Set-Acl $credFile $acl
if ($svc) { Start-Service $svc.Name } else { Start-Process $exe -WindowStyle Hidden }
Say '3. Sunshine locked down: its web page answers this PC only, no UPnP, new login for Neuron'

# ---- 4. firewall: only the hub
netsh advfirewall firewall delete rule name=Sunshine | Out-Null
Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like '*Sunshine*' -and $_.DisplayName -notlike 'Local-Brain*' -and $_.Direction -eq 'Inbound' } | Disable-NetFirewallRule
Get-NetFirewallRule -DisplayName "$Rule*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "$Rule TCP" -Direction Inbound -Action Allow -Program $exe -Protocol TCP -RemoteAddress $hub -Profile Any | Out-Null
New-NetFirewallRule -DisplayName "$Rule UDP" -Direction Inbound -Action Allow -Program $exe -Protocol UDP -RemoteAddress $hub -Profile Any | Out-Null
Say "4. Firewall: Sunshine answers only $($hub -join ', ')"

@{ firewall = 'locked'; hub = $hub; at = (Get-Date -Format 'yyyy-MM-dd HH:mm') } | ConvertTo-Json | Set-Content (Join-Path $Logs 'screens-setup.json') -Encoding UTF8
Say ''
Say 'Done. In about a minute this PC shows "Ready to connect" on the Screens tab in Local-Brain.'
Say 'No monitor on this PC? Plug a dummy HDMI plug into its card, or the stream may be black.'
