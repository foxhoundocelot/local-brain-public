# Fix-System-Tasks.ps1 - audit A90 (Nov 23): the tasks that run as SYSTEM ("GPU Power Budget", "LocalAI HW Logger") started scripts in
# C:\LocalAI\Tools, which every signed-in user may change - so any program running as a normal user could get SYSTEM at the next boot.
# This copies those two scripts to C:\ProgramData\LocalAI\sys (only Administrators and SYSTEM may change it), points the two tasks
# there, and makes LibreHardwareMonitor's program files (run with highest rights by "LocalAI-HardwareMonitor") read-only for users.
# Run it again after Set-GPUPower.ps1 or HW-Logger.ps1 change in Tools (the tasks use the copies). Started by Fix-System-Tasks.bat (admin).
$ErrorActionPreference = 'Stop'
$Tools = Split-Path -Parent $MyInvocation.MyCommand.Path
$Sys = 'C:\ProgramData\LocalAI\sys'
$log = Join-Path $Tools 'Fix-System-Tasks-Log.txt'
function Say($m, $c = 'Gray') { $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $m"; Write-Host $m -ForegroundColor $c; Add-Content $log $line }
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Say 'This needs admin rights: double-click Fix-System-Tasks.bat (it asks Windows for them).' Red; exit 1 }
try {
    New-Item -ItemType Directory -Force $Sys | Out-Null
    # only Administrators and SYSTEM may write; users may read and run
    & icacls $Sys /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null
    foreach ($f in 'Set-GPUPower.ps1', 'HW-Logger.ps1') {
        Copy-Item (Join-Path $Tools $f) (Join-Path $Sys $f) -Force
        Say "copied $f to $Sys" Green
    }
    $fixes = @{ 'GPU Power Budget' = 'Set-GPUPower.ps1'; 'LocalAI HW Logger' = 'HW-Logger.ps1' }
    foreach ($name in $fixes.Keys) {
        $t = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        if (-not $t) { Say "task '$name' is not installed here - nothing to change" Yellow; continue }
        $acts = foreach ($a in $t.Actions) {
            $arg = [string]$a.Arguments
            $new = $arg -replace [regex]::Escape((Join-Path $Tools $fixes[$name])), (Join-Path $Sys $fixes[$name])
            $new = $new -replace ('(?i)C:\\LocalAI\\Tools\\' + [regex]::Escape($fixes[$name])), (Join-Path $Sys $fixes[$name])   # Nov 28: in brackets, or the comma glues the replacement onto the pattern
            New-ScheduledTaskAction -Execute $a.Execute -Argument $new
        }
        Set-ScheduledTask -TaskName $name -Action $acts | Out-Null
        Say "task '$name' now runs $(Join-Path $Sys $fixes[$name])" Green
    }
    # LibreHardwareMonitor (task LocalAI-HardwareMonitor, highest rights): its .exe / .dll files read-only for users; its logs stay writable
    $lhm = Join-Path $Tools 'LibreHardwareMonitor'
    if (Test-Path $lhm) {
        $n = 0
        foreach ($f in Get-ChildItem $lhm -File -Include '*.exe', '*.dll', '*.config' -Recurse) {
            & icacls $f.FullName /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F' '*S-1-5-32-545:RX' | Out-Null; $n++
        }
        Say "LibreHardwareMonitor: $n program file(s) made read-only for users (logs still writable)" Green
    }
    Say 'Done. Nothing else was changed.' Green
} catch { Say "STOPPED: $($_.Exception.Message)" Red; exit 1 }
