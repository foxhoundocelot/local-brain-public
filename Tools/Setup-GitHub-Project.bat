@echo off
rem Setup-GitHub-Project.bat  (Claude, 2026-11-15)
rem Backs up ANY project folder to its own PRIVATE GitHub repo. Drag the project's folder onto this file
rem (or run it and paste the folder path). Made for the Battle Buddies unified firmware and the Buddy Builder app.
rem   - knows PlatformIO, Python, Unity and Visual Studio projects: build output and caches stay out
rem   - looks for Wi-Fi passwords / API keys in the code and asks before uploading if it finds any
rem   - nothing over 40 MB is uploaded
rem Run it again on the same folder any time: it saves a new snapshot and uploads it. No admin.
rem Needs git and the GitHub tool (gh); Setup-GitHub.bat already installed and signed in gh on this PC.
setlocal
set "PROJ=%~1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:PROJ_ARG=$env:PROJ; $t=[IO.File]::ReadAllText('%~f0'); iex $t.Substring($t.IndexOf('#'+'PS-START'))"
echo.
pause
exit /b

#PS-START
$ErrorActionPreference = 'Continue'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c }
$dir = ('' + $env:PROJ_ARG).Trim().Trim('"')
if (-not $dir) { $dir = (Read-Host 'Folder to back up (drag it into this window, then press Enter)').Trim().Trim('"') }
if (-not $dir -or -not (Test-Path $dir -PathType Container)) { Say "Not a folder: $dir" 'Red'; return }
$dir = (Resolve-Path $dir).Path
if ($dir -match '^[A-Za-z]:\\?$') { Say 'That is a whole drive. Pick the project folder inside it.' 'Red'; return }
Set-Location $dir
Say "Project: $dir" 'Cyan'

# ---- tools
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Say 'Git is not installed: https://git-scm.com/download/win' 'Red'; return }
$gh = Get-Command gh -ErrorAction SilentlyContinue
if (-not $gh) { foreach ($c in @("$env:LOCALAPPDATA\Programs\GitHub CLI\gh.exe", "$env:ProgramFiles\GitHub CLI\gh.exe")) { if (Test-Path $c) { $gh = Get-Item $c; break } } }
if (-not $gh) { Say 'The GitHub tool (gh) is not here. Run Setup-GitHub.bat on this PC first (it installs it and signs you in).' 'Red'; return }
$ghx = if ($gh.Source) { $gh.Source } else { $gh.FullName }
& $ghx auth status 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Say 'Sign in to GitHub (your browser opens once):' 'Cyan'; & $ghx auth login --hostname github.com --git-protocol https --web; if ($LASTEXITCODE -ne 0) { return } }
& $ghx auth setup-git | Out-Null
$user = (& $ghx api user --jq .login)

# ---- repo name
$default = ((Split-Path $dir -Leaf).ToLower() -replace '[^a-z0-9._-]+', '-').Trim('-')
$have = $null; if (Test-Path '.git') { $have = (& git remote get-url origin 2>$null) }
if ($have) { Say "Already linked to $have" 'Green'; $name = ($have -replace '.*/', '' -replace '\.git$', '') }
else {
  $name = (Read-Host "Name for the GitHub repo (Enter = $default)").Trim()
  if (-not $name) { $name = $default }
  $name = ($name.ToLower() -replace '[^a-z0-9._-]+', '-').Trim('-')
}

# ---- what to leave out (only added if the project has no .gitignore of its own)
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
out/
bin/
obj/
__pycache__/
*.pyc
.venv/
venv/
*.spec.bak
# Unity
[Ll]ibrary/
[Tt]emp/
[Ll]ogs/
[Uu]ser[Ss]ettings/
*.csproj
*.sln
# Windows and editors
Thumbs.db
desktop.ini
.vs/
*.log
# secrets: keep your real ones in these files, they never upload
secrets.h
secrets.ini
.env
*.pem
*.key
'@
if (-not (Test-Path '.gitignore')) { Set-Content -Path '.gitignore' -Value $ign -Encoding UTF8; Say 'Made a .gitignore (build output, caches and secrets files stay out).' 'Green' }
if (-not (Test-Path '.git')) { & git init -b main | Out-Null }
& git config core.autocrlf false
& git config user.name | Out-Null; if ($LASTEXITCODE -ne 0) { & git config user.name $user }
& git config user.email | Out-Null; if ($LASTEXITCODE -ne 0) { & git config user.email "$user@users.noreply.github.com" }
& git add -A 2>&1 | Out-Null

# ---- safety: big files and things that look like passwords
$files = @(& git diff --cached --name-only)
$big = @($files | Where-Object { (Test-Path -LiteralPath $_) -and (Get-Item -LiteralPath $_).Length -gt 40MB })
if ($big.Count) { Say ('STOPPED: over 40 MB: ' + ($big -join ', ') + '. Add them to .gitignore and run again.') 'Red'; & git reset | Out-Null; return }
$hits = @()
foreach ($f in $files) {
  if (-not (Test-Path -LiteralPath $f) -or $f -notmatch '\.(h|hpp|c|cpp|ino|ini|py|json|txt|cfg|cs|yaml|yml)$') { continue }
  $m = Select-String -LiteralPath $f -Pattern '(?i)(wifi_?pass|password|passwd|api_?key|secret|token)\s*[:=]\s*["''][^"'']{4,}' -ErrorAction SilentlyContinue | Select-Object -First 2
  foreach ($x in $m) { $hits += ('  ' + $f + ':' + $x.LineNumber + '  ' + $x.Line.Trim().Substring(0, [Math]::Min(90, $x.Line.Trim().Length))) }
}
if ($hits.Count) {
  Say 'These lines look like a password or key:' 'Yellow'; $hits | Select-Object -First 15 | ForEach-Object { Say $_ 'Yellow' }
  Say 'The repo is PRIVATE (only you can see it), but a real Wi-Fi password is still best kept out (move it to secrets.h, which never uploads).' 'Yellow'
  if ((Read-Host 'Upload anyway? (y/N)') -notmatch '^[Yy]') { & git reset | Out-Null; Say 'Stopped. Nothing was uploaded.' 'Yellow'; return }
}

# ---- snapshot and upload
if ($files.Count) { & git commit -q -m ("Snapshot " + (Get-Date -Format 'yyyy-MM-dd HH:mm')); Say ("Snapshot saved (" + $files.Count + " file(s) changed).") 'Green' } else { Say 'Nothing changed since the last snapshot.' 'Green' }
if (-not $have) {
  & $ghx repo view "$user/$name" 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) { & $ghx repo create $name --private | Out-Null; Say "Made the PRIVATE repo github.com/$user/$name" 'Green' }
  else { Say "github.com/$user/$name already exists: this folder will be uploaded into it." 'Yellow'; if ((Read-Host 'Carry on? (y/N)') -notmatch '^[Yy]') { return } }
  & git remote add origin "https://github.com/$user/$name.git"
}
& git push -u origin main 2>&1 | ForEach-Object { Say "  $_" }
if ($LASTEXITCODE -eq 0) { Say "Done: https://github.com/$user/$name (private)." 'Green' } else { Say 'The upload did not go through; the snapshot is saved here. Run this again later.' 'Yellow' }
