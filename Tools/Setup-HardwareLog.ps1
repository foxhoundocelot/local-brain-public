# Setup-HardwareLog.ps1 - installs LibreHardwareMonitor (free, open source) to log CPU temperatures, fan speeds,
# voltages and power once a second to a CSV file - so after a crash we can see what peaked just before it.
# GPU-Watch already logs the graphics cards; this adds the rest of the machine.
$ErrorActionPreference = 'Stop'
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # E1: no fixed C:\LocalAI
$dest = "$Root\Tools\LibreHardwareMonitor"
$logs = "$Root\Logs"
New-Item -ItemType Directory -Force -Path $dest, $logs | Out-Null

if (-not (Test-Path "$dest\LibreHardwareMonitor.exe")) {
    Write-Host "Finding the latest LibreHardwareMonitor release on GitHub..." -ForegroundColor Cyan
    $rel = Invoke-RestMethod 'https://api.github.com/repos/LibreHardwareMonitor/LibreHardwareMonitor/releases/latest' -Headers @{ 'User-Agent' = 'LocalAI-setup' }
    $asset = $rel.assets | Where-Object { $_.name -match '\.zip$' -and $_.name -notmatch 'net4|source' } | Select-Object -First 1
    if (-not $asset) { $asset = $rel.assets | Where-Object { $_.name -match '\.zip$' } | Select-Object -First 1 }
    Write-Host "Downloading $($asset.name) ($($rel.tag_name))..."
    # audit A100 (Nov 26): only from the project's own release page, into a fresh temp folder, checked against GitHub's SHA-256
    if ($asset.browser_download_url -notlike 'https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/*') { throw "unexpected download address $($asset.browser_download_url)" }
    $tmpd = Join-Path $env:TEMP ('lb-lhm-' + [guid]::NewGuid().ToString('N').Substring(0, 8)); New-Item -ItemType Directory -Force $tmpd | Out-Null
    $zip = Join-Path $tmpd $asset.name
    Invoke-WebRequest $asset.browser_download_url -OutFile $zip -UseBasicParsing
    $want = ([string]$asset.digest -replace '^sha256:', '').ToLower()
    if ($want) {
        if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $want) { Remove-Item $tmpd -Recurse -Force; throw "the download does not match GitHub's checksum - not installed" }
    } else { Write-Host "(GitHub gave no checksum for this file; size and source only)" -ForegroundColor DarkGray }
    Expand-Archive $zip -DestinationPath $dest -Force
    # some releases put everything in a sub-folder
    $exe = Get-ChildItem $dest -Recurse -Filter LibreHardwareMonitor.exe | Select-Object -First 1
    if ($exe -and $exe.DirectoryName -ne $dest) { Get-ChildItem $exe.DirectoryName | Move-Item -Destination $dest -Force }
    Get-ChildItem $dest -Recurse | Unblock-File
    Remove-Item $tmpd -Recurse -Force
}
$exe = "$dest\LibreHardwareMonitor.exe"
if (-not (Test-Path $exe)) { Write-Host "Couldn't find LibreHardwareMonitor.exe after download - tell Claude." -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }
Write-Host "Installed: $exe" -ForegroundColor Green
Write-Host ""
Write-Host "Starting it now (it asks for admin - say Yes). Then, in its window:" -ForegroundColor Cyan
Write-Host "  1. If it offers to install PawnIO (the driver for CPU temperatures), say Yes."
Write-Host "  2. Options menu -> tick  'Log Sensors'   (logs every sensor to a CSV in its folder)"
Write-Host "  3. Options menu -> 'Logging Interval' -> 1 sec   (if it has that option)"
Write-Host "  4. Options menu -> tick  'Run On Windows Startup', 'Start Minimized' and 'Minimize To Tray'"
Write-Host "  5. Check the tree shows CPU temperatures (Package / Core #) for both Xeons, and fans."
Write-Host ""
Write-Host "The log lands in $dest as LibreHardwareMonitorLog-<date>.csv" -ForegroundColor Green
Start-Process $exe -Verb RunAs
Read-Host "Press Enter to close this window"
