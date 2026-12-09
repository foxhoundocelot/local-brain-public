# Blend-Worker.ps1 - runs ONE asset build on another PC (a Neuron) for Local-Brain's asset queue.
# Local-Brain (parts\89n_blendhelp.py) unpacks a build pack into <work>\ (tools\, state\, job.json, this file) through a
# signed command and starts this script in the background. It runs the same steps as the Dell (Tools\Build-Chain.ps1),
# zips what came out (out\ = the asset folder, state\clean.glb, build.log) and sends it back to Local-Brain's node door.
# Runs at below-normal priority so the PC stays usable. Nothing is written outside <work>\ ; <work>\ is removed at the end.
param([string]$Work, [string]$Blender, [string]$Up, [string]$Token, [int]$Threads = 0)
$ErrorActionPreference = 'Continue'; $ProgressPreference = 'SilentlyContinue'
try { (Get-Process -Id $PID).PriorityClass = 'BelowNormal' } catch { }
$logF = Join-Path $Work 'build.log'
function Say($m, $c = 'Gray') { Add-Content $logF "$(Get-Date -Format 'MM-dd HH:mm:ss')  $m" }
$tools = Join-Path $Work 'tools'
$env:RIG_LISTS = $tools                                        # h3d_rig_limbs.py reads rig_spine.txt / rig_limbs.txt from here
function Blend($script, [string[]]$a) {
    $tArgs = @(); if ($Threads -gt 0) { $tArgs = @('-t', "$Threads") }       # fewer threads = less heat (set per PC on the hub)
    $out = & $Blender -b @tArgs --factory-startup --python-exit-code 1 --python (Join-Path $tools $script) -- @a 2>&1 | Out-String
    $code = $LASTEXITCODE
    Add-Content $logF $out
    ($out -split "`n" | Where-Object { $_ -match '^h3d_' }) | ForEach-Object { Say "    $($_.Trim())" }
    return ($code -eq 0)
}
function Send($ok, [string]$file, [string]$why) {
    $u = "$Up&ok=$(if ($ok) { 1 } else { 0 })&why=$([uri]::EscapeDataString($why))"
    for ($i = 0; $i -lt 5; $i++) {
        try {
            if ($file) { Invoke-WebRequest -Uri $u -Method Post -InFile $file -ContentType 'application/zip' -UseBasicParsing -TimeoutSec 600 -Headers @{ 'X-Build-Token' = $Token } | Out-Null }
            else { Invoke-WebRequest -Uri $u -Method Post -Body ([Text.Encoding]::UTF8.GetBytes("$why")) -ContentType 'text/plain' -UseBasicParsing -TimeoutSec 60 -Headers @{ 'X-Build-Token' = $Token } | Out-Null }
            return $true
        } catch { Start-Sleep -Seconds (10 * ($i + 1)) }
    }
    return $false
}
$t0 = Get-Date
try {
    $jj = Get-Content (Join-Path $Work 'job.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $j = [pscustomobject]@{ Name = $jj.name; Height = $jj.height; Vpm = $jj.vpm; Creature = [bool]$jj.creature; Dir = (Join-Path $Work 'state') }
    $st = [pscustomobject]@{ Id = $jj.style; Voxels = [bool]$jj.voxels; Textured = [bool]$jj.textured; Faces = [int]$jj.faces }
    $dest = Join-Path $Work 'out'
    Say "$($j.Name): building on $env:COMPUTERNAME ($((& $Blender --version 2>$null | Select-Object -First 1)))"
    . (Join-Path $tools 'Build-Chain.ps1')
    $ok = Build-Chain $j $st ([bool]$jj.ischar) $dest
    Say "$($j.Name): $(if ($ok) { 'done' } else { 'FAILED' }) in $([math]::Round(((Get-Date) - $t0).TotalMinutes, 1)) min on $env:COMPUTERNAME"
    if (-not $ok) { Send $false '' ("the build failed on $env:COMPUTERNAME`n" + ((Get-Content $logF -Tail 60) -join "`n")) | Out-Null }
    else {
        $res = Join-Path $Work 'result'; New-Item -ItemType Directory -Force -Path "$res\out", "$res\state" | Out-Null
        Copy-Item "$dest\*" "$res\out\" -Recurse -Force
        Copy-Item (Join-Path $j.Dir 'clean.glb') "$res\state\clean.glb" -Force -ErrorAction SilentlyContinue
        Copy-Item $logF "$res\build.log" -Force
        $zip = Join-Path $Work 'result.zip'
        Compress-Archive -Path "$res\*" -DestinationPath $zip -Force
        if (-not (Send $true $zip '')) { Say "could not send the result back" }
    }
} catch {
    Send $false '' ("the build script stopped on $env:COMPUTERNAME`: $($_.Exception.Message)") | Out-Null
} finally {
    Start-Sleep 2
    try { Set-Location $env:TEMP; Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue } catch { }
}
