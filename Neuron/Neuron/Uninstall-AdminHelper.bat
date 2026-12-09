@echo off
rem Uninstall-AdminHelper.bat - removes the Local-Brain admin helper from THIS PC. Double-click, say Yes to admin.
rem Puts back any GPU power limit the helper changed, removes the scheduled task and C:\ProgramData\LocalAI-AdminHelper.
rem Nov 23 (audit A47): this file's path goes through an environment variable, so an apostrophe in a folder can't break it
set "AHBAT=%~f0"
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath $env:AHBAT -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:AHBAT); iex ($s.Substring($s.IndexOf('#PS'+'START')))"
echo.
pause
exit /b

#PSSTART
$Dst = Join-Path $env:ProgramData 'LocalAI-AdminHelper'; $Task = 'LocalAI-AdminHelper'
Write-Host "=== Removing the Local-Brain admin helper from $env:COMPUTERNAME ===" -ForegroundColor Cyan
if (Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue) {
  Stop-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue
  Unregister-ScheduledTask -TaskName $Task -Confirm:$false
  Write-Host 'Removed the scheduled task.' -ForegroundColor Green
} else { Write-Host 'The scheduled task was not there.' }
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*LocalAI-AdminHelper*admin-helper.ps1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if (Test-Path $Dst) { & takeown /F $Dst /R /A /D Y 2>&1 | Out-Null; & icacls $Dst /grant '*S-1-5-32-544:(OI)(CI)F' /T /C /Q 2>&1 | Out-Null }
$sf = Join-Path $Dst 'state.json'
$smi = @("$env:SystemRoot\System32\nvidia-smi.exe", "$env:ProgramFiles\NVIDIA Corporation\NVSMI\nvidia-smi.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ((Test-Path $sf) -and $smi) {
  try {
    $j = Get-Content $sf -Raw | ConvertFrom-Json
    foreach ($p in $j.gpus.PSObject.Properties) {
      & $smi -i $p.Name -pl ([math]::Round([double]$p.Value.baseline_w)) | Out-Null
      Write-Host "Put GPU $($p.Name) back to $([math]::Round([double]$p.Value.baseline_w)) W" -ForegroundColor Green
    }
  } catch { Write-Host "Could not read the remembered limits; a restart puts every card back anyway." -ForegroundColor Yellow }
}
if (Test-Path $Dst) { & takeown /F $Dst /R /A /D Y 2>&1 | Out-Null; & icacls $Dst /grant '*S-1-5-32-544:(OI)(CI)F' /T /C /Q 2>&1 | Out-Null }
Remove-Item $Dst -Recurse -Force -ErrorAction SilentlyContinue
Write-Host 'Removed C:\ProgramData\LocalAI-AdminHelper. Done.' -ForegroundColor Green
