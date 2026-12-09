# Build-Setup-Folder.ps1 - assembles the Local-Brain setup folder (block E5) from this PC's Local-Brain, for a USB stick or a
# GitHub release. ONLY files on the list below are copied, and the result is checked: it refuses (and deletes the folder)
# if it finds an API key, a file from Brain\, owner settings, keys or this cluster's computer names.
#   powershell -File Build-Setup-Folder.ps1 [-Out D:\Local-Brain-Setup] [-Exe path\Local-Brain.exe] [-KeepOnRefuse]
# Dec 8 (week-fixes chunk 4, stopgap until the release manifest): the files Tools\build_parity.py found missing are added
# below, each with its reason. What must stay home is listed in Tools\build-private.txt: build_parity.py reads it, and this
# script refuses a setup folder that holds anything on it (a second guard beside scrub_check.py).
# Before a build:  python Tools\build_parity.py   (0 missing = every file the shipped code names is shipped or listed private)
param([string]$Out = '', [switch]$KeepOnRefuse, [string]$Exe = '')
$ErrorActionPreference = 'Stop'
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }
if (-not $Out) { $d = Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Name -ne 'C' -and $_.Free -gt 5GB } | Sort-Object Free -Descending | Select-Object -First 1
                 $Out = Join-Path $(if ($d) { $d.Root } else { 'C:\' }) 'Local-Brain-Setup' }
$Src = Join-Path $Root 'Local-Brain-Setup'          # the installer's own scripts (Setup.bat, setup\*.ps1)
# audit A91: never wipe a drive, this install, or the installer's own source; an existing folder only if this script made it
$full = [IO.Path]::GetFullPath($Out).TrimEnd('\'); $rootF = [IO.Path]::GetFullPath($Root).TrimEnd('\'); $srcF = [IO.Path]::GetFullPath($Src).TrimEnd('\')
if ($full -match '^[A-Za-z]:$' -or $full -ieq $rootF -or $full -ieq $srcF -or $rootF.StartsWith($full + '\', 'OrdinalIgnoreCase') -or $srcF.StartsWith($full + '\', 'OrdinalIgnoreCase')) {
    Write-Host "REFUSED: -Out $Out is a drive, this Local-Brain folder or the installer source. Pick an empty folder, e.g. D:\Local-Brain-Setup." -ForegroundColor Red; exit 1 }
if ((Test-Path $Out) -and (Get-ChildItem $Out -Force | Select-Object -First 1) -and -not (Test-Path (Join-Path $Out '.made-by-build-setup'))) {
    Write-Host "REFUSED: $Out already has files that this script did not make. Pick an empty folder (or delete it yourself)." -ForegroundColor Red; exit 1 }
if (Test-Path $Out) { Remove-Item $Out -Recurse -Force }
New-Item -ItemType Directory -Force $Out | Out-Null
Set-Content (Join-Path $Out '.made-by-build-setup') 'Build-Setup-Folder.ps1 made this folder; it may delete and rebuild it.'
$P = Join-Path $Out 'payload'
function Copy-List($from, $to, [string[]]$names) {
    New-Item -ItemType Directory -Force $to | Out-Null
    foreach ($n in $names) { Get-ChildItem -Path $from -Filter $n -File -ErrorAction SilentlyContinue | ForEach-Object { Copy-Item $_.FullName (Join-Path $to $_.Name) -Force } }
}

# ---- the installer itself
robocopy $Src $Out /E /NFL /NDL /NJH /NJS /NP | Out-Null
# ---- Panel: the program, the page and its data files (never panel-config.json, site.json, nodes.json or any log)
Copy-List "$Root\Panel" "$P\Panel" @('panel.py', 'panel.html', 'remote.html', 'lb_extras.py', 'pipeline_qa.py', 'lb_extras.js', 'capabilities.json', 'features.json', 'tips.json',
    'reference-packs.json', 'credits.json', 'panel.ico', 'panel-icon-192.png', 'panel-icon-512.png', 'Start-Panel.ps1', 'Local-Brain.bat', 'Stop-Local-Brain.bat',
    'Stop-Panel.bat', 'Start-Panel.bat', 'Panel-AutoStart-On.bat', 'Panel-AutoStart-Off.bat')
# Dec 8: release_pub.json was on the list above but is not in the repo (build_parity: LISTED BUT NOT FOUND). Kept, but only when it is there
if (Test-Path "$Root\Panel\release_pub.json") { Copy-List "$Root\Panel" "$P\Panel" @('release_pub.json') }
# Dec 8: Start-Panel.ps1 (line 24) runs Update-Guard.ps1 at every start
Copy-List "$Root\Panel" "$P\Panel" @('Update-Guard.ps1')
# Dec 8, HELD (see DECISIONS.md, ASK): the Services page says "run Panel\Get-Reference-Archives.bat", but the file names the owner's
# storage PC in a comment (line 32) and has C:\LocalAI as its fallback folder. Reword those two places, then take the # off:
# Copy-List "$Root\Panel" "$P\Panel" @('Get-Reference-Archives.bat')
# Dec 8, HELD (ASK): connectors.json - a shipped part reads it; a list every install needs, or this hub's own connections? Look first:
# Copy-List "$Root\Panel" "$P\Panel" @('connectors.json')
# NOT shipped on purpose: presets.json (00_core.py writes it from DEFAULT_PRESETS when it is missing; the hub's copy is the owner's)
# and difficulty.json (the code has DIFF_DEFAULT; the hub's copy is the owner's tuning). Both are in build-private.txt.
# repo split (Nov 27): the owner's own GUIDE.md stays private; the setup folder gets the generic one as its GUIDE.md
Copy-Item "$Root\Panel\Manual\GUIDE-public.md" "$P\Panel\GUIDE.md" -Force
Copy-List "$Root\Panel\parts" "$P\Panel\parts" @('*.py', 'names.txt')
# Dec 8: '*.svg' and '*.png' taken off this list: Panel\ui has none (LISTED BUT NOT FOUND). If a picture is added there and the
# page names it, build_parity.py reports it as missing.
Copy-List "$Root\Panel\ui" "$P\Panel\ui" @('*.js', '*.css')
# Dec 8: the Code page's terminal (90d_code.py line 162) loads ui\xterm\xterm.js, xterm.css and addon-fit.js; Copy-List takes no subfolders
if (Test-Path "$Root\Panel\ui\xterm") { robocopy "$Root\Panel\ui\xterm" "$P\Panel\ui\xterm" /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null }
if (Test-Path "$Root\Panel\plugins") { robocopy "$Root\Panel\plugins" "$P\Panel\plugins" /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null }
# Dec 4 (modular-core): the starter pipelines, and Local-Brain.exe (the window app, built by Tools\Build-Local-Brain-Exe.bat) next to Setup.bat
if (Test-Path "$Root\Panel\pipelines") { robocopy "$Root\Panel\pipelines" "$P\Panel\pipelines" /E /XD runs __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null }
# Dec 8: no drive letter in here any more. Order: -Exe, the LB_EXE environment variable, Tools\lb-desktop\dist inside this
# Local-Brain, then the same folder on each fixed disk of this PC (Build-Local-Brain-Exe.bat builds on the roomy disk).
if (-not $Exe -and $env:LB_EXE) { $Exe = $env:LB_EXE }
if (-not $Exe) {
    $exeRel = 'Tools\lb-desktop\dist\Local-Brain.exe'
    $exeLook = @(Join-Path $Root $exeRel) + @([IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq 'Fixed' -and $_.IsReady } | ForEach-Object { Join-Path $_.Name $exeRel })
    $Exe = $exeLook | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Exe) { $Exe = $exeLook[0] }
}
if (Test-Path $Exe) { Copy-Item $Exe (Join-Path $Out 'Local-Brain.exe') -Force } else { Write-Host "  (no Local-Brain.exe at ${Exe}: the install opens in an Edge app window instead. Give -Exe or set LB_EXE)" -ForegroundColor Yellow }
if (Test-Path "$Root\Panel\Manual\Install.md") { Copy-List "$Root\Panel\Manual" "$P\Panel\Manual" @('Install.md', '*.png') }
# ---- Tools: the scripts the features use (not this cluster's one-off setups)
Copy-List "$Root\Tools" "$P\Tools" @('Run-Queue.ps1', 'Sync-Assets.ps1', 'Setup-HardwareLog.ps1', 'Install-HardwareLog-AutoStart.bat', 'Install-Ghidra-Java25.bat',
    'Get-Files.ps1', 'smoke.py', 'localbrain_mcp.py', 'h3d_*.py', 'rig_measure.py', 'Rollback-Update.ps1', 'scrub_check.py',
    'activity.py', 'Activity.ps1', 'What-Is-Running.bat')   # activity: what runs on this PC (Dec 8)
# ---- Dec 8 (build_parity, hub run 1): Tools files the shipped code calls. None of them was seen outside the hub, so the first
# build after this change should run with -KeepOnRefuse: a refusal in one of these = fix that file, or move it to build-private.txt.
# the asset queue: Run-Queue.ps1 dot-sources Build-Chain.ps1 (line 995) and runs the others (lines 199, 844, 1146 and the voxel branch)
Copy-List "$Root\Tools" "$P\Tools" @('Build-Chain.ps1', 'queue_timeouts.py', 'faces_crop.py', 'vox_finish.py', 'relief_run.py')
# services on the Services page (10_hardware_services.py): without the file the row only says "... is missing from Tools"
Copy-List "$Root\Tools" "$P\Tools" @('Gemini-Mailbox.ps1', 'GPU-Watch.ps1', 'blender_mcp_autostart.py', 'heartbeat.ps1')      # Dec 8: heartbeat.ps1 = the services' sign of life
# Glia (render farm) and the Blender / script workers that the hub hands to the other PCs
Copy-List "$Root\Tools" "$P\Tools" @('Glia-Worker.ps1', 'Blend-Worker.ps1', 'Script-Worker.ps1', 'glia_render_setup.py', 'glia_test_scene.py')
# Dec 8 (glia-transcode): Glia plugin runners (Tools\Glia-Runners\<runner>.ps1 + helper .py ride in the packs); without them the
# recipes on them (video-encode, texture-compress, mesh-lod) are left out
if (Test-Path "$Root\Tools\Glia-Runners") { Copy-List "$Root\Tools\Glia-Runners" "$P\Tools\Glia-Runners" @('*.ps1', '*.py', 'README.md') }
# Board Rooms: the seats' tool helpers, the two sign-in helpers the page tells the user to run, the hand-off check
Copy-List "$Root\Tools" "$P\Tools" @('room_perm_mcp.py', 'lb_fs_mcp.py', 'Room-Claude-Login.bat', 'Room-OpenAI-Login.bat', 'check_handoff.py')
# voice (94e_voice.py), and the docs / project look-up that the archive parts run
Copy-List "$Root\Tools" "$P\Tools" @('lb_voice.py', 'Setup-Voice.bat', 'docs_index.py', 'project_lookup.py')
# one-time installers that the page tells the user to run (firewall rule for the node door, the router, the code tools)
Copy-List "$Root\Tools" "$P\Tools" @('Install-NodeDoor.bat', 'Install-Switchyard.bat', 'Install-Code-Suite.bat')
# Dec 8 (parity run 2): Install-Code-Suite.bat runs Install-Code-Suite.ps1 (line 9); relief_run.py paints walls with wall_paint.py
Copy-List "$Root\Tools" "$P\Tools" @('Install-Code-Suite.ps1', 'wall_paint.py')
# Dec 8: vox_finish.py (line 28) imports the voxel kit from Tools\voxkit_ref (4 code files, 45 KB, in git)
if (Test-Path "$Root\Tools\voxkit_ref") { robocopy "$Root\Tools\voxkit_ref" "$P\Tools\voxkit_ref" /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null }
# Dec 8: the 3D add-on's multi-view paint (89v_mvpaint.py line 18) runs Tools\mvpaint; its code only, not Old\ or other files
if (Test-Path "$Root\Tools\mvpaint") { Copy-List "$Root\Tools\mvpaint" "$P\Tools\mvpaint" @('*.py') }
# one code file each from two folders that are NOT copied whole (they can also hold downloads): the intranet scan and the ZIM search
if (Test-Path "$Root\Tools\Kiwix\intranet.py") { Copy-List "$Root\Tools\Kiwix" "$P\Tools\Kiwix" @('intranet.py') }
# Dec 8: the local web starter the page names (90o_intranet.py lines 96, 150), the script it runs, and the drop-folder helper
# intranet.py names (line 160). Their D:\LocalAI-Data\kiwix is only a default: KIWIX_HOME / the panel's local_web_home win
Copy-List "$Root\Tools\Kiwix" "$P\Tools\Kiwix" @('Kiwix-Server-Start.bat', 'Kiwix-Server.ps1', 'Add-To-Intranet.bat')
if (Test-Path "$Root\Tools\Reference\zim_search.py") { Copy-List "$Root\Tools\Reference" "$P\Tools\Reference" @('zim_search.py') }
# Dec 8: the Callosum board (89zzzz_callosum.py and every chat use it); its PC tables now come from site.json
# (cluster.callosum_parts), so the file names no PC
Copy-List "$Root\Tools" "$P\Tools" @('callosum.py')
# Dec 8: BigBrain (Thoth, gpt-oss-120b) is a public feature (owner's answer); 89zr_bigbrain.py runs it. The owner's name, the
# hub's board name and the root come from site.json / its own place; no logs or caches are copied
if (Test-Path "$Root\Tools\BigBrain") { robocopy "$Root\Tools\BigBrain" "$P\Tools\BigBrain" /E /XD __pycache__ logs /XF *.log /NFL /NDL /NJH /NJS /NP | Out-Null }
# HELD (DECISIONS.md, ASK) - take the # off only after a look: scripted (two of the owner's own prop scripts, examples or not?)
# Copy-List "$Root\Tools\scripted" "$P\Tools\scripted" @('*.py')
# Dec 8 (code-checks): the Code Inspector on the Jobs page (94wf_codechecks.py) runs code_checks.py; the two .bat files are its by-hand run and installer
Copy-List "$Root\Tools" "$P\Tools" @('code_checks.py', 'Run-Code-Checks.bat', 'Install-Code-Check-Tools.bat')
# NOT shipped on purpose (all in build-private.txt): plan_usage.py, Brainstem-Approvals.bat, Build-Release.ps1, repo_split_site.py,
# Tools\Unity, Tools\Old (owner only); ffmpeg, whisper, Ghidra, LibreHardwareMonitor, aria2 (other people's programs: an install
# downloads its own).
# ---- Neuron: the app, the role templates and the example (not this cluster's own profiles, keys or settings)
$N = "$P\Neuron\Neuron"
Copy-List "$Root\Neuron\Neuron" $N @('neuron.py', 'neuron.html', 'chat.html', 'users.html', 'neuron.ico', 'Neuron.ps1', 'Neuron.bat', 'Stop-Neuron.bat',
    'admin-helper.ps1', 'Install-AdminHelper.bat', 'Uninstall-AdminHelper.bat', 'pc_help.py', 'help.html', 'activity.py')   # pc_help + help.html: Neuron 2.9+
# Dec 8: admin-helper.ps1 and Install-AdminHelper.bat run cortex-drives.ps1; the storage role (profiles\_roles\storage) offers
# Fix-Cortex.bat; neuron.py (line 2239) serves look.css to its pages
Copy-List "$Root\Neuron\Neuron" $N @('cortex-drives.ps1', 'Fix-Cortex.bat', 'look.css')
robocopy "$Root\Neuron\Neuron\profiles\_roles" "$N\profiles\_roles" /E /NFL /NDL /NJH /NJS /NP | Out-Null
robocopy "$Root\Neuron\Neuron\profiles\_example" "$N\profiles\_example" /E /NFL /NDL /NJH /NJS /NP | Out-Null
Copy-List "$Root\Neuron\Neuron\python" "$N\python" @('python-amd64.zip', 'python-arm64.zip')
Copy-List "$Root\Neuron\Neuron\python" "$P\python" @('python-amd64.zip')
Copy-List "$Root\Neuron" "$P\Neuron" @('NEURON-SPEC.md')
# Dec 8: the Nodes page tells the user to run Neuron-Setup.bat on the other PC, and Update-Neuron.bat for a node too old to update itself
Copy-List "$Root\Neuron" "$P\Neuron" @('Neuron-Setup.bat', 'Update-Neuron.bat')
# Dec 8: Neuron-Setup.bat (lines 208-211) offers Neuron-Tailscale.bat for a PC away from home
Copy-List "$Root\Neuron" "$P\Neuron" @('Neuron-Tailscale.bat')
# HELD (ASK): Neuron\Cortex - 90n_archive_topics.py (line 14) names it. The storage PC's general code, or the owner's own Cortex? Look first:
# if (Test-Path "$Root\Neuron\Cortex") { robocopy "$Root\Neuron\Cortex" "$P\Neuron\Cortex" /E /XD __pycache__ logs /XF *.ini *.log *Log.txt /NFL /NDL /NJH /NJS /NP | Out-Null }
# ---- Plugins: the guide and the example
Copy-List "$Root\Plugins" "$P\Plugins" @('README.md')
if (Test-Path "$Root\Plugins\_example-plugin") { robocopy "$Root\Plugins\_example-plugin" "$P\Plugins\_example-plugin" /E /NFL /NDL /NJH /NJS /NP | Out-Null }
# ---- Queue: the workflow files only (not the jobs, states or logs)
Copy-List "$Root\Queue" "$P\Queue" @('wf_picture.json', 'wf_picture_fast.json', 'wf_shape.json')
# HELD (ASK): the two Pixal3D shape workflows. Same kind of file as wf_shape.json, but not seen: look for drive letters, user folders
# and the owner's own model file names, then take the # off (and add them to .gitignore's Queue list like the three above):
# Copy-List "$Root\Queue" "$P\Queue" @('wf_shape_pixal3d.json', 'wf_shape_pixal3d_mv.json')
# NOT shipped on purpose (build-private.txt): styles.json (edited on the Make page; Run-Queue.ps1 has built-in wording without it),
# rig_*.txt (the owner's asset names), timeouts.json (learned from this hub's own log), Jobs.txt, reviews.json, State, the logs.

# ---- Dec 8, first guard: nothing on Tools\build-private.txt may be in the payload (same rules as build_parity.py: a line
# matches a file name, a path below the Local-Brain folder, or a whole folder). It catches a private file that a wildcard or a
# whole-folder copy above swept in, even when it holds no word the scrub knows.
$privF = Join-Path $PSScriptRoot 'build-private.txt'
if (Test-Path $privF) {
    $privPats = @(Get-Content $privF | ForEach-Object { ($_ -split '#')[0].Trim().Replace('/', '\').Trim('\') } | Where-Object { $_ })
    $privRoot = (Get-Item $P).FullName.TrimEnd('\')
    $privBad = @(Get-ChildItem $privRoot -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($privRoot.Length).TrimStart('\')
        foreach ($x in $privPats) { if ($_.Name -like $x -or $rel -like $x -or $rel -like "$x\*") { "  $rel   (build-private.txt: $x)"; break } } })
    if ($privBad.Count) {
        $privBad | Select-Object -First 40 | ForEach-Object { Write-Host $_ }
        Write-Host "REFUSED - $($privBad.Count) file(s) in the setup folder are on Tools\build-private.txt (list above)." -ForegroundColor Red
        if ($KeepOnRefuse) { Write-Host "Kept for a look: $Out" -ForegroundColor Yellow } else { Remove-Item $Out -Recurse -Force }
        exit 1
    }
} else { Write-Host '  (no Tools\build-private.txt: the private-file list was not checked)' -ForegroundColor Yellow }

# ---- the check: refuse anything private. Since the repo split (Nov 27) it is Tools\scrub_check.py: no names in this script;
# it reads this hub's own site.json (every PC, hub, owner, share host, release.private_words) plus fixed rules (LAN and
# Tailscale addresses, share paths, user folders, e-mail addresses, keys, private file names, Brain\).
$py = @("$Root\Python\python.exe", "$Root\ComfyUI\.venv\Scripts\python.exe", (Get-Command python -ErrorAction SilentlyContinue).Source) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $py) { Write-Host 'REFUSED - no Python found to run the privacy check (Tools\scrub_check.py).' -ForegroundColor Red; if (-not $KeepOnRefuse) { Remove-Item $Out -Recurse -Force }; exit 1 }
& $py "$PSScriptRoot\scrub_check.py" $Out --site "$Root\Panel\site.json" --max 40
if ($LASTEXITCODE -ne 0) {
    Write-Host "REFUSED - the setup folder would contain private things (list above)." -ForegroundColor Red
    if ($KeepOnRefuse) { Write-Host "Kept for a look: $Out" -ForegroundColor Yellow } else { Remove-Item $Out -Recurse -Force }
    exit 1
}
$n = (Get-ChildItem $Out -Recurse -File).Count; $mb = [math]::Round(((Get-ChildItem $Out -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB, 1)
Write-Host "Setup folder ready: $Out ($n files, $mb MB). No keys, no Brain, no owner settings, no names of this cluster." -ForegroundColor Green
