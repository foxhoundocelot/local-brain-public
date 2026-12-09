# Install-Node.ps1 - installs Neuron, a worker (and/or Cortex, storage) on this PC (block E5). Run by Setup.ps1 as admin.
#   -Jobs     chat, pictures, bench, storage (storage = Cortex)
#   -Hub      the hub's address (found by the network search); -HubPort its Neuron port (8191 normally)
#   -Root     where Neuron goes (default: <the biggest drive>\Neuron)
#   -User, -UserSid, -UserProfile, -UserLocalAppData, -UserTemp, -UserDesktop, -UserStartup
#             audit A101 (Nov 26): the person who ran Setup (not the admin whose password was typed at the prompt). Setup.ps1
#             passes them; run by hand they default to the current account.
param([string[]]$Jobs = @('chat'), [string]$Hub = '', [int]$HubPort = 8191, [string]$Root = '', [switch]$StartAtSignIn,
      [string]$User = "$env:USERDOMAIN\$env:USERNAME", [string]$UserSid = ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value),
      [string]$UserProfile = $env:USERPROFILE, [string]$UserLocalAppData = $env:LOCALAPPDATA, [string]$UserTemp = $env:TEMP,
      [string]$UserDesktop = ([Environment]::GetFolderPath('Desktop')), [string]$UserStartup = ([Environment]::GetFolderPath('Startup')))
$ErrorActionPreference = 'Continue'
$Jobs = @($Jobs | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ })      # -File passes 'chat,pictures' as one string
$Here = Split-Path -Parent $PSScriptRoot; $Payload = Join-Path $Here 'payload'; $Log = Join-Path $Here 'Install-Log.txt'
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
. (Join-Path $PSScriptRoot 'Scan.ps1'); . (Join-Path $PSScriptRoot 'Engines.ps1')
$isCortex = $Jobs -contains 'storage'
$title = if ($isCortex -and $Jobs.Count -eq 1) { 'CORTEX, STORAGE  -  goes on your NAS or storage server' } else { 'NEURON, A WORKER  -  goes on any PC you want to pick up work' }
Write-Host ''; Write-Host "  $title" -ForegroundColor Magenta; Write-Host ''
$s = Get-LBScan $HubPort
if (-not $Hub -and $s.hub) { $Hub = $s.hub.address }
if (-not $Hub) { Say 'No Local-Brain hub answered on this network. Install Local-Brain on your main PC first, then run this again.' Red; return }
if (-not $Root) { $d = ($s.drives | Where-Object { $_.drive -ne 'C:\' } | Sort-Object free_gb -Descending | Select-Object -First 1); $Root = Join-Path $(if ($d -and $d.free_gb -ge 30) { $d.drive } else { 'C:\' }) 'Neuron' }
Say "Hub: $Hub (port $HubPort)   Jobs: $($Jobs -join ', ')   Folder: $Root" Cyan

# ---- 1. the Neuron app
Say '1. Copying Neuron...' Cyan
robocopy (Join-Path $Payload 'Neuron\Neuron') $Root /E /XF neuron.ini hub_pub.json hub.json /XD logs __pycache__ _update _prev /NFL /NDL /NJH /NJS /NP | Out-Null
Set-Content (Join-Path $Root '.installed-by-local-brain') "Neuron installed here by Local-Brain setup $(Get-Date -Format 'yyyy-MM-dd HH:mm'). Uninstall removes this folder only while this file is here."     # audit A93
$ini = Join-Path $Root 'neuron.ini'
if (-not (Test-Path $ini)) { Set-Content -Path $ini -Encoding ASCII -Value "[neuron]`r`nname = $env:COMPUTERNAME`r`n" }
$lines = @(Get-Content $ini | Where-Object { $_ -notmatch '^\s*(hub|hub_port|profile)\s*=' })
$lines = foreach ($l in $lines) { $l; if ($l -match '^\[neuron\]') { "hub = $Hub"; "hub_port = $HubPort"; 'profile = this-pc' } }
Set-Content -Path $ini -Encoding ASCII -Value $lines

# ---- 2. its profile, made from the jobs you ticked (profiles\_roles)
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$pyd = if ($arch -eq 'ARM64') { 'arm64' } else { 'amd64' }
$py = Join-Path $Root "python\$pyd\python.exe"
if (-not (Test-Path $py)) { Expand-Archive -Path (Join-Path $Root "python\python-$pyd.zip") -DestinationPath (Join-Path $Root "python\$pyd") -Force }
& $py (Join-Path $Root 'neuron.py') --make-profile ($Jobs -join ',') | ForEach-Object { Say "   $_" }

# ---- 3. engines for the jobs
if ($Jobs -contains 'chat') {
    Say '2. Chat: LM Studio (free app by Element Labs) and a model that fits this PC...' Cyan
    $app = Install-LMStudio $UserLocalAppData
    $lms = Join-Path $UserProfile '.lmstudio\bin\lms.exe'      # audit A101: LM Studio lives in the real user's profile
    if ($app -and -not (Test-Path $lms)) { Say '   First start of LM Studio: click through its welcome screens (skip any model it offers). Waiting up to 10 minutes...' Yellow; Start-Process $app; for ($i = 0; $i -lt 300 -and -not (Test-Path $lms); $i++) { Start-Sleep 2 } }
    if (Test-Path $lms) {
        & $lms bootstrap 2>$null | Out-Null; & $lms daemon up 2>&1 | Out-Null
        $prof = Get-Content (Join-Path $Root 'profiles\this-pc\profile.json') -Raw | ConvertFrom-Json
        foreach ($m in (($prof.roles | Where-Object role -eq 'chat').models | Select-Object -First 1)) { Say "   Downloading $($m.id) ..." Cyan; & $lms get $m.id --yes }
        if (-not (Get-NetFirewallRule -DisplayName 'Neuron - LM Studio server' -ErrorAction SilentlyContinue)) {
            New-NetFirewallRule -DisplayName 'Neuron - LM Studio server' -Direction Inbound -Protocol TCP -LocalPort 1234 -Action Allow -Profile Private | Out-Null }
        Say '   LM Studio ready; port 1234 open to the home (Private) network only.' Green
    }
}
if ($Jobs -contains 'pictures') {
    Say '3. Pictures, video, music: ComfyUI (GPL-3.0) - several GB...' Cyan
    $gpu = $s.gpus | Sort-Object mem_gb -Descending | Select-Object -First 1
    if (Install-ComfyUI $Root $gpu.cc $UserProfile) {
        $pf = Join-Path $Root 'profiles\this-pc\profile.json'; $prof = Get-Content $pf -Raw | ConvertFrom-Json
        foreach ($r in ($prof.roles | Where-Object role -eq 'pictures')) {
            $r.start = @("$Root\ComfyUI\.venv\Scripts\python.exe", 'main.py', '--listen', '127.0.0.1', '--port', '8188', '--disable-auto-launch'); $r.cwd = "$Root\ComfyUI"
            $r.PSObject.Properties.Remove('root_file')
        }
        $prof | ConvertTo-Json -Depth 8 | Set-Content $pf -Encoding UTF8
        Say '   ComfyUI ready. The model files for each workflow come from the Features page on the hub.' Green
    } else { Say '   ComfyUI did not install; pictures stay off on this PC.' Yellow }
}
if ($Jobs -contains 'bench') { Say '   Bench: the shop tools need esptool (pip install esptool) for flash backups; Local-Brain asks for your Allow before any write.' Cyan }

# ---- 4. stay awake on power, start at sign-in, open it
powercfg /change standby-timeout-ac 0
$me = $User      # audit A101: the person who ran Setup
$act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $Root 'Neuron.ps1') + '" -NoWindow')
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
$pri = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel $(if ($isCortex) { 'Highest' } else { 'Limited' })
$tn = if ($isCortex) { 'Cortex' } else { 'Neuron' }
if ($StartAtSignIn) { Register-ScheduledTask -TaskName $tn -Action $act -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $me) -Principal $pri -Settings $set -Force | Out-Null }
else { Register-ScheduledTask -TaskName $tn -Action $act -Principal $pri -Settings $set -Force | Out-Null }
Start-Process explorer.exe -ArgumentList (Join-Path $Root 'Neuron.bat')
Say ''; Say "DONE. $tn opens in a few seconds and finds Local-Brain. Its window shows a PAIRING CODE:" Magenta
Say 'on the hub, open the Neurons page and press Accept only if the hub shows the same code.' Magenta
