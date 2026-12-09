# Kiwix-Server.ps1 - Local-Brain's "local web": kiwix-serve over every .zim in the Reference folder.
# Each .zim (Wikipedia Medicine, NHS medicines, iFixit, Stack Exchange...) carries its own search index, so nothing is indexed here.
# -Start: rebuilds library.xml (Reference folder + intranet drop folder, via intranet.py), stops an old copy, starts kiwix-serve
#         hidden with --monitorLibrary (later rescans are picked up live).
# -Stop:  stops kiwix-serve.   -Status: says whether it answers.
# Settings (environment variables, all optional):
#   KIWIX_HOME  folder with bin\kiwix-serve.exe (default D:\LocalAI-Data\kiwix)
#   KIWIX_ZIMS  folder with the .zim files       (default <KIWIX_HOME>\..\Reference)
#   KIWIX_PORT  port (default 8194)   KIWIX_ADDRESS  address to listen on (default 127.0.0.1 = this PC only)
param([switch]$Start, [switch]$Stop, [switch]$Status)
$Home_ = if ($env:KIWIX_HOME) { $env:KIWIX_HOME } else { 'D:\LocalAI-Data\kiwix' }
$Zims  = if ($env:KIWIX_ZIMS) { $env:KIWIX_ZIMS } else { Join-Path (Split-Path -Parent $Home_) 'Reference' }
$Port  = if ($env:KIWIX_PORT) { $env:KIWIX_PORT } else { '8194' }
$Addr  = if ($env:KIWIX_ADDRESS) { $env:KIWIX_ADDRESS } else { '127.0.0.1' }
$Bin   = Join-Path $Home_ 'bin'
$Lib   = Join-Path $Home_ 'library.xml'
$Log   = Join-Path $Home_ 'kiwix-serve.log'

function Test-Answer {
    try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$Port/catalog/v2/entries?count=1"; return $r.StatusCode -eq 200 } catch { return $false }
}
function Stop-Kiwix {
    # only the kiwix-serve on our port: the panel's older "Reference library" service runs its own copy on 8095
    $p = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue } | Where-Object { $_.ProcessName -eq 'kiwix-serve' })
    if ($p.Count) { $p | Stop-Process -Force; Start-Sleep -Seconds 1; Write-Host "Stopped kiwix-serve on port $Port." }
    else { Write-Host 'kiwix-serve was not running.' }
}

if (-not (Test-Path (Join-Path $Bin 'kiwix-serve.exe'))) { Write-Host "kiwix-serve.exe not found in $Bin"; exit 1 }

if ($Stop) { Stop-Kiwix; exit 0 }
if ($Status) {
    if (Test-Answer) { Write-Host "Local web is up: http://127.0.0.1:$Port" } else { Write-Host "Local web is not answering on port $Port." }
    exit 0
}
if ($Start) {
    Stop-Kiwix
    # the book list: every .zim in the Reference folder and in the intranet drop folder (intranet.py, also used by the panel)
    $py = (Get-Command python -ErrorAction SilentlyContinue).Source
    if ($py) {
        $env:KIWIX_HOME = $Home_; $env:KIWIX_ZIMS = $Zims
        & $py (Join-Path $PSScriptRoot 'intranet.py') --build
    } else {
        Write-Host 'Python not found: serving only the Reference folder.'
        $tmp = "$Lib.new"; Remove-Item $tmp -ErrorAction SilentlyContinue
        foreach ($z in @(Get-ChildItem -Path $Zims -Filter '*.zim' -File -ErrorAction SilentlyContinue)) {
            & (Join-Path $Bin 'kiwix-manage.exe') $tmp add $z.FullName 2>&1 | Out-Null
        }
        if (Test-Path $tmp) { Move-Item $tmp $Lib -Force }
    }
    if (-not (Test-Path $Lib)) { Write-Host 'No book could be added, kiwix-serve not started.'; exit 1 }
    # --monitorLibrary: a rescan (Add-To-Intranet.bat, /added in chat, the panel every few minutes) is picked up without a restart
    $args_ = @('--library', $Lib, '--port', $Port, '--address', $Addr, '--monitorLibrary', '--nodatealiases')
    Start-Process -FilePath (Join-Path $Bin 'kiwix-serve.exe') -ArgumentList $args_ -WorkingDirectory $Home_ -WindowStyle Hidden `
        -RedirectStandardOutput $Log -RedirectStandardError "$Log.err"
    for ($i = 0; $i -lt 15; $i++) { if (Test-Answer) { break }; Start-Sleep -Seconds 1 }
    if (Test-Answer) { Write-Host "Local web is up: http://127.0.0.1:$Port" }
    else { Write-Host "kiwix-serve did not answer on port $Port. See $Log.err"; exit 1 }
}
