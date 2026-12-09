@echo off
rem Setup-Claude-MCP.bat - gives every Claude Code chat on this PC a direct line into Local-Brain (Glia Phase 1, Nov 26 2026).
rem Registers Tools\localbrain_mcp.py as the "local-brain" MCP server for your Windows user (all folders), with the Glia tools
rem that queue / cancel jobs switched on (LB_MCP_CLIENT=claude). Run it once on the Dell; run it again any time to redo it.
rem Claude Code asks you to allow the server's tools the first time a chat uses them. Local-Brain must be running (port 8190).
setlocal
set "PY=C:\Program Files\Python311\python.exe"
if not exist "%PY%" set "PY=python"
where claude >nul 2>&1 || (echo Claude Code ^(claude^) was not found on this PC. & pause & exit /b 1)
echo Removing an older local-brain entry (if any)...
call claude mcp remove local-brain -s user >nul 2>&1
echo Adding local-brain...
call claude mcp add -s user local-brain -e LB_MCP_CLIENT=claude -- "%PY%" "C:\LocalAI\Tools\localbrain_mcp.py"
if errorlevel 1 (echo Adding it failed - see the message above. & pause & exit /b 1)
echo.
call claude mcp list
echo.
echo Done. New Claude Code chats now have: glia_status, glia_recipes, glia_submit, glia_cancel, glia_retry, callosum_board,
echo cluster_status, queue_detail and the rest of Local-Brain's tools. Start a new chat to pick it up.
pause
