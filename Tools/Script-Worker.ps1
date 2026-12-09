# Script-Worker.ps1 - runs ONE Blender script job on another PC (a Neuron) for Local-Brain (parts\89s_blendjobs.py).
# Local-Brain unpacks a pack into <work>\ (tools\, in\, job.json) through a signed command and starts this in the background.
# It runs Blender headless with the job's script inside <work>\in, zips <work>\out (+ any in\out) and the log, and posts it back
# to Local-Brain's node door. Below-normal priority so the PC stays usable. Nothing is written outside <work>\, removed at the end.
param([string]$Work, [string]$Blender, [string]$Up, [string]$Token, [int]$Threads = 0)
$ErrorActionPreference = 'Continue'; $ProgressPreference = 'SilentlyContinue'
try { (Get-Process -Id $PID).PriorityClass = 'BelowNormal' } catch { }
$logF = Join-Path $Work 'job.log'
function Say($m) { Add-Content $logF "$(Get-Date -Format 'MM-dd HH:mm:ss')  $m" }
function Send($ok, [string]$file, [string]$why) {
    $short = if ($why.Length -gt 200) { $why.Substring(0, 200) } else { $why }       # audit R9: the full text goes in the body
    $u = "$Up&ok=$(if ($ok) { 1 } else { 0 })&why=$([uri]::EscapeDataString($short))"
    for ($i = 0; $i -lt 10; $i++) {                                                 # audit R2: ~10 minutes, not 2.5
        try {
            if ($file) { Invoke-WebRequest -Uri $u -Method Post -InFile $file -ContentType 'application/zip' -UseBasicParsing -TimeoutSec 600 -Headers @{ 'X-Build-Token' = $Token } | Out-Null }
            else { Invoke-WebRequest -Uri $u -Method Post -Body ([Text.Encoding]::UTF8.GetBytes("$why")) -ContentType 'text/plain' -UseBasicParsing -TimeoutSec 60 -Headers @{ 'X-Build-Token' = $Token } | Out-Null }
            return $true
        } catch { Start-Sleep -Seconds ([math]::Min(90, 10 * ($i + 1))) }
    }
    return $false
}
$t0 = Get-Date
try {
    $jj = Get-Content (Join-Path $Work 'job.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $in = Join-Path $Work 'in'; $out = Join-Path $Work 'out'
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    Say "$($jj.name): $($jj.script) on $env:COMPUTERNAME ($((& $Blender --version 2>$null | Select-Object -First 1)))"
    $tArgs = @(); if ($Threads -gt 0) { $tArgs = @('-t', "$Threads") }
    $env:SJ_OUT = $out
    Push-Location $in
    $txt = & $Blender -b @tArgs --factory-startup --python-exit-code 1 --python (Join-Path $Work "tools\$($jj.script)") -- @($jj.args) 2>&1 | Out-String
    $code = $LASTEXITCODE
    Pop-Location
    Add-Content $logF $txt
    Say "$($jj.name): exit $code in $([math]::Round(((Get-Date) - $t0).TotalMinutes, 1)) min"
    if (Test-Path (Join-Path $in 'out')) { Copy-Item (Join-Path $in 'out\*') $out -Recurse -Force }
    if ($code -ne 0) { Send $false '' ("exit $code on $env:COMPUTERNAME`n" + ((Get-Content $logF -Tail 80) -join "`n")) | Out-Null }
    else {
        $res = Join-Path $Work 'result'; New-Item -ItemType Directory -Force -Path "$res\out" | Out-Null
        Copy-Item "$out\*" "$res\out\" -Recurse -Force
        Copy-Item $logF "$res\job.log" -Force
        $zip = Join-Path $Work 'result.zip'
        Compress-Archive -Path "$res\*" -DestinationPath $zip -Force
        if (-not (Send $true $zip '')) {
            # audit R2: never throw an hour of Blender away: keep the result next to the work folders
            $keep = Join-Path (Split-Path $Work -Parent) 'sj-unsent'; New-Item -ItemType Directory -Force -Path $keep | Out-Null
            Copy-Item $zip (Join-Path $keep "$($jj.name)-$Token.zip") -Force
            Say "could not send the result back: kept in $keep"
        }
    }
} catch {
    Send $false '' ("the job script stopped on $env:COMPUTERNAME`: $($_.Exception.Message)") | Out-Null
} finally {
    Start-Sleep 2
    try { Set-Location $env:TEMP; Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue } catch { }
}
