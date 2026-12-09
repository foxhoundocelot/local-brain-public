# Copy-Keys-To-USB.ps1 - Dec 4. Lives on the Surface in Documents\Local-Brain Keys Backup (Backup-Keys.bat on the Dell puts it there).
# Copies the NEWEST encrypted Keys backup (Keys-*.lbkey) plus Restore-Keys.bat / .ps1 onto a USB stick, into
# <stick>:\Local-Brain Keys Backup, and checks the copy (SHA-256). It never opens the backup: no password is asked or needed.
# Restore later from the stick with Restore-Keys.bat (it asks for the backup's password). Started by Copy-Keys-To-USB.bat.
param([string]$Folder = $PSScriptRoot, [string]$Drive = '')
$ErrorActionPreference = 'Stop'
try {
    $k = Get-ChildItem $Folder -Filter 'Keys-*.lbkey' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $k) { throw "no Keys-*.lbkey backup in $Folder (run Backup-Keys.bat on the Dell first)" }
    if (-not $Drive) {
        $usb = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=2' | Where-Object { $_.Size })
        if (-not $usb.Count) { throw 'no USB stick found. Plug one in and run this again.' }
        if ($usb.Count -eq 1) { $Drive = $usb[0].DeviceID }
        else {
            Write-Host 'USB sticks:'; $usb | ForEach-Object { Write-Host ("  {0}  {1}  {2:N1} GB free" -f $_.DeviceID, $_.VolumeName, ($_.FreeSpace / 1GB)) }
            $Drive = (Read-Host 'Which letter (e.g. E)').Trim().TrimEnd(':') + ':'
            if (-not ($usb.DeviceID -contains $Drive.ToUpper())) { throw "$Drive is not one of the USB sticks. Nothing was copied." }
        }
    }
    $root = if ($Drive -match '^[A-Za-z]:?$') { $Drive.TrimEnd(':') + ':\' } else { $Drive }
    $dst = Join-Path $root 'Local-Brain Keys Backup'
    Write-Host "Copying $($k.Name) ($([math]::Round($k.Length / 1KB, 1)) KB, encrypted) to $dst" -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    $want = (Get-FileHash $k.FullName -Algorithm SHA256).Hash
    $to = Join-Path $dst $k.Name
    if ((Test-Path $to) -and (Get-FileHash $to -Algorithm SHA256).Hash -eq $want) { Write-Host 'That backup is already on the stick (same file).' }
    else { Copy-Item $k.FullName $to -Force }
    foreach ($f in 'Keys-Crypto.ps1', 'Restore-Keys.bat', 'Restore-Keys.ps1') { if (Test-Path (Join-Path $Folder $f)) { Copy-Item (Join-Path $Folder $f) $dst -Force } }
    Set-Content (Join-Path $dst 'README.txt') -Encoding UTF8 -Value @(
        'Local-Brain Keys backup (encrypted with AES-256; it opens with the password picked when it was made, or with its recovery code).',
        'To get the keys back: double-click Restore-Keys.bat in this folder. It asks for the password and unpacks into a NEW',
        'folder C:\LocalAI\Keys-restored-<date>; it never overwrites C:\LocalAI\Keys.',
        "Backup file: $($k.Name)   SHA-256: $($want.ToLower())")
    if ((Get-FileHash $to -Algorithm SHA256).Hash -ne $want) { throw "the copy on the stick does not match the original ($to)" }
    Write-Host "Done: $to, checked (SHA-256 matches). Safe to remove the stick." -ForegroundColor Green
    exit 0
} catch { Write-Host "STOPPED: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
