@echo off
rem "I'm testing": Local-Brain takes no update and does no restart until the hold ends (update gate, Panel\parts\94z_update_gate.py).
rem   Hold-Updates.bat        hold for 2 hours
rem   Hold-Updates.bat 6      hold for 6 hours (at most 12)
rem   Hold-Updates.bat off    lift the hold
set H=%~1
if "%H%"=="" set H=2
if /i "%H%"=="off" (
  powershell -NoProfile -Command "try { (Invoke-RestMethod -Uri http://127.0.0.1:8190/api/x/update-gate -Method Post -ContentType application/json -Body '{\"action\":\"unhold\"}' -TimeoutSec 20).message } catch { 'Local-Brain did not answer: ' + $_.Exception.Message }"
) else (
  powershell -NoProfile -Command "try { (Invoke-RestMethod -Uri http://127.0.0.1:8190/api/x/update-gate -Method Post -ContentType application/json -Body ('{\"action\":\"hold\",\"hours\":' + [double]'%H%' + '}') -TimeoutSec 20).message } catch { 'Local-Brain did not answer: ' + $_.Exception.Message }"
)
timeout /t 5
