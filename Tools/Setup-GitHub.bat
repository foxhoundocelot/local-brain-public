@echo off
rem Setup-GitHub.bat  (Claude, 2026-11-15)
rem Puts Local-Brain's own code under version control and backs it up to a PRIVATE GitHub repo on your account.
rem   What goes in : Panel\ (panel.py, panel.html, guides, scripts), Neuron\ (the node app, profiles, setup scripts),
rem                  Tools\ (the scripts), Agents\ (the agent playbooks).
rem   What stays out: panel-config.json (your API keys and the signing key), remote.json (phone keys), usage and token logs,
rem                  Old\ folders, logs, models, ComfyUI, Assets, Chats, Memory, Brain, Cases, Ghidra, anything big.
rem No admin. Safe to run again: later runs just save a new snapshot ("commit") and upload it.
rem First run: it opens your browser once so you can sign in to GitHub. Log: Setup-GitHub-Log.txt next to this file.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText('%~f0'); iex $t.Substring($t.IndexOf('#'+'PS-START'))"
echo.
pause
exit /b

#PS-START
$ErrorActionPreference = 'Continue'
$Root = 'C:\LocalAI'; $Repo = 'local-brain'; $Log = Join-Path $Root 'Tools\Setup-GitHub-Log.txt'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
Set-Location $Root
Say 'Local-Brain -> GitHub (private repo)' 'Cyan'

# ---- 1. git and the GitHub tool
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Say 'Git is not installed. Get it from https://git-scm.com/download/win, then run this again.' 'Red'; return }
$gh = Get-Command gh -ErrorAction SilentlyContinue
if (-not $gh) {
  Say '1. Installing the GitHub command-line tool (gh)...' 'Cyan'
  & winget install -e --id GitHub.cli --scope user --accept-package-agreements --accept-source-agreements --silent | Out-Null
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine')
  $gh = Get-Command gh -ErrorAction SilentlyContinue
  if (-not $gh) { foreach ($c in @("$env:LOCALAPPDATA\Programs\GitHub CLI\gh.exe", "$env:ProgramFiles\GitHub CLI\gh.exe")) { if (Test-Path $c) { $gh = Get-Item $c; break } } }
  if (-not $gh) { Say '   Could not install gh. Install "GitHub CLI" from https://cli.github.com, then run this again.' 'Red'; return }
}
$ghx = if ($gh.Source) { $gh.Source } else { $gh.FullName }
Say "1. git and gh are ready." 'Green'

# ---- 2. sign in (browser, once)
& $ghx auth status 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
  Say '2. Sign in to GitHub: a code shows here, your browser opens, paste the code there.' 'Cyan'
  & $ghx auth login --hostname github.com --git-protocol https --web
  if ($LASTEXITCODE -ne 0) { Say '   Sign-in did not finish. Run this again when ready.' 'Red'; return }
}
& $ghx auth setup-git | Out-Null
$user = (& $ghx api user --jq .login)
Say "2. Signed in as $user." 'Green'

# ---- 3. what is tracked: a whitelist, so nothing private or huge can slip in
$ignore = @'
# Local-Brain repo: only the code and docs. Everything else in C:\LocalAI is ignored.
/*
!/.gitignore
!/Panel/
!/Neuron/
!/Tools/
!/Agents/
!/README.md

# secrets and per-PC state: NEVER in the repo
Panel/panel-config.json
Panel/remote.json
Panel/nodes.json
Panel/backup-target.txt
Panel/backup-status.json
Panel/usage*.json
Panel/tokens-log.json
Panel/selftest.json
Panel/scorecards.json
Panel/dispatch-test.json
Panel/power-sweep.json
Panel/output/
Panel/_next/
Panel/Old/
**/neuron.ini
**/logs/
**/*Log.txt
**/*-Log.txt
**/__pycache__/
**/Old/

# big or downloaded things
Neuron/Neuron/python/
Neuron/**/*.zip
Tools/Ghidra/
Tools/LibreHardwareMonitor/
Tools/7zip/
Tools/*.png
Agents/Tasks/
*.gguf
*.safetensors
*.zim
'@
if (-not (Test-Path (Join-Path $Root '.gitignore'))) { Set-Content -Path (Join-Path $Root '.gitignore') -Value $ignore -Encoding UTF8 }   # audit A92: never overwrite the newer list
if (-not (Test-Path (Join-Path $Root 'README.md'))) {
  Set-Content -Path (Join-Path $Root 'README.md') -Encoding UTF8 -Value "# Local-Brain`n`nA home AI cluster: Local-Brain (the hub, Panel\), Neuron (the node app, Neuron\) and Cortex (Neuron with a storage profile).`n`nStart with Panel\GUIDE.md (how to use and change it) and Panel\DEVLOG.md (what changed, newest first).`n"
}
if (-not (Test-Path (Join-Path $Root '.git'))) { & git init -b main | Out-Null; Say '3. Made the repository in C:\LocalAI.' 'Green' } else { Say '3. Repository already here.' 'Green' }
& git config user.name  | Out-Null; if ($LASTEXITCODE -ne 0) { & git config user.name $user }
& git config user.email | Out-Null; if ($LASTEXITCODE -ne 0) { & git config user.email "$user@users.noreply.github.com" }
& git config core.autocrlf false
& git add -A 2>&1 | Out-Null

# ---- 4. safety check before anything leaves this PC
$staged = @(& git diff --cached --name-only)
$bad = @($staged | Where-Object { $_ -match 'panel-config\.json|remote\.json|neuron\.ini|nodes\.json|phone\.json|users\.json|transcripts\.json|lan-sessions\.json|site\.json|^Keys/|\.p12$|\.jks$|\.keystore$|keypass|\.gguf$|\.safetensors$' })   # audit A92
if ($bad.Count) { Say ("   STOPPED: these must not be uploaded: " + ($bad -join ', ')) 'Red'; & git reset | Out-Null; return }
$big = @(& git ls-files | ForEach-Object { Get-Item -LiteralPath $_ -ErrorAction SilentlyContinue } | Where-Object { $_.Length -gt 40MB })
if ($big.Count) { Say ("   STOPPED: files over 40 MB would be uploaded: " + (($big | ForEach-Object { $_.FullName }) -join ', ')) 'Red'; & git reset | Out-Null; return }
Say ("4. Checked: no keys, nothing huge. " + $staged.Count + ' file(s) changed since the last snapshot.') 'Green'

# ---- 5. snapshot and upload
if ($staged.Count) {
  $ver = ''; try { $ver = (Select-String -Path 'Panel\DEVLOG.md' -Pattern '^## (.+)$' | Select-Object -First 1).Matches[0].Groups[1].Value } catch { }
  & git commit -q -m ("Snapshot " + (Get-Date -Format 'yyyy-MM-dd HH:mm') + $(if ($ver) { ": $ver" } else { '' }))
  Say '5. Snapshot saved.' 'Green'
} else { Say '5. Nothing changed since the last snapshot.' 'Green' }
& git remote get-url origin 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
  & $ghx repo view "$user/$Repo" 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) { & $ghx repo create $Repo --private --description 'Local-Brain home AI cluster: hub, Neuron nodes, Cortex' | Out-Null; Say "   Made the PRIVATE repo github.com/$user/$Repo." 'Green' }
  & git remote add origin "https://github.com/$user/$Repo.git"
}
& git push -u origin main 2>&1 | ForEach-Object { Say "   $_" }
if ($LASTEXITCODE -eq 0) { Say "Done. Your code is at https://github.com/$user/$Repo (private: only you can see it)." 'Green'; Say 'Run this again any time to save and upload a new snapshot.' }
else { Say 'The upload did not go through. The snapshot is still saved on this PC; run this again later.' 'Yellow' }
