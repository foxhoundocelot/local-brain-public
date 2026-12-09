@echo off
rem ==========================================================================
rem  Brainstem-Install.bat - puts Brainstem on this laptop. No admin, no typed commands.
rem  Brainstem-Setup.exe is this file plus the Brainstem package; it also works from an unzipped folder.
rem  What it does:
rem    1. copies Brainstem to %LOCALAPPDATA%\Programs\Brainstem (an older copy is replaced; your pairing is kept,
rem       it lives in %LOCALAPPDATA%\Brainstem)
rem    2. a "Brainstem" shortcut on the desktop and in the Start menu
rem    3. starts it. First time: Settings > Pair with the hub (at home on the Wi-Fi, with the code from the hub).
rem  Away from home Brainstem reaches the hub through Tailscale: install Tailscale on this laptop and sign in with the
rem  same account as the hub (https://tailscale.com/download/windows).
rem ==========================================================================
setlocal
set "BS_SELF=%~f0"
set "BS_HERE=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:BS_SELF); $i=$t.IndexOf('#'+'#PS-START'); iex $t.Substring($i)"
exit /b

##PS-START
$ErrorActionPreference = 'Stop'
$Here = $env:BS_HERE.TrimEnd('\')
$Dest = Join-Path $env:LOCALAPPDATA 'Programs\Brainstem'
try {
  $src = $Here
  if (-not (Test-Path (Join-Path $src 'brainstem.py'))) {
    $zip = Join-Path $Here 'brainstem-package.zip'
    if (-not (Test-Path $zip)) { throw 'The Brainstem package is missing next to this file.' }
    $src = Join-Path $env:TEMP 'Brainstem-Setup-unpack'
    Remove-Item $src -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive -Path $zip -DestinationPath $src -Force
  }
  $running = Join-Path $env:LOCALAPPDATA 'Brainstem\running.json'
  if (Test-Path $running) {
    try {
      $r = Get-Content $running -Raw | ConvertFrom-Json; $pr = Get-Process -Id $r.pid -ErrorAction SilentlyContinue
      if ($pr -and $pr.ProcessName -match '^pythonw?$') { Stop-Process -Id $r.pid -Force -ErrorAction SilentlyContinue }   # only our own Python
    } catch {}
    Remove-Item $running -ErrorAction SilentlyContinue; Start-Sleep 1
  }
  New-Item -ItemType Directory -Force $Dest | Out-Null
  Get-ChildItem $Dest -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
  Copy-Item (Join-Path $src '*') $Dest -Recurse -Force
  Write-Host "1. Brainstem copied to $Dest" -ForegroundColor Green
  $sh = New-Object -ComObject WScript.Shell
  foreach ($dir in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) {
    $l = $sh.CreateShortcut((Join-Path $dir 'Brainstem.lnk'))
    $l.TargetPath = Join-Path $Dest 'Brainstem.bat'; $l.WorkingDirectory = $Dest; $l.WindowStyle = 7
    $ico = Join-Path $Dest 'brainstem.ico'; if (Test-Path $ico) { $l.IconLocation = $ico }
    $l.Description = 'Brainstem - control Local-Brain from anywhere'; $l.Save()
  }
  Write-Host '2. Shortcuts: desktop and Start menu (Brainstem)' -ForegroundColor Green
  if (-not (Get-Command tailscale -ErrorAction SilentlyContinue) -and -not (Test-Path 'C:\Program Files\Tailscale\tailscale.exe')) {
    Write-Host '   Tailscale is not on this laptop yet. Needed only away from home: https://tailscale.com/download/windows' -ForegroundColor Yellow
  }
  Start-Process (Join-Path $Dest 'Brainstem.bat') -WindowStyle Minimized
  Write-Host '3. Brainstem is starting. First time: Settings > Pair with the hub.' -ForegroundColor Green
} catch {
  Write-Host ('FAILED: ' + $_.Exception.Message) -ForegroundColor Red
}
Read-Host 'Press Enter to close'
