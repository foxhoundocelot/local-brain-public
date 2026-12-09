# Install-GPUPower.ps1 - installs the GPU power budget so it applies at every startup.
$ErrorActionPreference = 'Stop'
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { Write-Host "Run Install-GPUPower.bat (it asks for admin)." -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }

$tools = 'C:\LocalAI\Tools'
$script = Join-Path $tools 'Set-GPUPower.ps1'
if (-not (Test-Path $script)) { Write-Host "Missing $script" -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }

Write-Host ""
Write-Host "  GPU power budget" -ForegroundColor Cyan
Write-Host "  Each card gets capped at this % of its own maximum (P40/M40 max 250 W)."
Write-Host "  85% = 212 W per Tesla, 90% = 225 W. Until the second aux PSU is in, 85 is the safer pick."
Write-Host ""
$pct = Read-Host "  Percent (press Enter for 85)"
if (-not $pct) { $pct = 85 }
$pct = [int]$pct
if ($pct -lt 50 -or $pct -gt 100) { Write-Host "Pick a number from 50 to 100." -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }

# store the chosen percent in the script's default
(Get-Content $script) -replace '^param\(\[int\]\$Percent = \d+\)', "param([int]`$Percent = $pct)" | Set-Content $script -Encoding ASCII

# runs as SYSTEM at startup AND at every login - Windows Fast Startup skips "at startup" tasks
# when you use a normal Shut down, so the login trigger makes sure the caps are always applied
$action    = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""
$trigger   = @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -AtLogOn))
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName 'GPU Power Budget' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Write-Host ""
Write-Host "  Startup task 'GPU Power Budget' installed." -ForegroundColor Green
Write-Host "  Applying it now:" -ForegroundColor Green
Write-Host ""

& powershell -NoProfile -ExecutionPolicy Bypass -File $script -Percent $pct

Write-Host ""
Write-Host "  Done. To remove it later: Task Scheduler > 'GPU Power Budget' > Delete, then reboot." -ForegroundColor Cyan
Read-Host "  Press Enter to close"
