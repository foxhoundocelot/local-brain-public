# intranet-drives.ps1 - Dec 1 (intranet-drives branch; the owner: "an app that scans the drives on the z440 and asks which ones i
# wanna add ... plus a way to add drives later").
# Runs on the Z440 (Cortex). Lists the PC's drives; he ticks the ones Local-Brain may use, picks read/write or read only per drive
# and (optional) folders whose documents go into the word search. Apply then, per ticked drive:
#   - a folder link (directory junction) <cluster folder>\Drives\<letter>-<name> -> <letter>:\  so every PC sees the drive as
#     N:\Drives\O-Movies (the existing Cluster share and login: no new share, no new drive letter on the other PCs)
#   - the shared login "assetuser" gets Modify (read/write) or Read on that drive (Windows permissions; this is what needs admin)
# Unticked drives: the folder link is removed (the drive's files are never touched) and assetuser's access is taken back, unless it
# had access before the picker gave it.
# Left off by default: the Windows drive (C:), the drive that holds the cluster folder itself (it is already N:) and recovery drives.
# Choices are kept in <cluster folder>\Drives\drives.json, which Local-Brain reads (N:\Drives\drives.json) for the intranet scan.
#
#   Intranet-Drives.bat               the window (asks for admin)
#   -List                             print the drives and the saved choices as JSON (no admin, changes nothing)
#   -Apply <file.json>                apply choices from a file without the window: {"drives":[{"letter":"O","mode":"rw","search":["Docs"]}]}
#   -Root <folder>                    the cluster folder (default: the "Cluster" share's folder, else F:\Cluster)
#   -NoAdmin                          don't ask for admin (tests): folder links only, permissions skipped
param([switch]$Elevated, [switch]$List, [string]$Apply = '', [string]$Root = '', [switch]$NoAdmin)
$ErrorActionPreference = 'Stop'
$User = 'assetuser'
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $List -and -not $Apply -and -not $isAdmin -and -not $NoAdmin) {
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', "`"$PSCommandPath`"", '-Elevated')
    if ($Root) { $a += @('-Root', "`"$Root`"") }
    try { Start-Process powershell -Verb RunAs -ArgumentList $a } catch {
        Add-Type -AssemblyName System.Windows.Forms
        [Windows.Forms.MessageBox]::Show("The drive picker needs admin (it sets who may read and write each drive).`r`nIt was not allowed, so nothing changed.", 'Intranet drives') | Out-Null
    }
    exit 0
}

function Get-ClusterRoot {
    if ($Root) { return $Root.TrimEnd('\') }
    try { $s = Get-SmbShare -Name 'Cluster' -ErrorAction Stop; if ($s.Path) { return $s.Path.TrimEnd('\') } } catch { }
    return 'F:\Cluster'
}
$ClusterRoot = Get-ClusterRoot
$DrivesDir = Join-Path $ClusterRoot 'Drives'
$StateFile = Join-Path $DrivesDir 'drives.json'
$LogFile = Join-Path $DrivesDir 'picker-log.txt'

function Write-Log($t) { try { if (Test-Path $DrivesDir) { Add-Content -Path $LogFile -Value ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $t) } } catch { } }

function Read-State {
    $st = [pscustomobject]@{ drives = @(); seen = @() }
    if (Test-Path $StateFile) {
        try { $j = Get-Content -Raw -Encoding UTF8 $StateFile | ConvertFrom-Json; if ($j) { $st = $j } } catch { }
    }
    return $st
}

function Save-State($drives, $seen) {
    New-Item -ItemType Directory -Force $DrivesDir | Out-Null
    $o = [ordered]@{ updated = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'); pc = $env:COMPUTERNAME; cluster_folder = $ClusterRoot
                     drives = @($drives); seen = @($seen | Sort-Object -Unique) }
    $json = ConvertTo-Json -InputObject $o -Depth 6
    [IO.File]::WriteAllText($StateFile, $json, (New-Object Text.UTF8Encoding $false))
    $readme = Join-Path $DrivesDir 'README.txt'
    if (-not (Test-Path $readme)) {
        Set-Content -Path $readme -Encoding ASCII -Value @(
            'Drives on Local-Brain''s intranet (made by the Cortex drive picker on the Z440).',
            'Each folder here is a link to a whole Z440 drive: N:\Drives\O-Movies is the O: drive.',
            'Deleting files inside a link deletes them on that drive. To take a drive off, untick it in the picker',
            '(Cortex window > Volumes > Intranet drives, or Local-Brain > Nodes > Cortex > pick intranet drives).',
            'drives.json = the picker''s choices; Local-Brain reads it for the intranet search.')
    }
}

function Get-SafeName($t) {
    $n = (([string]$t) -replace '[^A-Za-z0-9 ._-]', '' -replace '\s+', '-' -replace '\.{2,}', '.').Trim('-', '.', ' ')
    if ($n.Length -gt 32) { $n = $n.Substring(0, 32).TrimEnd('-', '.', ' ') }
    return $n
}

function Get-Drives {
    $sys = ($env:SystemDrive).Substring(0, 1).ToUpper()
    $clu = $ClusterRoot.Substring(0, 1).ToUpper()
    $out = @()
    foreach ($d in [IO.DriveInfo]::GetDrives()) {
        if ("$($d.DriveType)" -ne 'Fixed') { continue }
        $L = $d.Name.Substring(0, 1).ToUpper()
        $label = ''; $size = 0; $free = 0; $ready = $d.IsReady
        if ($ready) { try { $label = $d.VolumeLabel; $size = [math]::Round($d.TotalSize / 1GB); $free = [math]::Round($d.AvailableFreeSpace / 1GB) } catch { $ready = $false } }
        $why = ''
        if (-not $ready) { $why = 'not ready' }
        elseif ($L -eq $sys) { $why = 'Windows drive' }
        elseif ($L -eq $clu) { $why = 'holds N: (already on the intranet)' }
        elseif ($label -match 'recovery') { $why = 'recovery partition' }
        $locked = $why -and $why -ne 'recovery partition'
        $out += [pscustomobject]@{ letter = $L; label = $label; size_gb = $size; free_gb = $free; locked = [bool]$locked; why = $why }
    }
    return $out
}

function Test-Junction($p) { try { $i = Get-Item -LiteralPath $p -Force -ErrorAction Stop; return ($i.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 } catch { return $false } }
function Get-JunctionTarget($p) { try { return [string]((Get-Item -LiteralPath $p -Force).Target | Select-Object -First 1) } catch { return '' } }
# Dec 1 2026 (security check): drives.json sits on the Cluster share, which the shared assetuser login can write, and this
# script runs as admin. So nothing from that file is trusted as a path: a folder name must be "<letter>-<safe name>" and the
# link must sit directly in Drives\. The link is removed with .NET (no cmd /c, so no '&' tricks); that removes only the link.
function Remove-Junction($p) { if ($p -and (Test-Junction $p)) { [IO.Directory]::Delete($p, $false) } }
function Test-Letter($L) { return ([string]$L) -cmatch '^[A-Z]$' }
function Test-SafeFolder($folder, $L) {
    $f = [string]$folder
    return (Test-Letter $L) -and $f.Length -le 40 -and $f -cmatch "^$L-[A-Za-z0-9._-]+$" -and $f -notmatch '\.\.'
}
function Get-LinkPath($folder) {
    # the full path of Drives\<folder>, or $null when it would land anywhere else
    try {
        $dir = [IO.Path]::GetFullPath($DrivesDir).TrimEnd('\')
        $full = [IO.Path]::GetFullPath((Join-Path $DrivesDir ([string]$folder)))
        if ([IO.Path]::GetDirectoryName($full).TrimEnd('\') -ieq $dir) { return $full }
    } catch { }
    return $null
}

function Test-UserAce($L) {
    try { return [bool]((Get-Acl -LiteralPath "${L}:\").Access | Where-Object { -not $_.IsInherited -and "$($_.IdentityReference)" -match "\\$User$" }) } catch { return $false }
}

function Invoke-Icacls([string[]]$argv) {
    # long on a big drive (Windows passes the change down to every file): keep the window alive while it runs
    $p = Start-Process -FilePath icacls.exe -ArgumentList $argv -WindowStyle Hidden -PassThru
    while (-not $p.HasExited) { Start-Sleep -Milliseconds 300; if ($script:Gui) { [Windows.Forms.Application]::DoEvents() } }
    return $p.ExitCode
}

function Set-Access($L, $mode) {
    if (-not $isAdmin) { return 'permissions skipped (not admin)' }
    if (-not (Get-LocalUser -Name $User -ErrorAction SilentlyContinue)) { return "no '$User' account on this PC: permissions skipped" }
    $right = if ($mode -eq 'ro') { '(OI)(CI)RX' } else { '(OI)(CI)M' }
    $code = Invoke-Icacls @("${L}:\", '/grant:r', "${User}:$right", '/C', '/Q')
    if ($code -ne 0) { return "permissions: icacls exit $code (some files may have kept their old rights)" }
    if ($mode -eq 'ro') { return "$User may read" } else { return "$User may read and write" }
}

function Remove-Access($L) {
    if (-not $isAdmin) { return 'permissions skipped (not admin)' }
    if (-not (Get-LocalUser -Name $User -ErrorAction SilentlyContinue)) { return 'no account to take back' }
    $code = Invoke-Icacls @("${L}:\", '/remove:g', $User, '/C', '/Q')
    if ($code -eq 0) { return "$User's access taken back" } else { return "taking access back: icacls exit $code" }
}

function Invoke-Apply($choices, $say) {
    # $choices: [{letter, mode, search[]}] = the drives that should be on; every other drive the picker added before comes off
    $st = Read-State
    $old = @{}
    foreach ($d in @($st.drives)) {
        $L0 = ([string]$d.letter).ToUpper()
        if (-not (Test-Letter $L0)) { if ($d.letter) { & $say "drives.json: '$($d.letter)' is not a drive letter - ignored"; Write-Log "ignored bad letter in drives.json: $($d.letter)" }; continue }
        if ($d.folder -and -not (Test-SafeFolder $d.folder $L0)) {
            & $say "${L0}: drives.json had a bad folder name - ignored it (the link name is made again from the drive name)"
            Write-Log "ignored bad folder for ${L0} in drives.json: $($d.folder)"
            $d = $d | Select-Object * -ExcludeProperty folder
        }
        $old[$L0] = $d
    }
    $all = @(Get-Drives)
    $byL = @{}; foreach ($d in $all) { $byL[$d.letter] = $d }
    New-Item -ItemType Directory -Force $DrivesDir | Out-Null
    $keep = @()
    $want = @{}; foreach ($c in @($choices)) { $L0 = ([string]$c.letter).Trim().TrimEnd(':').ToUpper(); if (Test-Letter $L0) { $want[$L0] = $c } }
    foreach ($L in @($want.Keys | Sort-Object)) {
        $c = $want[$L]; $d = $byL[$L]; $o = $old[$L]
        if (-not $d) { & $say "${L}: not on this PC right now - kept as it was"; if ($o) { $keep += $o }; continue }
        if ($d.locked) { & $say "${L}: $($d.why) - left off"; continue }
        $mode = if ($c.mode -eq 'ro') { 'ro' } else { 'rw' }
        if ($o -and $o.folder) { $folder = [string]$o.folder } else { $n = Get-SafeName $d.label; $folder = $(if ($n) { "$L-$n" } else { "$L-Drive" }) }
        $link = Get-LinkPath $folder
        if (-not (Test-SafeFolder $folder $L) -or -not $link) { & $say "${L}: could not make a safe link name ($folder) - skipped"; continue }
        if (Test-Path -LiteralPath $link) {
            if (-not (Test-Junction $link)) { & $say "${L}: $link is a real folder, not a link - skipped (move it away first)"; continue }
            $t = (Get-JunctionTarget $link).TrimEnd('\')
            if ($t -and $t.ToUpper() -ne "${L}:") { & $say "${L}: $folder pointed at $t - fixed"; Remove-Junction $link; New-Item -ItemType Junction -Path $link -Target "${L}:\" | Out-Null }
        } else { New-Item -ItemType Junction -Path $link -Target "${L}:\" | Out-Null }
        $hadBefore = if ($o) { [bool]$o.had_access_before } else { Test-UserAce $L }
        if (-not $o -or $o.mode -ne $mode -or -not $o.acl_set) { & $say "${L}: setting permissions (a big drive can take minutes)..."; $acl = Set-Access $L $mode; $aclSet = $acl -match 'may read' }
        else { $acl = 'permissions unchanged'; $aclSet = $true }
        $search = @(@($c.search) | Where-Object { $_ } | ForEach-Object { ([string]$_).Trim().Trim('\') } | Where-Object { $_ -and $_ -notmatch '\.\.' -and $_ -notmatch ':' })
        $missing = @($search | Where-Object { -not (Test-Path -LiteralPath (Join-Path "${L}:\" $_)) })
        if ($missing.Count) { & $say ("${L}: search folder(s) not found: " + ($missing -join ', ')) }
        $keep += [pscustomobject][ordered]@{ letter = $L; label = $d.label; folder = $folder; mode = $mode; search = @($search)
                                             size_gb = $d.size_gb; free_gb = $d.free_gb; had_access_before = [bool]$hadBefore
                                             acl_set = [bool]$aclSet; added = $(if ($o -and $o.added) { $o.added } else { Get-Date -Format 'yyyy-MM-dd' }) }
        & $say ("${L}: on the intranet as N:\Drives\$folder (" + $(if ($mode -eq 'ro') { 'read only' } else { 'read/write' }) + ") - $acl")
    }
    foreach ($L in @($old.Keys | Sort-Object)) {
        if ($want.ContainsKey($L)) { continue }
        $o = $old[$L]
        if ($o.folder) { $lp = Get-LinkPath $o.folder; if ($lp) { Remove-Junction $lp } }
        if ($o.had_access_before -or -not $o.acl_set) { $acl = 'access left as it was' }
        elseif (-not $byL[$L]) { $acl = 'drive not here: access left as it was' }
        else { $acl = Remove-Access $L }
        & $say "${L}: taken off the intranet (files untouched) - $acl"
    }
    $seen = @(@($st.seen) + @($all | ForEach-Object { $_.letter }) | Where-Object { $_ })
    Save-State $keep $seen
    Write-Log ("applied: " + (($keep | ForEach-Object { "$($_.letter)=$($_.mode)" }) -join ' '))
    return $keep
}

# ---------------------------------------------------------------- no window
if ($List) {
    $st = Read-State
    ConvertTo-Json -Depth 6 -InputObject ([ordered]@{ cluster_folder = $ClusterRoot; drives = @(Get-Drives); saved = @($st.drives); seen = @($st.seen) })
    exit 0
}
if ($Apply) {
    $c = Get-Content -Raw -Encoding UTF8 $Apply | ConvertFrom-Json
    Invoke-Apply @($c.drives) { param($t) Write-Host $t } | Out-Null
    exit 0
}

# ---------------------------------------------------------------- the window
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$script:Gui = $true
$f = New-Object Windows.Forms.Form
$f.Text = "Intranet drives - $env:COMPUTERNAME"; $f.Size = New-Object Drawing.Size(1000, 600); $f.StartPosition = 'CenterScreen'
$f.Font = New-Object Drawing.Font('Segoe UI', 10); $f.MinimumSize = New-Object Drawing.Size(800, 450)
$top = New-Object Windows.Forms.Label; $top.Dock = 'Top'; $top.Height = 52; $top.Padding = New-Object Windows.Forms.Padding(8, 6, 8, 0)
$top.Text = "Tick the drives Local-Brain and Claude may use. Each shows on every PC as N:\Drives\<letter>-<name>.`r`nSearch folders (optional): their documents go into the word search. .zim books anywhere on the drive are found by themselves."
$grid = New-Object Windows.Forms.DataGridView; $grid.Dock = 'Fill'; $grid.AllowUserToAddRows = $false; $grid.AllowUserToDeleteRows = $false
$grid.RowHeadersVisible = $false; $grid.SelectionMode = 'CellSelect'; $grid.AutoSizeColumnsMode = 'Fill'; $grid.BackgroundColor = [Drawing.Color]::White
function Add-Col($type, $name, $head, $w, $ro) { $c = New-Object $type; $c.Name = $name; $c.HeaderText = $head; $c.FillWeight = $w; $c.ReadOnly = $ro; [void]$grid.Columns.Add($c); return $c }
[void](Add-Col 'Windows.Forms.DataGridViewCheckBoxColumn' 'on' 'Add' 6 $false)
[void](Add-Col 'Windows.Forms.DataGridViewTextBoxColumn' 'L' 'Drive' 6 $true)
[void](Add-Col 'Windows.Forms.DataGridViewTextBoxColumn' 'label' 'Name' 18 $true)
[void](Add-Col 'Windows.Forms.DataGridViewTextBoxColumn' 'size' 'Size' 9 $true)
[void](Add-Col 'Windows.Forms.DataGridViewTextBoxColumn' 'free' 'Free' 9 $true)
[void](Add-Col 'Windows.Forms.DataGridViewTextBoxColumn' 'now' 'Now' 22 $true)
$acc = Add-Col 'Windows.Forms.DataGridViewComboBoxColumn' 'mode' 'Access' 13 $false; [void]$acc.Items.AddRange(@('read/write', 'read only'))
[void](Add-Col 'Windows.Forms.DataGridViewTextBoxColumn' 'search' 'Search folders (; between)' 22 $false)
$bc = Add-Col 'Windows.Forms.DataGridViewButtonColumn' 'pick' '' 9 $false; $bc.Text = 'Folder...'; $bc.UseColumnTextForButtonValue = $true
$log = New-Object Windows.Forms.TextBox; $log.Dock = 'Bottom'; $log.Height = 120; $log.Multiline = $true; $log.ReadOnly = $true; $log.ScrollBars = 'Vertical'
$log.Font = New-Object Drawing.Font('Consolas', 9)
$bar = New-Object Windows.Forms.FlowLayoutPanel; $bar.Dock = 'Bottom'; $bar.Height = 46; $bar.FlowDirection = 'RightToLeft'; $bar.Padding = New-Object Windows.Forms.Padding(6)
function Add-Btn($t) { $b = New-Object Windows.Forms.Button; $b.Text = $t; $b.AutoSize = $true; $b.Height = 32; $bar.Controls.Add($b); return $b }
$bClose = Add-Btn 'Close'; $bApply = Add-Btn 'Apply'; $bScan = Add-Btn 'Rescan drives'
$f.Controls.Add($grid); $f.Controls.Add($top); $f.Controls.Add($bar); $f.Controls.Add($log)
$grid.BringToFront()
function Say($t) { $log.AppendText($t + "`r`n"); [Windows.Forms.Application]::DoEvents() }

function Fill-Grid {
    $grid.Rows.Clear()
    $st = Read-State
    $saved = @{}; foreach ($d in @($st.drives)) { if ($d.letter) { $saved[[string]$d.letter] = $d } }
    $seen = @($st.seen); $first = -not (Test-Path $StateFile)
    $new = 0
    foreach ($d in @(Get-Drives)) {
        $s = $saved[$d.letter]
        $isNew = (-not $first) -and ($seen -notcontains $d.letter)
        if ($isNew) { $new++ }
        if ($d.why) { $now = $d.why } elseif ($s) { $now = 'on the intranet' } elseif ($isNew) { $now = 'NEW drive' } else { $now = 'not on the intranet' }
        $on = (-not $d.why) -and ([bool]$s -or $first -or $isNew)
        $mode = if ($s -and $s.mode -eq 'ro') { 'read only' } else { 'read/write' }
        $srch = if ($s) { (@($s.search) | Where-Object { $_ }) -join '; ' } else { '' }
        $i = $grid.Rows.Add($on, "$($d.letter):", $d.label, ('{0:n0} GB' -f $d.size_gb), ('{0:n0} GB' -f $d.free_gb), $now, $mode, $srch)
        $r = $grid.Rows[$i]
        if ($d.locked) { $r.ReadOnly = $true; $r.DefaultCellStyle.ForeColor = [Drawing.Color]::Gray }
        elseif ($isNew) { $r.DefaultCellStyle.BackColor = [Drawing.Color]::FromArgb(255, 248, 220) }
    }
    $nt = if ($new) { ", $new new since last time" } else { '' }
    Say ("Found {0} drive(s){1}. Cluster folder: {2}" -f $grid.Rows.Count, $nt, $ClusterRoot)
    if ($first) { Say 'First run: every drive except the Windows drive, N:''s own drive and recovery partitions is ticked. Untick the ones to leave off, then Apply.' }
    if (-not $isAdmin) { Say 'Not running as admin: folder links only, permissions are skipped.' }
}

$grid.Add_CellContentClick({
    param($s, $e)
    if ($e.RowIndex -lt 0 -or $grid.Columns[$e.ColumnIndex].Name -ne 'pick' -or $grid.Rows[$e.RowIndex].ReadOnly) { return }
    $r = $grid.Rows[$e.RowIndex]; $root = ([string]$r.Cells['L'].Value).Substring(0, 1) + ':\'
    $dlg = New-Object Windows.Forms.FolderBrowserDialog; $dlg.SelectedPath = $root; $dlg.Description = "A folder on $root whose documents go into the search"
    if ($dlg.ShowDialog() -eq 'OK') {
        if (-not $dlg.SelectedPath.ToUpper().StartsWith($root.ToUpper())) { Say "Pick a folder on $root."; return }
        $rel = $dlg.SelectedPath.Substring($root.Length).TrimEnd('\')
        if (-not $rel) { Say 'The whole drive is too big for the word search (5,000 files max): pick a folder on it.'; return }
        $cur = @(([string]$r.Cells['search'].Value) -split ';' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        if ($cur -notcontains $rel) { $cur += $rel }
        $r.Cells['search'].Value = $cur -join '; '; $r.Cells['on'].Value = $true
    }
})

$bScan.Add_Click({ Fill-Grid })
$bClose.Add_Click({ $f.Close() })
$bApply.Add_Click({
    $grid.EndEdit()
    $choices = @()
    foreach ($r in $grid.Rows) {
        if ($r.ReadOnly -or -not [bool]$r.Cells['on'].Value) { continue }
        $m = if ($r.Cells['mode'].Value -eq 'read only') { 'ro' } else { 'rw' }
        $choices += [pscustomobject]@{ letter = ([string]$r.Cells['L'].Value).Substring(0, 1); mode = $m
                                       search = @(([string]$r.Cells['search'].Value) -split ';' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }
    }
    $bApply.Enabled = $false; $f.Cursor = [Windows.Forms.Cursors]::WaitCursor
    try { Invoke-Apply $choices { param($t) Say $t } | Out-Null; Say 'Done. Local-Brain picks the drives up within the hour, or at once with /added in its chat.' }
    catch { Say ('Failed: ' + $_.Exception.Message) }
    finally { $bApply.Enabled = $true; $f.Cursor = [Windows.Forms.Cursors]::Default }
    Fill-Grid
})

$f.Add_Shown({ Fill-Grid })
[void]$f.ShowDialog()
