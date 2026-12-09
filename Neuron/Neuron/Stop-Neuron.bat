@echo off
rem Stops Neuron. The engine (LM Studio) keeps running; stop that from Neuron's window first if you want it off too.
rem Nov 23 (audit A47): the folder goes through an environment variable, so an apostrophe in it can't break the line
set "LB_DIR=%~dp0"
powershell -NoProfile -Command "$p=8195; $i=Join-Path $env:LB_DIR 'neuron.ini'; if(Test-Path $i){$m=Select-String -Path $i -Pattern '^\s*ui_port\s*=\s*(\d+)'|Select -First 1; if($m){$p=$m.Matches[0].Groups[1].Value}}; try{Invoke-RestMethod -Method Post -Uri ('http://127.0.0.1:'+$p+'/api/quit') -Body '{}' -ContentType 'application/json' -TimeoutSec 5|Out-Null; 'Neuron stopped.'}catch{'Neuron was not running.'}"
timeout /t 3 >nul
