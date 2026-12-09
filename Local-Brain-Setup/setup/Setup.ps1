# Setup.ps1 - the Local-Brain installer window (block E5). Started by Setup.bat. Scans without admin, asks one question
# ("what should this PC be?"), then runs the matching install script as admin (one prompt, listed before it appears).
param([switch]$Test)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
. (Join-Path $PSScriptRoot 'Scan.ps1'); . (Join-Path $PSScriptRoot 'Helpers.ps1')
$Here = Split-Path -Parent $PSScriptRoot

$f = New-Object Windows.Forms.Form
$f.Text = 'Local-Brain setup'; $f.Size = New-Object Drawing.Size(760, 830); $f.StartPosition = 'CenterScreen'; $f.Font = New-Object Drawing.Font('Segoe UI', 10)
$f.BackColor = [Drawing.Color]::FromArgb(22, 27, 34); $f.ForeColor = [Drawing.Color]::FromArgb(230, 237, 243)
$ico = Join-Path $Here 'payload\Panel\panel.ico'; if (Test-Path $ico) { $f.Icon = New-Object Drawing.Icon($ico) }
function L($t, $x, $y, $w = 700, $h = 24, $bold = $false) { $l = New-Object Windows.Forms.Label; $l.Text = $t; $l.Location = New-Object Drawing.Point($x, $y); $l.Size = New-Object Drawing.Size($w, $h)
    if ($bold) { $l.Font = New-Object Drawing.Font('Segoe UI', 11, [Drawing.FontStyle]::Bold) }; $f.Controls.Add($l); $l }
# Dec 4: was 'R', but r is PowerShell's alias for Invoke-History and an alias wins over a function, so no choice was ever shown
function Add-LBRadio($t, $x, $y, $w = 680) { $r = New-Object Windows.Forms.RadioButton; $r.Text = $t; $r.Location = New-Object Drawing.Point($x, $y); $r.Size = New-Object Drawing.Size($w, 26); $f.Controls.Add($r); $r }
function C($t, $x, $y, $w = 330) { $c = New-Object Windows.Forms.CheckBox; $c.Text = $t; $c.Location = New-Object Drawing.Point($x, $y); $c.Size = New-Object Drawing.Size($w, 24); $f.Controls.Add($c); $c }

$head = L 'Looking at this PC...' 20 14 700 26 $true
$scanTxt = L '' 20 44 710 70
$f.Show(); [System.Windows.Forms.Application]::DoEvents()
$port = if ($Test) { 8291 } else { 8191 }
$s = Get-LBScan $port; $adv = Get-LBAdvice $s
$cards = if ($s.gpus) { ($s.gpus | ForEach-Object { "$($_.name) ($($_.mem_gb) GB)" }) -join ', ' } else { 'no NVIDIA card' }
$scanTxt.Text = "$($s.pc): $($s.cpu), $($s.ram_gb) GB RAM, $cards. $($s.windows), $($s.arch).`r`n" +
                $(if ($s.hub) { "Local-Brain answers on this network at $($s.hub.address)$(if ($s.hub.name) { " ($($s.hub.name))" })." } else { 'No Local-Brain hub answered on this network yet.' })
$head.Text = 'What should this PC be?'

$y = 120
$rAuto = Add-LBRadio ('Pick for me  -  ' + $(if ($adv.app -eq 'hub') { 'make this PC the hub' } else { 'Neuron' + $(if ($adv.jobs) { ': ' + ($adv.jobs -join ', ') } else { '' }) + $(if ($adv.storage) { ' + Cortex' } else { '' }) })) 20 $y
$why = L $adv.why 44 ($y + 26) 680 44; $why.ForeColor = [Drawing.Color]::FromArgb(150, 160, 170)
$rHub = Add-LBRadio 'Local-Brain, the hub  -  goes on your most powerful PC. Install it first.' 20 ($y + 74)
$rNode = Add-LBRadio 'Neuron, a worker  -  goes on any PC you want to pick up work' 20 ($y + 102)
$cChat = C 'Chat (LM Studio, 2-9 GB)' 44 ($y + 130); $cPic = C 'Pictures, video, music (ComfyUI, 6+ GB)' 380 ($y + 130); $cBench = C 'Bench (shop tools)' 44 ($y + 156)
$rCortex = Add-LBRadio 'Cortex, storage  -  goes on your NAS or storage server (tick Neuron jobs too if it should also work)' 20 ($y + 184)
$cStoreToo = C 'also Cortex (storage) on this PC' 380 ($y + 156)
$rAuto.Checked = $true
if ($s.hub -and -not $Test) { $rHub.Enabled = $false; $rHub.Text += '   (a hub already answers)' }
if (-not $s.hub) { foreach ($c in $rNode, $rCortex) { $c.Enabled = $false; $c.Text += '   (install the hub first)' } }
$cChat.Checked = $adv.jobs -contains 'chat'; $cPic.Checked = $adv.jobs -contains 'pictures'; $cStoreToo.Checked = [bool]$adv.storage
if ($s.biggest_card_gb -lt 5.5 -or $s.arch -eq 'arm64') { $cPic.Enabled = $false; $cPic.Text = 'Pictures (needs a 6 GB NVIDIA card)' }

$y = 340
L 'Where to install' 20 $y 700 24 $true | Out-Null
$best = $s.drives | Where-Object { $_.drive -ne 'C:\' -and $_.free_gb -ge 60 } | Sort-Object free_gb -Descending | Select-Object -First 1
$drv = if ($best) { $best.drive } else { 'C:\' }
$tRoot = New-Object Windows.Forms.TextBox; $tRoot.Location = New-Object Drawing.Point(20, ($y + 28)); $tRoot.Size = New-Object Drawing.Size(420, 26); $f.Controls.Add($tRoot)
$tRoot.Text = Join-Path $drv $(if ($adv.app -eq 'hub') { 'LocalAI' } else { 'Neuron' })
L ('Drives: ' + (($s.drives | ForEach-Object { "$($_.drive) $($_.free_gb) GB free" }) -join ', ') + $(if (-not $best) { '. C: is used only because no other drive has room.' } else { '' })) 450 ($y + 30) 290 44 | Out-Null
$lStore = L 'Backups and finished work: another drive, or a NAS folder' 20 ($y + 62) 420 22
$tStore = New-Object Windows.Forms.TextBox; $tStore.Location = New-Object Drawing.Point(20, ($y + 86)); $tStore.Size = New-Object Drawing.Size(420, 26); $f.Controls.Add($tStore)
$second = $s.drives | Where-Object { $_.drive -ne $drv -and $_.free_gb -ge 100 } | Sort-Object free_gb -Descending | Select-Object -First 1
$tStore.Text = Join-Path $(if ($second) { $second.drive } else { $drv }) 'LocalBrain-Storage'
$cLater = C 'decide later (on the first-run page)' 450 ($y + 86) 290
$cModel = C 'also download a chat model that fits this PC now' 20 ($y + 118) 420

# Dec 4 (modular-core): how big the setup is (hub only): which pages show, changeable later on the Features page
$y = 490
$lStyle = L 'How big is your setup?  (only which pages show; change it any time on the Features page)' 20 $y 720 22 $true
$pStyle = New-Object Windows.Forms.Panel; $pStyle.Location = New-Object Drawing.Point(20, ($y + 24)); $pStyle.Size = New-Object Drawing.Size(720, 52); $f.Controls.Add($pStyle)
$styles = [ordered]@{ solo = 'Solo: this PC only'; home = 'Home: + helper PCs, NAS'; studio = 'Studio: everything' }
$sx = 0; $rStyle = @{}
foreach ($k in $styles.Keys) { $r = New-Object Windows.Forms.RadioButton; $r.Text = $styles[$k]; $r.Tag = $k; $r.Location = New-Object Drawing.Point($sx, 0); $r.Size = New-Object Drawing.Size(236, 24); $pStyle.Controls.Add($r); $rStyle[$k] = $r; $sx += 240 }
$rStyle['solo'].Checked = $true
$addons = [ordered]@{ 'game-playtest' = 'Game playtest'; 'voxel-studio' = 'Voxel studio'; '3d-asset-pipeline' = '3D asset pipeline' }
$sx = 0; $cAddon = @{}
foreach ($k in $addons.Keys) { $c = New-Object Windows.Forms.CheckBox; $c.Text = $addons[$k]; $c.Tag = $k; $c.Location = New-Object Drawing.Point(($sx + 20), 26); $c.Size = New-Object Drawing.Size(200, 24); $pStyle.Controls.Add($c); $cAddon[$k] = $c; $sx += 210 }
$styleSync = { foreach ($c in $cAddon.Values) { $c.Visible = $rStyle['studio'].Checked } }
foreach ($r in $rStyle.Values) { $r.add_CheckedChanged($styleSync) }; & $styleSync

$y = 600
L 'Optional helpers' 20 $y 700 22 $true | Out-Null
$helpers = @{}; $i = 0
foreach ($k in $LBHelpers.Keys) { $c = C $LBHelpers[$k] 20 ($y + 24 + 24 * $i) 710; $c.Tag = $k; $helpers[$k] = $c; $i++ }
$tip = New-Object Windows.Forms.ToolTip
$go = New-Object Windows.Forms.Button; $go.Text = 'Install'; $go.Location = New-Object Drawing.Point(600, 700); $go.Size = New-Object Drawing.Size(130, 32)
$go.BackColor = [Drawing.Color]::FromArgb(255, 176, 32); $go.ForeColor = [Drawing.Color]::Black; $f.Controls.Add($go)
$un = New-Object Windows.Forms.LinkLabel; $un.Text = 'Remove Local-Brain from this PC'; $un.Location = New-Object Drawing.Point(20, 706); $un.Size = New-Object Drawing.Size(300, 24); $f.Controls.Add($un)
# audit A101 (Nov 26): the elevated scripts get the real user's account, SID and folders - after RunAs with another admin's
# password, $env:USERNAME, the User environment, %TEMP%, Desktop and Startup would all be that admin's.
$UserArgs = @('-User', "`"$env:USERDOMAIN\$env:USERNAME`"", '-UserSid', ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value),
              '-UserProfile', "`"$env:USERPROFILE`"", '-UserLocalAppData', "`"$env:LOCALAPPDATA`"", '-UserTemp', "`"$env:TEMP`"",
              '-UserDesktop', "`"$([Environment]::GetFolderPath('Desktop'))`"", '-UserStartup', "`"$([Environment]::GetFolderPath('Startup'))`"")
$un.add_Click({ Start-Process powershell -Verb RunAs -ArgumentList (@('-NoProfile', '-ExecutionPolicy', 'Bypass', '-NoExit', '-File', "`"$PSScriptRoot\Uninstall.ps1`"", '-UserSid', $UserArgs[3], '-UserDesktop', $UserArgs[11], '-UserStartup', $UserArgs[13])); $f.Close() })

function Want {
    $app = if ($rAuto.Checked) { $adv.app } elseif ($rHub.Checked) { 'hub' } elseif ($rCortex.Checked) { 'cortex' } else { 'neuron' }
    $jobs = @(); if ($app -ne 'hub') { if ($cChat.Checked) { $jobs += 'chat' }; if ($cPic.Checked) { $jobs += 'pictures' }; if ($cBench.Checked) { $jobs += 'bench' }; if ($app -eq 'cortex' -or $cStoreToo.Checked) { $jobs += 'storage' } }
    return @{ app = $app; jobs = $jobs }
}
$sync = { $w = Want; $isHub = $w.app -eq 'hub'; foreach ($c in $lStore, $tStore, $cLater, $cModel, $lStyle, $pStyle) { $c.Visible = $isHub }; $tStore.Enabled = -not $cLater.Checked
          if ($rAuto.Checked) { $cChat.Checked = $adv.jobs -contains 'chat'; $cPic.Checked = $adv.jobs -contains 'pictures' } }
foreach ($c in $rAuto, $rHub, $rNode, $rCortex, $cLater) { $c.add_CheckedChanged($sync) }; & $sync

$go.add_Click({
    $w = Want; $root = $tRoot.Text.Trim().TrimEnd('\')         # audit A105: "D:\LocalAI\" escaped the closing quote of -Root
    if ($root -match '^[A-Za-z]:$') { [void][Windows.Forms.MessageBox]::Show('Pick a folder, not a whole drive (for example D:\LocalAI).', 'Local-Brain setup'); return }
    if ($w.app -ne 'hub' -and -not $w.jobs) { [Windows.Forms.MessageBox]::Show('Tick at least one job for this PC.', 'Local-Brain setup') | Out-Null; return }
    $hs = @($helpers.Values | Where-Object Checked | ForEach-Object Tag)
    $admin = if ($w.app -eq 'hub') { "- a task that starts Local-Brain when you sign in`r`n- firewall rules so your other PCs reach it (home network only)" } else { "- a task that starts $(if ($w.jobs -contains 'storage' -and $w.jobs.Count -eq 1) { 'Cortex' } else { 'Neuron' }) when you sign in`r`n- a firewall rule for the chat engine (home network only)`r`n- installing LM Studio / Git / uv if a job needs them" }
    if ($hs -contains 'lhm') { $admin += "`r`n- LibreHardwareMonitor's sign-in task (it reads the CPU temperature sensors)" }
    $ok = [Windows.Forms.MessageBox]::Show("Windows asks for admin rights once, for:`r`n`r`n$admin`r`n`r`nNothing else changes outside $root.", 'Local-Brain setup', 'OKCancel')
    if ($ok -ne 'OK') { return }
    if ($w.app -eq 'hub') {
        $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-NoExit', '-File', "`"$PSScriptRoot\Install-Hub.ps1`"", '-Root', "`"$root`"")
        if (-not $cLater.Checked) { $a += @('-Storage', "`"$($tStore.Text.Trim())`"") }
        if ($cModel.Checked) { $a += '-ChatModel' }; if ($Test) { $a += @('-Test', '-Port', '8290') }
        if ($hs) { $a += @('-Helpers', ($hs -join ',')) }
        $st = ($rStyle.Values | Where-Object Checked | Select-Object -First 1).Tag; $a += @('-Style', $st)
        $ad = @($cAddon.Values | Where-Object { $_.Checked -and $_.Visible } | ForEach-Object Tag); if ($ad) { $a += @('-Addons', ($ad -join ',')) }
    } else {
        $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-NoExit', '-File', "`"$PSScriptRoot\Install-Node.ps1`"", '-Root', "`"$root`"", '-Jobs', ($w.jobs -join ','), '-StartAtSignIn')
        if ($s.hub) { $a += @('-Hub', $s.hub.address, '-HubPort', "$port") }
    }
    $a += $UserArgs
    Start-Process powershell -Verb RunAs -ArgumentList $a
    $f.Close()
})
$f.Hide(); [void]$f.ShowDialog()
