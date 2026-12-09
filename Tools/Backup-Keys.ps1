# Backup-Keys.ps1 - an ENCRYPTED backup of C:\LocalAI\Keys on the Z440's mirror drive (Nov 27, Owner: "back the key up on the
# mirror drive"). The folder is zipped in memory, encrypted with AES-256 (key from YOUR password: PBKDF2-SHA256, 600,000 rounds,
# random salt) and sealed with an HMAC-SHA256 check, then written to \\STORAGE-PC\AssetLibrary\_Keys-Backup\Keys-<date>.lbkey.
# The written file is read back and opened again to prove it works. The password is never saved anywhere: without it the
# backup cannot be opened. Restore with Restore-Keys.bat. Started by Backup-Keys.bat.
# Dec 4: format LBKEY2 (Keys-Crypto.ps1): the password OR a random recovery code (shown once, printable) opens it.
# Dec 4: the same file also goes to the Surface (Documents\Local-Brain Keys Backup, with Copy-Keys-To-USB.bat for a stick when
# needed). Each place is tried on its own: one failing does not stop the other; at least one must work.
param([string]$Source = 'C:\LocalAI\Keys', [string]$Dest = '\\STORAGE-PC\AssetLibrary\_Keys-Backup', [string]$TestPassword = '',
      [string]$ToPc = 'ARM-LAPTOP', [string]$Hub = 'http://127.0.0.1:8190', [string]$SurfaceFolder = 'Local-Brain Keys Backup')     # -ToPc '' = no Surface copy; -Dest '' = no Z440 copy
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
. (Join-Path $PSScriptRoot 'Keys-Crypto.ps1')                # Dec 4: the encryption (LBKEY2: password lock + recovery-code lock)
# Dec 4: the recovery code. Shown ONCE (and on a page to print, deleted again); it opens the backup if the password is forgotten.
function Show-RecoveryCode([string]$code, [string]$fname) {
    if ($TestPassword) { Write-Host "TEST-RECOVERY-CODE $code"; return }
    Write-Host ''
    Write-Host '  RECOVERY CODE - opens this backup if you ever forget the password:' -ForegroundColor Yellow
    Write-Host ''; Write-Host "      $code" -ForegroundColor White; Write-Host ''
    Write-Host '  Keep it in two places, for example:' -ForegroundColor Yellow
    Write-Host '   - on paper (the page that just opened: print it, or write the code down) in a drawer or safe;'
    Write-Host '   - in Google Password Manager (passwords.google.com, or on your phone: Google settings > Password Manager > Add):'
    Write-Host '     site "local-brain-keys", username "recovery code", password = the code. Save the backup PASSWORD there too.'
    $html = Join-Path $env:TEMP ('Local-Brain-Recovery-Code-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.html')
    $page = "<!doctype html><meta charset=utf-8><title>Local-Brain keys recovery code</title><body style='font-family:Segoe UI,sans-serif;max-width:640px;margin:40px auto'>" +
            "<h2>Local-Brain keys backup: recovery code</h2><p>Opens the encrypted Keys backup <b>$fname</b> (and later backups only if they show this same code - each new backup gets a new code).</p>" +
            "<p style='font:bold 28px Consolas,monospace;letter-spacing:2px;border:2px solid #000;padding:16px;text-align:center'>$code</p>" +
            "<p>Use it in Restore-Keys.bat instead of the password (dashes and capitals do not matter).</p><p>Made $(Get-Date -Format 'yyyy-MM-dd HH:mm') on the Dell. Keep this page somewhere safe and private.</p>" +
            "<script>window.onload=function(){window.print()}</script></body>"
    Set-Content -Path $html -Value $page -Encoding UTF8
    try {
        Start-Process $html
        do {
            $last = (Read-Host "When it is written down / printed / saved, type the LAST 5 characters of the code to go on").Trim().ToUpper()
            $ok = $last -eq $code.Substring($code.Length - 5)
            if (-not $ok) { Write-Host '  That does not match the end of the code above. Look again.' -ForegroundColor Red }
        } until ($ok)
    } finally { Start-Sleep 2; Remove-Item $html -Force -ErrorAction SilentlyContinue }
    Clear-Host
    Write-Host 'Recovery code saved by you (the page was deleted again). Carrying on...' -ForegroundColor Green
}
# ---- Dec 4 (Owner: "keep them on the Surface and have a .bat that copies them to a usb if i ever need to") ----
# The same encrypted file also goes to the Surface: staged in the Dell inbox, MOVED to the Surface's Neuron inbox by Local-Brain's
# Files job (the Surface checks the SHA-256; the staged copy is deleted only after that), then filed by a runner job into
# <Surface user>\Documents\Local-Brain Keys Backup with Restore-Keys and Copy-Keys-To-USB next to it. Needs the panel running.
function Send-ToSurface([string]$lbkey, [string]$sha256) {
    if (-not $ToPc) { return 'skipped (no -ToPc)' }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'; $name = "Keys-Backup-$stamp"
    $stage = Join-Path $env:USERPROFILE "Downloads\From Local-Brain\$name"
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    Copy-Item $lbkey $stage
    foreach ($f in 'Keys-Crypto.ps1', 'Restore-Keys.bat', 'Restore-Keys.ps1', 'Copy-Keys-To-USB.bat', 'Copy-Keys-To-USB.ps1', 'Save-Keys-Password.bat', 'Save-Keys-Password.ps1', 'Show-Keys-Password.bat', 'Show-Keys-Password.ps1') { Copy-Item (Join-Path $PSScriptRoot $f) $stage }
    try {
        $pl = (Invoke-RestMethod "$Hub/api/x/files/places" -TimeoutSec 30).places | Where-Object { $_.kind -eq 'inbox' -and ($_.host -eq $ToPc -or $_.node -eq $ToPc) } | Select-Object -First 1
        if (-not $pl) { throw "$ToPc is not on the Files page (offline, or not a Neuron)" }
        $body = @{ op = 'move'; items = @(@{ place = 'dell'; path = $name }); to = @{ place = $pl.id; path = '' } } | ConvertTo-Json -Depth 5
        $job = (Invoke-RestMethod "$Hub/api/x/files/copy" -Method Post -Body $body -ContentType 'application/json' -TimeoutSec 30).job
        $t0 = Get-Date
        do { Start-Sleep 2; $j = (Invoke-RestMethod "$Hub/api/x/files/jobs" -TimeoutSec 30).jobs | Where-Object { $_.id -eq $job.id } }
        while ($j -and $j.state -in 'waiting', 'running' -and ((Get-Date) - $t0).TotalMinutes -lt 15)
        if (-not $j -or $j.state -ne 'done') { throw "the copy to $($pl.pc) did not finish: $($j.state) $($j.note)" }
        # file it on the Surface (its own normal user, through the runner) and check the hash there
        $ps = @"
`$src = Join-Path `$env:USERPROFILE 'Downloads\From Local-Brain\$name'
`$dst = Join-Path `$env:USERPROFILE 'Documents\$SurfaceFolder'
New-Item -ItemType Directory -Force -Path `$dst | Out-Null
Get-ChildItem `$src -File | ForEach-Object { Move-Item `$_.FullName (Join-Path `$dst `$_.Name) -Force }
Remove-Item `$src -Force -ErrorAction SilentlyContinue
`$k = Join-Path `$dst '$(Split-Path $lbkey -Leaf)'
`$h = if (Test-Path `$k) { (Get-FileHash `$k -Algorithm SHA256).Hash.ToLower() } else { 'missing' }
'FILED ' + `$h + ' ' + `$dst + ' (' + @(Get-ChildItem `$dst -Filter 'Keys-*.lbkey').Count + ' backup(s) there)'
"@
        $req = "keys-surface-$stamp"; $tin = 'C:\LocalAI\Claude-Tasks\in'; $out = "C:\LocalAI\Claude-Tasks\out\$req.json"
        @{ tool = 'node_run'; node = $ToPc; timeout = 60; wait = 90; script = $ps } | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $tin "$req.tmp")
        Move-Item (Join-Path $tin "$req.tmp") (Join-Path $tin "$req.json")
        $t0 = Get-Date; while (-not (Test-Path $out) -and ((Get-Date) - $t0).TotalSeconds -lt 180) { Start-Sleep 2 }
        if (-not (Test-Path $out)) { throw "the Surface did not answer the filing job ($req)" }
        $r = Get-Content $out -Raw | ConvertFrom-Json
        if ("$($r.out)" -notmatch "FILED $sha256 ") { throw "filing on the Surface: $($r.note) $($r.out)" }
        return ("$($r.out)" -replace '^FILED \S+ ', '')
    } finally { if (Test-Path $stage) { Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue } }
}
try {
    if (-not (Test-Path $Source)) { throw "no folder $Source" }
    $files = @(Get-ChildItem $Source -Recurse -File)
    if (-not $files.Count) { throw "$Source is empty" }
    if ($TestPassword) { $pw = [Text.Encoding]::UTF8.GetBytes($TestPassword) } else {
        Write-Host "Backing up $($files.Count) file(s) from $Source (their contents are not shown)." -ForegroundColor Cyan
        $a = Read-Host 'Pick a password for this backup (12+ characters, write it down somewhere safe)' -AsSecureString
        $b = Read-Host 'Type it again' -AsSecureString
        $pw = Get-PlainBytes $a; $pw2 = Get-PlainBytes $b
        if (-not (Same $pw $pw2)) { throw 'The two passwords differ. Nothing was written.' }
        if ($pw.Length -lt 12) { throw 'Use at least 12 characters. Nothing was written.' }
    }
    $ms = New-Object IO.MemoryStream
    $zip = New-Object IO.Compression.ZipArchive -ArgumentList $ms, ([IO.Compression.ZipArchiveMode]::Create), $true
    $base = (Resolve-Path $Source).Path.TrimEnd('\')
    foreach ($f in $files) {
        $e = $zip.CreateEntry($f.FullName.Substring($base.Length + 1).Replace('\', '/'))
        $w = $e.Open(); $bytes = [IO.File]::ReadAllBytes($f.FullName); $w.Write($bytes, 0, $bytes.Length); $w.Dispose()
    }
    $zip.Dispose(); $plain = $ms.ToArray(); $ms.Dispose()
    $code = New-RecoveryCode
    $blob = Protect-Keys $plain $pw (Get-CodeBytes $code)
    $tmp = Join-Path $env:TEMP ('Keys-' + (Get-Date -Format 'yyyyMMdd-HHmm') + '.lbkey')
    [IO.File]::WriteAllBytes($tmp, $blob)
    try {
        $fileBytes = [IO.File]::ReadAllBytes($tmp)
        $back = Unprotect-Keys $fileBytes ([Text.Encoding]::UTF8.GetString($pw))
        if (-not (Same $back.plain $plain)) { throw 'the written file did not open back to the same contents with the password' }
        $back = Unprotect-Keys $fileBytes $code
        if (-not (Same $back.plain $plain) -or $back.by -ne 'recovery code') { throw 'the written file did not open with the recovery code' }
        $full = (Get-FileHash $tmp -Algorithm SHA256).Hash.ToLower(); $sha = $full.Substring(0, 16)
        Write-Host "Made the encrypted backup ($([math]::Round($blob.Length / 1KB, 1)) KB, $($files.Count) file(s)), read back and opened again with the password AND the recovery code: OK. Fingerprint $sha" -ForegroundColor Green
        Show-RecoveryCode $code (Split-Path $tmp -Leaf)
        $got = @()
        if ($Dest) {
            try {
                New-Item -ItemType Directory -Force -Path $Dest | Out-Null
                $out = Join-Path $Dest (Split-Path $tmp -Leaf); Copy-Item $tmp $out -Force
                if ((Get-FileHash $out -Algorithm SHA256).Hash.ToLower() -ne $full) { throw "the copy at $out does not match" }
                $got += "Z440 mirror drive: $out"; Write-Host "  Z440: $out" -ForegroundColor Green
            } catch { Write-Host "  Z440 copy FAILED: $($_.Exception.Message)" -ForegroundColor Yellow }
        }
        if ($ToPc) {
            try { $w = Send-ToSurface $tmp $full; $got += "Surface: $w"; Write-Host "  Surface: $w" -ForegroundColor Green }
            catch { Write-Host "  Surface copy FAILED: $($_.Exception.Message)" -ForegroundColor Yellow }
        }
        if (-not $got.Count) { throw 'no place got the backup (see the lines above)' }
        Write-Host "Done: the backup is in $($got.Count) place(s). On the Surface, Copy-Keys-To-USB.bat in that folder puts it on a stick." -ForegroundColor Green
        Write-Host 'Keep the password AND the recovery code safe: either one opens this backup, nothing else does.' -ForegroundColor Yellow
        if ($ToPc) { Write-Host 'Optional, on the Surface: Save-Keys-Password.bat in that folder locks the password to your Surface sign-in.' }
        exit 0
    } finally { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
} catch { Write-Host "STOPPED: $($_.Exception.Message)" -ForegroundColor Red; exit 1 }
