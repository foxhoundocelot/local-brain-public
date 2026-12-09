# admin-helper.ps1 - Local-Brain admin helper (v1). Runs as SYSTEM through the scheduled task "LocalAI-AdminHelper".
# Installed by Install-AdminHelper.bat into C:\ProgramData\LocalAI-AdminHelper (only admins can change that folder).
#
# Every 10 s it asks Local-Brain's node door (port 8191) for work. It carries out ONLY commands that are
#   1. signed with Local-Brain's private key (checked against hub_pub.json in this folder),
#   2. made for THIS PC (its computer name), not expired, and not seen before,
#   3. one of these actions:  ping, gpu_query, pl_set, pl_restore.
# There is no "run any command" action. Anything else is refused and logged.
#
# v2 (Nov 27, audit A40/A41): drive readings for Cortex. When helper.cfg says "drives = yes" (Install-AdminHelper.bat
# sets it on the Z440), every 5 minutes it runs cortex-drives.ps1 from THIS folder: read-only, fixed commands (HP
# ssacli show, Windows disk counters, smartctl -a). The answers go to drives\, which users may read. That way Cortex
# (Neuron) runs as the normal user and still fills its storage pages. Cortex asks for a fresh read by touching
# ask\read-now (the one folder here users may write to); the helper only looks at that file's time (never reads it,
# never runs anything from it) and reads at most once a minute.
#
# Power limits (pl_set) are kept between 60% and 100% of the card's normal (default) limit, and inside the range the
# card allows. The limit the card had before is remembered and put back:
#   - by pl_restore,
#   - when the hold time runs out (pl_set "hold_min", 60 min if not given, 240 at most),
#   - when Local-Brain cannot be reached for 10 minutes,
#   - and by Windows itself on a restart.
param([string]$Hub = '')
$ErrorActionPreference = 'Continue'
$Version = '2'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir = Join-Path $Root 'logs'; New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir 'helper.log'
$StateFile = Join-Path $Root 'state.json'
$Me = $env:COMPUTERNAME.ToUpper()
$MinPct = 60; $MaxPct = 100; $PollSec = 10; $LostHubMin = 10
$Drives = $false; $DrivesEvery = 300

function Log($t) {
  try {
    if ((Test-Path $Log) -and (Get-Item $Log).Length -gt 1MB) { Move-Item $Log "$Log.old" -Force }
    Add-Content -Path $Log -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $t)
  } catch { }
}
function UnixNow { [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }

$cfg = Join-Path $Root 'helper.cfg'
if (Test-Path $cfg) {
  foreach ($l in Get-Content $cfg) {
    if (-not $Hub -and $l -match '^\s*hub\s*=\s*(\S+)') { $Hub = $Matches[1] }
    if ($l -match '^\s*drives\s*=\s*(yes|true|1|on)\s*$') { $Drives = $true }
    if ($l -match '^\s*drives_every\s*=\s*(\d+)') { $DrivesEvery = [math]::Max(120, [math]::Min(3600, [int]$Matches[1])) }
  }
}
if (-not $Hub) {      # E4: the hub's name from hub.json (every update from the hub writes it), else neuron.ini's "hub"
  foreach ($d in @($Root, (Split-Path -Parent $PSCommandPath))) {
    try { $hj = Get-Content (Join-Path $d 'hub.json') -Raw | ConvertFrom-Json; if ($hj.names) { $Hub = [string]$hj.names[0]; break } } catch { }
    try { foreach ($l in Get-Content (Join-Path $d 'neuron.ini')) { if ($l -match '^\s*hub\s*=\s*(\S+)') { $Hub = $Matches[1] } }; if ($Hub) { break } } catch { }
  }
}
if (-not $Hub) { Log 'no hub address (helper.cfg, hub.json or neuron.ini)'; exit 1 }
# v2 (Nov 27): a hub NAME is turned into its IPv4 address. On the Z440 the name resolved to IPv6 first, which timed out
# on 8191, and Local-Brain only accepts the helper from the same (IPv4) address the PC's Neuron uses.
function Hub-Base {
  $h = $Hub
  if ($h -notmatch '^\d+\.\d+\.\d+\.\d+$') {
    try { $v4 = [Net.Dns]::GetHostAddresses($h) | Where-Object { $_.AddressFamily -eq 'InterNetwork' -and -not $_.ToString().StartsWith('100.') } | Select-Object -First 1
          if (-not $v4) { $v4 = [Net.Dns]::GetHostAddresses($h) | Where-Object { $_.AddressFamily -eq 'InterNetwork' } | Select-Object -First 1 }
          if ($v4) { $h = $v4.ToString() } } catch { }
  }
  return "http://${h}:8191"
}
$Base = Hub-Base

# --- the public key and the signature check
$PubFile = Join-Path $Root 'hub_pub.json'
$Pub = $null; $PubId = ''
try {
  $pj = Get-Content $PubFile -Raw | ConvertFrom-Json
  $Pub = New-Object Security.Cryptography.RSAParameters
  $Pub.Modulus = [Convert]::FromBase64String($pj.n)
  $eb = [BitConverter]::GetBytes([int]$pj.e); [Array]::Reverse($eb)
  $i = 0; while ($i -lt $eb.Length - 1 -and $eb[$i] -eq 0) { $i++ }
  $Pub.Exponent = $eb[$i..($eb.Length - 1)]
  $PubId = "$($pj.id)"
} catch { Log "cannot read hub_pub.json: $($_.Exception.Message). Nothing will be accepted until it is reinstalled." }

function Test-Sig([string]$body, [string]$sigB64) {
  if (-not $Pub -or -not $sigB64) { return $false }
  try { $data = [Text.Encoding]::UTF8.GetBytes($body); $sig = [Convert]::FromBase64String($sigB64) } catch { return $false }
  try {
    $r = New-Object Security.Cryptography.RSACng
    $r.ImportParameters($Pub)
    return $r.VerifyData($data, $sig, [Security.Cryptography.HashAlgorithmName]::SHA256, [Security.Cryptography.RSASignaturePadding]::Pkcs1)
  } catch {
    try {
      $cp = New-Object Security.Cryptography.CspParameters 24
      $r2 = New-Object Security.Cryptography.RSACryptoServiceProvider $cp
      $r2.ImportParameters($Pub)
      return $r2.VerifyData($data, 'SHA256', $sig)
    } catch { Log "signature check error: $($_.Exception.Message)"; return $false }
  }
}

# --- GPUs
$Smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
function Num($s) {
  $d = 0.0
  if ([double]::TryParse(("$s").Trim(), [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$d)) { return $d }
  return $null
}
function Get-Gpus {
  if (-not $Smi) { return @() }
  $out = & $Smi '--query-gpu=index,uuid,name,power.default_limit,power.limit,power.min_limit,power.max_limit,power.draw,temperature.gpu,utilization.gpu' '--format=csv,noheader,nounits' 2>&1
  $list = @()
  foreach ($line in $out) {
    $f = "$line" -split '\s*,\s*'
    if ($f.Count -lt 10) { continue }
    $idx = Num $f[0]; if ($null -eq $idx) { continue }
    $list += [pscustomobject]@{ index = [int]$idx; uuid = $f[1].Trim(); name = $f[2].Trim(); default_w = (Num $f[3]); limit_w = (Num $f[4])
                                min_w = (Num $f[5]); max_w = (Num $f[6]); draw_w = (Num $f[7]); temp = (Num $f[8]); util = (Num $f[9]) }
  }
  return $list
}
function Find-Gpus($sel) {
  $all = @(Get-Gpus)
  $s = "$sel".Trim()
  if (-not $s -or $s -eq 'all') { return $all }
  return @($all | Where-Object { "$($_.index)" -eq $s -or $_.uuid -eq $s -or $_.name -like "*$s*" })
}

# --- remembered limits (forgotten after a restart: Windows puts every card back by itself)
$Boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('o')
$State = @{}
if (Test-Path $StateFile) {
  try {
    $j = Get-Content $StateFile -Raw | ConvertFrom-Json
    if ($j.boot -eq $Boot) { foreach ($p in $j.gpus.PSObject.Properties) { $State[$p.Name] = @{ baseline_w = [double]$p.Value.baseline_w; restore_at = [long]$p.Value.restore_at; pct = $p.Value.pct } } }
  } catch { }
}
function Save-State {
  try { @{ boot = $Boot; gpus = $State } | ConvertTo-Json -Depth 5 | Set-Content -Path $StateFile -Encoding UTF8 } catch { }
}
function Set-Watts($g, [double]$w) {
  $out = & $Smi -i $g.index -pl ([math]::Round($w, 0)) 2>&1 | Out-String
  if ($LASTEXITCODE -ne 0) { throw ("nvidia-smi refused: " + $out.Trim()) }
}
function Restore-Gpu($g, $why) {
  $st = $State[$g.uuid]; if (-not $st) { return "nothing to put back on GPU $($g.index)" }
  Set-Watts $g $st.baseline_w
  $State.Remove($g.uuid); Save-State
  $m = "GPU $($g.index) $($g.name): back to $([math]::Round($st.baseline_w)) W ($why)"
  Log $m; return $m
}

# --- the allowed actions
function Do-Action($action, $a) {
  switch ($action) {
    'ping' { return @{ note = "pong from $Me (admin helper $Version, key $PubId)"; data = $null } }
    'gpu_query' { return @{ note = "$(@(Get-Gpus).Count) GPU(s)"; data = @(Get-Gpus) } }
    'pl_set' {
      $pct = Num $a.pct
      if ($null -eq $pct) { throw 'pl_set needs pct (60 to 100)' }
      $pct = [math]::Max($MinPct, [math]::Min($MaxPct, $pct))
      $hold = Num $a.hold_min; if ($null -eq $hold) { $hold = 60 }; $hold = [math]::Max(1, [math]::Min(240, $hold))
      $gs = @(Find-Gpus $a.gpu); if (-not $gs) { throw "no GPU matches '$($a.gpu)'" }
      $notes = @(); $data = @()
      foreach ($g in $gs) {
        if ($null -eq $g.default_w -or $null -eq $g.limit_w) { $notes += "GPU $($g.index) $($g.name): its power limit cannot be changed"; continue }
        $w = $g.default_w * $pct / 100.0
        if ($null -ne $g.min_w) { $w = [math]::Max($g.min_w, $w) }
        if ($null -ne $g.max_w) { $w = [math]::Min($g.max_w, $w) }
        if (-not $State.ContainsKey($g.uuid)) { $State[$g.uuid] = @{ baseline_w = $g.limit_w; restore_at = 0; pct = $null } }
        Set-Watts $g $w
        $State[$g.uuid].restore_at = (UnixNow) + [long]($hold * 60); $State[$g.uuid].pct = $pct
        $m = "GPU $($g.index) $($g.name): $([math]::Round($w)) W ($pct% of $([math]::Round($g.default_w)) W; was $([math]::Round($g.limit_w)) W; back to $([math]::Round($State[$g.uuid].baseline_w)) W in $hold min unless renewed)"
        Log $m; $notes += $m; $data += @{ index = $g.index; uuid = $g.uuid; watts = [math]::Round($w); pct = $pct }
      }
      Save-State
      return @{ note = ($notes -join ' | '); data = $data }
    }
    'pl_restore' {
      $gs = @(Find-Gpus $a.gpu); $notes = @()
      foreach ($g in $gs) { $notes += (Restore-Gpu $g 'asked') }
      return @{ note = ($notes -join ' | '); data = $null }
    }
    default { throw "not an allowed action: $action" }
  }
}

# --- v2: Cortex drive readings (cortex-drives.ps1 in this folder, as its own process so GPU safety never waits)
$DrivesPs = Join-Path $Root 'cortex-drives.ps1'
$DrivesOut = Join-Path $Root 'drives'
$AskFile = Join-Path $Root 'ask\read-now'
$DrivesProc = $null; $DrivesStarted = [datetime]::MinValue; $DrivesLast = ''
function Drive-Tick {
  if (-not $Drives) { return }
  if ($script:DrivesProc) {
    if (-not $script:DrivesProc.HasExited) {
      if (((Get-Date) - $script:DrivesStarted).TotalMinutes -gt 10) {
        try { & taskkill.exe /T /F /PID $script:DrivesProc.Id 2>&1 | Out-Null } catch { }
        Log 'drive read took over 10 minutes: stopped'; $script:DrivesProc = $null
      }
      return
    }
    $script:DrivesProc = $null
    try { $a = Get-Content (Join-Path $DrivesOut 'at.json') -Raw | ConvertFrom-Json
          $m = "drive read: $($a.took_s) s" + $(if (@($a.errors).Count) { ' - ' + (@($a.errors) -join '; ') } else { '' })
          if ($m -ne $script:DrivesLast -or @($a.errors).Count) { Log $m }; $script:DrivesLast = $m } catch { }
  }
  $since = ((Get-Date) - $script:DrivesStarted).TotalSeconds
  $asked = $false
  try { $f = Get-Item -LiteralPath $AskFile -Force -ErrorAction Stop; $asked = ($f.LastWriteTime -gt $script:DrivesStarted) -and ($f.LastWriteTime -le (Get-Date).AddMinutes(5)) } catch { }
  if ($since -lt $DrivesEvery -and -not ($asked -and $since -ge 60)) { return }
  if (-not (Test-Path $DrivesPs)) { if ($since -ge $DrivesEvery) { Log "drives = yes but $DrivesPs is missing (run Install-AdminHelper.bat again)" }; $script:DrivesStarted = Get-Date; return }
  try {
    $script:DrivesStarted = Get-Date
    $script:DrivesProc = Start-Process -FilePath 'powershell.exe' -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', "`"$DrivesPs`"", '-Out', "`"$DrivesOut`""
  } catch { Log "could not start the drive read: $($_.Exception.Message)" }
}

$Seen = @{}
function Check-Cmd($c) {
  if (-not (Test-Sig $c.body $c.sig)) { throw 'signature does not match Local-Brain''s key: refused' }
  $b = $c.body | ConvertFrom-Json
  if ($b.k -ne 'admin') { throw 'wrong kind of command' }
  if ("$($b.node)".ToUpper() -ne $Me) { throw "signed for $($b.node), not this PC" }
  $now = UnixNow; $exp = [long]$b.exp
  if ($now -gt $exp + 300 -or $exp - $now -gt 7200) { throw 'expired (or this PC''s clock is off)' }
  $cid = "$($b.cid)"
  foreach ($k in @($Seen.Keys)) { if ($Seen[$k] -lt $now - 900) { $Seen.Remove($k) } }
  if (-not $cid -or $Seen.ContainsKey($cid)) { throw 'already run (replayed)' }
  $Seen[$cid] = $exp
  return $b
}

Log "admin helper $Version starting on $Me as $([Security.Principal.WindowsIdentity]::GetCurrent().Name); hub $Base; key $PubId; nvidia-smi: $(if ($Smi) { $Smi } else { 'not found' }); remembered limits: $($State.Count); drive readings: $(if ($Drives) { "every $DrivesEvery s" } else { 'off' })"
$LastOk = Get-Date; $LostLogged = $false
while ($true) {
  $results = @()
  $resp = $null
  try {
    $resp = Invoke-RestMethod -Uri "$Base/neuron/admin?node=$Me" -TimeoutSec 6
    if (((Get-Date) - $LastOk).TotalMinutes -ge 1) { Log "Local-Brain answers again" }
    $LastOk = Get-Date; $LostLogged = $false
  } catch {
    if (-not $LostLogged -and ((Get-Date) - $LastOk).TotalMinutes -ge 1) { Log "cannot reach Local-Brain at ${Base}: $($_.Exception.Message)"; $LostLogged = $true }
    $nb = Hub-Base; if ($nb -ne $Base) { Log "Local-Brain's address is now $nb (was $Base)"; $Base = $nb }
  }
  if ($resp -and $resp.cmds) {
    foreach ($c in @($resp.cmds)) {
      $cid = ''
      try {
        $b = Check-Cmd $c; $cid = "$($b.cid)"
        Log "command $cid : $($b.action) $(($b.args | ConvertTo-Json -Compress -Depth 4))"
        $r = Do-Action $b.action $b.args
        $results += @{ cid = $cid; ok = $true; note = "$($r.note)"; data = $r.data }
      } catch {
        if (-not $cid) { try { $cid = "$((($c.body | ConvertFrom-Json).cid))" } catch { } }
        Log "command $cid REFUSED or failed: $($_.Exception.Message)"
        $results += @{ cid = $cid; ok = $false; note = "$($_.Exception.Message)"; data = $null }
      }
    }
  }
  # safety: put limits back when their hold runs out, or when Local-Brain has been gone for 10 minutes
  if ($State.Count) {
    $gpus = @(Get-Gpus); $now = UnixNow
    $lost = ((Get-Date) - $LastOk).TotalMinutes -ge $LostHubMin
    foreach ($g in $gpus) {
      $st = $State[$g.uuid]; if (-not $st) { continue }
      try {
        if ($lost) { Restore-Gpu $g 'Local-Brain unreachable for 10 min' | Out-Null }
        elseif ($st.restore_at -and $now -ge $st.restore_at) { Restore-Gpu $g 'hold time ran out' | Out-Null }
      } catch { Log "could not put GPU $($g.index) back: $($_.Exception.Message)" }
    }
  }
  try { Drive-Tick } catch { Log "drive read check failed: $($_.Exception.Message)" }
  if ($resp) {
    try {
      $dat = $null; if ($Drives) { try { $dat = [long]((Get-Content (Join-Path $DrivesOut 'at.json') -Raw | ConvertFrom-Json).at) } catch { } }
      $status = @{ helper = $Version; key = $PubId; smi = [bool]$Smi; at = (Get-Date).ToString('s'); drives = $Drives; drives_at = $dat
                   gpus = @(Get-Gpus | ForEach-Object { $st = $State[$_.uuid]; @{ index = $_.index; uuid = $_.uuid; name = $_.name; default_w = $_.default_w; limit_w = $_.limit_w
                            min_w = $_.min_w; max_w = $_.max_w; draw_w = $_.draw_w; temp = $_.temp; util = $_.util
                            baseline_w = $(if ($st) { $st.baseline_w } else { $null }); pct = $(if ($st) { $st.pct } else { $null }); restore_at = $(if ($st) { $st.restore_at } else { $null }) } }) }
      $body = @{ node = $Me; results = @($results); status = $status } | ConvertTo-Json -Depth 6 -Compress
      Invoke-RestMethod -Method Post -Uri "$Base/neuron/admin_result" -Body ([Text.Encoding]::UTF8.GetBytes($body)) -ContentType 'application/json' -TimeoutSec 6 | Out-Null
    } catch { Log "could not report to Local-Brain: $($_.Exception.Message)" }
  }
  Start-Sleep -Seconds $PollSec
}
