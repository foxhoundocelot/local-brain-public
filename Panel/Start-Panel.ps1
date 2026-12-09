# Start-Panel.ps1 - starts Local-Brain (the LocalAI control panel) if it isn't running and opens it in its own window.
#   -StartAll : also start the AI programs (GPU log, chat AI, ComfyUI, asset queue, Gemini mailbox) - hidden, no
#               PowerShell windows. Their output is on the panel's Services page. Anything already running is left alone.
#   -NoWindow : don't open the panel window (used by nothing yet; handy for testing)
param([switch]$StartAll, [switch]$NoWindow, [int]$Port = 8190)
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # E1: no fixed C:\LocalAI
$panel = Join-Path $Root 'Panel'
$url   = "http://127.0.0.1:$Port"
$exe   = Join-Path $Root 'Local-Brain.exe'          # Dec 4 (modular-core): the window app, when the installer put one here
$env:LOCALAI_ROOT = $Root                      # E5: the panel uses this install's folder, whatever else is on the PC
function Up { [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) }
# audit A97: this script usually runs hidden, so a question in this window waited forever: show a message box instead
function Show-Problem([string]$msg) {
    try { New-Item -ItemType Directory -Force "$Root\Logs\panel" | Out-Null; Add-Content "$Root\Logs\panel\start-problems.log" ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $msg) } catch { }
    try { Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show($msg, 'Local-Brain', 'OK', 'Warning') } catch { Write-Host $msg }
}
# audit A98: two starters at once (Startup + the logon task) both saw the port free and started two panels
$mtx = New-Object System.Threading.Mutex($false, "Global\LocalBrain-Start-$Port")
try { $own = $mtx.WaitOne(60000) } catch [System.Threading.AbandonedMutexException] { $own = $true }

$wasUp = Up
if (-not $wasUp) {
    # audit A96 (Nov 26): an update cut off while swapping files is rolled back before anything starts (Update-Guard.ps1)
    $guard = Join-Path $PSScriptRoot 'Update-Guard.ps1'
    if (Test-Path $guard) {
        . $guard
        if ((Invoke-LBUpdateGuard $Root $Port) -eq 'rollback') {
            if ($own) { try { $mtx.ReleaseMutex() } catch { } }
            exit 0      # Rollback-Update.ps1 restores the backup and starts Local-Brain again itself
        }
    }
    # ComfyUI's own Python is preferred (it has the picture library the panel uses for Gemini's pictures)
    $candidates = @("$Root\Python\pythonw.exe", "$Root\ComfyUI\.venv\Scripts\pythonw.exe", "$Root\ComfyUI\.venv\Scripts\python.exe")
    foreach ($n in 'pythonw.exe', 'python.exe') { $c = Get-Command $n -ErrorAction SilentlyContinue; if ($c) { $candidates += $c.Source } }
    $py = $candidates | Where-Object { $_ -and (Test-Path $_) -and ($_ -notmatch 'WindowsApps') } | Select-Object -First 1
    if (-not $py) { Show-Problem "Python was not found. Run Run-Setup.bat (AI - Setup & Downloads) first."; exit 1 }
    $pyArgs = "`"$panel\panel.py`""; if ($StartAll) { $pyArgs += ' --start-all' }; if ($Port -ne 8190) { $pyArgs += " --port $Port" }
    Start-Process -FilePath $py -ArgumentList $pyArgs -WorkingDirectory $panel -WindowStyle Hidden
    for ($i = 0; $i -lt 40 -and -not (Up); $i++) { Start-Sleep -Milliseconds 500 }
}
if ($own) { try { $mtx.ReleaseMutex() } catch { } }
if (-not (Up)) {
    $last = (Get-Content "$Root\Logs\panel\panel.log" -Tail 12 -ErrorAction SilentlyContinue) -join "`n"
    Show-Problem ("Local-Brain did not start. Last lines of its log:`n`n" + $last + "`n`n(also in Logs\panel\start-problems.log - send Claude a photo of this box)"); exit 1
}
if ($StartAll -and $wasUp) {       # the panel was already open: ask it to start whatever is not running
    try { Invoke-RestMethod -Uri "$url/api/start-all" -Method Post -Body '{}' -ContentType 'application/json' -TimeoutSec 60 | Out-Null } catch { }
}
# Desktop shortcut "Local-Brain" (with the brain icon once it exists). The old "LocalAI Panel" shortcut is removed.
if (-not $env:LB_NO_SHORTCUT) { try {        # LB_NO_SHORTCUT=1: a test install leaves the desktop alone (Dec 4, modular-core)
    $desk = [Environment]::GetFolderPath('Desktop'); $ico = "$panel\panel.ico"; $lnk = Join-Path $desk $(if ($Port -ne 8190) { "Local-Brain (port $Port).lnk" } else { 'Local-Brain.lnk' })
    Remove-Item (Join-Path $desk 'LocalAI Panel.lnk') -ErrorAction SilentlyContinue
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    # Dec 4 (modular-core): Local-Brain.exe in the Local-Brain folder = its own window app; the shortcut opens that instead
    if (Test-Path $exe) { $s.TargetPath = $exe; $s.Arguments = $(if ($Port -ne 8190) { "--port $Port" } else { '' }); $s.WorkingDirectory = $Root; $s.WindowStyle = 1 }
    else { $s.TargetPath = "$panel\Local-Brain.bat"; $s.WorkingDirectory = $panel; $s.WindowStyle = 7 }
    $s.Description = 'Local-Brain: starts the local AI programs and opens the control panel'
    if (Test-Path $ico) { $s.IconLocation = $ico }
    $s.Save()
} catch { } }
if (-not $NoWindow -and (Test-Path $exe)) {
    # Dec 4 (modular-core): the window app (its own window, tray icon; it sees the panel is up and just opens)
    Start-Process $exe -ArgumentList $(if ($Port -ne 8190) { "--port $Port" } else { '--port 8190' }) -WorkingDirectory $Root
}
elseif (-not $NoWindow) {
    # its own window: Edge in app mode (no tabs or address bar); falls back to the default browser
    $edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    # Installed as an app from Edge (Apps > Install Local-Brain)? Then open that: it has its own taskbar icon.
    $pwa = $null
    try {
        $sh = New-Object -ComObject WScript.Shell
        $pwa = Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" -Filter 'Local-Brain*.lnk' -Recurse -ErrorAction SilentlyContinue |
               Where-Object { $sh.CreateShortcut($_.FullName).Arguments -match '--app-id=' } | Select-Object -First 1
    } catch { }
    if ($pwa) { Start-Process $pwa.FullName }
    elseif ($edge) { Start-Process $edge -ArgumentList "--app=$url", '--window-size=1500,960' } else { Start-Process $url }
}
