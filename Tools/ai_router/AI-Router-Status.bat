@echo off
rem AI-Router-Status.bat - shows every AI tool: what is left today, alerts, and which tool each kind of job goes to now.
rem Also writes C:\LocalAI\Logs\ai-router-status.json for Local-Brain.
python "%~dp0ai_router.py" status
echo.
pause
