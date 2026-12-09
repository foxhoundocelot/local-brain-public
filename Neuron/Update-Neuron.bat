@echo off
rem Update-Neuron.bat - updates Neuron on this PC from the stick: copies the new app files to C:\Neuron (your settings
rem and logs are kept), closes Neuron if it is running and starts it again. Needs no admin. Nothing else is touched:
rem LM Studio, its models and what is loaded stay as they are.
setlocal
set "SRC=%~dp0Neuron"
set "DST=C:\Neuron"
if not exist "%SRC%\neuron.py" ( echo The Neuron folder is not next to this file. & pause & exit /b 1 )
powershell -NoProfile -Command "$p=8195; $i='%DST%\neuron.ini'; if(Test-Path $i){$m=Select-String -Path $i -Pattern '^\s*ui_port\s*=\s*(\d+)'|Select -First 1; if($m){$p=$m.Matches[0].Groups[1].Value}}; try{Invoke-RestMethod -Method Post -Uri ('http://127.0.0.1:'+$p+'/api/quit') -Body '{}' -ContentType 'application/json' -TimeoutSec 5|Out-Null; 'Closed the running Neuron.'}catch{'Neuron was not running.'}"
timeout /t 2 >nul
robocopy "%SRC%" "%DST%" /E /XF neuron.ini /XD logs __pycache__ /NFL /NDL /NJH /NJS /NP >nul
echo Copied the new Neuron files to %DST%.
start "" "%DST%\Neuron.bat"
echo Neuron is starting again. Its window opens in a few seconds.
timeout /t 5 >nul
