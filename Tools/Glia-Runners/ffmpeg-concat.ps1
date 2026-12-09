# ffmpeg-concat.ps1 - Glia plugin runner (glia-transcode, Dec 8): the JOIN part of recipe video-encode. Glues the encoded
# chunks in order with ffmpeg's concat demuxer and stream copy (no second encode) into out\<title>.<mp4|mkv>.
# job.json: chunks [{name, src}] in order (src = the chunk on the cluster share, or '' = it came in the pack as in\chunks\<name>.mkv),
# params.container / params.codec (checked on the hub), ffmpeg (the PC's ffmpeg).

function Find-TcFfmpeg($jj) {
    foreach ($c in @("$($jj.ffmpeg)", "$Ffmpeg")) { if ($c -and (Test-Path -LiteralPath $c)) { return $c } }
    $g = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($g) { return $g.Source }
    $base = Split-Path (Split-Path $Work -Parent) -Parent
    foreach ($p in @("$base\tools\ffmpeg\bin\ffmpeg.exe", 'C:\ffmpeg\bin\ffmpeg.exe', "$env:ProgramFiles\ffmpeg\bin\ffmpeg.exe")) { if (Test-Path -LiteralPath $p) { return $p } }
    return ''
}

function Run-Plugin($jj, $out) {
    $ff = Find-TcFfmpeg $jj
    if (-not $ff) { throw "ffmpeg not found on $env:COMPUTERNAME (Jobs page: Install ffmpeg)" }
    $list = @()
    foreach ($c in @($jj.chunks)) {
        if (-not $c) { continue }
        $nm = "$($c.name)"
        if ($nm -notmatch '^[A-Za-z0-9_-]{1,60}$') { throw "bad chunk name '$nm'" }
        $p = if ("$($c.src)") { "$($c.src)" } else { Join-Path $Work "in\chunks\$nm.mkv" }
        if (-not (Test-Path -LiteralPath $p)) { throw "chunk $nm is missing ($p)" }
        $list += $p
    }
    if (-not $list.Count) { throw 'no chunks to join' }
    $txt = Join-Path $Work 'chunks.txt'
    $lines = $list | ForEach-Object { "file '" + ($_ -replace "'", "'\''") + "'" }
    [IO.File]::WriteAllLines($txt, [string[]]$lines, (New-Object Text.UTF8Encoding $false))
    $ext = if ("$($jj.params.container)" -eq 'mkv') { 'mkv' } else { 'mp4' }
    $name = (("$($jj.title)" -replace '[^A-Za-z0-9 _-]', '').Trim() -replace '\s+', '_'); if (-not $name) { $name = "$($jj.job)" }
    $dest = Join-Path $out "$name.$ext"
    $a = @('-hide_banner', '-nostdin', '-y', '-f', 'concat', '-safe', '0', '-i', "`"$txt`"", '-map', '0', '-c', 'copy')
    if ($ext -eq 'mp4') {
        $a += @('-movflags', '+faststart')
        if ("$($jj.params.codec)" -eq 'h265') { $a += @('-tag:v', 'hvc1') }
    }
    $a += "`"$dest`""
    Say "joining $($list.Count) chunks (stream copy) -> $name.$ext"
    Say ("ffmpeg " + ($a -join ' '))
    $p = Start-Logged $ff $a 'ffmpeg' $Work
    while (-not $p.HasExited) { Start-Sleep -Seconds 3; Prog 50 "joining $($list.Count) chunks" }
    $p.WaitForExit(); Add-ToolLog 'ffmpeg' 40
    if ($p.ExitCode -ne 0) { Say "ffmpeg exit $($p.ExitCode)"; return $p.ExitCode }
    if (-not (Test-Path -LiteralPath $dest)) { Say 'ffmpeg ended without a file'; return 4 }
    Say ("video: $name.$ext ({0:N1} MB)" -f ((Get-Item -LiteralPath $dest).Length / 1MB))
    return 0
}
