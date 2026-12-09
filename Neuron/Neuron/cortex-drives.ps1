# cortex-drives.ps1 - the Z440's drive readings, run by the Local-Brain admin helper (as SYSTEM) - audit A40/A41, Nov 27.
# Installed next to admin-helper.ps1 in C:\ProgramData\LocalAI-AdminHelper (only admins can change it).
# Cortex (the Z440's Neuron) runs as the normal user, and three of its readings need admin, so the helper runs them
# here and leaves the answers in drives\ (users may read them, not change them). READ-ONLY, FIXED commands only:
#   1. HP ssacli "ctrl all show config detail"                                    -> ssacli.txt
#   2. Get-PhysicalDisk + Get-StorageReliabilityCounter, partitions, volumes, shares -> windows.json
#      (the same script and keys as PS_SCRIPT in profiles\cortex-z440\plugin.py: keep the two the same)
#   3. smartctl --scan-open, then "smartctl -a -n standby,7 -j" per drive (sleeping drives are left alone) -> smart.json
#   then at.json {at (unix), took_s, errors}. Every file is written under a .tmp name first, then moved into place.
# No program paths come from files users can change: ssacli and smartctl are looked for in Program Files only.
param([string]$Out = '')
$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Out) { $Out = Join-Path $Root 'drives' }
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$t0 = Get-Date
$errs = @()
function Put([string]$name, [string]$text) {
  $f = Join-Path $Out $name
  [IO.File]::WriteAllText("$f.tmp", $text, (New-Object Text.UTF8Encoding $false))
  Move-Item -LiteralPath "$f.tmp" -Destination $f -Force
}

# 1. ssacli
$ssacli = @("$env:ProgramFiles\Smart Storage Administrator\ssacli\bin\ssacli.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($ssacli) {
  $txt = (& $ssacli ctrl all show config detail 2>&1 | Out-String)
  if ($txt -match 'in Slot') { Put 'ssacli.txt' $txt } else { $errs += 'ssacli gave no controllers: ' + $txt.Trim().Substring([math]::Max(0, $txt.Trim().Length - 160)) }
} else { $errs += 'ssacli is not installed (HPE Smart Storage Administrator CLI)' }

# 2. Windows (same as plugin.py PS_SCRIPT)
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$d = foreach ($p in Get-PhysicalDisk) {
  $r = $p | Get-StorageReliabilityCounter
  [pscustomobject]@{ id = [int]$p.DeviceId; name = [string]$p.FriendlyName; serial = ([string]$p.SerialNumber).Trim(); bus = [string]$p.BusType
    media = [string]$p.MediaType; size = [int64]$p.Size; health = [string]$p.HealthStatus; op = (@($p.OperationalStatus) -join ',')
    temp = $r.Temperature; temp_max = $r.TemperatureMax; poh = $r.PowerOnHours; rerr = $r.ReadErrorsUncorrected; werr = $r.WriteErrorsUncorrected; wear = $r.Wear
    rcor = $r.ReadErrorsCorrected; wcor = $r.WriteErrorsCorrected; ssc = $r.StartStopCycleCount; luc = $r.LoadUnloadCycleCount }
}
$pa = Get-Partition | Where-Object { $_.DriveLetter } | ForEach-Object { [pscustomobject]@{ disk = [int]$_.DiskNumber; letter = [string]$_.DriveLetter } }
$v = Get-Volume | Where-Object { $_.DriveLetter } | ForEach-Object { [pscustomobject]@{ letter = [string]$_.DriveLetter; label = [string]$_.FileSystemLabel
    fs = [string]$_.FileSystem; type = [string]$_.DriveType; health = [string]$_.HealthStatus; size = [int64]$_.Size; free = [int64]$_.SizeRemaining } }
$s = Get-SmbShare | Where-Object { $_.Name -notmatch '\$$' } | ForEach-Object { [pscustomobject]@{ name = [string]$_.Name; path = [string]$_.Path } }
if (@($d).Count) { Put 'windows.json' ([pscustomobject]@{ disks = @($d); parts = @($pa); vols = @($v); shares = @($s); admin = $isAdmin } | ConvertTo-Json -Depth 4 -Compress) }
else { $errs += 'Windows gave no disk list' }

# 3. smartctl
$smart = @("$env:ProgramFiles\smartmontools\bin\smartctl.exe", "${env:ProgramFiles(x86)}\smartmontools\bin\smartctl.exe") | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if ($smart) {
  $list = @()
  try {
    $scan = (& $smart --scan-open -j 2>$null | Out-String) | ConvertFrom-Json
    foreach ($dev in @($scan.devices) | Select-Object -First 40) {
      if (-not $dev.name) { continue }
      $a = @('-a', '-n', 'standby,7'); if ($dev.type) { $a += @('-d', [string]$dev.type) }; $a += @([string]$dev.name, '-j')
      $raw = (& $smart @a 2>$null | Out-String)
      try { $j = $raw | ConvertFrom-Json } catch { continue }
      if ($j.smartctl.exit_status -eq 7 -or (($j.smartctl.messages | ConvertTo-Json -Compress) -match 'STANDBY')) { continue }   # asleep: left alone
      $j | Add-Member -NotePropertyName '_dev' -NotePropertyValue ([string]$dev.name) -Force
      $list += $j
    }
  } catch { $errs += "smartctl failed: $($_.Exception.Message)" }
  Put 'smart.json' (ConvertTo-Json -InputObject @($list) -Depth 12 -Compress)
} else {
  Remove-Item -LiteralPath (Join-Path $Out 'smart.json') -Force -ErrorAction SilentlyContinue
  $errs += 'smartmontools not installed (Health page: Install smartmontools)'
}

$now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
Put 'at.json' (@{ at = $now; took_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1); errors = @($errs); by = [Security.Principal.WindowsIdentity]::GetCurrent().Name } | ConvertTo-Json -Compress)
