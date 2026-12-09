# Rollback-Update.ps1 - the update watchdog (block E7). Started by Local-Brain right after it swapped in a new version.
# 1. waits for the old copy to close (the safe restart waits for running jobs, so this can take a while)
# 2. gives the new version 2 minutes to answer as <Want>; if it does not, puts the backup back and starts Local-Brain again
#   -Now : put the backup back straight away ("Go back to <previous version>" on the About page)
param([Parameter(Mandatory)][string]$Root, [int]$Port = 8190, [string]$Want = '', [Parameter(Mandatory)][string]$Backup, [int]$WaitS = 120, [switch]$Now)
$log = Join-Path $Root 'Logs\updates.log'
function L($m) { New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null; Add-Content $log ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $m) }
function Ver { try { (Invoke-RestMethod "http://127.0.0.1:$Port/api/e/site" -TimeoutSec 4).version } catch { '' } }
function Restore([string]$why) {
    L "rolling back: $why"
    Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -like "*$Root\Panel\panel.py*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep 3
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [IO.Compression.ZipFile]::OpenRead($Backup)
    try {
        $keep = @{}
        foreach ($e in $z.Entries) {
            if (-not $e.Name) { continue }
            $t = Join-Path $Root $e.FullName; New-Item -ItemType Directory -Force (Split-Path $t) | Out-Null
            [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $t, $true); $keep[$t.ToLower()] = 1
        }
        foreach ($f in Get-ChildItem (Join-Path $Root 'Panel\parts') -Filter '*.py') { if (-not $keep[$f.FullName.ToLower()]) { Move-Item $f.FullName (Join-Path $Root "Old\$($f.Name).rolled-back") -Force } }
    } finally { $z.Dispose() }
    $from = if ($Want) { $Want } else { 'the newer version' }
    $info = @{ at = (Get-Date -Format 'yyyy-MM-dd HH:mm'); from = $from; backup = (Split-Path $Backup -Leaf); why = $why } | ConvertTo-Json
    New-Item -ItemType Directory -Force (Join-Path $Root 'Updates') | Out-Null
    Set-Content (Join-Path $Root 'Updates\rolled-back.json') $info -Encoding UTF8
    Remove-Item (Join-Path $Root 'Updates\pending.json') -ErrorAction SilentlyContinue
    $env:LOCALAI_ROOT = $Root
    Start-Process powershell.exe -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$Root\Panel\Start-Panel.ps1`"", '-StartAll', '-NoWindow', '-Port', "$Port"
    L 'old version restored and started'
}
if ($Now) { Restore 'the owner asked to go back'; exit }
L "watching the update to $Want"
$old = Ver; $t0 = Get-Date
$miss = 0                                                                                 # audit A95: one slow answer is not "closed"
while (((Get-Date) - $t0).TotalMinutes -lt 45) {
    $v = Ver
    if ($v -eq $Want) { break }
    if (-not $v) { $miss++; if ($miss -ge 3) { break } } else { $miss = 0 }
    Start-Sleep 5
}      # the old copy is still finishing jobs
$t1 = Get-Date
while (((Get-Date) - $t1).TotalSeconds -lt $WaitS) {
    if ((Ver) -eq $Want -and -not (Test-Path (Join-Path $Root 'Updates\pending.json'))) { L "$Want is up and healthy"; exit }
    Start-Sleep 5
}
Restore "$Want did not come up healthy within $WaitS seconds"
