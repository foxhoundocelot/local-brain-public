# Cleanup-LocalAI.ps1 - tidies C:\LocalAI (and the scrapped Buddy Sculptor folder on D:).
#
# Nothing is deleted. Unwanted things are MOVED into a "_DELETE_THIS" folder on the same drive:
#     C:\LocalAI\_DELETE_THIS\<date-time>\...      (same folder layout as where they came from)
#     D:\_DELETE_THIS\<date-time>\...
# Look through it, then delete that folder yourself when you're happy. An Undo script inside it puts everything back.
#
#   Cleanup-LocalAI.ps1            shows what it WOULD do (dry run) and writes the plan to a text file
#   Cleanup-LocalAI.ps1 -Apply     does EXACTLY the plan the last dry run showed (Cleanup-Plan-latest.json, made in the last
#                                  2 hours); it does not look again (audit A110, Nov 26: it used to re-scan, so YES applied to a
#                                  slightly different list than the one shown). Anything gone or changed since is skipped.
#   (Cleanup-LocalAI.bat runs the dry run, then asks you to type YES before applying.)
#
# Never touched: Panel\Old, Tools\Old, C:\LocalAI\Old (your backups), anything in a folder with approved.txt /
# APPROVED.txt, panel-config.json, keys, the live Jobs.txt / Queue files, and anything changed in the last 3 days
# (except the items listed by name below).
param([switch]$Apply, [int]$KeepDays = 3, [string]$Root = 'C:\LocalAI')

$ErrorActionPreference = 'Stop'
$root   = $Root.TrimEnd('\')
$latest = "$root\Cleanup-Plan-latest.json"
function Q([string]$s) { "'" + ($s -replace "'", "''") + "'" }       # audit A110: a path with an apostrophe broke the undo lines
$stamp  = Get-Date -Format 'yyyyMMdd-HHmm'
$cutoff = (Get-Date).AddDays(-$KeepDays)
$plan   = New-Object System.Collections.ArrayList     # items to move to _DELETE_THIS
$tidy   = New-Object System.Collections.ArrayList     # items to move somewhere tidier (kept)

function Add-Del($path, $why) {
    if (-not (Test-Path -LiteralPath $path)) { return }
    if ($path -match '\\(Panel|Tools)\\Old\\' -or $path -like "$root\Old\*") { return }
    if ($path -match 'panel-config\.json$|apikey') { return }
    $dir = if ((Get-Item -LiteralPath $path).PSIsContainer) { $path } else { Split-Path $path }
    if ((Test-Path "$dir\approved.txt") -or (Test-Path "$dir\APPROVED.txt")) { return }
    [void]$plan.Add([pscustomobject]@{ Path = $path; Why = $why; Size = (Get-Size $path) })
}
function Add-Tidy($path, $dest, $why) {
    if (-not (Test-Path -LiteralPath $path)) { return }
    if ($plan | Where-Object { $_.Path -eq $path }) { return }        # already going to _DELETE_THIS
    [void]$tidy.Add([pscustomobject]@{ Path = $path; Dest = $dest; Why = $why; Size = (Get-Size $path) })
}
function Get-Size($p) {
    $i = Get-Item -LiteralPath $p
    if (-not $i.PSIsContainer) { return $i.Length }
    $s = (Get-ChildItem -LiteralPath $p -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
    if ($s) { return [long]$s } else { return 0 }
}
function Old($item) { return $item.LastWriteTime -lt $cutoff }
function MB($b) { '{0:N1} MB' -f ($b / 1MB) }

# ---------- 1. things known to be unwanted ----------
Add-Del "$root\Assets\BattleBuddies\h3d_rig_limbs_final.py" 'stray copy of a rig script (put there by mistake)'
if ($root -eq 'C:\LocalAI') { Add-Del 'D:\BuddySculptor' 'Buddy Sculptor was scrapped (the Gemini parts live on in Assets\Sculptor)' }
foreach ($n in 'bodega_clerk_organic_albedo.png', 'bodega_clerk_tpose_organic_albedo.png', 'citizen_01_organic_albedo.png') {
    Add-Del "$root\Tools\$n" 'texture left behind in Tools by an old test'
}

# ---------- 2. leftovers from redos: Queue\State\<name>\old ----------
Get-ChildItem "$root\Queue\State" -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $o = Join-Path $_.FullName 'old'
    if (Test-Path $o) {
        $newest = Get-ChildItem $o -Recurse -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $newest -or $newest.LastWriteTime -lt $cutoff) { Add-Del $o "files replaced by a redo ($($_.Name))" }
    }
    # review pictures from the old reviewer (the new one uses review_model_*.png)
    # audit A110: these too keep anything from the last $KeepDays days, as promised at the top
    Get-ChildItem $_.FullName -File -Filter 'review_game_*.png' -ErrorAction SilentlyContinue | Where-Object { Old $_ } | ForEach-Object { Add-Del $_.FullName 'old review picture (replaced)' }
    Get-ChildItem $_.FullName -File -Filter 'review_vox_*.png'  -ErrorAction SilentlyContinue | Where-Object { Old $_ } | ForEach-Object { Add-Del $_.FullName 'old review picture (replaced)' }
}

# ---------- 3. old task-runner results and test renders ----------
Get-ChildItem "$root\Claude-Tasks\out" -File -ErrorAction SilentlyContinue | Where-Object { Old $_ } | ForEach-Object { Add-Del $_.FullName "task result / test render older than $KeepDays days" }
Get-ChildItem "$root\Claude-Tasks\in\done" -File -ErrorAction SilentlyContinue | Where-Object { Old $_ } | ForEach-Object { Add-Del $_.FullName "finished task request older than $KeepDays days" }

# ---------- 4. old rotated logs ----------
foreach ($n in 'GPU-Watch-Log-prev2.csv', 'GPU-Watch-Log-prev3.csv', 'Crash-Check.txt', 'GPU-Check.txt', 'Tidy-Desktop-Log.txt') {
    $f = Get-Item "$root\Logs\$n" -ErrorAction SilentlyContinue
    if ($f -and (Old $f)) { Add-Del $f.FullName 'old log' }
}

# ---------- 5. handoff drafts: several saves of the same note, keep the newest ----------
Get-ChildItem "$root\Handoff" -File -Filter 'HANDOFF-*-2026*.md' -ErrorAction SilentlyContinue |
    Group-Object { $_.BaseName -replace '-\d{8}-\d{4}$', '' } | ForEach-Object {
        $_.Group | Sort-Object LastWriteTime -Descending | Select-Object -Skip 1 | Where-Object { Old $_ } | ForEach-Object { Add-Del $_.FullName 'older draft of the same handoff note' }
    }

# ---------- organise (kept, just moved somewhere tidier) ----------
Get-ChildItem "$root\Tools" -File -Filter 'Run-Queue-before-*.ps1' -ErrorAction SilentlyContinue | ForEach-Object { Add-Tidy $_.FullName "$root\Tools\Old\$($_.Name)" 'backup of Run-Queue -> Tools\Old' }
Get-ChildItem "$root\Handoff" -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-7) -and $_.Extension -eq '.md' -and $_.Name -notlike 'HANDOFF.md' } |
    ForEach-Object { Add-Tidy $_.FullName "$root\Handoff\Archive\$($_.Name)" 'handoff note older than a week -> Handoff\Archive' }

# ---------- just a list for you (nothing moved): older versions of assets that have a newer _vN ----------
$review = New-Object System.Collections.ArrayList
Get-ChildItem "$root\Assets" -Directory -ErrorAction SilentlyContinue | ForEach-Object {
    $names = @(Get-ChildItem $_.FullName -Directory | ForEach-Object Name)
    foreach ($n in $names) {
        $base = $n -replace '_v\d+$', ''
        $mine = if ($n -match '_v(\d+)$') { [int]$Matches[1] } else { 1 }
        $newer = $names | Where-Object { $_ -match "^$([regex]::Escape($base))_v(\d+)$" -and [int]$Matches[1] -gt $mine }
        if ($newer) { [void]$review.Add("$($_.Name)\$n  (newer: $(@($newer) -join ', '))") }
    }
}

if ($Apply) {
    # audit A110: apply the plan the dry run showed, not a fresh scan
    if (-not (Test-Path -LiteralPath $latest)) { Write-Host 'No plan to apply: run the dry run first (Cleanup-LocalAI.bat does).' -ForegroundColor Red; exit 1 }
    $saved = Get-Content -LiteralPath $latest -Raw | ConvertFrom-Json
    if (((Get-Date) - [datetime]$saved.made).TotalHours -gt 2) { Write-Host 'The last plan is more than 2 hours old: run the dry run again first.' -ForegroundColor Red; exit 1 }
    $stamp = [string]$saved.stamp
    $plan = New-Object System.Collections.ArrayList; foreach ($x in @($saved.plan)) { if ($x) { [void]$plan.Add($x) } }
    $tidy = New-Object System.Collections.ArrayList; foreach ($x in @($saved.tidy)) { if ($x) { [void]$tidy.Add($x) } }
    $review = @($saved.review)
}

# ---------- show the plan ----------
$lines = @("Cleanup plan $stamp  ($(if ($Apply) { 'APPLYING' } else { 'dry run - nothing moved' }))", '')
$tot = ($plan | Measure-Object Size -Sum).Sum; if (-not $tot) { $tot = 0 }
$lines += "MOVE TO _DELETE_THIS: $($plan.Count) item(s), $(MB $tot)"
foreach ($g in ($plan | Group-Object Why)) {
    $lines += ''
    $lines += "  $($g.Name)  [$($g.Count), $(MB (($g.Group | Measure-Object Size -Sum).Sum))]"
    $g.Group | Select-Object -First 12 | ForEach-Object { $lines += "      $($_.Path)" }
    if ($g.Count -gt 12) { $lines += "      ... and $($g.Count - 12) more" }
}
$lines += ''; $lines += "TIDY (kept, moved somewhere neater): $($tidy.Count) item(s)"
$tidy | ForEach-Object { $lines += "      $($_.Path)  ->  $($_.Dest)" }
$lines += ''; $lines += "FOR YOU TO DECIDE (not moved): older asset versions that have a newer _vN: $($review.Count)"
$review | ForEach-Object { $lines += "      $_" }
$planFile = "$root\Cleanup-Plan-$stamp.txt"
$lines | Set-Content -Encoding UTF8 $planFile
if (-not $Apply) {      # audit A110: the exact list, as data, for -Apply
    [ordered]@{ stamp = $stamp; made = (Get-Date -Format s); keep_days = $KeepDays
                plan = @($plan | ForEach-Object { [ordered]@{ Path = $_.Path; Why = $_.Why; Size = $_.Size } })
                tidy = @($tidy | ForEach-Object { [ordered]@{ Path = $_.Path; Dest = $_.Dest; Why = $_.Why; Size = $_.Size } })
                review = @($review) } | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 -LiteralPath $latest
}
$lines | ForEach-Object { Write-Host $_ }
Write-Host ''; Write-Host "Plan saved: $planFile" -ForegroundColor Cyan
if (-not $Apply) { Write-Host 'Dry run only. Run with -Apply (or answer YES in the .bat) to do it.' -ForegroundColor Yellow; return }

# ---------- apply ----------
$undo = New-Object System.Collections.ArrayList
[void]$undo.Add('# Undo-Cleanup: moves everything from this cleanup back where it was. Run it with PowerShell.')
$moved = 0; $failed = 0
function Move-One($src, $dst) {
    $parent = Split-Path $dst
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    Move-Item -LiteralPath $src -Destination $dst -Force
}
foreach ($it in $plan) {
    if (-not (Test-Path -LiteralPath $it.Path)) { Write-Host "  gone since the plan, skipped: $($it.Path)" -ForegroundColor DarkGray; continue }
    $drive = $it.Path.Substring(0, 2)
    $bin = if ($drive -ieq 'C:') { "$root\_DELETE_THIS\$stamp" } else { "$drive\_DELETE_THIS\$stamp" }
    $dst = Join-Path $bin ($it.Path.Substring(3))
    try { Move-One $it.Path $dst; $moved++; [void]$undo.Add("Move-Item -LiteralPath $(Q $dst) -Destination $(Q $it.Path) -Force") }
    catch { $failed++; Write-Host "  could not move $($it.Path): $($_.Exception.Message)" -ForegroundColor Red }
}
foreach ($it in $tidy) {
    if (-not (Test-Path -LiteralPath $it.Path)) { Write-Host "  gone since the plan, skipped: $($it.Path)" -ForegroundColor DarkGray; continue }
    try { Move-One $it.Path $it.Dest; $moved++; [void]$undo.Add("Move-Item -LiteralPath $(Q $it.Dest) -Destination $(Q $it.Path) -Force") }
    catch { $failed++; Write-Host "  could not move $($it.Path): $($_.Exception.Message)" -ForegroundColor Red }
}
$undoFile = "$root\_DELETE_THIS\$stamp\Undo-Cleanup-$stamp.ps1"
if (-not (Test-Path (Split-Path $undoFile))) { New-Item -ItemType Directory -Force -Path (Split-Path $undoFile) | Out-Null }
$undo | Set-Content -Encoding UTF8 $undoFile
Copy-Item $planFile "$root\_DELETE_THIS\$stamp\" -Force
Move-Item -LiteralPath $latest "$root\_DELETE_THIS\$stamp\Cleanup-Plan-$stamp.json" -Force      # a plan is applied once
Write-Host ''
Write-Host "Done: $moved moved, $failed could not be moved." -ForegroundColor Green
Write-Host "Check $root\_DELETE_THIS\$stamp (and D:\_DELETE_THIS\$stamp), then delete them when you're happy." -ForegroundColor Green
Write-Host "Changed your mind? Run $undoFile" -ForegroundColor Green
