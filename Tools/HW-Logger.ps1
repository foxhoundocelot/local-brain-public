# HW-Logger.ps1 (Nov 20, Claude) - hardware log for PCs that hang or reset without a blue screen.
# Every 2 s one line in <Dir>\HW-<date>.csv, written straight through to the disk (no cache), so the last seconds before a
# hard reset survive: CPU load, RAM, page file, and for every NVIDIA card temperature, power, load, memory, clocks, throttle
# reasons, fan and the PCIe link (a riser going bad shows as the link dropping from x16 / gen 3 to less, or as WHEA errors).
# Repeats of the same event are squashed into one line with a count. Every 10 s: new Windows hardware/driver error events (WHEA, nvlddmkm, display driver resets 4101, disk/storport, Kernel-Power)
# go into the CSV's 'events' column and into HW-Events-<date>.txt, plus the busiest processes.
# At start: if the PC went down unexpectedly (Kernel-Power 41 / EventLog 6008 since this boot), Crash-Report-<time>.txt is
# written with the last 3 minutes of the log before it and every error event around it.
# Started by Install-HWLogger (a scheduled task at startup or logon). Logs older than 14 days are deleted.
param([string]$Dir = "$PSScriptRoot\..\Logs\HW", [int]$Every = 2)
$ErrorActionPreference = 'SilentlyContinue'
$Dir = [IO.Path]::GetFullPath($Dir); New-Item -ItemType Directory -Force -Path $Dir | Out-Null
$smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") | ? { Test-Path $_ } | Select -First 1

function Put([string]$path, [string]$text) {
    # write-through: the line is on the disk when this returns
    $fs = New-Object IO.FileStream($path, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite, 4096, [IO.FileOptions]::WriteThrough)
    $b = [Text.Encoding]::UTF8.GetBytes($text + "`r`n"); $fs.Write($b, 0, $b.Length); $fs.Close()
}
$errFilter = {
    ($_.ProviderName -like '*WHEA*') -or ($_.ProviderName -eq 'nvlddmkm') -or
    ($_.ProviderName -eq 'Display' -and $_.Id -eq 4101) -or
    ($_.ProviderName -eq 'Microsoft-Windows-Kernel-Power' -and $_.Id -in 41, 137) -or
    ($_.ProviderName -in 'disk', 'storport', 'stornvme', 'iaStorA', 'Ntfs' -and $_.Level -le 3) -or
    ($_.ProviderName -eq 'Microsoft-Windows-WER-SystemErrorReporting') -or ($_.ProviderName -eq 'EventLog' -and $_.Id -eq 6008) -or
    ($_.ProviderName -eq 'Microsoft-Windows-Resource-Exhaustion-Detector')
}
function Ev($since) {
    Get-WinEvent -FilterHashtable @{ LogName = 'System'; StartTime = $since } -EA SilentlyContinue | ? $errFilter | Sort TimeCreated | % {
        $m = ($_.Message -replace '\s+', ' '); if ($m.Length -gt 220) { $m = $m.Substring(0, 220) }
        $x = ''
        if ($_.Id -eq 41 -and $_.ProviderName -like '*Kernel-Power*') {
            $xml = [xml]$_.ToXml(); $bc = ($xml.Event.EventData.Data | ? Name -eq 'BugcheckCode').'#text'
            $x = " [BugcheckCode=$bc - 0 means it lost power / hard reset, not a blue screen]"
        }
        if ($_.ProviderName -eq 'Microsoft-Windows-WER-SystemErrorReporting' -and $m -match 'bugcheck was: 0x0*([0-9a-fA-F]+)') {
            $x = ' [' + (BugName $Matches[1]) + ']'
        }
        '{0}  {1} id {2}{3}  {4}' -f $_.TimeCreated.ToString('MM-dd HH:mm:ss'), $_.ProviderName, $_.Id, $x, $m
    }
}
function BugName([string]$hex) {
    $n = @{ '116' = 'VIDEO_TDR_FAILURE: a graphics card stopped answering and its driver could not reset it (card, riser, power or driver)';
            '117' = 'VIDEO_TDR_TIMEOUT: a graphics card stopped answering'; '124' = 'WHEA_UNCORRECTABLE_ERROR: hardware error (CPU, RAM, PCIe card or riser)';
            '101' = 'CLOCK_WATCHDOG_TIMEOUT: a CPU core hung'; '133' = 'DPC_WATCHDOG_VIOLATION: a driver hung'; '9f' = 'DRIVER_POWER_STATE_FAILURE';
            '1a' = 'MEMORY_MANAGEMENT: often bad RAM'; '50' = 'PAGE_FAULT_IN_NONPAGED_AREA: bad RAM or a driver'; 'd1' = 'DRIVER_IRQL_NOT_LESS_OR_EQUAL: a driver';
            'a' = 'IRQL_NOT_LESS_OR_EQUAL: a driver or RAM'; '3b' = 'SYSTEM_SERVICE_EXCEPTION'; 'ef' = 'CRITICAL_PROCESS_DIED'; '7e' = 'SYSTEM_THREAD_EXCEPTION_NOT_HANDLED' }
    $k = $hex.ToLower().TrimStart('0'); if ($n.ContainsKey($k)) { "blue screen 0x$k = " + $n[$k] } else { "blue screen 0x$k" }
}
function Squash($lines) {
    # the same event repeated (a bad riser can log thousands of PCIe errors) -> one line per minute with a count
    $out = New-Object Collections.Generic.List[string]; $key = $null; $first = $null; $lastT = $null; $cnt = 0
    foreach ($l in $lines) {
        $t = $l.Substring(0, 14); $k = $l.Substring(16) + '|' + $l.Substring(0, 11)
        if ($k -eq $key) { $cnt++; $lastT = $t; continue }
        if ($key) { $out.Add($(if ($cnt -gt 1) { "$first  (x$cnt until $($lastT.Substring(6)))" } else { $first })) }
        $key = $k; $first = $l; $lastT = $t; $cnt = 1
    }
    if ($key) { $out.Add($(if ($cnt -gt 1) { "$first  (x$cnt until $($lastT.Substring(6)))" } else { $first })) }
    $out
}

# ---- after an unexpected restart: a crash report
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
$bad = Get-WinEvent -FilterHashtable @{ LogName = 'System'; StartTime = $boot.AddMinutes(-1) } -EA SilentlyContinue |
       ? { ($_.ProviderName -eq 'Microsoft-Windows-Kernel-Power' -and $_.Id -eq 41) -or ($_.ProviderName -eq 'EventLog' -and $_.Id -eq 6008) }
$rep = Join-Path $Dir ('Crash-Report-' + $boot.ToString('yyyyMMdd-HHmm') + '.txt')
if ($bad -and -not (Test-Path $rep)) {
    $lines = @("UNEXPECTED RESTART - this boot started $($boot.ToString('yyyy-MM-dd HH:mm:ss')) on $env:COMPUTERNAME", '')
    $prev = Get-ChildItem $Dir -Filter 'HW-*.csv' | Sort LastWriteTime | Select -Last 2
    $hdr = $null; $tail = @()
    foreach ($f in $prev) { $c = Get-Content $f.FullName; if ($c) { $hdr = $c[0]; $tail += $c | Select -Skip 1 } }
    $before = $tail | ? { $_ -and $_.Substring(0, [Math]::Min(19, $_.Length)) -lt $boot.ToString('yyyy-MM-dd HH:mm:ss') } | Select -Last 90
    if ($before) {
        $last = ($before | Select -Last 1).Split(',')[0]
        $lines += "Last log line before the restart: $last  (the gap to the boot time is how long it sat hung or off)"
        $lines += '', '--- last 3 minutes of the log ---', $hdr; $lines += $before
    } else { $lines += 'No log lines from before the restart (the logger was not running then).' }
    $lines += '', '--- hardware / driver errors from 2 hours before the restart to now ---'
    $evs = @(Ev ($boot.AddHours(-2)))
    $key = $evs | ? { $_ -notmatch 'WHEA-Logger id 17 ' }
    if ($key) { $lines += '(the important ones first, then everything)'; $lines += $key; $lines += '' }
    $wh = @($evs | ? { $_ -match 'WHEA-Logger id 17 ' }).Count
    if ($wh) { $lines += "Corrected PCIe/hardware errors (WHEA 17): $wh in this window. Thousands usually mean a bad riser, slot or cable." }
    $lines += $(if ($evs) { Squash $evs } else { 'none' })
    $lines | Set-Content -Path $rep -Encoding UTF8
}
Get-ChildItem $Dir -File | ? { $_.LastWriteTime -lt (Get-Date).AddDays(-14) } | Remove-Item -Force

# ---- the log
$gq = 'index,name,temperature.gpu,power.draw,power.limit,utilization.gpu,memory.used,memory.total,clocks.sm,clocks.mem,fan.speed,clocks_throttle_reasons.active,pcie.link.gen.current,pcie.link.width.current'
$nextEv = Get-Date; $lastEv = Get-Date; $top = ''; $day = ''
while ($true) {
    $t0 = Get-Date
    $d = $t0.ToString('yyyy-MM-dd')
    $csv = Join-Path $Dir "HW-$d.csv"
    if ($d -ne $day -or -not (Test-Path $csv)) {
        $day = $d
        if (-not (Test-Path $csv)) { Put $csv 'time,cpu_pct,ram_used_GB,ram_total_GB,commit_GB,commit_limit_GB,gpus(idx:temp C/power W/limit W/load %/mem used MB/mem total MB/core MHz/mem MHz/fan %/throttle/pcie gen x width),top_processes,events' }
    }
    $os = Get-CimInstance Win32_OperatingSystem
    $cpu = (Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'").PercentProcessorTime
    $mem = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory
    $ramT = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1); $ramU = [math]::Round(($os.TotalVisibleMemorySize - $os.FreePhysicalMemory) / 1MB, 1)
    $com = [math]::Round($mem.CommittedBytes / 1GB, 1); $coml = [math]::Round($mem.CommitLimit / 1GB, 1)
    $g = ''
    if ($smi) {
        $g = (& $smi "--query-gpu=$gq" --format=csv,noheader,nounits 2>$null | % {
            $p = $_.Split(',') | % { $_.Trim() }
            '{0}:{2}C/{3}W/{4}W/{5}%/{6}MB/{7}MB/{8}/{9}/{10}%/{11}/g{12}x{13}' -f $p
        }) -join ' | '
        if (-not $g) { $g = 'nvidia-smi gave no answer' }
    }
    $evTxt = ''
    if ($t0 -ge $nextEv) {
        $new = Ev $lastEv; $lastEv = $t0; $nextEv = $t0.AddSeconds(10)
        if ($new) { $new = Squash @($new); $evTxt = ($new -join ' || ') -replace ',', ';'; foreach ($l in $new) { Put (Join-Path $Dir "HW-Events-$d.txt") $l } }
        $top = (Get-Process | Sort WorkingSet64 -Descending | Select -First 4 | % { '{0} {1:N1}GB' -f $_.ProcessName, ($_.WorkingSet64 / 1GB) }) -join ' / '
    }
    Put $csv ('{0},{1},{2},{3},{4},{5},{6},{7},{8}' -f $t0.ToString('yyyy-MM-dd HH:mm:ss'), $cpu, $ramU, $ramT, $com, $coml, ($g -replace ',', ';'), $top, $evTxt)
    $wait = $Every - ((Get-Date) - $t0).TotalSeconds; if ($wait -gt 0) { Start-Sleep -Milliseconds ([int]($wait * 1000)) }
}
