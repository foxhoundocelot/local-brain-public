# mesh-lod.ps1 - Glia plugin runner (glia-transcode, Dec 8): lighter copies (LODs) of ONE model with Blender headless (recipe mesh-lod).
# The model comes in the pack (in\, an .obj may bring its .mtl). Runs tools\runners\mesh-lod.py with the ratios from the recipe's
# fixed list. job.json: params.ratios, blender (the PC's Blender, picked by the hub). Output: <name>_LOD0.glb, <name>_LOD1_50.glb ..., lods.json.

function Find-TcBlender($jj) {
    foreach ($c in @("$($jj.blender)", "$Blender")) { if ($c -and (Test-Path -LiteralPath $c)) { return $c } }
    $g = Get-Command blender.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($g) { return $g.Source }
    foreach ($r in @("$env:ProgramFiles\Blender Foundation", 'D:\LocalAI-Blender', "$env:SystemDrive\LocalAI-Blender")) {
        if (Test-Path $r) { $b = @(Get-ChildItem $r -Recurse -Depth 2 -Filter blender.exe -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\work\\' } | Select-Object -First 1); if ($b.Count) { return $b[0].FullName } }
    }
    return ''
}

function Run-Plugin($jj, $out) {
    $bl = Find-TcBlender $jj
    if (-not $bl) { throw "Blender not found on $env:COMPUTERNAME" }
    $in = Join-Path $Work 'in'
    $model = @(Get-ChildItem -LiteralPath $in -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match '^\.(glb|fbx|obj)$' } | Select-Object -First 1)
    if (-not $model.Count) { throw 'no .glb / .fbx / .obj came with this part' }
    $ratios = "$($jj.params.ratios)"
    if ($ratios -notmatch '^0\.\d{1,3}(,0\.\d{1,3}){0,5}$') { throw "bad LOD sizes '$ratios'" }
    $py = Join-Path $Work 'tools\runners\mesh-lod.py'
    if (-not (Test-Path -LiteralPath $py)) { throw 'mesh-lod.py is not in the pack' }
    $a = @('-b', '--factory-startup')
    if ($Threads -gt 0) { $a += @('-t', "$Threads") }
    $a += @('--python-exit-code', '2', '--python', "`"$py`"", '--', "`"$($model[0].FullName)`"", "`"$out`"", $ratios)
    Say "Blender ($bl): LODs $ratios of $($model[0].Name)"
    $p = Start-Logged $bl $a 'blender' $in
    $t0 = Get-Date
    while (-not $p.HasExited) {
        Start-Sleep -Seconds 3
        $n = @(Get-ChildItem -LiteralPath $out -Filter '*.glb' -ErrorAction SilentlyContinue).Count
        $want = $ratios.Split(',').Count + 1
        Prog ([int](100 * $n / $want)) ("LOD $n of $want ({0:N1} min)" -f ((Get-Date) - $t0).TotalMinutes)
    }
    $p.WaitForExit()
    $bt = Join-Path $Work 'blender.txt'
    if (Test-Path $bt) { Select-String -Path $bt -Pattern '^LOD' -ErrorAction SilentlyContinue | ForEach-Object { Say $_.Line } }
    Add-ToolLog 'blender' 60
    if ($p.ExitCode -ne 0) { Say "Blender exit $($p.ExitCode)"; return $p.ExitCode }
    if (-not (Test-Path -LiteralPath (Join-Path $out 'lods.json'))) { Say 'Blender ended without lods.json'; return 4 }
    Say "LODs: $(@(Get-ChildItem -LiteralPath $out -Filter '*.glb').Count) files"
    return 0
}
