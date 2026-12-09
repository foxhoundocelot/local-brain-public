# A96: Start-Panel's update guard, on a temp folder with a fake Rollback-Update.ps1 (it only writes down how it was called).
# Run: powershell -NoProfile -ExecutionPolicy Bypass -File Tools\tests\security-nov26\t_a96_guard.ps1
$ErrorActionPreference = 'Stop'
$script:Results = @()
function Ok($name, $cond, $extra = '') { $script:Results += [bool]$cond; Write-Host ($(if ($cond) { 'PASS ' } else { 'FAIL ' }) + $name + $(if ($extra) { "  $extra" })) }
. (Join-Path $PSScriptRoot '..\..\..\Panel\Update-Guard.ps1')
$root = Join-Path $env:TEMP ('lbt-a96-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
foreach ($d in 'Updates', 'Tools', 'Old', 'Logs') { New-Item -ItemType Directory -Force (Join-Path $root $d) | Out-Null }
$bak = Join-Path $root 'Old\Local-Brain-1.0-before-1.1.zip'; Set-Content $bak 'zip'
$mark = Join-Path $root 'called.txt'
Set-Content (Join-Path $root 'Tools\Rollback-Update.ps1') ('Set-Content -LiteralPath ''' + $mark + ''' -Value ($args -join '' '')')
$pf = Join-Path $root 'Updates\pending.json'
function Pend($h) { $h | ConvertTo-Json | Set-Content $pf }
function WaitMark { for ($i = 0; $i -lt 40 -and -not (Test-Path $mark); $i++) { Start-Sleep -Milliseconds 250 }; if (Test-Path $mark) { (Get-Content $mark -Raw); Remove-Item $mark } else { '' } }

Ok 'no pending.json -> none' ((Invoke-LBUpdateGuard $root 8190) -eq 'none')
Pend @{ from = '1.0'; to = '1.1'; backup = $bak; port = 8190; state = 'swapping' }
$res = Invoke-LBUpdateGuard $root 8190; $m = WaitMark
Ok 'cut-off swap -> rollback now (panel not started)' ($res -eq 'rollback' -and $m -match '-Now' -and $m -match [regex]::Escape('before-1.1.zip')) $m
$running = @(Get-CimInstance Win32_Process -Filter "Name like 'powershell%'" | Where-Object { $_.CommandLine -like '*Rollback-Update.ps1*' }).Count
Pend @{ from = '1.0'; to = '1.1'; backup = $bak; port = 8190; state = 'swapped' }
$res = Invoke-LBUpdateGuard $root 8190; $m = WaitMark
if ($running -eq 0) { Ok 'finished swap without a watchdog -> watchdog started for 1.1' ($res -eq 'watch' -and $m -match '-Want 1\.1' -and $m -notmatch '-Now') $m }
else { Ok 'a real watchdog is running on this PC: guard leaves it (none)' ($res -eq 'none') }
Pend @{ from = '1.0'; to = '1.1'; backup = $bak; port = 8290; state = 'swapping' }
Ok 'another port''s update is left alone' ((Invoke-LBUpdateGuard $root 8190) -eq 'none')
Pend @{ from = '1.0'; to = '1.1'; backup = (Join-Path $root 'Old\gone.zip'); port = 8190; state = 'swapping' }
Ok 'missing backup -> none (nothing to put back)' ((Invoke-LBUpdateGuard $root 8190) -eq 'none')
Set-Content $pf '{broken'
Ok 'broken pending.json -> none' ((Invoke-LBUpdateGuard $root 8190) -eq 'none')
$sp = Get-Content (Join-Path $PSScriptRoot '..\..\..\Panel\Start-Panel.ps1') -Raw
Ok 'Start-Panel runs the guard before starting Python and stops on rollback' ($sp.IndexOf('Invoke-LBUpdateGuard') -gt 0 -and $sp.IndexOf('Invoke-LBUpdateGuard') -lt $sp.IndexOf('Start-Process -FilePath $py') -and $sp -match "-eq 'rollback'")
Ok 'guard wrote to updates.log' ((Get-Content (Join-Path $root 'Logs\updates.log') -Raw) -match 'cut off while swapping')
Remove-Item $root -Recurse -Force
Write-Host ("{0}/{1} passed" -f ($script:Results | Where-Object { $_ }).Count, $script:Results.Count)
if ($script:Results -contains $false) { exit 1 }
