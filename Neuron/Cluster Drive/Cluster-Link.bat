<# : batch part (PowerShell sees this as a comment)
@echo off
rem Cluster-Link.bat - Nov 24 - written by Claude for Owner. ONE file, run it on every PC (Z440 first).
rem   Z440 (hub): unlocks assetuser, sets its password, checks the shares + firewall.
rem   Every other PC: wipes old saved logins for the Z440, saves the right one, maps N: (Cluster) and S: (Asset Library).
title Cluster-Link - %COMPUTERNAME%
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for admin ...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f='%~f0'; iex ((Get-Content -LiteralPath $f -Raw) -replace '(?s)^.*?\r?\n#>\r?\n','')"
echo.
pause
exit /b
#>
# ---------------------------------------------------------------- PowerShell part
$hubName = 'STORAGE-PC'; $hubIp = '192.168.1.126'
$isHub = $env:COMPUTERNAME -ieq $hubName
$logDir = 'C:\ProgramData\Cluster-Link'; New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir 'cluster-link.txt'
function Say($t, $c = 'White') { Write-Host $t -ForegroundColor $c; try { Add-Content $log "$(Get-Date -Format 'MM-dd HH:mm:ss')  $t" } catch { } }
function AskPw($prompt) {
    $s = Read-Host $prompt -AsSecureString
    [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
Say ""
Say "=== Cluster-Link on $env:COMPUTERNAME ($(if ($isHub) { 'HUB - the Z440' } else { 'client' })) ===" Cyan

# --- every PC: network set to Private (file sharing is only open on Private networks) + file sharing on
try {
    Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | ForEach-Object {
        Set-NetConnectionProfile -InterfaceIndex $_.InterfaceIndex -NetworkCategory Private; Say "network '$($_.Name)' was Public - now Private" Yellow }
} catch { Say "could not check the network type: $($_.Exception.Message)" Yellow }
Set-NetFirewallRule -DisplayGroup 'File and Printer Sharing' -Profile Private -Enabled True -ErrorAction SilentlyContinue
Set-NetFirewallRule -DisplayGroup 'Network Discovery' -Profile Private -Enabled True -ErrorAction SilentlyContinue
Say "file sharing + network discovery: on (Private networks only)"

if ($isHub) {
    # ------------------------------------------------------------ HUB
    $u = Get-LocalUser -Name 'assetuser' -ErrorAction SilentlyContinue
    if (-not $u) { Say "no assetuser account yet - it will be created" Yellow }
    Say ""
    Say "Type a password for assetuser (the login the other PCs use). Write it down - every PC needs it once." Cyan
    do {
        $p1 = AskPw 'assetuser password'; $p2 = AskPw 'same password again'
        if ($p1 -ne $p2) { Say 'they are different - try again' Red } elseif ($p1.Length -lt 4) { Say 'at least 4 characters' Red; $p1 = $null }
    } until ($p1 -and $p1 -eq $p2)
    $sec = ConvertTo-SecureString $p1 -AsPlainText -Force; $p1 = $null; $p2 = $null
    if ($u) { Set-LocalUser -Name 'assetuser' -Password $sec -PasswordNeverExpires $true; Say 'assetuser password set' Green }
    else { New-LocalUser -Name 'assetuser' -Password $sec -PasswordNeverExpires -AccountNeverExpires -Description 'Shared drives login for the other PCs' | Out-Null; Say 'assetuser created' Green }
    Enable-LocalUser -Name 'assetuser'
    try { $a = [ADSI]"WinNT://./assetuser,user"; if ($a.IsAccountLocked) { $a.IsAccountLocked = $false; $a.SetInfo(); Say 'assetuser was LOCKED OUT - unlocked' Green } else { Say 'assetuser is not locked' } } catch { Say "unlock failed: $($_.Exception.Message)" Red }
    # keep assetuser off the login screen (it is only for the shares)
    $k = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList'
    New-Item $k -Force | Out-Null; Set-ItemProperty $k -Name 'assetuser' -Value 0 -Type DWord

    $shares = @(@('Cluster', 'F:\Cluster'), @('AssetLibrary', 'C:\AssetLibrary'))
    foreach ($s in $shares) {
        $name = $s[0]; $path = $s[1]
        if (-not (Test-Path $path)) { Say "$path is missing - share $name skipped (is that drive online?)" Red; continue }
        if (-not (Get-SmbShare -Name $name -ErrorAction SilentlyContinue)) { New-SmbShare -Name $name -Path $path -FullAccess 'Administrators', 'assetuser' | Out-Null; Say "shared $path as \\$hubName\$name" Green }
        Grant-SmbShareAccess -Name $name -AccountName 'assetuser' -AccessRight Full -Force | Out-Null
        icacls $path /grant 'assetuser:(OI)(CI)M' /C /Q | Out-Null
        Say "share $name ($path): assetuser has access" Green
    }
    Say ""
    $lt = (net accounts | Select-String 'Lockout threshold').ToString()
    Say "lockout rule now: $lt"
    $ans = Read-Host "Turn OFF account lockout on the Z440? A PC with an old password then just fails instead of locking everyone out. (y/n)"
    if ($ans -match '^[yY]') { net accounts /lockoutthreshold:0 | Out-Null; Say 'lockout turned off on the Z440' Green } else { Say 'lockout left as it was' }
    Say ""
    Say "HUB DONE. Now run Cluster-Link.bat on the Dell, the AM5 and the other PCs with that same password." Green
    return
}

# ---------------------------------------------------------------- CLIENT
# 1) is the Z440 there at all?
$ok = $false; try { $c = New-Object Net.Sockets.TcpClient; $ar = $c.BeginConnect($hubIp, 445, $null, $null); $ok = $ar.AsyncWaitHandle.WaitOne(3000) -and $c.Connected; $c.Close() } catch { }
if (-not $ok) { Say "Can't reach the Z440 ($hubIp) on the file-sharing port. Is it on? Was Cluster-Link run on it first?" Red; return }
Say "Z440 answers on $hubIp" Green

# 2) find what on this PC is still using the Z440 (old mapped drives, saved logins, tasks) and clear it
$targets = @($hubIp, $hubName, $hubName.ToLower(), "$hubName.local")
foreach ($m in (Get-SmbMapping -ErrorAction SilentlyContinue)) {
    if ($m.RemotePath -match [regex]::Escape($hubIp) -or $m.RemotePath -match $hubName) { net use $m.LocalPath /delete /y 2>&1 | Out-Null; Say "removed old mapping $($m.LocalPath) -> $($m.RemotePath)" }
}
net use "\\$hubIp\IPC$" /delete /y 2>&1 | Out-Null; net use "\\$hubName\IPC$" /delete /y 2>&1 | Out-Null
$list = cmdkey /list | Out-String
$gone = 0
foreach ($line in ($list -split "`r?`n")) {
    if ($line -match 'Target:\s*(.+)$') {
        $t = $Matches[1].Trim(); $tt = $t -replace '^(Domain|LegacyGeneric):target=', ''
        if ($tt -match [regex]::Escape($hubIp) -or $tt -match $hubName) { cmdkey /delete:"$t" 2>&1 | Out-Null; cmdkey /delete:"$tt" 2>&1 | Out-Null; $gone++ }
    }
}
Say "old saved logins for the Z440 removed: $gone"
$tasks = @(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { ($_.Actions | Out-String) -match "$hubName|$([regex]::Escape($hubIp))|\bN:\\|\bS:\\" })
foreach ($t in $tasks) { Say "note: scheduled task '$($t.TaskPath)$($t.TaskName)' uses the Z440 shares (runs as $($t.Principal.UserId))" Yellow }

# 3) one password try only (a wrong one is NOT retried, so it can't lock the account again)
Say ""
$pw = AskPw "assetuser password (the one you set on the Z440)"
$out = cmd /c "net use \\$hubIp\IPC$ /user:$hubName\assetuser `"$pw`" 2>&1"
if ($LASTEXITCODE -ne 0) {
    $pw = $null
    if (($out | Out-String) -match '1909|locked') { Say "The account is LOCKED on the Z440 - run Cluster-Link on the Z440 first (it unlocks it)." Red }
    else { Say "That password didn't work (not saved, not retried). Run this again with the right one." Red }
    return
}
net use "\\$hubIp\IPC$" /delete /y 2>&1 | Out-Null
foreach ($t in @($hubIp, $hubName)) { cmdkey /add:$t /user:"$hubName\assetuser" /pass:"$pw" | Out-Null }
$pw = $null
Say "password OK - saved in Credential Manager (for $hubIp and $hubName)" Green

# 4) map the drives for the normal user too (an admin window's drives are invisible to normal apps without this)
Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' -Name 'EnableLinkedConnections' -Value 1 -Type DWord
foreach ($w in @(@('N:', 'Cluster'), @('S:', 'AssetLibrary'))) {
    $L = $w[0]; $unc = "\\$hubIp\$($w[1])"
    if ((Test-Path "$L\") -and -not (Get-SmbMapping -LocalPath $L -ErrorAction SilentlyContinue)) { Say "$L is a local drive on this PC - skipped" Yellow; continue }
    cmd /c "net use $L $unc /persistent:yes < nul" 2>&1 | Out-Null
    if (Test-Path "$L\") { Say "$L = $unc" Green } else { Say "$L could not be mapped ($unc)" Red }
}
# also map them as the logged-in user (non-admin) so Explorer shows them right away
$me = (Get-CimInstance Win32_ComputerSystem).UserName
if ($me) {
    $cmd = "net use N: \\$hubIp\Cluster /persistent:yes < nul & net use S: \\$hubIp\AssetLibrary /persistent:yes < nul"
    try {
        $tn = 'Cluster-Link-map'; $act = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c $cmd"
        $pr = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $tn -Action $act -Principal $pr -Force | Out-Null
        Start-ScheduledTask -TaskName $tn; Start-Sleep 4; Unregister-ScheduledTask -TaskName $tn -Confirm:$false
        Say "drives mapped for $me too" Green
    } catch { Say "(could not map for $me directly - a sign-out/in or restart shows them)" Yellow }
}
if (Test-Path 'N:\') { try { New-Item -ItemType Directory -Force 'N:\Logs' | Out-Null; Add-Content 'N:\Logs\joined.txt' "$(Get-Date -Format 'yyyy-MM-dd HH:mm')  $env:COMPUTERNAME linked (Cluster-Link)"; Say "wrote N:\Logs\joined.txt - read/write works" Green } catch { Say "N: is there but not writable - run Cluster-Link on the Z440 again" Red } }
Say ""
Say "CLIENT DONE." Green
