# Install-Hub.ps1 - installs Local-Brain, the hub (block E5). Run by Setup.ps1 as admin, after you said what you want.
#   -Root     where Local-Brain goes (never C: when another drive has room)
#   -Storage  where backups, finished assets and the reference books go ('' = decide later on the first-run page)
#   -Port     8190 normally. A TEST hub next to a real one uses another port pair (e.g. 8290: then 8291 for the Neurons)
#   -ChatModel  also download a chat model that fits this PC's card now
#   -User, -UserSid, -UserProfile, -UserLocalAppData, -UserTemp, -UserDesktop, -UserStartup
#             audit A101 (Nov 26): the person who ran Setup (not the admin whose password was typed at the prompt). Setup.ps1
#             passes them; run by hand they default to the current account.
#   -Style    Dec 4 (modular-core): solo (one PC) | home (+ helper PCs and storage) | studio (everything); saved in site.json
#             install.profile, changeable later on the Features page
#   -Addons   built-in add-ons to turn on (game-playtest, voxel-studio, 3d-asset-pipeline); a new install starts with none
#   -NoSystem no sign-in task, firewall rules, user variable, engine downloads or helpers: files + settings only, no admin needed
#             (a portable install, or a test install next to a real one)
param([Parameter(Mandatory)][string]$Root, [string]$Storage = '', [int]$Port = 8190, [switch]$ChatModel, [switch]$Test, [string[]]$Helpers = @(),
      [ValidateSet('solo', 'home', 'studio')][string]$Style = 'solo', [string[]]$Addons = @(), [switch]$NoSystem, [switch]$NoStart,
      [string]$User = "$env:USERDOMAIN\$env:USERNAME", [string]$UserSid = ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value),
      [string]$UserProfile = $env:USERPROFILE, [string]$UserLocalAppData = $env:LOCALAPPDATA, [string]$UserTemp = $env:TEMP,
      [string]$UserDesktop = ([Environment]::GetFolderPath('Desktop')), [string]$UserStartup = ([Environment]::GetFolderPath('Startup')))
$ErrorActionPreference = 'Continue'
$Helpers = @($Helpers | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$Addons = @($Addons | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ -match '^[a-z0-9_-]+$' })
$Here = Split-Path -Parent $PSScriptRoot           # the setup folder (Setup.bat is here)
$Payload = Join-Path $Here 'payload'
$Log = Join-Path $Here 'Install-Log.txt'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
. (Join-Path $PSScriptRoot 'Scan.ps1'); . (Join-Path $PSScriptRoot 'Engines.ps1'); . (Join-Path $PSScriptRoot 'Helpers.ps1')
$task = if ($Test -or $Port -ne 8190) { "Local-Brain (port $Port)" } else { 'Local-Brain' }

Write-Host ''; Write-Host '  LOCAL-BRAIN, THE HUB  -  goes on your most powerful PC' -ForegroundColor Magenta; Write-Host ''
$s = Get-LBScan ($Port + 1)
if ($s.hub -and -not $Test) { Say "A Local-Brain hub already answers at $($s.hub.address). A network has one hub: install a Neuron here instead (or use -Test with another port)." Red; return }
Say "PC $($s.pc): $($s.cpu), $($s.ram_gb) GB RAM, cards: $(if ($s.gpus) { ($s.gpus | ForEach-Object { "$($_.name) $($_.mem_gb) GB" }) -join ', ' } else { 'no NVIDIA card (this hub coordinates; chat runs on the Neurons)' })" Cyan

# ---- 1. files
Say "1. Copying Local-Brain to $Root ..." Cyan
foreach ($d in 'Panel', 'Tools', 'Neuron', 'Logs', 'Queue', 'Assets', 'Brain', 'models', 'Plugins', 'Old') { New-Item -ItemType Directory -Force (Join-Path $Root $d) | Out-Null }
robocopy (Join-Path $Payload 'Panel') (Join-Path $Root 'Panel') /E /XF site.json panel-config.json nodes.json users.json /NFL /NDL /NJH /NJS /NP | Out-Null
robocopy (Join-Path $Payload 'Tools') (Join-Path $Root 'Tools') /E /NFL /NDL /NJH /NJS /NP | Out-Null
robocopy (Join-Path $Payload 'Neuron') (Join-Path $Root 'Neuron') /E /XF neuron.ini hub_pub.json hub.json /NFL /NDL /NJH /NJS /NP | Out-Null      # the master copy Neurons update from
robocopy (Join-Path $Payload 'Plugins') (Join-Path $Root 'Plugins') /E /NFL /NDL /NJH /NJS /NP | Out-Null
robocopy (Join-Path $Payload 'Queue') (Join-Path $Root 'Queue') /E /XC /XN /XO /NFL /NDL /NJH /NJS /NP | Out-Null
foreach ($f in 'LICENSE.md', 'README.txt') { if (Test-Path (Join-Path $Here $f)) { Copy-Item (Join-Path $Here $f) $Root -Force } }
# Dec 4 (modular-core): Local-Brain.exe, its own window app (the desktop shortcut and Start-Panel.ps1 use it when it is there)
if (Test-Path (Join-Path $Here 'Local-Brain.exe')) { Copy-Item (Join-Path $Here 'Local-Brain.exe') $Root -Force; Say '   Local-Brain.exe: the window app' Green }

# ---- 2. Python (the embeddable one from python.org, kept in the payload)
$pyd = Join-Path $Root 'Python'
if (-not (Test-Path (Join-Path $pyd 'pythonw.exe')) -and $NoSystem -and -not (Test-Path (Join-Path $Payload 'python\python-amd64.zip'))) {
    Say '2. Python: none in the setup folder; -NoSystem downloads nothing, so Start-Panel.ps1 uses the Python this PC has' Yellow
} elseif (-not (Test-Path (Join-Path $pyd 'pythonw.exe'))) {
    $zip = Join-Path $Payload 'python\python-amd64.zip'
    if (-not (Test-Path $zip)) { $zip = Join-Path $env:TEMP 'py-embed.zip'; Get-File 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip' $zip | Out-Null }
    Expand-Archive -Path $zip -DestinationPath $pyd -Force
}
if ((Test-Path (Join-Path $pyd 'pythonw.exe')) -or -not $NoSystem) { Say "2. Python: $(if (Test-Path (Join-Path $pyd 'pythonw.exe')) { 'ready' } else { 'MISSING' })" $(if (Test-Path (Join-Path $pyd 'pythonw.exe')) { 'Green' } else { 'Red' }) }

# ---- 3. site.json: the facts about THIS install (owner, storage and card roles are filled in by the first-run page)
$sitef = Join-Path $Root 'Panel\site.json'
if (-not (Test-Path $sitef)) {
    $site = [ordered]@{ version = 1; owner = @{}; hub = @{ name = $env:COMPUTERNAME; host = $env:COMPUTERNAME }; pcs = @{}; storage = @{}; first_run_done = $false
                        updates = @{ source = 'github'; mode = 'auto' }; project = @{ github = 'exampleuser'; repo = 'Local-Brain'; contact = '<PROJECT-EMAIL>'; donate_url = '' }
                        install = @{ profile = $Style }; plugins = @{} }      # Dec 4 (modular-core): the style, and the add-ons picked in Setup
    foreach ($a in $Addons) { if (Test-Path (Join-Path $Root "Panel\plugins\$a\plugin.json")) { $site.plugins[$a] = $true } else { Say "   no add-on called $a in this setup folder: skipped" Yellow } }
    if ($Storage) {
        foreach ($d in 'Backups', 'Generated', 'Brain-Mirror', 'Reference\Archives') { New-Item -ItemType Directory -Force (Join-Path $Storage $d) | Out-Null }
        # Dec 4 (modular-core): a NAS share (a network path) works the same: Local-Brain only makes its folders there, nothing runs on the NAS
        $site.storage = @{ where = $(if ($Storage -like '\\*') { 'nas' } else { 'this' }); root = $Storage; brain_mirror = @("$Storage\Brain-Mirror"); asset_sync = @("$Storage\Generated"); reference_dir = "$Storage\Reference"; backups = "$Storage\Backups" }
    }
    $site | ConvertTo-Json -Depth 6 | Set-Content -Path $sitef -Encoding UTF8
}
Say "3. Settings: $Style style$(if ($Addons) { ', add-ons: ' + ($Addons -join ', ') }), Offline mode, home network access off, the remote door off. The first-run page asks for your name and a PIN." Green

# ---- 4. the chat AI (only with an NVIDIA card)
if ($NoSystem) { Say '4. -NoSystem: no chat AI engine downloaded (the Models page can get one later).' Yellow }
elseif ($s.gpus) {
    Say '4. The chat AI engine (llama.cpp)...' Cyan
    if (Install-LlamaCpp $Root $true) { Say '   llama.cpp ready.' Green }
    if ($ChatModel) { $chat = ($s.gpus | Sort-Object mem_gb -Descending | Select-Object -Skip ([int]($s.gpus.Count -gt 1)) -First 1).mem_gb; Install-ChatModel $Root $chat | Out-Null }
} else { Say '4. No NVIDIA card: no local chat AI on the hub. Chat goes to the Neurons (and online services if you turn them on).' Yellow }

# ---- 5. start at sign-in, firewall for the Neurons, shortcut
if ($NoSystem) { Say '5. -NoSystem: no sign-in task, no firewall rules, no user variable (start it with Local-Brain.exe or Panel\Start-Panel.bat).' Yellow } else {
Say '5. Start at sign-in, firewall, shortcut...' Cyan
$me = $User      # audit A101: the person who ran Setup, not the admin account that approved the prompt
$act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $Root 'Panel\Start-Panel.ps1') + "`" -StartAll -NoWindow -Port $Port")
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$pri = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $task -Action $act -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $me) -Principal $pri -Settings $set -Force | Out-Null
$door = $Port + 1
foreach ($proto in 'TCP', 'UDP') {
    $n = "$task - Neurons ($proto $door)"
    if (-not (Get-NetFirewallRule -DisplayName $n -ErrorAction SilentlyContinue)) { New-NetFirewallRule -DisplayName $n -Direction Inbound -Protocol $proto -LocalPort $door -Action Allow -Profile Private | Out-Null }
}
$n = "$task - phone app (TCP $($Port + 3))"
if (-not (Get-NetFirewallRule -DisplayName $n -ErrorAction SilentlyContinue)) { New-NetFirewallRule -DisplayName $n -Direction Inbound -Protocol TCP -LocalPort ($Port + 3) -Action Allow -Profile Private | Out-Null }
Say "   Started at every sign-in (task ""$task""). Port $door open to the home (Private) network only, for your Neurons." Green
if (-not $Test) { Set-LBUserEnv $UserSid 'LOCALAI_ROOT' $Root }      # audit A101: in the real user's environment
}

# ---- 6. optional helpers
if (-not $NoSystem) { foreach ($h in $Helpers) { Install-LBHelper $h $Root $UserTemp } }

# ---- 7. start it as you (not as admin) and open the first-run page
$start = Join-Path $UserTemp $(if ($Port -ne 8190) { "start-local-brain-$Port.cmd" } else { 'start-local-brain.cmd' })      # audit A101: the real user's temp
$exe = Join-Path $Root 'Local-Brain.exe'      # Dec 4 (modular-core): the window app starts the hub itself and opens its window
$how = if (Test-Path $exe) { "start """" ""$exe"" --port $Port" } else { "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""$Root\Panel\Start-Panel.ps1"" -Port $Port" }
Set-Content $start -Encoding ASCII -Value "@echo off`r`nset LOCALAI_ROOT=$Root`r`n$how"
if ($NoStart) { Say "   -NoStart: not started. Start it with $start" Yellow } else { Start-Process explorer.exe -ArgumentList $start }
Say ''; Say "DONE. Local-Brain opens in a few seconds at http://127.0.0.1:$Port - its first-run page asks the last questions." Magenta
Say "Then run Setup.bat on your other PCs and pick Neuron: they find this hub by themselves." Magenta
