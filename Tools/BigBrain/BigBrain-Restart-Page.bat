@echo off
rem Restarts only Thoth's chat page (bigbrain_ui.py, port 8087) so page code changes load.
rem The 120B model, SearXNG and Local-Brain are not touched. Anyone on the page just reloads it.
python "%~dp0bigbrain.py" ui-restart
pause
