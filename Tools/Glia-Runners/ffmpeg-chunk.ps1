# ffmpeg-chunk.ps1 - Glia plugin runner (glia-transcode, Dec 8): encodes ONE time chunk of a video (recipe video-encode).
# Runs inside Tools\Glia-Worker.ps1 (Say, Prog, Start-Logged, Add-ToolLog, Get-JobFile, $Work, $Ffmpeg are there).
# job.json: params (codec, crf, preset, height, audio: checked on the hub), chunk {index, count, duration_ms}, ffmpeg (the PC's
# ffmpeg from the capability check), files [video]. Writes out\chunk.mkv; the join part (ffmpeg-concat) glues the chunks.
# Never takes a command line from the job: every value below is picked from a fixed list or is a number.

function Find-TcFfmpeg($jj) {
    foreach ($c in @("$($jj.ffmpeg)", "$Ffmpeg")) { if ($c -and (Test-Path -LiteralPath $c)) { return $c } }
    $g = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($g) { return $g.Source }
    $base = Split-Path (Split-Path $Work -Parent) -Parent
    foreach ($p in @("$base\tools\ffmpeg\bin\ffmpeg.exe", 'C:\ffmpeg\bin\ffmpeg.exe', "$env:ProgramFiles\ffmpeg\bin\ffmpeg.exe")) { if (Test-Path -LiteralPath $p) { return $p } }
    return ''
}

function Get-TcDuration($ff, $src) {
    # seconds (double): ffprobe beside ffmpeg first, else the "Duration:" line of ffmpeg -i
    $inv = [Globalization.CultureInfo]::InvariantCulture
    $fp = Join-Path (Split-Path $ff -Parent) 'ffprobe.exe'
    if (Test-Path -LiteralPath $fp) {
        $o = (& $fp -v error -show_entries format=duration -of csv=p=0 "$src" 2>$null | Select-Object -First 1)
        $d = 0.0
        if ([double]::TryParse("$o".Trim(), [Globalization.NumberStyles]::Float, $inv, [ref]$d) -and $d -gt 0) { return $d }
    }
    $txt = (& $ff -hide_banner -nostdin -i "$src" 2>&1 | Out-String)
    if ($txt -match 'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)') {
        return [int]$Matches[1] * 3600 + [int]$Matches[2] * 60 + [double]::Parse($Matches[3], $inv)
    }
    return 0.0
}

function Get-TcVideoArgs($jj, $encoders) {
    $crf = [int]$jj.params.crf
    $pre = "$($jj.params.preset)"; if ($pre -notin @('fast', 'medium', 'slow')) { $pre = 'medium' }
    switch ("$($jj.params.codec)") {
        'h265' { return @('-c:v', 'libx265', '-preset', $pre, '-crf', "$([math]::Min(51, [math]::Max(0, $crf)))", '-pix_fmt', 'yuv420p', '-x265-params', 'log-level=error') }
        'av1' {
            $c = [math]::Min(63, [math]::Max(0, $crf))
            if ($encoders -match 'libsvtav1') {
                $sp = @{ fast = '10'; medium = '8'; slow = '5' }[$pre]
                return @('-c:v', 'libsvtav1', '-preset', $sp, '-crf', "$c", '-pix_fmt', 'yuv420p')
            }
            if ($encoders -match 'libaom-av1') {
                $cu = @{ fast = '8'; medium = '6'; slow = '4' }[$pre]
                return @('-c:v', 'libaom-av1', '-cpu-used', $cu, '-row-mt', '1', '-crf', "$c", '-b:v', '0', '-pix_fmt', 'yuv420p')
            }
            throw "this PC's ffmpeg has no AV1 encoder (libsvtav1 / libaom-av1): pick H.264 or H.265, or install the full ffmpeg"
        }
        default { return @('-c:v', 'libx264', '-preset', $pre, '-crf', "$([math]::Min(51, [math]::Max(0, $crf)))", '-pix_fmt', 'yuv420p') }
    }
}

function Run-Plugin($jj, $out) {
    $ff = Find-TcFfmpeg $jj
    if (-not $ff) { throw "ffmpeg not found on $env:COMPUTERNAME (Jobs page: Install ffmpeg)" }
    Clear-OldCache
    $f = @($jj.files | Where-Object { $_.key -eq 'video' })[0]
    if (-not $f) { throw 'the job has no video' }
    $src = Get-JobFile $f
    $inv = [Globalization.CultureInfo]::InvariantCulture
    $n = [math]::Max(1, [int]$jj.chunk.count); $i = [math]::Max(0, [int]$jj.chunk.index)
    if ($i -ge $n) { throw "chunk $($i + 1) of $n does not exist" }
    $dur = [double]$jj.chunk.duration_ms / 1000.0
    if ($dur -le 0) { $dur = Get-TcDuration $ff $src; Say ("measured the video here: {0:N2} s" -f $dur) }
    if ($dur -le 0) { throw 'could not read the length of the video (is it a video file?)' }
    $start = $dur * $i / $n; $len = $dur / $n; $last = ($i -eq $n - 1)
    $encoders = (& $ff -hide_banner -encoders 2>$null | Out-String)
    $chunk = Join-Path $out 'chunk.mkv'
    $a = @('-hide_banner', '-nostdin', '-y', '-ss', $start.ToString('0.000', $inv), '-i', "`"$src`"")
    if (-not $last) { $a += @('-t', $len.ToString('0.000', $inv)) }
    $a += @('-map', '0:v:0')
    if ("$($jj.params.audio)" -eq 'none') { $a += '-an' } else { $a += @('-map', '0:a:0?', '-c:a', 'aac', '-b:a', '160k') }
    $a += @('-sn', '-dn')
    $a += Get-TcVideoArgs $jj $encoders
    $h = "$($jj.params.height)"
    if ($h -match '^\d{3,4}$') { $a += @('-vf', "scale=-2:min($h\,ih)") }
    $a += @('-max_muxing_queue_size', '1024', "`"$chunk`"")
    Say ("chunk {0} of {1}: {2:N2} s to {3} ({4}, crf {5}, {6}) on $env:COMPUTERNAME" -f ($i + 1), $n, $start, $(if ($last) { 'the end' } else { ($start + $len).ToString('0.00', $inv) + ' s' }), $jj.params.codec, $jj.params.crf, $jj.params.preset)
    Say ("ffmpeg " + ($a -join ' '))
    $p = Start-Logged $ff $a 'ffmpeg' $Work
    $want = if ($last) { $dur - $start } else { $len }
    while (-not $p.HasExited) {
        Start-Sleep -Seconds 3
        $l = (Get-Content (Join-Path $Work 'ffmpeg-err.txt') -Tail 3 -ErrorAction SilentlyContinue) -join ' '
        $m = [regex]::Matches("$l", 'time=(\d+):(\d+):(\d+(?:\.\d+)?)')
        $t = if ($m.Count) { $g = $m[$m.Count - 1].Groups; [int]$g[1].Value * 3600 + [int]$g[2].Value * 60 + [double]::Parse($g[3].Value, $inv) } else { 0 }
        Prog ([int][math]::Min(99, 100 * $t / [math]::Max(0.1, $want))) ("encoding chunk {0} of {1}: {2:N0} of {3:N0} s" -f ($i + 1), $n, $t, $want)
    }
    $p.WaitForExit(); Add-ToolLog 'ffmpeg' 40
    if ($p.ExitCode -ne 0) { Say "ffmpeg exit $($p.ExitCode)"; return $p.ExitCode }
    if (-not (Test-Path -LiteralPath $chunk) -or (Get-Item -LiteralPath $chunk).Length -lt 100) { Say 'ffmpeg ended without a chunk'; return 4 }
    Say ("chunk {0}: {1:N1} MB" -f ($i + 1), ((Get-Item -LiteralPath $chunk).Length / 1MB))
    return 0
}
