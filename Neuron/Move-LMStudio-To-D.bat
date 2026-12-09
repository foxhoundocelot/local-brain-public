@echo off
rem Move-LMStudio-To-D.bat - frees C: by moving LM Studio's models and engines (the .lmstudio folder in your user folder)
rem to D:\LMStudio, and leaves a link (a "junction") at the old place so LM Studio, lms and Neuron still find everything.
rem   Move-LMStudio-To-D.bat        moves to D:
rem   Move-LMStudio-To-D.bat E      moves to E: instead
rem Closes LM Studio and Neuron first, starts them again after. No admin needed. Safe to run again: if it is already
rem moved it just says so. A model that was half-downloaded starts again: run the PC's Setup.bat afterwards.
rem runs as admin (asks once), like everything on the MSI
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs -ArgumentList ('%*' + ' ')" & exit /b)
setlocal
set "MOVE_DRIVE=%~1"
if "%MOVE_DRIVE%"=="" set "MOVE_DRIVE=D"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:MOVEBAT='%~f0'; $s=[IO.File]::ReadAllText('%~f0'); iex ($s.Substring($s.IndexOf('#PS'+'START')))"
echo.
pause
exit /b

#PSSTART
$ErrorActionPreference = 'Continue'
$Drive = (($env:MOVE_DRIVE -replace '[:\\ ]', '').Substring(0, 1) + ':').ToUpper()
$Src = Join-Path $env:USERPROFILE '.lmstudio'
$DstRoot = "$Drive\LMStudio"; $Dst = Join-Path $DstRoot '.lmstudio'
$Log = Join-Path $env:TEMP 'Move-LMStudio-Log.txt'
function Say($t, $c = 'Gray') { Write-Host $t -ForegroundColor $c; Add-Content -Path $Log -Value ((Get-Date -Format 'MM-dd HH:mm:ss') + '  ' + $t) -ErrorAction SilentlyContinue }
function GB($b) { '{0:N1} GB' -f ($b / 1GB) }
function FolderSize($p) { (Get-ChildItem $p -Recurse -Force -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum }

Say "=== Move LM Studio to $Drive on $env:COMPUTERNAME ===" Cyan
# checks first: nothing is touched until they pass
$it = Get-Item $Src -Force -ErrorAction SilentlyContinue
if (-not $it) { Say "No LM Studio folder at $Src - nothing to move." Yellow; return }
if ($it.Attributes -band [IO.FileAttributes]::ReparsePoint) { Say "Already moved: $Src points to $($it.Target). Nothing to do." Green; return }
$vol = Get-Volume -DriveLetter $Drive[0] -ErrorAction SilentlyContinue
if (-not $vol) { Say "There is no $Drive drive." Red; return }
if ($vol.FileSystem -ne 'NTFS') { Say "$Drive is $($vol.FileSystem); the link needs NTFS. Pick another drive." Red; return }
$need = FolderSize $Src
Say ("LM Studio folder: {0}   free on {1} {2}" -f (GB $need), $Drive, (GB $vol.SizeRemaining))
if ($vol.SizeRemaining -lt $need + 2GB) { Say "Not enough room on $Drive (needs the folder size plus 2 GB spare)." Red; return }
if ((Test-Path $Dst) -and (Get-ChildItem $Dst -Force -ErrorAction SilentlyContinue)) { Say "$Dst already has files in it (an earlier try?). The move adds to it." Yellow }

# close everything that holds files in there
Say '1. Closing Neuron and LM Studio...' Cyan
try { Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8195/api/quit' -Body '{}' -ContentType 'application/json' -TimeoutSec 5 | Out-Null; Say '   Neuron closed' } catch { }
$lms = Join-Path $Src 'bin\lms.exe'
if (Test-Path $lms) { & $lms server stop 2>$null | Out-Null; & $lms unload --all 2>$null | Out-Null }
Get-Process -Name 'LM Studio', 'lms', 'llm-engine*' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep 4
if (Get-Process -Name 'LM Studio' -ErrorAction SilentlyContinue) { Say '   LM Studio is still open. Close it (and its tray icon), then run this again.' Red; return }

# move
Say "2. Moving $(GB $need) to $Dst (several minutes for big models)..." Cyan
New-Item -ItemType Directory -Path $DstRoot -Force | Out-Null
& robocopy $Src $Dst /E /MOVE /COPY:DAT /R:2 /W:2 /NFL /NDL /NP /NJH | Out-Null
$rc = $LASTEXITCODE
if ($rc -ge 8) { Say "   The copy reported errors (robocopy code $rc). Nothing was linked; your files are in $Src and/or $Dst. Run this again." Red; return }
$left = @(Get-ChildItem $Src -Recurse -Force -File -ErrorAction SilentlyContinue)
if ($left.Count) {
  Say "   $($left.Count) file(s) could not be moved (still in use?), e.g. $($left[0].FullName). Nothing was linked. Restart the PC and run this again." Red; return
}
Remove-Item $Src -Recurse -Force -ErrorAction SilentlyContinue
if (Test-Path $Src) { Say "   Could not remove the empty $Src. Restart and run again." Red; return }

# link the old place to the new one
Say '3. Linking the old folder to the new place...' Cyan
cmd /c mklink /J "$Src" "$Dst" | Out-Null
$it = Get-Item $Src -Force -ErrorAction SilentlyContinue
if (-not ($it -and ($it.Attributes -band [IO.FileAttributes]::ReparsePoint))) { Say "   The link was not made. Your files are safe in $Dst; tell Claude." Red; return }
Say "   $Src -> $Dst" Green
$c = Get-Volume -DriveLetter C -ErrorAction SilentlyContinue
if ($c) { Say "   C: now has $(GB $c.SizeRemaining) free" Green }

# start things again
Say '4. Starting LM Studio server and Neuron again...' Cyan
if (Test-Path $lms) {
  Start-Process -FilePath $lms -ArgumentList 'server', 'start', '--bind', '0.0.0.0', '--port', '1234' -WindowStyle Hidden
  Start-Sleep 6
  try { $m = Invoke-RestMethod -Uri 'http://127.0.0.1:1234/v1/models' -TimeoutSec 8; Say ("   LM Studio answers; models: " + (($m.data | ForEach-Object { $_.id }) -join ', ')) Green }
  catch { Say '   LM Studio did not answer yet. Open LM Studio once; if a model is missing, run this PC''s Setup.bat to finish downloading.' Yellow }
} else { Say '   lms.exe not found after the move - open LM Studio once, then run Setup.bat.' Yellow }
if (Test-Path 'C:\Neuron\Neuron.bat') { Start-Process explorer.exe -ArgumentList 'C:\Neuron\Neuron.bat'; Say '   Neuron is starting.' Green }
Say "Done. Log: $Log" Cyan
