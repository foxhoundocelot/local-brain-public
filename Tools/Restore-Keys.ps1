# Restore-Keys.ps1 - opens a Keys backup made by Backup-Keys.ps1 (Nov 27; Dec 4: with its password OR its recovery code). Asks for the backup file (newest one next to this script
# - a USB stick or the Surface folder - else on the mirror drive) and its password, checks the HMAC first (a wrong password or a damaged file changes nothing), and unpacks into a NEW
# folder C:\LocalAI\Keys-restored-<date> - it never overwrites C:\LocalAI\Keys. Move the files over yourself if you need them.
param([string]$File = '', [string]$From = '\\STORAGE-PC\AssetLibrary\_Keys-Backup', [string]$To = '', [string]$TestPassword = '')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
. (Join-Path $PSScriptRoot 'Keys-Crypto.ps1')                # Dec 4: both formats (LBKEY1 password; LBKEY2 password or recovery code)
try {
    # Dec 4: run from a USB stick or the Surface's backup folder, it opens the backups next to it
    if (-not $File -and -not $PSBoundParameters.ContainsKey('From') -and (Get-ChildItem $PSScriptRoot -Filter 'Keys-*.lbkey' -ErrorAction SilentlyContinue)) { $From = $PSScriptRoot }
    if (-not $File) { $File = (Get-ChildItem $From -Filter 'Keys-*.lbkey' -ErrorAction Stop | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName }
    if (-not $File -or -not (Test-Path $File)) { throw "no backup found in $From" }
    if (-not $To) { $To = 'C:\LocalAI\Keys-restored-' + (Get-Date -Format 'yyyyMMdd-HHmm') }
    if (Test-Path $To) { throw "$To already exists - nothing was written" }
    if (-not $TestPassword) {
        Write-Host "Opening $File" -ForegroundColor Cyan
        $sec = Read-Host 'Password of this backup - or its recovery code' -AsSecureString
        $pw = [Text.Encoding]::UTF8.GetString((Get-PlainBytes $sec))
    }
    $res = Unprotect-Keys ([IO.File]::ReadAllBytes($File)) $(if ($TestPassword) { $TestPassword } else { $pw })
    $plain = $res.plain; Write-Host "Opened with the $($res.by)." -ForegroundColor Cyan
    $ms = New-Object IO.MemoryStream -ArgumentList (, $plain)
    $zip = New-Object IO.Compression.ZipArchive -ArgumentList $ms, ([IO.Compression.ZipArchiveMode]::Read)
    New-Item -ItemType Directory -Force -Path $To | Out-Null
    $toFull = (Resolve-Path $To).Path.TrimEnd('\'); $n = 0
    foreach ($e in $zip.Entries) {
        if (-not $e.Name) { continue }
        $target = [IO.Path]::GetFullPath((Join-Path $toFull $e.FullName.Replace('/', '\')))
        if (-not $target.StartsWith($toFull + '\')) { throw "unsafe name in the backup: $($e.FullName)" }
        New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
        $r = $e.Open(); $fs = [IO.File]::Create($target); $r.CopyTo($fs); $fs.Dispose(); $r.Dispose(); $n++
    }
    $zip.Dispose()
    Write-Host "Done: $n file(s) restored into $To (C:\LocalAI\Keys was not touched)." -ForegroundColor Green
    exit 0
} catch { Write-Host "STOPPED: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
