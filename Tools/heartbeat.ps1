# heartbeat.ps1 - a background script's sign of life for Local-Brain (Dec 8: GPU-Watch and the asset sync had stopped on Dec 5
# and nobody noticed for three days). Dot-source it, then call Write-Heartbeat on every loop:
#
#   . (Join-Path $PSScriptRoot 'heartbeat.ps1')
#   Write-Heartbeat 'gpuwatch' 'logging' -EveryS 10 -QuietAfter 120
#
# It writes <Local-Brain folder>\Logs\heartbeat\<name>.json: {"name", "time" (Unix seconds), "pid", "status", "every", "quiet_after"}.
# The panel (Panel\parts\94j_heartbeat.py) calls a service quiet when that time is older than quiet_after (or every x 3, at least
# a minute). -EveryS also limits how often the file is written (a loop that runs every second writes it every EveryS seconds).
# Name = the service's name on the panel's Services page (gpuwatch, assetsync, mailbox...). Never stops the caller: errors are ignored.
if (-not $script:HbLast) { $script:HbLast = @{} }
function Write-Heartbeat([string]$Name, [string]$Status = 'ok', [int]$EveryS = 0, [int]$QuietAfter = 0) {
    try {
        $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        if ($EveryS -gt 0 -and $script:HbLast.ContainsKey($Name) -and ($now - $script:HbLast[$Name]) -lt $EveryS) { return }
        $script:HbLast[$Name] = $now
        $root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }
        $dir = Join-Path $root 'Logs\heartbeat'
        if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
        $b = [ordered]@{ name = $Name; time = $now; pid = $PID; status = $Status; every = $EveryS; quiet_after = $QuietAfter }
        $file = Join-Path $dir "$Name.json"; $tmp = "$file.$PID.tmp"
        [IO.File]::WriteAllText($tmp, ($b | ConvertTo-Json -Compress))
        Move-Item -Force $tmp $file
    } catch { }
}
