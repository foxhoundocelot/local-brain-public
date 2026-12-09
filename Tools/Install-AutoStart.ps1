# Install-AutoStart.ps1 - makes Launch-All run every time you log in to Windows.
# Adds a shortcut to your Startup folder. To turn it off: delete "LocalAI Launch-All" from
#   %APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup   (or run this again and answer N).

$tools   = 'C:\LocalAI\Tools'
$script  = Join-Path $tools 'Launch-All.ps1'
$startup = [Environment]::GetFolderPath('Startup')
$lnk     = Join-Path $startup 'LocalAI Launch-All.lnk'

if (-not (Test-Path $script)) { Write-Host "Missing $script" -ForegroundColor Red; Read-Host "Press Enter"; exit 1 }

Write-Host ""
Write-Host "  Auto-start at login: GPU-Watch, chat AI (M40), ComfyUI (P40), Blender + BlenderMCP" -ForegroundColor Cyan
Write-Host ""
$ans = Read-Host "  Turn auto-start ON? (Y/N, Enter = Y)"
if ($ans -match '^[Nn]') {
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "  Auto-start turned OFF." -ForegroundColor Yellow }
    else { Write-Host "  Auto-start was already off." }
    Read-Host "  Press Enter to close"; exit 0
}

$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk)
$sc.TargetPath       = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$sc.Arguments        = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Minimized -File `"$script`""
$sc.WorkingDirectory = $tools
$sc.WindowStyle      = 7   # minimised
$sc.Description      = 'Starts the local AI setup (GPU-Watch, chat AI, ComfyUI, Blender)'
$sc.Save()

Write-Host ""
Write-Host "  Auto-start is ON. Next login, everything starts by itself about 30 s after the desktop appears." -ForegroundColor Green
Write-Host "  Shortcut: $lnk"
Read-Host "  Press Enter to close"
