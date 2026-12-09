# Connect-Drives.ps1 - Nov 22 - one window for the shared drives (written by Claude for Owner).
#   On the Z440 (the hub): set the password of the hidden "assetuser" account that the other PCs log in with.
#   On every other PC: type the hub IP + the assetuser password, tick the drives, click Connect.
#     N: = \\<hub>\Cluster (Unity builds, cluster work)   S: = \\<hub>\AssetLibrary (shared Unity assets)
# The password is only typed into this window; it is saved in Windows Credential Manager, nowhere else.
param([switch]$Elevated)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$hubName = 'STORAGE-PC'; $hubIp = '192.168.1.126'
$isHub = $env:COMPUTERNAME -ieq $hubName
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isHub -and -not $admin) {
    Add-Type -AssemblyName System.Windows.Forms
    [Windows.Forms.MessageBox]::Show("On the Z440 this needs admin. Right-click Connect-Drives.bat and pick 'Run as administrator'.", 'Connect-Drives') | Out-Null
    exit 1
}

$f = New-Object Windows.Forms.Form
$f.Text = if ($isHub) { "Shared drives - hub ($env:COMPUTERNAME)" } else { "Connect shared drives - $env:COMPUTERNAME" }
$f.Size = New-Object Drawing.Size(520, 470); $f.StartPosition = 'CenterScreen'; $f.FormBorderStyle = 'FixedDialog'; $f.MaximizeBox = $false
$f.Font = New-Object Drawing.Font('Segoe UI', 10)
$y = 16
function Lbl($t, $yy, $h = 22) { $l = New-Object Windows.Forms.Label; $l.Text = $t; $l.Location = New-Object Drawing.Point(16, $yy); $l.Size = New-Object Drawing.Size(470, $h); $f.Controls.Add($l); $l }
function Box($yy, $txt = '', $pw = $false) { $b = New-Object Windows.Forms.TextBox; $b.Location = New-Object Drawing.Point(180, $yy); $b.Size = New-Object Drawing.Size(300, 26); $b.Text = $txt; if ($pw) { $b.UseSystemPasswordChar = $true }; $f.Controls.Add($b); $b }
function Lbl2($t, $yy) { $l = New-Object Windows.Forms.Label; $l.Text = $t; $l.Location = New-Object Drawing.Point(16, ($yy + 3)); $l.Size = New-Object Drawing.Size(160, 22); $f.Controls.Add($l) }
$log = New-Object Windows.Forms.TextBox; $log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'
$log.Location = New-Object Drawing.Point(16, 250); $log.Size = New-Object Drawing.Size(464, 130); $log.Font = New-Object Drawing.Font('Consolas', 9)
$f.Controls.Add($log)
function Say($t) { $log.AppendText($t + "`r`n"); [Windows.Forms.Application]::DoEvents() }
$btn = New-Object Windows.Forms.Button; $btn.Location = New-Object Drawing.Point(330, 390); $btn.Size = New-Object Drawing.Size(150, 32); $f.Controls.Add($btn)

if ($isHub) {
    Lbl "This is the hub. Set the password the other PCs use (account: assetuser)." $y 40 | Out-Null; $y += 50
    Lbl2 'New password' $y; $p1 = Box $y '' $true; $y += 36
    Lbl2 'Type it again' $y; $p2 = Box $y '' $true; $y += 40
    Lbl "Save it in your password manager. The Dell / MSI / AM5 then need it once (run this window there)." $y 40 | Out-Null
    $btn.Text = 'Set password'
    $btn.Add_Click({
        if ($p1.Text.Length -lt 4) { Say 'Pick a password of at least 4 characters.'; return }
        if ($p1.Text -ne $p2.Text) { Say 'The two passwords are different - type them again.'; return }
        try {
            $sec = ConvertTo-SecureString $p1.Text -AsPlainText -Force
            if (Get-LocalUser -Name 'assetuser' -ErrorAction SilentlyContinue) { Set-LocalUser -Name 'assetuser' -Password $sec -PasswordNeverExpires $true; Say 'assetuser password changed.' }
            else { New-LocalUser -Name 'assetuser' -Password $sec -PasswordNeverExpires -AccountNeverExpires -Description 'Shared drives login for the other PCs' | Out-Null; Say 'assetuser account created.' }
            foreach ($s in 'Cluster', 'AssetLibrary') {
                if (Get-SmbShare -Name $s -ErrorAction SilentlyContinue) {
                    Grant-SmbShareAccess -Name $s -AccountName 'assetuser' -AccessRight Full -Force -ErrorAction SilentlyContinue | Out-Null
                    $path = (Get-SmbShare -Name $s).Path; icacls $path /grant 'assetuser:(OI)(CI)M' /T /C /Q | Out-Null
                    Say "share $s ($path): assetuser has access."
                } else { Say "share $s not found on this PC." }
            }
            Set-NetFirewallRule -DisplayGroup 'File and Printer Sharing' -Profile Private -Enabled True -ErrorAction SilentlyContinue
            Say 'DONE. Now run Connect-Drives on the other PCs with this password.'
            $p1.Text = ''; $p2.Text = ''
        } catch { Say ('Failed: ' + $_.Exception.Message) }
    })
} else {
    Lbl "Connect this PC to the Z440's shared drives." $y | Out-Null; $y += 30
    Lbl2 'Hub IP' $y; $ip = Box $y $hubIp; $y += 34
    Lbl2 'Login' $y; $us = Box $y "$hubName\assetuser"; $y += 34
    Lbl2 'Password' $y; $pw = Box $y '' $true; $y += 36
    $cN = New-Object Windows.Forms.CheckBox; $cN.Text = 'N:  Cluster (Unity builds)'; $cN.Checked = $true; $cN.Location = New-Object Drawing.Point(16, $y); $cN.Size = New-Object Drawing.Size(230, 24); $f.Controls.Add($cN)
    $cS = New-Object Windows.Forms.CheckBox; $cS.Text = 'S:  Asset Library'; $cS.Checked = $true; $cS.Location = New-Object Drawing.Point(250, $y); $cS.Size = New-Object Drawing.Size(230, 24); $f.Controls.Add($cS); $y += 30
    $btn.Text = 'Connect'
    $btn.Add_Click({
        $server = $ip.Text.Trim(); if (-not $server) { Say 'Type the hub IP.'; return }
        if (-not $pw.Text) { Say 'Type the password (set it on the Z440 with this same window).'; return }
        Say "checking $server port 445 ..."
        $ok = $false; try { $c = New-Object Net.Sockets.TcpClient; $ar = $c.BeginConnect($server, 445, $null, $null); $ok = $ar.AsyncWaitHandle.WaitOne(3000) -and $c.Connected; $c.Close() } catch { }
        if (-not $ok) { Say "Can't reach $server on the file-sharing port. Is the Z440 on? Is this PC's network set to Private (Settings > Network > your connection > Private)?"; return }
        cmdkey /delete:$server 2>&1 | Out-Null
        cmdkey /add:$server /user:$($us.Text.Trim()) /pass:$($pw.Text) 2>&1 | Out-Null
        Say 'login saved in Credential Manager.'
        $want = @(); if ($cN.Checked) { $want += , @('N:', 'Cluster') }; if ($cS.Checked) { $want += , @('S:', 'AssetLibrary') }
        foreach ($w in $want) {
            $L = $w[0]; $sh = $w[1]; $unc = "\\$server\$sh"
            $cur = $null; try { $cur = (Get-SmbMapping -LocalPath $L -ErrorAction Stop).RemotePath } catch { }
            if ($cur) { if ($cur -ieq $unc) { Say "$L already = $unc"; continue } else { net use $L /delete /y 2>&1 | Out-Null; Say "$L was $cur - replaced." } }
            elseif (Test-Path "$L\") { Say "$L is a local drive on this PC - skipped (tell Claude to pick another letter)."; continue }
            $out = cmd /c "net use $L $unc /persistent:yes < nul 2>&1"
            if ($LASTEXITCODE -eq 0 -and (Test-Path "$L\")) { Say "$L connected to $unc" }
            else {
                $msg = ($out | Out-String).Trim()
                if ($msg -match 'error 86|password') { Say "$L : wrong password or login." }
                elseif ($msg -match 'error 53|error 67') { Say "$L : network path not found - set this PC's network to Private." }
                elseif ($msg -match 'error 5\b|Access is denied') { Say "$L : access denied - run this window on the Z440 once (it gives assetuser access)." }
                else { Say "$L : $msg" }
            }
        }
        $pw.Text = ''
        Say 'done.'
    })
}
$f.AcceptButton = $btn
[void]$f.ShowDialog()
