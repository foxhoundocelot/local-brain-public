@echo off
:: Memory-Test-Result.bat - shows the last Windows Memory Diagnostic result and saves it to C:\LocalAI\Logs\memtest-result.txt
title Memory test result
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$e = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-MemoryDiagnostics-Results'} -MaxEvents 3 -ErrorAction SilentlyContinue;" ^
  "$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1);" ^
  "$spd = (Get-CimInstance Win32_PhysicalMemory | ForEach-Object { '{0} GB @ {1} MT/s in {2}' -f ($_.Capacity/1GB), $_.ConfiguredClockSpeed, $_.DeviceLocator }) -join [Environment]::NewLine;" ^
  "$out = 'Checked ' + (Get-Date -Format 'yyyy-MM-dd HH:mm') + [Environment]::NewLine + 'RAM Windows sees: ' + $ram + ' GB' + [Environment]::NewLine + $spd + [Environment]::NewLine + [Environment]::NewLine;" ^
  "if ($e) { foreach ($x in $e) { $out += $x.TimeCreated.ToString('yyyy-MM-dd HH:mm') + '  (event ' + $x.Id + ')  ' + $x.Message + [Environment]::NewLine } } else { $out += 'No memory test result found yet (the test has not run, or it is still running).' };" ^
  "$out | Set-Content -Encoding UTF8 'C:\LocalAI\Logs\memtest-result.txt'; Write-Host ''; Write-Host $out; Write-Host 'Event 1201 = no errors found.  Event 1202 = errors found (a bad stick).'"
echo.
pause
