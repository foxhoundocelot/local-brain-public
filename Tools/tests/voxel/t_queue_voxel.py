# Voxel pipeline phase 1b part B (Dec 3): Tools\Run-Queue.ps1's new queue rules, run for real by PowerShell in a temp folder
# (no GPU, no ComfyUI, no Local-Brain). Like Tools\tests\pipeline-step13\t_step13.py: the functions are cut out of this
# checkout's Run-Queue.ps1 and run with stand-ins for Say / Check-Picture / Paint-Auto. vox_finish.py runs for real with
# this Python (give it a Python with numpy + scipy + pillow, e.g. the voxfinish venv).
#   Q1 options from the 10th field (kind= / yaw=), unknown ones noted, walls paths left alone; voxel branch 16/m by default
#   Q2 kind decides "character" (Kind-Char); without kind the old words do
#   Q3 picture prompt: statue keeps its pedestal, kind=prop has no A-pose, a man without kind still gets it
#   Q4 the "(2 of 3)" retry message uses pictries.txt
#   Q5 Finish-Build: voxel branch keeps _game.glb for the painter; kind=statue moves an early build's rig files away
#   Q6 Offer-EarlyBuilds writes buildjob.json with the job's own rules (no rig, no cubes) and skips jobs that have one
#   Q7 Voxel-Finish: waits for the paint, asks for cubes from the painted model, finishes (vox_finish, pack, nonvoxel, vox.done)
#   Q8 UNPAINTED after 45 min free to paint with the painter idle (3 h at most) / mv.fails 2 / paint off, written in info.txt and the QA block; a QA FAIL is not a failed job
#   Q9 a failed cube job is asked again once, then vox.failed; a rebuild starts the voxel finish again
#   Q11 a voxel job built before the voxel finish (models already moved, cubes there) is marked done, not re-made
#   Q12 a one-pass run with jobs pending does not block on the voxel finish
#   Q10 Run-Queue.ps1 and Build-Chain.ps1 parse; test switches and the live mutex line are there
# Run: <python with numpy> Tools\tests\voxel\t_queue_voxel.py
import os, sys, re, shutil, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, '..', '..'))
FIX = os.path.join(HERE, 'fixtures')
RQ = open(os.path.join(TOOLS, 'Run-Queue.ps1'), encoding='utf-8-sig').read().replace('\r\n', '\n')
LINES = RQ.split('\n')


def fn(name):
    """the text of one function of Run-Queue.ps1 (one line, or up to the first '}' at the start of a line)"""
    for i, l in enumerate(LINES):
        if re.match(r'function %s\b' % re.escape(name), l):
            if l.count('{') and l.count('{') == l.count('}'): return l
            out = [l]
            for k in LINES[i + 1:]:
                out.append(k)
                if k == '}': return '\n'.join(out)
    raise SystemExit('Run-Queue.ps1 has no function %s' % name)


def line(start):
    for l in LINES:
        if l.startswith(start): return l
    raise SystemExit('Run-Queue.ps1 has no line starting %r' % start)


FUNCS = ['Faces-Box', 'Ratio', 'Read-JobOpts', 'Kind-Char', 'Read-Jobs', 'Get-Style', 'Fails', 'Add-Fail', 'RedoN', 'Note',
         'Prep-Picture', 'Check-Cut', 'Finish-Build', 'Voxel-Later', 'VF-Kind', 'VF-State', 'VF-Save', 'VF-AskCubes',
         'VF-Finish', 'Voxel-Finish', 'Offer-EarlyBuilds', 'Pending', 'Voxel-Finish-Tick', 'Voxel-Finish-Wait']

TESTS = r'''
$ErrorActionPreference = 'Continue'
function T($name, $cond, $extra = '') { if ($cond) { "PASS $name" } else { "FAIL $name  [$extra]" } }
function Said($rx) { [bool](@($script:said | Where-Object { $_ -match $rx }).Count) }
function Touch($p, $mins = 0) { New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; Set-Content $p 'x'; (Get-Item $p).LastWriteTime = (Get-Date).AddMinutes(-$mins) }
function Job($n) { (Read-Jobs) | Where-Object { $_.Name -eq $n } | Select-Object -First 1 }
@'
set = VCT
vc_hearse | 4.4 | a black 1980s hearse | | | | | | voxel | kind=vehicle | yaw=270
vc_statue | 3 | a bronze statue of the town founder, a man in a long coat on a grey stone pedestal | | | | | | voxel | kind=statue
vc_man | 1.75 | a man in a blue shirt | | | | | | prop
vc_person | 1.75 | a lamp post | | | | | | prop | kind=person
vc_bench | 1 | a park bench | | 32 | | | | voxel | kind=prop | colour=red | yaw=45
vc_walls | 1 | town walls | | | | | | walls | C:\x\plan_a.json | C:\x\style_a.json
vc_kiosk | 2.4 | a neon kiosk | | | | | | voxel | kind=kiosk
vc_busy | 1 | a crate | | | | | | voxel | kind=prop
vc_claim | 1 | a box | | | | | | voxel | kind=prop
'@ | Set-Content $jobsF

# ---- Q1 options
$h = Job 'vc_hearse'; $s = Job 'vc_statue'; $b = Job 'vc_bench'; $m = Job 'vc_man'; $w = Job 'vc_walls'; $k = Job 'vc_kiosk'
T 'Q1 kind= and yaw= read (hearse vehicle / 270, voxel, 16 per metre)' ($h.Kind -eq 'vehicle' -and $h.Yaw -eq '270' -and $h.Branch -eq 'voxel' -and $h.Vpm -eq 16) "$($h.Kind) $($h.Yaw) $($h.Vpm)"
T 'Q1 statue: kind statue, 16 per metre' ($s.Kind -eq 'statue' -and $s.Vpm -eq 16)
T 'Q1 a density in field 5 still wins (bench 32)' ($b.Vpm -eq 32) $b.Vpm
T 'Q1 unknown option and a bad yaw are noted, not used' ($b.Why -match "option 'colour' is not known" -and $b.Why -match "yaw '45' ignored" -and $b.Yaw -eq '') $b.Why
T 'Q1 no options: kind empty, other branches 32 per metre' ($m.Kind -eq '' -and $m.Vpm -eq 32) "$($m.Kind) $($m.Vpm)"
T 'Q1 walls fields 10 and 11 (paths, no =) are not options' ($w.Kind -eq '' -and $w.Why -notmatch 'not known') $w.Why
T 'Q1 a kind vox_finish does not know is kept and noted' ($k.Kind -eq 'kiosk' -and $k.Why -match 'finished as a prop' -and (VF-Kind $k) -eq 'prop') $k.Why

# ---- Q2 character
$rx = '(?i)\b(character|citizen|person|man|woman|kid|people|npc|figure|clerk)\b'
T 'Q2 kind=statue: "a man in a long coat" is not a character' (-not (Kind-Char $s ($s.Desc -match $rx)))
T 'Q2 no kind: "a man" is a character (as before)' (Kind-Char $m ($m.Desc -match $rx))
T 'Q2 kind=person: a character whatever the words' (Kind-Char (Job 'vc_person') ((Job 'vc_person').Desc -match $rx))

# ---- Q3 prompts
$ps = Prep-Picture $s; $pm = Prep-Picture $m; $ph = Prep-Picture $h
T 'Q3 statue: pedestal and display stand out of the negatives' ($ps.Neg -notmatch 'pedestal|display stand' -and $ph.Neg -match 'pedestal, display stand') $ps.Neg
T 'Q3 statue: "no pedestal" out of the picture prompt' ($ps.Pos -notmatch 'no pedestal' -and $ph.Pos -match 'no pedestal') ''
T 'Q3 statue: no A-pose, picture check as a prop' (-not $ps.IsChar -and $ps.Pos -notmatch 'A-pose') ''
T 'Q3 a man without kind still gets the A-pose (unchanged)' ($pm.IsChar -and $pm.Pos -match 'A-pose') ''

# ---- Q4 retry message
function Check-Picture($path, $kind, $view) { $script:chkKind = $kind; [pscustomobject]@{ checked = $true; ok = $false; failed = @('bad'); notes = 'n'; by = 't' } }
New-Item -ItemType Directory -Force -Path $s.Dir | Out-Null
Touch "$($s.Dir)\cut.png"; $script:said = @()
$r = Check-Cut $s $ps 0
T 'Q4 first redraw says (2 of 3); statue checked as a prop' ($r -eq 'redraw' -and (Said '\(2 of 3\)') -and $script:chkKind -eq 'prop') ($script:said -join ' / ')
Touch "$($s.Dir)\cut.png"; Set-Content "$($s.Dir)\pictries.txt" '1'; $script:said = @()
$r = Check-Cut $s $ps 0
T 'Q4 with pictries.txt = 1 it says (3 of 3) and keeps rejected_2.png' ((Said '\(3 of 3\)') -and (Test-Path "$($s.Dir)\rejected_2.png")) ($script:said -join ' / ')
Remove-Item $s.Dir -Recurse -Force

# ---- Q5 Finish-Build
$dest = "$root\Assets\VCT\vc_statue"
foreach ($f in 'vc_statue_game.glb', 'vc_statue_organic.glb', 'vc_statue_rigged.fbx', 'vc_statue_organic_rigged.glb') { Touch "$dest\$f" }
Touch "$($s.Dir)\cut.png"; Touch "$($s.Dir)\vox.done"; Set-Content "$($s.Dir)\build.claim" '{"node":"PC2"}'; Touch "$($s.Dir)\buildjob.json"; $script:said = @()
Finish-Build $s (Get-Style $s) $dest
T 'Q5 voxel branch: _game.glb stays for the painter' (Test-Path "$dest\vc_statue_game.glb")
T 'Q5 kind=statue: rig and _organic files moved to old\notchar' (-not (Test-Path "$dest\vc_statue_organic.glb") -and -not (Test-Path "$dest\vc_statue_rigged.fbx") -and (Test-Path "$($s.Dir)\old\notchar\vc_statue_organic.glb"))
T 'Q5 build.claim and buildjob.json cleared once built (else the painter never takes an early build)' (-not (Test-Path "$($s.Dir)\build.claim") -and -not (Test-Path "$($s.Dir)\buildjob.json"))
T 'Q5 info.txt says the kind; build.done written; old vox.done cleared' ((Get-Content "$dest\info.txt" -Raw) -match 'Kind: statue' -and (Test-Path "$($s.Dir)\build.done") -and -not (Test-Path "$($s.Dir)\vox.done"))

# ---- Q6 early builds
Touch "$($h.Dir)\back.png"; Touch "$($m.Dir)\back.png"; Touch "$($b.Dir)\views.failed"; Touch "$($b.Dir)\build.claim"
Offer-EarlyBuilds (Read-Jobs)
$bj = Get-Content "$($h.Dir)\buildjob.json" -Raw | ConvertFrom-Json
T 'Q6 hearse offered early: no rig, no cubes, 16 per metre' ($bj.ischar -eq $false -and $bj.voxels -eq $false -and $bj.vpm -eq 16) ($bj | ConvertTo-Json -Compress)
T 'Q6 a job without kind (vc_man) is left to Local-Brain' (-not (Test-Path "$($m.Dir)\buildjob.json"))
T 'Q6 a job another PC has claimed is left alone' (-not (Test-Path "$($b.Dir)\buildjob.json"))
T 'Q6 a built job is not offered again (statue has build.done)' (-not (Test-Path "$($s.Dir)\buildjob.json"))
Remove-Item "$($h.Dir)\buildjob.json", "$($b.Dir)\build.claim" -Force

# ---- Q7 voxel finish, painted
$script:auto = $true; $script:busy = $false
function Paint-State { [pscustomobject]@{ auto = $script:auto; busy = $script:busy } }
$hd = "$root\Assets\VCT\vc_hearse"; Touch "$hd\vc_hearse_game.glb"; Touch "$hd\vc_hearse_cut.png"; Touch "$($h.Dir)\cut.png"
Set-Content "$hd\info.txt" 'vc_hearse test'
Touch "$($h.Dir)\build.done" 10
$left = Voxel-Finish (Read-Jobs)
T 'Q7 no paint yet: waits, asks nothing' ($left -ge 1 -and -not (Get-ChildItem "$root\Claude-Tasks\in" -Filter 'vf-vc_hearse-*')) $left
Touch "$($h.Dir)\mv.done" 2; $script:said = @()
[void](Voxel-Finish (Read-Jobs))
$req = Get-ChildItem "$root\Claude-Tasks\in" -Filter 'vf-vc_hearse-*.json' | Select-Object -First 1
$rq = if ($req) { Get-Content $req.FullName -Raw | ConvertFrom-Json } else { $null }
T 'Q7 paint done: a Blender script job for h3d_voxelize_sj.py from the painted _game.glb, tex' ($rq -and $rq.tool -eq 'blendjob' -and $rq.script -eq 'h3d_voxelize_sj.py' -and
  ($rq.jobs[0].args -join ' ') -eq 'vc_hearse_game.glb vc_hearse_voxels_16.glb 16 tex cut.png' -and $rq.jobs[0].inputs[0] -like '*vc_hearse_game.glb') ($rq | ConvertTo-Json -Depth 5 -Compress)
T 'Q7 the log says cubes from the painted model' (Said 'cubes from the painted model') ($script:said -join ' / ')
$vs = Get-Content "$($h.Dir)\voxfinish.json" -Raw | ConvertFrom-Json
T 'Q7 state: cubes, painted' ($vs.state -eq 'cubes' -and -not $vs.unpainted)
New-Item -ItemType Directory -Force -Path "$($h.Dir)\cubes\vc_hearse" | Out-Null
Copy-Item "$fix\hearse_voxels_16.vox" "$($h.Dir)\cubes\vc_hearse\vc_hearse_voxels_16.vox"; $script:said = @()
$left = Voxel-Finish @($h)
$pack = "$root\Assets\_VoxelPacks\VCT_HD"
T 'Q7 finished: vox.done, nothing left' ((Test-Path "$($h.Dir)\vox.done") -and $left -eq 0) ($script:said -join ' / ')
T 'Q7 pack model in Assets\_VoxelPacks\VCT_HD with its QA block' ((Test-Path "$pack\vox\vc_hearse.vox") -and ((Get-Content "$pack\QA_summary.txt" -Raw) -match 'vc_hearse vehicle'))
$rep = Get-Content "$($h.Dir)\vox_finish.json" -Raw | ConvertFrom-Json
T 'Q7 vox_finish ran with yaw 270 from the job, kind vehicle' ($rep.yaw -eq 270 -and $rep.kind -eq 'vehicle') "$($rep.yaw) $($rep.kind)"
T 'Q7 cubes in the asset folder, _game.glb moved to old\nonvoxel' ((Test-Path "$hd\vc_hearse_voxels_16.vox") -and -not (Test-Path "$hd\vc_hearse_game.glb") -and (Test-Path "$($h.Dir)\old\nonvoxel\vc_hearse_game.glb"))
T 'Q7 info.txt: painted cubes + QA line' ((Get-Content "$hd\info.txt" -Raw) -match 'cubes from the painted model' -and (Get-Content "$hd\info.txt" -Raw) -match 'vox_finish: QA (PASS|FAIL)')

# ---- Q8 UNPAINTED
$sd = "$root\Assets\VCT\vc_statue"; Touch "$($s.Dir)\build.done" 50; Set-Content "$sd\info.txt" 'vc_statue test'; $script:said = @()
[void](Voxel-Finish (Read-Jobs))
$ss = Get-Content "$($s.Dir)\voxfinish.json" -Raw | ConvertFrom-Json
T 'Q8 no paint 45 minutes after it was free to paint: UNPAINTED, cubes asked anyway' ($ss.unpainted -and $ss.why -match '45 minutes' -and $ss.state -eq 'cubes' -and (Said 'UNPAINTED')) ($script:said -join ' / ')
New-Item -ItemType Directory -Force -Path "$($s.Dir)\cubes\vc_statue" | Out-Null
Copy-Item "$fix\hearse_voxels_16.vox" "$($s.Dir)\cubes\vc_statue\vc_statue_voxels_16.vox"
[void](Voxel-Finish @($s))
$qs = Get-Content "$pack\QA_summary.txt" -Raw
T 'Q8 UNPAINTED in the QA block and info.txt; a QA FAIL still ends in vox.done' ((Test-Path "$($s.Dir)\vox.done") -and $qs -match 'UNPAINTED' -and (Get-Content "$sd\info.txt" -Raw) -match 'UNPAINTED') ''
$sdone = Get-Content "$($s.Dir)\vox.done" -Raw
T 'Q8 statue went through vox_finish as a monument' ($sdone -match 'QA (PASS|FAIL)' -and ((Get-Content "$($s.Dir)\vox_finish.json" -Raw | ConvertFrom-Json).kind -eq 'statue')) $sdone
Touch "$($b.Dir)\build.done" 1; Set-Content "$($b.Dir)\mv.fails" '2'; Touch "$root\Assets\VCT\vc_bench\vc_bench_game.glb"; $script:said = @()
[void](Voxel-Finish @($b))
$bs = Get-Content "$($b.Dir)\voxfinish.json" -Raw | ConvertFrom-Json
T 'Q8 mv.fails 2: UNPAINTED at once' ($bs.unpainted -and $bs.why -match 'failed twice') $bs.why
$kd = Job 'vc_kiosk'; Touch "$($kd.Dir)\build.done" 1; Touch "$root\Assets\VCT\vc_kiosk\vc_kiosk_game.glb"; $script:auto = $false
[void](Voxel-Finish @($kd))
$ks = Get-Content "$($kd.Dir)\voxfinish.json" -Raw | ConvertFrom-Json
T 'Q8 paint switched off in Local-Brain: UNPAINTED at once' ($ks.unpainted -and $ks.why -match 'switched off') $ks.why
$script:auto = $true
# a busy painter (working through a batch) is not "no paint"; 3 hours is the end in any case
$bu = Job 'vc_busy'; Touch "$($bu.Dir)\build.done" 50; Touch "$root\Assets\VCT\vc_busy\vc_busy_game.glb"; $script:busy = $true
[void](Voxel-Finish @($bu))
$bus = Get-Content "$($bu.Dir)\voxfinish.json" -Raw -EA SilentlyContinue | ConvertFrom-Json
T 'Q8 painter busy with other assets: still waiting after 50 minutes' (-not (Get-ChildItem "$root\Claude-Tasks\in" -Filter 'vf-vc_busy-*') -and -not $bus.unpainted) ''
Remove-Item "$($bu.Dir)\voxfinish.json" -EA SilentlyContinue; Touch "$($bu.Dir)\build.done" 200
[void](Voxel-Finish @($bu))
$bus = Get-Content "$($bu.Dir)\voxfinish.json" -Raw | ConvertFrom-Json
T 'Q8 ... but 3 hours after the build it is UNPAINTED even with the painter busy' ($bus.unpainted -and $bus.why -match '180 minutes') $bus.why
$script:busy = $false
$cl = Job 'vc_claim'; Touch "$($cl.Dir)\build.done" 50; Touch "$($cl.Dir)\build.claim"; Touch "$root\Assets\VCT\vc_claim\vc_claim_game.glb"
$script:said = @(); [void](Voxel-Finish @($cl))
$cls = Get-Content "$($cl.Dir)\voxfinish.json" -Raw | ConvertFrom-Json
T 'Q8 a build.claim left by an early build is cleared (the painter skips claimed assets)' (-not (Test-Path "$($cl.Dir)\build.claim") -and (Said 'stale build.claim cleared')) ($script:said -join ' / ')
T 'Q8 ... and the 45 minutes start then, not at build.done' ($cls.free -and ((Get-Date) - [datetime]$cls.free).TotalMinutes -lt 5 -and -not $cls.unpainted -and -not (Get-ChildItem "$root\Claude-Tasks\in" -Filter 'vf-vc_claim-*')) "$($cls.free)"
New-Item -ItemType Directory -Force -Path "$($b.Dir)\cubes\vc_bench" | Out-Null
Copy-Item "$fix\hearse_voxels_16.vox" "$($b.Dir)\cubes\vc_bench\vc_bench_voxels_32.vox"
[void](Voxel-Finish @($b))
T 'Q8 a 32 per metre job gets its cubes but no vox_finish (16 only for now)' ((Test-Path "$($b.Dir)\vox.done") -and (Get-Content "$($b.Dir)\vox.done" -Raw) -match '16 per metre only')

# ---- Q9 failed cube job, rebuild
New-Item -ItemType Directory -Force -Path "$($kd.Dir)\cubes\vc_kiosk" | Out-Null; Set-Content "$($kd.Dir)\cubes\vc_kiosk\_job.log" 'exit 1'
$script:said = @(); [void](Voxel-Finish @($kd))
$ks = Get-Content "$($kd.Dir)\voxfinish.json" -Raw | ConvertFrom-Json
T 'Q9 a cube job without a .vox is asked again once' ($ks.tries -eq 1 -and $ks.state -eq 'cubes' -and (Said 'asking for the cubes again') -and -not (Test-Path "$($kd.Dir)\cubes\vc_kiosk\_job.log")) ($script:said -join ' / ')
New-Item -ItemType Directory -Force -Path "$($kd.Dir)\cubes\vc_kiosk" | Out-Null; Set-Content "$($kd.Dir)\cubes\vc_kiosk\_job.log" 'exit 1'
$left = Voxel-Finish @($kd)
T 'Q9 second failure: vox.failed, not open any more' ((Test-Path "$($kd.Dir)\vox.failed") -and $left -eq 0)
Remove-Item "$($kd.Dir)\vox.failed"; Touch "$($kd.Dir)\build.done" 0
$st = VF-State $kd (Get-Item "$($kd.Dir)\build.done")
T 'Q9 a new build.done starts the voxel finish from the paint again' ($st.state -eq 'paint' -and $st.tries -eq 0)
# ---- Q11 old voxel builds
Add-Content $jobsF 'vc_old | 1 | an old crate | | | | | | voxel'
Add-Content $jobsF 'vc_gone | 1 | a lost crate | | | | | | voxel'
$o = Job 'vc_old'; $g = Job 'vc_gone'
Touch "$($o.Dir)\build.done" 600; Touch "$root\Assets\VCT\vc_old\vc_old_voxels_16.vox"; Touch "$($o.Dir)\old\nonvoxel\vc_old_game.glb"
Touch "$($g.Dir)\build.done" 600
$n0 = @(Get-ChildItem "$root\Claude-Tasks\in").Count; $script:said = @()
[void](Voxel-Finish @($o, $g))
T 'Q11 built before the voxel finish: vox.done, no cube job, nothing said' ((Test-Path "$($o.Dir)\vox.done") -and @(Get-ChildItem "$root\Claude-Tasks\in").Count -eq $n0 -and -not (Said 'vc_old')) ($script:said -join ' / ')
T 'Q11 no _game.glb and no cubes: vox.failed with a reason' ((Test-Path "$($g.Dir)\vox.failed") -and (Said 'vc_gone.*no vc_gone_game.glb'))
# ---- Q12 one pass with nothing new: waits only when no job is pending
$t = Measure-Command { Voxel-Finish-Wait }
T 'Q12 one pass with jobs still pending does not block on the voxel finish' ($t.TotalSeconds -lt 30) $t.TotalSeconds
'DONE'
'''


def main():
    tmp = tempfile.mkdtemp(prefix='tqv_')
    R = []
    def ok(name, cond, extra=''):
        R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
    try:
        # ---- Q10 static checks
        ok('Q10 Run-Queue keeps the live mutex line (so the merge with the live copy is clean)',
           "$mxName = if ($env:LOCALAI_QUEUE_TEST) { 'Global\\LocalAI-AssetQueue-test' } else { 'Global\\LocalAI-AssetQueue' }" in RQ)
        ok('Q10 test pass: own job list, log, inbox, scripts beside the file', 'LOCALAI_QUEUE_JOBS' in RQ and 'Queue-Log-test.txt' in RQ and '$tools = $PSScriptRoot' in RQ)
        ok('Q10 Kind-Char in the picture prompt, the picture check, the views and the build', RQ.count('Kind-Char $j') >= 5, RQ.count('Kind-Char $j'))
        ok('Q10 the build of the voxel branch makes no cubes (Voxel-Later in phase 3)', "if ($j.Branch -eq 'voxel') { $st = Voxel-Later $st }" in RQ)
        ok('Q10 watch loop, one pass and the waits call the voxel finish', RQ.count('Voxel-Finish-Tick') >= 5 and '    Voxel-Finish-Wait ' in RQ, RQ.count('Voxel-Finish-Tick'))
        for f in ('Run-Queue.ps1', 'Build-Chain.ps1'):
            ps = "$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e); $e.Count; $e | ForEach-Object { $_.Message + ' line ' + $_.Extent.StartLineNumber }" % os.path.join(TOOLS, f)
            r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=120)
            ok('Q10 %s parses with no errors' % f, r.stdout.strip().split('\n')[0].strip() == '0', r.stdout.strip()[:300] + r.stderr[:200])
        ok('Q10 h3d_voxelize_sj.py runs h3d_voxelize.py unchanged', "run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'h3d_voxelize.py')"
           in open(os.path.join(TOOLS, 'h3d_voxelize_sj.py'), encoding='utf-8').read())

        # ---- Q1-Q9 in PowerShell
        root = os.path.join(tmp, 'root')
        for d in ('Queue\\State', 'Claude-Tasks\\in', 'Claude-Tasks\\out', 'Assets'):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        pre = ["$root = '%s'" % root, "$q = \"$root\\Queue\"", "$stateD = \"$q\\State\"", "$jobsF = \"$q\\Jobs.txt\"",
               "$logF = \"$q\\Queue-Log.txt\"", "$tools = '%s'" % TOOLS, "$fix = '%s'" % FIX,
               "$vfPy = '%s'" % sys.executable, '$vfWaitMin = 45; $vfMaxMin = 180; $vfCubeMin = 75', "$script:said = @()", '$script:vfLast = [datetime]::MinValue',
               "function Say($m, $c = 'Gray') { Add-Content $logF $m; $script:said += ,$m }",
               line('$jobKinds = '), line('$neg = ')]
        script = '\n'.join(pre + [fn(n) for n in FUNCS]) + '\n' + TESTS
        p = os.path.join(tmp, 't.ps1')
        with open(p, 'w', encoding='utf-8-sig') as f: f.write(script)
        r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', p], capture_output=True, text=True, timeout=600)
        out = r.stdout.replace('\r', '')
        for l in out.split('\n'):
            if l.startswith('PASS ') or l.startswith('FAIL '):
                R.append(l.startswith('PASS ')); print(l)
        ok('PowerShell part ran to the end', 'DONE' in out, (r.stderr or '')[-1500:])
        if not all(R):
            print('--- queue log ---'); lf = os.path.join(root, 'Queue', 'Queue-Log.txt')
            if os.path.isfile(lf): print(open(lf, encoding='utf-8', errors='replace').read()[-3000:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n%d/%d passed' % (sum(R), len(R)))
    return 0 if all(R) else 1


if __name__ == '__main__':
    sys.exit(main())
