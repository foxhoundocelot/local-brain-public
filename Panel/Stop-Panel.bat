@echo off
rem Stops only the Local-Brain panel program. ComfyUI, the chat AI and the queue keep running.
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8190 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }"
echo Panel stopped. The AI programs are still running. Start the panel again with Local-Brain.
timeout /t 4
