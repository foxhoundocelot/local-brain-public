# GPU-Watch.ps1 - logs every GPU's temperature and power once a second (monitor only).
# The log is written line by line, so if the PC shuts off, the last lines show what happened just before.
# Close the window to stop logging.

$smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") |
       Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $smi) { Write-Host "nvidia-smi not found." -ForegroundColor Red; Read-Host "Press Enter to exit"; exit 1 }

$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # Dec 8: no fixed C:\LocalAI
$desk = Join-Path $Root 'Logs'; New-Item -ItemType Directory -Force -Path $desk | Out-Null
$log  = Join-Path $desk 'GPU-Watch-Log.csv'

# Dec 8: a sign of life for the panel (Logs\heartbeat\gpuwatch.json, every 10 s), so a stopped GPU-Watch is noticed
if (Test-Path (Join-Path $PSScriptRoot 'heartbeat.ps1')) { . (Join-Path $PSScriptRoot 'heartbeat.ps1') } else { function Write-Heartbeat { } }

# Monitor only - power caps come from the 'GPU Power Budget' startup task (Install-GPUPower.bat).

Write-Host ""
Write-Host "Logging to $log - leave this window open during the test." -ForegroundColor Green
Write-Host "Watch the temp column: Teslas are happiest under 80 C; above 85 C is too hot." -ForegroundColor Green
Write-Host ""

# keep the previous run's log (it holds the last seconds before a crash) - up to 3 old logs, newest first
$prev = @('GPU-Watch-Log-prev1.csv', 'GPU-Watch-Log-prev2.csv', 'GPU-Watch-Log-prev3.csv') | ForEach-Object { Join-Path $desk $_ }
if (Test-Path $log) {
    if (Test-Path $prev[2]) { Remove-Item $prev[2] -Force }
    if (Test-Path $prev[1]) { Move-Item $prev[1] $prev[2] -Force }
    if (Test-Path $prev[0]) { Move-Item $prev[0] $prev[1] -Force }
    Move-Item $log $prev[0] -Force
}
"time,gpu,name,temp_C,power_W,power_limit_W,util_pct,mem_used_MB,throttle" | Set-Content -Path $log -Encoding ASCII
# CPU load + RAM, once a second, in System-Log.csv (previous run kept as System-Log-prev1.csv)
$sys = Join-Path $desk 'System-Log.csv'
if (Test-Path $sys) { Move-Item $sys (Join-Path $desk 'System-Log-prev1.csv') -Force }
"time,cpu_pct,ram_used_GB,ram_total_GB,top_cpu_process" | Set-Content -Path $sys -Encoding ASCII
$ramTotal = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
while ($true) {
    $t = Get-Date -Format 'MM-dd HH:mm:ss'
    $rows = & $smi --query-gpu=index,name,temperature.gpu,power.draw,power.limit,utilization.gpu,memory.used,clocks_throttle_reasons.active --format=csv,noheader,nounits
    foreach ($r in $rows) {
        $line = "$t,$r"
        Add-Content -Path $log -Value $line
        $p = $r -split ','
        if ($p[1] -match 'Tesla') {
            Write-Host ("{0}  {1,-10} {2,4} C  {3,6} W / {4,6} W  load {5,3}%" -f $t, $p[1].Trim(), $p[2].Trim(), $p[3].Trim(), $p[4].Trim(), $p[5].Trim())
        }
    }
    try {
        $cpu = (Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'").PercentProcessorTime
        $free = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
        $top = Get-CimInstance Win32_PerfFormattedData_PerfProc_Process -Filter "Name<>'_Total' AND Name<>'Idle'" |
               Sort-Object PercentProcessorTime -Descending | Select-Object -First 1
        Add-Content -Path $sys -Value ("{0},{1},{2:N1},{3},{4} {5}%" -f $t, $cpu, ($ramTotal - $free), $ramTotal, $top.Name, $top.PercentProcessorTime)
    } catch {}
    Write-Heartbeat 'gpuwatch' 'logging' -EveryS 10 -QuietAfter 120
    Start-Sleep -Seconds 1
}
