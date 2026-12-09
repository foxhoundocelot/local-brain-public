# Update-Guard.ps1 - dot-sourced by Start-Panel.ps1 before it starts the panel (audit A96, Nov 26).
# An update writes Updates\pending.json with state "swapping" BEFORE it replaces any file and "swapped" when every file is in.
#   - "swapping" found at start: the swap was cut off (crash, power cut) and the parts are a mix of old and new.
#     The backup is put back now (Rollback-Update.ps1 -Now, which starts Local-Brain again itself).
#   - "swapped" (or an older pending.json without a state) and no watchdog running: the watchdog never started or died with
#     the PC. It is started again, so a new version that does not come up healthy still rolls back.
# Returns 'none', 'rollback' (the caller must not start the panel) or 'watch'.
function Invoke-LBUpdateGuard([string]$Root, [int]$Port = 8190) {
    $pf = Join-Path $Root 'Updates\pending.json'
    if (-not (Test-Path -LiteralPath $pf)) { return 'none' }
    try { $p = Get-Content -LiteralPath $pf -Raw | ConvertFrom-Json } catch { return 'none' }
    $wd = Join-Path $Root 'Tools\Rollback-Update.ps1'
    $bak = [string]$p.backup
    if (-not $bak -or -not (Test-Path -LiteralPath $bak) -or -not (Test-Path -LiteralPath $wd)) { return 'none' }
    if ($p.port -and [int]$p.port -ne $Port) { return 'none' }          # another hub on this PC (a test port) owns it
    $log = Join-Path $Root 'Logs\updates.log'
    function Write-GuardLog($m) { try { New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null; Add-Content $log ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  start guard: ' + $m) } catch { } }
    $base = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$wd`"", '-Root', "`"$Root`"", '-Port', "$Port", '-Backup', "`"$bak`"")
    if ([string]$p.state -eq 'swapping') {
        Write-GuardLog "the update to $($p.to) was cut off while swapping files: putting $([IO.Path]::GetFileName($bak)) back"
        Start-Process powershell.exe -WindowStyle Hidden -ArgumentList ($base + '-Now')
        return 'rollback'
    }
    $watching = @(Get-CimInstance Win32_Process -Filter "Name like 'powershell%'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*Rollback-Update.ps1*' })
    if ($watching.Count -eq 0) {
        Write-GuardLog "pending update to $($p.to) has no watchdog: starting one"
        Start-Process powershell.exe -WindowStyle Hidden -ArgumentList ($base + @('-Want', [string]$p.to, '-WaitS', '180'))
        return 'watch'
    }
    return 'none'
}
