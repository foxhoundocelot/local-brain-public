@echo off
rem Triage-Now.bat - Local-Brain reads the last 24 hours of its own logs, failed tasks and crash reports and writes a short list.
rem Local models only. Takes a few minutes when the chat AI is thinking. The list opens when it is done.
rem The list is also saved in Logs\triage\latest.md (and one file per day).
python "%~dp0nightly_triage.py" --hours 24
if exist "%~dp0..\..\Logs\triage\latest.md" start "" notepad "%~dp0..\..\Logs\triage\latest.md"
pause
