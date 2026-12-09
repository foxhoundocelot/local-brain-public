# Set-GPUPower.ps1 - power budget for every NVIDIA card in the Dell T5610.
# Caps each card at a percentage of its own maximum power limit (default 85%).
# Installed by Install-GPUPower.bat to C:\LocalAI\Tools and run automatically at every startup.
# Change the percentage: edit $Percent below (or run with -Percent 90), then reboot or run Install-GPUPower.bat again.

param([int]$Percent = 85)

# Per-card fixed caps in watts (override the percentage), e.g. @{ 'P40' = 150 }.
# History: without its own fan the P40 hit 91 C at 212 W; with the dedicated fan (Nov 6) it peaked
# at 73 C at 212 W over a 6.5-minute batch, so no override is needed now.
$Fixed = @{ 'P40' = 150 }      # Nov 13 power sweep: 150 W (60%) is <1% slower than 250 W on pictures, 18% less energy, 9 C cooler

$log = 'C:\LocalAI\Tools\GPUPower-Log.txt'
New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null
try { if ((Get-Item $log -ErrorAction Stop).Length -gt 1MB) { $keep = Get-Content $log -Tail 2000; Set-Content $log $keep } } catch { }      # audit A111: keep it small
function Say($m) { $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $m"; Write-Host $line; Add-Content -Path $log -Value $line }

$smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") |
       Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $smi) { Say "nvidia-smi not found - no caps set."; exit 1 }

# the driver can take a few seconds to come up at boot
for ($i = 0; $i -lt 12; $i++) {
    $rows = & $smi --query-gpu=index,name,power.min_limit,power.max_limit,power.limit --format=csv,noheader,nounits 2>$null
    if ($LASTEXITCODE -eq 0 -and $rows) { break }
    Start-Sleep -Seconds 5
}
if (-not $rows) { Say "Couldn't read the GPUs - no caps set."; exit 1 }

Say "Applying power budget: $Percent% of each card's maximum"
$total = 0
foreach ($r in $rows) {
    $p = $r -split ',' | ForEach-Object { $_.Trim() }
    $idx = $p[0]; $name = $p[1]
    $min = 0; $max = 0
    if (-not [double]::TryParse($p[2], [ref]$min) -or -not [double]::TryParse($p[3], [ref]$max) -or $max -le 0) {
        Say "  GPU $idx $name : power limit can't be read/changed - skipped"
        continue
    }
    $target = [math]::Floor($max * $Percent / 100)
    foreach ($k in $Fixed.Keys) { if ($name -match $k) { $target = [math]::Min($Fixed[$k], $max) } }
    if ($target -lt $min) { $target = [math]::Ceiling($min) }
    $out = & $smi -i $idx -pl $target 2>&1 | Out-String
    if ($LASTEXITCODE -eq 0) {
        Say ("  GPU {0} {1,-30} capped at {2} W (max {3} W)" -f $idx, $name, $target, [math]::Round($max))
        $total += $target
    } else {
        Say ("  GPU {0} {1,-30} cap not supported or failed: {2}" -f $idx, $name, $out.Trim())
    }
}
Say "Total GPU power budget: $total W"
