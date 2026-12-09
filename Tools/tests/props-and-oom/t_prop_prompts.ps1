# Dec 8 (report card row 18, props get cartoon bodies): checks the picture prompts Tools\Run-Queue.ps1 makes for props.
# Loads only Kind-Char, Get-Style and Prep-Picture out of Run-Queue.ps1 (the queue itself never starts).
#   powershell -NoProfile -ExecutionPolicy Bypass -File Tools\tests\props-and-oom\t_prop_prompts.ps1      exit 0 = all passed
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$rq = Join-Path $root 'Tools\Run-Queue.ps1'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($rq, [ref]$null, [ref]$null)
$want = @('Kind-Char', 'Get-Style', 'Prep-Picture')
foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) {
    if ($f.Name -in $want) { . ([scriptblock]::Create($f.Extent.Text)) }
}
$negLine = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and $n.Left.Extent.Text -eq '$neg' }, $true) | Select-Object -First 1
. ([scriptblock]::Create($negLine.Extent.Text))
$jobKinds = @('person', 'prop', 'vehicle', 'statue', 'monument', 'building', 'sign', 'tree', 'animal')
$q = Join-Path $root 'Queue'
if (-not (Test-Path "$q\styles.json")) { $q = 'C:\LocalAI\Queue' }     # styles.json may not be in git: use the live one (read only)
function Say($m, $c) { }
function Note($j) { '' }
function RedoN($j) { 0 }
function Ratio($a, $b) { '1:1' }

$script:fails = 0
function Check($what, [bool]$ok) { if ($ok) { Write-Host "PASS  $what" } else { Write-Host "FAIL  $what" -ForegroundColor Red; $script:fails++ } }
function Job($name, $desc, $branch = 'prop', $style = '', $kind = '') {
    [pscustomobject]@{ Name = $name; Desc = $desc; View = 'front'; Set = 'KC'; Style = $style; Branch = $branch; Kind = $kind
                       Creature = ($branch -eq 'creature'); Card = ($branch -eq 'card'); Face = ''; FaceOf = ''; Box = $null; Dir = $env:TEMP }
}
$stove = 'a kitchen stove with four black burners on top, a white enamel body, stylized cartoon game prop, an ordinary inanimate object with no face, no eyes and no arms, chunky slightly rounded toy-like proportions, thick simple solid shapes, flat even colours, no shading, no text, no logos, no brand names'

# 1. the "kid bed" went down the character road (A-pose prompt)
$p = Prep-Picture (Job 'prop_kid_bed' 'a single kid bed with a blue blanket and a wooden frame')
Check 'kid bed: not a character' (-not $p.IsChar)
Check 'kid bed: no A-pose words' ($p.Pos -notmatch 'A-pose')
Check 'kid bed: "people" stays in the negatives' ($p.Neg -match '\bpeople\b')
$p = Prep-Picture (Job 'npc_kid' 'a kid character in a red hoodie' 'prop')
Check 'a kid character is still a character' ($p.IsChar -and $p.Pos -match 'A-pose')

# 2. the "no face, no eyes and no arms" phrase leaves the prompt and goes to the negatives
$p = Prep-Picture (Job 'prop_stove' $stove)
Check 'stove: prompt no longer names face / eyes / arms' ($p.Pos -notmatch '(?i)\b(face|eyes|arms)\b')
Check 'stove: no "toy-like"' ($p.Pos -notmatch '(?i)toy-like')
Check 'stove: lifeless object line added' ($p.Pos -match 'plain lifeless thing')
Check 'stove: negatives carry face, eyes, arms, mascot' ($p.Neg -match '\bface\b' -and $p.Neg -match '\beyes\b' -and $p.Neg -match '\barms\b' -and $p.Neg -match 'mascot')
Check 'stove: the description still reaches the prompt' ($p.Pos -match 'four black burners')

# 3. words the description really uses stay out of the negatives
$p = Prep-Picture (Job 'prop_table' 'a wooden kitchen table with four thick legs')
Check 'table with legs: "legs" not banned' ($p.Neg -notmatch 'legs')
$p = Prep-Picture (Job 'prop_stool' 'a wooden stool with no face, but four short legs')
Check '"no face, but four legs": legs kept, face banned' ($p.Neg -notmatch 'legs' -and $p.Neg -match '\bface\b')
$p = Prep-Picture (Job 'prop_backpack' "a kid's backpack with a yellow zip")
Check "kid's backpack: not a character" (-not $p.IsChar -and $p.Pos -notmatch 'A-pose')
$p = Prep-Picture (Job 'prop_cp_foot_webbed_duck' 'duck foot: three toes joined by a thick webbing. Just the duck foot on its own, no body, no head, no animal attached' 'prop')
Check 'duck foot prop: "feet" not banned' ($p.Neg -notmatch '\bfeet\b')

# 4. the figurine wording in the clerk-look style becomes a model render for props only
$p = Prep-Picture (Job 'prop_towel_rack' 'a chrome towel rack with a folded green towel' 'prop' 'buddies_world')
Check 'buddies_world prop: no "figurine" in the prompt' ($p.Pos -notmatch '(?i)figurine')
$p = Prep-Picture (Job 'npc_clerk' 'a store clerk person in an apron' 'prop' 'buddies_people')
Check 'people keep their own wording (A-pose)' ($p.Pos -match 'A-pose')

# 5. creatures and cards are untouched
$c = 'a little fire creature with big eyes and stubby arms'
$p = Prep-Picture (Job 'buddy_x' $c 'creature' 'buddies')
Check 'creature: keeps eyes and arms in the prompt' ($p.Pos -match 'big eyes' -and $p.Pos -match 'stubby arms')
Check 'creature: no prop body negatives' ($p.Neg -notmatch 'living object')
$p = Prep-Picture (Job 'card_x' 'a toaster' 'card')
Check 'card art: untouched (still has its anime face line)' ($p.Pos -match 'anime face')

# 6. kind=animal / vehicle props
$p = Prep-Picture (Job 'bird_seagull' 'a seagull flying with wings spread' 'prop' '' 'animal')
Check 'kind=animal is not a character' (-not $p.IsChar)
Check 'kind=animal keeps its eyes and feet (no body negatives)' ($p.Neg -notmatch 'living object')
$p = Prep-Picture (Job 'prop_statue' 'a bronze statue of a knight' 'prop' '' 'statue')
Check 'kind=statue keeps its face and arms (no body negatives)' ($p.Neg -notmatch 'living object')
$p = Prep-Picture (Job 'prop_car' 'a small red hatchback car' 'prop' '' 'vehicle')
Check 'kind=vehicle gets the object tuning' ($p.Neg -match 'living object')

Write-Host ''
if ($script:fails) { Write-Host "$script:fails FAILED" -ForegroundColor Red; exit 1 } else { Write-Host 'ALL PASSED' -ForegroundColor Green; exit 0 }
