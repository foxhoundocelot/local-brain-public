@echo off
rem Start-On-Boot.bat - makes THIS PC start Neuron (or Cortex) by itself after a power-on or restart, with no one there.
rem Double-click, say Yes to admin. Neuron already starts when someone signs in; this turns on Windows auto sign-in,
rem so the PC signs in by itself and Neuron starts. You type this PC's password once, in Windows' own window
rem (it is stored by Windows, encrypted; nobody else sees it). Undo: run it again and tick the box back on.
rem Safe to run again. Log: logs\Start-On-Boot-Log.txt
set "SOBBAT=%~f0"
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath $env:SOBBAT -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:SOBBAT); iex ($s.Substring($s.IndexOf('#PS'+'START')))"
echo.
pause
exit /b

#PSSTART
$ErrorActionPreference = 'Continue'
$Here = Split-Path $env:SOBBAT
New-Item -ItemType Directory -Force -Path (Join-Path $Here 'logs') -ErrorAction SilentlyContinue | Out-Null
$Log = Join-Path $Here 'logs\Start-On-Boot-Log.txt'
function Say($t, $c = 'Gray') { Write-Host $t -ForegroundColor $c; try { Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $t) } catch { } }
Say "=== Start on boot: $env:COMPUTERNAME ===" Cyan

# 1. does Neuron start at sign-in? (Neuron-Setup / Fix-Neuron-PC make a "Neuron" task or a Startup shortcut; Cortex has a "Cortex" task)
$how = @()
foreach ($n in 'Neuron', 'Cortex') {
    $t = Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue
    if ($t -and ($t.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger' })) { $how += "the ""$n"" task" }
}
$sh = New-Object -ComObject WScript.Shell
foreach ($d in [Environment]::GetFolderPath('Startup'), [Environment]::GetFolderPath('CommonStartup')) {
    Get-ChildItem $d -Filter '*.lnk' -ErrorAction SilentlyContinue | Where-Object {
        $l = $sh.CreateShortcut($_.FullName); ($l.TargetPath + ' ' + $l.Arguments) -match 'Neuron'
    } | ForEach-Object { $how += "the Startup shortcut $($_.Name)" }
}
if ($how) { Say ("1. Neuron starts at sign-in through " + ($how -join ' and ')) Green }
else { Say '1. Nothing starts Neuron at sign-in here. Run Fix-Neuron-PC.bat (Neuron folder on the stick or N:\) first, then this again.' Red; return }

# 2. auto sign-in. Windows 11 hides the netplwiz tick box while "Windows Hello sign-in only" is on: this shows it again.
$pl = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\PasswordLess\Device'
try {
    if (-not (Test-Path $pl)) { New-Item -Path $pl -Force | Out-Null }
    Set-ItemProperty -Path $pl -Name DevicePasswordLessBuildVersion -Value 0 -Type DWord
    Say '2. The auto sign-in box is shown in the next window' Green
} catch { Say "2. Could not show the auto sign-in box: $($_.Exception.Message)" Yellow }
$wl = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
$before = (Get-ItemProperty $wl -Name AutoAdminLogon -ErrorAction SilentlyContinue).AutoAdminLogon
Write-Host ''
Write-Host '   In the "User Accounts" window that opens now:' -ForegroundColor White
Write-Host "     a) click your name ($env:USERNAME)" -ForegroundColor White
Write-Host '     b) UNTICK "Users must enter a user name and password to use this computer"' -ForegroundColor White
Write-Host '     c) click OK, then type this PC''s password twice (the Windows / Microsoft account password, not the PIN)' -ForegroundColor White
Write-Host '   (Already off, or want it back? Tick the box and click OK.)' -ForegroundColor DarkGray
Write-Host ''
Start-Process netplwiz.exe -Wait

# 3. result
$after = (Get-ItemProperty $wl -Name AutoAdminLogon -ErrorAction SilentlyContinue).AutoAdminLogon
if ($after -eq '1') { Say "3. Auto sign-in is ON for $((Get-ItemProperty $wl -Name DefaultUserName -ErrorAction SilentlyContinue).DefaultUserName). After a restart this PC signs in and Neuron starts by itself." Green }
else { Say '3. Auto sign-in is OFF: after a restart someone must sign in before Neuron starts. Run this again to turn it on.' Yellow }
if ($before -ne $after) { Say "   (changed from '$before' to '$after')" DarkGray }
