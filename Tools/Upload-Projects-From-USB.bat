@echo off
rem Upload-Projects-From-USB.bat  (Claude, 2026-11-15)
rem Double-click it with the USB stick plugged in. No dragging, no admin.
rem   1. finds the stick (any drive letter) with "KC Buddy Builder" and "KC_BattleBuddies_Unified" on it
rem   2. copies each project to C:\LocalAI\Projects\<name>  (build output and caches stay behind;
rem      git cannot work on the stick itself because USB drives have no file owners)
rem   3. saves a snapshot and uploads it to its own PRIVATE GitHub repo:
rem        github.com/<you>/kc-buddy-builder   and   github.com/<you>/kc-battlebuddies-unified
rem Run it again any time: it pulls the newest copy off the stick and uploads only what changed.
rem Everything it does is written to C:\LocalAI\Tools\Upload-Projects-Log.txt
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText('%~f0'); iex $t.Substring($t.IndexOf('#'+'PS-START'))"
echo.
pause
exit /b

#PS-START
$ErrorActionPreference = 'Continue'
$Log = 'C:\LocalAI\Tools\Upload-Projects-Log.txt'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $m) }
Say '==== Upload projects from the USB stick to GitHub' 'Cyan'

# ---- the projects: folder on the stick -> repo name
$Projects = @(
  @{ Folder = 'KC Buddy Builder';         Repo = 'kc-buddy-builder' },
  @{ Folder = 'KC_BattleBuddies_Unified'; Repo = 'kc-battlebuddies-unified' }
)
$Dest = 'C:\LocalAI\Projects'

# ---- 1. git and gh
$git = (Get-Command git -ErrorAction SilentlyContinue).Source
if (-not $git) { foreach ($cand in @("$env:ProgramFiles\Git\cmd\git.exe", "$env:LOCALAPPDATA\Programs\Git\cmd\git.exe", "${env:ProgramFiles(x86)}\Git\cmd\git.exe")) { if (Test-Path $cand) { $git = $cand; break } } }
if (-not $git) { Say 'Git is not installed: https://git-scm.com/download/win (then run this again).' 'Red'; return }
$ghx = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $ghx) { foreach ($cand in @("$env:LOCALAPPDATA\Programs\GitHub CLI\gh.exe", "$env:ProgramFiles\GitHub CLI\gh.exe")) { if (Test-Path $cand) { $ghx = $cand; break } } }
if (-not $ghx) { Say 'The GitHub tool (gh) is missing. Run Setup-GitHub.bat once first (it installs gh and signs you in).' 'Red'; return }
& $ghx auth status *> $null
if ($LASTEXITCODE -ne 0) { Say 'Sign in to GitHub (your browser opens):' 'Cyan'; & $ghx auth login --hostname github.com --git-protocol https --web; if ($LASTEXITCODE -ne 0) { Say 'Sign-in did not finish.' 'Red'; return } }
& $ghx auth setup-git *> $null
$user = ("" + (& $ghx api user --jq .login 2>$null)).Trim()
if (-not $user) { Say 'Could not read your GitHub user name (is the internet up?).' 'Red'; return }
Say "1. git and gh ready, signed in as $user." 'Green'

# ---- 2. find the stick
$src = $null
foreach ($d in (Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Root -ne 'C:\' })) {
  if (Test-Path (Join-Path $d.Root $Projects[1].Folder)) { $src = $d.Root; break }
  if (Test-Path (Join-Path $d.Root $Projects[0].Folder)) { $src = $d.Root; break }
}
if (-not $src) { Say 'Did not find the projects on any drive. Plug in the USB stick and run this again.' 'Red'; return }
Say "2. Found the projects on $src" 'Green'
New-Item -ItemType Directory -Force -Path $Dest | Out-Null

$ign = @'
# build output and caches
.pio/
.pioenvs/
.piolibdeps/
.vscode/.browse.c_cpp.db*
.vscode/c_cpp_properties.json
.vscode/launch.json
.vscode/ipch/
build/
dist/
__pycache__/
*.pyc
.venv/
venv/
Thumbs.db
desktop.ini
.vs/
# secrets: keep real Wi-Fi passwords and keys in these, they never upload
secrets.h
secrets.ini
.env
*.pem
*.key
'@

$done = @()
foreach ($p in $Projects) {
  $from = Join-Path $src $p.Folder
  if (-not (Test-Path $from)) { Say ("   " + $p.Folder + ": not on the stick, skipped.") 'Yellow'; continue }
  $to = Join-Path $Dest $p.Repo
  Say ("==== " + $p.Folder) 'Cyan'

  # ---- 3. copy off the stick (newest copy wins; .git here is kept; caches stay behind)
  & robocopy $from $to /MIR /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD .pio .pioenvs .piolibdeps .git build __pycache__ .venv venv ipch /XF *.pyc Thumbs.db desktop.ini *.dblite | Out-Null
  if ($LASTEXITCODE -ge 8) { Say "   Copy failed (robocopy code $LASTEXITCODE)." 'Red'; continue }
  Say "   3. Copied to $to" 'Green'

  Push-Location $to
  try {
    & $git config --global --add safe.directory ($to -replace '\\', '/') 2>$null
    if (-not (Test-Path '.gitignore')) { Set-Content -Path '.gitignore' -Value $ign -Encoding ASCII }
    else { $g = Get-Content '.gitignore' -Raw; if ($g -notmatch '(?m)^\.pio/?\s*$') { Add-Content '.gitignore' "`n.pio/" }; if ($g -notmatch 'secrets\.h') { Add-Content '.gitignore' "secrets.h" } }
    if (-not (Test-Path '.git')) { & $git init -q -b main 2>&1 | ForEach-Object { Say "   $_" } }
    & $git config core.autocrlf false
    & $git config user.name  $user
    & $git config user.email "$user@users.noreply.github.com"

    # leave out anything over 40 MB (GitHub refuses those): added to .gitignore, listed here
    $big = @(Get-ChildItem -Recurse -File -Force | Where-Object { $_.FullName -notmatch '\\\.git\\' -and $_.Length -gt 40MB })
    foreach ($b in $big) { $rel = $b.FullName.Substring($to.Length + 1) -replace '\\', '/'; Add-Content '.gitignore' $rel; Say ("   Left out (over 40 MB): " + $rel) 'Yellow' }

    $out = & $git add -A 2>&1
    if ($LASTEXITCODE -ne 0) { Say ("   git add failed: " + ($out -join ' ')) 'Red'; continue }
    $files = @(& $git diff --cached --name-only)

    # ---- passwords / keys check
    $hits = @()
    foreach ($f in $files) {
      if (-not (Test-Path -LiteralPath $f) -or $f -notmatch '\.(h|hpp|c|cpp|ino|ini|py|json|txt|cfg|cs|yaml|yml)$') { continue }
      $m = Select-String -LiteralPath $f -Pattern '(?i)(wifi_?pass\w*|password|passwd|api_?key|secret|token)\s*[:=]\s*["''][^"'']{4,}' -ErrorAction SilentlyContinue | Select-Object -First 2
      foreach ($x in $m) { $l = $x.Line.Trim(); $hits += ('     ' + $f + ':' + $x.LineNumber + '  ' + $l.Substring(0, [Math]::Min(90, $l.Length))) }
    }
    if ($hits.Count) {
      Say '   These lines look like a password or key:' 'Yellow'; $hits | Select-Object -First 12 | ForEach-Object { Say $_ 'Yellow' }
      Say '   The repo is PRIVATE (only you can see it).' 'Yellow'
      if ((Read-Host '   Upload anyway? (y/N)') -notmatch '^[Yy]') { & $git reset -q; Say '   Skipped. Nothing uploaded for this project.' 'Yellow'; continue }
    }

    if ($files.Count) { & $git commit -q -m ("Snapshot from USB " + (Get-Date -Format 'yyyy-MM-dd HH:mm')) 2>&1 | ForEach-Object { Say "   $_" }; Say ("   4. Snapshot saved (" + $files.Count + " file(s) changed).") 'Green' }
    else { Say '   4. Nothing changed since the last snapshot.' 'Green' }
    & $git rev-parse --verify -q HEAD *> $null
    if ($LASTEXITCODE -ne 0) { Say '   No snapshot exists (nothing to upload).' 'Red'; continue }

    # ---- the GitHub repo
    & $ghx repo view "$user/$($p.Repo)" *> $null
    if ($LASTEXITCODE -ne 0) {
      $o = & $ghx repo create $p.Repo --private 2>&1
      if ($LASTEXITCODE -ne 0) { Say ("   Could not make the repo: " + ($o -join ' ')) 'Red'; continue }
      Say "   Made the PRIVATE repo github.com/$user/$($p.Repo)" 'Green'
    }
    $url = "https://github.com/$user/$($p.Repo).git"
    & $git remote get-url origin *> $null
    if ($LASTEXITCODE -ne 0) { & $git remote add origin $url } else { & $git remote set-url origin $url }

    $o = & $git push -u origin main 2>&1
    $o | ForEach-Object { Say "   $_" }
    if ($LASTEXITCODE -ne 0) {
      if (($o -join ' ') -match 'rejected|fetch first|non-fast-forward') {
        Say '   GitHub already has different files in that repo (maybe from the earlier try).' 'Yellow'
        if ((Read-Host '   Replace what is on GitHub with this copy from the stick? (y/N)') -match '^[Yy]') {
          $o = & $git push -u --force origin main 2>&1; $o | ForEach-Object { Say "   $_" }
        } else { Say '   Left GitHub as it is.' 'Yellow' }
      }
    }
    if ($LASTEXITCODE -eq 0) { Say "   5. Uploaded: https://github.com/$user/$($p.Repo) (private)" 'Green'; $done += $p.Repo }
    else { Say '   5. The upload did not go through. The snapshot is saved; run this again later.' 'Red' }
  } finally { Pop-Location }
}
Say ("==== Done: " + $done.Count + " of " + $Projects.Count + " uploaded. Log: " + $Log) 'Cyan'
