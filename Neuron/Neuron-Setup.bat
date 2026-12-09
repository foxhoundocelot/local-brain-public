@echo off
REM ==========================================================================
REM  Neuron-Setup.bat  -  sets up a Local-Brain node (first one: the Snapdragon Surface)
REM  Run it from the USB stick. It asks for admin, then downloads and sets up:
REM    1. LM Studio (Arm64 or x64, whichever this PC is)       - from the web (winget)
REM    2. chat models: Gemma 4 E4B (main) + Qwen3 8B             - from the web (LM Studio catalog)
REM    3. LM Studio's server on the home network, port 1234
REM    4. a firewall rule for port 1234 (private network only), Ethernet set to Private
REM    5. the Neuron app: copied from this stick's Neuron folder to C:\Neuron, Desktop shortcut,
REM       start at sign-in if you want; Neuron then starts LM Studio by itself after a reboot
REM    6. only for a PC AWAY from home (off-site): Tailscale, so it reaches Local-Brain safely (runs Neuron-Tailscale.bat)
REM  Safe to run again: it skips anything already done.
REM  Usage: Neuron-Setup.bat [profile]   (the PCs\<name>\Setup.bat files pass the right profile; with none it picks
REM  by CPU type and PC name). The models it downloads are the ones that profile lists.
REM  Log: Neuron-Setup-Log.txt next to this file.
REM  LocalBrain-Install.bat (LocalBrain-Setup.exe) runs this with the answers already set: NEURON_AUTOSTART, NEURON_AWAY (Y/N),
REM  NEURON_NOPAUSE. Run by hand, it asks as before.
REM ==========================================================================
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for admin rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs -ArgumentList ('%*' + ' ')"
  exit /b
)
set "NEURON_HERE=%~dp0"
set "NEURON_ARGS=%*"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText('%~f0'); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
echo.
if not defined NEURON_NOPAUSE pause
exit /b

##PS-START
$ErrorActionPreference = 'Continue'
$Here   = $env:NEURON_HERE
$Log    = Join-Path $Here 'Neuron-Setup-Log.txt'
# which PC profile: given by PCs\<name>\Setup.bat, else picked by CPU type / PC name
$ProfRoot = Join-Path $Here 'Neuron\profiles'
$Prof = ('' + $env:NEURON_ARGS).Trim()
if (-not $Prof) {
  $arch0 = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
  foreach ($d in (Get-ChildItem $ProfRoot -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -notlike '_*' })) {
    try { $pj0 = Get-Content (Join-Path $d.FullName 'profile.json') -Raw | ConvertFrom-Json; if ($pj0.match_hostname -and $pj0.match_hostname -ieq $env:COMPUTERNAME) { $Prof = $d.Name } } catch { }
  }
  if (-not $Prof -and $arch0 -eq 'ARM64') { $Prof = 'surface-lmstudio' }
}
# the models that profile lists: all downloaded here; Local-Brain picks one per request (LM Studio swaps them in)
$Models = @()
if ($Prof) { try { $pj = Get-Content (Join-Path $ProfRoot "$Prof\profile.json") -Raw | ConvertFrom-Json; foreach ($m in $pj.roles[0].models) { $Models += $(if ($m -is [string]) { $m } else { $m.id }) } } catch { } }
if (-not $Models) { $Models = @('google/gemma-4-e4b') }
$Model  = $Models[0]
$Extra  = @($Models | Select-Object -Skip 1)
$Port   = 1234
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $m) -ErrorAction SilentlyContinue }
Write-Host ''
Write-Host '  NEURON  -  Local-Brain node setup' -ForegroundColor Magenta
Write-Host '  ---------------------------------' -ForegroundColor Magenta
Say ("PC: $env:COMPUTERNAME   CPU type: $env:PROCESSOR_ARCHITECTURE   folder: $Here")
Say ("Profile: " + $(if ($Prof) { $Prof } else { 'none (status only)' }) + "   models: " + ($Models -join ', ')) Cyan

# ---------------------------------------------------------------- 1. LM Studio
function Find-LMStudioExe {
  foreach ($p in @("$env:LOCALAPPDATA\Programs\LM Studio\LM Studio.exe", "$env:ProgramFiles\LM Studio\LM Studio.exe")) { if (Test-Path $p) { return $p } }
  return $null
}
$app = Find-LMStudioExe
if ($app) { Say "1. LM Studio is already installed: $app" Green }
else {
  Say '1. Downloading and installing LM Studio (a few minutes)...' Cyan
  $wg = Get-Command winget -ErrorAction SilentlyContinue
  if ($wg) {
    & winget install -e --id ElementLabs.LMStudio --accept-package-agreements --accept-source-agreements --silent
    $app = Find-LMStudioExe
  }
  if (-not $app) {
    Say '   Automatic install did not work. Opening the LM Studio download page:' Yellow
    Say ('   download the Windows ' + $(if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') {'ARM64'} else {'x64'}) + ' installer, run it, then come back here and press Enter.') Yellow
    Start-Process 'https://lmstudio.ai/download'
    Read-Host '   Press Enter when LM Studio is installed'
    $app = Find-LMStudioExe
  }
  if ($app) { Say "   LM Studio installed: $app" Green } else { Say '   LM Studio still not found. Install it, then run this again.' Red; return }
}

# --- MSI-style "everything as admin" (profile run_as_admin): LM Studio always starts as admin, even on a
# double-click (the same as ticking "Run this program as an administrator" in its Properties). Otherwise a
# double-clicked LM Studio (normal user) cannot join the one Neuron or the setup started as admin, and fails with
# error 0xc0000142. Also gives you full rights on its folders, so nothing is left owned by "admin only".
function Set-AdminMode {
  $layers = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers'
  New-Item -Path $layers -Force -ErrorAction SilentlyContinue | Out-Null
  $exes = @("$env:LOCALAPPDATA\Programs\LM Studio\LM Studio.exe", "$env:ProgramFiles\LM Studio\LM Studio.exe", "$env:USERPROFILE\.lmstudio\bin\lms.exe") | Where-Object { Test-Path $_ }
  foreach ($e in $exes) { Set-ItemProperty -Path $layers -Name $e -Value '~ RUNASADMIN' -ErrorAction SilentlyContinue }
  $me = "$env:USERDOMAIN\$env:USERNAME"
  foreach ($d in @("$env:USERPROFILE\.lmstudio\", 'D:\LMStudio', 'C:\Neuron', "$env:APPDATA\LM Studio")) {
    if (Test-Path $d) { & icacls $d /grant "${me}:(OI)(CI)F" /T /C /Q 2>&1 | Out-Null }
  }
  return $exes
}
$RunAdmin0 = $false; if ($Prof) { try { $RunAdmin0 = [bool](Get-Content (Join-Path $ProfRoot "$Prof\profile.json") -Raw | ConvertFrom-Json).run_as_admin } catch { } }
if ($RunAdmin0) { Set-AdminMode | Out-Null; Say '   This PC runs LM Studio as admin: it is set to always start as admin (also on a double-click).' Green }
# ---------------------------------------------------------------- lms (LM Studio's command tool)
$lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe'
if (-not (Test-Path $lms)) {
  Say '   First start of LM Studio. Click through its welcome screens (skip any model it offers):' Yellow
  Say '   its command tool only appears after that. This waits up to 10 minutes...' Yellow
  Start-Process $app
  for ($i = 0; $i -lt 300 -and -not (Test-Path $lms); $i++) { Start-Sleep 2 }
}
if (-not (Test-Path $lms)) { Say '   The lms tool did not appear. Open LM Studio once, finish its welcome screens, then run this again.' Red; return }
& $lms bootstrap 2>$null | Out-Null
if ($RunAdmin0) { Set-AdminMode | Out-Null }
& $lms daemon up 2>&1 | Out-Null
Say '   LM Studio engine is up.' Green

# ---------------------------------------------------------------- 2. the chat model
$have = (& $lms ls 2>&1 | Out-String)
if ($have -match [regex]::Escape(($Model -split '/')[-1])) { Say "2. Model already downloaded: $Model" Green }
else {
  Say "2. Downloading the chat model $Model (several GB, can take a while)..." Cyan
  & $lms get $Model --yes
  $have = (& $lms ls 2>&1 | Out-String)
  if ($have -notmatch [regex]::Escape(($Model -split '/')[-1])) { Say '   The model download did not finish. Check the internet connection and run this again.' Red; return }
  Say '   Model downloaded.' Green
}
foreach ($x in $Extra) {
  if ((& $lms ls 2>&1 | Out-String) -match [regex]::Escape(($x -split '/')[-1])) { Say "   Also here: $x" Green }
  else { Say "   Also downloading $x..." Cyan; & $lms get $x --yes }
}

# ---------------------------------------------------------------- 3. load it and serve it on the network
Say '3. Starting the server on the home network (models load when a request asks for them)...' Cyan
& $lms server stop 2>&1 | Out-Null
& $lms server start --bind 0.0.0.0 --port $Port 2>&1 | ForEach-Object { Add-Content $Log $_ }
Start-Sleep 3
try { $m = Invoke-RestMethod "http://127.0.0.1:$Port/v1/models" -TimeoutSec 10; Say ("   Server answers. Models: " + (($m.data | ForEach-Object id) -join ', ')) Green }
catch { Say "   The server did not answer on port $Port. Open LM Studio > Developer and check the server is on." Red }

# ---------------------------------------------------------------- 4. network: Ethernet = Private, firewall for port 1234 on Private only
Say '4. Network and firewall...' Cyan
$eth = Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' -and ($_.MediaType -eq '802.3' -or $_.InterfaceDescription -match 'Ethernet|USB.*LAN|Realtek|ASIX') }
if ($eth) {
  foreach ($a in $eth) {
    Set-NetConnectionProfile -InterfaceIndex $a.ifIndex -NetworkCategory Private -ErrorAction SilentlyContinue
    Say "   Ethernet adapter: $($a.Name) ($($a.InterfaceDescription)) set to Private." Green
  }
} else { Say '   No wired Ethernet adapter is connected. Plug in the USB-C Ethernet adapter (Wi-Fi works too, just slower).' Yellow }
if (-not (Get-NetFirewallRule -DisplayName 'Neuron - LM Studio server' -ErrorAction SilentlyContinue)) {
  New-NetFirewallRule -DisplayName 'Neuron - LM Studio server' -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private | Out-Null
}
Say "   Firewall: port $Port open on the home (Private) network only." Green
# stay awake while plugged in, so the node doesn't drop off mid-job
powercfg /change standby-timeout-ac 0
Say '   Sleep is off while plugged in (it still sleeps on battery).' Green

# ---------------------------------------------------------------- 5. the Neuron app
$src = Join-Path $Here 'Neuron'
$desk = [Environment]::GetFolderPath('Desktop')
if (Test-Path (Join-Path $src 'neuron.py')) {
  $dst = 'C:\Neuron'
  Say "5. Copying the Neuron app to $dst (your settings and logs there are kept)..." Cyan
  robocopy $src $dst /E /XF neuron.ini /XD logs __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null
  $ini = Join-Path $dst 'neuron.ini'
  if (Test-Path $ini) {
    $lines = Get-Content $ini | Where-Object { $_ -notmatch '^\s*profile\s*=' }
    $lines = foreach ($l in $lines) { $l; if ($l -match '^\[neuron\]') { "profile = $Prof" } }
    Set-Content -Path $ini -Encoding ASCII -Value $lines
  } else { Set-Content -Path $ini -Encoding ASCII -Value "[neuron]`r`nprofile = $Prof`r`n" }
  Say ("   Profile: " + $(if ($Prof) { $Prof } else { 'none yet (pick one in the Neuron window)' })) Green
  Remove-Item (Join-Path $desk 'Start-Neuron.bat') -ErrorAction SilentlyContinue      # the old starter: Neuron does this now
  $a = if ($env:NEURON_AUTOSTART) { $env:NEURON_AUTOSTART } else { Read-Host '   Start Neuron every time you sign in to this PC? (Y/N)' }   # LocalBrain-Setup answers for you
  $startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Neuron.lnk'
  $runAdmin = $false; try { $runAdmin = [bool](Get-Content (Join-Path $ProfRoot "$Prof\profile.json") -Raw | ConvertFrom-Json).run_as_admin } catch { }
  if ($runAdmin) {
    # this PC runs Neuron as admin: a task (highest privileges) starts it without a prompt, at sign-in if you said Y,
    # and whenever the Neuron shortcut is used
    Remove-Item $startup -ErrorAction SilentlyContinue
    $who = "$env:USERDOMAIN\$env:USERNAME"
    $act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $dst 'Neuron.ps1') + '" -NoWindow')
    $set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    $pri = New-ScheduledTaskPrincipal -UserId $who -LogonType Interactive -RunLevel Highest
    if ($a -match '^[Yy]') { Register-ScheduledTask -TaskName 'Neuron' -Action $act -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $who) -Principal $pri -Settings $set -Force | Out-Null }
    else { Register-ScheduledTask -TaskName 'Neuron' -Action $act -Principal $pri -Settings $set -Force | Out-Null }
    Say ('   Neuron runs as admin on this PC (no prompt: it starts through the "Neuron" task)' + $(if ($a -match '^[Yy]') { ', and at every sign-in.' } else { '.' })) Green
  } elseif ($a -match '^[Yy]') {
    $sc = (New-Object -ComObject WScript.Shell).CreateShortcut($startup)
    $sc.TargetPath = Join-Path $dst 'Neuron.bat'; $sc.Arguments = '-NoWindow'; $sc.WorkingDirectory = $dst; $sc.WindowStyle = 7; $sc.IconLocation = Join-Path $dst 'neuron.ico'; $sc.Save()
    Say '   Neuron starts at sign-in (no window; open it from the Desktop shortcut).' Green
  } else { Remove-Item $startup -ErrorAction SilentlyContinue }
  # start it as you, not as admin (explorer opens it un-elevated). It makes the Desktop shortcut "Neuron".
  Start-Process explorer.exe -ArgumentList (Join-Path $dst 'Neuron.bat')
  Say '   Neuron is starting: its window opens in a few seconds and it finds Local-Brain by itself.' Green
} else {
  $start = @"
@echo off
REM Start-Neuron.bat - starts this Local-Brain node again (LM Studio engine, model, server on port $Port)
"$lms" daemon up
"$lms" server start --bind 0.0.0.0 --port $Port
echo Neuron is up on port $Port.
timeout /t 5
"@
  Set-Content -Path (Join-Path $desk 'Start-Neuron.bat') -Value $start -Encoding ASCII
  Say '5. The Neuron app is not on this stick yet. For now Start-Neuron.bat on the Desktop restarts LM Studio after a reboot.' Yellow
}

# ---------------------------------------------------------------- 6. a PC away from home: Tailscale (Nov 25, Neuron 2.11)
$off = if ($env:NEURON_AWAY) { Say ('6. Away from home: ' + $env:NEURON_AWAY + ' (found by LocalBrain-Setup)') Cyan; $env:NEURON_AWAY } else { Read-Host '6. Is this PC AWAY from home (not on your home network)? (Y/N)' }
if ($off -match '^[Yy]') {
  $nts = Join-Path $Here 'Neuron-Tailscale.bat'
  if (Test-Path $nts) { $env:NTS_NOPAUSE = '1'; & cmd.exe /c ('"' + $nts + '"'); Remove-Item Env:NTS_NOPAUSE -ErrorAction SilentlyContinue }
  else { Say '   Neuron-Tailscale.bat is not next to this file. Copy it from the hub (C:\LocalAI\Neuron) and double-click it.' Yellow }
} else { Say '   Home PC: no Tailscale step needed (you can run Neuron-Tailscale.bat later if it moves away from home).' Green }

# ---------------------------------------------------------------- done: show the address Local-Brain needs
$ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notmatch '^(127|169\.254)\.' -and $_.PrefixOrigin -ne 'WellKnown' }
Write-Host ''
Write-Host '  DONE. Neuron links up with Local-Brain by itself. If it can not, these are this PC''s addresses:' -ForegroundColor Magenta
foreach ($ip in $ips) {
  $nic = (Get-NetAdapter -InterfaceIndex $ip.InterfaceIndex -ErrorAction SilentlyContinue).Name
  Say ("   node: $env:COMPUTERNAME   address: http://" + $ip.IPAddress + ":$Port   ($nic)") White
}
Say ("   models: $Model, " + ($Extra -join ', ') + " (Local-Brain picks one per request)") White
Say "   (also saved in $Log)" DarkGray
