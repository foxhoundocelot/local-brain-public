# Sync-Assets.ps1 - copies finished assets from the hub to the storage folder named in Panel\site.json (storage.asset_sync).
#
#   C:\LocalAI\Assets\<set>\<name>\   ->   <library>\Generated\<set>\<name>\
#
# - Only FINISHED assets: when the queue has a folder Queue\State\<name>\, it waits for build.done there.
#   Folders the queue doesn't know (write-ups, hand-made extras) are copied once nothing in them changed for 10 min.
# - Copy only, never deletes on either side. The Dell keeps its own copies.
# - A redone asset (Redo / Rebuild) is copied again once it is finished again.
# - If the Z440 is off or unreachable it just tries again next pass.
# Run once:  Sync-Assets.ps1          Background:  Sync-Assets.ps1 -Watch   (started by Launch-All at login)
#
# Unity Inbox (added Nov 15): files dropped in C:\LocalAI\Transfers\Unity Inbox\<Project>\... are MOVED every 20 s to
#   <cluster>\Unity Inbox\<Project>\...  where LocalAIInbox.cs inside the open Unity project pulls them in when Unity is idle.
#   Each file is copied as <name>.part, renamed when complete, then removed here - so Unity never sees a half file.
#   Where it goes: Panel\site.json storage.unity_inbox (list) if set, else N:\Unity Inbox.
param([switch]$Watch, [int]$EveryMin = 5)

$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # E1: no fixed C:\LocalAI
$src    = "$Root\Assets"
$state  = "$Root\Queue\State"
$logD   = "$Root\Logs"
# E1: where finished assets go comes from Panel\site.json (storage.asset_sync, e.g. N:\Generated); nothing set = sync is off
$site   = try { Get-Content "$Root\Panel\site.json" -Raw | ConvertFrom-Json } catch { $null }
$targets = @(if ($site -and $site.storage -and $site.storage.asset_sync) { $site.storage.asset_sync })   # one folder, or a list tried in order
$target = ($targets -join ' or ')
$log    = "$logD\Asset-Sync-Log.txt"
$memF   = "$logD\asset-sync-state.json"
New-Item -ItemType Directory -Force $logD | Out-Null

# Dec 8: a sign of life for the panel (Logs\heartbeat\assetsync.json), so a stopped sync is noticed
if (Test-Path (Join-Path $PSScriptRoot 'heartbeat.ps1')) { . (Join-Path $PSScriptRoot 'heartbeat.ps1') } else { function Write-Heartbeat { } }
function Say($m) { $l = "$(Get-Date -Format 'MM-dd HH:mm:ss')  $m"; Write-Host $l; Add-Content $log $l }

# only one copy running
$mx = New-Object Threading.Mutex($false, 'Local\LocalAI-AssetSync')
if (-not $mx.WaitOne(0)) { Write-Host 'Asset sync is already running.'; exit }

function Library {
    # the first storage folder from site.json whose drive or share answers (e.g. N:\Generated, then \\PC\Cluster\Generated)
    foreach ($t in $targets) {
        $p = Split-Path -Parent ([string]$t)
        if ($p -and (Test-Path $p)) { return [string]$t }
    }
    return $null
}
$inboxSrc = "$Root\Transfers\Unity Inbox"
$inboxTargets = @(if ($site -and $site.storage -and $site.storage.unity_inbox) { $site.storage.unity_inbox }
                  else { @('N:\Unity Inbox') })     # repo split: this cluster's share is in site.json storage.unity_inbox
New-Item -ItemType Directory -Force $inboxSrc | Out-Null

function InboxPass {
    $files = @(Get-ChildItem $inboxSrc -File -Recurse -ErrorAction SilentlyContinue |
               Where-Object { $_.Name -notlike '*.part' -and $_.Name -notlike '~*' -and
                              ((Get-Date) - $_.LastWriteTime).TotalSeconds -gt 15 })     # let the writer finish first
    if (-not $files.Count) { return }
    $dstRoot = $null
    foreach ($t in $inboxTargets) { $p = Split-Path -Parent ([string]$t); if ($p -and (Test-Path $p)) { $dstRoot = [string]$t; break } }
    if (-not $dstRoot) { Say "unity inbox: cluster not reachable ($($inboxTargets -join ' or ')) - $($files.Count) file(s) waiting"; return }
    $n = 0
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($inboxSrc.Length).TrimStart('\')
        $dst = Join-Path $dstRoot $rel
        try {
            New-Item -ItemType Directory -Force (Split-Path -Parent $dst) | Out-Null
            Copy-Item -LiteralPath $f.FullName -Destination "$dst.part" -Force -ErrorAction Stop
            if ((Get-Item -LiteralPath "$dst.part").Length -ne $f.Length) { throw "size mismatch after copy" }
            if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Force -ErrorAction Stop }
            Rename-Item -LiteralPath "$dst.part" -NewName (Split-Path -Leaf $dst) -ErrorAction Stop
            Remove-Item -LiteralPath $f.FullName -Force -ErrorAction Stop
            $n++
        } catch { Say "unity inbox: FAILED $rel ($($_.Exception.Message)) - will retry" }
    }
    # tidy empty sub-folders here (keep the project folders themselves)
    Get-ChildItem $inboxSrc -Directory -Recurse -ErrorAction SilentlyContinue | Sort-Object { $_.FullName.Length } -Descending |
        Where-Object { $_.Parent.FullName -ne $inboxSrc -and -not (Get-ChildItem $_.FullName -Force -ErrorAction SilentlyContinue) } |
        ForEach-Object { Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue }
    if ($n) { Say "unity inbox: moved $n file(s) to $dstRoot" }
}

function Load-Mem { try { $h = @{}; (Get-Content $memF -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $h[$_.Name] = $_.Value }; $h } catch { @{} } }

function Pass {
    $lib = Library
    if (-not $target) { Say "asset sync is not set up (no storage.asset_sync in site.json) - nothing to do"; return }
    if (-not $lib) { Say "storage folder not reachable ($target) - trying again later"; return }
    $dstRoot = $lib
    New-Item -ItemType Directory -Force $dstRoot | Out-Null
    $mem = Load-Mem; $copied = 0; $changed = $false
    foreach ($set in Get-ChildItem $src -Directory -ErrorAction SilentlyContinue) {
        foreach ($a in Get-ChildItem $set.FullName -Directory -ErrorAction SilentlyContinue) {
            $key = "$($set.Name)\$($a.Name)"
            $files = @(Get-ChildItem $a.FullName -File -Recurse -ErrorAction SilentlyContinue)
            if (-not $files.Count) { continue }
            $newest = ($files | Measure-Object LastWriteTimeUtc -Maximum).Maximum
            $stamp = "$($newest.Ticks)/$($files.Count)"
            if ($mem[$key] -eq $stamp) { continue }                              # nothing new since last copy
            if (Test-Path (Join-Path $a.FullName 'needs_review.txt')) { continue }   # the review flagged it: held back until Approve / Redo
            $st = Join-Path $state $a.Name
            if (Test-Path $st) { if (-not (Test-Path "$st\build.done")) { continue } }   # queue still working on it
            elseif (((Get-Date).ToUniversalTime() - $newest).TotalMinutes -lt 10) { continue }  # settle time
            $dst = Join-Path $dstRoot $key
            robocopy $a.FullName $dst /E /FFT /R:2 /W:5 /NP /NFL /NDL /NJH /NJS | Out-Null
            if ($LASTEXITCODE -lt 8) { $mem[$key] = $stamp; $changed = $true; $copied++; Say "copied $key ($($files.Count) files)" }
            else { Say "FAILED to copy $key (robocopy code $LASTEXITCODE) - will retry" }
        }
    }
    if ($changed) { $mem | ConvertTo-Json | Set-Content $memF }
    if ($copied) { Say "pass done: $copied asset(s) copied to $dstRoot" }
}

Say "=== Asset sync started ($(if ($Watch) { "watching, every $EveryMin min" } else { 'one pass' })) ==="
do {
    if ($Watch) { Write-Heartbeat 'assetsync' 'copying' -QuietAfter 1200 }      # a one-time pass writes none (it is not a service)
    try { Pass } catch { Say "error: $($_.Exception.Message)" }
    try { InboxPass } catch { Say "unity inbox error: $($_.Exception.Message)" }
    if ($Watch) {   # assets every $EveryMin min, the Unity Inbox every 20 s in between
        $until = (Get-Date).AddMinutes($EveryMin)
        while ((Get-Date) -lt $until) { Start-Sleep -Seconds 20; Write-Heartbeat 'assetsync' 'watching' -EveryS 20 -QuietAfter 1200; try { InboxPass } catch { Say "unity inbox error: $($_.Exception.Message)" } }
    }
} while ($Watch)
