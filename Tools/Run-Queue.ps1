# Run-Queue.ps1 - the asset queue: turns lines in C:\LocalAI\Queue\Jobs.txt into finished assets.
#
#   picture (Qwen) -> cut-out -> 3D shape (Hunyuan) -> cleanup -> game mesh + voxels -> Assets\<Set>\<name>\
#
# Two ways to run it:
#   Start-Queue.bat      - one pass through Jobs.txt, then stops.
#   -Watch (auto-start)  - runs in the background from login: every minute it picks up new job files dropped in
#                          Queue\Inbox\ (by Claude, Gemini or you) and any unfinished lines in Jobs.txt.
#                          Create Queue\PAUSED (Pause-Queue.bat) to make it wait; delete it to carry on.
# Crash-proof: every finished step leaves a marker in Queue\State\<name>\, so after a crash/reboot it carries on
# from the step that was interrupted.
# All pictures are made first, then the P40's memory is cleared, then all the 3D shapes - so the two big models
# are never on the card at the same time (that crashed the driver once).
param([switch]$Resume, [switch]$Watch)
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # E1: no fixed C:\LocalAI

$root   = $Root
$q      = "$root\Queue"
$jobsF  = "$q\Jobs.txt"
$stateD = "$q\State"
$logF   = "$q\Queue-Log.txt"
$tools  = "$root\Tools"
# the Python for small helper scripts (faces_crop, queue_timeouts): LOCALAI_PY (a python.exe), else the py launcher, else
# Python 3.11 in Program Files, else python on PATH. (Dec 8: was hard-coded to C:\Program Files\Python311 in one place.)
# Each one is really started once, here: on a PC without Python, "python" on PATH is the Windows Store stub, which only
# prints a hint and fails. None works = $script:Py stays $null: the faces crop and the limit tuner are skipped, with a log line.
$script:Py = $null; $script:PyPre = @()
$pyCands = @(); if ($env:LOCALAI_PY -and (Test-Path -LiteralPath $env:LOCALAI_PY -PathType Leaf)) { $pyCands += $env:LOCALAI_PY }
$pyCands += 'py|-3', 'C:\Program Files\Python311\python.exe', 'python'
foreach ($pyC in $pyCands) {
    $pyP = @($pyC -split '\|'); $pyE = $pyP[0]; $pyA = @($pyP | Select-Object -Skip 1)
    if ($pyE -match '[\\/:]' -and -not (Test-Path -LiteralPath $pyE -PathType Leaf)) { continue }
    $global:LASTEXITCODE = 1
    try { & $pyE @pyA -c 'import sys' 2>$null | Out-Null } catch { continue }
    if ($LASTEXITCODE -eq 0) { $script:Py = $pyE; $script:PyPre = $pyA; break }
}
$cOut   = "$root\ComfyUI\output"
$api    = 'http://127.0.0.1:8188'
$inbox  = "$q\Inbox"
if ($env:LOCALAI_QUEUE_TEST) {
    # Dec 3 (voxel pipeline 1b): a test pass beside the live watcher - the real Queue\State, Assets and cards, but its own job list
    # (LOCALAI_QUEUE_JOBS), its own log and inbox, and the scripts next to this file (a worktree), so the live queue never sees it
    if ($env:LOCALAI_QUEUE_JOBS) { $jobsF = $env:LOCALAI_QUEUE_JOBS }
    $logF = "$q\Queue-Log-test.txt"; $tools = $PSScriptRoot; $inbox = Join-Path $env:TEMP 'LocalAI-queue-test-inbox'
}
New-Item -ItemType Directory -Force -Path $q, $stateD, $inbox, "$inbox\done" | Out-Null
$Host.UI.RawUI.WindowTitle = if ($Watch) { 'Asset Queue (watching)' } else { 'Asset Queue' }

function Say($m, $c = 'Gray') { $l = "$(Get-Date -Format 'MM-dd HH:mm:ss')  $m"; Write-Host $l -ForegroundColor $c; Add-Content $logF $l }

# only one queue at a time
$mxName = if ($env:LOCALAI_QUEUE_TEST) { 'Global\LocalAI-AssetQueue-test' } else { 'Global\LocalAI-AssetQueue' }   # tests run a pass beside the live watcher
$mutex = New-Object System.Threading.Mutex($false, $mxName)
if (-not $mutex.WaitOne(0)) { Say "Another queue window is already running - closing this one." Yellow; Start-Sleep 5; exit }

# ---------- read the job list ----------
# Jobs.txt:  set = Cyberpunk            (folder name under C:\LocalAI\Assets, can change between lines)
#            name | height in metres | description | view (front/side, optional) | voxels per metre (optional, 32) | style (optional) | concept art (optional)
#            concept art = full path of a picture to start from (a sprite, a card, a sketch) instead of a text-only picture.
#            A description with the word "creature" or "buddy" gets back/side views and a textured mesh (no humanoid rig).
#            style = an id from Queue\styles.json (cyberpunk, voxel, stylized3d, realistic, or one added in Local-Brain)
#            Nov 25 walls branch (new buildings, shape method): <skin> | 1 | description | | | | | | walls | <plan.json> | <style.json>
#            Nov 30: "auto" in a field from the 10th on (or "auto_paint": true in the style file) = Local-Brain paints the faces itself
#            (Tools\wall_paint.py: Gemini, else Qwen-Image-Edit on the P40; one face per pass, front first); field 7 = an extra look picture.
#            plan/style default to Assets\Code\town_src\walls\plan_<skin>.json / style_<skin>.json. Without auto no pictures are drawn here:
#            the guides + prompts go to town_src\walls\<skin>\, the owner paints them in Gemini (kc_w_<skin>_<side>.png in town_src),
#            and each pass builds the faces that have a new painting into town_art\new\ (Tools\relief_run.py walls). CPU only.
function Faces-Box($p, $h) {
    # faces branch: the box size from a 10th field "0.26x0.10x0.32" (w x d x h) or "w=0.26 d=0.10" in the description; w = h and
    # d = w when not given. A back face only when the description asks for one ("back face"); otherwise Unity mirrors the front.
    $desc = $p[2]; $w = 0.0; $d = 0.0
    if ($p.Count -ge 10 -and $p[9] -match '^\s*([\d.]+)\s*x\s*([\d.]+)(\s*x\s*([\d.]+))?\s*$') { $w = [double]$Matches[1]; $d = [double]$Matches[2]; if ($Matches[4]) { $h = [double]$Matches[4] } }
    if (-not $w -and $desc -match '(?i)\bw\s*=\s*([\d.]+)') { $w = [double]$Matches[1] }
    if (-not $d -and $desc -match '(?i)\bd\s*=\s*([\d.]+)') { $d = [double]$Matches[1] }
    $desc = (($desc -replace '(?i)\b[wdh]\s*=\s*[\d.]+', '') -replace '\s{2,}', ' ').Trim(' ', ',', '.', ';')
    if ($w -le 0) { $w = $h }; if ($d -le 0) { $d = $w }
    $faces = @('front', 'side', 'top'); if ($desc -match '(?i)\bback face\b') { $faces += 'back' }
    return [pscustomobject]@{ W = $w; D = $d; H = $h; Desc = $desc; Faces = $faces }
}
function Ratio($a, $b) {
    # "26:32" -> "13:16": a box side ratio for the picture prompt
    $x = [int][math]::Round($a * 100); $y = [int][math]::Round($b * 100); if ($x -le 0 -or $y -le 0) { return '1:1' }
    $g = $x; $r = $y; while ($r) { $t = $g % $r; $g = $r; $r = $t }
    return "$($x / $g):$($y / $g)"
}
# Dec 3 (voxel pipeline 1b, Handoff\WORKORDER-voxel-phase1b-opus-dec3.md): options from the 10th field on, as key=value, e.g.
#   prop_vc_hearse_v2 | 4.4 | a black 1980s hearse ... | | | | | | voxel | kind=vehicle | yaw=270
# A field with no "=" is not an option (the walls branch keeps its plan / style paths in fields 10 and 11).
#   kind = person | prop | vehicle | statue | monument | building | sign | tree | animal. Any kind but person is never a character:
#          no A-pose wording, picture check as a prop, no side views, no rig, no _organic model. statue / monument: "pedestal,
#          display stand" leave that job's negative prompt (and "no pedestal, no display stand" its picture prompt).
#   yaw  = 0 | 90 | 180 | 270 - how vox_finish turns the cubes (voxel branch). Vehicles without yaw: the longer side goes along z.
$jobKinds = @('person', 'prop', 'vehicle', 'statue', 'monument', 'building', 'sign', 'tree', 'animal')
function Read-JobOpts($p) {
    $o = [ordered]@{ Kind = ''; Yaw = ''; OptNote = '' }
    for ($i = 9; $i -lt $p.Count; $i++) {
        if ($p[$i] -notmatch '^\s*([A-Za-z]+)\s*=\s*(.*?)\s*$') { continue }
        $k = $Matches[1].ToLower(); $v = $Matches[2].ToLower()
        if ($k -eq 'kind') {
            if ($v -notmatch '^[a-z]+$') { $o.OptNote += " kind '$v' ignored;"; continue }
            $o.Kind = $v; if ($v -notin $jobKinds) { $o.OptNote += " kind '$v' is not one vox_finish knows (finished as a prop);" }
        }
        elseif ($k -eq 'yaw') { if ($v -in @('0', '90', '180', '270')) { $o.Yaw = $v } else { $o.OptNote += " yaw '$v' ignored (0, 90, 180 or 270);" } }
        else { $o.OptNote += " option '$k' is not known;" }
    }
    return $o
}
# is this job a character? With kind= given only kind=person is; without it, the description words decide (as before)
function Kind-Char($j, [bool]$byWords) {
    if ($j.Kind) { return ($j.Kind -eq 'person') }
    # Dec 8 (Owner: props were going down the character road): "kid bed", "child seat", "baby crib" are objects. A person word
    # right before an object word describes the object, not a person in the picture (prop_kid_bed got the A-pose prompt).
    # Review fix: any possessive ("kid's backpack", "child's car") names the thing, plus a list of compounds ("kid bed").
    if ($byWords -and ($j.Desc -match '(?i)\b(kid|child|baby|toddler)''s\s+\w+' -or $j.Desc -match '(?i)\b(kids|babies|toddlers)''\s+\w+' -or
        $j.Desc -match '(?i)\b(kid|kids|child|children|baby|toddler)[\s-]+(bed|beds|bunk|crib|cot|chair|seat|stool|desk|table|toy|toys|bike|bicycle|scooter|wagon|car|room|size|sized|stroller|pram|cup|plate|bowl|book|shoe|shoes|swing|slide|pool|tent|blanket|pillow|dresser|wardrobe|shelf|lamp|backpack|bag|lunchbox|bottle|rattle|helmet|jacket|clothes|playpen|playhouse|sandbox|potty|monitor|gate|mobile|kitchen|tricycle|trike)\b') -and
        $j.Desc -notmatch '(?i)\b(character|citizen|person|man|woman|people|npc|clerk|figure)\b') { return $false }
    return $byWords
}
function Read-Jobs {
    if (-not (Test-Path $jobsF)) { return @() }
    $set = 'Misc'; $list = @()
    foreach ($raw in Get-Content $jobsF) {
        $line = $raw.Trim()
        if (-not $line -or $line.StartsWith('#')) { continue }
        if ($line -match '^set\s*=\s*(.+)$') { $set = $Matches[1].Trim(); continue }
        $p = $line -split '\|' | ForEach-Object { $_.Trim() }
        if ($p.Count -lt 3) { continue }
        $name = ($p[0] -replace '[^A-Za-z0-9_-]', '_').ToLower()
        $h = 0.0; if (-not [double]::TryParse($p[1], [ref]$h) -or $h -le 0) { continue }
        $view = if ($p.Count -ge 4 -and $p[3]) { $p[3].ToLower() } else { 'front' }
        $vpm  = if ($p.Count -ge 5 -and $p[4]) { [int]$p[4] } elseif ($p.Count -ge 9 -and $p[8] -match '(?i)^\s*voxel\s*$') { 16 } else { 32 }   # Dec 3: voxel branch 16/m
        $style = if ($p.Count -ge 6 -and $p[5]) { ($p[5] -replace '[^A-Za-z0-9_-]', '').ToLower() } else { '' }
        $ref = if ($p.Count -ge 7 -and $p[6]) { $p[6].Trim('"') } else { '' }
        $hero = ($p.Count -ge 8 -and $p[7] -match '(?i)^\s*hero\s*$')      # 8th field "hero": Gemini only, worth waiting for
        $opts = Read-JobOpts $p                                              # Dec 3: kind= / yaw= from the 10th field on
        # Nov 24 (code chat, Handoff\SPEC-pipeline-branches.md): the 9th field names the branch - card / creature / prop / voxel / faces.
        # Empty = the old guessing, so old job files still work: "card" in the 8th field, creature/buddy in the description, else prop.
        $bf = if ($p.Count -ge 9 -and $p[8]) { $p[8].ToLower() } else { '' }
        if ($bf -in @('card', 'creature', 'prop', 'voxel', 'faces', 'walls')) { $branch = $bf; $why = 'explicit' }
        elseif ($p.Count -ge 8 -and $p[7] -match '(?i)^\s*card\s*$') { $branch = 'card'; $why = 'guessed: card in the 8th field' }
        elseif ($p[2] -match '(?i)\b(creature|buddy|buddie)\b') { $branch = 'creature'; $why = 'guessed: creature/buddy in the description' }
        elseif ($name -match '^rprop_') { $branch = 'prop'; $why = 'guessed: rprop_ name' }
        else { $branch = 'prop'; $why = 'guessed: default' }
        if ($bf -and $why -ne 'explicit') { $why += " - the 9th field '$bf' is not a branch" }
        $base = [ordered]@{ Name = $name; Height = $h; Desc = $p[2]; View = $view; Vpm = $vpm; Set = $set; Style = $style; Ref = $ref; Hero = $hero
                            Creature = ($branch -eq 'creature'); Card = ($branch -eq 'card'); Branch = $branch; Why = $why; Face = ''; FaceOf = ''; Box = $null; Dir = "$stateD\$name" }
        if ($branch -eq 'walls') {
            $wd = "$root\Assets\Code\town_src\walls"
            # Nov 30 (auto-paint): the word "auto" in any field from the 10th on = Local-Brain paints the faces (Tools\wall_paint.py);
            # it is not a path, so "walls | auto" keeps the default plan/style. The 7th field (reference picture) = an extra look picture.
            $wx = @(if ($p.Count -ge 10) { $p[9..($p.Count - 1)] } else { @() })
            $base.Auto = [bool](@($wx | Where-Object { $_ -match '(?i)^\s*auto\s*$' }).Count)
            $wx = @($wx | Where-Object { $_ -notmatch '(?i)^\s*auto\s*$' })
            $base.Plan = if ($wx.Count -ge 1 -and $wx[0]) { $wx[0].Trim('"') } else { "$wd\plan_$name.json" }
            $base.StyleFile = if ($wx.Count -ge 2 -and $wx[1]) { $wx[1].Trim('"') } else { "$wd\style_$name.json" }
        }
        if ($branch -eq 'faces') {
            # faces: one picture-only sub-job per face (State\<name>__front ...), drawn like card art by any picture PC, then cropped together
            $fb = Faces-Box $p $h
            foreach ($fc in $fb.Faces) {
                $sj = [ordered]@{}; foreach ($k in $base.Keys) { $sj[$k] = $base[$k] }
                $sj.Name = "$($name)__$fc"; $sj.Card = $true; $sj.Face = $fc; $sj.FaceOf = $name; $sj.Box = $fb; $sj.Desc = $fb.Desc; $sj.Ref = ''
                $sj.Dir = "$stateD\$($name)__$fc"
                $list += [pscustomobject]$sj
            }
            continue
        }
        if ($branch -ne 'walls') { foreach ($k in 'Kind', 'Yaw') { $base[$k] = $opts[$k] }; if ($opts.OptNote) { $base.Why += ' -' + $opts.OptNote.TrimEnd(';') } }
        $list += [pscustomobject]$base
    }
    return $list
}
# ---------- styles ----------
# Queue\styles.json (edited on Local-Brain's Make page) says, per style: the words added to the picture prompt (look),
# extra things to keep out of the picture (avoid), and which files to build (voxels / textured).
# A job with no style keeps the old behaviour: cyberpunk wording when the set name contains "cyber", plain otherwise.
function Get-Style($j) {
    $id = $j.Style
    if (-not $id) { $id = if ($j.Set -match 'cyber') { 'cyberpunk' } else { '_plain' } }
    $found = $null
    try {
        if (Test-Path "$q\styles.json") {
            $all = Get-Content "$q\styles.json" -Raw -Encoding UTF8 | ConvertFrom-Json
            $found = @($all | Where-Object { $_.id -eq $id }) | Select-Object -First 1
        }
    } catch { Say "  styles.json could not be read ($($_.Exception.Message)) - using the built-in wording" Yellow }
    if ($found) {
        $faces = 50000; if ($found.faces) { $faces = [int]$found.faces }
        return [pscustomobject]@{ Id = $id; Look = [string]$found.look; Avoid = [string]$found.avoid
                                  Voxels = ($found.voxels -ne $false); Textured = ($found.textured -eq $true); Faces = $faces }
    }
    if ($j.Style -and $id -ne 'cyberpunk') { Say "  style '$id' is not in styles.json - using plain wording" Yellow }
    $look = if ($id -eq 'cyberpunk') { 'cyberpunk style, glowing neon accents in magenta and cyan, chunky readable shapes, clean stylized 3D game asset render' }
            else { 'chunky readable shapes, clean stylized 3D game asset render' }
    return [pscustomobject]@{ Id = $id; Look = $look; Avoid = ''; Voxels = $true; Textured = $false; Faces = 50000 }
}
# job files dropped in Inbox\ (same format) get added to the end of Jobs.txt
function Take-Inbox {
    foreach ($f in Get-ChildItem $inbox -Filter *.txt -File -ErrorAction SilentlyContinue) {
        Add-Content $jobsF ("`r`n# --- from $($f.Name), $(Get-Date -Format 'yyyy-MM-dd HH:mm') ---")
        Add-Content $jobsF (Get-Content $f.FullName)
        Move-Item $f.FullName "$inbox\done\$($f.Name)" -Force
        Say "Picked up $($f.Name) from the inbox" Cyan
    }
}
function Pending($list) { @($list | Where-Object { -not (Test-Path "$($_.Dir)\build.done") -and (Fails $_) -lt 2 }) }

# ---------- walls branch (Nov 25, shape method; Handoff\REPLY-fable-walls-branch-first-drop.md) ----------
# One call of Tools\relief_run.py walls per job per pass, in its own venv. It only works when something changed (a new plan or
# style = a new layout; a new painting = a build), so calling it every minute is cheap. Logged only when the job's message changes.
# Never writes over live walls (results in town_art\new\; install is a separate, explicit step). Without "auto" it never touches a
# GPU; with it, a pass that paints blocks here until the painting is done (Gemini a few minutes, the P40 longer), so it never
# overlaps this queue's own 3D phase, and wall_paint.py unloads its model afterwards.
$reliefPy = if ($env:LOCALAI_RELIEF_PY) { $env:LOCALAI_RELIEF_PY } else { 'D:\LocalAI-Tools\venv-relief\Scripts\python.exe' }
function Process-Walls($jobs) {
    foreach ($j in @($jobs)) {
        New-Item -ItemType Directory -Force -Path $j.Dir | Out-Null
        if (-not (Test-Path $reliefPy)) { Say "$($j.Name): walls branch needs $reliefPy (see Tools\relief_run.py)" Red; Add-Fail $j; continue }
        $wa = @('walls', $j.Name, $j.Plan, $j.StyleFile, $j.Dir)
        if ($j.Auto) { $wa += '--auto' }
        if ($j.Ref) { $wa += "--style-pic=$($j.Ref)" }
        $out = & $reliefPy "$tools\relief_run.py" @wa 2>&1 | Out-String
        $res = $null
        foreach ($l in @($out.Trim() -split "`r?`n")[-1..-1]) { try { $res = $l | ConvertFrom-Json } catch { } }
        if (-not $res) { Say "$($j.Name): walls step gave no answer: $($out.Trim() -replace '\s+', ' ' | Select-Object -Last 1)" Red; Add-Fail $j; continue }
        $said = "$($j.Dir)\walls-said.txt"
        $last = if (Test-Path $said) { (Get-Content $said -Raw).Trim() } else { '' }
        if ($res.message -ne $last) {
            $col = switch ($res.state) { 'built' { 'Green' } 'waiting' { 'DarkCyan' } default { 'Yellow' } }
            Say "$($res.message)" $col
            Set-Content $said $res.message
        }
        if ($res.state -eq 'error') { Add-Fail $j; continue }
        if ($res.state -eq 'built') {
            "$($j.Name)  walls branch  built $(Get-Date)`r`n$($res.message)`r`n$($res.next)" | Set-Content "$($j.Dir)\build.done"
        }
    }
}

# ---------- ComfyUI helpers ----------
function Wait-Comfy {
    for ($i = 0; $i -lt 60; $i++) {
        try { Invoke-RestMethod "$api/system_stats" -TimeoutSec 5 | Out-Null; return $true } catch { Start-Sleep 10 }
    }
    return $false
}
function Wait-ComfyIdle($min) {
    # $true once ComfyUI has nothing running and nothing waiting (Local-Brain's jobs included) on two looks in a row,
    # 15 s apart (a job of several pictures leaves a short gap between them); $false after $min minutes
    $t0 = Get-Date; $idle = 0
    while ($true) {
        try { $qq = Invoke-RestMethod "$api/queue" -TimeoutSec 10; if (@((@($qq.queue_running) + @($qq.queue_pending)) | Where-Object { $_ }).Count -eq 0) { $idle++ } else { $idle = 0 } } catch { $idle = 0 }
        if ($idle -ge 2) { return $true }
        if (((Get-Date) - $t0).TotalMinutes -ge $min) { return $false }
        Start-Sleep 15
    }
}
function Free-Comfy { try { Invoke-RestMethod "$api/free" -Method Post -ContentType 'application/json' -Body '{"unload_models":true,"free_memory":true}' -TimeoutSec 60 | Out-Null; Start-Sleep 10 } catch {} }
# Nov 22 (audit S2): $script:ComfyTransient = $true when a job failed because of ComfyUI itself (refused, stopped answering,
# restarted under us), not because of the asset. Callers count those apart (Add-Fail-Or-Retry): before, a ComfyUI restart
# cost the asset a try like a real error did.
$script:ComfyTransient = $false
# Dec 5 (queue hang fix): per-step time limits in minutes, from ~4 weeks of Queue-Log history (p95 x 1.5 or p95 + 5,
# whichever is larger). Before, every ComfyUI step had a flat 2 hours and the POST below had no timeout at all, so a
# wedged ComfyUI froze the whole queue (12:14 on Dec 5).
# Dec 8: three layers, same keys, each over the one before: the built-in limits below; Queue\timeouts.json, which the tuner
# (Tools\queue_timeouts.py) rewrites at every start and once a day, never below the built-in limits - do not edit it; and
# Queue\timeouts.user.json for your own limits, e.g. { "3D shape": 40 } - the tuner never touches it and it has the last word.
# Read at start and after each re-tune. Every limit is kept between 5 and 120 minutes.
$script:StepLimit = @{}
function Load-Limits {
    $lim = @{ 'picture' = 15; 'cut-out' = 15; '3D shape' = 25; 'concept' = 60; 'views' = 45 }
    foreach ($f in "$q\timeouts.json", "$q\timeouts.user.json") {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        $tj = $null
        try { $tj = Get-Content -LiteralPath $f -Raw -ErrorAction Stop | ConvertFrom-Json } catch { Say "  $(Split-Path $f -Leaf) could not be read ($($_.Exception.Message)) - left out" Yellow; continue }
        if ($null -eq $tj) { continue }
        foreach ($tlp in $tj.PSObject.Properties) {
            if (-not $lim.ContainsKey($tlp.Name) -or $null -eq $tlp.Value) { continue }
            try { $tv = [double]$tlp.Value; if (-not [double]::IsNaN($tv)) { $lim[$tlp.Name] = $tv } } catch { }      # one bad value does not stop the others
        }
    }
    $script:StepLimit = $lim
}
Load-Limits
function Step-Limit($what) {
    $v = 120.0
    if ($script:StepLimit.ContainsKey($what)) { try { $v = [double]$script:StepLimit[$what] } catch { $v = 120.0 } }
    if ([double]::IsNaN($v)) { $v = 120.0 }
    return [math]::Max(5.0, [math]::Min(120.0, $v))
}
$script:ComfyTimedOut = $false
# Dec 8: $script:EndPass = $true when ComfyUI is down, or stuck on work that is not ours: Process-Queue stops the pass at
# its next check instead of sending every job left into the same wall. Nothing is counted against the asset for it.
$script:EndPass = $false
function Cancel-Comfy($id) {
    # stop OUR job only (ComfyUI is shared with Local-Brain's own jobs): interrupt only when the job running is ours,
    # and always take ours out of the waiting list
    $run = $false
    try { $qq = Invoke-RestMethod "$api/queue" -TimeoutSec 10; $run = @(@($qq.queue_running) | Where-Object { $_ -and $_[1] -eq $id }).Count -gt 0 } catch { }
    if ($run) { try { Invoke-RestMethod "$api/interrupt" -Method Post -ContentType 'application/json' -Body ('{"prompt_id":"' + $id + '"}') -TimeoutSec 10 | Out-Null } catch { } }
    try { Invoke-RestMethod "$api/queue" -Method Post -ContentType 'application/json' -Body ('{"delete":["' + $id + '"]}') -TimeoutSec 10 | Out-Null } catch { }
}
function Run-Comfy($wf, $what) {
    $script:ComfyTransient = $false; $script:ComfyTimedOut = $false
    if ($script:EndPass) { $script:ComfyTransient = $true; return $false }      # the pass is ending: start nothing new
    $lim = Step-Limit $what
    # Dec 8: the job goes in under our own id (newer ComfyUI uses it; older ones ignore it and answer with their own),
    # so a POST that timed out but was taken anyway can still be taken out again
    $myId = [guid]::NewGuid().ToString()
    $body = '{"prompt":' + $wf + ',"prompt_id":"' + $myId + '"}'
    try { $r = Invoke-RestMethod "$api/prompt" -Method Post -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 30 }
    catch {
        # Dec 8: no answer in 30 s means ComfyUI is wedged and the job never started: ComfyUI's fault (transient), not a
        # timeout of the asset. Told apart by the WebException status, not by the (translated) message text.
        $err = $_; $ex = $err.Exception; $noAnswer = $false
        while ($ex) { if ($ex -is [Net.WebException] -and $ex.Status -eq [Net.WebExceptionStatus]::Timeout) { $noAnswer = $true }; $ex = $ex.InnerException }
        $script:ComfyTransient = $true
        if (-not $noAnswer) { Say "  $what : ComfyUI refused the job: $err" Red; return $false }
        Say "  $what : ComfyUI did not answer in 30 s - checking that it is still up" Yellow
        if (Wait-Comfy) { Cancel-Comfy $myId }                  # it answers again: if it took the job after all, take it out
        else { Say "  ComfyUI is not answering - ending this pass (not counted against the asset)" Red; $script:EndPass = $true }
        return $false
    }
    # the step clock starts when ComfyUI starts the job (time spent waiting behind other jobs is not counted); 2 hours overall cap as before
    # Dec 8: waiting is capped too - 30 minutes behind the same running job (the clock restarts each time ComfyUI moves on to
    # another one) means ComfyUI is stuck on work that is not ours: our job is taken out again and the pass ends, nothing counted
    $id = $r.prompt_id; $t0 = Get-Date; $tAll = $t0; $lost = 0; $pend = $false; $pend0 = $t0; $ahead = ''
    while (((Get-Date) - $t0).TotalMinutes -lt $lim -and ((Get-Date) - $tAll).TotalMinutes -lt 120) {
        Start-Sleep 15
        try { $h = Invoke-RestMethod "$api/history/$id" -TimeoutSec 20 } catch { $lost++; if ($lost -ge 8) { Say "  $what : ComfyUI stopped answering for 2 minutes - giving up on this try" Red; $script:ComfyTransient = $true; return $false }; continue }
        $e = $h.$id
        # ComfyUI restarted under us (the job is in neither its history nor its queue): stop waiting instead of sitting out the 2 hours
        if (-not $e) {
            $inq = $false
            try { $qq = Invoke-RestMethod "$api/queue" -TimeoutSec 10; $inq = ((@($qq.queue_running) + @($qq.queue_pending)) | Where-Object { $_ -and $_[1] -eq $id }).Count -gt 0
                  $pend = (@($qq.queue_pending) | Where-Object { $_ -and $_[1] -eq $id }).Count -gt 0
                  if ($pend) {
                      $t0 = Get-Date
                      $now = (@($qq.queue_running) | Where-Object { $_ } | ForEach-Object { "$($_[1])" }) -join ','
                      if ($now -ne $ahead) { $ahead = $now; $pend0 = Get-Date }
                  } } catch { $inq = $true }
            if ($pend -and ((Get-Date) - $pend0).TotalMinutes -ge 30) { break }
            if ($inq) { $lost = 0 } else { $lost++ }
            if ($lost -ge 3) { Say "  $what : ComfyUI lost the job (it was restarted) - trying again" Yellow; $script:ComfyTransient = $true; return $false }
            continue
        }
        $lost = 0
        if ($e -and $e.status.completed) { Say ("  $what done in {0:N0} min" -f ((Get-Date) - $t0).TotalMinutes) Green; return $true }
        if ($e -and $e.status.status_str -eq 'error') {
            $err = ($e.status.messages | Where-Object { $_[0] -eq 'execution_error' } | ForEach-Object { $_[1].exception_message }) -join ' '
            Say "  $what FAILED: $err" Red; return $false
        }
    }
    Cancel-Comfy $id
    if ($pend) {
        Say ("  $what : waited {0:N0} min and ComfyUI is still busy with other work - our job is taken out again, ending this pass (not counted against the asset)" -f ((Get-Date) - $tAll).TotalMinutes) Yellow
        $script:ComfyTransient = $true; $script:EndPass = $true; return $false
    }
    Say ("  $what timed out after {0:N0} min (limit $lim min of running time) - cancelled in ComfyUI" -f ((Get-Date) - $tAll).TotalMinutes) Red
    $script:ComfyTransient = $true; $script:ComfyTimedOut = $true
    if (-not (Wait-Comfy)) { Say "  ComfyUI is not answering after the timeout - ending this pass" Red; $script:EndPass = $true }
    return $false
}
function Newest($dir, $pattern) { Get-ChildItem $dir -Filter $pattern -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1 }
# Nov 22 (audit N1): the first number in fails.txt; a note or a second line no longer throws (which counted as "not failed")
function Fails($j) { $f = "$($j.Dir)\fails.txt"; if (Test-Path $f) { $m = [regex]::Match((Get-Content $f -Raw), '\d+'); if ($m.Success) { [int]$m.Value } else { 0 } } else { 0 } }
function Add-Fail($j) { Set-Content "$($j.Dir)\fails.txt" ((Fails $j) + 1) }
# Nov 22 (audit S2): after a failed ComfyUI job - a ComfyUI hiccup is not counted, but every 5th one in a row is (so a
# ComfyUI that is down for good cannot keep one job retrying forever). A real failure counts at once, as before.
function Add-Timeout($j, [switch]$Views) {
    # Dec 5: a timed-out step is retried twice; the third timeout in a row drops the asset (skip mark) so the queue moves on.
    # Dec 8: the count starts again after a step that worked (Clear-Retries). The views keep their own count
    # (views.timeouts), and their third timeout does not drop the asset: it is built from the front picture alone.
    $tf = if ($Views) { "$($j.Dir)\views.timeouts" } else { "$($j.Dir)\timeouts.txt" }
    $n = 0; if (Test-Path $tf) { try { $n = [int]((Get-Content $tf -TotalCount 1).Trim()) } catch { $n = 0 } }; $n++
    if ($n -lt 3) { Set-Content $tf $n; Say "  timed out ($n of 3) - will try again" Yellow; return }
    Remove-Item $tf -Force -ErrorAction SilentlyContinue
    if ($Views) { Set-Content "$($j.Dir)\views.failed" 'timed out 3 times'; Say "  views timed out 3 times - building from the front picture alone" Yellow; return }
    Set-Content "$($j.Dir)\fails.txt" 2
    Set-Content "$($j.Dir)\timeout.txt" "$(Get-Date -Format s)  timed out 3 times - skipped"      # only a note: nothing reads it
    Say "  $($j.Name): SKIPPED (timed out 3 times) - delete fails.txt in its State folder to try again" Red
}
# Dec 8: a step that worked ends the "in a row" counts (before, one timeout in week 1 and two more weeks later skipped the asset)
function Clear-Retries($j) { Remove-Item "$($j.Dir)\timeouts.txt", "$($j.Dir)\transient.txt" -Force -ErrorAction SilentlyContinue }
function Add-Fail-Or-Retry($j) {
    if ($script:ComfyTimedOut) { Add-Timeout $j; return }
    if ($script:EndPass) { Say "  not counted as a failed try (ComfyUI is down or busy with other work)" DarkGray; return }
    if (-not $script:ComfyTransient) { Add-Fail $j; return }
    $tf = "$($j.Dir)\transient.txt"; $n = 0; if (Test-Path $tf) { try { $n = [int]((Get-Content $tf -TotalCount 1).Trim()) } catch { $n = 0 } }; $n++
    if ($n -ge 5) { Remove-Item $tf -Force -ErrorAction SilentlyContinue; Say "  ComfyUI failed this job 5 times in a row for its own reasons - counted as one failed try" Yellow; Add-Fail $j }
    else { Set-Content $tf $n; Say "  not counted as a failed try (ComfyUI itself; $n of 5)" DarkGray }
}
# set by the Redo button in Local-Brain: redo.txt = how many redos (changes the seed), note.txt = what was wrong
function RedoN($j) { $f = "$($j.Dir)\redo.txt"; if (Test-Path $f) { try { [int]((Get-Content $f -TotalCount 1).Trim()) } catch { 0 } } else { 0 } }
function Note($j) { $f = "$($j.Dir)\note.txt"; if (Test-Path $f) { ((Get-Content $f -Raw) -replace '\s+', ' ').Trim() } else { '' } }

# asks the control panel (if it is running) to have a vision model look at a picture. $null = panel not reachable.
function Check-Picture($path, $kind, $view) {
    try {
        $body = @{ path = $path; kind = $kind; view = $view } | ConvertTo-Json -Compress
        return Invoke-RestMethod 'http://127.0.0.1:8190/api/check-picture' -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 420
    } catch { return $null }
}

# ---------- pictures on other PCs (Local-Brain + Neuron 1.6) ----------
# Every picture still to draw gets Queue\State\<name>\picjob.json (prompt, seed, order). Before drawing one, the queue
# claims it (picture.claim = "p40"); Local-Brain hands the LAST unclaimed ones to Neurons with a pictures role (the MSI,
# the 5060) and claims those for them. A Neuron's picture arrives as remote.png; the cut-out is then made here (BiRefNet,
# seconds) and it goes through the usual picture check. remote.failed (node offline, error, too slow) = the P40 draws it.
function Claim-Picture($j) {
    # $true = the P40 draws it now. A claim left by the P40 itself (a crash mid-picture) is taken back.
    $f = "$($j.Dir)\picture.claim"
    if (Test-Path $f) {
        $t = (Get-Content $f -Raw -ErrorAction SilentlyContinue)
        if ($t -and $t.TrimStart().StartsWith('{') -and -not (Test-Path "$($j.Dir)\remote.failed")) { return $false }    # a Neuron has it
        Remove-Item $f -Force -ErrorAction SilentlyContinue
    }
    try { $fs = [IO.File]::Open($f, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write); $b = [Text.Encoding]::ASCII.GetBytes('p40'); $fs.Write($b, 0, $b.Length); $fs.Close(); return $true }
    catch { return $false }                                                                                                 # Local-Brain took it a moment ago
}
function ByNode($j) {
    # is this picture claimed by a Neuron (Local-Brain writes its claims as JSON; the P40's claim is the word p40)?
    $t = Get-Content "$($j.Dir)\picture.claim" -Raw -ErrorAction SilentlyContinue
    return [bool]($t -and $t.TrimStart().StartsWith('{'))
}
function Clear-PicJob($j) { foreach ($x in 'picjob.json', 'picture.claim', 'remote.png', 'remote.failed') { Remove-Item "$($j.Dir)\$x" -Force -ErrorAction SilentlyContinue } }
function Finish-Build($j, $st, $dest) {
        $cut = "$($j.Dir)\cut.png"
        Copy-Item $cut "$dest\$($j.Name)_cut.png" -Force
        if (Test-Path "$($j.Dir)\picture.png") { Copy-Item "$($j.Dir)\picture.png" "$dest\$($j.Name)_picture.png" -Force }
        foreach ($v in 'back', 'left', 'right') {
            if (Test-Path "$($j.Dir)\$v.png") { Copy-Item "$($j.Dir)\$v.png" "$dest\$($j.Name)_$v.png" -Force }
            elseif (Test-Path "$dest\$($j.Name)_$v.png") {
                # Nov 15: a view that was redone and rejected (desk / easel: a bear and a cow behind them) left the OLD copy here,
                # so the asset folder still showed it. Move it out of the way (kept in the job's State\old folder).
                New-Item -ItemType Directory -Force -Path "$($j.Dir)\old" | Out-Null
                Move-Item "$dest\$($j.Name)_$v.png" "$($j.Dir)\old\stale_$($j.Name)_$v.png" -Force
            }
        }
        if ($j.Ref -and (Test-Path -LiteralPath $j.Ref)) { Copy-Item -LiteralPath $j.Ref "$dest\$($j.Name)_concept$([IO.Path]::GetExtension($j.Ref))" -Force }
        "$($j.Name)  height $($j.Height) m  $($j.Vpm) voxels/m  style $($st.Id)  made $(Get-Date)`r`nDescription: $($j.Desc)" | Set-Content "$dest\info.txt"
        if ($j.Kind) { Add-Content "$dest\info.txt" "Kind: $($j.Kind)$(if ($j.Yaw) { ", yaw $($j.Yaw)" })" }
        if ($j.Kind -and $j.Kind -ne 'person') {
            # Dec 3: an early build on another PC may have rigged it from the description words (Local-Brain's own early builds
            # only know those): a statue or a car needs no skeleton, and the 6-view painter skips any asset with an _organic model
            $rx = '^' + [regex]::Escape($j.Name) + '_(organic|rigged|organic_rigged)(\.glb|\.fbx|_(albedo|normal|mask|orm)\.png)$'
            $xtra = @(Get-ChildItem $dest -File | Where-Object { $_.Name -match $rx })
            if ($xtra.Count) {
                $keep = "$($j.Dir)\old\notchar"; New-Item -ItemType Directory -Force -Path $keep | Out-Null
                foreach ($f in $xtra) { Move-Item $f.FullName "$keep\$($f.Name)" -Force }
                Say "  kind $($j.Kind): $($xtra.Count) character file(s) from an early build moved to State\$($j.Name)\old\notchar" DarkCyan
            }
        }
        if ($j.Branch -eq 'voxel') {
            # Nov 24: voxel branch - only the voxel .glb/.vox are the deliverable. Dec 3 (voxel 1b): the cubes now come AFTER the
            # 6-view paint (Voxel-Finish), so the painted _game.glb stays here for the painter; the other models move to
            # State\<name>\old\nonvoxel when the cubes are made. A new build starts the voxel finish again.
            Remove-Item "$($j.Dir)\vox.done", "$($j.Dir)\vox.failed", "$($j.Dir)\voxfinish.json" -Force -ErrorAction SilentlyContinue
            Remove-Item "$($j.Dir)\cubes" -Recurse -Force -ErrorAction SilentlyContinue
            Say "  voxel branch: built without cubes - they are made from the painted model after the 6-view paint" DarkCyan
        }
        New-Item -ItemType File -Force -Path "$($j.Dir)\build.done" | Out-Null
        # Dec 3: a build another PC finished early left its build.claim behind (phase 3 only cleans up its own list), and the
        # 6-view painter skips any asset with a build.claim - so early builds were never painted. Done is done: clear it.
        Remove-Item "$($j.Dir)\build.claim", "$($j.Dir)\buildjob.json" -Force -ErrorAction SilentlyContinue
        # Nov 22 (audit K6): a finished build clears the old failure counters - the new model gets fresh 6-view paint tries
        # (mv.fails = 2 from the 90-degree bug kept auto-paint away from base_garden_planter / base_storage_locker for good)
        Remove-Item "$($j.Dir)\fails.txt", "$($j.Dir)\pictries.txt", "$($j.Dir)\mv.fails", "$($j.Dir)\engine_tries.txt", "$($j.Dir)\node_fails.json", "$($j.Dir)\s3d_oom_free.txt", "$($j.Dir)\transient.txt", "$($j.Dir)\timeouts.txt", "$($j.Dir)\timeout.txt", "$($j.Dir)\views.timeouts" -Force -ErrorAction SilentlyContinue
        Say "  -> $dest" Green
}
function Finish-Remote-Ready($jobs) {
    # Nov 23 (code chat, GPU slots timed test): a build another PC finished early (Local-Brain's early builds) is finished here at
    # once - pictures, info file, build.done - while the queue still waits for other pictures, views or shapes. Before, it waited
    # for the build step after every shape of the batch (test run C: built at minute 25, marked done at minute 59).
    Voxel-Finish-Tick                                         # Dec 3: voxel assets whose paint arrived get their cubes meanwhile
    foreach ($j in @($jobs)) {
        if (-not (Test-Path "$($j.Dir)\remote.built") -or (Test-Path "$($j.Dir)\build.done") -or -not (Test-Path "$($j.Dir)\cut.png")) { continue }
        $by = 'another PC'; try { $by = ((Get-Content "$($j.Dir)\remote.built" -Raw) | ConvertFrom-Json).node } catch { }
        Say "$($j.Name): built early on $by - finishing it now" Cyan
        if (Test-Path "$($j.Dir)\remote.log") { Add-Content $logF (Get-Content "$($j.Dir)\remote.log" -Raw) }
        Finish-Build $j (Get-Style $j) "$root\Assets\$($j.Set)\$($j.Name)"
        Remove-Item "$($j.Dir)\remote.built", "$($j.Dir)\remote.log" -Force -ErrorAction SilentlyContinue
    }
}
# ---------- voxel finish (Dec 3, voxel pipeline 1b: Handoff\WORKORDER-voxel-phase1b-opus-dec3.md) ----------
# Voxel-branch assets are built without cubes. When the 6-view paint has repainted <name>_game.glb (State\<name>\mv.done newer
# than build.done), the cubes are made from the PAINTED model - h3d_voxelize.py 'tex', unchanged, through Tools\h3d_voxelize_sj.py
# so the result lands in the job's out folder - on another PC by Local-Brain's Blender script jobs (parts\89s_blendjobs.py,
# asked for through the Claude-Tasks runner; never on this PC). Then Tools\vox_finish.py (its own venv) makes the pack model in
# Assets\_VoxelPacks\<Set>_HD (QA block in QA_summary.txt), the cubes replace <name>_voxels_<n>.glb/.vox in the asset folder,
# the non-voxel models move to State\<name>\old\nonvoxel and vox.done is written. A QA FAIL does not fail the job.
# No paint 45 minutes after the asset was free to paint (no build.claim) while the painter has nothing running, 3 hours
# after the build in any case, mv.fails 2 or the painter switched off: cubes from the unpainted model, marked UNPAINTED in
# the log, info.txt and the QA block (a busy painter works through a batch one asset at a time: that is not "no paint"). State between passes: State\<name>\voxfinish.json. Gives up (vox.failed) after 2 failed cube jobs.
$vfPy = if ($env:LOCALAI_VOXFINISH_PY) { $env:LOCALAI_VOXFINISH_PY } else { 'D:\LocalAI-Tools\voxfinish\venv\Scripts\python.exe' }
$vfWaitMin = 45; $vfMaxMin = 180; $vfCubeMin = 75
$script:vfLast = [datetime]::MinValue
function Voxel-Later($st) { $c = $st.PSObject.Copy(); $c.Voxels = $false; return $c }
function VF-Kind($j) { if ($j.Kind -in $jobKinds) { return $j.Kind }; return 'prop' }
function VF-State($j, $bd) {
    $f = "$($j.Dir)\voxfinish.json"
    $s = $null
    if (Test-Path $f) { try { $s = Get-Content $f -Raw | ConvertFrom-Json; if ($s.build -ne $bd.LastWriteTimeUtc.Ticks) { $s = $null } } catch { $s = $null } }
    if (-not $s) { $s = [pscustomobject]@{ state = 'paint'; build = $bd.LastWriteTimeUtc.Ticks; unpainted = $false; why = ''; tries = 0; asked = ''; req = '' } }
    if ($null -eq $s.PSObject.Properties['free']) {
        # when the asset became free to paint: the build's own time if no other PC holds a claim on it now, else when it goes
        $fr = if (Test-Path "$($j.Dir)\build.claim") { '' } else { $bd.LastWriteTime.ToString('o') }
        $s | Add-Member -NotePropertyName free -NotePropertyValue $fr -Force
    }
    return $s
}
function VF-Save($j, $s) { [IO.File]::WriteAllText("$($j.Dir)\voxfinish.json", ($s | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false))) }
function Paint-State {
    # Local-Brain's 6-view painter: auto = automatic paint on, busy = a paint is running now. $null each when it does not answer.
    try { $r = Invoke-RestMethod 'http://127.0.0.1:8190/api/x/mvpaint' -TimeoutSec 10; return [pscustomobject]@{ auto = [bool]$r.auto; busy = [bool](@($r.jobs | Where-Object { $_.live }).Count) } }
    catch { return [pscustomobject]@{ auto = $null; busy = $null } }
}
function VF-AskCubes($j, $s) {
    $dest = "$root\Assets\$($j.Set)\$($j.Name)"; $game = "$dest\$($j.Name)_game.glb"; $out = "$($j.Dir)\cubes"
    Remove-Item "$out\$($j.Name)" -Recurse -Force -ErrorAction SilentlyContinue
    $in = @($game); $a = @("$($j.Name)_game.glb", "$($j.Name)_voxels_$($j.Vpm).glb", "$($j.Vpm)", 'tex')
    if (Test-Path "$($j.Dir)\cut.png") { $in += "$($j.Dir)\cut.png"; $a += 'cut.png' }      # colours from the picture if the model has no texture
    $req = [ordered]@{ tool = 'blendjob'; script = 'h3d_voxelize_sj.py'; out = $out; jobs = @([ordered]@{ name = $j.Name; inputs = $in; args = $a }) }
    $s.req = "vf-$($j.Name)-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    [IO.File]::WriteAllText("$root\Claude-Tasks\in\$($s.req).json", ($req | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false)))
    $s.state = 'cubes'; $s.asked = (Get-Date).ToString('o')
}
function VF-Finish($j, $s, $vox) {
    $dest = "$root\Assets\$($j.Set)\$($j.Name)"
    Copy-Item $vox "$dest\" -Force
    $glb = [IO.Path]::ChangeExtension($vox, '.glb'); if (Test-Path $glb) { Copy-Item $glb "$dest\" -Force }
    $how = if ($s.unpainted) { "UNPAINTED ($($s.why)): cubes from the unpainted model" } else { 'cubes from the painted model (6-view paint)' }
    $qa = 'not run'
    if ($j.Vpm -ne 16) { $qa = "not run: vox_finish is 16 per metre only for now (this job is $($j.Vpm))"; Say "  vox_finish skipped - $qa" Yellow }
    elseif (-not (Test-Path $vfPy)) { $qa = "not run: $vfPy is missing"; Say "  vox_finish skipped - $vfPy is missing (see Tools\vox_finish.py)" Red }
    else {
        $yaw = if ($j.Yaw) { $j.Yaw } elseif ((VF-Kind $j) -eq 'vehicle') { 'auto' } else { '0' }
        $rep = "$($j.Dir)\vox_finish.json"; Remove-Item $rep -Force -ErrorAction SilentlyContinue
        $a = @("$tools\vox_finish.py", $vox, '--name', $j.Name, '--kind', (VF-Kind $j), '--yaw', $yaw, '--vpm', '16',
               '--pack', "$($j.Set)_HD", '--out', "$root\Assets\_VoxelPacks", '--report', $rep)
        if (Test-Path "$($j.Dir)\cut.png") { $a += @('--concept', "$($j.Dir)\cut.png") }
        if ($s.unpainted) { $a += @('--warn', "UNPAINTED: $($s.why) - cubes from the unpainted model") }
        if ($j.Kind -and $j.Kind -notin $jobKinds) { $a += @('--note', "kind '$($j.Kind)' is not one vox_finish knows - checked as a prop") }
        $o = & $vfPy @a 2>&1 | Out-String
        Add-Content $logF $o
        try { $r = Get-Content $rep -Raw | ConvertFrom-Json; $qa = "QA $(if ($r.passed) { 'PASS' } else { 'FAIL' }) - pack $($j.Set)_HD (ramp $($r.ramp), yaw $($r.yaw))" }
        catch { $qa = 'vox_finish stopped - see Queue-Log' }
        ($o -split "`n" | Where-Object { $_.Trim() } | Select-Object -First 4) | ForEach-Object { Say "    $($_.TrimEnd())" }
    }
    $keep = "$($j.Dir)\old\nonvoxel"; New-Item -ItemType Directory -Force -Path $keep | Out-Null
    Get-ChildItem $dest -File | Where-Object { $_.Extension -in '.glb', '.fbx', '.obj' -and $_.Name -notmatch '_voxels' } | ForEach-Object { Move-Item $_.FullName "$keep\$($_.Name)" -Force }
    Add-Content "$dest\info.txt" "Voxels: $how`r`nvox_finish: $qa"
    "$how`r`n$qa`r`n$(Get-Date)" | Set-Content "$($j.Dir)\vox.done"
    Say "$($j.Name): voxel finish done - $how; vox_finish $qa (other models in State\$($j.Name)\old\nonvoxel)" $(if ($s.unpainted) { 'Yellow' } else { 'Green' })
}
function Voxel-Finish($jobs) {
    # one pass over the voxel-branch jobs that are built but not finished; never waits. Returns how many are still open.
    $left = 0; $ps = $null
    foreach ($j in @($jobs)) {
        if ($j.Branch -ne 'voxel' -or $j.Card -or $j.Face) { continue }
        $bd = Get-Item "$($j.Dir)\build.done" -ErrorAction SilentlyContinue
        if (-not $bd -or (Test-Path "$($j.Dir)\vox.done") -or (Test-Path "$($j.Dir)\vox.failed")) { continue }
        $s = VF-State $j $bd; $left++
        $game = "$root\Assets\$($j.Set)\$($j.Name)\$($j.Name)_game.glb"
        if ($s.state -eq 'paint' -and -not (Test-Path $game)) {
            # built before the voxel finish existed (its cubes came from the clean model, the other models already moved away):
            # that is how it stays. No _game.glb and no cubes at all: nothing to make them from.
            $left--
            if (Test-Path "$root\Assets\$($j.Set)\$($j.Name)\$($j.Name)_voxels_$($j.Vpm).vox") {
                "built before the voxel finish (Dec 3): its cubes came from the clean model and are kept`r`n$(Get-Date)" | Set-Content "$($j.Dir)\vox.done"
            } else {
                "no $($j.Name)_game.glb to make the cubes from`r`n$(Get-Date)" | Set-Content "$($j.Dir)\vox.failed"
                Say "$($j.Name): voxel finish - no $($j.Name)_game.glb in the asset folder to make the cubes from (vox.failed)" Red
            }
            continue
        }
        if ($s.state -eq 'paint') {
            $mv = Get-Item "$($j.Dir)\mv.done" -ErrorAction SilentlyContinue
            if ($mv -and $mv.LastWriteTime -gt $bd.LastWriteTime) { Say "$($j.Name): 6-view paint done - cubes from the painted model (on another PC)" Cyan }
            else {
                $mvf = 0; try { $mvf = [int]((Get-Content "$($j.Dir)\mv.fails" -TotalCount 1 -ErrorAction Stop).Trim()) } catch { }
                if (Test-Path "$($j.Dir)\build.claim") {          # left behind by an early build (see Finish-Build): the painter skips it
                    Remove-Item "$($j.Dir)\build.claim", "$($j.Dir)\buildjob.json" -Force -ErrorAction SilentlyContinue
                    Say "$($j.Name): stale build.claim cleared (built at $($bd.LastWriteTime.ToString('HH:mm'))) - the painter can take it now" DarkCyan
                }
                if (-not $s.free) { $s.free = (Get-Date).ToString('o'); VF-Save $j $s }
                if (-not $ps) { $ps = Paint-State }
                $waited = if ($s.free) { ((Get-Date) - [datetime]$s.free).TotalMinutes } else { 0 }
                $age = ((Get-Date) - $bd.LastWriteTime).TotalMinutes
                $why = if ($mvf -ge 2) { 'the 6-view paint failed twice' } elseif ($ps.auto -eq $false) { 'the 6-view paint is switched off' }
                       elseif ($waited -ge $vfWaitMin -and $ps.busy -ne $true) { "no 6-view paint $vfWaitMin minutes after it was free to paint" }
                       elseif ($age -ge $vfMaxMin) { "no 6-view paint $vfMaxMin minutes after the build (the painter was busy)" } else { '' }
                if (-not $why) { continue }                    # the painter has not had its go yet (or is painting others first)
                $s.unpainted = $true; $s.why = $why
                Say "$($j.Name): UNPAINTED - $why; the cubes are made from the unpainted model (on another PC)" Yellow
            }
            VF-AskCubes $j $s; VF-Save $j $s; continue
        }
        # state 'cubes': waiting for the other PC
        $vox = "$($j.Dir)\cubes\$($j.Name)\$($j.Name)_voxels_$($j.Vpm).vox"
        if (Test-Path $vox) { VF-Finish $j $s $vox; $left--; continue }
        $fail = ''
        $ro = "$root\Claude-Tasks\out\$($s.req).json"
        if (Test-Path $ro) { try { $r = Get-Content $ro -Raw | ConvertFrom-Json; if ($r.ok -eq $false) { $fail = "Local-Brain refused the cube job: $($r.error)$($r.err)" } } catch { } }
        if (-not $fail -and (Test-Path "$($j.Dir)\cubes\$($j.Name)\_job.log")) { $fail = 'the cube job ended without a .vox (see State\' + $j.Name + '\cubes\' + $j.Name + '\_job.log)' }
        if (-not $fail -and $s.asked -and ((Get-Date) - [datetime]$s.asked).TotalMinutes -ge $vfCubeMin) { $fail = "no cubes $vfCubeMin minutes after asking" }
        if (-not $fail) { continue }
        $s.tries = [int]$s.tries + 1
        if ($s.tries -ge 2) {
            "$fail`r`n$(Get-Date)" | Set-Content "$($j.Dir)\vox.failed"; $left--
            Say "$($j.Name): voxel finish gave up - $fail (twice). The models stay in the asset folder; delete State\$($j.Name)\vox.failed to try again" Red
        } else { Say "$($j.Name): $fail - asking for the cubes again" Yellow; VF-AskCubes $j $s }
        VF-Save $j $s
    }
    return $left
}
function Voxel-Finish-Tick {
    # at most once a minute, over every job in the list (the watch loop, the waits inside a queue run)
    if (((Get-Date) - $script:vfLast).TotalSeconds -lt 60) { return }
    $script:vfLast = Get-Date
    try { [void](Voxel-Finish (Read-Jobs)) } catch { Say "voxel finish: $($_.Exception.Message)" Red }
}
function Voxel-Finish-Wait {
    # one pass (no -Watch) with no new work: wait for the voxel assets still open (paint, then cubes) before closing.
    # With jobs still to do it only ticks: Process-Queue waits for its own voxel assets at its end.
    $all = Read-Jobs
    if (@(Pending $all).Count) { Voxel-Finish-Tick; return }
    $t0 = Get-Date; $said = $false
    while (((Get-Date) - $t0).TotalMinutes -lt ($vfMaxMin + $vfCubeMin)) {
        $left = 0; try { $left = Voxel-Finish (Read-Jobs) } catch { Say "voxel finish: $($_.Exception.Message)" Red; break }
        if (-not $left) { break }
        if (-not $said) { Say "Voxel finish: waiting for the 6-view paint and the cubes of $left voxel asset(s)" DarkCyan; $said = $true }
        Start-Sleep 60
    }
}
function Offer-EarlyBuilds($jobs) {
    # Dec 3: Local-Brain's own early builds (parts\89n_blendhelp.py) know only the description words and the style, so they would
    # rig a statue of a man and make cubes before the paint. Jobs with kind= or the voxel branch get their buildjob.json from the
    # queue as soon as their views are done; Local-Brain leaves a job that has one alone, and the other PCs build it as usual.
    $n = 0; $day = Get-Date -Format 'yyyyMMdd'
    foreach ($j in @($jobs)) {
        if (-not ($j.Kind -or $j.Branch -eq 'voxel') -or $j.Card -or $j.Face -or (Fails $j) -ge 2) { continue }
        if (-not (Test-Path "$($j.Dir)\back.png") -and -not (Test-Path "$($j.Dir)\views.failed")) { continue }
        if (@('build.done', 'buildjob.json', 'build.claim', 'remote.built', 'build.failed') | Where-Object { Test-Path "$($j.Dir)\$_" }) { continue }
        $st = Get-Style $j; if ($j.Branch -eq 'voxel') { $st = Voxel-Later $st }
        $isChar = (Kind-Char $j ($j.Desc -match '(?i)\b(character|citizen|person|man|woman|kid|npc|figure|clerk)\b')) -and -not $j.Creature
        $n++
        $bj = [ordered]@{ name = $j.Name; set = $j.Set; height = $j.Height; vpm = $j.Vpm; creature = [bool]$j.Creature; ischar = [bool]$isChar
                          style = $st.Id; voxels = [bool]$st.Voxels; textured = [bool]$st.Textured; faces = [int]$st.Faces
                          dest = "$root\Assets\$($j.Set)\$($j.Name)"; order = 1000 + $n; batch = "early-$day" } | ConvertTo-Json -Compress
        [IO.File]::WriteAllText("$($j.Dir)\buildjob.json", $bj, (New-Object Text.UTF8Encoding($false)))
    }
    if ($n) { Say "Builds: $n job(s) with kind= or the voxel branch offered to the other PCs early, with their own rules" DarkCyan }
}
function Cut-Remote($j) {
    # the Neuron drew picture only; make the cut-out here with the same BiRefNet nodes as wf_picture.json
    New-Item -ItemType Directory -Force -Path "$cOut\queue" | Out-Null
    Copy-Item "$($j.Dir)\remote.png" "$cOut\queue\$($j.Name)_remote.png" -Force
    $all = $wfPic | ConvertFrom-Json
    $wf = [ordered]@{
        '30' = @{ class_type = 'LoadImage'; inputs = @{ image = "queue/$($j.Name)_remote.png [output]" } }
        '20' = $all.'20'
        '21' = @{ class_type = 'RemoveBackground'; inputs = @{ bg_removal_model = @('20', 0); image = @('30', 0) } }
        '22' = $all.'22'
        '23' = @{ class_type = 'ImageCompositeMasked'; inputs = @{ destination = @('22', 0); source = @('30', 0); x = 0; y = 0; resize_source = $false; mask = @('21', 0) } }
        '24' = @{ class_type = 'SaveImage'; inputs = @{ images = @('23', 0); filename_prefix = "queue/$($j.Name)_rcut" } }
        # Nov 22 (audit K9): BiRefNet's own mask (white = object) next to the cut, so later steps stop guessing white
        '25' = @{ class_type = 'MaskToImage'; inputs = @{ mask = @('21', 0) } }
        '26' = @{ class_type = 'SaveImage'; inputs = @{ images = @('25', 0); filename_prefix = "queue/$($j.Name)_rmsk" } }
    }
    $t0 = Get-Date
    if (-not (Run-Comfy ($wf | ConvertTo-Json -Depth 8 -Compress) 'cut-out')) { return $false }
    $cut = Newest "$cOut\queue" "$($j.Name)_rcut_*.png"
    if (-not $cut) { Say "  cut-out finished but no file found" Red; return $false }
    Copy-Item $cut.FullName "$($j.Dir)\cut.png" -Force
    $msk = Newest "$cOut\queue" "$($j.Name)_rmsk_*.png"
    if ($msk -and $msk.LastWriteTime -ge $t0.AddSeconds(-5)) { Copy-Item $msk.FullName "$($j.Dir)\cut_mask.png" -Force }
    else { Remove-Item "$($j.Dir)\cut_mask.png" -Force -ErrorAction SilentlyContinue }       # never pair a new cut with an old mask
    Copy-Item "$($j.Dir)\remote.png" "$($j.Dir)\picture.png" -Force
    return $true
}

# Nov 22 (owner, from the 6-view paint testing): no baked light, few big colour blocks, plain back, dark nooks, no thin odd-colour parts
$neg = 'baked shadows, glare, glow, light bloom, fine patterns, busy details, small writing, thin wires, antennas, ground, floor, shadow, street, background scenery, people, text, letters, watermark, cropped, multiple objects, blurry, low quality, high angle, view from above, top-down, tilted, pedestal, display stand, rock under it, glossy highlights, specular reflections'
$wfPic   = Get-Content "$q\wf_picture.json" -Raw
# P40 fast pictures: Local-Brain's "P40 fast pictures" switch writes Queue\p40_fast.txt ("on"/"off"). When it is on and a
# Qwen-Image Lightning (or Turbo) text-to-image LoRA is in ComfyUI\models\loras, the P40 draws with Queue\wf_picture_fast.json
# (4-8 steps at CFG 1 instead of 30 steps at CFG 4). Checked before every picture, so the switch works mid-batch. The other
# PCs keep the full workflow (Local-Brain sends them wf_picture.json). Edit-model LoRAs are ignored.
function Get-PicWorkflow {
    $sw = Get-Content "$q\p40_fast.txt" -TotalCount 1 -ErrorAction SilentlyContinue
    if ("$sw" -notmatch '(?i)^\s*on') { return [pscustomobject]@{ Wf = $wfPic; Note = 'full model' } }
    $lora = Get-ChildItem "$root\ComfyUI\models\loras" -Filter '*.safetensors' -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '(?i)lightning|turbo' -and $_.Name -notmatch '(?i)edit' } |
        Sort-Object @{ Expression = { $_.Name -notmatch '2512' } }, Name | Select-Object -First 1
    if (-not $lora -or -not (Test-Path "$q\wf_picture_fast.json")) { return [pscustomobject]@{ Wf = $wfPic; Note = 'full model (fast switch is on, but no Lightning file)' } }
    $steps = if ($lora.Name -match '(?i)4.?step') { 4 } else { 8 }
    $wf = (Get-Content "$q\wf_picture_fast.json" -Raw).Replace('__LORA__', $lora.Name).Replace('"steps": 8', "`"steps`": $steps")
    return [pscustomobject]@{ Wf = $wf; Note = "fast: $($lora.Name), $steps steps" }
}
$wfShape = Get-Content "$q\wf_shape.json" -Raw

function Prep-Picture($j) {
    # the Qwen prompt, negative words and seed for one job (the same for the P40 and for a Neuron)
    $viewTxt = if ($j.View -eq 'side') { 'straight-on side profile view at eye level' } else { 'straight-on front view at eye level' }
    $st = Get-Style $j
    # Nov 20: camera level with the object (Pixal3D copied the old 3/4 look-down into a 10-33 degree tilt), flat light (no baked
    # shine), nothing underneath (no rocks / bases baked into the mesh), sturdy legs when it has legs (thin ones break)
    $legs = if ($j.Desc -match '(?i)\blegs?\b') { ' Its legs are chunky and sturdy.' } else { '' }
    $pos = "A single $($j.Desc), $viewTxt. Camera level with the middle of the object, not looking down from above. The whole object is fully visible and centered, standing on its own with nothing under it, isolated on a pure plain white background. $($st.Look), flat even lighting, no shine, no reflections.$legs Flat even lighting with no baked shadows, no glare and no glow: lights, screens and flames are plain flat colour. Big simple colour blocks with only 3 to 5 main colours, no fine patterns and no small writing. The back and sides are plain and simple, in the main body colour, with none of the front details repeated. The inside of any opening, alcove or nook is one flat darker shade of the colour around it. No thin parts such as wires, antennas or thin trim in a different colour. No ground, no pedestal, no display stand, no rock under it, no shadow, no people, no text, no letters."
    $jobNeg = $neg; if ($st.Avoid) { $jobNeg += ', ' + $st.Avoid }
    if ($j.Kind -in @('statue', 'monument')) {
        # Dec 3 (voxel 1b): a statue's or monument's pedestal is part of it - not banned in this job's prompts
        $jobNeg = $jobNeg.Replace(', pedestal, display stand', ''); $pos = $pos.Replace('no pedestal, no display stand, ', '')
    }
    if ($j.Face) {
        # Nov 24: faces branch - one flat face of a box-like prop, dead-on, for Unity's paint-box props (prop_art.py / LocalAIPropArt.cs)
        $b = $j.Box
        $ar = switch ($j.Face) { 'side' { Ratio $b.D $b.H } 'top' { Ratio $b.W $b.D } default { Ratio $b.W $b.H } }
        $faceTxt = switch ($j.Face) { 'side' { 'right side' } default { $j.Face } }
        $pos = "$($b.Desc). Only the $faceTxt face of it, seen dead-on, flat orthographic, no perspective, the face fills the picture, aspect $ar (width to height), plain pure white background, no shadow, no floor. Clean cartoon look matching the game's props: big simple colour blocks, clean edges, flat even lighting. No readable text, no letters, no numbers, no real logos or brand names."
        $jobNeg = 'perspective, three-quarter view, angled view, isometric, 3D view, two faces visible, box corner, drop shadow, shadow, floor, table, background scenery, size labels, dimension lines, measurements, arrows, text, letters, numbers, logo, brand name, watermark, photo, photorealistic, multiple objects, hands, people'
    } elseif ($j.Card) {
        # card art: a whole illustrated scene in the KC trading card look (not an object on white)
        # v2 (Nov 13): 2D anime cartoon, to match the owner's own card art (Lykos, Clippie): line art and cel shading, not a 3D render
        $pos = "$($j.Desc). 2D anime cartoon illustration for a trading card game, in the style of a Japanese anime TV series and kawaii mascot art: clean confident black line art, flat cel shading with simple hard-edged two-tone shadows, bright clean saturated colours, a hand-painted anime background with soft colours and simple shapes. The object itself is the living character: a simple cute anime face is part of the object itself, two small round shiny eyes and a small mouth formed in the object, a little blush, no separate creature, blob or mascot, not a sticker or label. Flat 2D drawing, not 3D. No text, no letters, no words, no logos."
        $jobNeg = 'separate creature, mascot, blob character, face on a sticker or label, text, letters, words, logo, watermark, signature, frame, border, multiple panels, photorealistic, photograph, 3D render, CGI, Pixar style, octane render, realistic textures, glossy plastic, subsurface scattering, depth of field, bokeh, voxel, scary, blurry, low quality, deformed'
        # v3 (Nov 13): a creature is a character, not an object with a face; a Corrupted one is menacing, not cute (his rule)
        if ($j.Desc -match '(?i)cartoon creature character') {
            $pos = $pos.Replace('The object itself is the living character: a simple cute anime face is part of the object itself, two small round shiny eyes and a small mouth formed in the object, a little blush, no separate creature, blob or mascot, not a sticker or label. ', 'One single creature character with its whole body in view. ')
            $jobNeg = $jobNeg.Replace('separate creature, mascot, blob character, ', '')
        }
        # v4 (Nov 14): a Field card or box scene is a place, not an object: no face, no character (the white blob on the Field cards)
        if ($j.Desc -match '(?i)a place scene') {
            $pos = $pos.Replace('The object itself is the living character: a simple cute anime face is part of the object itself, two small round shiny eyes and a small mouth formed in the object, a little blush, no separate creature, blob or mascot, not a sticker or label. ', 'An empty place with no characters in it: no faces, no eyes, no creatures, no people. ')
            $jobNeg += ', face, eyes, creature, character, mascot, blob, ghost'
        }
        if ($j.Desc -match '(?i)corrupted' -and $j.Desc -notmatch '(?i)a place scene') {
            $pos = $pos.Replace(' and kawaii mascot art', '').Replace('a simple cute anime face', 'a menacing anime face with glowing red eyes').Replace(', a little blush', '') + ' Menacing and sinister, not cute and not friendly: glowing red eyes, a mean scowl, a dark aura of black and purple smoke around it, darker colours.'
            $jobNeg = $jobNeg.Replace('voxel, scary, ', 'voxel, ') + ', cute, kawaii, friendly smile, blush, bright cheerful colours'
        }
    }
    if (-not $j.Face -and (Kind-Char $j ($j.Desc -match '(?i)\b(character|citizen|person|man|woman|kid|people|npc|figure|clerk)\b'))) {
        # a character: full body, A-pose (easier to rig later), and don't tell the model "no people"
        $pos = $pos -replace ', no people', '' -replace 'The whole object is fully visible', 'The whole figure is fully visible from head to feet, standing in a relaxed A-pose with arms slightly away from the body,'
        $jobNeg = $jobNeg -replace 'people, ', '' ; $jobNeg += ', cropped feet, cut off head, crowd, weapon, deformed hands'
    }
    elseif (-not $j.Face -and -not $j.Card -and -not $j.Creature -and $j.Branch -in @('prop', 'voxel') -and $j.Kind -notin @('animal', 'statue', 'monument')) {
        # Dec 8 (Owner: props come out with cartoon bodies - laptop, plates, towel rack, bed): props get their own object tuning.
        # 1. "no face, no eyes and no arms" INSIDE the prompt makes the picture model draw faces and arms (the P40's fast model runs
        #    at CFG 1, where the negative words do nothing, so the prompt words are all it hears). Say it in the negatives instead.
        # 2. "toy-like" and "figurine" call up little characters; ask for a solid lifeless object.
        # 3. Body words go in the negatives, except words the description itself uses (a table's legs, a duck foot prop).
        # Not for kind=animal / statue / monument: those have faces and limbs on purpose.
        $pos = $pos -replace '(?i),?\s*an ordinary inanimate object with no face, no eyes and no arms', ''
        $pos = $pos -replace '(?i),?\s*with no face, no eyes(,| and) no arms', '' -replace '(?i),?\s*no face, no eyes(,| and) no arms', ''
        $pos = $pos -replace '(?i)toy-like proportions', 'solid proportions'
        if ($j.Desc -notmatch '(?i)figurine') { $pos = $pos -replace '(?i)\bfigurine\b', 'model' }        # the style's "3D matte figurine render" 
        $pos += ' Just the object itself, a plain lifeless thing.'
        # keyed by the word to look for in the description; "no face", "no arms" etc. there don't count as using the word
        # only "no X" / "without X" items themselves ("no face, no eyes and no arms"); "no face, but four legs" keeps "legs"
        $dWords = ($j.Desc -replace '(?i)\b(no|without)\s+\w+(\s*(,|and|or)\s*(no|without)\s+\w+)*', ' ')
        $bodyNeg = @()
        foreach ($kv in @(@('character', 'cartoon character'), @('creature', 'creature'), @('mascot', 'mascot'), @('anthropomorphic', 'anthropomorphic'),
                          @('face', 'face'), @('eyes?', 'eyes'), @('mouth', 'mouth'), @('arms?', 'arms'), @('hands?', 'hands'), @('legs?', 'human legs'),
                          @('feet|foot', 'feet'), @('torso', 'torso'), @('person', 'person holding it'), @('figure|figurine', 'toy figure, figurine'))) {
            if ($dWords -notmatch ('(?i)\b(' + $kv[0] + ')\b')) { $bodyNeg += $kv[1] }
        }
        $bodyNeg += 'living object'
        if ($bodyNeg.Count) { $jobNeg += ', ' + ($bodyNeg -join ', ') }
    }
    $seed0 = 0; foreach ($ch in $(if ($j.FaceOf) { $j.FaceOf } else { $j.Name }).ToCharArray()) { $seed0 = ($seed0 * 31 + [int]$ch) % 1000003 }   # same name = same seed, every run
    $seed0 += 104729 * (RedoN $j)                                                                         # ...unless you pressed Redo
    $nt = Note $j; if ($nt) { $pos += " Important: $nt." }
    $isChar = Kind-Char $j ($j.Desc -match '(?i)\b(character|citizen|person|man|woman|kid|people|npc|figure|clerk)\b')
    return [pscustomobject]@{ Pos = $pos; Neg = $jobNeg; Seed0 = $seed0; IsChar = $isChar; StyleId = $st.Id; Note = $nt }
}
function Check-Cut($j, $pp, $try) {
    if ($j.Card) { return 'ok' }     # card art is a full scene, the 3D picture check doesn't apply
    # picture check (only when the control panel is running in online mode with a vision key): is this picture
    # fit for the 3D step? 'ok' = carry on, 'redraw' = draw it again. If the check can't run, the queue carries on.
    $chk = Check-Picture "$($j.Dir)\cut.png" $(if ($pp.IsChar -and -not $j.Creature) { 'character' } else { 'prop' }) $j.View
    if (-not $chk -or -not $chk.checked) { if ($chk -and $try -eq 0) { Say "  picture check skipped: $($chk.why)" DarkGray }; return 'ok' }
    if ($chk.ok) { Say "  picture check passed ($($chk.by))" Green; Remove-Item "$($j.Dir)\check.txt" -ErrorAction SilentlyContinue; return 'ok' }
    $why = "$($chk.failed -join ', '). $($chk.notes)"
    # Dec 3: a picture from another PC is always checked as try 0 - the real count is in pictries.txt (written after this check)
    $n = $try; $tf = "$($j.Dir)\pictries.txt"; if ($try -eq 0 -and (Test-Path $tf)) { try { $n = [int]((Get-Content $tf -TotalCount 1).Trim()) } catch { } }
    if ($try -lt 2) {
        $of = if ($n + 2 -le 3) { "$($n + 2) of 3" } else { "try $($n + 2)" }
        Say "  picture check failed: $why - drawing it again ($of)" Yellow
        Move-Item "$($j.Dir)\cut.png" "$($j.Dir)\rejected_$($n + 1).png" -Force
        Remove-Item "$($j.Dir)\cut_mask.png" -Force -ErrorAction SilentlyContinue     # Nov 27: its mask goes with it
        return 'redraw'
    }
    Say "  picture check failed three times: $why - building with the last picture anyway (flagged in check.txt)" Yellow
    Set-Content "$($j.Dir)\check.txt" "Picture check failed 3 times. Last reason: $why"
    return 'ok'
}
function Add-MaskNodes($wf, $prefix) {
    # Nov 27 (step 13, audit K9): the P40's own pictures keep BiRefNet's mask too (white = object), like Cut-Remote does.
    # Node 21 is RemoveBackground in wf_picture.json and wf_picture_fast.json; 25/26 are free there.
    if ($wf -notmatch '"21"\s*:' -or $wf -match '"25"\s*:') { return $wf }
    $add = ',"25":{"class_type":"MaskToImage","inputs":{"mask":["21",0]}},"26":{"class_type":"SaveImage","inputs":{"images":["25",0],"filename_prefix":"' + $prefix + '"}}'
    $i = $wf.LastIndexOf('}')
    return $wf.Substring(0, $i) + $add + $wf.Substring($i)
}
function Draw-Picture($j, $pp, $try0) {
    # the P40 draws it (tries $try0..2; a redraw after a failed check uses a different seed)
    # v32c (his rule, Nov 13): the P40 only ever draws with the fast Lightning model, and never a hero asset's picture
    if ($j.Hero) { Say "  hero asset: the P40 does not draw these - left for the other PCs" DarkCyan; return }
    for ($try = $try0; $try -lt 3; $try++) {
        $seed = $pp.Seed0 + 7919 * $try
        $pw = Get-PicWorkflow; if ($try -eq $try0) { Say "  P40 workflow: $($pw.Note)" }
        if ($pw.Note -notmatch '^fast') { Say "  the P40 only draws with the fast model and it is not available - left for the other PCs" Yellow; return }
        $wf = $pw.Wf.Replace('"__POS__"', ($pp.Pos | ConvertTo-Json)).Replace('"__NEG__"', ($pp.Neg | ConvertTo-Json)).Replace('__NAME__', $j.Name) -replace '"seed": 11111', "`"seed`": $seed"
        $wf = Add-MaskNodes $wf "queue/$($j.Name)_pmsk"; $t0 = Get-Date
        if (-not (Run-Comfy $wf 'picture')) { Add-Fail-Or-Retry $j; return }
        Clear-Retries $j
        $cut = Newest "$cOut\queue" "$($j.Name)_cut_*.png"; $pic = Newest "$cOut\queue" "$($j.Name)_pic_*.png"
        if (-not $cut) { Say "  picture finished but no file found" Red; Add-Fail $j; return }
        Copy-Item $cut.FullName "$($j.Dir)\cut.png" -Force; if ($pic) { Copy-Item $pic.FullName "$($j.Dir)\picture.png" -Force }
        $msk = Newest "$cOut\queue" "$($j.Name)_pmsk_*.png"
        if ($msk -and $msk.LastWriteTime -ge $t0.AddSeconds(-5)) { Copy-Item $msk.FullName "$($j.Dir)\cut_mask.png" -Force }
        else { Remove-Item "$($j.Dir)\cut_mask.png" -Force -ErrorAction SilentlyContinue }       # never pair a new cut with an old mask
        if ((Check-Cut $j $pp $try) -eq 'ok') { return }
    }
}

function Process-Queue($jobs) {
$jobs = @($jobs)
Say "=== Queue: $($jobs.Count) job(s) to do ===" Cyan
$seenB = @{}
foreach ($j in $jobs) {
    $k = if ($j.FaceOf) { $j.FaceOf } else { $j.Name }; if ($seenB[$k]) { continue }; $seenB[$k] = 1
    $extra = if ($j.Branch -eq 'faces') { " - faces $($j.Box.Faces -join '/'), box $($j.Box.W) x $($j.Box.D) x $($j.Box.H) m, pictures only" } else { '' }
    if ($j.Kind) { $extra += " - kind $($j.Kind)$(if ($j.Yaw) { ", yaw $($j.Yaw)" })" }
    Say "$($k): branch $($j.Branch) ($($j.Why))$extra" DarkCyan
}
if (-not (Wait-Comfy)) { Say "ComfyUI isn't answering on port 8188 - start it (AI - Start\Start-ComfyUI.bat)." Red; return }
$script:EndPass = $false; $needDrain = $false      # Dec 8: see Run-Comfy / the timed-out views and concept pictures below
# ---------- phase 1: pictures ----------
# first every picture still to draw gets its picjob.json, so Local-Brain can hand some to other PCs (from the back)
$pics = @{}; $order = 0; $batch = Get-Date -Format 'yyyyMMdd-HHmmss'
foreach ($j in $jobs) {
    New-Item -ItemType Directory -Force -Path $j.Dir | Out-Null
    if ($j.Ref -or (Test-Path "$($j.Dir)\cut.png") -or (Fails $j) -ge 2) { continue }
    $pp = Prep-Picture $j; $pics[$j.Name] = $pp
    $order++
    if ($j.Face -and -not (Test-Path "$($j.Dir)\engine.txt")) { Set-Content "$($j.Dir)\engine.txt" 'faces (pictures only, no 3D)' }   # Local-Brain's early TripoSG step leaves it alone
    # Nov 23 (code chat, GPU slots): hero is written too - Local-Brain's P40 picture slot only takes jobs that say hero = false
    $pj = [ordered]@{ name = $j.Name; pos = $pp.Pos; neg = $pp.Neg; seed = $pp.Seed0; order = $order; batch = $batch; hero = [bool]$j.Hero } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText("$($j.Dir)\picjob.json", $pj, (New-Object Text.UTF8Encoding($false)))
    if (Test-Path "$($j.Dir)\remote.failed") {                 # a Neuron gave up on it in an earlier run: offer it again
        if (ByNode $j) { Remove-Item "$($j.Dir)\picture.claim" -Force -ErrorAction SilentlyContinue }
        Remove-Item "$($j.Dir)\remote.failed" -Force -ErrorAction SilentlyContinue
    }
    # a Neuron's claim from a run that ended long ago (Local-Brain or the node restarted): free it
    $cf = Get-Item "$($j.Dir)\picture.claim" -ErrorAction SilentlyContinue
    if ($cf -and (ByNode $j) -and -not (Test-Path "$($j.Dir)\remote.png") -and ((Get-Date) - $cf.LastWriteTime).TotalMinutes -gt 50) { Remove-Item $cf.FullName -Force -ErrorAction SilentlyContinue }
}
# v32b: when other PCs can draw (the 5060 ~3-4 min, the MSI ~5, the P40 ~28-30 min a picture), the P40 leaves every
# picture to them, as it already did for card art, and only draws one when no picture has arrived for 10 minutes.
$helpers = $false
try { $nn = Invoke-RestMethod 'http://127.0.0.1:8190/api/nodes' -TimeoutSec 15; $helpers = @($nn.nodes | Where-Object { $_.online -and @($_.roles | Where-Object { $_.engine -eq 'comfyui' }).Count }).Count -gt 0 } catch { }
if ($helpers) { Say "Other PCs can draw pictures: the P40 leaves them the pictures" DarkCyan }
foreach ($j in $jobs) {
    if ($script:EndPass) { return }                            # Dec 8: ComfyUI is down or stuck - the next pass carries on from here
    New-Item -ItemType Directory -Force -Path $j.Dir | Out-Null
    if (Test-Path "$($j.Dir)\cut.png") { continue }
    if ((Fails $j) -ge 2) { Say "$($j.Name): skipped (failed twice)" Yellow; continue }
    if ($j.Ref) {
        # start from concept art: Local-Brain redraws it as one clean front view (Gemini, else the views model, else a cut-out)
        Say "$($j.Name): front picture from concept art ($(Split-Path $j.Ref -Leaf))" Cyan
        if (-not (Test-Path -LiteralPath $j.Ref)) { Say "  concept picture not found: $($j.Ref)" Red; Add-Fail $j; continue }
        $cj = $null; $cto = $false
        try {
            $body = @{ name = $j.Name; ref = $j.Ref; desc = $j.Desc; style = $j.Style; view = $j.View; hero = [bool]$j.Hero } | ConvertTo-Json -Compress
            Invoke-RestMethod 'http://127.0.0.1:8190/api/concept' -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 60 | Out-Null
            $t0 = Get-Date
            while (((Get-Date) - $t0).TotalMinutes -lt (Step-Limit 'concept')) {
                Start-Sleep 15
                try { $cj = (Invoke-RestMethod "http://127.0.0.1:8190/api/concept?name=$($j.Name)" -TimeoutSec 15).job } catch { continue }
                if ($cj -and ($cj.status -eq 'done' -or $cj.status -eq 'failed')) { break }
            }
            $cto = -not ($cj -and ($cj.status -eq 'done' -or $cj.status -eq 'failed' -or $cj.lost))
        } catch { Say "  Local-Brain is not answering or is out of date ($($_.Exception.Message)) - trying again next pass" Red }
        if ($cto) {
            # Dec 8: the wait ran out. Before, this logged "could not make the front picture:" with no reason and counted a failed
            # try. Now it is a timeout (3 in a row skip the asset), or nothing at all when Local-Brain never answered.
            Say ("  front picture from concept art timed out after {0:N0} min (limit {1:N0} min)" -f ((Get-Date) - $t0).TotalMinutes, (Step-Limit 'concept')) Red
            if ($cj) { Add-Timeout $j } else { Say "  Local-Brain did not answer in all that time - not counted" Yellow }
            $needDrain = $true                                 # its job may still be in ComfyUI: see before phase 2
        }
        elseif ($cj -and $cj.status -eq 'done' -and (Test-Path "$($j.Dir)\cut.png")) { Say "  front picture ready ($($cj.by))" Green; Clear-Retries $j }
        elseif ($cj -and $cj.lost) { Say "  $($cj.error)" Yellow }                                         # not the job's fault
        elseif ($cj) { Say "  could not make the front picture: $($cj.error)" Red; Add-Fail $j }      # no answer at all is not the job's fault
        continue
    }
    # to use your own picture instead of Qwen: put it (object on plain white) in Queue\State\<name>\cut.png
    $pp = $pics[$j.Name]; if (-not $pp) { $pp = Prep-Picture $j }
    # card art: left for the other PCs (about 3-4 min each there, about 28 min on the P40); the P40 only draws one that no PC takes in 10 min (phase 1c)
    if ($j.Card -or $helpers) { continue }
    if (-not (Claim-Picture $j)) { Say "$($j.Name): picture is being drawn on another PC" DarkCyan; continue }
    Say "$($j.Name): picture (Qwen on the P40)" Cyan
    Say "  style: $($pp.StyleId)"; if ($pp.Note) { Say "  your note: $($pp.Note)" }
    Draw-Picture $j $pp 0
    if (Test-Path "$($j.Dir)\cut.png") { Clear-PicJob $j }
}
# ---------- phase 1c: pictures drawn on other PCs ----------
# Wait for the pictures Neurons are drawing. Each one gets its cut-out here and the usual check; one that fails (or a
# node that drops out) is drawn on the P40. Never waits more than an hour in all.
$remote = @($jobs | Where-Object { -not $_.Ref -and ((ByNode $_) -or $_.Card -or $helpers) -and -not (Test-Path "$($_.Dir)\cut.png") -and (Fails $_) -lt 2 })
if ($remote.Count) {
    Say "Waiting for $($remote.Count) picture(s) from other PCs" Cyan
    $t0 = Get-Date; $lastArrive = $t0      # card art goes to the P40 only when no picture has come from another PC for 10 minutes
    while ($remote.Count) {
        $left = @()
        foreach ($j in $remote) {
            if ($script:EndPass) { return }                    # Dec 8: ComfyUI is down or stuck - the next pass carries on from here
            $pp = $pics[$j.Name]; if (-not $pp) { $pp = Prep-Picture $j }
            # card art: the hour limit only counts while no other PC is delivering (Nov 13: with 33 cards the P40 took whole
            # pictures at ~31 min each while the 5060 and MSI were finishing one every ~3 min)
            $late = ((Get-Date) - $t0).TotalMinutes -ge 60 -and (-not ($j.Card -or $helpers) -or ((Get-Date) - $lastArrive).TotalMinutes -ge 10)
            if (Test-Path "$($j.Dir)\remote.png") {
                if ($j.Card) {
                    # card art keeps the whole picture and needs no cut-out (that took about a minute each on the P40);
                    # cut.png is only a copy that marks the picture as done
                    Copy-Item "$($j.Dir)\remote.png" "$($j.Dir)\picture.png" -Force
                    Copy-Item "$($j.Dir)\remote.png" "$($j.Dir)\cut.png" -Force
                    Say "$($j.Name): $(if ($j.Face) { 'face picture' } else { 'card art' }) arrived from another PC (no cut-out needed)" Green; $lastArrive = Get-Date
                    Clear-PicJob $j
                    continue
                }
                $who = ''; try { $who = ((Get-Content "$($j.Dir)\picture.claim" -Raw) | ConvertFrom-Json).node } catch { }
                Say "$($j.Name): picture from $(if ($who) { $who } else { 'another PC' }) - making the cut-out here" Cyan
                if (Cut-Remote $j) {
                    $lastArrive = Get-Date
                    if ((Check-Cut $j $pp 0) -eq 'redraw') {
                        if ($helpers) {                                  # v32b: offer the redraw to the other PCs again, with a new seed
                            Say "  check failed - offering it to the other PCs again" Yellow
                            Clear-PicJob $j; Remove-Item "$($j.Dir)\cut.png", "$($j.Dir)\picture.png" -Force -ErrorAction SilentlyContinue
                            $tries = 1; $tf = "$($j.Dir)\pictries.txt"; if (Test-Path $tf) { $tries = [int](Get-Content $tf) + 1 }; Set-Content $tf $tries
                            if ($tries -ge 3) { Say "  failed the check 3 times - drawing it on the P40" Yellow; Remove-Item $tf -Force; Draw-Picture $j $pp 1 }
                            else {
                                $pp.Seed0 += 7919 * $tries; $pics[$j.Name] = $pp
                                $pj = [ordered]@{ name = $j.Name; pos = $pp.Pos; neg = $pp.Neg; seed = $pp.Seed0; order = 0; batch = $batch; hero = [bool]$j.Hero } | ConvertTo-Json -Compress
                                [IO.File]::WriteAllText("$($j.Dir)\picjob.json", $pj, (New-Object Text.UTF8Encoding($false)))
                                $left += $j; continue
                            }
                        } else { Say "  redrawing on the P40" Yellow; Draw-Picture $j $pp 1 }
                    }
                } elseif ($script:EndPass) { return }
                else { Say "  cut-out failed - drawing it on the P40 instead" Yellow; Draw-Picture $j $pp 0 }
                if (Test-Path "$($j.Dir)\cut.png") { Clear-PicJob $j }
            } elseif ($late -or (Test-Path "$($j.Dir)\remote.failed") -or (-not (ByNode $j) -and -not (($j.Card -or $helpers) -and ((Get-Date) - $lastArrive).TotalMinutes -lt 10))) {
                $why = if (Test-Path "$($j.Dir)\remote.failed") { (Get-Content "$($j.Dir)\remote.failed" -Raw).Trim() } elseif ($late) { 'waited an hour' } else { 'the other PC let it go' }
                if ($late) { Set-Content "$($j.Dir)\remote.failed" 'the queue waited an hour' }
                if (-not (Claim-Picture $j)) { $left += $j; continue }        # Local-Brain handed it out again a moment ago
                Say "$($j.Name): drawing the picture on the P40 ($why)" Cyan
                Draw-Picture $j $pp 0
                if (Test-Path "$($j.Dir)\cut.png") { Clear-PicJob $j }
            } else { $left += $j }
        }
        $remote = $left
        if ($remote.Count) { Finish-Remote-Ready $jobs; Start-Sleep 15 }
    }
}
if ($script:EndPass) { return }

Free-Comfy

# ---------- faces branch (Nov 24): the flat face pictures are cropped together and saved in Assets\<set>\<name>\faces, no 3D ----------
foreach ($g in @($jobs | Where-Object { $_.Face } | Group-Object FaceOf)) {
    $fj = @($g.Group); $first = $fj[0]
    $missing = @($fj | Where-Object { -not (Test-Path "$($_.Dir)\picture.png") })
    if ($missing.Count) { Say "$($g.Name): faces not finished - still missing $(($missing | ForEach-Object { $_.Face }) -join ', ')" Yellow; continue }
    $dest = "$root\Assets\$($first.Set)\$($g.Name)\faces"
    if (-not $script:Py) { Say "$($g.Name): faces not cropped - no working Python found (install Python 3, or set LOCALAI_PY to its python.exe). The pictures are kept; not counted as a failed try" Yellow; continue }
    $py = $script:Py; $pyPre = $script:PyPre
    $fa = @("$tools\faces_crop.py", $dest, "$($first.Box.W)", "$($first.Box.D)", "$($first.Box.H)") + @($fj | ForEach-Object { "$($_.Face)=$($_.Dir)\picture.png" })
    $out = & $py @pyPre @fa 2>&1 | Out-String
    foreach ($l in ($out -split "`r?`n")) { if ($l.Trim()) { Say "  $($l.Trim())" $(if ($l -match 'WARNING|Error|Traceback') { 'Yellow' } else { 'Gray' }) } }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path "$dest\faces.json")) { Say "$($g.Name): cropping the faces failed" Red; foreach ($x in $fj) { Add-Fail $x }; continue }
    foreach ($x in $fj) { Set-Content "$($x.Dir)\build.done" "face $($x.Face) of $($g.Name), $(Get-Date)" }
    $pd = "$stateD\$($g.Name)"; New-Item -ItemType Directory -Force -Path $pd | Out-Null
    if (-not (Test-Path "$pd\build.done")) { Set-Content "$pd\build.done" "faces branch: $dest, $(Get-Date)" }   # an older 3D build's build.done is left alone (6-view paint)
    "$($g.Name)  faces branch  box $($first.Box.W) x $($first.Box.D) x $($first.Box.H) m  made $(Get-Date)`r`nDescription: $($first.Box.Desc)" | Set-Content "$dest\info.txt"
    Say "$($g.Name): faces saved in $dest (no 3D)" Green
}
# ---------- card art (8th field "card") stops here: the whole picture goes to Cards\art_inbox, no views, no 3D ----------
foreach ($j in @($jobs | Where-Object { $_.Card -and -not $_.Face })) {
    if (Test-Path "$($j.Dir)\picture.png") {
        New-Item -ItemType Directory -Force -Path "$root\Cards\art_inbox" | Out-Null
        Copy-Item "$($j.Dir)\picture.png" "$root\Cards\art_inbox\$($j.Name).png" -Force
        Set-Content "$($j.Dir)\build.done" "card art, $(Get-Date)"
        Say "$($j.Name): card art saved in Cards\art_inbox" Green
    }
}
$jobs = @($jobs | Where-Object { -not $_.Card })

# ---------- phase 1b: extra views drawn from the front picture ----------
# Characters get back, left and right views; props get a back view (the object from the opposite side). The build step
# uses them to texture every side. Hybrid mode: Gemini draws them; when Gemini is out of pictures (or not in Hybrid),
# Local-Brain's views model on the P40 does. Skipped when the panel is not running, nothing can draw, or the views are
# already there (Gemini drew them for a new character, or you put your own in Queue\State\<name>\).
$engines = @()
try { $engines = @((Invoke-RestMethod 'http://127.0.0.1:8190/api/views' -TimeoutSec 15).engines) } catch { }
$drew = $false
foreach ($j in $jobs) {
    if ($engines.Count -eq 0) { break }
    $isCharV = (Kind-Char $j ($j.Desc -match '(?i)\b(character|citizen|person|man|woman|kid|people|npc|figure|clerk)\b')) -or $j.Creature
    if (-not (Test-Path "$($j.Dir)\cut.png") -or (Test-Path "$($j.Dir)\back.png") -or (Test-Path "$($j.Dir)\build.done") -or (Test-Path "$($j.Dir)\views.failed")) { continue }
    if ((Fails $j) -ge 2) { continue }
    $what = if ($isCharV) { 'back and side views' } else { 'back view' }
    $who = if ($engines -contains 'gemini') { 'Gemini, a few minutes each' } else { 'views model on this PC, about 10 minutes each' }
    Say "$($j.Name): $what ($who)" Cyan
    try {
        # a creature drawn from the side (a fish, say) only needs its other side, like a prop's back
        $kindV = if ($isCharV -and -not ($j.Creature -and $j.View -eq 'side')) { 'character' } else { 'prop' }
        $body = @{ name = $j.Name; kind = $kindV; hero = [bool]$j.Hero } | ConvertTo-Json -Compress
        Invoke-RestMethod 'http://127.0.0.1:8190/api/views' -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 60 | Out-Null
    } catch { Say "  could not start the views ($($_.Exception.Message)) - building from the front picture alone" Yellow; continue }
    $t0 = Get-Date; $st = 'starting'; $why = ''
    while (((Get-Date) - $t0).TotalMinutes -lt (Step-Limit 'views')) {
        Finish-Remote-Ready $jobs
        Start-Sleep 20
        try { $v = Invoke-RestMethod "http://127.0.0.1:8190/api/views?name=$($j.Name)" -TimeoutSec 15 } catch { continue }
        if ($v.job) { $st = $v.job.status; $why = $v.job.error }
        if ($st -eq 'done' -or $st -eq 'failed' -or $st -eq 'lost') { break }
    }
    $drew = $true
    if ($st -eq 'lost') { Say "  Local-Brain restarted during the views - they run again on the next pass" Yellow; continue }
    if ($st -eq 'done') { Say ("  views done in {0:N0} min ({1})" -f ((Get-Date) - $t0).TotalMinutes, (@($v.job.by) -join ', ')) Green; Remove-Item "$($j.Dir)\views.timeouts" -Force -ErrorAction SilentlyContinue }
    elseif ($st -ne 'failed') {
        # Dec 8: the wait ran out with the views still being made. Before, this wrote views.failed for good after one slow run.
        # Now they run again on the next pass (the build waits for them); the third timeout in a row builds from the front picture.
        Say ("  views timed out after {0:N0} min (limit {1:N0} min)" -f ((Get-Date) - $t0).TotalMinutes, (Step-Limit 'views')) Yellow
        Add-Timeout $j -Views
        $needDrain = $true                                     # their job may still be in ComfyUI: see below
    }
    else {
        # the build still works from the front picture; the marker stops the queue trying the views again on every pass
        Say "  views not made ($st $why) - building from the front picture alone" Yellow
        Set-Content "$($j.Dir)\views.failed" "$st $why"
    }
}
# Dec 8: a views / concept picture job that timed out may still be in ComfyUI (Local-Brain started it, the queue cannot
# cancel it). The 3D shapes wait until ComfyUI has nothing left, so two big models never end up on the card together;
# when it is still busy after 30 minutes, this pass makes no shapes here (builds still run, the next pass tries again).
$skipShapes = $false
if ($needDrain) {
    Say "Waiting for ComfyUI to finish the work left from the timed-out job before the 3D shapes (30 min at most)" DarkCyan
    if (-not (Wait-ComfyIdle 30)) { $skipShapes = $true; Say "ComfyUI is still busy with other work - no 3D shapes in this pass" Yellow }
}
if ($drew -and -not $skipShapes) { Free-Comfy }
Offer-EarlyBuilds $jobs                                      # Dec 3: kind= / voxel jobs: buildjob.json with their own rules

# ---------- phase 2: 3D shapes ----------
# v32: every shape still to make gets shapejob.json; Local-Brain hands the LAST unclaimed ones to the PCs in shape_nodes
# (the RTX 5060, ~1.5 min a shape), which send back raw.glb. The P40 claims from the front (shape.claim = "p40") and works
# through the rest; when it runs out it waits for the ones a node is making. shape.failed (error, offline, 30 min) = the P40
# makes that one after all.
$shapeBatch = Get-Date -Format 'yyyyMMdd-HHmmss'; $sOrder = 0
$shapeList = @()
foreach ($j in $jobs) {
    if ($skipShapes -or (Test-Path "$($j.Dir)\raw.glb") -or -not (Test-Path "$($j.Dir)\cut.png") -or (Fails $j) -ge 2) { continue }
    $sOrder++; $shapeList += $j
    $sj = [ordered]@{ name = $j.Name; seed = (12345 + 7777 * (RedoN $j)); order = $sOrder; batch = $shapeBatch } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText("$($j.Dir)\shapejob.json", $sj, (New-Object Text.UTF8Encoding($false)))
    # leftovers from an earlier run: a P40 claim, or a node claim that never came back
    $sc = Get-Item "$($j.Dir)\shape.claim" -ErrorAction SilentlyContinue
    if ($sc -and (((Get-Content $sc.FullName -Raw) -notmatch '^\s*\{') -or ((Get-Date) - $sc.LastWriteTime).TotalMinutes -gt 35)) { Remove-Item $sc.FullName -Force -ErrorAction SilentlyContinue }
    Remove-Item "$($j.Dir)\shape.failed" -Force -ErrorAction SilentlyContinue
}
# Nov 18: a job with engine.txt (pixal3d / trellis2 / triposg - Nov 20, shape only, parts\89z_triposg.py) gets its model, texture included, from a PC with that engine
# (Local-Brain parts\89t_shape3d.py). If that fails, engine.fallback is written and the P40 makes a Hunyuan shape as before.
function Engine3D($j) {
    if ((Test-Path "$($j.Dir)\engine.fallback") -or -not (Test-Path "$($j.Dir)\engine.txt")) { return $false }
    return ((Get-Content "$($j.Dir)\engine.txt" -Raw) -match '^\s*(pixal3d|trellis2|triposg)\s*$')
}
function Claim-Shape($j) {
    if ($j.Hero) { return $false }                             # v32c: hero assets get their shape from a faster PC, never the P40
    if (Engine3D $j) { return $false }                         # a 3D engine job: left for the PCs that have the engine
    try { $fs = [IO.File]::Open("$($j.Dir)\shape.claim", 'CreateNew', 'Write'); $b = [Text.Encoding]::ASCII.GetBytes('p40'); $fs.Write($b, 0, $b.Length); $fs.Close(); return $true }
    catch { return $false }
}
$shapeT0 = Get-Date
while ($true) {
    $did = $false; $waitingOn = @()
    foreach ($j in $shapeList) {
        if ((Test-Path "$($j.Dir)\raw.glb") -or (Fails $j) -ge 2) { continue }
        if (Test-Path "$($j.Dir)\shape.failed") {            # a node gave up: take it back for the P40 (a hero asset is offered to the nodes again)
            $why = (Get-Content "$($j.Dir)\shape.failed" -Raw).Trim()
            Say "$($j.Name): the other PC could not make the shape ($why) - $(if ($j.Hero -or (Engine3D $j)) { 'offering it again' } else { 'the P40 makes it' })" Yellow
            # Nov 20: a job that asked for a 3D engine is offered to the engine PCs again (3 tries) instead of silently getting a
            # Hunyuan shape. After 3 tries it is skipped (fails.txt = 2). allow_fallback.txt in its State folder brings back the old fallback.
            if ((Engine3D $j) -and -not $j.Hero) {
                $tf = "$($j.Dir)\engine_tries.txt"; $n = 0; if (Test-Path $tf) { try { $n = [int]((Get-Content $tf -TotalCount 1).Trim()) } catch { $n = 0 } }; $n++; Set-Content $tf $n
                if (Test-Path "$($j.Dir)\allow_fallback.txt") { Set-Content "$($j.Dir)\engine.fallback" "$(Get-Date -Format s)  $why"; Say "  3D engine not available: allow_fallback.txt is set, so this one gets a Hunyuan shape" Yellow }
                elseif ($n -lt 3) { Say "  asked for a 3D engine: offering it to the engine PCs again (try $n of 3), no Hunyuan fallback" Yellow }
                else { Set-Content "$($j.Dir)\fails.txt" 2; Say "  asked for a 3D engine and no PC made it in 3 tries: SKIPPED (put allow_fallback.txt in Queue\State\$($j.Name) to let the P40 make a Hunyuan shape)" Red }
            }
            Remove-Item "$($j.Dir)\shape.claim", "$($j.Dir)\shape.failed" -Force -ErrorAction SilentlyContinue
        }
        if (-not (Claim-Shape $j)) {
            $t = Get-Content "$($j.Dir)\shape.claim" -Raw -ErrorAction SilentlyContinue
            if (($t -and $t.TrimStart().StartsWith('{')) -or $j.Hero -or (Engine3D $j)) { $waitingOn += $j }
            continue
        }
        Say "$($j.Name): 3D shape (Hunyuan, ~12-17 min)" Cyan
        # ComfyUI loads pictures from its own output folder
        New-Item -ItemType Directory -Force -Path "$cOut\queue" | Out-Null
        Copy-Item "$($j.Dir)\cut.png" "$cOut\queue\$($j.Name)_in.png" -Force
        $wf = $wfShape.Replace('__CUT__', "queue/$($j.Name)_in.png [output]").Replace('__NAME__', $j.Name) -replace '"seed": 12345', "`"seed`": $(12345 + 7777 * (RedoN $j))"
        if (Run-Comfy $wf '3D shape') {
            Clear-Retries $j
            $g = Newest "$cOut\3d" "queue_$($j.Name)_*.glb"
            if ($g) { Copy-Item $g.FullName "$($j.Dir)\raw.glb" -Force } else { Say "  3D finished but no .glb found" Red; Add-Fail $j }
        } else { Add-Fail-Or-Retry $j }
        if ($script:EndPass) { return }                        # Dec 8: ComfyUI is down or stuck - the next pass carries on from here
        $did = $true
        break                                                  # look again from the front: nodes may have finished some meanwhile
    }
    if ($did) { continue }
    if (-not $waitingOn.Count) { break }
    if (((Get-Date) - $shapeT0).TotalMinutes -gt 240) { Say "3D shapes: stopped waiting for the other PCs after 4 hours" Yellow; break }
    Finish-Remote-Ready $jobs
    Start-Sleep 15
}
foreach ($j in $shapeList) {
    if (Test-Path "$($j.Dir)\raw.glb") {
        # Nov 22 (audit K6): the shape came: its engine tries and failed-PC list start again from zero (base_storage_locker kept
        # engine_tries = 3 after it was built, so its next engine failure would have skipped it at once)
        Remove-Item "$($j.Dir)\engine_tries.txt", "$($j.Dir)\node_fails.json" -Force -ErrorAction SilentlyContinue
        $t = Get-Content "$($j.Dir)\shape.claim" -Raw -ErrorAction SilentlyContinue
        if ($t -and $t.TrimStart().StartsWith('{')) { try { Say ("$($j.Name): 3D shape made by {0}" -f (($t | ConvertFrom-Json).node)) Green } catch { } }
    }
    Remove-Item "$($j.Dir)\shapejob.json", "$($j.Dir)\shape.claim", "$($j.Dir)\shape.failed" -Force -ErrorAction SilentlyContinue
}
Free-Comfy

# ---------- phase 3: cleanup, game mesh, voxels (Blender, CPU) ----------
# Nov 16 (BLOCK G chat): the Blender steps are in Tools\Build-Chain.ps1, shared with the other PCs. Every asset ready to build
# gets buildjob.json; Local-Brain (parts\89n_blendhelp.py) hands the LAST unclaimed ones to free Neurons with Blender and
# writes their files straight into the asset folder, then remote.built here (or build.failed: this PC builds it after all).
# This PC claims from the front (build.claim = "local") and builds them one by one; at the end it waits for the other PCs.
if (-not $blender) { Say "Blender not found - can't do the build step" Red }
. "$tools\Build-Chain.ps1"
function Claim-Build($j) {
    try { $fs = [IO.File]::Open("$($j.Dir)\build.claim", 'CreateNew', 'Write'); $b = [Text.Encoding]::ASCII.GetBytes('local'); $fs.Write($b, 0, $b.Length); $fs.Close(); return $true }
    catch { return $false }
}
# (Finish-Build moved to the top of the script on Nov 23 so the earlier phases can finish early builds too)
$buildBatch = Get-Date -Format 'yyyyMMdd-HHmmss'; $bOrder = 0; $buildList = @()
foreach ($j in $jobs) {
    if (-not $blender -or (Test-Path "$($j.Dir)\build.done") -or -not (Test-Path "$($j.Dir)\raw.glb") -or (Fails $j) -ge 2) { continue }
    # its back/side views are still to come (Gemini was out, or Local-Brain restarted mid-way): build it next pass with them
    if ($engines.Count -gt 0 -and -not (Test-Path "$($j.Dir)\back.png") -and -not (Test-Path "$($j.Dir)\views.failed")) { Say "$($j.Name): build waits for its back and side views (next pass)" Yellow; continue }
    $st = Get-Style $j; $isChar = (Kind-Char $j ($j.Desc -match '(?i)\b(character|citizen|person|man|woman|kid|npc|figure|clerk)\b')) -and -not $j.Creature
    if ($j.Branch -eq 'voxel') { $st = Voxel-Later $st }       # Dec 3: voxel branch - no cubes in the build, they follow the 6-view paint
    $dest = "$root\Assets\$($j.Set)\$($j.Name)"
    $bOrder++; $buildList += [pscustomobject]@{ J = $j; St = $st; IsChar = $isChar; Dest = $dest }
    $bj = [ordered]@{ name = $j.Name; set = $j.Set; height = $j.Height; vpm = $j.Vpm; creature = [bool]$j.Creature; ischar = [bool]$isChar
                      style = $st.Id; voxels = [bool]$st.Voxels; textured = [bool]$st.Textured; faces = [int]$st.Faces; dest = $dest
                      order = $bOrder; batch = $buildBatch } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText("$($j.Dir)\buildjob.json", $bj, (New-Object Text.UTF8Encoding($false)))
    # leftovers from an earlier run: our own claim (we crashed mid-build) or another PC's claim that never came back
    $bc = Get-Item "$($j.Dir)\build.claim" -ErrorAction SilentlyContinue
    if ($bc -and -not (Test-Path "$($j.Dir)\remote.built") -and (((Get-Content $bc.FullName -Raw) -notmatch '^\s*\{') -or ((Get-Date) - $bc.LastWriteTime).TotalMinutes -gt 150)) { Remove-Item $bc.FullName -Force -ErrorAction SilentlyContinue }
}
$buildT0 = Get-Date
# Nov 20 (owner: "spread out, only double up when every PC is busy"): when other PCs can build, a build waits 90 s for one
# of them before this PC (the hub, which also runs the queue, the panel and the P40) takes it itself
$bhOn = $false
try { $bh = Invoke-RestMethod 'http://127.0.0.1:8190/api/g/blendhelp' -TimeoutSec 10; $bhOn = $bh.on -and @($bh.pcs | Where-Object { $_.state -eq 'ready' }).Count -gt 0 } catch { }
if ($bhOn -and $buildList.Count) { Say "Builds: the other PCs get the first go at each build (90 s), this PC takes what is left" DarkCyan }
while ($buildList.Count) {
    $did = $false; $waitingOn = @()
    foreach ($b in $buildList) {
        $j = $b.J
        if ((Test-Path "$($j.Dir)\build.done") -or (Fails $j) -ge 2) { continue }
        if (Test-Path "$($j.Dir)\remote.built") {             # another PC built it: its files are already in the asset folder
            $by = 'another PC'; try { $by = ((Get-Content "$($j.Dir)\remote.built" -Raw) | ConvertFrom-Json).node } catch { }
            Say "$($j.Name): built on $by" Cyan
            if (Test-Path "$($j.Dir)\remote.log") { $rl = Get-Content "$($j.Dir)\remote.log" -Raw; Add-Content $logF $rl; ($rl -split "`n" | Where-Object { $_ -match '^\s*(h3d_|  )' } | Select-Object -Last 12) | ForEach-Object { Say "    $($_.Trim())" } }
            Finish-Build $j $b.St $b.Dest
            Remove-Item "$($j.Dir)\remote.built", "$($j.Dir)\remote.log" -Force -ErrorAction SilentlyContinue
            continue
        }
        if (Test-Path "$($j.Dir)\build.failed") {            # another PC gave up: build it here
            $why = (Get-Content "$($j.Dir)\build.failed" -Raw).Trim()
            Say "$($j.Name): the other PC could not build it ($why) - building it here" Yellow
            Remove-Item "$($j.Dir)\build.claim", "$($j.Dir)\build.failed" -Force -ErrorAction SilentlyContinue
        }
        $bjf = Get-Item "$($j.Dir)\buildjob.json" -ErrorAction SilentlyContinue
        if ($bhOn -and $bjf -and ((Get-Date) - $bjf.LastWriteTime).TotalSeconds -lt 90 -and -not (Test-Path "$($j.Dir)\build.claim")) { $waitingOn += $j; continue }
        if (-not (Claim-Build $j)) {
            $t = Get-Content "$($j.Dir)\build.claim" -Raw -ErrorAction SilentlyContinue
            if ($t -and $t.TrimStart().StartsWith('{')) { $waitingOn += $j }
            continue
        }
        if (Build-Chain $j $b.St $b.IsChar $b.Dest) { Finish-Build $j $b.St $b.Dest }
        else { Say "  build failed - see Queue-Log.txt" Red; Add-Fail $j }
        $did = $true
        break                                                  # look again from the front: the other PCs may have finished some
    }
    if ($did) { continue }
    if (-not $waitingOn.Count) { break }
    if (((Get-Date) - $buildT0).TotalMinutes -gt 180) {
        Say "Builds: stopped waiting for the other PCs after 3 hours - $($waitingOn.Count) left for the next pass" Yellow
        foreach ($j in $waitingOn) { Remove-Item "$($j.Dir)\build.claim" -Force -ErrorAction SilentlyContinue }
        break
    }
    Voxel-Finish-Tick
    Start-Sleep 15
}
foreach ($b in $buildList) { Remove-Item "$($b.J.Dir)\buildjob.json" -Force -ErrorAction SilentlyContinue
    $t = Get-Content "$($b.J.Dir)\build.claim" -Raw -ErrorAction SilentlyContinue
    if (-not ($t -and $t.TrimStart().StartsWith('{')) -or (Test-Path "$($b.J.Dir)\build.done")) { Remove-Item "$($b.J.Dir)\build.claim" -Force -ErrorAction SilentlyContinue } }

# ---------- summary ----------
$done = @($jobs | Where-Object { Test-Path "$($_.Dir)\build.done" }).Count
Say "=== Finished: $done of $($jobs.Count) assets built ===" Cyan
foreach ($j in $jobs) { if (-not (Test-Path "$($j.Dir)\build.done")) { Say "  not finished: $($j.Name)" Yellow } }
# Dec 3 (voxel 1b): one pass (no -Watch) waits for its voxel assets' paint and cubes; the watch loop finishes them as they come
if (-not $Watch) {
    $t0 = Get-Date; $said = $false
    while (((Get-Date) - $t0).TotalMinutes -lt ($vfMaxMin + $vfCubeMin)) {
        $left = Voxel-Finish $jobs
        if (-not $left) { break }
        if (-not $said) { Say "Voxel finish: waiting for the 6-view paint and the cubes of $left voxel asset(s)" DarkCyan; $said = $true }
        Start-Sleep 60
    }
}
}

# ---------- Blender helper ----------
$blender = Get-ChildItem "$env:ProgramFiles\Blender Foundation" -Recurse -Filter blender.exe -ErrorAction SilentlyContinue |
           Sort-Object FullName -Descending | Select-Object -First 1
# ---------- sharing the CPU ----------
# The build steps (Blender) are the only CPU-heavy part of the queue. So the PC stays usable for other work
# (Unity, for instance): this script and everything it starts run at below-normal priority, and before each
# build step it waits while the CPU is busy with something else. It never waits for ever.
try { (Get-Process -Id $PID).PriorityClass = 'BelowNormal' } catch { }
$cpuBusyAt = 50          # percent of the whole CPU, averaged over a few seconds
$cpuMaxWait = 45         # minutes; after that the step runs anyway
function Cpu-Load {
    $sum = 0; $n = 0
    for ($i = 0; $i -lt 3; $i++) {
        try { $v = (Get-CimInstance Win32_Processor -ErrorAction Stop | Measure-Object LoadPercentage -Average).Average; if ($null -ne $v) { $sum += $v; $n++ } } catch { }
        Start-Sleep -Seconds 2
    }
    if ($n -eq 0) { return 0 }
    return [math]::Round($sum / $n)
}
function Wait-ForCpu {
    $t0 = Get-Date; $said = $false
    while ($true) {
        $load = Cpu-Load
        if ($load -lt $cpuBusyAt) { if ($said) { Say "    CPU is free again ($load%) - carrying on" }; return }
        if (((Get-Date) - $t0).TotalMinutes -ge $cpuMaxWait) { Say "    CPU still busy ($load%) after $cpuMaxWait minutes - going ahead anyway" Yellow; return }
        if (-not $said) { Say "    CPU is busy with something else ($load%) - waiting for it to free up before this build step" Yellow; $said = $true }
        Start-Sleep -Seconds 20
    }
}
function Blend($script, [string[]]$a) {
    Wait-ForCpu
    $out = & $blender.FullName -b --factory-startup --python-exit-code 1 --python "$tools\$script" -- @a 2>&1 | Out-String
    Add-Content $logF $out
    ($out -split "`n" | Where-Object { $_ -match '^h3d_' }) | ForEach-Object { Say "    $($_.Trim())" }
    return ($LASTEXITCODE -eq 0)
}

# ---------- main ----------
if ($Watch) {
    Say "Watching for jobs (Queue\Inbox and Jobs.txt). Create Queue\PAUSED to pause." Cyan
    $pausedSaid = $false
    $me = $PSCommandPath; $myTime = (Get-Item $me).LastWriteTime
    while ($true) {
        # if this script was updated, restart with the new version (only between jobs, never mid-build)
        if ((Get-Item $me).LastWriteTime -ne $myTime) {
            Say "Queue script updated - restarting" Cyan; $mutex.ReleaseMutex()
            Start-Process powershell.exe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$me`" -Watch" -WindowStyle Hidden
            exit
        }
        # Queue\PAUSED pauses the queue; a PAUSED file that starts with "off" counts as not paused (lets Claude, who
        # can write files here but not delete them, resume the queue)
        $pz = (Test-Path "$q\PAUSED") -and -not ((Get-Content "$q\PAUSED" -TotalCount 1 -ErrorAction SilentlyContinue) -match '^\s*off')
        if ($pz) {
            if (-not $pausedSaid) { Say "Paused (Queue\PAUSED exists) - new jobs wait until it's removed." Yellow; $pausedSaid = $true }
            Start-Sleep 60; continue
        }
        $pausedSaid = $false
        # Dec 5: re-tune the step time limits from this install's own history once a day
        # (Tools\queue_timeouts.py writes Queue\estimates.json with ETAs per step x PC x model, and Queue\timeouts.json;
        # your own limits go in Queue\timeouts.user.json, read after it - see Load-Limits)
        if (-not $script:TuneAt -or ((Get-Date) - $script:TuneAt).TotalHours -ge 24) {
            $script:TuneAt = Get-Date
            if (-not $script:Py) { Say "  time limits not re-tuned: no working Python found (install Python 3, or set LOCALAI_PY to its python.exe) - the limits stay as they are" Yellow }
            else {
                try {
                    $pyPre = $script:PyPre; $global:LASTEXITCODE = 0
                    $o = & $script:Py @pyPre "$tools\queue_timeouts.py" $root 2>&1 | Out-String
                    if ($LASTEXITCODE -ne 0) { Say "  could not re-tune the time limits (queue_timeouts.py ended with code $LASTEXITCODE): $(@($o.Trim() -split "`r?`n" | Where-Object { $_.Trim() })[-1])" Yellow }
                    else { Say "  $($o.Trim())" DarkGray }
                } catch { Say "  could not re-tune the time limits: $_" Yellow }
            }
            Load-Limits
        }
        Voxel-Finish-Tick                # Dec 3: voxel assets built earlier get their cubes once their paint is in
        Take-Inbox
        $todo = @(Pending (Read-Jobs))   # @() matters: one job alone comes back as a bare object with no .Count
        $walls = @($todo | Where-Object { $_.Branch -eq 'walls' }); $todo = @($todo | Where-Object { $_.Branch -ne 'walls' })
        if ($walls.Count) { Process-Walls $walls }      # CPU only, quiet unless something changed - not a "queue run"
        if ($todo.Count) { Process-Queue $todo; Say "Waiting for new jobs..." }
        Start-Sleep 60
    }
} else {
    Voxel-Finish-Wait                # Dec 3: nothing new to do - finish the voxel assets still waiting for paint / cubes
    Take-Inbox
    $todo = @(Pending (Read-Jobs))   # @() matters: one job alone comes back as a bare object with no .Count
    $walls = @($todo | Where-Object { $_.Branch -eq 'walls' }); $todo = @($todo | Where-Object { $_.Branch -ne 'walls' })
    if ($walls.Count) { Process-Walls $walls }
    if ($todo.Count) { Process-Queue $todo } elseif (-not $walls.Count) { Say "Nothing to do - every job in Jobs.txt is finished (or failed twice)." Yellow }
    $mutex.ReleaseMutex()
    if (-not $Resume) { Read-Host "Press Enter to close" }
}
