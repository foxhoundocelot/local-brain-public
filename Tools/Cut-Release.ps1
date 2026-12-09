# Cut-Release.ps1 - the maker's hub only: cuts a Local-Brain release into the PUBLIC release repo (repo split, audit A94).
#   powershell -NoProfile -ExecutionPolicy Bypass -File Tools\Cut-Release.ps1 -Version 50.1 -Notes "what changed" -DryRun
#   powershell -NoProfile -ExecutionPolicy Bypass -File Tools\Cut-Release.ps1 -Version 50.1 -Notes "what changed"
# Every step stops the whole run when it fails. Nothing is pushed unless you type YES at the end (no Claude chat does that).
#  1. clean start: the live branch, the shipped files committed, LB_VERSION = -Version, a contact e-mail set, a new version
#  2. setup folder: Build-Setup-Folder.ps1 (allow-list copy + scrub_check.py)      3. smoke test
#  4. sign: release.py (zip, manifest.json, manifest.sig); the first real run makes the release key (BACK IT UP)
#  5. scrub_check.py again on the zip      6. the public clone (C:\Local-Brain-Public, outside C:\LocalAI): files replaced,
#     README / .gitignore from Tools\release-public, scrub_check on the whole clone, then what changed
#  7. -DryRun stops here      8. commit "Local-Brain <v>" + tag v<v> there; tag release-<v> in the private repo
#  9. type YES: git push + gh release create (or copy the two printed commands and run them yourself later)
param([Parameter(Mandatory)][string]$Version, [string]$Notes = '', [string]$MinFrom = '50.0', [switch]$DryRun,
      [string]$PublicDir = 'C:\Local-Brain-Public', [string]$PublicRepo = 'exampleuser/Local-Brain', [string]$Branch = 'audit-nov22',
      [string]$Out = '')
$ErrorActionPreference = 'Stop'
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }
function Stop-Cut($why) { Write-Host "STOPPED: $why" -ForegroundColor Red; Write-Host 'Nothing was committed, tagged or pushed.' -ForegroundColor Red; exit 1 }
function Step($t) { Write-Host ''; Write-Host "== $t" -ForegroundColor Cyan }
if ($Version -notmatch '^\d+\.\d+(\.\d+)?$') { Stop-Cut "-Version must look like 50.1 (got $Version)" }
if ($PublicRepo -match '(?i)backup|private') { Stop-Cut "$PublicRepo is the private backup, not the public release repo" }
$py = @("$Root\Python\python.exe", "$Root\ComfyUI\.venv\Scripts\python.exe", (Get-Command python -ErrorAction SilentlyContinue).Source) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $py) { Stop-Cut 'no Python found' }
function VerKey($v) { $p = @($v -split '\.' | ForEach-Object { [int]$_ }); while ($p.Count -lt 3) { $p += 0 }; return [version]('{0}.{1}.{2}' -f $p[0], $p[1], $p[2]) }

# ---- 1. clean start
Step '1. clean start'
$cur = (& git -C $Root branch --show-current).Trim()
if ($cur -ne $Branch) { Stop-Cut "$Root is on branch '$cur', not $Branch" }
$shipped = @('Panel/parts', 'Panel/ui', 'Panel/plugins', 'Panel/panel.html', 'Panel/remote.html', 'Panel/lb_extras.py', 'Panel/lb_extras.js',
             'Panel/capabilities.json', 'Panel/features.json', 'Panel/tips.json', 'Panel/reference-packs.json', 'Panel/credits.json',
             'Panel/Manual/GUIDE-public.md', 'Panel/Manual/Install.md', 'Panel/release_pub.json', 'Tools/*.py', 'Tools/*.ps1', 'Tools/release-public',
             'Neuron/Neuron/*.py', 'Neuron/Neuron/*.html', 'Neuron/Neuron/*.ps1', 'Neuron/Neuron/*.bat', 'Neuron/Neuron/profiles/_roles',
             'Neuron/Neuron/profiles/_example', 'Neuron/NEURON-SPEC.md', 'Local-Brain-Setup', 'Plugins/README.md', 'Plugins/_example-plugin', 'Queue/wf_*.json')
$dirty = @(& git -C $Root status --porcelain -- $shipped)
if ($dirty.Count) { $dirty | Select-Object -First 15 | ForEach-Object { Write-Host "  $_" }; Stop-Cut 'shipped files have changes that are not committed (list above): commit them first, so the release matches a commit' }
$p85 = Get-Content "$Root\Panel\parts\85_portable.py" -Raw
if ($p85 -notmatch "LB_VERSION = '([^']+)'") { Stop-Cut 'LB_VERSION not found in 85_portable.py' }
if ($Matches[1] -ne $Version) { Stop-Cut "LB_VERSION in Panel\parts\85_portable.py is $($Matches[1]), not ${Version}: change it there (and commit) first" }
if ($p85 -notmatch "'contact': '([^']+@[^']+)'") { Stop-Cut "no contact e-mail: put the project e-mail in PROJECT['contact'] in Panel\parts\85_portable.py (the PLACEHOLDER line), and in site.json release.allow_emails" }
if (Test-Path "$PublicDir\.git") {
    $last = @(& git -C $PublicDir tag --list 'v*') | ForEach-Object { $_.TrimStart('v') } | Where-Object { $_ -match '^\d+(\.\d+){1,2}$' } | Sort-Object { VerKey $_ } | Select-Object -Last 1
    if ($last -and ((VerKey $Version) -le (VerKey $last))) { Stop-Cut "the last public release is v${last}: -Version must be higher" }
    $url = (& git -C $PublicDir remote get-url origin 2>$null)
    if ($url -and $url -match '(?i)backup|private') { Stop-Cut "$PublicDir points at $url - that is the private backup" }
}
$private = (& git -C $Root remote get-url origin 2>$null)
Write-Host "  branch $Branch, shipped files committed, version $Version, private origin: $private"

# ---- 4a. the release key (the public half must be IN the setup folder, so it comes first)
$key = Join-Path $Root 'Keys\release-key.json'
if (-not (Test-Path $key)) {
    if ($DryRun) { Write-Host '  (no release key yet: this dry run builds and checks without signing; the first real run makes the key)' -ForegroundColor Yellow }
    else {
        Step '4a. making the release key (first release)'
        & $py "$PSScriptRoot\release.py" keygen; if ($LASTEXITCODE -ne 0) { Stop-Cut 'keygen failed' }
        Write-Host '  BACK UP Keys\release-key.json to the USB stick today. Lose it and no installed copy can ever update again.' -ForegroundColor Yellow
        Stop-Cut 'the release key was just made: commit Panel\release_pub.json, back up the key, then run this again'
    }
}

# ---- 2 + 3. setup folder, smoke test
$d = Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Name -ne 'C' -and $_.Free -gt 5GB } | Sort-Object Free -Descending | Select-Object -First 1
$base = if ($Out) { $Out } else { Join-Path $(if ($d) { $d.Root } else { 'C:\' }) 'Local-Brain-Releases' }
$setup = Join-Path $base "setup-$Version"; $rel = Join-Path $base $Version
Step "2. setup folder ($setup)"
$bsf = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$PSScriptRoot\Build-Setup-Folder.ps1", '-Out', $setup)
if ($DryRun) { $bsf += '-KeepOnRefuse' }
& powershell @bsf
if ($LASTEXITCODE -ne 0) { Stop-Cut 'the setup folder was refused (see above)' }
Step '3. smoke test'
& $py "$PSScriptRoot\smoke.py" "$setup\payload\Panel"
if ($LASTEXITCODE -ne 0) { Stop-Cut 'the smoke test failed' }

# ---- 4 + 5. sign, scrub the zip
$zip = Join-Path $rel "Local-Brain-$Version.zip"
if (Test-Path $key) {
    Step '4. sign'
    if (Test-Path $rel) { Remove-Item $rel -Recurse -Force }
    & $py "$PSScriptRoot\release.py" build $setup $rel --version $Version --notes $Notes --min-from $MinFrom
    if ($LASTEXITCODE -ne 0) { Stop-Cut 'release.py build failed' }
    Step '5. second scrub: the zip itself'
    & $py "$PSScriptRoot\scrub_check.py" $zip --site "$Root\Panel\site.json"
    if ($LASTEXITCODE -ne 0) { Stop-Cut 'the zip has something private in it' }
}

# ---- 6. the public clone
Step "6. public clone ($PublicDir)"
if ([IO.Path]::GetFullPath($PublicDir).StartsWith([IO.Path]::GetFullPath($Root).TrimEnd('\') + '\', 'OrdinalIgnoreCase')) { Stop-Cut "$PublicDir is inside ${Root}: pick a folder outside it" }
if (-not (Test-Path "$PublicDir\.git")) {
    New-Item -ItemType Directory -Force $PublicDir | Out-Null
    & git -C $PublicDir init -q -b main; & git -C $PublicDir remote add origin "https://github.com/$PublicRepo.git"
    Write-Host "  made a new local repo, origin https://github.com/$PublicRepo.git (nothing sent anywhere)"
}
Get-ChildItem $PublicDir -Force | Where-Object { $_.Name -ne '.git' } | Remove-Item -Recurse -Force
robocopy $setup $PublicDir /E /XF .made-by-build-setup /NFL /NDL /NJH /NJS /NP | Out-Null
Copy-Item "$PSScriptRoot\release-public\README.md" "$PublicDir\README.md" -Force
Copy-Item "$PSScriptRoot\release-public\gitignore.txt" "$PublicDir\.gitignore" -Force
& $py "$PSScriptRoot\scrub_check.py" $PublicDir --site "$Root\Panel\site.json"
if ($LASTEXITCODE -ne 0) { Stop-Cut "the public clone has something private in it (it is left in $PublicDir for a look, not committed)" }
& git -C $PublicDir add -A
$changes = @(& git -C $PublicDir diff --cached --name-status)
Write-Host "  $($changes.Count) file(s) changed since the last release:"; $changes | Select-Object -First 40 | ForEach-Object { Write-Host "    $_" }
if ($changes.Count -gt 40) { Write-Host "    ... and $($changes.Count - 40) more" }

if ($DryRun) {
    Write-Host ''; Write-Host "DRY RUN done. Look through $PublicDir (and $setup). Nothing is committed, tagged or pushed." -ForegroundColor Green
    exit 0
}
if (-not (Test-Path $zip)) { Stop-Cut 'no signed zip' }

# ---- 8. commit + tags
Step '8. commit and tag'
if ($changes.Count -eq 0) { Stop-Cut 'nothing changed since the last release' }
foreach ($k in 'user.name', 'user.email') {                     # the public clone commits as the same person as the backup
    if (-not (& git -C $PublicDir config $k)) {
        $v = (& git -C $Root config $k); if (-not $v) { Stop-Cut "git has no $k set in $Root" }
        & git -C $PublicDir config $k $v
    }
}
& git -C $PublicDir commit -q -m "Local-Brain $Version" -m $Notes; if ($LASTEXITCODE -ne 0) { Stop-Cut 'the commit failed' }
& git -C $PublicDir tag -a "v$Version" -m "Local-Brain $Version"
& git -C $Root tag -a "release-$Version" -m "Local-Brain $Version was cut from this commit (public tag v$Version)"
Write-Host "  public: commit + tag v$Version in $PublicDir; private: tag release-$Version in $Root"

# ---- 9. publish: only on YES
$push = "git -C `"$PublicDir`" push origin main v$Version"
$gh = "gh release create v$Version `"$zip`" `"$rel\manifest.json`" `"$rel\manifest.sig`" --repo $PublicRepo --title `"Local-Brain $Version`" --notes `"$Notes`""
Write-Host ''; Write-Host 'To publish (this makes it PUBLIC):' -ForegroundColor Cyan; Write-Host "  $push"; Write-Host "  $gh"
$a = Read-Host 'Type YES to run both now (anything else: stop here, run them yourself later)'
if ($a -cne 'YES') { Write-Host 'Not published. The commit and tags stay local.' -ForegroundColor Yellow; exit 0 }
& git -C $PublicDir push origin main "v$Version"; if ($LASTEXITCODE -ne 0) { Stop-Cut 'git push failed (signed in? the repo exists and is empty or ours?)' }
& gh release create "v$Version" $zip "$rel\manifest.json" "$rel\manifest.sig" --repo $PublicRepo --title "Local-Brain $Version" --notes $Notes
if ($LASTEXITCODE -ne 0) { Write-Host "The push went through but the GitHub release did not: run this again by hand:`n  $gh" -ForegroundColor Red; exit 1 }
Write-Host "Published: https://github.com/$PublicRepo/releases/tag/v$Version" -ForegroundColor Green
