@echo off
rem Run once after merging the modular-core branch, BEFORE restarting Local-Brain. Writes this hub's owner id and
rem agents folder into Panel\site.json (keeps a copy first). Changes nothing that is already set.
cd /d "%~dp0"
python modular_merge_prep.py "%~dp0.."
echo.
pause
