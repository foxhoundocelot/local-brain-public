@echo off
rem Brainstem-Approvals.bat - on the HUB PC: what Brainstem laptops may do from away.
rem   - which paired laptops may ANSWER the hub's questions (Board Room asks, agent Allow, code changes)
rem   - the approve PIN (asked on the laptop for every Allow / Apply; unlocks it for 10 minutes)
rem   - two extra switches, both OFF unless you turn them on: "Allow for this session" and "Tools ON" from away
rem Talks to Local-Brain on this PC only, with the key in Keys\brainstem_local.key (a web page or a model cannot read it).
setlocal
set "BA_SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:BA_SELF); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
echo.
pause
exit /b

##PS-START
$root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent (Split-Path -Parent $env:BA_SELF) }
$port = 8190
try { $site = Get-Content (Join-Path $root 'Panel\site.json') -Raw | ConvertFrom-Json; if ($site.panel.port) { $port = [int]$site.panel.port } } catch {}
$keyFile = Join-Path $root 'Keys\brainstem_local.key'
if (-not (Test-Path $keyFile)) { Write-Host 'Local-Brain has not made its Brainstem key yet: it needs the Brainstem part and one restart.' -ForegroundColor Red; return }
$h = @{ 'X-LB-Local' = (Get-Content $keyFile -Raw).Trim() }
$u = "http://127.0.0.1:$port/api/x/brainstem"
function Post($body) { Invoke-RestMethod -Uri $u -Method Post -Headers $h -ContentType 'application/json' -Body ($body | ConvertTo-Json) }
while ($true) {
  try { $s = Invoke-RestMethod -Uri $u -Headers $h -TimeoutSec 10 }
  catch { Write-Host 'Local-Brain did not answer (is it running, with the Brainstem part?).' -ForegroundColor Red; Write-Host $_.Exception.Message; return }
  $d = @($s.devices)
  Write-Host ''
  Write-Host 'Paired devices (phones and Brainstem laptops):' -ForegroundColor Cyan
  if (-not $d.Count) { Write-Host '  none yet (pair on the Neurons page > Phone app > Add a phone)' }
  for ($i = 0; $i -lt $d.Count; $i++) {
    $x = $d[$i]; $state = if ($x.approve) { 'MAY ANSWER' } else { 'look only' }
    Write-Host ('  {0}. {1,-28} {2,-11} paired {3}, last used {4} {5}{6}' -f ($i + 1), $x.name, $state, $x.paired, $x.last_used, $x.last_where, $(if ($x.look_only) { ', look-only away' } else { '' }))
  }
  Write-Host ''
  Write-Host ('  P. Approve PIN: ' + $(if ($s.pin_set) { 'set' } else { 'NOT SET (nothing can be approved from away)' }))
  Write-Host ('  S. "Allow for this session" from away: ' + $(if ($s.session) { 'ON' } else { 'off' }))
  Write-Host ('  T. Tools ON from away: ' + $(if ($s.tools_on) { 'ON' } else { 'off' }))
  $c = (Read-Host 'Number of a device to change, P, S, T, or Enter to finish').Trim()
  if (-not $c) { return }
  try {
    if ($c -match '^[Pp]$') {
      $a = Read-Host 'New approve PIN (6+ characters; empty = remove the PIN)' -AsSecureString
      $p1 = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($a))
      if ($p1) {
        $b2 = Read-Host 'Type it again' -AsSecureString
        $p2 = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($b2))
        if ($p1 -ne $p2) { Write-Host 'They differ: nothing changed.' -ForegroundColor Yellow; continue }
      }
      $r = Post @{ action = 'pin'; pin = $p1 }; $p1 = $null; $p2 = $null
      Write-Host $(if ($r.pin_set) { 'PIN set.' } else { 'PIN removed: nothing can be approved from away now.' }) -ForegroundColor Green
    } elseif ($c -match '^[SsTt]$') {
      $act = if ($c -match '^[Ss]$') { 'session' } else { 'tools_on' }
      $now = if ($act -eq 'session') { [bool]$s.session } else { [bool]$s.tools_on }
      if ((Read-Host ("Switch it " + $(if ($now) { 'OFF' } else { 'ON' }) + '? (Y/N)')) -match '^[Yy]') { $r = Post @{ action = $act; on = (-not $now) }; Write-Host 'Done.' -ForegroundColor Green }
    } elseif ($c -match '^\d+$' -and [int]$c -ge 1 -and [int]$c -le $d.Count) {
      $x = $d[[int]$c - 1]; $want = -not $x.approve
      $q = if ($want) { "Let '$($x.name)' answer the hub's questions (approve edits, commands, tasks) with the PIN? (Y/N)" } else { "Take answering away from '$($x.name)'? (Y/N)" }
      if ((Read-Host $q) -match '^[Yy]') { $r = Post @{ action = 'approve'; device = $x.id; approve = $want }; Write-Host ("Done: {0} {1}." -f $r.device, $(if ($r.approve) { 'may now answer' } else { 'can only look now' })) -ForegroundColor Green }
    } else { Write-Host 'Not one of the choices.' -ForegroundColor Yellow }
  } catch { Write-Host ('Refused: ' + $_.Exception.Message) -ForegroundColor Red }
}
