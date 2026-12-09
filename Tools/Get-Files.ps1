# Get-Files.ps1  (Claude, 2026-11-14, Local-Brain v34; 2026-11-17: uses Tools\aria2\aria2c.exe when present)
# Downloads a list of files (a .json "manifest" next to this script) one after another, in the background.
# Resumes half-finished files, checks each one's size and SHA-256, never fills a drive (keeps 20 GB free),
# and writes progress to <manifest>.log and <manifest>.status.json so Local-Brain can show it.
# Run it again any time: finished files are skipped. Only one copy runs per manifest.
param([Parameter(Mandatory = $true)][string]$Manifest)
$ErrorActionPreference = 'Continue'
$Manifest = (Resolve-Path $Manifest).Path
$log = [IO.Path]::ChangeExtension($Manifest, '.log')
$statusFile = [IO.Path]::ChangeExtension($Manifest, '.status.json')
function L([string]$m) { Add-Content -Path $log -Value ('{0}  {1}' -f (Get-Date -Format 'MM-dd HH:mm:ss'), $m) }
# one copy at a time
if (Test-Path $statusFile) {
    try { $old = Get-Content $statusFile -Raw | ConvertFrom-Json
          if ($old.running -and (Get-Process -Id $old.pid -ErrorAction SilentlyContinue)) { L "already running (pid $($old.pid)); this copy stops"; exit 0 } } catch {}
}
$raw = Get-Content $Manifest -Raw | ConvertFrom-Json
$items = @(); foreach ($x in $raw) { $items += $x }
$aria = Join-Path $PSScriptRoot 'aria2\aria2c.exe'      # optional: many connections per file when it's there; else curl      # Windows PowerShell 5.1 hands a JSON array over as one object: unpack it
$st = [ordered]@{ pid = $PID; running = $true; started = (Get-Date -Format s); total = $items.Count; done = 0; skipped = 0; failed = 0; current = ''; failures = @() }
function Save { $st.updated = (Get-Date -Format s); $st | ConvertTo-Json -Depth 4 | Set-Content -Path $statusFile -Encoding UTF8 }
Save
L "start: $($items.Count) file(s)"
foreach ($it in $items) {
    $dest = [string]$it.dest; $want = [int64]($(if ($it.size) { $it.size } else { 0 }))
    $st.current = $dest; Save
    try { New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null } catch { L "cannot make the folder for $dest"; $st.failed++; $st.failures += $dest; continue }
    if (Test-Path -LiteralPath $dest) {
        if ($want -eq 0 -or (Get-Item -LiteralPath $dest).Length -eq $want) { L "already here: $dest"; $st.skipped++; Save; continue }
        L "present but the wrong size, downloading again: $dest"; Remove-Item -LiteralPath $dest -Force
    }
    $part = "$dest.part"
    $have = 0; if (Test-Path -LiteralPath $part) { $have = (Get-Item -LiteralPath $part).Length }
    try { $free = (New-Object IO.DriveInfo((Split-Path $dest -Qualifier))).AvailableFreeSpace } catch { $free = [int64]::MaxValue }
    if ($want -gt 0 -and $free -lt ($want - $have + 20GB)) { L ("NO ROOM for {0}: {1:N0} GB free" -f $dest, ($free / 1GB)); $st.failed++; $st.failures += "$dest (no room)"; Save; continue }
    $ok = $false
    if ($want -gt 0 -and $have -eq $want) { $ok = $true }
    for ($try = 1; $try -le 4 -and -not $ok; $try++) {
        L "download ($try) $($it.url) -> $dest"
        if (Test-Path -LiteralPath $aria) {
            # 8 connections at once: Hugging Face serves ~1-10 MB/s per connection at night (2026-11-17: 12 Mbps on a 200 Mbps line)
            & $aria -x 8 -s 8 -k 64M -c --file-allocation=none --auto-file-renaming=false --allow-overwrite=true --console-log-level=warn --summary-interval=0 `
                --max-tries=5 --retry-wait=20 -d (Split-Path $part) -o (Split-Path $part -Leaf) $it.url 2>&1 | ForEach-Object { L "  aria2: $_" }
        } else {
            & curl.exe -L --fail -sS --retry 5 --retry-delay 20 --connect-timeout 30 -C - -o $part $it.url 2>&1 | ForEach-Object { L "  curl: $_" }
        }
        $code = $LASTEXITCODE
        $have = 0; if (Test-Path -LiteralPath $part) { $have = (Get-Item -LiteralPath $part).Length }
        if ($code -eq 0 -or ($want -gt 0 -and $have -eq $want)) { $ok = $true } else { L "  failed (curl $code), $([math]::Round($have/1GB,2)) GB so far; waiting 60 s"; Start-Sleep 60 }
    }
    if (-not $ok) { $st.failed++; $st.failures += $dest; Save; continue }
    if ($want -gt 0 -and $have -ne $want) { L "  WRONG SIZE ($have bytes, expected $want): deleted"; Remove-Item -LiteralPath $part -Force; $st.failed++; $st.failures += "$dest (size)"; Save; continue }
    $sha = [string]$it.sha256
    if (-not $sha -and $it.sha_url) { try { $sha = ((& curl.exe -sL --fail $it.sha_url) -split '\s+')[0] } catch {} }
    if ($sha) {
        $h = (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash
        if ($h -ne $sha.ToUpper()) { L "  CHECKSUM WRONG: deleted, it downloads again next run"; Remove-Item -LiteralPath $part -Force; $st.failed++; $st.failures += "$dest (checksum)"; Save; continue }
    }
    Move-Item -LiteralPath $part -Destination $dest -Force
    $st.done++; L ("  ready: {0:N2} GB{1}" -f ($have / 1GB), $(if ($sha) { ', checksum OK' } else { '' })); Save
}
$st.running = $false; $st.current = ''; Save
L "finished: $($st.done) downloaded, $($st.skipped) already here, $($st.failed) failed"
