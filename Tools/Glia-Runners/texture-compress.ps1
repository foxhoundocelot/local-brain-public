# texture-compress.ps1 - Glia plugin runner (glia-transcode, Dec 8): PNG / JPG textures -> KTX2, BC7 DDS or WebP (recipe texture-compress).
# The part's pictures come in the pack (in\). The runner looks for the tools on THIS PC and uses the first it finds:
#   KTX2: toktx (KTX-Software) or basisu     BC7 DDS: texconv (DirectXTex) or compressonatorcli     WebP: cwebp or ffmpeg (libwebp)
# A format with no tool here is skipped with a plain message; when the one format asked for has no tool the part fails with that
# message, so Glia tries another PC. report.txt says which tool made each file. Values come from fixed lists only.

function Find-TcTool([string[]]$names, [string[]]$paths) {
    foreach ($n in $names) { $c = Get-Command $n -ErrorAction SilentlyContinue | Select-Object -First 1; if ($c) { return $c.Source } }
    foreach ($p in $paths) {
        if (-not $p) { continue }
        $hit = @(Get-ChildItem -Path $p -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($hit.Count) { return $hit[0].FullName }
    }
    return ''
}

function Get-TcTextureTools($jj) {
    $base = Split-Path (Split-Path $Work -Parent) -Parent
    $pf = $env:ProgramFiles
    $t = [ordered]@{
        toktx = Find-TcTool @('toktx.exe') @("$base\tools\ktx\bin\toktx.exe", "$pf\KTX-Software\bin\toktx.exe")
        basisu = Find-TcTool @('basisu.exe') @("$base\tools\basisu\basisu.exe", "$base\tools\basisu\bin\basisu.exe")
        texconv = Find-TcTool @('texconv.exe') @("$base\tools\texconv\texconv.exe", "$base\tools\directxtex\texconv.exe")
        compressonator = Find-TcTool @('compressonatorcli.exe') @("$base\tools\compressonator\compressonatorcli.exe", "$pf\Compressonator*\bin\CLI\compressonatorcli.exe", "$pf\Compressonator*\compressonatorcli.exe")
        cwebp = Find-TcTool @('cwebp.exe') @("$base\tools\libwebp\bin\cwebp.exe", "$base\tools\cwebp\cwebp.exe")
        ffmpeg = ''
    }
    $ff = ''
    foreach ($c in @("$($jj.ffmpeg)", "$Ffmpeg")) { if ($c -and (Test-Path -LiteralPath $c)) { $ff = $c; break } }
    if (-not $ff) { $ff = Find-TcTool @('ffmpeg.exe') @("$base\tools\ffmpeg\bin\ffmpeg.exe", 'C:\ffmpeg\bin\ffmpeg.exe', "$pf\ffmpeg\bin\ffmpeg.exe") }
    if ($ff) { try { if ((& $ff -hide_banner -encoders 2>$null | Out-String) -match 'libwebp') { $t.ffmpeg = $ff } } catch { } }
    return $t
}

function Invoke-TcTool($exe, [string[]]$a, $tag) {
    $p = Start-Logged $exe $a $tag $Work
    $p.WaitForExit()
    Add-ToolLog $tag 12
    return $p.ExitCode
}

function Convert-TcOne($fmt, $tools, $src, $dir, $base, $jj) {
    # -> @(file made or '', tool name or '', why) ; never throws
    $q = "$($jj.params.quality)"; $mips = "$($jj.params.mips)" -ne 'no'; $data = "$($jj.params.color)" -eq 'data'
    $tag = "t$([guid]::NewGuid().ToString('N').Substring(0, 6))"
    if ($fmt -eq 'ktx2') {
        $dest = Join-Path $dir "$base.ktx2"
        if ($tools.toktx) {
            $a = @('--t2')
            if ($q -eq 'small') { $a += @('--encode', 'etc1s', '--clevel', '2', '--qlevel', '128') }
            elseif ($q -eq 'best') { $a += @('--encode', 'uastc', '--uastc_quality', '3', '--zcmp', '19') }
            else { $a += @('--encode', 'uastc', '--uastc_quality', '2', '--zcmp', '18') }
            if ($mips) { $a += '--genmipmap' }
            $a += @('--assign_oetf', $(if ($data) { 'linear' } else { 'srgb' }), "`"$dest`"", "`"$src`"")
            $rc = Invoke-TcTool $tools.toktx $a $tag
            if ($rc -eq 0 -and (Test-Path -LiteralPath $dest)) { return @($dest, 'toktx', '') }
            if (-not $tools.basisu) { return @('', 'toktx', "toktx exit $rc") }
        }
        if ($tools.basisu) {
            $a = @('-ktx2')
            if ($q -eq 'best') { $a += @('-uastc', '-uastc_level', '3') } elseif ($q -eq 'balanced') { $a += @('-uastc', '-uastc_level', '2') } else { $a += @('-q', '128') }
            if ($mips) { $a += '-mipmap' }
            if ($data) { $a += '-linear' }
            # its own temp folder: basisu names the file after the picture, so brick.png and Brick.JPG would overwrite each other in $out
            $tmpd = Join-Path $Work "bu-$tag"; New-Item -ItemType Directory -Force -Path $tmpd | Out-Null
            $a += @('-output_path', "`"$tmpd`"", "`"$src`"")
            $rc = Invoke-TcTool $tools.basisu $a $tag
            $made = @(Get-ChildItem -LiteralPath $tmpd -Filter '*.ktx2' -ErrorAction SilentlyContinue | Select-Object -First 1)
            if ($rc -eq 0 -and $made.Count) { Move-Item -LiteralPath $made[0].FullName -Destination $dest -Force; return @($dest, 'basisu', '') }
            return @('', 'basisu', "basisu exit $rc")
        }
        return @('', '', 'no KTX2 tool on this PC (toktx or basisu)')
    }
    if ($fmt -eq 'bc7') {
        $dest = Join-Path $dir "$base.dds"
        if ($tools.texconv) {
            $tmpd = Join-Path $Work "tx-$tag"; New-Item -ItemType Directory -Force -Path $tmpd | Out-Null
            $a = @('-nologo', '-y', '-f', $(if ($data) { 'BC7_UNORM' } else { 'BC7_UNORM_SRGB' }), '-m', $(if ($mips) { '0' } else { '1' }))
            if ($q -eq 'small') { $a += @('-bc', 'q') } elseif ($q -eq 'best') { $a += @('-bc', 'x') }
            $a += @('-o', "`"$tmpd`"", "`"$src`"")
            $rc = Invoke-TcTool $tools.texconv $a $tag
            $made = @(Get-ChildItem -LiteralPath $tmpd -Filter '*.dds' -ErrorAction SilentlyContinue | Select-Object -First 1)
            if ($rc -eq 0 -and $made.Count) { Move-Item -LiteralPath $made[0].FullName -Destination $dest -Force; return @($dest, 'texconv', '') }
            if (-not $tools.compressonator) { return @('', 'texconv', "texconv exit $rc") }
        }
        if ($tools.compressonator) {
            $qv = @{ small = '0.05'; balanced = '0.2'; best = '0.6' }[$q]; if (-not $qv) { $qv = '0.2' }
            $a = @('-fd', 'BC7', '-Quality', $qv)
            if ($mips) { $a += @('-miplevels', '12') }
            $a += @("`"$src`"", "`"$dest`"")
            $rc = Invoke-TcTool $tools.compressonator $a $tag
            if ($rc -eq 0 -and (Test-Path -LiteralPath $dest)) { return @($dest, 'compressonatorcli', '') }
            return @('', 'compressonatorcli', "compressonatorcli exit $rc")
        }
        return @('', '', 'no BC7 tool on this PC (texconv or compressonatorcli)')
    }
    # webp
    $dest = Join-Path $dir "$base.webp"
    $wq = @{ small = '70'; balanced = '85'; best = '95' }[$q]; if (-not $wq) { $wq = '85' }
    if ($tools.cwebp) {
        $a = @('-quiet')
        if ($data) { $a += '-lossless' } else { $a += @('-q', $wq) }
        if ($q -eq 'best') { $a += @('-m', '6') }
        $a += @("`"$src`"", '-o', "`"$dest`"")
        $rc = Invoke-TcTool $tools.cwebp $a $tag
        if ($rc -eq 0 -and (Test-Path -LiteralPath $dest)) { return @($dest, 'cwebp', '') }
        if (-not $tools.ffmpeg) { return @('', 'cwebp', "cwebp exit $rc") }
    }
    if ($tools.ffmpeg) {
        $a = @('-hide_banner', '-nostdin', '-y', '-i', "`"$src`"", '-frames:v', '1', '-c:v', 'libwebp')
        if ($data) { $a += @('-lossless', '1') } else { $a += @('-lossless', '0', '-quality', $wq) }
        $a += "`"$dest`""
        $rc = Invoke-TcTool $tools.ffmpeg $a $tag
        if ($rc -eq 0 -and (Test-Path -LiteralPath $dest)) { return @($dest, 'ffmpeg', '') }
        return @('', 'ffmpeg', "ffmpeg exit $rc")
    }
    return @('', '', 'no WebP tool on this PC (cwebp, or ffmpeg with libwebp)')
}

function Run-Plugin($jj, $out) {
    $in = Join-Path $Work 'in'
    $pics = @(Get-ChildItem -LiteralPath $in -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match '^\.(png|jpe?g)$' } | Sort-Object Name)
    if (-not $pics.Count) { throw 'no PNG / JPG pictures came with this part' }
    $tools = Get-TcTextureTools $jj
    $have = @($tools.Keys | Where-Object { $tools[$_] })
    Say ("texture tools on ${env:COMPUTERNAME}: " + $(if ($have.Count) { $have -join ', ' } else { 'none' }))
    $want = if ("$($jj.params.format)" -eq 'all') { @('ktx2', 'bc7', 'webp') } else { @("$($jj.params.format)") }
    $want = @($want | Where-Object { $_ -in @('ktx2', 'bc7', 'webp') })
    $can = @{ ktx2 = [bool]($tools.toktx -or $tools.basisu); bc7 = [bool]($tools.texconv -or $tools.compressonator); webp = [bool]($tools.cwebp -or $tools.ffmpeg) }
    $rep = New-Object Collections.Generic.List[string]
    $rep.Add("Texture compress on $env:COMPUTERNAME, $(Get-Date -Format s)")
    $rep.Add("quality $($jj.params.quality), mipmaps $($jj.params.mips), $($jj.params.color) maps; tools here: $(if ($have.Count) { $have -join ', ' } else { 'none' })")
    $skip = @($want | Where-Object { -not $can[$_] })
    foreach ($s in $skip) { $m = "skipped $($s.ToUpper()): " + @{ ktx2 = 'no toktx or basisu on this PC'; bc7 = 'no texconv or compressonatorcli on this PC'; webp = 'no cwebp, and ffmpeg has no libwebp, on this PC' }[$s]; Say $m; $rep.Add($m) }
    $todo = @($want | Where-Object { $can[$_] })
    if (-not $todo.Count) {
        Set-Content (Join-Path $out 'report.txt') ($rep -join "`r`n") -Encoding UTF8
        Say "nothing to do here: this PC has no tool for $($want -join ' / ')"
        return 5
    }
    $bad = 0; $made = 0; $k = 0; $total = $pics.Count * $todo.Count
    $used = @{}
    foreach ($pic in $pics) {
        $base = ($pic.BaseName -replace '[^A-Za-z0-9_.-]', '_')
        if ($used.ContainsKey($base.ToLower())) { $base = $base + '_' + $pic.Extension.TrimStart('.') }
        $used[$base.ToLower()] = 1
        foreach ($fmt in $todo) {
            Prog ([int](100 * $k / $total)) "$($pic.Name) -> $fmt ($($k + 1) of $total)"
            $r = Convert-TcOne $fmt $tools $pic.FullName $out $base $jj
            $k++
            if ($r[0]) { $made++; $kb = '{0:N0} KB -> {1:N0} KB' -f ($pic.Length / 1KB), ((Get-Item -LiteralPath $r[0]).Length / 1KB); $line = "OK   $($pic.Name) -> $(Split-Path $r[0] -Leaf) ($($r[1]), $kb)" }
            else { $bad++; $line = "FAIL $($pic.Name) -> ${fmt}: $($r[2])" }
            Say $line; $rep.Add($line)
        }
    }
    $rep.Add("made $made file(s), $bad failed")
    Set-Content (Join-Path $out 'report.txt') ($rep -join "`r`n") -Encoding UTF8
    if ($bad) { return 6 }
    return 0
}
