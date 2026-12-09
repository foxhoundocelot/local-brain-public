# Build-Chain.ps1 - the Blender build of ONE asset (cleanup, game mesh, voxels, smooth textured mesh, rigs).
# Moved out of Run-Queue.ps1 phase 3 (Nov 16, BLOCK G chat) so the SAME steps run on the Dell and on the other PCs
# (Local-Brain hands whole builds to Neurons that have Blender: parts\89n_blendhelp.py). Change the build steps HERE.
#
# Dot-source it, then call:  Build-Chain $j $st $isChar $dest   -> $true when the build worked
#   $j     : Name, Height, Vpm, Creature, Dir (the job's state folder: raw.glb, cut.png, back/left/right.png; clean.glb goes here)
#   $st    : Id, Voxels, Textured, Faces          $dest : the asset folder the files go to
# Needs from the caller: Blend($script, $args) (runs one Blender script, $true on success) and Say($text, $colour).
# Nov 18: does this .glb carry its own texture? (Pixal3D / TRELLIS.2 models do, a Hunyuan shape does not.) Reads the
# .glb's JSON header only, so it costs nothing. Such a model keeps its texture (h3d_pbr.py) instead of being repainted.
function Test-GlbTextured([string]$path) {
    try {
        $fs = [IO.File]::OpenRead($path)
        try {
            $h = New-Object byte[] 20
            if ($fs.Read($h, 0, 20) -lt 20 -or [Text.Encoding]::ASCII.GetString($h, 0, 4) -ne 'glTF') { return $false }
            $n = [BitConverter]::ToInt32($h, 12)
            if ($n -le 0 -or $n -gt 64MB) { return $false }
            $b = New-Object byte[] $n; [void]$fs.Read($b, 0, $n)
            $json = [Text.Encoding]::UTF8.GetString($b)
            return ($json -match '"images"\s*:\s*\[\s*\{') -and ($json -match '"baseColorTexture"')
        } finally { $fs.Close() }
    } catch { return $false }
}
# Nov 22 (audit K3): a rebuild never cleared the asset folder, so outputs a new build does not write stayed behind: after a
# TripoSG rebuild of a Pixal3D asset Unity kept loading the OLD <name>_game.fbx + _game_albedo.png, and Pixal3D normal/mask
# maps sat next to meshes with other UVs. Before every build the previous build's model files move to old\<time>-before-build\.
# The SAME pattern is in parts\89n_blendhelp.py (bh_sweep_old) for builds that come back from helper PCs - keep them equal.
function Move-OldBuildOutputs([string]$name, [string]$dest) {
    if (-not (Test-Path $dest)) { return 0 }
    $re = '^' + [regex]::Escape($name) + '_(game|textured|organic|rigged|organic_rigged|voxels_\d+)(\.glb|\.fbx|\.vox|_(albedo|normal|mask|orm)\.png)$|^Image(_\d+)?\.png$'
    $old = Get-ChildItem -LiteralPath $dest -File | Where-Object { $_.Name -match $re }
    if (-not $old) { return 0 }
    $to = Join-Path $dest ("old\" + (Get-Date -Format 'yyyyMMdd-HHmmss') + "-before-build")
    New-Item -ItemType Directory -Force -Path $to | Out-Null
    foreach ($f in $old) { Move-Item -LiteralPath $f.FullName -Destination $to -Force }
    return @($old).Count
}
function Build-Chain($j, $st, $isChar, $dest) {
    $faces = "$($st.Faces)"
    $n = Move-OldBuildOutputs $j.Name $dest
    if ($n) { Say "  moved $n files of the previous build to old\ (a rebuild must not leave stale models or maps behind)" DarkGray }
    if (Test-GlbTextured "$($j.Dir)\raw.glb") { return (Build-Chain-Textured $j $st $isChar $dest) }
    Say "$($j.Name): cleanup + game mesh$(if ($st.Voxels) { " + voxels ($($j.Vpm)/m)" })$(if ($st.Textured -or $isChar) { ' + smooth textured mesh' }) ($($j.Height) m, style $($st.Id))" Cyan
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    $clean = "$($j.Dir)\clean.glb"; $cut = "$($j.Dir)\cut.png"
    $ok = (Blend 'h3d_clean.py' @("$($j.Dir)\raw.glb", $clean, "$($j.Height)")) -and (Test-Path $clean)
    $game = "$dest\$($j.Name)_game.glb"; $vox = "$dest\$($j.Name)_voxels_$($j.Vpm).glb"
    if ($ok) { $ok = (Blend 'h3d_gamemesh.py' @($clean, $cut, $game, "$([math]::Min(30000, [int]$st.Faces))")) -and (Test-Path $game) }
    if ($ok -and $st.Voxels) { $ok = (Blend 'h3d_voxelize.py' @($clean, $vox, "$($j.Vpm)", $cut)) -and (Test-Path $vox) }
    # styles with "textured" on: props also get the smooth mesh with a real texture (<name>_textured.glb). Characters always get theirs below.
    if ($ok -and $j.Creature) {
        # a creature: textured from all the pictures there are (front + back/left/right views), no humanoid skeleton
        if ((Blend 'h3d_texmesh.py' @($clean, $cut, "$dest\$($j.Name)_textured.glb", $faces, 'creature')) -and (Test-Path "$dest\$($j.Name)_textured.glb")) { Say "  creature textured ($faces triangles): $($j.Name)_textured.glb / .fbx" Green
            # a creature skeleton WITH limbs (legs, arms, antennae, fins, tail, or a jaw for a limbless object) and three clips:
            # Idle (bounce + limbs sway), Walk (legs step, arms swing), Happy (hop). Falls back to the spine-only rig if it fails.
            if (Blend 'h3d_rig_limbs.py' @("$dest\$($j.Name)_textured.glb", "$dest\$($j.Name)_rigged", "$($j.Height)")) { Say "  creature rig with limbs + Idle/Walk/Happy: $($j.Name)_rigged.glb / .fbx" Green }
            elseif (Blend 'h3d_rig_creature.py' @("$dest\$($j.Name)_textured.glb", "$dest\$($j.Name)_rigged", "$($j.Height)")) { Say "  no arms (or the limb rig failed): spine-only rig + idle bounce: $($j.Name)_rigged.glb / .fbx" Yellow }
            else { Say "  creature rig failed (the textured mesh is still there)" Yellow }
        }
        else { Say "  textured creature failed (the game mesh is still there)" Yellow }
    }
    elseif ($ok -and $st.Textured -and -not $isChar) {
        if ((Blend 'h3d_texmesh.py' @($clean, $cut, "$dest\$($j.Name)_textured.glb", $faces, 'prop')) -and (Test-Path "$dest\$($j.Name)_textured.glb")) { Say "  smooth textured: $($j.Name)_textured.glb" Green }
        else { Say "  smooth textured version failed (the game mesh is still there)" Yellow }
    }
    # characters also get a humanoid skeleton (Unity Humanoid bone names) -> <name>_rigged.glb / .fbx
    if ($ok -and $isChar) {
        if (Blend 'h3d_rig.py' @($game, "$dest\$($j.Name)_rigged")) { Say "  rigged: $($j.Name)_rigged.glb / .fbx" Green }
        else { Say "  rigging failed (the unrigged game mesh is still there)" Yellow }
        # smooth (non-voxel) version with a real texture: <name>_organic.glb + _organic_rigged.glb / .fbx
        # (uses back.png / left.png / right.png from Queue\State\<name>\ when they exist)
        $org = "$dest\$($j.Name)_organic.glb"
        if ((Blend 'h3d_texmesh.py' @($clean, $cut, $org, $faces)) -and (Test-Path $org)) {
            if (Blend 'h3d_rig.py' @($org, "$dest\$($j.Name)_organic_rigged")) { Say "  smooth textured + rigged: $($j.Name)_organic_rigged.fbx" Green }
            else { Say "  smooth version made, but rigging it failed" Yellow }
        } else { Say "  smooth textured version failed" Yellow }
    }
    return [bool]$ok
}
# A model that came with its own texture (3D engines: parts\89t_shape3d.py). Same files out as the standard chain, so
# everything after the build (review, Unity, sync) works unchanged:
#   <name>_game.glb / .fbx (+ _game_albedo.png)   the model with its texture, thinned to the style's triangle budget
#   <name>_textured.glb / .fbx                    the same model (styles with "textured" on, and every creature)
#   <name>_voxels_<n>.glb / .vox                  voxels coloured from the texture, every side
#   creatures: the limb rig + clips as before; people: the humanoid rig on the textured model (_rigged, _organic_rigged)
function Build-Chain-Textured($j, $st, $isChar, $dest) {
    $faces = "$($st.Faces)"
    Say "$($j.Name): a textured 3D model (Pixal3D / TRELLIS.2) - keeping its own texture$(if ($st.Voxels) { " + voxels ($($j.Vpm)/m)" }) ($($j.Height) m, style $($st.Id))" Cyan
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    $clean = "$($j.Dir)\clean.glb"; $cut = "$($j.Dir)\cut.png"
    $game = "$dest\$($j.Name)_game.glb"; $vox = "$dest\$($j.Name)_voxels_$($j.Vpm).glb"; $tex = "$dest\$($j.Name)_textured.glb"
    $more = @(); if ($j.Creature -or $st.Textured) { $more += $tex }
    if ($isChar) { $more += "$dest\$($j.Name)_organic.glb" }
    # the concept picture is painted onto the front (and back.png onto the back, if the model was made from it), the rest
    # recoloured to match: Pixal3D / TRELLIS.2 blur and fade the colours they invent (Nov 18)
    $pa = @("$($j.Dir)\raw.glb", $clean, $game, "$($j.Height)", $faces, "match=$cut", "project=$cut")
    if (Test-Path "$($j.Dir)\back.png") { $pa += "back=$($j.Dir)\back.png" }
    # matte look (no shine, no metal) when the asset or its style asks for it: the PC game wants flat matte cartoon colour
    if ("$($j.Desc) $($st.Look)" -match '(?i)\b(matte|flat colou?rs?|cartoon|stylized|stylised|toon)\b') { $pa += "matte=1" }
    # Nov 27: props stand up straight on their flat top (h3d_level.py, Unity's Level() method); creatures, people and build
    # parts keep their pose (rigs were tuned on it; a lean-to roof is meant to slope). LB_LEVEL=0 turns it off.
    if (-not $j.Creature -and -not $isChar -and $dest -notmatch '\\BuildPartsMaterial(\\|$)' -and $env:LB_LEVEL -ne '0') { $pa += "level=1" }
    $ok = (Blend 'h3d_pbr.py' ($pa + $more)) -and (Test-Path $game) -and (Test-Path $clean)
    if (-not $ok) { Say "  keeping the texture failed - see the log" Red; return $false }
    if ($st.Voxels) {
        $ok = (Blend 'h3d_voxelize.py' @($clean, $vox, "$($j.Vpm)", 'tex', $cut)) -and (Test-Path $vox)
        if (-not $ok) { Say "  voxels failed" Red; return $false }
    }
    if ($j.Creature) {
        if (Blend 'h3d_rig_limbs.py' @($tex, "$dest\$($j.Name)_rigged", "$($j.Height)")) { Say "  creature rig with limbs + Idle/Walk/Happy: $($j.Name)_rigged.glb / .fbx" Green }
        elseif (Blend 'h3d_rig_creature.py' @($tex, "$dest\$($j.Name)_rigged", "$($j.Height)")) { Say "  no arms (or the limb rig failed): spine-only rig + idle bounce: $($j.Name)_rigged.glb / .fbx" Yellow }
        else { Say "  creature rig failed (the textured model is still there)" Yellow }
    }
    if ($isChar) {
        if (Blend 'h3d_rig.py' @($game, "$dest\$($j.Name)_rigged")) { Say "  rigged: $($j.Name)_rigged.glb / .fbx" Green }
        else { Say "  rigging failed (the unrigged model is still there)" Yellow }
        if (Blend 'h3d_rig.py' @("$dest\$($j.Name)_organic.glb", "$dest\$($j.Name)_organic_rigged")) { Say "  smooth textured + rigged: $($j.Name)_organic_rigged.fbx" Green }
        else { Say "  rigging the smooth version failed" Yellow }
    }
    return $true
}
