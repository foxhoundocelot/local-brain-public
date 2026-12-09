# Local-Brain Code tab setup (Panel\parts\90d_code.py). Safe to run again: it only adds what is missing.
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
# 1) pywinpty for the same Python the panel uses (Start-Panel.ps1 picks the first of these)
$cands = @("$Root\Python\python.exe", "$Root\ComfyUI\.venv\Scripts\python.exe", "C:\Program Files\Python311\python.exe")
$c = Get-Command python.exe -ErrorAction SilentlyContinue; if ($c) { $cands += $c.Source }
$py = $cands | Where-Object { $_ -and (Test-Path $_) -and ($_ -notmatch 'WindowsApps') } | Select-Object -First 1
if ($py) {
    Write-Host "Python: $py" -ForegroundColor Cyan
    # audit A103 (Nov 26): a PINNED pywinpty, wheel only and without dependencies, so this can never upgrade packages the
    # panel's Python shares with ComfyUI (on the Dell the panel runs on ComfyUI's own venv). Never into python_embeded.
    if ($py -match 'python_embeded') { Write-Host "Not installing into ComfyUI's python_embeded ($py)." -ForegroundColor Red; exit 1 }
    & $py -m pip install --no-deps --only-binary ':all:' 'pywinpty==2.0.15'
    if ($LASTEXITCODE -eq 0) { Write-Host "pywinpty is installed." -ForegroundColor Green } else { Write-Host "pywinpty did not install (see above)." -ForegroundColor Red }
} else { Write-Host "No Python found for Local-Brain." -ForegroundColor Red }
# 2) OpenCode into D:\LocalAI-Tools\opencode (C: is short on space)
$dest = if (Test-Path 'D:\') { 'D:\LocalAI-Tools\opencode' } else { "$Root\Tools\opencode" }
New-Item -ItemType Directory -Force -Path $dest | Out-Null
if ((Test-Path "$dest\opencode.exe") -or (Test-Path "$dest\opencode.cmd")) { Write-Host "OpenCode is already in $dest." -ForegroundColor Green; exit 0 }
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if ($npm) {
    Write-Host "Installing OpenCode with npm into $dest ..." -ForegroundColor Cyan
    & $npm.Source install -g opencode-ai --prefix $dest
    if (Test-Path "$dest\opencode.cmd") { Write-Host "OpenCode is installed: $dest\opencode.cmd" -ForegroundColor Green; exit 0 }
}
Write-Host "Downloading OpenCode from its GitHub releases ..." -ForegroundColor Cyan
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
foreach ($repo in 'sst/opencode', 'anomalyco/opencode') {
    try {
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$repo/releases/latest" -Headers @{ 'User-Agent' = 'Local-Brain' } -TimeoutSec 30
        $asset = $rel.assets | Where-Object { $_.name -match 'windows' -and $_.name -match 'x64' -and $_.name -match '\.zip$' -and $_.name -notmatch 'baseline' } | Select-Object -First 1
        if (-not $asset) { $asset = $rel.assets | Where-Object { $_.name -match 'windows' -and $_.name -match '\.zip$' } | Select-Object -First 1 }
        if (-not $asset) { continue }
        $zip = Join-Path $env:TEMP $asset.name
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath $dest -Force; Remove-Item $zip -ErrorAction SilentlyContinue
        $exe = Get-ChildItem $dest -Recurse -Filter opencode.exe | Select-Object -First 1
        if ($exe -and $exe.DirectoryName -ne $dest) { Move-Item $exe.FullName "$dest\opencode.exe" -Force }
        if (Test-Path "$dest\opencode.exe") { Write-Host "OpenCode $($rel.tag_name) is installed: $dest\opencode.exe" -ForegroundColor Green; exit 0 }
    } catch { Write-Host "  $repo : $($_.Exception.Message)" -ForegroundColor DarkYellow }
}
Write-Host "OpenCode could not be installed automatically. Install Node.js and run this again, or put opencode.exe in $dest." -ForegroundColor Red
