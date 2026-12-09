# Blender-Bridge.ps1 - Dec 9. On / Off / Status / Test for the Gemini -> Blender bridge (Tools\gemini_bridge\blender_bridge.py).
# Used by Blender-Bridge-On.bat, Blender-Bridge-Off.bat, Blender-Bridge-Test.bat. Plain words for the owner.
#   On   : starts the bridge on 127.0.0.1:8211 (Blender itself starts hidden, CPU only, the first time Gemini uses it),
#          opens a Tailscale Funnel (https port 10000) to it, copies the Gemini address. Keep the window open.
#   Off  : stops the bridge + Blender and closes the Funnel.
#   Test : runs the bridge's tests with the real Blender (about 1 minute, CPU only).
# Uses the Gemini review bridge's Python (D:\LocalAI-venvs\gemini-bridge); run Gemini-Bridge-Setup.bat first if missing.
# Never uses the GTX 1660: Blender renders with Cycles on the CPU and starts with CUDA_VISIBLE_DEVICES=-1.
param([ValidateSet('On', 'Off', 'Status', 'Test')][string]$Action = 'Status', [string]$Root = '')
$ErrorActionPreference = 'Continue'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Root) { $Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { 'C:\LocalAI' } }
$env:LOCALAI_ROOT = $Root
$Bridge = Join-Path $Here 'gemini_bridge\blender_bridge.py'
$Cfg = Join-Path $Root 'Keys\blender-bridge.json'
$PidFile = Join-Path $Root 'Keys\blender-bridge.pid'
$OutFile = Join-Path $Root 'Keys\blender-bridge.out.txt'      # holds the secret URL: kept in Keys on purpose
$ErrFile = Join-Path $Root 'Logs\blender-bridge-errors.txt'
$Work = Join-Path $Root 'Workspace\gemini-blender'
$FunnelPort = 10000
$Port = 8211; $WorkerPort = 8212
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c }
function Stop-Here($m) { Write-Host ''; Write-Host $m -ForegroundColor Red; exit 1 }
function Find-Venv {
  foreach ($d in @('D:\LocalAI-venvs\gemini-bridge', (Join-Path $Here 'gemini_bridge\.venv'))) {
    $py = Join-Path $d 'Scripts\python.exe'; if (Test-Path $py) { return $py }
  }
  return $null
}
function Find-Tailscale {
  if (Test-Path 'C:\Program Files\Tailscale\tailscale.exe') { return 'C:\Program Files\Tailscale\tailscale.exe' }
  $c = Get-Command tailscale -ErrorAction SilentlyContinue; if ($c) { return $c.Source }
  return $null
}
function Read-Cfg { if (Test-Path $Cfg) { return ([IO.File]::ReadAllText($Cfg) | ConvertFrom-Json) } return $null }
function Write-Cfg($o) { [IO.File]::WriteAllText($Cfg, ($o | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false))) }
function Port-Proc($n) {
  $c = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $n -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($c) { return Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue }
  return $null
}
function Bridge-Proc {
  if (Test-Path $PidFile) {
    $id = [int]([IO.File]::ReadAllText($PidFile).Trim()); $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if ($p) { return $p }
  }
  return Port-Proc $Port
}
function Stop-Blender { $w = Port-Proc $WorkerPort; if ($w) { Stop-Process -Id $w.Id -Force -ErrorAction SilentlyContinue; Say 'Blender (headless) closed.' } }
function Funnel-Off($ts) {
  if (-not $ts) { return }
  & $ts funnel "--https=$FunnelPort" off 2>&1 | Out-Null
  if ($LASTEXITCODE -ne 0) { & $ts funnel "--https=$FunnelPort" "http://127.0.0.1:$Port" off 2>&1 | Out-Null }
  Say "Tailscale Funnel on port $FunnelPort closed."
}

switch ($Action) {
'Test' {
  $py = Find-Venv; if (-not $py) { Stop-Here 'Python for the bridges is missing: double-click Gemini-Bridge-Setup.bat first.' }
  & $py $Bridge --check; if ($LASTEXITCODE -ne 0) { Stop-Here 'The check failed (see above).' }
  Say 'Running the Blender bridge tests with the real Blender (about a minute, CPU only)...'
  & $py (Join-Path $Here 'tests\gemini_bridge\t_blender_bridge.py') 2>&1 | Select-String -Pattern '^(PASS|FAIL|SKIP|\d+ passed)' | ForEach-Object { Say "  $_" }
  if ($LASTEXITCODE -ne 0) { Stop-Here 'A test failed (see above).' }
  Say 'All good. Next: Blender-Bridge-On.bat' 'Green'
}
'On' {
  $py = Find-Venv; if (-not $py) { Stop-Here 'Python for the bridges is missing: double-click Gemini-Bridge-Setup.bat first.' }
  $ts = Find-Tailscale; if (-not $ts) { Stop-Here 'Tailscale is not installed on this PC.' }
  if (Bridge-Proc) { Say 'The Blender bridge is already running. Here is its address again:' 'Yellow' }
  else {
    & $py $Bridge --check; if ($LASTEXITCODE -ne 0) { Stop-Here 'Check failed (see above). Is Blender installed?' }
    $st = (& $ts status --json | Out-String | ConvertFrom-Json)
    $dns = "$($st.Self.DNSName)".TrimEnd('.')
    if (-not $dns) { Stop-Here 'Tailscale is not signed in (no machine name). Open Tailscale and sign in.' }
    $o = Read-Cfg; $o.public_host = "${dns}:$FunnelPort"; $o.port = $Port; $o.worker_port = $WorkerPort; Write-Cfg $o   # 8198 belongs to DIGI-Brand
    New-Item -ItemType Directory -Force (Split-Path $ErrFile) | Out-Null
    $p = Start-Process -FilePath $py -ArgumentList "`"$Bridge`"" -WindowStyle Hidden -PassThru `
         -RedirectStandardOutput $OutFile -RedirectStandardError $ErrFile
    [IO.File]::WriteAllText($PidFile, "$($p.Id)")
    $o = Read-Cfg; $up = $false
    for ($i = 0; $i -lt 20 -and -not $up; $i++) {
      Start-Sleep 1
      try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$Port/$($o.secret)/health"; $up = ($r.StatusCode -eq 200) } catch { }
      if ($p.HasExited) { break }
    }
    if (-not $up) { Get-Content $ErrFile -Tail 15 -ErrorAction SilentlyContinue; Stop-Here 'The Blender bridge did not start (errors above).' }
    Say "Blender bridge running on 127.0.0.1:$Port." 'Green'
    & $ts funnel --bg "--https=$FunnelPort" "http://127.0.0.1:$Port"
    if ($LASTEXITCODE -ne 0) {
      Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
      Stop-Here 'Tailscale would not open the Funnel on port 10000. If it printed a link, open it, then run this again.'
    }
    Say "Tailscale Funnel open on https port $FunnelPort." 'Green'
  }
  $o = Read-Cfg; $url = "https://$($o.public_host)/$($o.secret)/mcp"
  Set-Clipboard -Value $url
  Say ''; Say 'Gemini address for BLENDER (copied to the clipboard; treat it like a password):' 'Cyan'; Say "  $url" 'Cyan'
  Say '  In Gemini Developer Mode: add it as a second app (e.g. name it Blender), no sign-in, then @mention it in your prompt.'
  Say "  Saved work + pictures: $Work"
  Say "  Stop: Blender-Bridge-Off.bat. Auto-stops after $($o.idle_off_minutes) min with no calls. Panic: make a file BLENDER-OFF in $Work"
  Say ''; Say 'Leave this window open: it closes the Funnel when the bridge stops.' 'Yellow'
  $bp = Bridge-Proc
  while ($bp -and -not $bp.HasExited) { Start-Sleep 5; $bp.Refresh() }
  Stop-Blender; Funnel-Off $ts; Remove-Item $PidFile -ErrorAction SilentlyContinue
  Say 'Blender bridge stopped.' 'Green'
}
'Off' {
  $bp = Bridge-Proc
  if ($bp) { Stop-Process -Id $bp.Id -Force; Say 'Blender bridge stopped.' 'Green' } else { Say 'The Blender bridge was not running.' }
  Stop-Blender
  Remove-Item $PidFile -ErrorAction SilentlyContinue
  Funnel-Off (Find-Tailscale)
}
'Status' {
  $bp = Bridge-Proc; Say ("Blender bridge: " + $(if ($bp) { "running (pid $($bp.Id))" } else { 'stopped' }))
  Say ("Headless Blender: " + $(if (Port-Proc $WorkerPort) { 'open' } else { 'closed' }))
  $ts = Find-Tailscale; if ($ts) { & $ts funnel status }
}
}
