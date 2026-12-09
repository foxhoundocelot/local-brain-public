@echo off
rem Install-AdminHelper.bat - installs (or updates) the Local-Brain admin helper on THIS PC. Double-click, say Yes to admin.
rem The helper lets Local-Brain (and Claude, through it) do a SHORT FIXED LIST of admin jobs here: check the GPUs and
rem lower / restore their power limits (60-100%% of normal). Every request must be signed by the Dell's key.
rem On the Z440 (HP ssacli installed) it also reads the drives every 5 minutes for Cortex (read-only, fixed commands,
rem cortex-drives.ps1), so Cortex can run as the normal user (audit A40/A41, Nov 27).
rem It is NOT a remote shell: there is no "run any command" action.
rem   - copies the helper to C:\ProgramData\LocalAI-AdminHelper (locked so only admins can change it)
rem   - runs it as SYSTEM, at start-up, through the scheduled task "LocalAI-AdminHelper"
rem Safe to run again (it updates the helper). Remove it with Uninstall-AdminHelper.bat. Log: logs\AdminHelper-Install-Log.txt
rem Nov 23 (audit A47): this file's path goes through an environment variable, so an apostrophe in a folder can't break it
set "AHBAT=%~f0"
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath $env:AHBAT -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:AHBAT); iex ($s.Substring($s.IndexOf('#PS'+'START')))"
echo.
pause
exit /b

#PSSTART
$ErrorActionPreference = 'Continue'
$Here = Split-Path $env:AHBAT
$Dst = Join-Path $env:ProgramData 'LocalAI-AdminHelper'
$Task = 'LocalAI-AdminHelper'
New-Item -ItemType Directory -Force -Path (Join-Path $Here 'logs') -ErrorAction SilentlyContinue | Out-Null
$Log = Join-Path $Here 'logs\AdminHelper-Install-Log.txt'
$Bad = 0
function Say($t, $c = 'Gray') { Write-Host $t -ForegroundColor $c; try { Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $t) } catch { } }
Say "=== Local-Brain admin helper: install on $env:COMPUTERNAME ===" Cyan

# 1. files next to this .bat
$ps = Join-Path $Here 'admin-helper.ps1'; $pub = Join-Path $Here 'hub_pub.json'
if (-not (Test-Path $ps)) { Say "admin-helper.ps1 is not next to this file ($Here). Nothing was changed." Red; return }
if (-not (Test-Path $pub)) { Say "hub_pub.json (the Dell's public key) is not next to this file. Wait for Neuron to update, or copy it from the hub's Neuron\Neuron folder. Nothing was changed." Red; return }
$keyId = ''; try { $keyId = (Get-Content $pub -Raw | ConvertFrom-Json).id } catch { }
Say "1. Files found. Dell key id: $keyId" Green

# 2. which address the helper asks
$me = $env:COMPUTERNAME.ToUpper()
$hub = ''      # E4: this PC is the hub -> 127.0.0.1; else the hub's name from hub.json or neuron.ini (no fixed address)
$up2 = Split-Path -Parent (Split-Path -Parent $Here)      # Nov 27: empty for C:\Cortex or C:\Neuron (a folder on a drive's root)
if ($up2 -and (Test-Path (Join-Path $up2 'Panel\panel.py'))) { $hub = '127.0.0.1' }
if (-not $hub) { try { $hub = [string]((Get-Content (Join-Path $Here 'hub.json') -Raw | ConvertFrom-Json).names[0]) } catch { } }
if (-not $hub) { try { foreach ($l in Get-Content (Join-Path $Here 'neuron.ini')) { if ($l -match '^\s*hub\s*=\s*(\S+)') { $hub = $Matches[1] } } } catch { } }
if (-not $hub) { Say 'Could not tell where Local-Brain is (no hub.json or neuron.ini next to this file). Start Neuron once first.' Red; return }
try { $r = Invoke-RestMethod -Uri "http://${hub}:8191/neuron/pubkey" -TimeoutSec 5
      if ($r.id -and $keyId -and $r.id -ne $keyId) { Say "   WARNING: the Dell's current key is $($r.id), but the file here has $keyId. Let Neuron update first, then run this again." Yellow; $Bad++ }
      else { Say "2. The Dell answers at ${hub}:8191 (key $($r.id))" Green } }
catch { Say "2. The Dell does not answer at ${hub}:8191 right now ($($_.Exception.Message)). The helper keeps trying once it is installed." Yellow }

# 3. stop an older copy, copy the files, lock the folder
if (Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue) { Stop-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue; Start-Sleep 2; Say '3. Stopped the running helper (updating it)' Yellow }
# The lock goes on the FOLDER only; the files inherit it. (v1 also put the folder-style rule on each file, which
# left the files with no access for anyone - SYSTEM included - so the helper could not even read its own script.)
if (Test-Path $Dst) { & takeown /F $Dst /R /A /D Y 2>&1 | Out-Null }          # repairs a v1 install
New-Item -ItemType Directory -Force -Path $Dst | Out-Null
& icacls $Dst /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' /C /Q 2>&1 | Out-Null
if (Get-ChildItem $Dst -Force -ErrorAction SilentlyContinue) { & icacls (Join-Path $Dst '*') /reset /T /C /Q 2>&1 | Out-Null }
Copy-Item $ps (Join-Path $Dst 'admin-helper.ps1') -Force
Copy-Item $pub (Join-Path $Dst 'hub_pub.json') -Force
# v2 (A40/A41): the drive readings for Cortex, on the PC with HP's ssacli (the Z440) or a Cortex profile made for it
$drv = Join-Path $Here 'cortex-drives.ps1'
$wantDrives = Test-Path "$env:ProgramFiles\Smart Storage Administrator\ssacli\bin\ssacli.exe"
foreach ($pf in (Get-ChildItem (Join-Path $Here 'profiles\*\profile.json') -ErrorAction SilentlyContinue)) {
  try { $pj = Get-Content $pf.FullName -Raw | ConvertFrom-Json; if ($pj.match_hostname -ieq $me -and $pj.ssacli) { $wantDrives = $true } } catch { }
}
if ($wantDrives -and (Test-Path $drv)) { Copy-Item $drv (Join-Path $Dst 'cortex-drives.ps1') -Force }
$cfgText = "hub = $hub"; if ($wantDrives) { $cfgText += "`r`ndrives = yes" }
Set-Content -Path (Join-Path $Dst 'helper.cfg') -Value $cfgText -Encoding ASCII
& icacls (Join-Path $Dst '*') /reset /T /C /Q 2>&1 | Out-Null
if ($wantDrives) {
  # drives\ is written by the helper only (users read it, by inheritance); ask\ is the one place users may write:
  # Cortex touches ask\read-now there for a fresh read. The helper only looks at that file's time.
  New-Item -ItemType Directory -Force -Path (Join-Path $Dst 'drives'), (Join-Path $Dst 'ask') | Out-Null
  & icacls (Join-Path $Dst 'ask') /grant '*S-1-5-32-545:(OI)(CI)M' /C /Q 2>&1 | Out-Null
  if (Test-Path (Join-Path $Dst 'cortex-drives.ps1')) { Say '   drive readings for Cortex: on (every 5 minutes, into drives\)' Green }
  else { Say '   drive readings for Cortex: cortex-drives.ps1 is not next to this file; let Neuron update, then run this again.' Red; $Bad++ }
}
try { [void](Get-Content (Join-Path $Dst 'admin-helper.ps1') -TotalCount 1 -ErrorAction Stop); Say "   copied to $Dst (only admins and SYSTEM can change it; users can read it)" Green }
catch { Say "   copied, but the script cannot be read: $($_.Exception.Message)" Red; $Bad++ }

# 4. GPUs
$smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($smi) {
  Say '4. GPUs on this PC:' Cyan
  foreach ($l in (& $smi '--query-gpu=index,name,power.default_limit,power.limit,power.min_limit,power.max_limit' '--format=csv,noheader' 2>&1)) {
    $can = if ("$l" -match 'N/A') { '   (power limit can NOT be changed on this one)' } else { '' }
    Say "   $l$can" $(if ($can) { 'Yellow' } else { 'Gray' })
  }
} else { Say '4. nvidia-smi not found: the helper can answer ping, but not GPU jobs.' Yellow }

# 5. the scheduled task (SYSTEM, at start-up, restarts if it stops)
$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $Dst 'admin-helper.ps1') + '"')
$t = New-ScheduledTaskTrigger -AtStartup
$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -StartWhenAvailable
try {
  Register-ScheduledTask -TaskName $Task -Action $a -Trigger $t -Principal $p -Settings $s -Force -Description 'Local-Brain admin helper: signed, allow-listed GPU power-limit jobs and read-only drive readings only. Remove with Uninstall-AdminHelper.bat.' | Out-Null
  Start-ScheduledTask -TaskName $Task
  Say '5. Scheduled task "LocalAI-AdminHelper" registered (SYSTEM, at start-up) and started' Green
} catch { Say "5. Could not register the task: $($_.Exception.Message)" Red; $Bad++ }

# 6. check it is running and talking to the Dell
Start-Sleep 15
$hl = Join-Path $Dst 'logs\helper.log'
if (Test-Path $hl) { Say '6. Helper log (last lines):' Cyan; Get-Content $hl -Tail 4 | ForEach-Object { Say "   $_" } } else { Say '6. The helper has not written its log yet.' Yellow; $Bad++ }
$st = (Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue).State
Say "   task state: $st" $(if ($st -eq 'Running') { 'Green' } else { 'Yellow' })
Say ''
if ($Bad -eq 0 -and $st -eq 'Running') { Say 'DONE. Tell Claude the admin helper is installed on this PC.' Green }
else { Say 'Finished with warnings (above). Claude can read logs\AdminHelper-Install-Log.txt next to this file.' Yellow }
