@echo off
rem Fix-Cortex.bat - switches Cortex (the Z440's Neuron) from "runs as admin" to "runs as you" (audit A40/A41, Nov 27).
rem Double-click it ON THE Z440, say Yes to admin once. Safe to run again.
rem   1. closes Cortex and the chat engine (llama-server) that the admin copy started
rem   2. the "Cortex" / "Neuron" sign-in tasks stay, but no longer run "with highest privileges"
rem   3. gives you full rights on Cortex's folder again (files the admin copy wrote)
rem   4. installs / updates the Local-Brain admin helper: it now also does the drive readings (read-only) for Cortex
rem   5. starts Cortex again as you and checks that the Drives page gets its readings
rem Log: logs\Fix-Cortex-Log.txt in Cortex's folder.
set "FCBAT=%~f0"
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath $env:FCBAT -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:FCBAT); iex ($s.Substring($s.IndexOf('#PS'+'START')))"
echo.
pause
exit /b

#PSSTART
$ErrorActionPreference = 'Continue'
$Here = Split-Path $env:FCBAT
$Bad = 0

# --- where Cortex lives: this folder if neuron.py is here, else the folder its sign-in task starts, else C:\Neuron / C:\Cortex
$N = $null
if (Test-Path (Join-Path $Here 'neuron.py')) { $N = $Here }
if (-not $N) {
  foreach ($tn in 'Cortex', 'Neuron') {
    $t = Get-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue
    if ($t) { foreach ($a in $t.Actions) { if ("$($a.Arguments)" -match '-File\s+"([^"]+)\\Neuron\.ps1"') { if (Test-Path (Join-Path $Matches[1] 'neuron.py')) { $N = $Matches[1]; break } } } }
    if ($N) { break }
  }
}
if (-not $N) { foreach ($d in 'C:\Neuron', 'C:\Cortex') { if (Test-Path (Join-Path $d 'neuron.py')) { $N = $d; break } } }
if (-not $N) { Write-Host "Cortex was not found (no neuron.py in this folder, C:\Neuron or C:\Cortex). Nothing was changed." -ForegroundColor Red; return }
New-Item -ItemType Directory -Force -Path (Join-Path $N 'logs') -ErrorAction SilentlyContinue | Out-Null
$Log = Join-Path $N 'logs\Fix-Cortex-Log.txt'
function Say($t, $c = 'Gray') { Write-Host $t -ForegroundColor $c; try { Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $t) } catch { } }
Say "=== Fix-Cortex on $env:COMPUTERNAME: Cortex in $N ===" Cyan

# --- a test kit (files\ next to this .bat, made before the change reaches Neuron's own updates) is copied in first
$kit = Join-Path $Here 'files'
if ($Here -ne $N -and (Test-Path $kit)) {
  $copied = 0
  foreach ($f in Get-ChildItem $kit -Recurse -File) {
    $rel = $f.FullName.Substring($kit.Length + 1); $dst = Join-Path $N $rel
    New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
    Copy-Item $f.FullName $dst -Force; $copied++
  }
  Say "0. Copied $copied new file(s) from the test kit into $N" Green
}

# --- who you are (the person signed in, not the admin account that said Yes)
$me = $null
try { $o = Get-CimInstance Win32_Process -Filter "Name='explorer.exe'" | Select-Object -First 1 | Invoke-CimMethod -MethodName GetOwner; if ($o.User) { $me = "$($o.Domain)\$($o.User)" } } catch { }
if (-not $me) { $me = "$env:USERDOMAIN\$env:USERNAME" }
Say "   signed-in user: $me"

# 1. close Cortex and the engine the admin copy started
$port = 8195; $ini = Join-Path $N 'neuron.ini'
if (Test-Path $ini) { $m = Select-String -Path $ini -Pattern '^\s*ui_port\s*=\s*(\d+)' | Select-Object -First 1; if ($m) { $port = [int]$m.Matches[0].Groups[1].Value } }
try { Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$port/api/quit" -Body '{}' -ContentType 'application/json' -TimeoutSec 5 | Out-Null; Say '1. Closed Cortex' Green } catch { Say '1. Cortex was not running' }
Start-Sleep 4
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -and $_.CommandLine -like '*neuron.py*' -and $_.Name -like 'python*' } | ForEach-Object {
  Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Say "   stopped a leftover Neuron process ($($_.ProcessId))" Yellow }
if (Get-Process -Name 'llama-server' -ErrorAction SilentlyContinue) {
  Stop-Process -Name 'llama-server' -Force -ErrorAction SilentlyContinue
  Say '   closed the chat engine (llama-server); Cortex starts it again as you' Green
}

# 2. sign-in tasks: keep them, without "highest privileges"
foreach ($tn in 'Cortex', 'Neuron') {
  $t = Get-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue
  if (-not $t) { continue }
  if ($t.Principal.RunLevel -eq 'Highest') {
    try {
      $uid = $(if ($t.Principal.UserId) { $t.Principal.UserId } else { $me })
      Set-ScheduledTask -TaskName $tn -Principal (New-ScheduledTaskPrincipal -UserId $uid -LogonType Interactive -RunLevel Limited) -ErrorAction Stop | Out-Null
      Say "2. Task ""$tn"" now runs as $uid without admin (its sign-in start is kept)" Green
    } catch { Say "2. Could not change task ""$tn"": $($_.Exception.Message)" Red; $Bad++ }
  } else { Say "2. Task ""$tn"" already runs without admin" Green }
}

# 3. your rights on Cortex's folder; leftovers of the old admin mode
& icacls $N /grant "${me}:(OI)(CI)M" /T /C /Q 2>&1 | Out-Null
Say "3. $me may change everything in $N again" Green
if (Test-Path $ini) {
  # written WITHOUT a byte-order mark: Neuron before 2.13.1 cannot read a neuron.ini that starts with one (the first
  # Fix-Cortex test on Nov 27 wrote one with Set-Content -Encoding UTF8 and Cortex would not start). Also repairs that.
  $raw = [IO.File]::ReadAllText($ini)
  $new = $raw.TrimStart([char]0xFEFF)
  if ($new -match '(?m)^\s*allow_elevated_run\s*=\s*(yes|true|1|on)') {
    $new = $new -replace '(?m)^\s*allow_elevated_run\s*=.*$', 'allow_elevated_run = no'
    Say '   neuron.ini: allow_elevated_run set back to no (not needed any more)' Green
  }
  $bytes = [IO.File]::ReadAllBytes($ini)
  $hadBom = $bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF
  if ($hadBom -or $new -ne $raw.TrimStart([char]0xFEFF)) {
    [IO.File]::WriteAllText($ini, $new, (New-Object Text.UTF8Encoding $false))
    if ($hadBom) { Say '   neuron.ini: removed the byte-order mark at its start (Neuron could not read it)' Green }
  }
}
$layers = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers'
try { (Get-Item $layers -ErrorAction Stop).Property | Where-Object { $_ -like '*LM Studio*' -or $_ -like '*lms.exe' } | ForEach-Object {
        Remove-ItemProperty -Path $layers -Name $_ -ErrorAction SilentlyContinue; Say "   LM Studio no longer forced to start as admin: $_" Green } } catch { }

# 4. the admin helper (copies admin-helper.ps1 + cortex-drives.ps1 to C:\ProgramData\LocalAI-AdminHelper, drive readings on)
$ah = Join-Path $N 'Install-AdminHelper.bat'
if (-not (Test-Path (Join-Path $N 'cortex-drives.ps1'))) { Say "4. cortex-drives.ps1 is not in $N yet: let Cortex update from Local-Brain first, then run this again." Red; $Bad++ }
elseif (-not (Test-Path $ah)) { Say "4. Install-AdminHelper.bat is not in $N" Red; $Bad++ }
else {
  Say '4. Installing / updating the admin helper...' Cyan
  $env:AHBAT = $ah
  try { $s2 = [IO.File]::ReadAllText($ah); & ([scriptblock]::Create($s2.Substring($s2.IndexOf('#PS' + 'START')))) }
  catch { Say "   admin helper install failed: $($_.Exception.Message)" Red; $Bad++ }
}
$at = Join-Path $env:ProgramData 'LocalAI-AdminHelper\drives\at.json'
Say '   waiting for the helper''s first drive reading (up to 4 minutes)...' Cyan
for ($i = 0; $i -lt 48 -and -not (Test-Path $at); $i++) { Start-Sleep 5 }
if (Test-Path $at) {
  try { $a = Get-Content $at -Raw | ConvertFrom-Json; Say ("   drive reading done in $($a.took_s) s by $($a.by)" + $(if (@($a.errors).Count) { ' - ' + (@($a.errors) -join '; ') } else { '' })) $(if (@($a.errors).Count) { 'Yellow' } else { 'Green' }) } catch { }
} else { Say '   no drive reading yet: see C:\ProgramData\LocalAI-AdminHelper\logs\helper.log' Yellow; $Bad++ }

# 5. start Cortex again, as you (explorer starts it in your own, normal session)
Start-Process explorer.exe -ArgumentList "`"$N\Neuron.bat`""
$up = $false
for ($i = 0; $i -lt 60 -and -not $up; $i++) { Start-Sleep 2; try { $up = (Invoke-WebRequest "http://127.0.0.1:$port/api/state" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 } catch { } }
if ($up) { Say "5. Cortex is running again, as $me (window: http://127.0.0.1:$port)" Green } else { Say "5. Cortex did not answer yet: see $N\logs\launch.log and neuron.log" Red; $Bad++ }

Say ''
if ($Bad -eq 0) { Say 'DONE. Cortex runs as you; the admin helper reads the drives. Tell Claude Fix-Cortex is done.' Green }
else { Say "Finished with $Bad warning(s) (above). Claude can read $Log." Yellow }
