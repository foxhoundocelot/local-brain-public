# Gemini-Bridge.ps1 - Dec 8. Setup / On / Off / Status for the Gemini Web review bridge (Tools\gemini_bridge).
# Used by Gemini-Bridge-Setup.bat, Gemini-Bridge-On.bat, Gemini-Bridge-Off.bat. Plain words for the owner.
#   Setup : makes the bridge's own Python venv (D:\LocalAI-venvs\gemini-bridge, or Tools\gemini_bridge\.venv without a D: drive),
#           installs mcp + uvicorn, runs the self-check and the tests.
#   On    : starts the bridge on 127.0.0.1:8197, opens a Tailscale Funnel (https port 8443) to it, copies the Gemini URL.
#           Keep this window open: when the bridge stops (Off, or 2 h with no calls) the Funnel is closed too.
#   Off   : stops the bridge and closes the Funnel.
param([ValidateSet('Setup', 'On', 'Off', 'Status')][string]$Action = 'Status', [string]$Root = '')
$ErrorActionPreference = 'Continue'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path            # ...\Tools (live folder or a worktree)
if (-not $Root) { $Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { 'C:\LocalAI' } }
$env:LOCALAI_ROOT = $Root
$Bridge = Join-Path $Here 'gemini_bridge\bridge.py'
$Cfg = Join-Path $Root 'Keys\gemini-bridge.json'
$PidFile = Join-Path $Root 'Keys\gemini-bridge.pid'
$OutFile = Join-Path $Root 'Keys\gemini-bridge.out.txt'      # holds the secret URL: kept in Keys on purpose
$ErrFile = Join-Path $Root 'Logs\gemini-bridge-errors.txt'
$FunnelPort = 8443
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c }
function Stop-Here($m) { Write-Host ''; Write-Host $m -ForegroundColor Red; exit 1 }

function Find-Venv {
  foreach ($d in @('D:\LocalAI-venvs\gemini-bridge', (Join-Path $Here 'gemini_bridge\.venv'))) {
    $py = Join-Path $d 'Scripts\python.exe'; if (Test-Path $py) { return $py }
  }
  return $null
}
function Find-BasePython {
  $c = Get-Command py -ErrorAction SilentlyContinue
  if ($c) { & py -3.11 -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { return ,@('py', '-3.11') } }
  if (Test-Path 'C:\Program Files\Python311\python.exe') { return ,@('C:\Program Files\Python311\python.exe') }
  $c = Get-Command python -ErrorAction SilentlyContinue
  if ($c) { return ,@($c.Source) }
  return $null
}
function Find-Tailscale {
  if (Test-Path 'C:\Program Files\Tailscale\tailscale.exe') { return 'C:\Program Files\Tailscale\tailscale.exe' }
  $c = Get-Command tailscale -ErrorAction SilentlyContinue; if ($c) { return $c.Source }
  return $null
}
function Read-Cfg { if (Test-Path $Cfg) { return ([IO.File]::ReadAllText($Cfg) | ConvertFrom-Json) } return $null }
function Write-Cfg($o) { [IO.File]::WriteAllText($Cfg, ($o | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false))) }   # no BOM (Python json)
function Bridge-Proc {
  if (Test-Path $PidFile) {
    $id = [int]([IO.File]::ReadAllText($PidFile).Trim()); $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if ($p) { return $p }
  }
  $c = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8197 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) { return Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue }
  return $null
}
function Funnel-Off($ts) {
  if (-not $ts) { return }
  & $ts funnel "--https=$FunnelPort" off 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) { & $ts funnel "--https=$FunnelPort" 'http://127.0.0.1:8197' off 2>&1 | Out-Null }
  Say "Tailscale Funnel on port $FunnelPort closed."
}

switch ($Action) {
'Setup' {
  $base = Find-BasePython; if (-not $base) { Stop-Here 'No Python 3.11 found. Install Python 3.11 first.' }
  $venv = if (Test-Path 'D:\') { 'D:\LocalAI-venvs\gemini-bridge' } else { Join-Path $Here 'gemini_bridge\.venv' }
  if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    Say "Making the bridge's own Python at $venv ..."
    New-Item -ItemType Directory -Force (Split-Path $venv) | Out-Null
    if ($base.Count -gt 1) { & $base[0] $base[1] -m venv $venv } else { & $base[0] -m venv $venv }
    if ($LASTEXITCODE -ne 0) { Stop-Here 'Could not make the venv.' }
  }
  $py = Join-Path $venv 'Scripts\python.exe'
  & $py -m pip install --disable-pip-version-check -q -r (Join-Path $Here 'gemini_bridge\requirements.txt')
  if ($LASTEXITCODE -ne 0) { Stop-Here 'pip could not install mcp / uvicorn (internet?).' }
  & $py $Bridge --check; if ($LASTEXITCODE -ne 0) { Stop-Here 'The self-check failed (see above).' }
  $ok = $true
  foreach ($t in @('t_gemini_bridge.py', 't_gemini_bridge_wiring.py')) {
    & $py (Join-Path $Here "tests\gemini_bridge\$t") 2>&1 | Select-String -Pattern '^(Ran |OK|FAILED|ERROR|FAIL:)' | ForEach-Object { Say "  $t  $_" }
    if ($LASTEXITCODE -ne 0) { $ok = $false }
  }
  if (-not $ok) { Stop-Here 'A test failed (see above).' }
  Say 'Bridge is set up. Next: Gemini-Bridge-On.bat' 'Green'
}
'On' {
  $py = Find-Venv; if (-not $py) { Stop-Here 'The bridge is not set up yet: double-click Gemini-Bridge-Setup.bat first.' }
  $ts = Find-Tailscale; if (-not $ts) { Stop-Here 'Tailscale is not installed on this PC.' }
  if (Bridge-Proc) { Say 'The bridge is already running. Here is its address again:' 'Yellow' }
  else {
    & $py $Bridge --check | Out-Null; if ($LASTEXITCODE -ne 0) { Stop-Here 'Self-check failed: run Gemini-Bridge-Setup.bat.' }
    $st = (& $ts status --json | Out-String | ConvertFrom-Json)
    $dns = "$($st.Self.DNSName)".TrimEnd('.')
    if (-not $dns) { Stop-Here 'Tailscale is not signed in (no machine name). Open Tailscale and sign in.' }
    $o = Read-Cfg; $o.public_host = "${dns}:$FunnelPort"; Write-Cfg $o      # the bridge allows this Host header
    $p = Start-Process -FilePath $py -ArgumentList "`"$Bridge`"" -WindowStyle Hidden -PassThru `
         -RedirectStandardOutput $OutFile -RedirectStandardError $ErrFile
    [IO.File]::WriteAllText($PidFile, "$($p.Id)")
    $o = Read-Cfg; $up = $false
    for ($i = 0; $i -lt 20 -and -not $up; $i++) {
      Start-Sleep 1
      try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:8197/$($o.secret)/health"; $up = ($r.StatusCode -eq 200) } catch { }
      if ($p.HasExited) { break }
    }
    if (-not $up) { Get-Content $ErrFile -Tail 15 -ErrorAction SilentlyContinue; Stop-Here 'The bridge did not start (errors above).' }
    Say 'Bridge running on 127.0.0.1:8197.' 'Green'
    Say 'Opening the Tailscale Funnel. The first time, Tailscale may print a link to allow Funnel for this PC: open it.'
    & $ts funnel --bg "--https=$FunnelPort" 'http://127.0.0.1:8197'      # not captured, so a link shows up live
    if ($LASTEXITCODE -ne 0) {
      Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
      Stop-Here 'Tailscale would not open the Funnel. If it printed a link, open it to allow Funnel for this PC, then run this again.'
    }
    Say "Tailscale Funnel open on https port $FunnelPort." 'Green'
  }
  $o = Read-Cfg; $url = "https://$($o.public_host)/$($o.secret)/mcp"
  Set-Clipboard -Value $url
  Say ''; Say 'Gemini address (copied to the clipboard; treat it like a password):' 'Cyan'; Say "  $url" 'Cyan'
  Say '  In Gemini: add a custom MCP app/connector with this URL, no sign-in.'
  Say "  Stop: Gemini-Bridge-Off.bat. Auto-stops after $($o.idle_off_minutes) min with no calls. Panic: make a file BRIDGE-OFF in $Root\Review-Queue"
  Say ''; Say 'Leave this window open: it closes the Funnel when the bridge stops.' 'Yellow'
  $bp = Bridge-Proc
  while ($bp -and -not $bp.HasExited) { Start-Sleep 5; $bp.Refresh() }
  Funnel-Off $ts; Remove-Item $PidFile -ErrorAction SilentlyContinue
  Say 'Bridge stopped.' 'Green'
}
'Off' {
  $bp = Bridge-Proc
  if ($bp) { Stop-Process -Id $bp.Id -Force; Say 'Bridge stopped.' 'Green' } else { Say 'The bridge was not running.' }
  Remove-Item $PidFile -ErrorAction SilentlyContinue
  Funnel-Off (Find-Tailscale)
}
'Status' {
  $bp = Bridge-Proc; Say ("Bridge: " + $(if ($bp) { "running (pid $($bp.Id))" } else { 'stopped' }))
  $ts = Find-Tailscale; if ($ts) { & $ts funnel status }
  $q = Join-Path $Root 'Review-Queue\pending'
  if (Test-Path $q) { Say ("Items waiting in the queue: " + (Get-ChildItem $q -Filter *.json).Count) }
}
}
