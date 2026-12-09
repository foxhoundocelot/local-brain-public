$ErrorActionPreference = 'Stop'
$f = Join-Path $PSScriptRoot '..\..\Run-Queue.ps1'
$tok = $null; $err = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$tok, [ref]$err)
if ($err.Count) { $err | ForEach-Object { "PARSE ERROR line $($_.Extent.StartLineNumber): $($_.Message)" }; exit 1 }
'parse: ok'
# load only the functions (the script's main code would start the queue)
foreach ($fn in $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $false)) { . ([scriptblock]::Create($fn.Extent.Text)) }
$tmp = Join-Path $env:TEMP ('rqt_' + [guid]::NewGuid().ToString('N').Substring(0, 8)); New-Item -ItemType Directory $tmp | Out-Null
$stateD = "$tmp\State"; $q = $tmp; $root = 'C:\LocalAI'
$neg = 'baked shadows'
function Say($m, $c) { Write-Host "SAY: $m" }
$jobsF = "$tmp\Jobs.txt"
@'
set = KCStoreProps
rprop_drill_box | 0.32 | a retail cardboard box for a cordless power drill, w=0.26 d=0.10 | front | 64 | | | | faces
rprop_screw_bin | 0.12 | a small plastic parts bin full of screws | front | 64 | | | | faces | 0.20x0.30
old_card | 0.5 | a happy toaster | front | 32 | | | card
old_buddy | 0.5 | a little buddy creature | front | 32
rprop_cone | 0.5 | a traffic cone | front | 32
explicit_prop | 0.5 | a creature statue | front | 32 | | | | prop
vox_rock | 1.0 | a mossy rock | front | 32 | | | | voxel
typo_job | 1.0 | a rock | front | 32 | | | | rocks
hero_thing | 1.0 | a hero lamp | front | 32 | | | hero
'@ | Set-Content $jobsF
$jobs = @(Read-Jobs)
$pass = 0; $n = 0
function T($name, $cond) { $script:n++; if ($cond) { $script:pass++; "PASS $name" } else { "FAIL $name" } }
$by = @{}; foreach ($j in $jobs) { $by[$j.Name] = $j }
T 'faces job became 3 sub-jobs (front/side/top)' ((@($jobs | Where-Object { $_.FaceOf -eq 'rprop_drill_box' }).Face -join ',') -eq 'front,side,top')
$fr = $by['rprop_drill_box__front']
T 'faces sub-job: card-like, own State dir, box from w=/d=' ($fr.Card -and $fr.Dir -like '*\State\rprop_drill_box__front' -and $fr.Box.W -eq 0.26 -and $fr.Box.D -eq 0.10 -and $fr.Box.H -eq 0.32)
T 'faces desc has the w=/d= taken out' ($fr.Desc -eq 'a retail cardboard box for a cordless power drill')
$sb = $by['rprop_screw_bin__side']
T '10th field box size 0.20x0.30' ($sb.Box.W -eq 0.20 -and $sb.Box.D -eq 0.30 -and $sb.Box.H -eq 0.12)
T 'old 8th field card -> card (guessed)' ($by['old_card'].Branch -eq 'card' -and $by['old_card'].Card -and $by['old_card'].Why -like 'guessed*')
T 'old buddy -> creature (guessed)' ($by['old_buddy'].Branch -eq 'creature' -and $by['old_buddy'].Creature)
T 'rprop_ name -> prop (guessed)' ($by['rprop_cone'].Branch -eq 'prop' -and $by['rprop_cone'].Why -like '*rprop_*')
T 'explicit prop beats the word creature' ($by['explicit_prop'].Branch -eq 'prop' -and -not $by['explicit_prop'].Creature -and $by['explicit_prop'].Why -eq 'explicit')
T 'explicit voxel' ($by['vox_rock'].Branch -eq 'voxel' -and -not $by['vox_rock'].Card)
T 'unknown 9th field -> guessing, says so' ($by['typo_job'].Branch -eq 'prop' -and $by['typo_job'].Why -like "*'rocks' is not a branch*")
T 'hero still read from the 8th field, not a card' ($by['hero_thing'].Hero -and -not $by['hero_thing'].Card)
$pf = Prep-Picture $fr; $ps = Prep-Picture $by['rprop_drill_box__side']; $pt = Prep-Picture $by['rprop_drill_box__top']
T 'front prompt: dead-on front face, aspect 13:5... w:h' ($pf.Pos -like '*Only the front face*' -and $pf.Pos -like '*aspect 13:16*')
T 'side prompt: right side, d:h = 5:16' ($ps.Pos -like '*Only the right side face*' -and $ps.Pos -like '*aspect 5:16*')
T 'top prompt: w:d = 13:5' ($pt.Pos -like '*Only the top face*' -and $pt.Pos -like '*aspect 13:5*')
T 'all faces of one prop share one seed' ($pf.Seed0 -eq $ps.Seed0 -and $ps.Seed0 -eq $pt.Seed0)
T 'faces prompt is not the anime card prompt' ($pf.Pos -notlike '*anime*' -and $pf.Neg -like '*perspective*')
$pc = Prep-Picture $by['old_card']
T 'card prompt unchanged (anime TCG)' ($pc.Pos -like '*2D anime cartoon illustration for a trading card game*')
"$pass of $n passed"
Remove-Item $tmp -Recurse -Force
