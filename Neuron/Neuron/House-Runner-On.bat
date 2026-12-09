@echo off
rem House-Runner-On.bat (Neuron 2.15, Nov 30): this PC keeps an eye on Local-Brain. It shows a notice when the hub / Dell is down
rem (quiet hours 23:00-07:00: the notice waits until morning) and does a few checks for the hub. Local-Brain then gives this PC
rem no other jobs (chat, pictures, Glia). Sets house_runner = yes in neuron.ini; Neuron picks it up by itself, no restart.
rem House-Runner-Off.bat turns it off again.
set "LB_DIR=%~dp0"
set "LB_VAL=yes"
powershell -NoProfile -Command "$i=Join-Path $env:LB_DIR 'neuron.ini'; if(-not (Test-Path $i)){'neuron.ini not found next to this file: start Neuron once first.'; exit 1}; $l=@(Get-Content -LiteralPath $i -Encoding UTF8); $hit=$false; $l=@($l|ForEach-Object{ if($_ -match '^\s*house_runner\s*='){$hit=$true; 'house_runner = '+$env:LB_VAL}else{$_} }); if(-not $hit){ $o=@(); $done=$false; foreach($x in $l){ $o+=$x; if(-not $done -and $x -match '^\s*\[neuron\]\s*$'){ $o+='house_runner = '+$env:LB_VAL; $done=$true } }; if(-not $done){ $o=@('[neuron]','house_runner = '+$env:LB_VAL)+$o }; $l=$o }; [IO.File]::WriteAllLines($i, $l); 'house_runner = '+$env:LB_VAL+' saved in '+$i"
echo.
echo The Neuron window (Node tab) shows "House runner" within a few seconds.
pause
