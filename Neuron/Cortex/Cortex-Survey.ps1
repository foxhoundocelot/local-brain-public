# Cortex-Survey.ps1 - READ-ONLY look at this PC's drives, controllers, volumes, shares and services, so Cortex can be
# built from facts. Changes nothing. Writes Cortex-Survey-<PC>.txt next to this file.
$out = Join-Path $PSScriptRoot ("Cortex-Survey-$env:COMPUTERNAME.txt")
function Sec($t) { "`r`n===== $t =====" | Out-File $out -Append -Encoding utf8; Write-Host $t -ForegroundColor Cyan }
function Put($x) { try { $x | Out-String -Width 300 | Out-File $out -Append -Encoding utf8 } catch { "  (failed: $($_.Exception.Message))" | Out-File $out -Append -Encoding utf8 } }
function Try-Put($sb) { try { Put (& $sb) } catch { "  (not available: $($_.Exception.Message))" | Out-File $out -Append -Encoding utf8 } }
"Cortex survey of $env:COMPUTERNAME at $(Get-Date -Format 'yyyy-MM-dd HH:mm')" | Out-File $out -Encoding utf8
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
"Running as admin: $admin" | Out-File $out -Append -Encoding utf8

Sec 'Storage controllers'
Try-Put { Get-CimInstance Win32_SCSIController | Select-Object Name, Manufacturer, DriverName, Status | Format-Table -AutoSize }
Try-Put { Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DeviceClass -eq 'SCSIADAPTER' } | Select-Object DeviceName, DriverVersion, DriverProviderName | Format-Table -AutoSize }

Sec 'Physical disks (Windows view)'
Try-Put { Get-PhysicalDisk | Sort-Object { [int]$_.DeviceId } | Select-Object DeviceId, FriendlyName, SerialNumber, BusType, MediaType, @{n='GB';e={[math]::Round($_.Size/1GB)}}, HealthStatus, OperationalStatus, Usage, PhysicalLocation, EnclosureNumber, SlotNumber | Format-Table -AutoSize }

Sec 'Reliability counters (temperature, errors, hours) - needs admin'
Try-Put { Get-PhysicalDisk | Sort-Object { [int]$_.DeviceId } | ForEach-Object { $d = $_; $r = $d | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
    [pscustomobject]@{ Id = $d.DeviceId; Name = $d.FriendlyName; TempC = $r.Temperature; TempMax = $r.TemperatureMax; Hours = $r.PowerOnHours; ReadErr = $r.ReadErrorsUncorrected; WriteErr = $r.WriteErrorsUncorrected; Wear = $r.Wear } } | Format-Table -AutoSize }

Sec 'Disks and partitions'
Try-Put { Get-Disk | Sort-Object Number | Select-Object Number, FriendlyName, BusType, PartitionStyle, @{n='GB';e={[math]::Round($_.Size/1GB)}}, OperationalStatus, IsOffline, IsReadOnly | Format-Table -AutoSize }
Try-Put { Get-Partition | Where-Object DriveLetter | Select-Object DiskNumber, PartitionNumber, DriveLetter, @{n='GB';e={[math]::Round($_.Size/1GB)}}, Type | Format-Table -AutoSize }

Sec 'Volumes (space used / free)'
Try-Put { Get-Volume | Where-Object { $_.DriveLetter } | Sort-Object DriveLetter | Select-Object DriveLetter, FileSystemLabel, FileSystem, DriveType, HealthStatus, @{n='SizeGB';e={[math]::Round($_.Size/1GB)}}, @{n='FreeGB';e={[math]::Round($_.SizeRemaining/1GB)}}, @{n='UsedPct';e={ if ($_.Size) { [math]::Round(100 - $_.SizeRemaining / $_.Size * 100) } }} | Format-Table -AutoSize }

Sec 'Storage Spaces (pools, virtual disks) and dynamic disks'
Try-Put { Get-StoragePool -IsPrimordial $false -ErrorAction Stop | Select-Object FriendlyName, HealthStatus, OperationalStatus, @{n='SizeGB';e={[math]::Round($_.Size/1GB)}}, @{n='AllocGB';e={[math]::Round($_.AllocatedSize/1GB)}} | Format-Table -AutoSize }
Try-Put { Get-VirtualDisk -ErrorAction Stop | Select-Object FriendlyName, ResiliencySettingName, HealthStatus, OperationalStatus, @{n='SizeGB';e={[math]::Round($_.Size/1GB)}} | Format-Table -AutoSize }
Try-Put { 'list volume' | diskpart }

Sec 'Enclosures (does the JBOD report bay numbers?)'
Try-Put { Get-StorageEnclosure -ErrorAction Stop | Select-Object FriendlyName, SerialNumber, NumberOfSlots, HealthStatus | Format-Table -AutoSize }

Sec 'Drive tools already installed'
foreach ($t in 'smartctl.exe', 'ssacli.exe', 'hpssacli.exe', 'storcli64.exe') {
    $hit = Get-Command $t -ErrorAction SilentlyContinue
    if (-not $hit) { $hit = Get-ChildItem 'C:\Program Files', 'C:\Program Files (x86)' -Recurse -Filter $t -ErrorAction SilentlyContinue -Depth 4 | Select-Object -First 1 }
    "  {0,-16} {1}" -f $t, $(if ($hit) { if ($hit.Source) { $hit.Source } else { $hit.FullName } } else { 'not found' }) | Out-File $out -Append -Encoding utf8
}
$smart = Get-Command smartctl.exe -ErrorAction SilentlyContinue
if ($smart) { Sec 'smartctl --scan'; Try-Put { & $smart.Source --scan } }
$ssa = Get-Command ssacli.exe -ErrorAction SilentlyContinue
if (-not $ssa) { $ssa = Get-ChildItem 'C:\Program Files', 'C:\Program Files (x86)' -Recurse -Depth 5 -Filter 'ssacli.exe' -ErrorAction SilentlyContinue | Select-Object -First 1 }
if ($ssa) {
    $ssaExe = if ($ssa.Source) { $ssa.Source } else { $ssa.FullName }
    Sec 'HP ssacli: controllers and every drive (read-only "show" commands)'
    Try-Put { & $ssaExe ctrl all show status }
    Try-Put { & $ssaExe ctrl all show config detail }
}

Sec 'LibreHardwareMonitor (is it running, where, and what does it see of the drives?)'
Try-Put { Get-Process | Where-Object { $_.ProcessName -match 'LibreHardwareMonitor' } | Select-Object ProcessName, Id, Path | Format-Table -AutoSize }
Try-Put { Get-ChildItem 'C:\', "$env:USERPROFILE\Desktop", "$env:USERPROFILE\Downloads", 'C:\Program Files', 'C:\LocalAI\Tools' -Recurse -Depth 3 -Filter 'LibreHardwareMonitor.exe' -ErrorAction SilentlyContinue | Select-Object FullName | Format-Table -HideTableHeaders }
try {
    $j = Invoke-RestMethod 'http://127.0.0.1:8085/data.json' -TimeoutSec 5
    '  web server on port 8085: ON' | Out-File $out -Append -Encoding utf8
    function Walk($n, $path) {
        $p = if ($path) { "$path > $($n.Text)" } else { $n.Text }
        if ($n.Value -and $p -match '(?i)hdd|ssd|nvme|disk|drive|storage|ST\d|WD|HGST|HUS|MB\d|SEAGATE|TOSHIBA') { "  $p = $($n.Value)" | Out-File $out -Append -Encoding utf8 }
        foreach ($c in $n.Children) { Walk $c $p }
    }
    '  top-level hardware:' | Out-File $out -Append -Encoding utf8
    foreach ($pc in $j.Children) { foreach ($hw in $pc.Children) { "    $($hw.Text)" | Out-File $out -Append -Encoding utf8 } }
    '  drive sensors:' | Out-File $out -Append -Encoding utf8
    Walk $j ''
} catch { "  web server on port 8085: not answering ($($_.Exception.Message)). In LibreHardwareMonitor: Options > Remote Web Server > Run." | Out-File $out -Append -Encoding utf8 }
Try-Put { Get-ChildItem 'C:\' -Recurse -Depth 4 -Filter 'LibreHardwareMonitorLog-*.csv' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 3 FullName, LastWriteTime, Length | Format-Table -AutoSize }

Sec 'Network shares on this PC'
Try-Put { Get-SmbShare | Where-Object { $_.Name -notmatch '\$$' } | Select-Object Name, Path, Description | Format-Table -AutoSize }

Sec 'GPUs'
Try-Put { nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used,temperature.gpu --format=csv }
Try-Put { Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion | Format-Table -AutoSize }

Sec 'Magma, backups and anything listening (services Cortex will show)'
Try-Put { Get-Process | Where-Object { $_.ProcessName -match 'ffmpeg|node|python|magma|caddy|nginx|lms|LM Studio|llama' } | Select-Object ProcessName, Id, @{n='MB';e={[math]::Round($_.WorkingSet64/1MB)}}, Path | Format-Table -AutoSize }
Try-Put { Get-NetTCPConnection -State Listen | Where-Object { $_.LocalPort -lt 49152 } | Sort-Object LocalPort -Unique | ForEach-Object { [pscustomobject]@{ Port = $_.LocalPort; Address = $_.LocalAddress; Process = (Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName } } | Format-Table -AutoSize }
Try-Put { Get-ScheduledTask | Where-Object { $_.TaskPath -eq '\' } | Select-Object TaskName, State | Format-Table -AutoSize }
Try-Put { Get-ChildItem 'C:\', 'F:\' -Directory -ErrorAction SilentlyContinue | Select-Object FullName | Format-Table -HideTableHeaders }

Sec 'System'
Try-Put { Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer, Model, @{n='RAM_GB';e={[math]::Round($_.TotalPhysicalMemory/1GB)}} | Format-List }
Try-Put { Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors | Format-List }
Write-Host "`nDone. Saved: $out" -ForegroundColor Green
