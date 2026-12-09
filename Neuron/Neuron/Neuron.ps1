# Neuron.ps1 - starts Neuron (a Local-Brain node) if it isn't running, then opens its window.
# Started by Neuron.bat (double-click that). Works from any drive or folder, including a USB stick.
# It uses the small Python that ships in python\ (Arm64 or x64, picked for this PC), unpacked on first run.
param([switch]$NoWindow)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force (Join-Path $here 'logs') | Out-Null
$log = Join-Path $here 'logs\launch.log'
function L($m) { Add-Content -Path $log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
function Fail($m) {
    L "FAILED: $m"
    Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue
    [System.Windows.Forms.MessageBox]::Show("Neuron could not start:`n`n$m`n`nDetails: $log", 'Neuron') | Out-Null
    exit 1
}
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
$pyd  = if ($arch -eq 'ARM64') { 'arm64' } else { 'amd64' }
$pydir = Join-Path $here "python\$pyd"
$py = Join-Path $pydir 'pythonw.exe'
L "start: $env:COMPUTERNAME, CPU $arch, folder $here"

# 1. Python for this CPU (unpacked from the zip that ships with Neuron; downloaded only if the zip is missing)
if (-not (Test-Path $py)) {
    $zip = Join-Path $here "python\python-$pyd.zip"
    if (-not (Test-Path $zip)) {
        $url = "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-$pyd.zip"
        L "downloading $url"
        try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest $url -OutFile $zip -UseBasicParsing }
        catch { Fail "Python for $pyd is missing and could not be downloaded ($($_.Exception.Message))." }
    }
    try { Expand-Archive -Path $zip -DestinationPath $pydir -Force; L "unpacked Python ($pyd)" }
    catch { Fail "Could not unpack $zip ($($_.Exception.Message))." }
}
if (-not (Test-Path $py)) { Fail "Python was not found at $py." }

# 2. the port of Neuron's window (neuron.ini, default 8195)
$port = 8195
$ini = Join-Path $here 'neuron.ini'
if (Test-Path $ini) { $m = Select-String -Path $ini -Pattern '^\s*ui_port\s*=\s*(\d+)' | Select-Object -First 1; if ($m) { $port = [int]$m.Matches[0].Groups[1].Value } }
$url = "http://127.0.0.1:$port"
function Up { try { (Invoke-WebRequest "$url/api/state" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { $false } }

# 2a. this PC's profile: neuron.ini "profile", else the one whose match_hostname is this PC. Its "app" names the
#     window and shortcut (Cortex on the Z440); "run_as_admin" is honoured ONLY when the profile is matched to this PC
#     by name. Since Nov 27 (audit A40/A41) no profile sets it: Cortex runs as the user too, and the admin helper does
#     its drive readings. Every PC keeps the rule below.
$profName = ''
if (Test-Path $ini) { $m = Select-String -Path $ini -Pattern '^\s*profile\s*=\s*(\S+)' | Select-Object -First 1; if ($m) { $profName = $m.Matches[0].Groups[1].Value } }
$prof = $null
foreach ($d in (Get-ChildItem (Join-Path $here 'profiles') -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -notlike '_*' })) {
    try { $pj = Get-Content (Join-Path $d.FullName 'profile.json') -Raw | ConvertFrom-Json } catch { continue }
    if (($profName -and $d.Name -eq $profName) -or (-not $profName -and $pj.match_hostname -and $pj.match_hostname -ieq $env:COMPUTERNAME)) { $prof = $pj; $profDir = $d.FullName; break }
}
$appTitle = 'Neuron'; $appIcon = Join-Path $here 'neuron.ico'
if ($prof -and $prof.app) {
    if ($prof.app.title) { $appTitle = [string]$prof.app.title }
    if ($prof.app.icon -and (Test-Path (Join-Path $profDir $prof.app.icon))) { $appIcon = Join-Path $profDir $prof.app.icon }
}
$wantAdmin = [bool]($prof -and $prof.run_as_admin -eq $true -and $prof.match_hostname -and $prof.match_hostname -ieq $env:COMPUTERNAME)

# 2b. Neuron always runs as the normal user, never as admin: LM Studio has to run as the same user as Neuron, and
#     an admin Neuron/LM Studio next to a normal one is what gave the MSI error 0xc0000142. Started as admin anyway
#     (from an admin window or an old admin task)? Hand over to explorer, which starts Neuron.bat again as you.
#     The one exception would be a run_as_admin profile (2a), started by its own scheduled task. None has it since
#     Nov 27: an old elevated "Cortex"/"Neuron" task lands here too and hands over to you (Fix-Cortex.bat removes it).
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($wantAdmin -and -not $isAdmin -and -not (Up)) {
    L "$appTitle runs as admin on this PC: starting its scheduled task"
    $ran = $false
    try { Start-ScheduledTask -TaskName $appTitle -ErrorAction Stop; $ran = $true } catch { }
    if (-not $ran) { & schtasks.exe /run /tn $appTitle 2>&1 | Out-Null; $ran = ($LASTEXITCODE -eq 0) }
    if (-not $ran) {
        L 'no scheduled task yet: asking for admin once (run Install-Cortex.bat to stop this prompt)'
        try { Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$here\Neuron.ps1`"", '-NoWindow' }
        catch { Fail "$appTitle needs admin on this PC (to read the HP cards) and the admin prompt was declined." }
    }
    for ($i = 0; $i -lt 60 -and -not (Up); $i++) { Start-Sleep -Milliseconds 500 }
    if (-not (Up)) {
        $tail = (Get-Content (Join-Path $here 'logs\neuron.log') -Tail 8 -ErrorAction SilentlyContinue) -join "`n"
        Fail "It did not answer on $url.`n$tail"
    }
}
if ($isAdmin -and -not $wantAdmin -and -not (Up)) {
    L 'started as admin: starting again as the normal user (Neuron never runs as admin)'
    Start-Process explorer.exe -ArgumentList "`"$here\Neuron.bat`""
    exit 0
}

# 3. start it (hidden) unless it is already running
if (-not (Up)) {
    Start-Process -FilePath $py -ArgumentList "`"$here\neuron.py`"" -WorkingDirectory $here -WindowStyle Hidden
    for ($i = 0; $i -lt 40 -and -not (Up); $i++) { Start-Sleep -Milliseconds 500 }
    if (-not (Up)) {
        $tail = (Get-Content (Join-Path $here 'logs\neuron.log') -Tail 8 -ErrorAction SilentlyContinue) -join "`n"
        Fail "It did not answer on $url.`n$tail"
    }
    L "running on $url"
}

# 4. Desktop shortcut "Neuron" (only when Neuron lives on this PC's own drive, not on a USB stick)
try {
    $drive = New-Object System.IO.DriveInfo ([System.IO.Path]::GetPathRoot($here))
    if ($drive.DriveType -eq 'Fixed') {
        $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) "$appTitle.lnk"
        $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
        $s.TargetPath = Join-Path $here 'Neuron.bat'; $s.WorkingDirectory = $here; $s.WindowStyle = 7
        $s.Description = "${appTitle}: this PC as a Local-Brain node"; $s.IconLocation = $appIcon; $s.Save()
    }
} catch { }

# 5. the window: Edge in app mode, like Local-Brain; the default browser if Edge is missing
if (-not $NoWindow -and $isAdmin) {
    # an admin copy opens the window as the normal user (a browser should not run as admin): explorer opens the
    # address in the default browser, as you
    L "opening the window as the normal user: $url"
    Start-Process explorer.exe -ArgumentList $url
} elseif (-not $NoWindow) {
    $edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($edge) { Start-Process $edge -ArgumentList "--app=$url", '--window-size=1320,900' } else { Start-Process $url }
}
