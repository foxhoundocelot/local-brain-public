@echo off
rem Setup-Antigravity-MCP.bat - gives Google Antigravity a direct line into Local-Brain (Dec 1 2026).
rem Adds Tools\localbrain_mcp.py as the "local-brain" MCP server in %USERPROFILE%\.gemini\config\mcp_config.json,
rem with the same tools Claude Code has. Also fixes that file so Antigravity can read it (it had a hidden BOM byte).
rem A backup of the old file is kept next to it (.bak-date). Run it again any time; "Setup-Antigravity-MCP.bat remove" takes it out.
rem Afterwards: restart Antigravity (or Agent panel ... > MCP Servers > Refresh). Local-Brain must be running (port 8190).
setlocal
set "PY=C:\Program Files\Python311\python.exe"
if not exist "%PY%" set "PY=python"
if /i "%~1"=="remove" ("%PY%" "%~dp0setup_antigravity_mcp.py" --remove) else ("%PY%" "%~dp0setup_antigravity_mcp.py")
if errorlevel 1 (echo Setup failed - see the message above. & pause & exit /b 1)
echo.
echo Done. Restart Antigravity, then ask its agent e.g. "use local-brain cluster_status".
pause
