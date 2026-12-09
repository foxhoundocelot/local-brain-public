# Scan.ps1 - what is this PC? (no admin needed, changes nothing). Block E5, step 1.
#   . .\Scan.ps1; $s = Get-LBScan          or          powershell -File Scan.ps1 -Json
# CPU, RAM, every NVIDIA card with its memory, free space per drive, page file, Windows build, ARM or x64, what is already
# installed (LM Studio, ComfyUI, Python, the NVIDIA driver), and whether a Local-Brain hub answers on the home network.
param([switch]$Json, [int]$HubPort = 8191)

function Find-LBHub([int]$Port = 8191, [int]$WaitMs = 2500) {
    # the same network search a Neuron uses: UDP "NEURON?" -> "LOCALBRAIN <port>"
    $u = New-Object System.Net.Sockets.UdpClient
    try {
        $u.EnableBroadcast = $true; $u.Client.ReceiveTimeout = $WaitMs
        $b = [Text.Encoding]::ASCII.GetBytes('NEURON?')
        [void]$u.Send($b, $b.Length, (New-Object System.Net.IPEndPoint ([System.Net.IPAddress]::Broadcast), $Port))
        $ep = New-Object System.Net.IPEndPoint ([System.Net.IPAddress]::Any), 0
        $r = $u.Receive([ref]$ep)
        if ([Text.Encoding]::ASCII.GetString($r) -like 'LOCALBRAIN*') {
            $name = ''
            try { $name = (Invoke-RestMethod "http://$($ep.Address):$Port/neuron/ping" -TimeoutSec 3).hub } catch { }
            return [pscustomobject]@{ address = "$($ep.Address)"; name = $name; port = $Port }
        }
    } catch { } finally { $u.Close() }
    return $null
}

function Get-LBScan([int]$Port = 8191) {
    $arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    $os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
    $cpu = Get-CimInstance Win32_Processor -ErrorAction SilentlyContinue | Select-Object -First 1
    $ram = [math]::Round(((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory) / 1GB, 1)
    $page = 0; try { $page = [math]::Round(((Get-CimInstance Win32_PageFileUsage | Measure-Object AllocatedBaseSize -Sum).Sum) / 1024, 1) } catch { }
    $gpus = @(); $driver = ''
    $smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($smi) {
        foreach ($l in (& $smi --query-gpu=index,name,memory.total,driver_version,compute_cap --format=csv,noheader,nounits 2>$null)) {
            $p = $l -split ',\s*'
            if ($p.Count -ge 4) { $gpus += [pscustomobject]@{ index = [int]$p[0]; name = $p[1]; mem_gb = [math]::Round([double]$p[2] / 1024, 1); cc = $(if ($p.Count -ge 5) { $p[4] } else { '' }) }; $driver = $p[3] }
        }
    }
    $other = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -notmatch 'NVIDIA|Microsoft Basic|Remote' } | ForEach-Object { $_.Name })
    $drives = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' -ErrorAction SilentlyContinue | ForEach-Object {
        [pscustomobject]@{ drive = $_.DeviceID + '\'; free_gb = [math]::Round($_.FreeSpace / 1GB); total_gb = [math]::Round($_.Size / 1GB) } })
    $lms = @("$env:LOCALAPPDATA\Programs\LM Studio\LM Studio.exe", "$env:ProgramFiles\LM Studio\LM Studio.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    $py = (Get-Command python -ErrorAction SilentlyContinue | Where-Object { $_.Source -notmatch 'WindowsApps' } | Select-Object -First 1).Source
    $root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { '' }
    $hub = Find-LBHub $Port
    $top = ($gpus | Measure-Object mem_gb -Maximum).Maximum; if (-not $top) { $top = 0 }
    [pscustomobject]@{
        pc = $env:COMPUTERNAME; arch = $arch.ToLower(); windows = "$($os.Caption) build $($os.BuildNumber)"; build = [int]$os.BuildNumber
        cpu = "$($cpu.Name)".Trim(); threads = [int]$cpu.NumberOfLogicalProcessors; ram_gb = $ram; pagefile_gb = $page
        gpus = $gpus; other_gpus = $other; nvidia_driver = $driver; biggest_card_gb = $top
        drives = $drives; lmstudio = [bool]$lms; python = [bool]$py; localbrain_here = [bool]($root -and (Test-Path (Join-Path $root 'Panel\panel.py')))
        hub = $hub
    }
}

function Get-LBAdvice($s) {
    # "Pick for me": which app, which Neuron jobs, and why. Uses the same tiers as Panel\capabilities.json.
    $jobs = @(); $why = @()
    $big = $s.biggest_card_gb
    if ($s.arch -eq 'arm64') { $jobs += 'chat'; $why += 'a Snapdragon (ARM) PC runs small chat models in LM Studio' }
    elseif ($big -ge 5.5) { $jobs += 'chat'; $why += "its $big GB card runs chat models" }
    elseif ($s.ram_gb -ge 8) { $jobs += 'chat'; $why += 'no strong card: small chat models on the processor' }
    if ($big -ge 6 -and $s.ram_gb -ge 16 -and $s.arch -ne 'arm64') { $jobs += 'pictures'; $why += 'enough card memory and RAM for pictures, music and sound effects in ComfyUI' + $(if ($big -ge 7.5) { ', and video' } else { '' }) }
    $freeMax = ($s.drives | Measure-Object free_gb -Maximum).Maximum
    $storage = ($s.drives.Count -ge 3 -and $freeMax -ge 500) -or ($big -lt 4 -and $freeMax -ge 1000)
    if (-not $s.hub) {
        $hubOk = $big -ge 8 -or ($s.ram_gb -ge 32)
        return [pscustomobject]@{ app = 'hub'; jobs = @(); storage = $false
            why = 'No Local-Brain hub answered on this network. Install Local-Brain on your main PC first (the most powerful one).' + $(if ($hubOk) { ' This PC looks strong enough to be that hub.' } else { ' This PC is on the light side for a hub, but it can coordinate if it is all you have.' }) }
    }
    return [pscustomobject]@{ app = 'neuron'; jobs = $jobs; storage = $storage
        why = "Local-Brain answered at $($s.hub.address)$(if ($s.hub.name) { " ($($s.hub.name))" }). This PC becomes a Neuron: " + ($why -join '; ') + $(if ($storage) { '. It has a lot of disk space, so Cortex (storage) is suggested too.' } else { '.' }) }
}

if ($Json) { Get-LBScan $HubPort | ConvertTo-Json -Depth 5 }
