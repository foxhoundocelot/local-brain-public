# Merge-When-Idle.ps1 - queue a git branch for Local-Brain without disturbing running work (update gate, Panel\parts\94z_update_gate.py, Dec 7 2026).
#   1. checks the branch merges cleanly and passes the smoke test, in a throw-away copy (git worktree) - the live files are not touched
#   2. hands the merge to Local-Brain's update gate: it merges when nothing is running on the hub and nothing is held on the Callosum
#      board, then restarts by handoff (the old copy keeps running if the new one does not load)
# Usage: Merge-When-Idle.bat <branch> [-Port 8190] [-SkipSmoke]
param([Parameter(Mandatory)][string]$Branch, [int]$Port = 8190, [switch]$SkipSmoke)
$ErrorActionPreference = 'Stop'
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c }
# Windows PowerShell 5.1 turns a native program's stderr into an error record; with 'Stop' that ends the script, so git's
# "Preparing worktree ..." killed it. Native calls go through Run-Native: stderr is plain text, success is judged by $LASTEXITCODE.
function Run-Native {
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $exe, $rest = $args[0], @($args | Select-Object -Skip 1)
    try { & $exe @rest 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $eap }
}
function Run-Git { Run-Native git @args }
if (-not (Test-Path (Join-Path $Root '.git'))) { Say "$Root is not a git copy. This install updates from About > Updates." Red; exit 1 }
Run-Git -C $Root rev-parse --verify --quiet "$Branch^{commit}" | Out-Null
if ($LASTEXITCODE -ne 0) { Say "No branch called $Branch." Red; exit 1 }
$ahead = (Run-Git -C $Root rev-list --count "HEAD..$Branch" | Select-Object -Last 1).Trim()
if ($ahead -eq '0') { Say "$Branch has nothing that is not already in. Nothing to do." Yellow; exit 0 }
Say "$Branch adds $ahead commit(s)."

# 1. the check, in a throw-away worktree
$wt = Join-Path $env:TEMP ('lb-merge-check-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
Run-Git -C $Root worktree add --detach $wt HEAD | Out-Null
try {
    Run-Git -C $wt merge --no-edit $Branch | Out-Null
    if ($LASTEXITCODE -ne 0) {
        $conf = (Run-Git -C $wt diff --name-only --diff-filter=U) -join ', '
        Say "$Branch does not merge cleanly (conflicts: $conf). Nothing was queued; the live files are untouched." Red; exit 1
    }
    Say 'Merges cleanly.' Green
    if (-not $SkipSmoke) {
        $py = @("$Root\Python\python.exe", "$Root\ComfyUI\.venv\Scripts\python.exe") + @((Get-Command python.exe -ErrorAction SilentlyContinue).Source) |
              Where-Object { $_ -and (Test-Path $_) -and ($_ -notmatch 'WindowsApps') } | Select-Object -First 1
        if (-not $py) { Say 'No Python found for the smoke test; skipping it.' Yellow }
        else {
            Say 'Smoke test of the merged copy (a demo panel on a spare port, about a minute)...'
            $out = Run-Native $py (Join-Path $wt 'Tools\smoke.py') (Join-Path $wt 'Panel') --quick | Out-String
            if ($LASTEXITCODE -ne 0) {
                Say $out Yellow
                $a = Read-Host 'The smoke test found problems (above). Queue the merge anyway? (y/N)'
                if ($a -notmatch '^[yY]') { Say 'Not queued.' Yellow; exit 1 }
            } else { Say 'Smoke test passed.' Green }
        }
    }
} finally {
    Run-Git -C $Root worktree remove --force $wt | Out-Null
}

# 2. hand it to the gate (or merge straight away when Local-Brain is not running: nothing to disturb)
$up = [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
if (-not $up) {
    Run-Git -C $Root merge --no-edit $Branch
    if ($LASTEXITCODE -ne 0) { Run-Git -C $Root merge --abort | Out-Null; Say 'The merge stopped; nothing changed.' Red; exit 1 }
    Say "Local-Brain is not running, so $Branch is merged now. It loads at the next start." Green; exit 0
}
try {
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/x/update-gate" -Method Post -ContentType 'application/json' -TimeoutSec 30 `
         -Body (@{ action = 'merge'; branch = $Branch } | ConvertTo-Json)
    Say $r.message Green
    if ($r.waiting_for) { Say ('Waiting for: ' + ($r.waiting_for -join '; ')) }
    Say 'Watch it on the strip at the top of the Local-Brain window. Restart now / Cancel are there too.'
} catch {
    Say "Local-Brain did not take it: $($_.ErrorDetails.Message)$($_.Exception.Message)" Red
    Say 'Is this Local-Brain new enough to have the update gate (Panel\parts\94z_update_gate.py)?' Yellow; exit 1
}
