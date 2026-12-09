@echo off
rem Block-1660.bat - hide the Dell's GTX 1660 SUPER from every AI / compute program (Dec 8, crash-check chat).
rem The 1660 sits on a bad riser: compute on it blue-screened the Dell (0x116) on Nov 20, Nov 24 and Dec 8.
rem Sets, for the whole PC: CUDA_VISIBLE_DEVICES = the other cards (by UUID), CUDA_DEVICE_ORDER = PCI_BUS_ID,
rem LB_BLOCKED_CARDS = 1660 (Local-Brain reads this: hides the card, posts dell:1660 as taken, alarms if it is used).
rem The screen keeps working on the 1660. Undo with Unblock-1660.bat. Run it again after moving cards around.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$block='1660';" ^
  "$rows = & nvidia-smi --query-gpu=index,name,uuid --format=csv,noheader | ForEach-Object { $p = $_ -split ',\s*'; [pscustomobject]@{i=$p[0];name=$p[1];uuid=$p[2]} };" ^
  "if (-not $rows) { Write-Host 'nvidia-smi gave no cards - nothing changed.' -ForegroundColor Red; exit 1 };" ^
  "$keep = @($rows | Where-Object { $_.name -notmatch $block }); $hide = @($rows | Where-Object { $_.name -match $block });" ^
  "if (-not $hide) { Write-Host 'No 1660 found - nothing changed.' -ForegroundColor Yellow; exit 0 };" ^
  "$old = [Environment]::GetEnvironmentVariable('LB_BLOCKED_CARDS','Machine'); $list = @(($old -split ',') + $block | Where-Object { $_ } | Select-Object -Unique) -join ',';" ^
  "[Environment]::SetEnvironmentVariable('CUDA_DEVICE_ORDER','PCI_BUS_ID','Machine');" ^
  "[Environment]::SetEnvironmentVariable('CUDA_VISIBLE_DEVICES', (($keep | ForEach-Object { $_.uuid }) -join ','), 'Machine');" ^
  "[Environment]::SetEnvironmentVariable('LB_BLOCKED_CARDS', $list, 'Machine');" ^
  "Write-Host ''; Write-Host ('Hidden: ' + (($hide | ForEach-Object { $_.name }) -join ', ')) -ForegroundColor Green;" ^
  "Write-Host ('Still visible: ' + (($keep | ForEach-Object { $_.name }) -join ', '));" ^
  "Write-Host ''; Write-Host 'Local-Brain picks this up at its next restart (do that when the cluster is idle).';" ^
  "Write-Host 'Every other program (Blender, scripts, chats) sees it after a reboot or sign-out.'"
echo.
pause
