# Launch-All.ps1 - starts the Dell T5610's AI setup. Runs at every login (Startup shortcut "LocalAI Launch-All").
# Since Nov 10 this only hands over to Local-Brain (C:\LocalAI\Panel): the panel starts the GPU log, chat AI,
# ComfyUI, asset queue and Gemini mailbox itself, hidden, with their output on its Services page.
# No PowerShell windows stay open. Blender is no longer opened automatically - start it from the Services page.
$Root = if ($env:LOCALAI_ROOT) { $env:LOCALAI_ROOT } else { Split-Path -Parent $PSScriptRoot }      # E1: no fixed C:\LocalAI
$log = "$Root\Tools\Launch-All-Log.txt"
try { if ((Get-Item $log -ErrorAction Stop).Length -gt 1MB) { $keep = Get-Content $log -Tail 2000; Set-Content $log $keep } } catch { }      # audit A111: keep it small
function Say($m) { Add-Content -Path $log -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $m" }
Say "=== Launch-All (Local-Brain) ==="
# just after a restart: give the GPU driver and the power-cap task time to finish
try {
    $up = (Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
    if ($up.TotalMinutes -lt 4) { Say "Fresh boot - waiting 30 s for the GPU driver and power caps"; Start-Sleep -Seconds 30 }
} catch { }
# Nov 27: Edge's own "start Local-Brain at sign-in" shortcut opened a second window before the panel was up (an old,
# cached page). Start-Panel.ps1 below opens the one window once the panel answers, so that shortcut is removed every logon.
try {
    $sh = New-Object -ComObject WScript.Shell
    Get-ChildItem ([Environment]::GetFolderPath('Startup')) -Filter '*.lnk' -ErrorAction SilentlyContinue | Where-Object {
        $a = $sh.CreateShortcut($_.FullName).Arguments; $a -match '--app-run-on-os-login' -and $a -match '127\.0\.0\.1:8190|localhost:8190'
    } | ForEach-Object { Remove-Item $_.FullName -ErrorAction SilentlyContinue; Say "Removed Edge's extra Local-Brain window at sign-in ($($_.Name))." }
} catch { }
& "$Root\Panel\Start-Panel.ps1" -StartAll
# finished assets -> Z440 asset library (S:\Generated); a second copy exits by itself
try { Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',"$Root\Tools\Sync-Assets.ps1",'-Watch'; Say "Asset sync started." } catch { Say "Asset sync did not start: $($_.Exception.Message)" }
Say "Handed over to Local-Brain."
