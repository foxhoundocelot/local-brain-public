# Glia-Worker.ps1 - runs ONE Glia job part on a Neuron for Local-Brain (parts\89zzzzz_glia.py, Glia Phase 1, Nov 26 2026).
# Local-Brain unpacks a pack into <work>\ (tools\, in\, job.json) through a signed command and starts this in the background.
# job.json names a RUNNER from the fixed list below and its checked parameters; a recipe never carries a command line.
# Progress goes to Local-Brain every ~10 s; at the end <work>\out + the log are zipped and posted back to the node door.
# Below-normal priority so the PC stays usable. Writes worker.pid (Cancel kills that process tree). Nothing outside <work>\
# except the input cache <Glia folder>\cache (Phase 2, Nov 27: blender-render chunks and the ffmpeg-stitch join).
param([string]$Work, [string]$Up, [string]$Prog, [string]$Token, [string]$Blender = '', [int]$Threads = 0, [string]$Ffmpeg = '')
$ErrorActionPreference = 'Continue'; $ProgressPreference = 'SilentlyContinue'
try { (Get-Process -Id $PID).PriorityClass = 'BelowNormal' } catch { }
Set-Content (Join-Path $Work 'worker.pid') "$PID"
$logF = Join-Path $Work 'job.log'
function Say($m) { Add-Content $logF "$(Get-Date -Format 'MM-dd HH:mm:ss')  $m" }
$script:lastProg = [datetime]::MinValue
function Prog([int]$pct, [string]$step, [switch]$Now) {
    if (-not $Now -and ((Get-Date) - $script:lastProg).TotalSeconds -lt 10) { return }
    $script:lastProg = Get-Date
    $tail = ''; try { $tail = ((Get-Content $logF -Tail 6 -ErrorAction SilentlyContinue) -join "`n") } catch { }
    $u = "$Prog&pct=$pct&step=$([uri]::EscapeDataString($step))"
    try { Invoke-WebRequest -Uri $u -Method Post -Body ([Text.Encoding]::UTF8.GetBytes($tail)) -ContentType 'text/plain' -UseBasicParsing -TimeoutSec 15 -Headers @{ 'X-Glia-Token' = $Token } | Out-Null } catch { }
}
function Send($ok, [string]$file, [string]$why) {
    $short = if ($why.Length -gt 200) { $why.Substring(0, 200) } else { $why }
    $u = "$Up&ok=$(if ($ok) { 1 } else { 0 })&why=$([uri]::EscapeDataString($short))"
    for ($i = 0; $i -lt 10; $i++) {
        try {
            if ($file) { Invoke-WebRequest -Uri $u -Method Post -InFile $file -ContentType 'application/zip' -UseBasicParsing -TimeoutSec 600 -Headers @{ 'X-Glia-Token' = $Token } | Out-Null }
            else { Invoke-WebRequest -Uri $u -Method Post -Body ([Text.Encoding]::UTF8.GetBytes("$why")) -ContentType 'text/plain' -UseBasicParsing -TimeoutSec 60 -Headers @{ 'X-Glia-Token' = $Token } | Out-Null }
            return $true
        } catch { Start-Sleep -Seconds ([math]::Min(90, 10 * ($i + 1))) }
    }
    return $false
}

# ---------------------------------------------------------------- runners (the only things a Glia job can do)
function Run-TestHello($jj, $out) {
    $secs = [int]$jj.params.seconds; if ($secs -lt 1) { $secs = 30 }
    $sha = [Security.Cryptography.SHA256]::Create(); $buf = New-Object byte[] 65536; $rng = New-Object Random
    $t0 = Get-Date; $n = 0
    while (((Get-Date) - $t0).TotalSeconds -lt $secs) {
        $rng.NextBytes($buf); [void]$sha.ComputeHash($buf); $n++
        if ($n % 200 -eq 0) { Prog ([int](100 * ((Get-Date) - $t0).TotalSeconds / $secs)) "hashing ($n blocks)" }
    }
    $info = "Glia test-hello`r`nPC: $env:COMPUTERNAME`r`nthreads: $env:NUMBER_OF_PROCESSORS`r`nseconds: $secs`r`nhash blocks: $n`r`nfinished: $(Get-Date -Format s)"
    Set-Content (Join-Path $out 'hello.txt') $info -Encoding UTF8
    Say "test-hello: $n hash blocks in $secs s"
    return 0
}

function Run-BlenderScript($jj, $out) {
    if (-not $Blender -or -not (Test-Path $Blender)) { throw "Blender not found on $env:COMPUTERNAME" }
    $in = Join-Path $Work 'in'
    $script = Join-Path $Work "tools\$($jj.params.script)"
    if (-not (Test-Path $script)) { throw "script $($jj.params.script) is not in the pack" }
    $env:SJ_OUT = $out
    $a = @('-b'); if ($Threads -gt 0) { $a += @('-t', "$Threads") }
    $a += @('--factory-startup', '--python-exit-code', '1', '--python', "`"$script`"", '--') + @($jj.args | ForEach-Object { "$_" })
    Say "Blender: $($jj.params.script) $($jj.args -join ' ')"
    $bo = Join-Path $Work 'blender.txt'
    $p = Start-Process -FilePath $Blender -ArgumentList $a -WorkingDirectory $in -NoNewWindow -PassThru -RedirectStandardOutput $bo -RedirectStandardError (Join-Path $Work 'blender-err.txt')
    try { $p.PriorityClass = 'BelowNormal' } catch { }
    $t0 = Get-Date
    while (-not $p.HasExited) { Start-Sleep -Seconds 3; Prog -1 "Blender running $([math]::Round(((Get-Date) - $t0).TotalMinutes, 1)) min" }
    $p.WaitForExit()
    foreach ($f in @($bo, (Join-Path $Work 'blender-err.txt'))) { if (Test-Path $f) { Add-Content $logF (Get-Content $f -Raw -ErrorAction SilentlyContinue) } }
    if (Test-Path (Join-Path $in 'out')) { Copy-Item (Join-Path $in 'out\*') $out -Recurse -Force }
    return $p.ExitCode
}

# ---------------------------------------------------------------- Phase 2: input files (cached per PC in <Glia folder>\cache) and tools
$script:cache = Join-Path (Split-Path (Split-Path $Work -Parent) -Parent) 'cache'
function Get-JobFile($f) {
    New-Item -ItemType Directory -Force -Path $script:cache | Out-Null
    $c = Join-Path $script:cache "$($f.cache)"
    if ((Test-Path -LiteralPath $c) -and ((Get-Item -LiteralPath $c).Length -eq [int64]$f.size)) {
        Say "input $($f.name): from this PC's cache"; (Get-Item -LiteralPath $c).LastWriteTime = Get-Date; return $c }
    $tmp = "$c.part"
    if ("$($f.mode)" -eq 'share') {
        Say "input $($f.name): copying $([math]::Round([int64]$f.size / 1MB, 1)) MB from the cluster share"
        Copy-Item -LiteralPath "$($f.src)" -Destination $tmp -Force
    } else {
        Say "input $($f.name): downloading $([math]::Round([int64]$f.size / 1MB, 1)) MB from Local-Brain"
        $u = ($Up -replace '/glres\?', '/glfile?') + "&f=$([uri]::EscapeDataString("$($f.key)"))"
        Invoke-WebRequest -Uri $u -OutFile $tmp -UseBasicParsing -TimeoutSec 3600 -Headers @{ 'X-Glia-Token' = $Token }
    }
    if (-not (Test-Path -LiteralPath $tmp) -or (Get-Item -LiteralPath $tmp).Length -ne [int64]$f.size) {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue; throw "input $($f.name) arrived with the wrong size" }
    Move-Item -LiteralPath $tmp -Destination $c -Force
    return $c
}
function Clear-OldCache {
    # a cached file not used for 7 days goes (every use touches its date)
    if (Test-Path $script:cache) { Get-ChildItem $script:cache -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-7) } | Remove-Item -Force -ErrorAction SilentlyContinue }
}
function Start-Logged($exe, $argList, $tag, $cwd) {
    $p = Start-Process -FilePath $exe -ArgumentList $argList -WorkingDirectory $cwd -NoNewWindow -PassThru -RedirectStandardOutput (Join-Path $Work "$tag.txt") -RedirectStandardError (Join-Path $Work "$tag-err.txt")
    $null = $p.Handle
    try { $p.PriorityClass = 'BelowNormal' } catch { }
    return $p
}
function Add-ToolLog($tag, [int]$lines = 300) {
    foreach ($f in @((Join-Path $Work "$tag.txt"), (Join-Path $Work "$tag-err.txt"))) { if (Test-Path $f) { Add-Content $logF ((Get-Content $f -Tail $lines -ErrorAction SilentlyContinue) -join "`r`n") } }
}

function Run-BlenderRender($jj, $out) {
    if (-not $Blender -or -not (Test-Path $Blender)) { throw "Blender $($jj.blender_ver) not found on $env:COMPUTERNAME" }
    Clear-OldCache
    $in = Join-Path $Work 'in'; New-Item -ItemType Directory -Force -Path $in | Out-Null
    $tools = Join-Path $Work 'tools'
    $s = [int]$jj.frames[0]; $e = [int]$jj.frames[1]; $want = $e - $s + 1
    if ($jj.test_scene) {
        $scene = Join-Path $in 'glia_test.blend'
        Say 'building the test scene'
        $p = Start-Logged $Blender @('-b', '--factory-startup', '--python-exit-code', '2', '--python', "`"$(Join-Path $tools 'glia_test_scene.py')`"", '--', "`"$scene`"") 'scene' $in
        $p.WaitForExit(); Add-ToolLog 'scene' 40
        if ($p.ExitCode -ne 0 -or -not (Test-Path $scene)) { throw "could not build the test scene (Blender exit $($p.ExitCode))" }
    } else {
        $f = @($jj.files | Where-Object { $_.key -eq 'scene' })[0]
        if (-not $f) { throw 'the job has no .blend' }
        $scene = Get-JobFile $f
    }
    $env:GLIA_DEVICE = "$($jj.params.device)"; $env:GLIA_SAMPLES = "$($jj.params.samples)"; $env:GLIA_GPUS = (@($jj.gpus) -join ',')
    $a = @('--factory-startup', '-b', "`"$scene`"")
    if ($Threads -gt 0) { $a += @('-t', "$Threads") }
    $a += @('--python-exit-code', '2', '--python', "`"$(Join-Path $tools 'glia_render_setup.py')`"", '-o', "`"$(Join-Path $out 'frame_####')`"", '-F', 'PNG', '-x', '1', '-s', "$s", '-e', "$e", '-a')
    Say "Blender $($jj.blender_ver) ($Blender): frames $s-$e ($want), device $($jj.params.device) $(@($jj.gpus) -join ',')"
    $p = Start-Logged $Blender $a 'blender' $in
    $t0 = Get-Date
    while (-not $p.HasExited) {
        Start-Sleep -Seconds 3
        $n = @(Get-ChildItem $out -Filter 'frame_*.png' -ErrorAction SilentlyContinue).Count
        Prog ([int](100 * $n / $want)) "frame $n of $want ($([math]::Round(((Get-Date) - $t0).TotalMinutes, 1)) min)"
    }
    $p.WaitForExit()
    $bt = Join-Path $Work 'blender.txt'                # the setup script's GLIA: lines (engine, device, samples) first: Cycles' progress lines push them out of the tail
    if (Test-Path $bt) { Select-String -Path $bt -Pattern '^GLIA:' -ErrorAction SilentlyContinue | ForEach-Object { Say $_.Line } }
    Add-ToolLog 'blender' 300
    $secs = ((Get-Date) - $t0).TotalSeconds
    if ($p.ExitCode -ne 0) { Say "Blender exit $($p.ExitCode)"; return $p.ExitCode }
    $miss = @($s..$e | Where-Object { -not (Test-Path (Join-Path $out ('frame_{0:D4}.png' -f $_))) })
    if ($miss.Count) { Say "only $($want - $miss.Count) of $want frames (first missing: $($miss[0]))"; return 3 }
    Say ("rendered $want frames in {0:N0} s = {1:N1} s per frame on $env:COMPUTERNAME" -f $secs, ($secs / $want))
    return 0
}

function Run-FfmpegStitch($jj, $out) {
    if (-not $Ffmpeg -or -not (Test-Path $Ffmpeg)) { throw "ffmpeg not found on $env:COMPUTERNAME" }
    $fd = if ("$($jj.frames_dir)") { "$($jj.frames_dir)" } else { Join-Path $Work 'in\frames' }
    $s = [int]$jj.frames[0]; $e = [int]$jj.frames[1]; $want = $e - $s + 1
    $miss = @($s..$e | Where-Object { -not (Test-Path -LiteralPath (Join-Path $fd ('frame_{0:D4}.png' -f $_))) })
    if ($miss.Count) { throw "$($miss.Count) of $want frames are missing in $fd (first: $($miss[0]))" }
    $fps = [int]$jj.params.fps; if ($fps -lt 1) { $fps = 24 }
    $vd = $out                                   # the join part is called 'video': lands in <job>ideo\<name>.mp4
    $name = (("$($jj.title)" -replace '[^A-Za-z0-9 _-]', '').Trim() -replace '\s+', '_'); if (-not $name) { $name = "$($jj.job)" }
    $mp4 = Join-Path $vd "$name.mp4"
    $a = @('-hide_banner', '-nostdin', '-y', '-framerate', "$fps", '-start_number', "$s", '-i', "`"$(Join-Path $fd 'frame_%04d.png')`"")
    $aud = @($jj.files | Where-Object { $_.key -eq 'audio' })[0]
    if ($aud) { $ap = Get-JobFile $aud; $a += @('-i', "`"$ap`"") }
    $dur = ($want / $fps).ToString('0.###', [Globalization.CultureInfo]::InvariantCulture)
    $a += @('-frames:v', "$want", '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart')
    if ($aud) { $a += @('-map', '0:v:0', '-map', '1:a:0', '-c:a', 'aac', '-b:a', '192k', '-t', $dur) }
    $a += "`"$mp4`""
    Say "ffmpeg: $want frames at $fps fps$(if ($aud) { ' + ' + $aud.name }) -> $name.mp4"
    $p = Start-Logged $Ffmpeg $a 'ffmpeg' $Work
    while (-not $p.HasExited) {
        Start-Sleep -Seconds 3
        $l = (Get-Content (Join-Path $Work 'ffmpeg-err.txt') -Tail 2 -ErrorAction SilentlyContinue) -join ' '
        $m = [regex]::Matches("$l", 'frame=\s*(\d+)'); $n = if ($m.Count) { [int]$m[$m.Count - 1].Groups[1].Value } else { 0 }
        Prog ([int](100 * $n / $want)) "stitching: frame $n of $want"
    }
    $p.WaitForExit(); Add-ToolLog 'ffmpeg' 40
    if ($p.ExitCode -ne 0) { return $p.ExitCode }
    if (-not (Test-Path $mp4)) { Say 'ffmpeg ended without a video'; return 4 }
    Say "video: $name.mp4 ($([math]::Round((Get-Item $mp4).Length / 1MB, 1)) MB)"
    return 0
}

$t0 = Get-Date
try {
    $jj = Get-Content (Join-Path $Work 'job.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $out = Join-Path $Work 'out'; New-Item -ItemType Directory -Force -Path $out | Out-Null
    Say "$($jj.job) / $($jj.name): runner $($jj.runner) on $env:COMPUTERNAME ($env:NUMBER_OF_PROCESSORS threads)"
    Prog 0 'starting' -Now
    switch ($jj.runner) {
        'test-hello'     { $code = Run-TestHello $jj $out }
        'blender-script' { $code = Run-BlenderScript $jj $out }
        'blender-render' { $code = Run-BlenderRender $jj $out }
        'ffmpeg-stitch'  { $code = Run-FfmpegStitch $jj $out }
        default          {
            # Dec 8 (glia-plugins): a plugin runner comes in the pack as tools\runners\<runner>.ps1 and defines Run-Plugin
            $plug = Join-Path $PSScriptRoot ("runners\" + $jj.runner + '.ps1')
            if (-not ($jj.runner -match '^[a-z0-9][a-z0-9-]{0,40}$') -or -not (Test-Path $plug)) { throw "unknown runner '$($jj.runner)' (this PC has an older Glia-Worker? the pack brings the hub's copy)" }
            . $plug
            $code = Run-Plugin $jj $out
        }
    }
    Say "$($jj.name): exit $code in $([math]::Round(((Get-Date) - $t0).TotalMinutes, 1)) min"
    Prog 100 'sending the result' -Now
    if ($code -ne 0) { Send $false '' ("exit $code on $env:COMPUTERNAME`n" + ((Get-Content $logF -Tail 80) -join "`n")) | Out-Null }
    else {
        $res = Join-Path $Work 'result'; New-Item -ItemType Directory -Force -Path "$res\out" | Out-Null
        if (Get-ChildItem $out -Force -ErrorAction SilentlyContinue) { Copy-Item "$out\*" "$res\out\" -Recurse -Force }
        Copy-Item $logF "$res\job.log" -Force
        $zip = Join-Path $Work 'result.zip'
        Compress-Archive -Path "$res\*" -DestinationPath $zip -Force
        if (-not (Send $true $zip '')) {
            $keep = Join-Path (Split-Path $Work -Parent) 'glia-unsent'; New-Item -ItemType Directory -Force -Path $keep | Out-Null
            Copy-Item $zip (Join-Path $keep "$($jj.name)-$Token.zip") -Force
            Say "could not send the result back: kept in $keep"
        }
    }
} catch {
    Say "stopped: $($_.Exception.Message)"
    Send $false '' ("the Glia worker stopped on $env:COMPUTERNAME`: $($_.Exception.Message)") | Out-Null
} finally {
    Start-Sleep 2
    try { Set-Location $env:TEMP; Remove-Item $Work -Recurse -Force -ErrorAction SilentlyContinue } catch { }
}
