@echo off
rem Stop the gpt-oss-120b Thoth on the hub's P40 (see bigbrain.py)
python "%~dp0bigbrain.py" stop
pause
