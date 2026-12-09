# Save-Keys-Password.ps1 - Dec 4. On the Surface, in Documents\Local-Brain Keys Backup. You type the backup's password once; it is
# checked against the newest backup here, then saved LOCKED to your Windows sign-in on this PC (Windows DPAPI): only you, signed in
# on this Surface, can read it back with Show-Keys-Password.bat. Copied anywhere else the file is useless. Make a new backup with a
# new password? Run this again. Started by Save-Keys-Password.bat.
param([string]$Folder = $PSScriptRoot, [string]$TestPassword = '')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
. (Join-Path $PSScriptRoot 'Keys-Crypto.ps1')
try {
    $k = Get-ChildItem $Folder -Filter 'Keys-*.lbkey' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $k) { throw "no Keys-*.lbkey backup in $Folder" }
    if ($TestPassword) { $pw = $TestPassword } else {
        Write-Host "Checks the password against $($k.Name), then keeps it locked to your Windows sign-in on this PC." -ForegroundColor Cyan
        $pw = [Text.Encoding]::UTF8.GetString((Get-PlainBytes (Read-Host 'Password of the keys backup' -AsSecureString)))
    }
    $r = Unprotect-Keys ([IO.File]::ReadAllBytes($k.FullName)) $pw
    if ($r.by -ne 'password') { throw 'that is the recovery code, not the password. Type the password (keep the code on paper / in Google).' }
    $bytes = [Text.Encoding]::UTF8.GetBytes($pw)
    $locked = [Security.Cryptography.ProtectedData]::Protect($bytes, [Text.Encoding]::ASCII.GetBytes('local-brain-keys'), 'CurrentUser')
    $out = Join-Path $Folder 'keys-password.locked'
    [IO.File]::WriteAllText($out, "Local-Brain keys backup password, locked to $env:USERNAME on $env:COMPUTERNAME. Checked against $($k.Name) on $(Get-Date -Format 'yyyy-MM-dd HH:mm').`r`n" + [Convert]::ToBase64String($locked))
    Write-Host "Done: the password works for $($k.Name) and is saved locked in $out. Show it with Show-Keys-Password.bat." -ForegroundColor Green
    exit 0
} catch { Write-Host "STOPPED: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
