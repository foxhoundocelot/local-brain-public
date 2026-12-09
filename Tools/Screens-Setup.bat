@echo off
rem Screens-Setup.bat - on the HUB PC: Local-Brain Screens (Parsec-style remote desktop for the cluster PCs), Dec 9 2026.
rem Double-click it and pick a number. Talks to Local-Brain on this PC only, with the key in Keys\screens.json.
rem   1 Install / update the gateway (moonlight-web-stream, pinned version, SHA-256 checked) into C:\LocalAI\Screens\gateway
rem   2 Turn Screens on / off            3 Allow a phone or Brainstem laptop to open Screens
rem   4 Open this PC's firewall for Screens (home network + Tailscale only; asks Windows for admin)
rem   5 HTTPS for away from home (Tailscale certificate)      6 STOP ALL screens now
setlocal
set "SC_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:SC_SELF); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
echo.
pause
exit /b

##PS-START
$ErrorActionPreference = 'Stop'
$root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent (Split-Path -Parent $env:SC_SELF) }
$port = 8190
try { $site = Get-Content (Join-Path $root 'Panel\site.json') -Raw | ConvertFrom-Json; if ($site.panel.port) { $port = [int]$site.panel.port } } catch {}
$keyFile = Join-Path $root 'Keys\screens.json'
if (-not (Test-Path $keyFile)) { Write-Host 'Local-Brain has not made its Screens key yet: it needs the Screens part and one restart.' -ForegroundColor Red; return }
$h = @{ 'X-LB-Local' = ((Get-Content $keyFile -Raw | ConvertFrom-Json).local) }
$u = "http://127.0.0.1:$port/api/x/screens/admin"
function Post($body) { Invoke-RestMethod -Uri $u -Method Post -Headers $h -ContentType 'application/json' -Body ($body | ConvertTo-Json) -TimeoutSec 60 }
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Install-Gateway($s) {
  $pins = Get-Content (Join-Path $root 'Panel\screens-pins.json') -Raw | ConvertFrom-Json
  $p = $pins.gateway
  Write-Host "Getting moonlight-web-stream $($p.tag) from GitHub ($($p.repo))..." -ForegroundColor Cyan
  $rel = Invoke-RestMethod -UseBasicParsing -Headers @{ 'User-Agent' = 'Local-Brain-Screens' } "https://api.github.com/repos/$($p.repo)/releases/tags/$($p.tag)"
  $asset = $rel.assets | Where-Object { $_.name -match $p.windows_asset } | Select-Object -First 1
  if (-not $asset) { throw "No Windows download in $($p.tag) (files: $(($rel.assets | ForEach-Object name) -join ', '))." }
  $want = ''
  if ($p.windows_sha256) { $want = $p.windows_sha256.ToLower() } elseif ($asset.digest -match '^sha256:([0-9a-f]{64})$') { $want = $Matches[1] }
  if (-not $want) { throw 'No SHA-256 to check the download against.' }
  $tmp = Join-Path $env:TEMP $asset.name
  Invoke-WebRequest -UseBasicParsing -Headers @{ 'User-Agent' = 'Local-Brain-Screens' } $asset.browser_download_url -OutFile $tmp
  $got = (Get-FileHash $tmp -Algorithm SHA256).Hash.ToLower()
  if ($got -ne $want) { Remove-Item $tmp; throw "The download does not match its SHA-256 ($got). Thrown away." }
  Write-Host "Checked: SHA-256 $got" -ForegroundColor Green
  $dir = $s.gw_dir
  if (Test-Path $dir) { Post @{ action = 'off' } | Out-Null; Start-Sleep 2; Remove-Item (Join-Path $dir '*') -Recurse -Force -Exclude 'server' }
  New-Item -ItemType Directory -Force $dir | Out-Null
  Expand-Archive $tmp -DestinationPath $dir -Force; Remove-Item $tmp
  Add-Content (Join-Path $root 'Logs\screens.log') "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  gateway $($p.tag) installed ($($asset.name), sha256 $got)" -Encoding UTF8
  Write-Host "Unpacked into $dir" -ForegroundColor Green
  $r = Post @{ action = 'on' }; $r = Post @{ action = 'restart' }
  if ($r.gateway) { Write-Host 'Gateway running. Screens is ON.' -ForegroundColor Green } else { Write-Host ('Gateway not running: ' + $r.error) -ForegroundColor Yellow }
}

function Open-Firewall($s) {
  $exe = Get-ChildItem $s.gw_dir -Recurse -Include 'web-server.exe', 'moonlight-web.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
  $ports = "$($s.door_port),$($s.tls_port)"; $rtc = "$($s.rtc_ports[0])-$($s.rtc_ports[1])"
  $cmd = "Get-NetFirewallRule -DisplayName 'Local-Brain Screens door*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule; " +
         "New-NetFirewallRule -DisplayName 'Local-Brain Screens door' -Direction Inbound -Action Allow -Protocol TCP -LocalPort $ports -RemoteAddress LocalSubnet,100.64.0.0/10 -Profile Any | Out-Null; " +
         "New-NetFirewallRule -DisplayName 'Local-Brain Screens door (video)' -Direction Inbound -Action Allow -Protocol UDP -LocalPort $rtc -RemoteAddress LocalSubnet,100.64.0.0/10 -Profile Any " + $(if ($exe) { "-Program '$($exe.FullName)'" } else { '' }) + " | Out-Null"
  Start-Process powershell.exe -Verb RunAs -Wait -ArgumentList '-NoProfile', '-Command', $cmd
  Write-Host "Firewall: TCP $ports and UDP $rtc open to the home network and Tailscale only." -ForegroundColor Green
}

function Get-Cert($s) {
  $ts = Get-Command tailscale -ErrorAction SilentlyContinue
  if (-not $ts) { $ts = Get-Item "$env:ProgramFiles\Tailscale\tailscale.exe" -ErrorAction SilentlyContinue }
  if (-not $ts) { Write-Host 'Tailscale is not installed on this PC.' -ForegroundColor Red; return }
  $exe = if ($ts.Source) { $ts.Source } else { $ts.FullName }
  $name = ((& $exe status --json | ConvertFrom-Json).Self.DNSName).TrimEnd('.')
  if (-not $name) { Write-Host 'Tailscale gave no name for this PC (is it signed in?).' -ForegroundColor Red; return }
  New-Item -ItemType Directory -Force $s.tls_dir | Out-Null
  & $exe cert --cert-file (Join-Path $s.tls_dir 'cert.pem') --key-file (Join-Path $s.tls_dir 'key.pem') $name
  if ($LASTEXITCODE -ne 0) { Write-Host 'Tailscale refused. In the Tailscale admin page: DNS > turn on MagicDNS and HTTPS Certificates, then try again.' -ForegroundColor Yellow; return }
  Set-Content (Join-Path $s.tls_dir 'host.txt') $name -Encoding ASCII
  $r = Post @{ action = 'restart' }
  Write-Host "HTTPS ready: https://$($name):$($s.tls_port) (the certificate lasts 90 days: run this again when the Screens tab says so)." -ForegroundColor Green
}

while ($true) {
  try { $s = Invoke-RestMethod -Uri $u -Headers $h -TimeoutSec 10 }
  catch { Write-Host 'Local-Brain did not answer (is it running, with the Screens part?).' -ForegroundColor Red; Write-Host $_.Exception.Message; return }
  Write-Host ''
  Write-Host 'Local-Brain Screens (on this hub)' -ForegroundColor Cyan
  Write-Host ('  Screens is ' + $(if ($s.on) { 'ON' } else { 'off' }) + '.  Gateway: ' + $(if (-not $s.gateway.installed) { 'not installed' } elseif ($s.gateway.running) { 'running' } else { 'stopped ' + $s.gateway.error }) +
              '.  HTTPS for away: ' + $(if ($s.tls) { $s.tls_host } else { 'not set up' }))
  Write-Host ''
  Write-Host '  1. Install or update the gateway (needed once)'
  Write-Host ('  2. Turn Screens ' + $(if ($s.on) { 'OFF' } else { 'ON' }))
  Write-Host '  3. Allow a phone or Brainstem laptop to open Screens'
  Write-Host '  4. Open this PC''s firewall for Screens (home network + Tailscale only)'
  Write-Host '  5. HTTPS for away from home (Tailscale certificate)'
  Write-Host '  6. STOP ALL screens now'
  $c = (Read-Host 'Type a number, or press Enter to finish').Trim()
  if (-not $c) { return }
  try {
    switch ($c) {
      '1' { Install-Gateway $s }
      '2' { $r = Post @{ action = $(if ($s.on) { 'off' } else { 'on' }) }; Write-Host ('Screens is now ' + $(if ($r.on) { 'ON' } else { 'off' }) + '.') -ForegroundColor Green }
      '3' {
        $d = @($s.devices)
        if (-not $d.Count) { Write-Host '  No paired phones or laptops yet (Neurons page > Phone app > Add a phone).'; break }
        for ($i = 0; $i -lt $d.Count; $i++) { Write-Host ('  {0}. {1,-28} {2}' -f ($i + 1), $d[$i].name, $(if ($d[$i].allowed) { 'MAY open Screens' } else { 'may not' })) }
        $n = (Read-Host 'Number of the device to switch (Enter = none)').Trim()
        if ($n -match '^\d+$' -and [int]$n -ge 1 -and [int]$n -le $d.Count) {
          $x = $d[[int]$n - 1]; $want = -not $x.allowed
          if ((Read-Host ("{0} '{1}' open the cluster PCs' screens (and use their mouse and keyboard)? (Y/N)" -f $(if ($want) { 'Let' } else { 'Stop' }), $x.name)) -match '^[Yy]') {
            $r = Post @{ action = 'allow'; device = $x.id; allow = $want }; Write-Host $(if ($r.allowed) { 'Allowed.' } else { 'Not allowed any more.' }) -ForegroundColor Green }
        }
      }
      '4' { Open-Firewall $s }
      '5' { Get-Cert $s }
      '6' { $r = Post @{ action = 'stop_all' }; Write-Host ("Stopped. $($r.ended) screen(s) closed.") -ForegroundColor Green }
      default { Write-Host 'Not one of the choices.' -ForegroundColor Yellow }
    }
  } catch { Write-Host ('Did not work: ' + $_.Exception.Message) -ForegroundColor Red }
}
