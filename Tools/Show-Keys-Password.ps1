# Show-Keys-Password.ps1 - Dec 4. On the Surface: shows the keys backup password saved by Save-Keys-Password.bat. Works only when
# signed in to this Surface as the same Windows user who saved it. Started by Show-Keys-Password.bat.
param([string]$Folder = $PSScriptRoot, [switch]$NoPrompt)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
try {
    $f = Join-Path $Folder 'keys-password.locked'
    if (-not (Test-Path $f)) { throw "nothing saved yet: run Save-Keys-Password.bat first ($f)" }
    $lines = [IO.File]::ReadAllLines($f)
    Write-Host $lines[0] -ForegroundColor Cyan
    if (-not $NoPrompt -and (Read-Host 'Show the password on screen now? (Y/N)') -notmatch '^[Yy]') { Write-Host 'Not shown.'; exit 0 }
    $pw = [Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($lines[1]), [Text.Encoding]::ASCII.GetBytes('local-brain-keys'), 'CurrentUser'))
    Write-Host ''; Write-Host "    $pw" -ForegroundColor White; Write-Host ''
    if (-not $NoPrompt) { Read-Host 'Press Enter to clear the screen' | Out-Null; Clear-Host }
    exit 0
} catch { Write-Host "STOPPED: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
