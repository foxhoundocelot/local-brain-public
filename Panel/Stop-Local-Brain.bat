@echo off
rem Stops everything Local-Brain runs: ComfyUI, the chat AI, the asset queue, the Gemini mailbox, the GPU log, then the panel.
rem A job that is being built is interrupted (the queue picks it up again next start).
powershell -NoProfile -Command "try { Invoke-RestMethod -Uri http://127.0.0.1:8190/api/stop-all -Method Post -Body '{}' -ContentType application/json -TimeoutSec 90 | Out-Null } catch { }; Get-NetTCPConnection -LocalPort 8190 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }"
echo Local-Brain and the AI programs are stopped.
timeout /t 4
