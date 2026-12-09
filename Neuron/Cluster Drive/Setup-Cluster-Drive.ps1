# Setup-Cluster-Drive.ps1 - one shared drive for the whole AI cluster, on the Z440's JBOD.
#   On the Z440 (STORAGE-PC): creates F:\Cluster and shares it as \\STORAGE-PC\Cluster (needs admin - it asks).
#   On every other PC: maps that share as N: for your normal user (no admin), and it comes back after a restart.
# Uses the same hidden "assetuser" login as the Asset Library (S:). Safe to run again.
param([switch]$Elevated)
$hubName  = 'STORAGE-PC'
$hubIp    = '192.168.1.126'
$share    = 'Cluster'
$hubPath  = 'F:\Cluster'
$letter   = 'N:'
$log      = Join-Path $PSScriptRoot ("Logs\cluster-drive-$env:COMPUTERNAME.txt")
New-Item -ItemType Directory -Force (Split-Path $log) -ErrorAction SilentlyContinue | Out-Null
function Say($t, $c = 'White') { Write-Host $t -ForegroundColor $c; try { Add-Content $log "$(Get-Date -Format 'MM-dd HH:mm:ss')  $t" } catch { } }
$isHub = $env:COMPUTERNAME -ieq $hubName
Say "=== Cluster drive setup on $env:COMPUTERNAME ($(if ($isHub) { 'HUB' } else { 'client' })) ===" Cyan

if ($isHub) {
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $admin) {
        Say "Asking for admin (needed to create the share) ..." Yellow
        Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',"`"$PSCommandPath`"",'-Elevated' -Wait
        # map N: as the normal user (an admin window's drive mappings are invisible to normal apps)
        if (-not (Test-Path "$letter\")) { net use $letter "\\localhost\$share" /persistent:yes | Out-Null }
        if (Test-Path "$letter\") { Say "N: is mapped on the hub too." Green } else { Say "Could not map N: here - run this again." Red }
        return
    }
    if (-not (Test-Path 'F:\')) { Say "There is no F: drive on this PC. Is the JBOD online?" Red; return }
    $vol = Get-Volume -DriveLetter F -ErrorAction SilentlyContinue
    if ($vol) { Say ("F: = '{0}', {1:n0} GB free of {2:n0} GB" -f $vol.FileSystemLabel, ($vol.SizeRemaining/1GB), ($vol.Size/1GB)) }
    foreach ($d in 'Generated','Work\pictures','Work\inbox','Backups','Logs') { New-Item -ItemType Directory -Force (Join-Path $hubPath $d) | Out-Null }
    Set-Content (Join-Path $hubPath '_ClusterInfo.txt') @(
        "Cluster drive - $hubPath on $hubName, shared as \\$hubName\$share (N: on every PC)",
        "Generated\      finished assets copied here by the Dell (Sync-Assets)",
        "Work\pictures\  pictures made by Neurons (e.g. the 5060) for the Dell's 3D step",
        "Work\inbox\     anything you want a machine to pick up",
        "Backups\        backups",
        "Logs\           logs from any machine") -Encoding ASCII
    $users = @('Administrators')
    if (Get-LocalUser -Name 'assetuser' -ErrorAction SilentlyContinue) { $users += 'assetuser' } else { Say "Note: local account 'assetuser' not found - other PCs will need a Z440 login." Yellow }
    $me = (Get-CimInstance Win32_ComputerSystem).UserName; if ($me) { $users += $me }
    foreach ($u in $users) { icacls $hubPath /grant "${u}:(OI)(CI)M" /T /C /Q | Out-Null }
    if (Get-SmbShare -Name $share -ErrorAction SilentlyContinue) { Say "Share '$share' already exists - keeping it." DarkGray }
    else { New-SmbShare -Name $share -Path $hubPath -FullAccess $users -Description 'AI cluster shared drive' | Out-Null; Say "Shared $hubPath as \\$hubName\$share" Green }
    Set-NetFirewallRule -DisplayGroup 'File and Printer Sharing' -Profile Private -Enabled True -ErrorAction SilentlyContinue
    Say "HUB DONE." Green
    Start-Sleep 3
    return
}

# ---- client ----
if (Test-Path "$letter\") {
    $rp = ''; try { $rp = (Get-SmbMapping -LocalPath $letter -ErrorAction Stop).RemotePath } catch { }
    if ($rp -like "*\$share") { Say "N: is already mapped to $rp - nothing to do." Green; return }
    Say "N: is already used by something else ($rp). Free it or tell Claude to pick another letter." Red; return
}
# reuse the same server name/IP the Asset Library (S:) uses, so Windows reuses its saved login
$server = $null
try { $s = (Get-SmbMapping -LocalPath 'S:' -ErrorAction Stop).RemotePath; if ($s -match '^\\\\([^\\]+)\\') { $server = $Matches[1] } } catch { }
$targets = @($server, $hubIp, $hubName) | Where-Object { $_ } | Select-Object -Unique
foreach ($t in $targets) {
    Say "Trying \\$t\$share ..."
    # Nov 22: feed net use an empty stdin - otherwise it silently waits for a user name nobody can see
    cmd /c "net use $letter \\$t\$share /persistent:yes < nul" 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0 -and (Test-Path "$letter\")) { Say "N: mapped to \\$t\$share" Green; break }
}
if (-not (Test-Path "$letter\")) {
    Say "No saved login worked. Enter the assetuser password when asked (same as for the Asset Library)." Yellow
    # Nov 22: save the login with cmdkey first (it asks for the password here, visibly), then map without /savecred
    cmdkey /add:$hubIp /user:"$hubName\assetuser" /pass
    net use $letter "\\$hubIp\$share" /persistent:yes
}
if (Test-Path "$letter\") {
    Say "CLIENT DONE - N: is the cluster drive." Green
    try { Add-Content "$letter\Logs\joined.txt" "$(Get-Date -Format 'yyyy-MM-dd HH:mm')  $env:COMPUTERNAME mapped N:" } catch { Say "(mapped, but can't write to it yet - check the share permissions on the Z440)" Yellow }
} else { Say "FAILED to map N:. Is the Z440 on, and was this run on the Z440 first?" Red }
