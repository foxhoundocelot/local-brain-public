# Restart-Gemini-Mailbox.ps1 - stops the running Gemini mailbox (if any) and starts the current version, minimised.
$old = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match '\\Gemini-Mailbox\.ps1' }   # not this script itself
foreach ($p in $old) { Stop-Process -Id $p.ProcessId -Force; Write-Host "Stopped old mailbox (process $($p.ProcessId))" }
Start-Sleep -Seconds 2
Start-Process powershell.exe -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File "C:\LocalAI\Tools\Gemini-Mailbox.ps1"' -WindowStyle Minimized
Write-Host "New Gemini mailbox started (minimised on the taskbar)." -ForegroundColor Green
Read-Host "Press Enter to close"
