# Activity.ps1 - say what a PowerShell script is doing, so every status view shows it (the PowerShell side of Tools\activity.py,
# Dec 8 2026). Dot-source it, then:
#     . "$PSScriptRoot\Activity.ps1"
#     $id = Start-LBActivity 'walls pass: townhall' -Kind queue -By 'the asset queue'
#     Update-LBActivity $id -Progress 40 -Detail 'face 2 of 5'        # optional
#     Stop-LBActivity $id
# One small JSON file per job in <install>\Activity (the same files activity.py writes). The entry carries this PowerShell's
# process id, so it goes away by itself if the script dies before Stop-LBActivity. Nothing here ever throws: a status line
# must never stop the work it describes.
# The PC's name is the real host name ([Net.Dns]::GetHostName(), what Python's socket.gethostname() gives), not
# $env:COMPUTERNAME, which Windows cuts at 15 letters. A file a status view has open for an instant can not be replaced
# or deleted right then: both are tried again for about a second.
function Get-LBActivityPC {
    try { $n = [Net.Dns]::GetHostName(); if ($n) { return $n.ToUpper() } } catch { }
    return "$($env:COMPUTERNAME)".ToUpper()
}
$script:LBActivityDir = if ($env:LB_ACTIVITY_DIR) { $env:LB_ACTIVITY_DIR } else { Join-Path (Split-Path $PSScriptRoot -Parent) 'Activity' }

function Save-LBActivity($e) {
    try {
        New-Item -ItemType Directory -Force -Path $script:LBActivityDir | Out-Null
        $f = Join-Path $script:LBActivityDir "$($e.id).json"
        $tmp = "$f.$PID.tmp"
        [IO.File]::WriteAllText($tmp, ($e | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
        for ($i = 0; $i -lt 10; $i++) {
            try { Move-Item $tmp $f -Force -ErrorAction Stop; return } catch { Start-Sleep -Milliseconds (40 * ($i + 1)) }
        }
        Remove-Item $tmp -Force -ErrorAction SilentlyContinue
    } catch { }
}

function Start-LBActivity([string]$Name, [string]$Kind = '', [string]$By = '', [string]$Detail = '', [int]$ProcessId = $PID) {
    try {
        $now = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
        $slug = (($Name.ToLower() -replace '[^a-z0-9]+', '-').Trim('-'))
        if ($slug.Length -gt 32) { $slug = $slug.Substring(0, 32) }
        $id = '{0}-{1}-{2:x4}' -f $slug, $ProcessId, (Get-Random -Maximum 65535)
        $ps = 0
        try { $ps = ([DateTimeOffset](Get-Process -Id $ProcessId -ErrorAction Stop).StartTime).ToUnixTimeMilliseconds() / 1000.0 } catch { }
        Save-LBActivity ([ordered]@{ id = $id; name = $Name; kind = $Kind; pc = (Get-LBActivityPC); by = $By; detail = $Detail; started = $now
            heartbeat = $now; pid = $ProcessId; pid_started = $ps; progress = $null; beat_s = 0; max_min = 0; wrapper_pid = 0 })
        return $id
    } catch { return '' }
}

function Update-LBActivity([string]$Id, $Progress = $null, $Detail = $null) {
    if (-not $Id) { return }
    try {
        $f = Join-Path $script:LBActivityDir "$Id.json"
        $e = Get-Content $f -Raw -ErrorAction Stop | ConvertFrom-Json
        $e.heartbeat = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
        if ($null -ne $Progress) { $e.progress = $Progress }
        if ($null -ne $Detail) { $e.detail = "$Detail" }
        Save-LBActivity $e
    } catch { }
}

function Stop-LBActivity([string]$Id) {
    if (-not $Id) { return }
    $f = Join-Path $script:LBActivityDir "$Id.json"
    for ($i = 0; $i -lt 10; $i++) {
        try {
            if (-not (Test-Path -LiteralPath $f)) { return }
            Remove-Item -LiteralPath $f -Force -ErrorAction Stop; return
        } catch { Start-Sleep -Milliseconds (40 * ($i + 1)) }
    }
}
