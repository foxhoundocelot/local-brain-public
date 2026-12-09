# A110: Cleanup-LocalAI.ps1 on a temp folder (never C:\LocalAI): keeps recent review pictures / handoff drafts, -Apply does
# exactly the shown plan, undo works with an apostrophe in a path.
# Run: powershell -NoProfile -ExecutionPolicy Bypass -File Tools\tests\security-nov26\t_a110.ps1
$ErrorActionPreference = 'Stop'
$script:Results = @()
function Ok($name, $cond, $extra = '') { $script:Results += [bool]$cond; Write-Host ($(if ($cond) { 'PASS ' } else { 'FAIL ' }) + $name + $(if ($extra) { "  $extra" })) }
$ps = (Resolve-Path (Join-Path $PSScriptRoot '..\..\Cleanup-LocalAI.ps1')).Path
$root = Join-Path $env:TEMP ('lbt-a110-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
function Mk($rel, $daysOld) { $p = Join-Path $root $rel; New-Item -ItemType Directory -Force (Split-Path $p) | Out-Null; Set-Content -LiteralPath $p 'x'; (Get-Item -LiteralPath $p).LastWriteTime = (Get-Date).AddDays(-$daysOld); $p }
$oldRev = Mk "Queue\State\Bob's Cart\review_game_1.png" 10
$newRev = Mk 'Queue\State\cart\review_game_2.png' 0
$oldDraft = Mk 'Handoff\HANDOFF-kc-2026-20261101-1000.md' 9
$newest = Mk 'Handoff\HANDOFF-kc-2026-20261125-1000.md' 0
$newDraft = Mk 'Handoff\HANDOFF-kc-2026-20261124-1000.md' 1
$out = & powershell -NoProfile -ExecutionPolicy Bypass -File $ps -Root $root 2>&1 | Out-String
$latest = Join-Path $root 'Cleanup-Plan-latest.json'
Ok 'dry run saves the plan as data' (Test-Path $latest)
$j = Get-Content $latest -Raw | ConvertFrom-Json
$paths = @($j.plan | ForEach-Object { $_.Path })
Ok 'old review picture planned' ($paths -contains $oldRev)
Ok 'review picture from today kept (KeepDays)' ($paths -notcontains $newRev)
Ok 'old handoff draft planned' ($paths -contains $oldDraft)
Ok 'handoff draft from yesterday kept (KeepDays)' ($paths -notcontains $newDraft -and $paths -notcontains $newest)
Ok 'nothing on D: in a test root' (-not ($paths | Where-Object { $_ -like 'D:\*' }))
# something new appears between the dry run and YES: it must NOT be moved
$late = Mk 'Queue\State\other\review_vox_9.png' 30
& powershell -NoProfile -ExecutionPolicy Bypass -File $ps -Root $root -Apply 2>&1 | Out-Null
Ok 'apply moved the planned files' (-not (Test-Path -LiteralPath $oldRev) -and -not (Test-Path -LiteralPath $oldDraft))
Ok 'apply did NOT move a file that was not in the shown plan' (Test-Path -LiteralPath $late)
Ok 'recent files untouched' ((Test-Path -LiteralPath $newRev) -and (Test-Path -LiteralPath $newDraft))
Ok 'the plan is used once' (-not (Test-Path $latest))
$undo = Get-ChildItem (Join-Path $root '_DELETE_THIS') -Recurse -Filter 'Undo-Cleanup-*.ps1' | Select-Object -First 1
& powershell -NoProfile -ExecutionPolicy Bypass -File $undo.FullName 2>&1 | Out-Null
Ok 'undo puts back a file with an apostrophe in its path' ((Test-Path -LiteralPath $oldRev) -and (Test-Path -LiteralPath $oldDraft))
$r2 = & powershell -NoProfile -ExecutionPolicy Bypass -File $ps -Root $root -Apply 2>&1 | Out-String
Ok 'apply without a fresh dry run refuses' ($r2 -match 'run the dry run first' -and (Test-Path -LiteralPath $oldRev))
Remove-Item $root -Recurse -Force
Write-Host ("{0}/{1} passed" -f ($script:Results | Where-Object { $_ }).Count, $script:Results.Count)
if ($script:Results -contains $false) { exit 1 }
